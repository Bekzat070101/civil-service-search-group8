from pathlib import Path
import re

from database.mysql_positions import major_links
from ingest.import_positions import position_classification


def test_major_links_use_catalog_level_and_exact_name():
    catalog = {("本科", "0301"): "法学类", ("研究生", "0301"): "法学"}
    group = {"major_status": "specified", "education_level": "研究生", "major_original": "0301法学、0301法学类"}
    assert major_links(group, catalog) == ("部分核对", [("研究生", "0301")])
    group = {**group, "education_level": "本科", "major_original": "0301法学类"}
    assert major_links(group, catalog) == ("已核对条目", [("本科", "0301")])


def test_group_with_unresolved_major_preserves_pending_status():
    group = {
        "major_status": "specified", "education_level": "硕士研究生及以上",
        "major_original": "（0779、1004 ）公共卫生与预防医学",
    }
    assert major_links(group, {("研究生", "1004"): "公共卫生与预防医学"}) == ("待核验", [])


def test_beijing_professional_code_after_name_links_to_catalog():
    group = {"major_status": "specified", "education_level": "研究生",
             "major_original": "法学（0301），法律（0351）"}
    assert major_links(group, {("研究生", "0301"): "法学"}) == ("部分核对", [("研究生", "0301")])


def test_position_classification_only_uses_reviewed_source_mapping():
    job = {"original_fields": {"职位属性": "普通职位", "职位层级": "区级机关", "是否组织专业能力测试": "是"}}
    assert position_classification(job, {}) == {"category": None, "rank": None}
    assert position_classification(job, {"position_fields": {"category": "职位属性"}}) == {
        "category": "普通职位", "rank": None,
    }


def test_complete_catalog_resolves_named_and_coded_requirements():
    catalog = {
        ("本科", "030205T"): "政治学、经济学与哲学",
        ("本科", "0301"): "法学类",
        ("研究生", "0301"): "法学",
        ("研究生", "0714"): "统计学",
        ("研究生", "0803"): "光学工程",
    }
    group = {"major_status": "specified", "education_level": "本科及以上",
             "major_original": "政治学、经济学与哲学（０３０２０５Ｔ）；0714统计学、光学工程、0301法学类、0301法学"}
    assert major_links(group, catalog) == ("已核对条目", [
        ("本科", "030205T"), ("研究生", "0714"), ("研究生", "0803"), ("本科", "0301"), ("研究生", "0301"),
    ])


def test_position_search_distinguishes_catalog_and_pending_source_matches():
    from backend.positions import major_match

    row = {"education_level": "研究生", "review_state": "部分核对", "majors": "0714统计学、英语语言文学（050201）",
           "verified_majors": [{"level": "研究生", "name": "统计学", "code": "0714"}],
           "selected_majors": [{"level": "研究生", "name": "统计学", "code": "0714"}]}
    assert major_match(row, "硕士", "0714") == "目录"
    assert major_match(row, "硕士", "050201") == "原文"
    assert major_match(row, "本科", "050201") is None


def test_major_table_matches_approved_fields_and_key():
    ddl = (Path(__file__).resolve().parents[1] / "database/schema.sql").read_text(encoding="utf-8")
    definition = re.search(r"CREATE TABLE `专业` \((.*?)\n\) ENGINE", ddl, flags=re.S)
    assert definition is not None
    table = definition[1]
    assert re.findall(r"^\s*`([^`]+)` ", table, flags=re.M) == ["学历层次", "专业代码", "学科大类", "专业名称"]
    assert "PRIMARY KEY (`学历层次`, `专业代码`)" in table
