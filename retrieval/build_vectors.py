"""Build and publish a versioned collection only after coverage is verified."""

from collections import Counter
import json
from uuid import NAMESPACE_URL, uuid5

import httpx

from retrieval.search import INDEX
from retrieval.services import ALIAS, RetrievalServices, VectorUnavailable, project_filter

BATCH_SIZE = 12


def verify_collection(services, collection, documents):
    expected = Counter(row["project"] for row in documents)
    url = f"/collections/{collection}/points/count"
    actual = services.qdrant_request("POST", url, {"exact": True})["count"]
    return actual == len(documents) and all(
        services.qdrant_request("POST", url, {"exact": True, "filter": project_filter(project)})["count"] == count
        for project, count in expected.items()
    )


def publish(services, collection, corpus_bytes):
    if INDEX.read_bytes() != corpus_bytes or services.collection_for(corpus_bytes) != collection:
        raise VectorUnavailable("构建期间公文或模型版本已变化，请重新运行构建")
    current = services.active_collection()
    if current == collection:
        return
    actions = [{"delete_alias": {"alias_name": ALIAS}}] if current else []
    actions.append({"create_alias": {"alias_name": ALIAS, "collection_name": collection}})
    services.qdrant_request("POST", "/collections/aliases", {"actions": actions})
    if services.active_collection() != collection:
        raise VectorUnavailable("Qdrant 活跃索引切换失败")


def build_vectors(services, corpus_bytes):
    documents = json.loads(corpus_bytes)
    if not documents or len({row["id"] for row in documents}) != len(documents):
        raise ValueError("公文索引为空或片段 ID 重复")
    collection = services.collection_for(corpus_bytes)
    path = f"/collections/{collection}"
    exists = services.qdrant_request("GET", path + "/exists")["exists"]
    if not exists or not verify_collection(services, collection, documents):
        for start in range(0, len(documents), BATCH_SIZE):
            batch = documents[start:start + BATCH_SIZE]
            vectors = services.embed(["\n".join((row["title"], row["section"], row["text"])) for row in batch],
                                     timeout=180)
            if start == 0:
                if not exists:
                    services.qdrant_request("PUT", path, {"vectors": {"size": len(vectors[0]), "distance": "Cosine"}})
                services.qdrant_request("PUT", path + "/index?wait=true", {"field_name": "project", "field_schema": "keyword"})
            points = [{
                "id": str(uuid5(NAMESPACE_URL, row["id"])),
                "vector": vector,
                "payload": {"chunk_id": row["id"], "project": row["project"], "source_sha256": row["sha256"]},
            } for row, vector in zip(batch, vectors, strict=True)]
            services.qdrant_request("PUT", path + "/points?wait=true", {"points": points})
            print(f"向量入库 {start + len(batch)}/{len(documents)}", flush=True)
    if not verify_collection(services, collection, documents):
        raise VectorUnavailable("片段数量或项目覆盖与原始索引不一致")
    publish(services, collection, corpus_bytes)
    return collection, len(documents)


def main():
    try:
        with httpx.Client(trust_env=False) as client:
            name, count = build_vectors(RetrievalServices(client), INDEX.read_bytes())
    except (OSError, ValueError, VectorUnavailable) as error:
        raise SystemExit(str(error)) from error
    print(f"已激活 Qdrant 索引 {name}，共 {count} 条")


if __name__ == "__main__":
    main()
