"""Discover file links on an announcement page and archive the original bytes."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
from http.client import HTTPException
import json
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, quote, unquote, urldefrag, urljoin, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4


ATTACHMENT_SUFFIXES = {".xlsx", ".xls", ".csv", ".pdf", ".doc", ".docx", ".zip", ".rar"}


class AttachmentLinks(HTMLParser):
    def __init__(self, page_url, suffixes):
        super().__init__()
        self.page_url = page_url
        self.suffixes = suffixes
        self.links = {}

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag != "a" or not href:
            return
        url, _ = urldefrag(urljoin(self.page_url, href.strip()))
        parts = urlsplit(url)
        filename = PurePosixPath(unquote(parts.path)).name
        if parts.scheme in {"https", "http"} and Path(filename).suffix.lower() in self.suffixes:
            display_name = parse_qs(parts.query).get("fileName", [filename])[0]
            self.links[url] = display_name


def fetch(url):
    parts = urlsplit(url)
    path = quote(parts.path, safe="/%:@!$&'()*+,;=")
    query = quote(parts.query, safe="/%?:@!$&'()*+,;=")
    request_url = parts._replace(path=path, query=query, fragment="").geturl()
    request = Request(request_url, headers={"User-Agent": "Group8-Course-Archive/1.0"})
    with urlopen(request, timeout=20) as response:
        return response.read(), response.geturl(), response.headers


def archive(root, body, url, final_url, filename, kind):
    digest = sha256(body).hexdigest()
    relative_path = Path("objects") / digest
    destination = root / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        with NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
            temporary.write(body)
        try:
            Path(temporary.name).replace(destination)
        finally:
            Path(temporary.name).unlink(missing_ok=True)
    return {
        "kind": kind,
        "source_url": url,
        "final_url": final_url,
        "filename": filename,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "sha256": digest,
        "bytes": len(body),
        "path": relative_path.as_posix(),
    }


NO_ATTACHMENTS = "未找到可直接下载的附件链接"


def collect(url, root, suffixes=ATTACHMENT_SUFFIXES):
    records = []
    failures = []
    try:
        body, final_url, headers = fetch(url)
    except (OSError, HTTPException, ValueError) as error:
        failures.append({"url": url, "error": str(error)})
    else:
        records.append(archive(root, body, url, final_url, "announcement.html", "announcement"))
    if records and suffixes:
        links = AttachmentLinks(final_url, suffixes)
        encoding = headers.get_content_charset() or "utf-8"
        try:
            html = body.decode(encoding, errors="replace")
        except LookupError:
            html = body.decode("utf-8", errors="replace")
        links.feed(html)
        if not links.links:
            failures.append({"url": url, "error": NO_ATTACHMENTS})
        for attachment_url, filename in links.links.items():
            try:
                data, final_attachment_url, attachment_headers = fetch(attachment_url)
                if attachment_headers.get_content_type() in {"text/html", "application/xhtml+xml"}:
                    raise ValueError("附件请求返回了网页")
            except (OSError, HTTPException, ValueError) as error:
                failures.append({"url": attachment_url, "error": str(error)})
            else:
                records.append(archive(root, data, attachment_url, final_attachment_url, filename, "attachment"))

    manifests = root / "manifests"
    manifests.mkdir(parents=True, exist_ok=True)
    path = manifests / f"{uuid4().hex}.json"
    payload = {"announcement_url": url, "files": records, "failures": failures}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path, payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="官方公告 URL")
    parser.add_argument("--output", type=Path, default=Path("data/raw"))
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--suffix", action="append", choices=sorted(ATTACHMENT_SUFFIXES),
                       help="只采集指定附件格式，可重复使用")
    scope.add_argument("--announcement-only", action="store_true", help="只归档公告页面")
    args = parser.parse_args()
    if urlsplit(args.url).scheme not in {"https", "http"}:
        parser.error("公告 URL 必须为 HTTP 或 HTTPS")
    suffixes = () if args.announcement_only else args.suffix or ATTACHMENT_SUFFIXES
    manifest, result = collect(args.url, args.output, suffixes)
    print(f"已归档 {len(result['files'])} 项，失败 {len(result['failures'])} 项。清单 {manifest}")
    return bool(result["failures"])


if __name__ == "__main__":
    raise SystemExit(main())
