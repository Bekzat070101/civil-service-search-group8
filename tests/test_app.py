from fastapi.testclient import TestClient
from bs4 import BeautifulSoup
from backend.app import app
from domain.projects import PROJECT_ANNOUNCEMENTS

client = TestClient(app)
base = {"location": "杭州", "degree": "本科", "major": "统计学"}


def test_page():
    home = BeautifulSoup(client.get("/").text, "html.parser")
    assert "考公查AI助手" in home.select_one(".assistant-name").get_text()
    assert home.h1.get_text() == "读懂招考政策，找准报考方向"
    assert len(home.select(".examples button")) == 3
    assert "职位条件核对" in client.get("/positions").text
    assert client.get("/?view=saved").text.count('id="filters"') == 1


def test_pages_share_navigation_and_project_catalog():
    expected_navigation = ["/", "/positions", "/documents", "/announcements", "/positions?view=saved", "/profile"]
    for url in expected_navigation:
        page = BeautifulSoup(client.get(url).text, "html.parser")
        links = page.select('header nav > a, #personal a')
        assert [link["href"] for link in links] == expected_navigation
        assert [link["href"] for link in links if link.get("aria-current") == "page"] == [url]
        assert not page.select("nav.main-nav details")
        if url not in {"/", "/profile", "/announcements"}:
            assert {item["value"] for item in page.select('select[name="project"] option[value]') if item["value"]} == set(PROJECT_ANNOUNCEMENTS)


def test_evidence_and_trace():
    data = client.post("/api/search", json=base).json()
    assert data["candidates"][0]["groups"] == [1]
    assert len(data["candidates"][0]["key"]) == 4
    assert data["evidence"][0]["source"] == "fixtures.json"
    assert data["tools"] == ["search_positions", "get_evidence"]


def test_cross_group():
    response = client.post("/api/search", json={**base, "major": "计算机科学与技术"})
    assert response.json()["candidates"] == []


def test_required_fields():
    assert client.post("/api/search", json={"location": "杭州"}).status_code == 422


def test_real_table_filter_keeps_degree_and_major_together():
    from backend.positions import matches_group

    group = {"education": "本科或硕士研究生", "education_level": "研究生",
             "majors": "0301法学、0351法律", "review_state": "已核对条目"}
    assert matches_group(group, "硕士", "法律")
    assert matches_group(group, "硕士", "0351")
    assert not matches_group(group, "本科", "法律")
    assert not matches_group(group, "博士", "法律")


def test_advanced_filters_use_same_qualification_group():
    from backend.positions import MoreFilters, matches_group

    row = {
        "education": "本科及以上", "education_level": "研究生", "majors": "法律（0351）",
        "review_state": "已核对条目", "politics": "中共党员或共青团员",
        "notes": "基层工作最低年限原文：两年以上（含两年）",
    }
    filters = MoreFilters(experience=24, politics="共青团员")
    assert matches_group(row, "硕士", "法律", filters)
    assert not matches_group(row, "本科", "法律", filters)
    assert not matches_group(row, "硕士", "法律", MoreFilters(experience=23))
    assert not matches_group(row, "硕士", "法律", MoreFilters(politics="群众"))


def test_positions_api_parses_base_and_advanced_filters(monkeypatch):
    import backend.app as api

    def search(keyword, location, degree, major, project, filters):
        assert (keyword, degree, filters.vacancies, filters.experience) == ("审计", "硕士", 2, 0)
        return {"jobs": []}

    monkeypatch.setattr(api, "list_positions", search)
    response = client.get("/api/positions", params={
        "keyword": "审计", "degree": "硕士", "vacancies": 2, "experience": 0,
    })
    assert response.status_code == 200
    assert client.get("/api/positions", params={"vacancies": 0}).status_code == 422


def test_guest_state_and_favorite_requires_session():
    visitor = TestClient(app)
    assert visitor.get("/api/account/state").json() == {"account": None, "favorites": []}
    body = {"key": ["项目", "地区", "机关", "001"], "saved": True}
    assert visitor.put("/api/account/favorite", json=body).status_code == 401


def test_registration_requires_valid_name_and_password():
    visitor = TestClient(app)
    for name, password in [("ab", "twelve-chars"), ("team-a", "short")]:
        result = visitor.post("/api/account/register", json={"account": name, "password": password})
        assert result.status_code == 422


def test_reject_stale_favorite_after_account_switch(monkeypatch):
    import backend.auth as auth

    monkeypatch.setattr(auth, "account_for_session", lambda token: "second")
    body = {"key": ["项目", "地区", "机关", "001"], "saved": False}
    response = client.put("/api/account/favorite", json=body, headers={"X-Active-Account": "first"})
    assert response.status_code == 401


def test_notice_catalog_and_pagination():
    data = client.get("/api/announcements").json()
    assert len(data) > 10 and len({item["url"] for item in data}) == len(data)
    assert set(PROJECT_ANNOUNCEMENTS.values()) <= {item["url"] for item in data}
    assert data == sorted(data, key=lambda x: x["published"], reverse=True)
    page = BeautifulSoup(client.get("/announcements").text, "html.parser")
    assert len(page.select(".notice")) == 10
    second = BeautifulSoup(client.get("/announcements" + page.select_one('[rel="next"]')["href"]).text, "html.parser")
    assert second.select_one(".notice")["href"] == data[10]["url"]


def test_notice_filters():
    def rows(query):
        return BeautifulSoup(client.get("/announcements?" + query).text, "html.parser").select(".notice")

    matches = rows("region=北京&series=省考&year=2027&start=2026-11-09&end=2026-11-09")
    assert len(matches) == 1 and "北京市" in matches[0].text
    assert not rows("region=北京&series=国考")
    assert not rows("start=2026-11-10&end=2026-11-01")
    assert all("中央机关" in row.text for row in rows("series=国考"))
