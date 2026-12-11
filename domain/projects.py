"""Canonical project metadata shared by data import, search and the website."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_CONFIGS = ROOT / "config" / "sources"


def source_config(name):
    return json.loads((SOURCE_CONFIGS / f"{name}_import.json").read_text(encoding="utf-8"))


def registered_projects():
    projects = {}
    for path in sorted(SOURCE_CONFIGS.glob("*_import.json")):
        project = json.loads(path.read_text(encoding="utf-8"))["project"]
        entry = {
            "project": project["name"],
            "url": project["announcement_url"],
            "year": project["year"],
            "label": project.get("label", project["name"]),
            "exam_type": project["exam_type"],
        }
        if projects.setdefault(entry["project"], entry) != entry:
            raise ValueError(f"招录项目配置冲突：{entry['project']}")
    return sorted(projects.values(), key=lambda item: (-item["year"], item["exam_type"] != "国考", item["label"]))


PROJECTS = registered_projects()
PROJECT_ANNOUNCEMENTS = {entry["project"]: entry["url"] for entry in PROJECTS}
