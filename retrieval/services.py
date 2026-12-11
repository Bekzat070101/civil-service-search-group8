"""HTTP clients for the independent embedding service and Qdrant."""

from hashlib import sha256
import os

import httpx

ALIAS = "zhixiang_documents"
EMBEDDING_FORMAT = "qwen-search-v1"


class VectorUnavailable(RuntimeError):
    pass


class RetrievalServices:
    def __init__(self, client):
        self.client = client
        self.qdrant = os.getenv("GROUP8_QDRANT_URL", "http://127.0.0.1:6333").rstrip("/")
        self.ollama = os.getenv("GROUP8_OLLAMA_URL", "http://127.0.0.1:11435").rstrip("/")
        self.model = os.getenv("GROUP8_EMBED_MODEL", "qwen3-embedding:0.6b")

    def request(self, method, base, path, body=None, timeout=12):
        try:
            response = self.client.request(method, base + path, json=body, timeout=timeout)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("预期 JSON 对象")
            return payload
        except (httpx.HTTPError, ValueError) as error:
            service = "Qdrant" if base == self.qdrant else "Ollama"
            raise VectorUnavailable(f"{service} 请求失败：{path}") from error

    def model_digest(self):
        tags = self.request("GET", self.ollama, "/api/tags")
        for model in tags.get("models", []):
            if model.get("name") == self.model and model.get("digest"):
                return model["digest"]
        raise VectorUnavailable(f"本地嵌入模型未就绪：{self.model}")

    def collection_for(self, corpus_bytes):
        fingerprint = sha256(corpus_bytes + b"\0" + self.model_digest().encode()
                             + b"\0" + self.model.encode() + b"\0" + EMBEDDING_FORMAT.encode()).hexdigest()
        return "zhixiang_docs_" + fingerprint[:32]

    def embed(self, texts, *, query=False, timeout=45):
        if query and self.model.startswith("qwen3-embedding:"):
            texts = [f"Instruct: Given a Chinese civil-service recruitment question, retrieve official policy passages that answer it.\nQuery:{text}"
                     for text in texts]
        result = self.request("POST", self.ollama, "/api/embed", {
            "model": self.model, "input": texts, "truncate": False, "keep_alive": "15m",
        }, timeout)
        vectors = result.get("embeddings", [])
        if len(vectors) != len(texts) or not vectors or not vectors[0] or any(
            len(vector) != len(vectors[0]) for vector in vectors
        ):
            raise VectorUnavailable("Ollama 返回的向量数量或维度无效")
        return vectors

    def qdrant_request(self, method, path, body=None):
        response = self.request(method, self.qdrant, path, body)
        if "result" not in response:
            raise VectorUnavailable(f"Qdrant 返回格式异常：{path}")
        return response["result"]

    def active_collection(self):
        result = self.qdrant_request("GET", "/aliases")
        return next((item["collection_name"] for item in result["aliases"] if item["alias_name"] == ALIAS), None)


def project_filter(project):
    return {"must": [{"key": "project", "match": {"value": project}}]}
