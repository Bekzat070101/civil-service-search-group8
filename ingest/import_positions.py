"""Load a reviewed position batch or query a complete MySQL position key."""

import argparse
from contextlib import closing
import json
from pathlib import Path

from mysql.connector import Error

from database.mysql_positions import connect, import_positions, read_position
from domain.position_rows import text


def position_classification(job, config):
    fields = config.get("position_fields", {})
    return {name: text(job["original_fields"].get(fields.get(name))) for name in ("category", "rank")}


def import_mapped_positions(connection, batch, config):
    positions = [{**job, **position_classification(job, config)} for job in batch["positions"]]
    return import_positions(connection, {**batch, "positions": positions}, config)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    load = actions.add_parser("load", help="将通过校验的标准批次事务入库")
    load.add_argument("batch", type=Path)
    load.add_argument("--config", type=Path, required=True)
    show = actions.add_parser("show", help="用完整职位键查询职位、资格和来源")
    show.add_argument("project")
    show.add_argument("agency_region")
    show.add_argument("agency_name")
    show.add_argument("job_code")
    args = parser.parse_args()

    try:
        with closing(connect()) as connection:
            if args.action == "load":
                batch = json.loads(args.batch.read_text(encoding="utf-8"))
                config = json.loads(args.config.read_text(encoding="utf-8"))
                imported = import_mapped_positions(connection, batch, config)
                print(f"已导入 {len(batch['positions'])} 个职位。" if imported else "相同职位表已入库。")
            else:
                key = (args.project, args.agency_region, args.agency_name, args.job_code)
                result = read_position(connection, key)
                if result is None:
                    parser.exit(1, "未找到职位。\n")
                print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    except (Error, OSError, ValueError, KeyError) as error:
        parser.exit(1, f"操作失败：{error}\n")


if __name__ == "__main__":
    main()
