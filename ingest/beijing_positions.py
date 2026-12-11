"""Map the Beijing civil-service workbook to the shared staging format."""

from io import BytesIO
import re

from openpyxl import load_workbook
import xlrd

from domain.position_rows import positive_count, qualification_groups, source_code, text


REQUIRED = {"职位代码", "单位名称", "职位名称", "招考人数", "学历要求", "专业要求"}


def sheet_rows(data, suffix):
    if suffix == ".xls":
        book = xlrd.open_workbook(file_contents=data)
        for sheet in book.sheets():
            yield sheet.name, (
                (sheet.row_values(i), xlrd.XL_CELL_ERROR in sheet.row_types(i)) for i in range(sheet.nrows)
            )
        return
    book = load_workbook(BytesIO(data), read_only=True)
    try:
        for sheet in book:
            yield sheet.title, (
                ([cell.value for cell in cells], any(cell.data_type in {"f", "e"} for cell in cells))
                for cells in sheet.iter_rows()
            )
    finally:
        book.close()


def map_beijing(fields, source):
    agency = text(fields["单位名称"])
    title = text(fields["职位名称"])
    if not agency or not title:
        raise ValueError("单位名称或职位名称为空")
    code = fields["职位代码"]
    if isinstance(code, (int, float)) and code == int(code) and 100000000 <= code <= 999999999:
        code = str(int(code))
    vacancies = fields["招考人数"]
    if isinstance(vacancies, float) and vacancies.is_integer():
        vacancies = int(vacancies)
    education = text(fields["学历要求"])
    majors = text(fields["专业要求"])
    groups = []
    if majors:
        segments = list(re.finditer(r"(?:^|[\n；;])\s*(本科|研究生|专科|大专|硕士|博士)[：:]\s*", majors))
        if segments and segments[0].start() == 0:
            for index, segment in enumerate(segments):
                end = segments[index + 1].start() if index + 1 < len(segments) else len(majors)
                level = {"大专": "专科"}.get(segment[1], segment[1])
                groups.extend(qualification_groups(level, text(majors[segment.end():end])))
    if not groups:
        groups = qualification_groups(education, majors)
    for number, group in enumerate(groups, 1):
        group.update(
            sequence=number, education_original=education, degree_original=text(fields.get("学位要求")),
            political_status_original=text(fields.get("政治面貌")),
            experience_original=text(fields.get("基层工作经历最低年限")),
            remarks_original=text(fields.get("备注")),
        )
    return {
        "agency_code": None, "agency_name": agency, "agency_type": text(fields.get("机构性质")),
        "job_code": source_code(code, "职位代码"), "title": title, "duties": text(fields.get("职位简介")),
        "vacancies": positive_count(vacancies), "department": text(fields.get("用人部门")),
        "work_location": None, "household_location": None, "qualifications": groups,
        "source": source, "original_fields": fields,
    }


def read_beijing(data, document, suffix):
    records, issues, seen = [], [], set()
    for sheet, rows in sheet_rows(data, suffix):
        headers = None
        for number, (values, invalid) in enumerate(rows, 1):
            source = {**document, "sheet": sheet, "row": number}
            if headers is None:
                names = [re.sub(r"\s+", "", str(value)) if value else "" for value in values]
                if REQUIRED.issubset(names):
                    headers = names
                continue
            if all(value in (None, "") for value in values):
                continue
            fields = {name: value for name, value in zip(headers, values) if name}
            try:
                if invalid:
                    raise ValueError("数据行含公式或 Excel 错误值")
                entry = map_beijing(fields, source)
                key = entry["agency_name"], entry["job_code"]
                if key in seen:
                    raise ValueError("重复的单位及职位代码")
                seen.add(key)
                records.append(entry)
            except ValueError as error:
                issues.append({"source": source, "error": str(error), "original_fields": fields})
        if headers is None:
            issues.append({"source": {**document, "sheet": sheet}, "error": "未识别职位表头"})
    return records, issues
