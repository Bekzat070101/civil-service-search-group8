"""Validation and qualification grouping shared by position table adapters."""

import re
from unicodedata import normalize


def text(value):
    if value is None:
        return None
    return str(value).strip() or None


def qualification_groups(degree, major):
    def group(level, major_text):
        if major_text in {"不限", "专业不限", "无限制"}:
            status = "unrestricted"
        elif major_text:
            status = "specified"
        else:
            status = "missing"
        return {"education_level": level, "major_original": major_text, "major_status": status}

    if major:
        sections = re.fullmatch(r"本科[：:]\s*(.+?)[；;]\s*研究生[：:]\s*(.+)", major, flags=re.S)
        if sections:
            return [group("本科", text(sections[1])), group("研究生", text(sections[2]))]
        if re.match(r"(?:本科|研究生)[：:]", major):
            raise ValueError("专业分段格式发生变化，须核验学历与专业的对应关系")
    return [group(degree, major)]


def positive_count(value):
    count = text(value)
    if count is None or not re.fullmatch(r"[0-9]+", count) or int(count) < 1:
        raise ValueError("招考人数须为正整数")
    return int(count)


def source_code(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9A-Za-z]+", value.strip()):
        raise ValueError(f"{field}须为文本代码，无法确认前导零时需人工核对")
    return value.strip()


def major_terms(original):
    """Read code-before-name and name-before-code entries without splitting code groups."""
    for term in re.split(r"[、，,；;\n](?![^（(]*[）)])", original or ""):
        term = term.strip()
        if not term:
            continue
        value = normalize("NFKC", term)
        suffix = re.fullmatch(r"(.+?)\(\s*([0-9]+[A-Z]*)\s*\)", value)
        prefix = re.fullmatch(r"([0-9]+[A-Z]*)\s*(\D.*)", value)
        group = re.fullmatch(r"\(([0-9A-Z、,\s]+)\)\s*(.+)", value)
        if re.fullmatch(r"[0-9]+[A-Z]*", value):
            yield term, "", (value,)
        elif suffix:
            yield term, suffix[1].strip(), (suffix[2],)
        elif prefix:
            yield term, prefix[2].strip(), (prefix[1],)
        elif group:
            yield term, group[2].strip(), tuple(re.findall(r"[0-9]+[A-Z]*", group[1]))
        else:
            yield term, value, ()
