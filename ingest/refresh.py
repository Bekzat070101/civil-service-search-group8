"""Refresh registered position sources through the existing validated import path."""

import argparse
from contextlib import closing
from hashlib import sha256
import json

from database.mysql_positions import connect
from domain.projects import ROOT, source_config
from ingest.collect_sources import NO_ATTACHMENTS, collect
from ingest.import_positions import import_mapped_positions
from ingest.parse_positions import parse_archive


# Only reviewed adapters and their corresponding public file formats are activated.
POSITION_SOURCES = {
    "samr_2027": ("samr-2027", "samr_xlsx", (".xlsx",)),
    "beijing_2026": ("beijing-2026", "beijing", (".xlsx", ".pdf")),
    "beijing_2027": ("beijing-2027", "beijing", (".xls", ".docx")),
}


def get_manifest(root, url, suffixes, archived_only):
    if archived_only:
        candidates = []
        for path in (root / "manifests").glob("*.json"):
            payload = json.loads(path.read_text(encoding="utf-8"))
            failures = payload["failures"]
            if not suffixes:
                failures = [item for item in failures if item != {"url": url, "error": NO_ATTACHMENTS}]
            if payload["announcement_url"] == url and payload["files"] and not failures:
                formats = {item["filename"].rsplit(".", 1)[-1].lower() for item in payload["files"]}
                if all(suffix[1:] in formats for suffix in suffixes):
                    candidates.append((max(row["fetched_at"] for row in payload["files"]), path))
        if not candidates:
            raise ValueError(f"未找到通过采集的归档 {url}")
        return max(candidates)[1]
    path, result = collect(url, root, suffixes)
    if result["failures"] or not result["files"]:
        raise ValueError(f"采集失败，检查 {path}")
    return path


def refresh(sources, archived_only):
    root = ROOT / "data" / "raw"
    with closing(connect()) as db:
        for name in sources:
            folder, adapter, suffixes = POSITION_SOURCES[name]
            config = source_config(name)
            manifest = get_manifest(root / folder, config["publisher"]["announcement_url"], suffixes, archived_only)
            batch = parse_archive(manifest, adapter=adapter)
            if batch["issues"]:
                raise ValueError(f"{name} 有 {len(batch['issues'])} 个解析问题，检查 {manifest}")
            archived = {row["final_url"]: row["sha256"] for row in json.loads(
                manifest.read_text(encoding="utf-8")
            )["files"]}
            for item in config.get("supporting_documents", []):
                expected = item["sha256"]
                if (archived.get(item["url"]) != expected
                        or sha256((root / folder / "objects" / expected).read_bytes()).hexdigest() != expected):
                    raise ValueError(f"归档与已核对公文不一致 {item['url']}")
            imported = import_mapped_positions(db, batch, config)
            print(f"{name} · {len(batch['positions'])} 个职位 · {'已入库' if imported else '相同版本已入库'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", action="append", choices=POSITION_SOURCES)
    parser.add_argument("--archived-only", action="store_true")
    parser.add_argument("--with-central", action="store_true", help="同时归档国考总公告")
    parser.parse_args()
    args = parser.parse_args()
    refresh(args.source or POSITION_SOURCES, args.archived_only)
    if args.with_central:
        config = source_config("samr_2027")
        get_manifest(ROOT / "data/raw/central-2027", config["project"]["announcement_url"], (), args.archived_only)


if __name__ == "__main__":
    main()
