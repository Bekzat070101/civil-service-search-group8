"""离线工程样例。两项只读工具的执行顺序固定，可用作未来 Agent 的对照。"""
import json
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parent


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    location: str = Field(min_length=1, max_length=80)
    degree: str = Field(min_length=1, max_length=80)
    major: str = Field(min_length=1, max_length=120)


def search_positions(row, filters):
    if row["location"] != filters.location:
        return []
    return [group["seq"] for group in row["groups"]
            if group["degree"] == filters.degree and group["major"] == filters.major]


def get_evidence(row):
    return {"source": "fixtures.json", "locator": "groups", "text": row["evidence"]}


def run_query(filters):
    row = json.loads((ROOT / "fixtures.json").read_text(encoding="utf-8"))
    matches = search_positions(row, filters)
    result = {"mode": "离线虚构样例", "trace_id": uuid4().hex,
              "tools": ["search_positions"], "candidates": [], "evidence": []}
    if matches:
        result["tools"].append("get_evidence")
        key = [row[field] for field in ("project", "agency_region", "agency", "code")]
        result["candidates"].append({"key": key, "title": row["title"], "groups": matches})
        result["evidence"].append(get_evidence(row))
    return result
