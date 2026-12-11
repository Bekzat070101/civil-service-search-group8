"""Select verifiable excerpts from the current project's archived documents."""

from collections.abc import Callable
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from retrieval.hybrid import search
from retrieval.search import tokens


class Excerpt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    evidence: int = Field(ge=1)
    quote: str = Field(min_length=8, max_length=1200)


class EvidenceSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    excerpts: list[Excerpt] = Field(max_length=3)


class GeneratorUnavailable(RuntimeError):
    pass


def normalize(text: str) -> str:
    return re.sub(r"\s+", "", text)


def relevant_text(text: str, question: str) -> str:
    if len(text) <= 300:
        return text
    chunks = re.split(r"(?<=[。！？；])|(?=[（(][一二三四五六七八九十]+[）)])", text)
    terms = set(tokens(question))
    ranked = sorted((-len(terms.intersection(tokens(chunk))), index, chunk) for index, chunk in enumerate(chunks))
    selected = sorted((index, chunk) for score, index, chunk in ranked[:3] if score < 0)
    return "\n".join(chunk.strip()[:300] for _, chunk in selected) if selected else text[:300]


def candidate_excerpts(question: str, candidates: list[dict]):
    remaining = set(tokens(question))
    options = []
    for row in candidates:
        for chunk in relevant_text(row["text"], question).splitlines():
            covered = remaining.intersection(tokens(chunk))
            if len(covered) >= 2 and len(normalize(chunk)) >= 8:
                options.append((covered, {"quote": chunk, "citation": row}))
    result = []
    while remaining and options and len(result) < 3:
        index = max(range(len(options)), key=lambda index: len(remaining & options[index][0]))
        covered, excerpt = options.pop(index)
        if not remaining & covered:
            break
        result.append(excerpt)
        remaining.difference_update(covered)
    return result


def answer_policy(question: str, project: str, select: Callable[[str, str, list[dict]], str],
                  verify: Callable[[str, str, list[dict]], bool]):
    retrieval = search(question, project, "hybrid", 5)
    candidates = [row for row in retrieval["results"] if row["project"] == project]
    response = {
        "status": "insufficient_evidence", "project": project,
        "retrieval_mode": retrieval["effective_mode"], "excerpts": [],
        "candidates": candidates,
    }
    if not candidates:
        return response
    try:
        raw = select(question, project, [
            {"evidence": number, "title": row["title"], "section": row["section"],
             "text": relevant_text(row["text"], question)}
            for number, row in enumerate(candidates, 1)
        ])
        selection = EvidenceSelection.model_validate_json(raw)
    except GeneratorUnavailable:
        return {**response, "status": "generator_unavailable"}
    except ValidationError:
        selection = None

    excerpts = []
    seen = set()
    invalid = selection is None
    for excerpt in selection.excerpts if selection else []:
        quote = normalize(excerpt.quote)
        if (excerpt.evidence > len(candidates) or len(quote) < 8
                or quote not in normalize(candidates[excerpt.evidence - 1]["text"])):
            invalid = True
            break
        citation = candidates[excerpt.evidence - 1]
        key = citation["id"], quote
        if key not in seen:
            excerpts.append({"quote": excerpt.quote.strip(), "citation": citation})
            seen.add(key)
    if invalid:
        excerpts = candidate_excerpts(question, candidates)
    if excerpts:
        try:
            verified = verify(question, project, [
                {"title": item["citation"]["title"], "quote": item["quote"]} for item in excerpts
            ])
        except GeneratorUnavailable:
            return {**response, "status": "generator_unavailable"}
        if verified:
            return {**response, "status": "answered", "excerpts": excerpts}
    return {**response, "status": "invalid_evidence"} if invalid else response
