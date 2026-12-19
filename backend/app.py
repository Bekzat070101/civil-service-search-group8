import json
from datetime import date
from urllib.parse import urlencode
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from mysql.connector import Error
from pydantic import BaseModel, Field, StringConstraints
from backend.policy import answer_policy
from backend.policy import GeneratorUnavailable
from backend.job_intent import suggest_filters
from backend.health import readiness
from backend.auth import router as account_router
from backend.chat import router as chat_router
from backend.conversations import router as conversations_router
from backend.policy_model import select_excerpts, verify_excerpts
from backend.positions import MoreFilters, list_positions
from domain.projects import PROJECTS, PROJECT_ANNOUNCEMENTS
from backend.profiles import router as profile_router
from backend.demo.workflow import Filters, run_query
from retrieval.hybrid import search as retrieve_documents
from retrieval.services import VectorUnavailable

WEB = Path(__file__).resolve().parents[1] / "web"
templates = Jinja2Templates(directory=WEB)

app = FastAPI(title="公考查 · 公务员职位库")
app.mount("/static", StaticFiles(directory=WEB / "static"), name="static")
app.include_router(profile_router)
app.include_router(account_router)
app.include_router(chat_router)
app.include_router(conversations_router)


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith(("/api/account/", "/api/profile", "/api/conversations")):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/health/live", include_in_schema=False)
def live():
    return {"status": "live"}


@app.get("/health/ready", include_in_schema=False)
def ready():
    checks = readiness()
    return JSONResponse(checks, status_code=200 if all(checks.values()) else 503)


class PositionFilters(MoreFilters):
    keyword: str = Field("", max_length=100)
    location: str = Field("", max_length=100)
    degree: str = Field("", pattern="^(专科|本科|硕士|博士)?$")
    major: str = Field("", max_length=100)
    project: str = Field("", max_length=128)


class PolicyQuestion(BaseModel):
    project: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class JobRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


@app.post("/api/positions/suggest")
def position_suggestion(body: JobRequest):
    try:
        return {"filters": suggest_filters(body.question)}
    except GeneratorUnavailable as error:
        raise HTTPException(503, "条件识别暂不可用，可以直接填写筛选条件。") from error


@app.get("/api/positions")
def positions(filters: Annotated[PositionFilters, Query()]):
    try:
        return list_positions(filters.keyword, filters.location, filters.degree, filters.major, filters.project, filters)
    except (Error, OSError, ValueError) as error:
        raise HTTPException(503, "职位库暂时无法读取，请检查数据配置。") from error


@app.get("/")
def home(request: Request, view: str = ""):
    if view == "saved":
        return position_page(request, view)
    return templates.TemplateResponse(request, "chat.html", {"active": "chat", "projects": PROJECTS})


@app.get("/positions")
def position_page(request: Request, view: str = ""):
    active = "saved" if view == "saved" else "positions"
    return templates.TemplateResponse(request, "index.html", {"active": active, "projects": PROJECTS})


# The announcement directory also covers regions without imported position tables.
NOTICES = sorted(json.loads((WEB.parent / "config/announcements.json").read_text(encoding="utf-8")),
                 key=lambda item: item["published"], reverse=True)
PAGE_SIZE = 10


@app.get("/api/announcements")
def announcements():
    return NOTICES


@app.get("/announcements")
def notice_page(request: Request, year: str = "", region: str = "", series: str = "",
                start: str = "", end: str = "", page: int = Query(1, ge=1)):
    filters = {"year": year, "region": region, "series": series}
    options = {key: sorted({row[key] for row in NOTICES}, reverse=key == "year") for key in filters}
    options["region"].sort(key=lambda value: value != "全国")
    error = ""
    try:
        start = date.fromisoformat(start).isoformat() if start else ""
        end = date.fromisoformat(end).isoformat() if end else ""
        if start and end and start > end:
            error = "开始日期不能晚于结束日期，请调整时间范围。"
    except ValueError:
        error = "请输入有效的发布日期。"
    rows = [row for row in NOTICES if not error
            and all(not value or row[key] == value for key, value in filters.items())
            and (not start or row["published"] >= start) and (not end or row["published"] <= end)]
    pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages)
    params = {k: v for k, v in dict(filters, start=start, end=end).items() if v}
    links = {n: "?" + urlencode(dict(params, page=n)) for n in range(1, pages + 1)}
    return templates.TemplateResponse(request, "announcements.html", {
        "active": "announcements", "options": options, "filters": filters,
        "start": start, "end": end, "error": error, "total": len(rows),
        "rows": rows[(page - 1) * PAGE_SIZE:page * PAGE_SIZE], "links": links, "page": page,
    })


@app.get("/documents")
def documents(request: Request, view: Literal["search", "answer"] = "search"):
    return templates.TemplateResponse(request, "documents.html", {
        "active": "documents", "projects": PROJECTS, "policy_view": view == "answer",
    })


@app.get("/profile")
def profile_page(request: Request):
    return templates.TemplateResponse(request, "profile.html", {"active": "profile", "projects": PROJECTS})


@app.post("/api/policy/answer")
def policy_answer(body: PolicyQuestion):
    if body.project not in PROJECT_ANNOUNCEMENTS:
        raise HTTPException(404, "未找到该招录项目")
    try:
        return answer_policy(body.question, body.project, select_excerpts, verify_excerpts)
    except (OSError, ValueError) as error:
        raise HTTPException(503, "公文索引暂不可用") from error


@app.get("/api/documents")
def search_documents(q: str = Query(min_length=2, max_length=200),
                     project: str = Query(min_length=1, max_length=128),
                     limit: int = Query(5, ge=1, le=20),
                     mode: Literal["keyword", "semantic", "hybrid"] = "keyword"):
    if project not in PROJECT_ANNOUNCEMENTS:
        raise HTTPException(404, "未找到该招录项目")
    try:
        return retrieve_documents(q.strip(), project, mode, limit)
    except VectorUnavailable as error:
        raise HTTPException(503, "语义索引暂不可用，可以切换到关键词检索。") from error
    except (OSError, ValueError) as error:
        raise HTTPException(503, "公文索引暂不可用") from error


@app.post("/api/search")
def search(filters: Filters):
    return run_query(filters)
