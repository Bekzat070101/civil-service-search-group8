"""Convert an archived SAMR XLSX position table into validated staging JSON."""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from xlrd import XLRDError
from ingest.beijing_positions import read_beijing

from domain.position_rows import positive_count, qualification_groups, source_code, text


REQUIRED_COLUMNS = {"部门代码", "部门名称", "职位代码", "招考职位", "招考人数", "学历", "专业"}
HEADER_SIGNATURE = {"部门代码", "职位代码", "招考职位"}


def samr_position(fields, locator):
    agency = text(fields["部门名称"])
    title = text(fields["招考职位"])
    if not agency or not title:
        raise ValueError("部门名称和招考职位均须有值")
    degree = text(fields["学历"])
    groups = qualification_groups(degree, text(fields["专业"]))
    for seq, group in enumerate(groups, start=1):
        group["sequence"] = seq
        group["education_original"] = degree
        group["degree_original"] = text(fields.get("学位"))
        group["political_status_original"] = text(fields.get("政治面貌"))
        group["experience_original"] = text(fields.get("基层工作最低年限"))
        group["remarks_original"] = text(fields.get("备注"))
    return {
        "agency_code": source_code(fields["部门代码"], "部门代码"),
        "agency_name": agency,
        "agency_type": text(fields.get("机构性质")),
        "job_code": source_code(fields["职位代码"], "职位代码"),
        "title": title,
        "duties": text(fields.get("职位简介")),
        "vacancies": positive_count(fields["招考人数"]),
        "department": text(fields.get("用人司局")),
        "work_location": text(fields.get("工作地点")),
        "household_location": text(fields.get("落户地点")),
        "qualifications": groups,
        "source": locator,
        "original_fields": fields,
    }


def read_samr_xlsx(data, document):
    book = load_workbook(BytesIO(data), read_only=True)
    records = []
    issues = []
    seen = {}
    recognized = False
    try:
        for sheet in book:
            headers = None
            for row_number, cells in enumerate(sheet.iter_rows(), start=1):
                values = [cell.value for cell in cells]
                if all(value is None for value in values):
                    continue
                locator = {**document, "sheet": sheet.title, "row": row_number}
                if headers is None:
                    names = [text(value) for value in values]
                    if not HEADER_SIGNATURE.issubset(names):
                        continue
                    named = [name for name in names if name]
                    missing = REQUIRED_COLUMNS.difference(named)
                    if missing or len(named) != len(set(named)):
                        issues.append({"source": locator, "error": f"表头缺列或重名，缺列 {sorted(missing)}"})
                        break
                    headers = names
                    recognized = True
                    continue
                fields = {name: value for name, value in zip(headers, values) if name}
                try:
                    if any(cell.data_type in {"f", "e"} for cell in cells):
                        raise ValueError("数据行含公式或 Excel 错误值，需核对原值")
                    record = samr_position(fields, locator)
                    key = record["agency_code"], record["job_code"]
                    if key in seen:
                        first_row = seen[key]
                        raise ValueError(f"部门代码和职位代码重复，首次出现于 {first_row['sheet']} 第 {first_row['row']} 行")
                except ValueError as error:
                    issues.append({"source": locator, "error": str(error), "original_fields": fields})
                else:
                    seen[key] = locator
                    records.append(record)
    finally:
        book.close()
    if not recognized:
        issues.append({"source": document, "error": "未找到受支持的职位表结构"})
    elif not records:
        issues.append({"source": document, "error": "未读取到有效职位"})
    return records, issues


def parse_archive(manifest_path, attachment_name=None, adapter="samr_xlsx"):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["failures"]:
        raise ValueError("采集清单包含失败项，请使用通过验收的清单")
    candidates = [
        entry for entry in manifest["files"]
        if entry["kind"] == "attachment" and Path(entry["filename"]).suffix.lower() in (
            {".xlsx"} if adapter == "samr_xlsx" else {".xls", ".xlsx"}
        )
        and (attachment_name is None or entry["filename"] == attachment_name)
    ]
    if len(candidates) != 1:
        raise ValueError(f"此解析器需要唯一的 XLSX 附件，当前匹配 {len(candidates)} 项。多份附件时用 --attachment 指定文件名")
    entry = candidates[0]
    digest = entry["sha256"]
    expected_path = Path("objects") / digest
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise ValueError("清单中的 SHA-256 格式无效")
    if Path(entry["path"]) != expected_path:
        raise ValueError("附件路径与内容地址不一致")
    data = (manifest_path.parent.parent / expected_path).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("附件 SHA-256 与采集清单不一致")
    document = {key: entry[key] for key in ("filename", "source_url", "final_url", "sha256")}
    suffix = Path(entry["filename"]).suffix.lower()
    positions, issues = (read_samr_xlsx(data, document) if adapter == "samr_xlsx"
                         else read_beijing(data, document, suffix))
    return {
        "schema_version": 1,
        "adapter": adapter,
        "announcement_url": manifest["announcement_url"],
        "document": document,
        "positions": positions,
        "issues": issues,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="通过验收的采集清单")
    parser.add_argument("--attachment", help="同批次存在多张 XLSX 时指定附件原名")
    parser.add_argument("--adapter", choices=("samr_xlsx", "beijing"), default="samr_xlsx")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() == args.manifest.resolve():
        parser.error("输出不能覆盖采集清单")
    try:
        result = parse_archive(args.manifest, args.attachment, args.adapter)
        encoded = json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n"
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=args.output.parent, delete=False) as temporary:
            temporary.write(encoded.encode("utf-8"))
        try:
            Path(temporary.name).replace(args.output)
        finally:
            Path(temporary.name).unlink(missing_ok=True)
    except (OSError, ValueError, KeyError, BadZipFile, InvalidFileException, XLRDError) as error:
        parser.exit(1, f"解析失败：{error}\n")
    print(f"职位 {len(result['positions'])} 条，异常 {len(result['issues'])} 项。结果 {args.output}")
    return bool(result["issues"])


if __name__ == "__main__":
    raise SystemExit(main())
