"""Retrieve canonical public-document citations through lexical and vector ranks."""

import json
from collections import defaultdict

import httpx

from retrieval.search import INDEX, lexical_search
from retrieval.services import RetrievalServices, VectorUnavailable, project_filter


def vector_search(query, project, limit):
    corpus_bytes = INDEX.read_bytes()
    citations = {item["id"]: item for item in json.loads(corpus_bytes) if item["project"] == project}
    with httpx.Client(trust_env=False) as client:
        services = RetrievalServices(client)
        collection = services.collection_for(corpus_bytes)
        if services.active_collection() != collection:
            raise VectorUnavailable("独立向量索引尚未同步当前公文和模型")
        vector = services.embed([query], query=True)[0]
        result = services.qdrant_request("POST", f"/collections/{collection}/points/query", {
            "query": vector, "filter": project_filter(project), "limit": limit, "with_payload": True,
        })
    hits = []
    for point in result["points"]:
        payload = point.get("payload") or {}
        citation = citations.get(payload.get("chunk_id"))
        if citation is None or payload.get("source_sha256") != citation["sha256"]:
            raise VectorUnavailable("向量结果与当前公文来源不一致")
        hits.append(citation)
    return hits


def fuse(ranks, limit):
    scores = defaultdict(float)
    rows = {}
    for results in ranks:
        for rank, result in enumerate(results, 1):
            key = result["id"]
            scores[key] += 1 / (60 + rank)
            rows[key] = result
    return [rows[key] for key in sorted(scores, key=lambda item: (-scores[item], item))[:limit]]


def search(query, project, mode, limit):
    if mode == "keyword" or not query:
        return {"mode": mode, "effective_mode": mode, "results": lexical_search(query, project, limit)}
    if mode == "semantic":
        return {"mode": mode, "effective_mode": mode, "results": vector_search(query, project, limit)}
    lexical = lexical_search(query, project, limit * 3)
    try:
        semantic = vector_search(query, project, limit * 3)
    except VectorUnavailable:
        return {"mode": mode, "effective_mode": "keyword", "results": lexical[:limit]}
    return {"mode": mode, "effective_mode": mode, "results": fuse((lexical, semantic), limit)}
