import pytest

from ingest.parse_positions import samr_position
from domain.position_rows import qualification_groups


def test_degree_and_major_stay_in_their_original_groups():
    fields = {
        "部门代码": "0012",
        "部门名称": "测试机关",
        "职位代码": "00001",
        "招考职位": "测试职位",
        "招考人数": "2",
        "学历": "本科或硕士研究生",
        "专业": "本科：0301法学类； 研究生：0301法学、0351法律",
    }
    source = {"sheet": "职位表", "row": 7}
    record = samr_position(fields, source)
    assert (record["agency_code"], record["job_code"], record["vacancies"]) == ("0012", "00001", 2)
    assert record["source"] == source
    assert record["original_fields"] == fields
    assert [
        (group["sequence"], group["education_level"], group["education_original"], group["major_original"])
        for group in record["qualifications"]
    ] == [
        (1, "本科", "本科或硕士研究生", "0301法学类"),
        (2, "研究生", "本科或硕士研究生", "0301法学、0351法律"),
    ]


def test_unrestricted_major_and_missing_major_are_distinct():
    assert qualification_groups("本科", "不限")[0]["major_status"] == "unrestricted"
    assert qualification_groups("本科", None)[0]["major_status"] == "missing"


def test_unrecognized_major_sections_require_review():
    with pytest.raises(ValueError, match="专业分段"):
        qualification_groups("本科及以上", "本科：0301法学类；博士：0301法学")
