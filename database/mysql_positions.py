"""Parameterized writes and source-backed reads for the MySQL position tables."""

from collections import Counter, defaultdict
from contextlib import closing
import os
import re
from unicodedata import normalize

import mysql.connector
from domain.position_rows import major_terms


def connect():
    return mysql.connector.connect(
        host=os.getenv("GROUP8_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("GROUP8_DB_PORT", "3306")),
        user=os.getenv("GROUP8_DB_USER", "root"),
        password=os.getenv("GROUP8_DB_PASSWORD", ""),
        database=os.getenv("GROUP8_DB_NAME", "公务员报考_第8组_开发"),
        connection_timeout=5,
        charset="utf8mb4",
    )


CATALOG_LEVELS = {
    "专科": ("专科",), "仅限大专": ("专科",),
    "本科": ("本科",), "仅限本科": ("本科",),
    "研究生": ("研究生",), "硕士": ("研究生",), "博士": ("研究生",),
    "仅限硕士研究生": ("研究生",), "硕士研究生及以上": ("研究生",),
    "仅限博士研究生": ("研究生",), "博士研究生": ("研究生",),
    "本科及以上": ("本科", "研究生"), "本科或硕士研究生": ("本科", "研究生"),
    "大专及以上": ("专科", "本科", "研究生"),
}
QUALIFICATION_KEY = "(项目名称, 主招录机关地区, 主招录机关名称, 职位代码, 条件序号)"
MAJOR_LINK_INSERT = """
    INSERT INTO 资格专业要求
      (项目名称, 主招录机关地区, 主招录机关名称, 职位代码, 条件序号, 专业学历层次, 专业代码)
    VALUES (%s, %s, %s, %s, %s, %s, %s)
"""


def normalize_major_name(name):
    return re.sub(r"\s+", "", normalize("NFKC", name))


class MajorCatalog:
    def __init__(self, names):
        self.names = {key: normalize_major_name(name) for key, name in names.items()}
        self.keys_by_name = defaultdict(list)
        for key, name in self.names.items():
            self.keys_by_name[name].append(key)
        names_with_separators = [name for name in self.keys_by_name if re.search(r"[、,;]", name)]
        alternatives = map(re.escape, sorted(names_with_separators, key=len, reverse=True))
        self.compound_names = re.compile("|".join(alternatives)) if names_with_separators else None

    def match(self, name, codes, levels):
        normalized = normalize_major_name(name)
        if not codes:
            candidates = [key for key in self.keys_by_name.get(normalized, ()) if key[0] in levels]
            return candidates if len(candidates) == 1 else []
        if not name and len(levels) != 1:
            return []
        matched = []
        for code in codes:
            candidates = [(level, code) for level in levels if (level, code) in self.names
                          and (not name or self.names[(level, code)] == normalized)]
            if len(candidates) != 1:
                return []
            matched.extend(candidates)
        return matched

    def terms(self, original):
        original = normalize("NFKC", original or "")
        # A separator can be an official part of a name, as in 政治学、经济学与哲学.
        if self.compound_names:
            # The splitter leaves these forms intact. It then normalizes them back before matching.
            separators = str.maketrans("、,;", "﹑﹐﹔")
            original = self.compound_names.sub(lambda match: match[0].translate(separators), original)
        for _, name, codes in major_terms(original):
            yield name, codes


def major_links(group, catalog):
    status = group["major_status"]
    if status != "specified":
        return {"unrestricted": "不限", "missing": "未提供"}[status], []
    levels = CATALOG_LEVELS.get(group["education_level"], ())
    original = group["major_original"]
    if not levels or re.search(r"不含|除外|不包括|除[^、，,；;]{1,50}外", original or ""):
        return "待核验", []
    if not isinstance(catalog, MajorCatalog):
        catalog = MajorCatalog(catalog)
    matches = []
    fully_reviewed = True
    for name, codes in catalog.terms(original):
        verified = catalog.match(name, codes, levels)
        matches.extend(verified)
        fully_reviewed &= bool(verified)
    if not matches:
        return "待核验", []
    return ("已核对条目" if fully_reviewed else "部分核对"), list(dict.fromkeys(matches))


def read_major_catalog(cursor, *, lock=False):
    suffix = " FOR SHARE" if lock else ""
    cursor.execute("SELECT 学历层次, 专业代码, 专业名称 FROM 专业" + suffix)
    return MajorCatalog({(level, code): name for level, code, name in cursor.fetchall()})


def refresh_major_catalog(connection, entries):
    """Write the directory and reconcile links without changing official source text."""
    connection.start_transaction()
    try:
        with closing(connection.cursor(buffered=True)) as cursor:
            cursor.executemany("""
                INSERT INTO 专业 (学历层次, 专业代码, 专业名称, 学科大类)
                VALUES (%s, %s, %s, %s) AS incoming
                ON DUPLICATE KEY UPDATE 专业名称 = incoming.专业名称,
                    学科大类 = incoming.学科大类
            """, entries)
            catalog = read_major_catalog(cursor)
            cursor.execute(f"""
                SELECT 项目名称, 主招录机关地区, 主招录机关名称, 职位代码, 条件序号,
                       专业适用学历层次, 专业要求原文, 专业要求状态
                FROM 报考资格 ORDER BY {QUALIFICATION_KEY[1:-1]} FOR UPDATE
            """)
            groups = cursor.fetchall()
            cursor.execute(f"SELECT {QUALIFICATION_KEY[1:-1]}, 专业学历层次, 专业代码 FROM 资格专业要求")
            current = {tuple(row) for row in cursor.fetchall()}
            expected = set()
            states = Counter()
            updates = []
            for *key, level, original, previous in groups:
                status = {"不限": "unrestricted", "未提供": "missing"}.get(previous, "specified")
                state, links = major_links({"education_level": level, "major_original": original,
                                            "major_status": status}, catalog)
                states[state] += 1
                if state != previous:
                    updates.append((state, *key))
                expected.update((*key, *link) for link in links)
            if current - expected:
                cursor.executemany(f"""
                    DELETE FROM 资格专业要求 WHERE {QUALIFICATION_KEY} = (%s,%s,%s,%s,%s)
                    AND 专业学历层次 = %s AND 专业代码 = %s
                """, sorted(current - expected))
            if expected - current:
                cursor.executemany(MAJOR_LINK_INSERT, sorted(expected - current))
            if updates:
                cursor.executemany(f"""
                    UPDATE 报考资格 SET 专业要求状态 = %s WHERE {QUALIFICATION_KEY} = (%s,%s,%s,%s,%s)
                """, updates)
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return {"states": dict(states), "links": len(expected)}


def validate_batch(batch, config):
    publisher = config["publisher"]
    if (batch["schema_version"] != 1 or batch["adapter"] != config["adapter"]
            or batch["announcement_url"] != publisher["announcement_url"]):
        raise ValueError("标准批次版本、来源或解析器与入库配置不一致")
    if batch["issues"] or not batch["positions"]:
        raise ValueError("批次含异常或无有效职位")
    document = batch["document"]
    if not re.fullmatch(r"[0-9a-f]{64}", document["sha256"]):
        raise ValueError("附件哈希无效")
    for job in batch["positions"]:
        source = job["source"]
        if publisher["code"] is not None and (job["agency_code"], job["agency_name"]) != (publisher["code"], publisher["name"]):
            raise ValueError("职位机关超出本批入库配置")
        if (source["sha256"], source["final_url"]) != (document["sha256"], document["final_url"]):
            raise ValueError("职位来源与批次附件不一致")
        if not job["qualifications"]:
            raise ValueError("职位缺少资格组")


def qualification_notes(job, group, *, legacy=False):
    original = job["original_fields"]
    fields = [
        ("学位", group["degree_original"]),
        ("基层工作最低年限原文", group["experience_original"]),
        ("服务基层项目工作经历", original.get("服务基层项目工作经历")),
        ("其它条件", original.get("其它条件")),
    ]
    if legacy:
        fields.extend([
            ("职位类别", original.get("职位类别") or original.get("职位属性")),
            ("职位层级", original.get("职位层级")),
            ("专业能力测试", original.get("是否组织专业能力测试")
             or original.get("是否在面试阶段组织专业能力测试")),
        ])
    fields.append(("备注", group["remarks_original"]))
    return "\n".join(f"{label}：{value}" for label, value in fields if value) or None


def write_position(cursor, project_name, publisher, document, job, catalog):
    key = (project_name, publisher["region"], job["agency_name"], job["job_code"])
    cursor.execute("""
        INSERT INTO 职位
          (项目名称, 主招录机关地区, 主招录机关名称, 职位代码,
           职位名称, 职责, 招录人数, 用人部门, 工作地点, 落户地点, 职位类别, 职位层级)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """, (*key, job["title"], job["duties"], job["vacancies"], job["department"],
          job["work_location"], job["household_location"], job.get("category"), job.get("rank")))
    source = job["source"]
    cursor.execute("""
        INSERT INTO 职位公文 (URL, 主招录机关地区, 主招录机关名称, 职位代码, 工作表)
        VALUES (%s, %s, %s, %s, %s)
    """, (document["final_url"], *key[1:], source["sheet"]))
    for group in job["qualifications"]:
        state, matches = major_links(group, catalog)
        group_key = (*key, group["sequence"])
        months = {"二年": 24, "两年": 24, "无限制": 0}.get(group["experience_original"])
        cursor.execute("""
            INSERT INTO 报考资格
              (项目名称, 主招录机关地区, 主招录机关名称, 职位代码, 条件序号, 学历要求,
               专业适用学历层次, 专业要求原文, 专业要求状态, 政治面貌要求, 基层工作最低月数, 其他资格要求)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (*group_key, group["education_original"], group["education_level"],
              group["major_original"], state, group["political_status_original"], months,
              qualification_notes(job, group)))
        if matches:
            cursor.executemany(MAJOR_LINK_INSERT, [(*group_key, level, code) for level, code in matches])


def import_positions(connection, batch, config):
    validate_batch(batch, config)
    project = config["project"]
    publisher = config["publisher"]
    document = batch["document"]
    project_name = project["name"]
    agencies = {(project["organizer_region"], project["organizer_name"]): None,
                (publisher["region"], publisher["name"]): None}
    agencies.update({(publisher["region"], job["agency_name"]): job["agency_type"] for job in batch["positions"]})
    connection.start_transaction()
    try:
        with closing(connection.cursor(buffered=True)) as cursor:
            catalog = read_major_catalog(cursor, lock=True)
            if not catalog.names:
                raise ValueError("专业表为空，请先运行 python -m ingest.import_major_catalog")
            cursor.executemany("""
                INSERT INTO 机关 (地区, 名称, 性质) VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE 名称 = 名称
            """, [(*identity, kind) for identity, kind in sorted(agencies.items())])
            cursor.execute("""
                INSERT INTO 招录项目
                  (项目名称, 组织机关地区, 组织机关名称, 年度, 报名开始时间, 报名截止时间, 考试类型)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE 项目名称 = 项目名称
            """, (project_name, project["organizer_region"], project["organizer_name"], project["year"],
                  project["signup_start"], project["signup_end"], project["exam_type"]))
            cursor.execute("SELECT 项目名称, 文件校验值 FROM 公文 WHERE URL = %s FOR UPDATE", (document["final_url"],))
            existing = cursor.fetchone()
            if existing and tuple(existing) != (project_name, document["sha256"]):
                raise ValueError("职位表 URL 已存在且内容或项目不同，需核对版本")
            if not existing:
                write_batch(cursor, batch, config, catalog)
            else:
                write_supporting_documents(cursor, config)
                backfill_position_classification(cursor, project_name, publisher["region"], batch["positions"])
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return not existing


def backfill_position_classification(cursor, project, region, positions):
    classifications = []
    remarks = []
    for job in positions:
        key = (project, region, job["agency_name"], job["job_code"])
        category, rank = job.get("category"), job.get("rank")
        if category or rank:
            classifications.append((category, rank, *key))
        for group in job["qualifications"]:
            old = qualification_notes(job, group, legacy=True)
            new = qualification_notes(job, group)
            if old != new:
                remarks.append((new, *key, group["sequence"], old))
    if classifications:
        cursor.executemany("""
            UPDATE 职位 SET 职位类别 = COALESCE(职位类别, %s), 职位层级 = COALESCE(职位层级, %s)
            WHERE (项目名称, 主招录机关地区, 主招录机关名称, 职位代码) = (%s, %s, %s, %s)
              AND (职位类别 IS NULL OR 职位层级 IS NULL)
        """, classifications)
    if remarks:
        cursor.executemany("""
            UPDATE 报考资格 SET 其他资格要求 = %s
            WHERE (项目名称, 主招录机关地区, 主招录机关名称, 职位代码, 条件序号) = (%s, %s, %s, %s, %s)
              AND 其他资格要求 <=> %s
        """, remarks)


def write_batch(cursor, batch, config, catalog):
    project = config["project"]
    publisher = config["publisher"]
    document = batch["document"]
    project_name = project["name"]
    documents = [
        (project["announcement_url"], project_name, project_name + "公告", "招录公告", None,
         project["organizer_region"], project["organizer_name"]),
        (publisher["announcement_url"], project_name, publisher["announcement_title"], "机构职位公告", None,
         publisher["region"], publisher["name"]),
        (document["final_url"], project_name, document["filename"], "职位表", document["sha256"],
         publisher["region"], publisher["name"]),
    ]
    if project["announcement_url"] == publisher["announcement_url"]:
        documents.pop(1)
    for item in documents:
        write_document(cursor, *item)
    write_supporting_documents(cursor, config)
    cursor.execute("""
        UPDATE 招录项目 SET 来源公文URL = %s WHERE 项目名称 = %s AND 来源公文URL IS NULL
    """, (project["announcement_url"], project_name))
    for job in batch["positions"]:
        write_position(cursor, project_name, publisher, document, job, catalog)


def write_document(cursor, url, name, title, kind, digest, region, agency):
    cursor.execute("""
        INSERT INTO 公文 (URL, 项目名称, 标题, 类型, 文件校验值) VALUES (%s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE URL = URL
    """, (url, name, title, kind, digest))
    cursor.execute("SELECT 项目名称, 文件校验值 FROM 公文 WHERE URL = %s", (url,))
    if tuple(cursor.fetchone()) != (name, digest):
        raise ValueError("公文已有不同的项目或归档哈希")
    cursor.execute("""
        INSERT INTO 公文来源 (机关地区, 机关名称, URL) VALUES (%s, %s, %s)
        ON DUPLICATE KEY UPDATE URL = URL
    """, (region, agency, url))


def write_supporting_documents(cursor, config):
    publisher = config["publisher"]
    for item in config.get("supporting_documents", []):
        write_document(cursor, item["url"], config["project"]["name"], item["title"], item["type"],
                       item["sha256"], publisher["region"], publisher["name"])


def read_position(connection, key):
    with closing(connection.cursor(dictionary=True, buffered=True)) as cursor:
        cursor.execute("""
            SELECT * FROM 职位 WHERE (项目名称, 主招录机关地区, 主招录机关名称, 职位代码) = (%s, %s, %s, %s)
        """, key)
        job = cursor.fetchone()
        if job is None:
            return None
        cursor.execute("""
            SELECT * FROM 报考资格
            WHERE (项目名称, 主招录机关地区, 主招录机关名称, 职位代码) = (%s, %s, %s, %s)
            ORDER BY 条件序号
        """, key)
        job["资格组"] = cursor.fetchall()
        cursor.execute("""
            SELECT qp.条件序号, p.学历层次, p.专业代码, p.专业名称
            FROM 资格专业要求 qp JOIN 专业 p
              ON p.学历层次 = qp.专业学历层次 AND p.专业代码 = qp.专业代码
            WHERE (qp.项目名称, qp.主招录机关地区, qp.主招录机关名称, qp.职位代码) = (%s, %s, %s, %s)
            ORDER BY qp.条件序号, p.学历层次, p.专业代码
        """, key)
        majors = cursor.fetchall()
        for qualification in job["资格组"]:
            qualification["已核对专业"] = [major for major in majors if major["条件序号"] == qualification["条件序号"]]
        cursor.execute("""
            SELECT d.URL, d.标题, d.文件校验值, jd.工作表
            FROM 职位公文 jd JOIN 公文 d ON d.URL = jd.URL
            WHERE (d.项目名称, jd.主招录机关地区, jd.主招录机关名称, jd.职位代码) = (%s, %s, %s, %s)
            ORDER BY d.URL
        """, key)
        job["来源"] = cursor.fetchall()
    return job
