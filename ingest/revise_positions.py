"""Apply reviewed title, duty, location or vacancy corrections in one transaction."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from mysql.connector import Error

from database.mysql_positions import connect

FIELDS = {
    "title": "职位名称", "duties": "职责", "location": "工作地点", "vacancies": "招录人数",
}


def apply_correction(db, notice):
    project, url, digest = (notice[name] for name in ("project", "url", "sha256"))
    changes = notice["changes"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or urlsplit(url).scheme != "https" or not changes:
        raise ValueError("更正须包含官方 HTTPS 地址、归档哈希和逐职位清单")
    encoded = json.dumps(changes, ensure_ascii=False, sort_keys=True)
    db.start_transaction()
    try:
        with closing(db.cursor(buffered=True)) as cursor:
            cursor.execute("SELECT 项目名称 FROM 招录项目 WHERE 项目名称 = %s FOR UPDATE", (project,))
            if not cursor.fetchone():
                raise ValueError("更正所指项目不存在")
            cursor.execute("SELECT 项目名称, 文件校验值, 正文, 类型 FROM 公文 WHERE URL = %s FOR UPDATE", (url,))
            existing = cursor.fetchone()
            if existing:
                if tuple(existing) != (project, digest, encoded, "职位更正"):
                    raise ValueError("该公文 URL 对应不同的更正内容")
            else:
                cursor.execute("""
                    INSERT INTO 公文 (URL, 项目名称, 标题, 类型, 正文, 文件校验值)
                    VALUES (%s, %s, %s, '职位更正', %s, %s)
                """, (url, project, notice["title"], encoded, digest))
                for change in changes:
                    write_change(cursor, project, url, change)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    return existing is None


def write_change(cursor, project, url, change):
    key = (project, change["region"], change["agency"], change["code"])
    old, new = change["expected"], change["replace"]
    if not new or old.keys() != new.keys() or not new.keys() <= FIELDS.keys():
        raise ValueError("更正必须逐字段注明旧值和新值")
    if "vacancies" in new and (type(new["vacancies"]) is not int or new["vacancies"] < 0):
        raise ValueError("更正的招录人数须为非负整数")
    columns = [FIELDS[name] for name in new]
    where = "(项目名称, 主招录机关地区, 主招录机关名称, 职位代码) = (%s, %s, %s, %s)"
    cursor.execute(f"SELECT {', '.join(columns)} FROM 职位 WHERE {where} FOR UPDATE", key)
    current = cursor.fetchone()
    if current != tuple(old[name] for name in new):
        raise ValueError(f"职位 {change['code']} 不存在或旧值已经变化")
    assignments = ", ".join(f"{column} = %s" for column in columns)
    cursor.execute(f"UPDATE 职位 SET {assignments} WHERE {where}", (*new.values(), *key))
    cursor.execute("INSERT INTO 职位公文 (URL, 主招录机关地区, 主招录机关名称, 职位代码) VALUES (%s, %s, %s, %s)",
                   (url, *key[1:]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notice", type=Path)
    args = parser.parse_args()
    try:
        notice = json.loads(args.notice.read_text(encoding="utf-8"))
        with closing(connect()) as db:
            result = apply_correction(db, notice)
        print("更正已生效。" if result else "相同更正已处理。")
    except (Error, OSError, KeyError, ValueError) as error:
        parser.exit(1, f"更正失败：{error}\n")


if __name__ == "__main__":
    main()
