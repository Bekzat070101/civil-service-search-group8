from io import BytesIO
from zipfile import ZipFile

import pytest

from retrieval import hybrid
from retrieval.build_index import html_passages, word_passages
from retrieval.services import VectorUnavailable, project_filter


def test_fusion_prefers_consensus_without_duplicating_citations():
    shared = {"id": "shared"}
    ranks = ([{"id": "keyword"}, shared], [{"id": "semantic"}, shared])
    hits = hybrid.fuse(ranks, 5)
    assert hits[0] == shared
    assert len(hits) == 3


def test_hybrid_reports_keyword_fallback_and_semantic_mode_fails_explicitly(monkeypatch):
    def unavailable(*args):
        raise VectorUnavailable("unavailable")

    monkeypatch.setattr(hybrid, "vector_search", unavailable)
    monkeypatch.setattr(hybrid, "lexical_search", lambda *args: [{"id": "where", "page": 1}])
    response = hybrid.search("何时报名", "京考", "hybrid", 1)
    assert response == {"mode": "hybrid", "effective_mode": "keyword", "results": [{"id": "where", "page": 1}]}
    with pytest.raises(VectorUnavailable):
        hybrid.search("何时报名", "京考", "semantic", 1)


def test_qdrant_project_filter_is_an_exact_value_match():
    assert project_filter("2026 京考") == {"must": [{"key": "project", "match": {"value": "2026 京考"}}]}


def test_html_wrapper_does_not_duplicate_nested_paragraphs():
    html = '<div id="notice"><p><p>一、报名</p><p>到指定网站提交申请。</p></p></div>'
    assert list(html_passages(html, "#notice")) == [("一、报名", None, "到指定网站提交申请。")]


def test_docx_keeps_source_paragraph_and_adjacent_runs():
    document = BytesIO()
    with ZipFile(document, "w") as archive:
        archive.writestr("word/document.xml", """
          <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
            <w:body>
              <w:p/>
              <w:p><w:r><w:t>提交</w:t></w:r><w:r><w:t>申请。</w:t></w:r></w:p>
            </w:body>
          </w:document>
        """)
    assert list(word_passages(document.getvalue())) == [("正文第 2 段", None, "提交申请。")]
