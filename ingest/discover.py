"""Find candidate recruitment notices on configured official directories."""

import argparse
import json
import re
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

from domain.projects import ROOT, source_config
from ingest.collect_sources import fetch
from ingest.refresh import POSITION_SOURCES, refresh


def discover():
    directories = json.loads((ROOT / "config/source_directories.json").read_text(encoding="utf-8"))
    registered = {source_config(name)["publisher"]["announcement_url"]: name for name in POSITION_SOURCES}
    candidates = {}
    for directory in directories:
        body, final_url, _ = fetch(directory["url"])
        prefix = urlsplit(directory["url"])
        if urlsplit(final_url).netloc != prefix.netloc:
            raise ValueError(f"官方目录跳转到了其他站点 {final_url}")
        for link in BeautifulSoup(body, "html.parser").select("a[href]"):
            title = " ".join(link.stripped_strings)
            if not re.search(directory["include"], title) or re.search(directory["exclude"], title):
                continue
            url, _ = urldefrag(urljoin(final_url, link["href"]))
            target = urlsplit(url)
            if target.scheme != "https" or target.netloc != prefix.netloc or not target.path.startswith(prefix.path):
                continue
            candidates[url] = {"directory": directory["name"], "title": title, "url": url,
                               "registered_source": registered.get(url)}
    return list(candidates.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-registered", action="store_true")
    args = parser.parse_args()
    candidates = discover()
    print(json.dumps(candidates, ensure_ascii=False, indent=2), flush=True)
    if args.refresh_registered:
        registered = sorted({item["registered_source"] for item in candidates if item["registered_source"]})
        if registered:
            refresh(registered, archived_only=False)


if __name__ == "__main__":
    main()
