"""Read-only, bounded recruitment queries for the chat assistant."""
from collections import Counter
from contextlib import closing
from typing import Literal

from fastapi import HTTPException
from pydantic import ConfigDict, Field

from backend.positions import MoreFilters, list_positions
from backend.profiles import get_profile
from database.mysql_positions import connect
from domain.projects import PROJECTS

PROJECT_NAMES = {entry["label"]: entry["project"] for entry in PROJECTS}
LABELS = {name: label for label, name in PROJECT_NAMES.items()}


class JobQuery(MoreFilters):
    model_config = ConfigDict(extra="forbid")
    keyword: str = Field("", max_length=100, description="具体职责词或单个职位代码，勿填公务员、职位等泛词")
    location: str = Field("", max_length=100, description="工作地点，如北京，海淀")
    degree: Literal["", "专科", "本科", "硕士", "博士"] = ""
    major: str = Field("", max_length=100, description="专业全名或专业代码")
    project: str = Field("", json_schema_extra={"enum": ["", *PROJECT_NAMES]})
    politics: Literal["", "不限", "中共党员", "共青团员", "群众"] = Field(
        "", description="仅当要求岗位不限政治面貌时填不限，未提及时留空")
    use_profile: bool = Field(False, description="用户主动要求根据我的资料推荐时使用")
    favorites: bool = Field(False, description="只看当前账号收藏时使用")
    limit: int = Field(5, ge=1, le=10, description="展示前几条，统计始终覆盖全部匹配职位")


TOOL = {"type": "function", "function": {
    "name": "search_positions",
    "description": (
        "查询本地职位、统计、排序、看岗位详情、比较、按个人资料推荐，不操作收藏。"
        "按招录人数降序。一个查询内条件取交集。比较不同机关或职位时分别调用。"
        "agency为机关名，department为用人部门，vacancies为最低人数，experience为已有基层经历月数。"
        "只填明确条件，未提及的字段省略。国考仅覆盖2027市场监管总局，京考覆盖2026和2027。"
    ),
    "parameters": JobQuery.model_json_schema(),
}}


def profile_filters(query, account):
    profile = get_profile(account)
    degree = query.degree or profile["degree"] or ""
    level = "研究生" if degree in ("硕士", "博士") else degree
    codes = [m["code"] for m in profile["majors"] if m["level"] == level]
    if len(codes) > 1 and not query.major:
        raise HTTPException(400, "资料中有多个专业，请指定其中一个专业。")
    return JobQuery.model_validate({
        **query.model_dump(), "degree": degree,
        "location": query.location or profile["preferred_region"] or "",
        "major": query.major or (codes[0] if codes else ""),
    })


def favorite_keys(account):
    with closing(connect()) as db, closing(db.cursor()) as cursor:
        cursor.execute("SELECT 项目名称, 主招录机关地区, 主招录机关名称, 职位代码 FROM 职位收藏 WHERE 账号=%s",
                       (account,))
        return set(cursor.fetchall())


def search_positions(query, account):
    if query.project and query.project not in PROJECT_NAMES:
        raise HTTPException(400, "职位库目前收录 2027 国考市场监管总局和 2026、2027 京考。")
    if (query.use_profile or query.favorites) and not account:
        raise HTTPException(401, "请先登录，再使用个人资料或账号收藏查岗。")
    if query.use_profile:
        query = profile_filters(query, account)
    result = list_positions(query.keyword, query.location, query.degree, query.major,
                            PROJECT_NAMES.get(query.project, ""), query)
    jobs = result["jobs"]
    if query.favorites:
        keys = favorite_keys(account)
        jobs = [job for job in jobs if tuple(job["key"]) in keys]
    jobs.sort(key=lambda job: job["vacancies"] or 0, reverse=True)
    conditions = query.model_dump(exclude_defaults=True, exclude_none=True, exclude={"limit"})
    rows = []
    for job in jobs[:query.limit]:
        groups = [{field: group[field] for field in ("education", "majors", "politics", "notes", "review_state")}
                  for group in job["groups"] if group["matched"]]
        rows.append({
            "project": LABELS.get(job["project"], job["project"]),
            **{field: job[field] for field in ("agency", "department", "title", "code", "location", "vacancies")},
            "duties": (job["duties"] or "")[:300], "groups": groups,
        })
    distribution = Counter(LABELS.get(job["project"], job["project"]) for job in jobs)
    return {"distribution": distribution, "source": result["source"], "filters": conditions, "count": len(jobs),
            "vacancies": sum(job["vacancies"] or 0 for job in jobs),
            "unknown": sum(job["vacancies"] is None for job in jobs), "jobs": rows}


def format_result(result):
    labels = {"project": "项目", "keyword": "关键词", "location": "地区", "degree": "学历",
              "major": "专业", "politics": "政治面貌", "vacancies": "最低人数", "agency": "机关",
              "experience": "基层经历（月）", "department": "部门", "agency_type": "机构性质",
              "rank": "层级", "category": "类别", "favorites": "我的收藏", "use_profile": "我的资料"}
    filters = " · ".join(labels[k] if v is True else f"{labels[k]}：{v}"
                         for k, v in result["filters"].items()) or "全部项目"
    lines = [f'{result["source"]} · {filters}',
             f'匹配 {result["count"]} 个职位，已公布招录人数合计 {result["vacancies"]} 人。']
    if result["unknown"]:
        lines.append(f'另有 {result["unknown"]} 个职位未公布人数。')
    if len(result["jobs"]) < result["count"]:
        lines.append(f'按招录人数展示前 {len(result["jobs"])} 个职位')
    for i, job in enumerate(result["jobs"], 1):
        count = f'{job["vacancies"]} 人' if job["vacancies"] is not None else "人数待核验"
        lines.append(f'{i}. {job["project"]} · {job["agency"]} · {job["title"]} · {count} · 职位代码 {job["code"]}')
    return "\n".join(lines)
