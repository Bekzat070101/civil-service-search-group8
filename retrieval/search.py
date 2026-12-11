"""Project-scoped lexical retrieval with source citations."""

from collections import Counter
from functools import lru_cache
import json
from math import log
from pathlib import Path
import re

INDEX = Path(__file__).resolve().parents[1] / "data/index/documents.json"
ALIASES = {
    "报名时间": ("提交报考申请", "网上报名"),
    "行测": ("行政职业能力测验",),
    "不能报考": ("不得报考",),
}


def tokens(text):
    for part in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", text.lower()):
        if len(part) > 1 and "\u3400" <= part[0] <= "\u9fff":
            yield from (part[index:index + 2] for index in range(len(part) - 1))
        else:
            yield part


@lru_cache(maxsize=2)
def load_index(updated_at):
    documents = json.loads(INDEX.read_text(encoding="utf-8"))
    return [(item, Counter(tokens(item["section"] + " " + item["text"]))) for item in documents]


def lexical_search(query, project, limit):
    choices = [(row, terms) for row, terms in load_index(INDEX.stat().st_mtime_ns) if row["project"] == project]
    query_terms = set(tokens(query))
    phrases = [alias for phrase, aliases in ALIASES.items() if phrase in query for alias in aliases]
    if not choices or not query_terms:
        return []
    count = len(choices)
    frequencies = {term: sum(term in terms for _, terms in choices) for term in query_terms}
    average = sum(terms.total() for _, terms in choices) / count or 1
    scored = []
    for row, terms in choices:
        length = 0.25 + 0.75 * terms.total() / average
        score = sum(log(1 + (count - frequencies[term] + 0.5) / (frequencies[term] + 0.5))
                    * (2.2 * terms[term]) / (terms[term] + 1.2 * length)
                    for term in query_terms if terms[term])
        for phrase in phrases:
            if phrase in row["text"]:
                score += 4
            elif phrase in row["section"]:
                score += 1
        if query in row["text"]:
            score += 3
        if score:
            scored.append((score, row))
    scored.sort(key=lambda item: (-item[0], item[1]["id"]))
    return [row for _, row in scored[:limit]]
