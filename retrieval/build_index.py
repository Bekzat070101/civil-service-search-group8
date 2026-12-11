"""Build a searchable corpus from the approved public-document archives."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree
from zipfile import ZipFile

from bs4 import BeautifulSoup
from pypdf import PdfReader

from domain.projects import ROOT, source_config
from retrieval.search import INDEX

SOURCES = {
    "samr-2027": ("samr_2027", ".Three_xilan_02"),
    "central-2027": ("samr_2027", "#content"),
    "beijing-2026": ("beijing_2026", "#mainText .TRS_UEDITOR"),
    "beijing-2027": ("beijing_2027", "#mainText .TRS_UEDITOR"),
}
HEADING = re.compile(r"^(?:[一二三四五六七八九十]+、|[（(][一二三四五六七八九十]+[）)])")
PDF_SECTION = re.compile(r"(?m)^(?=(?:\d+[．.、]\s*\D|[一二三四五六七八九十]+、|第[一二三四五六七八九十]+章))")
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def approved_files(directory, announcement, attachments):
    files = {}
    for path in sorted((directory / "manifests").glob("*.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest["announcement_url"] != announcement:
            continue
        for entry in manifest["files"]:
            url = entry["final_url"]
            if url == announcement or url in attachments:
                previous = files.get(url)
                if previous is None or entry["fetched_at"] > previous["fetched_at"]:
                    files[url] = entry
    for url in (announcement, *attachments):
        if url not in files:
            raise ValueError(f"缺少归档公文 {url}")
        entry = files[url]
        digest = entry["sha256"]
        expected = attachments.get(url, {}).get("sha256", digest)
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or expected != digest:
            raise ValueError(f"归档文件版本与项目配置不符 {url}")
        body = (directory / "objects" / digest).read_bytes()
        if sha256(body).hexdigest() != digest:
            raise ValueError(f"原件哈希不符 {url}")
        yield entry, body


def html_passages(body, selector):
    document = BeautifulSoup(body, "html.parser")
    main = document.select_one(selector)
    if main is None:
        raise ValueError(f"原件无法定位公文正文 {selector}")
    section = ""
    chapter = ""
    for node in main.select("p"):
        if node.find("p"):
            continue
        text = " ".join(node.stripped_strings)
        if not text:
            continue
        if HEADING.match(text) and len(text) <= 45 and not text.endswith(("。", "；", "：")):
            if text[0] in "（(":
                section = " / ".join(part for part in (chapter, text) if part)
            else:
                chapter = section = text
            continue
        yield section or "公告正文", None, text


def pdf_passages(body):
    section = ""
    for number, page in enumerate(PdfReader(BytesIO(body)).pages, 1):
        raw = re.sub(r"(?m)^\s*\d+\s*$", "", page.extract_text() or "")
        if not raw.strip():
            raise ValueError(f"第 {number} 页无法提取文本")
        for chunk in PDF_SECTION.split(raw):
            lines = [line.strip() for line in chunk.splitlines() if line.strip()]
            if not lines:
                continue
            if len(lines[0]) <= 36 and (HEADING.match(lines[0]) or "章 " in lines[0]):
                section = lines[0]
            text = "".join(lines)
            if len(text) > 14:
                yield section or "正文", number, text


def word_passages(body):
    with ZipFile(BytesIO(body)) as package:
        member = package.getinfo("word/document.xml")
        if member.file_size > 10_000_000:
            raise ValueError("Word 正文超过提取限制")
        root = ElementTree.fromstring(package.read(member))
    body = root.find(WORD_NS + "body")
    for number, paragraph in enumerate(body.iter(WORD_NS + "p"), 1):
        text = "".join(node.text or "" for node in paragraph.iter(WORD_NS + "t")).strip()
        if text:
            yield f"正文第 {number} 段", None, text


def build():
    result = []
    for folder, (config_name, selector) in SOURCES.items():
        cfg = source_config(config_name)
        project, publisher = cfg["project"], cfg["publisher"]
        central = folder == "central-2027"
        announcement = project["announcement_url"] if central else publisher["announcement_url"]
        attachments = {item["url"]: item for item in cfg.get("supporting_documents", [])}
        for entry, body in approved_files(ROOT / "data/raw" / folder, announcement, attachments):
            url = entry["final_url"]
            attachment = attachments.get(url)
            title = (attachment["title"] if attachment else
                     project["name"] + "公告" if central else publisher["announcement_title"])
            if attachment:
                extractor = {".pdf": pdf_passages, ".docx": word_passages}[Path(url).suffix.lower()]
                passages = extractor(body)
            else:
                passages = html_passages(body, selector)
            identity = sha256(f"{project['name']}\0{url}\0{entry['sha256']}\0extract-v2".encode()).hexdigest()
            start = len(result)
            for sequence, (section, page, text) in enumerate(passages, 1):
                result.append({
                    "id": f"{identity}:{sequence}",
                    "project": project["name"], "type": attachment["type"] if attachment else "招录公告",
                    "title": title, "url": url, "sha256": entry["sha256"], "archived_at": entry["fetched_at"],
                    "section": section, "page": page, "text": text,
                })
            if len(result) == start:
                raise ValueError(f"未找到可索引正文 {url}")
    return result


def main():
    passages = build()
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=INDEX.parent, delete=False) as temporary:
        temporary.write(json.dumps(passages, ensure_ascii=False, indent=2).encode("utf-8"))
    try:
        Path(temporary.name).replace(INDEX)
    finally:
        Path(temporary.name).unlink(missing_ok=True)
    print(f"公文 {len({item['url'] for item in passages})} 份，索引片段 {len(passages)} 条")


if __name__ == "__main__":
    main()
