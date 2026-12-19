"""Browse the current project with independent, same-group qualification filters."""

from contextlib import closing
import json
import os
import re

from pydantic import BaseModel, Field

from database.mysql_positions import CATALOG_LEVELS, connect, normalize_major_name
from domain.position_rows import major_terms
from domain.projects import PROJECT_ANNOUNCEMENTS, ROOT, source_config


CONFIG = source_config("samr_2027")
PROJECT = CONFIG["project"]["name"]
PUBLISHER = CONFIG["publisher"]
SNAPSHOT = ROOT / "data/staging/positions-preview.json"
DEGREES = {
    "专科": {"专科"}, "本科": {"本科"}, "研究生": {"硕士", "博士"},
    "大专及以上": {"专科", "本科", "硕士", "博士"},
    "仅限本科": {"本科"},
    "仅限博士研究生": {"博士"},
    "本科及以上": {"本科", "硕士", "博士"},
    "本科或硕士研究生": {"本科", "硕士"},
    "仅限硕士研究生": {"硕士"},
    "硕士研究生及以上": {"硕士", "博士"},
}

KEYWORD_ALIASES = {"财会": ("财会", "财务", "会计", "审计"), "网安": ("网安", "网络安全")}
SEARCH_FIELDS = ("title", "department", "code", "duties", "agency")


class MoreFilters(BaseModel, str_strip_whitespace=True):
    agency: str = Field("", max_length=128)
    department: str = Field("", max_length=128)
    agency_type: str = Field("", max_length=64)
    vacancies: int | None = Field(None, ge=1)
    category: str = Field("", max_length=64)
    rank: str = Field("", max_length=64)
    politics: str = Field("", pattern="^(不限|中共党员|共青团员|群众)?$")
    experience: int | None = Field(None, ge=0, le=1200)


def search_terms(keyword):
    return [KEYWORD_ALIASES.get(word, (word,)) for word in keyword.split()]


def mysql_rows(keyword, location, project="", category="", rank="", major=""):
    terms = search_terms(keyword)
    field = "CONCAT_WS(' ', j.职位名称, j.用人部门, j.职位代码, j.职责, j.主招录机关名称)"
    clauses = ["(" + " OR ".join(f"LOCATE(%s, {field}) > 0" for _ in aliases) + ")" for aliases in terms]
    keyword_sql = " AND ".join(clauses) or "TRUE"
    with closing(connect()) as connection, closing(connection.cursor(dictionary=True)) as cursor:
        cursor.execute(f"""
            SELECT j.职位代码 AS code, j.职位名称 AS title, j.用人部门 AS department,
                   j.工作地点 AS location, j.招录人数 AS vacancies, j.职责 AS duties,
                   q.条件序号 AS seq, q.学历要求 AS education, q.专业适用学历层次 AS education_level,
                   q.专业要求原文 AS majors, q.专业要求状态 AS review_state, q.政治面貌要求 AS politics,
                   q.其他资格要求 AS notes, d.URL AS url, jd.工作表 AS sheet,
                   j.项目名称 AS project, j.主招录机关名称 AS agency, j.主招录机关地区 AS region,
                   a.性质 AS agency_type, j.职位类别 AS category, j.职位层级 AS `rank`,
                   p.年度 AS year, p.来源公文URL AS announcement,
                   (SELECT JSON_ARRAYAGG(JSON_OBJECT('level', p2.学历层次,
                               'code', p2.专业代码, 'name', p2.专业名称))
                    FROM 资格专业要求 qp JOIN 专业 p2
                      ON (p2.学历层次, p2.专业代码) = (qp.专业学历层次, qp.专业代码)
                    WHERE (qp.项目名称, qp.主招录机关地区, qp.主招录机关名称, qp.职位代码, qp.条件序号)
                        = (q.项目名称, q.主招录机关地区, q.主招录机关名称, q.职位代码, q.条件序号)
                   ) AS verified_majors,
                   (SELECT JSON_ARRAYAGG(JSON_OBJECT('url', revision.URL, 'title', revision.标题))
                    FROM 职位公文 related JOIN 公文 revision ON revision.URL = related.URL
                    WHERE revision.项目名称 = j.项目名称 AND revision.类型 = '职位更正'
                      AND related.主招录机关地区 = j.主招录机关地区
                      AND related.主招录机关名称 = j.主招录机关名称
                      AND related.职位代码 = j.职位代码) AS revisions
            FROM 职位 j JOIN 报考资格 q USING (项目名称, 主招录机关地区, 主招录机关名称, 职位代码)
            JOIN 职位公文 jd USING (主招录机关地区, 主招录机关名称, 职位代码)
            JOIN 公文 d ON d.URL = jd.URL AND d.项目名称 = j.项目名称 AND d.类型 = '职位表'
            JOIN 招录项目 p ON p.项目名称 = j.项目名称
            JOIN 机关 a ON a.地区 = j.主招录机关地区 AND a.名称 = j.主招录机关名称
            WHERE (%s = '' OR j.项目名称 = %s)
              AND LOCATE(%s, COALESCE(j.工作地点, j.主招录机关地区)) > 0
              AND (%s = '' OR j.职位类别 = %s)
              AND (%s = '' OR j.职位层级 = %s)
              AND (j.招录人数 IS NULL OR j.招录人数 > 0)
              AND {keyword_sql}
            ORDER BY p.年度 DESC, j.项目名称, d.URL, jd.工作表,
                     j.职位代码, j.主招录机关地区, j.主招录机关名称, q.条件序号
        """, (project, project, location, category, category, rank, rank,
              *(term for aliases in terms for term in aliases)))
        rows = cursor.fetchall()
        selected_majors = []
        if major:
            target = normalize_major_name(major)
            cursor.execute("SELECT 学历层次 AS level, 专业代码 AS code, 专业名称 AS name FROM 专业")
            selected_majors = [item for item in cursor.fetchall() if target in
                               (item["code"], normalize_major_name(item["name"]))]
        for row in rows:
            row["verified_majors"] = json.loads(row["verified_majors"] or "[]")
            row["selected_majors"] = selected_majors
        return rows


def required_experience(raw):
    if raw in {"无限制", "不限"}:
        return 0
    match = re.fullmatch(r"(\d+|一|二|两|三|四|五)年(?:以上(?:（含\1年）)?)?", raw or "")
    if not match:
        return None
    years = match[1]
    return 12 * (int(years) if years.isdecimal() else {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5}[years])


def matches_group(row, degree, major, filters=None):
    if degree:
        if degree not in DEGREES.get(row["education"], set()):
            return False
        level = row["education_level"]
        allowed_levels = {degree, "研究生"} if degree in {"硕士", "博士"} else {degree}
        if level in {"专科", "本科", "研究生", "硕士", "博士"} and level not in allowed_levels:
            return False
    if filters:
        if filters.politics:
            raw = row.get("politics")
            if filters.politics == "不限" and raw != "不限":
                return False
            if raw != "不限" and filters.politics not in re.split(r"或|、|，", raw or ""):
                return False
        if filters.experience is not None:
            notes = dict(line.split("：", 1) for line in (row.get("notes") or "").splitlines() if "：" in line)
            required = required_experience(notes.get("基层工作最低年限原文"))
            if required is None or filters.experience < required:
                return False
    return not major or bool(major_match(row, degree, major))


def major_match(row, degree, major):
    if row["review_state"] == "不限":
        return "不限"
    selected_level = "研究生" if degree in {"硕士", "博士"} else degree
    target = normalize_major_name(major)
    if "verified_majors" in row:
        for selected in row.get("selected_majors", ()):
            if target not in (selected["code"], normalize_major_name(selected["name"])):
                continue
            if selected_level and selected["level"] != selected_level:
                continue
            for requirement in row["verified_majors"]:
                if selected["level"] != requirement["level"]:
                    continue
                required_code, selected_code = requirement["code"], selected["code"]
                is_category = len(required_code) == 2 or (
                    selected["level"] in {"本科", "专科"} and len(required_code) == 4
                )
                if required_code == selected_code or (is_category and selected_code.startswith(required_code)):
                    return "目录"
        if row["review_state"] not in {"部分核对", "待核验"}:
            return None
        levels = CATALOG_LEVELS.get(row["education_level"], ())
        if selected_level and levels != (selected_level,):
            return None
    for token, name, codes in major_terms(row["majors"]):
        if "verified_majors" not in row and degree == "本科" and target in {"030101K", "法学"} and name == "法学类":
            return "原文"
        if target in (normalize_major_name(token), normalize_major_name(name)) or target in codes:
            return "原文"
    return None


def list_positions(keyword, location, degree, major, project="", filters=None):
    preview = os.getenv("GROUP8_SOURCE") == "snapshot"
    category, rank = (filters.category, filters.rank) if filters else ("", "")
    rows = (json.loads(SNAPSHOT.read_text(encoding="utf-8")) if preview
            else mysql_rows(keyword, location, project, category, rank, major))
    terms = search_terms(keyword)
    jobs = {}
    advanced = filters if filters and any(
        getattr(filters, name) not in ("", None) for name in MoreFilters.model_fields
    ) else None
    for row in rows:
        source_project = row.get("project", PROJECT)
        region = row.get("region", PUBLISHER["region"])
        agency = row.get("agency", PUBLISHER["name"])
        job_category, job_rank = row.get("category"), row.get("rank")
        if advanced and (
            (advanced.agency and advanced.agency not in agency)
            or (advanced.department and advanced.department not in (row["department"] or ""))
            or (advanced.agency_type and advanced.agency_type not in (row.get("agency_type") or ""))
            or (advanced.vacancies is not None and (row["vacancies"] or 0) < advanced.vacancies)
        ):
            continue
        if preview:
            if "category" not in row:
                notes = dict(line.split("：", 1) for line in (row.get("notes") or "").splitlines() if "：" in line)
                job_category, job_rank = notes.get("职位类别"), notes.get("职位层级")
            search = " ".join(row.get(field) or "" for field in SEARCH_FIELDS)
            if ((project and project != source_project) or location not in (row["location"] or region)
                    or (category and category != job_category) or (rank and rank != job_rank)
                    or not all(any(term in search for term in aliases) for aliases in terms)):
                continue
        key = (source_project, region, agency, row["code"])
        if key not in jobs:
            jobs[key] = {field: row[field] for field in (
                "code", "title", "department", "location", "vacancies", "duties", "url", "sheet"
            )}
            jobs[key].update(key=key, agency=agency, project=source_project, agency_type=row.get("agency_type"),
                             category=job_category, rank=job_rank,
                             announcement=row.get("announcement", PUBLISHER["announcement_url"]),
                             revisions=json.loads(row.get("revisions") or "[]"), groups=[])
        group = {field: row[field] for field in (
            "seq", "education", "education_level", "majors", "review_state", "politics", "notes"
        )}
        group["verified_majors"] = row.get("verified_majors", [])
        group["matched"] = matches_group(row, degree, major, advanced)
        if group["matched"] and major:
            group["major_match"] = major_match(row, degree, major)
        jobs[key]["groups"].append(group)
    return {
        "source": "数据快照" if preview else "MySQL",
        "announcement": PROJECT_ANNOUNCEMENTS.get(project, PUBLISHER["announcement_url"]),
        "jobs": [job for job in jobs.values() if any(group["matched"] for group in job["groups"])],
    }


if __name__ == "__main__":
    rows = mysql_rows("", "")
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    for row in rows:
        row.pop("selected_majors", None)
        row.pop("verified_majors", None)
    SNAPSHOT.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
