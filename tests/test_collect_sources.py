from email.message import Message
from hashlib import sha256
import json
from unittest.mock import MagicMock
from urllib.error import HTTPError

from ingest import collect_sources


def test_archives_originals_once_and_records_failed_attachment(tmp_path, monkeypatch):
    announcement = "https://official.example/notice/index.html"
    sheet = "https://official.example/notice/jobs.xlsx?version=1"
    mirror = "https://official.example/copy.xlsx"
    missing = "https://official.example/notice/missing.pdf"
    html = (
        b'<a href="jobs.xlsx?version=1#download">Jobs</a>'
        b'<a href="/copy.xlsx">Mirror</a>'
        b'<a href="missing.pdf">Missing</a>'
    )
    data = b"example spreadsheet bytes"
    responses = {announcement: html, sheet: data, mirror: data}
    headers = Message()
    headers["Content-Type"] = "application/octet-stream"

    def fetch(url):
        if url == missing:
            raise HTTPError(url, 404, "Not found", headers, None)
        return responses[url], url, headers

    monkeypatch.setattr(collect_sources, "fetch", fetch)
    first_manifest, first = collect_sources.collect(announcement, tmp_path)
    second_manifest, second = collect_sources.collect(announcement, tmp_path)

    assert first_manifest != second_manifest
    assert json.loads(first_manifest.read_text(encoding="utf-8")) == first
    assert [record["source_url"] for record in first["files"]] == [announcement, sheet, mirror]
    notice, original, copy = first["files"]
    assert (tmp_path / notice["path"]).read_bytes() == html
    assert (tmp_path / original["path"]).read_bytes() == data
    assert original["sha256"] == sha256(data).hexdigest()
    assert original["path"] == copy["path"] == second["files"][1]["path"]
    assert len(list((tmp_path / "objects").iterdir())) == 2
    assert first["failures"] == second["failures"]
    assert first["failures"][0]["url"] == missing


def test_fetch_encodes_unicode_url_without_reencoding_existing_escapes(monkeypatch):
    open_url = MagicMock()
    monkeypatch.setattr(collect_sources, "urlopen", open_url)

    collect_sources.fetch("https://official.example/%E8%A1%A8.xlsx?fileName=职位表.xlsx&version=1")

    request = open_url.call_args.args[0]
    assert request.full_url == (
        "https://official.example/%E8%A1%A8.xlsx"
        "?fileName=%E8%81%8C%E4%BD%8D%E8%A1%A8.xlsx&version=1"
    )
