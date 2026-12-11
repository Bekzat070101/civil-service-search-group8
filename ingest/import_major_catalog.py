"""Load the published higher-education catalogs, then recheck stored job requirements."""

import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

from pypdf import PdfReader

from database.mysql_positions import connect, refresh_major_catalog
from domain.projects import ROOT

SOURCES = {
    "undergraduate-2026.pdf": "51026248004546171620678895e991a6f0ada1ebf0de6498fe8c563873b43f11",
    "graduate-2022.pdf": "9693faf68dd3156afc0f580fadbfe4f64dd1a815eedf1f1e56b992887a7b0fba",
    "vocational-2026.docx": "52da92f899852713f1d4c40f9669db4ab4e6062bffea1b9689d47a740b6ed197",
}
EXPECTED_COUNTS = {
    "undergraduate-2026.pdf": {2: 13, 4: 92, 6: 875, 7: 8},
    "graduate-2022.pdf": {2: 14, 4: 184},
    "vocational-2026.docx": {"专科": 811, "本科": 339},
}
WORD = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def pdf_entries(path, level):
    category = None
    for page in PdfReader(path).pages[2:]:
        layout = page.extract_text(extraction_mode="layout", layout_mode_space_vertically=False)
        for row in re.split(r"\n(?=\s*[0-9]{2,7}[TK]*\s*[^\d\s])", layout):
            match = re.fullmatch(r"([0-9]{2,7}[TK]*)\s*([^\d\s].*)", row.strip(), re.S)
            if not match:
                continue
            code, description = match.groups()
            name = re.split(r"（(?:注：|可授|同时设|含音乐)", description.splitlines()[0], maxsplit=1)[0]
            name = name.rstrip("*＊ ")
            if len(code) == 2:
                category = name.removeprefix("学科门类：")
                name = category
            yield level, code, name, category
            if level == "研究生":
                additional_code = re.search(r"同时设专业学位类别，\s*代码为\s*([0-9]{4})", description)
                if additional_code:
                    yield level, additional_code[1], name, category


def vocational_entries(path):
    with ZipFile(path) as archive:
        document = ElementTree.fromstring(archive.read("word/document.xml"))
    _, associate, bachelor = document.findall("./w:body/w:tbl", WORD)
    for level, table in (("专科", associate), ("本科", bachelor)):
        category = None
        for row in table.findall("w:tr", WORD)[1:]:
            cells = ["".join(node.text or "" for node in cell.findall(".//w:t", WORD)).strip()
                     for cell in row.findall("w:tc", WORD)]
            if len(cells) == 1:
                match = re.fullmatch(r"([0-9]{2}|[0-9]{4})\s*(\D.+)", cells[0])
                if not match:
                    raise ValueError(f"职业教育目录无法读取分类：{cells[0]}")
                code, name = match.groups()
                if len(code) == 2:
                    category = name
            else:
                _, code, name = cells
                if not re.fullmatch(r"[0-9]{6}K?", code):
                    raise ValueError(f"职业教育目录专业代码不符合格式：{code}")
            yield level, code, name, category


def read_catalog(folder):
    catalog = []
    for filename, checksum in SOURCES.items():
        path = folder / filename
        if sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError(f"目录文件与已核对的原件不一致：{path}")
        if path.suffix == ".pdf":
            level = "本科" if filename.startswith("undergraduate") else "研究生"
            entries = list(pdf_entries(path, level))
            counts = Counter(len(code.rstrip("TK")) for _, code, *_ in entries)
        else:
            entries = list(vocational_entries(path))
            counts = Counter(level for level, code, *_ in entries if len(code) >= 6)
        if counts != EXPECTED_COUNTS[filename]:
            raise ValueError(f"目录条目数与已核对的原件不一致：{filename} {dict(counts)}")
        catalog.extend(entries)
    keys = {(level, code) for level, code, *_ in catalog}
    if len(keys) != len(catalog) or any(not name or not category for _, _, name, category in catalog):
        raise ValueError("目录中存在重复的学历及代码，或有缺失名称")
    return catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "data/raw/major-catalog")
    parser.add_argument("--check", action="store_true", help="仅检查目录文件，不写数据库")
    args = parser.parse_args()
    entries = read_catalog(args.archive)
    print("目录各学历条目数（含分类）", dict(Counter(level for level, *_ in entries)))
    if not args.check:
        with closing(connect()) as connection:
            result = refresh_major_catalog(connection, entries)
        print("资格组", result["states"], "关联数", result["links"])


if __name__ == "__main__":
    main()
