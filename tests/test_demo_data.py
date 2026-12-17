"""The Windows quick start must work from a source ZIP without private data."""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from domain.projects import PROJECT_ANNOUNCEMENTS

SAMPLE = Path(__file__).resolve().parents[1] / "database/sample"


def test_seed_matches_public_release():
    seed = gzip.decompress((SAMPLE / "seed.sql.gz").read_bytes())
    assert hashlib.sha256(seed).hexdigest() == "5ce564a21b5e3df7d022a0ff56d58ae5d299bc5efd56f11641f198eea5155e5f"


def test_public_document_index_covers_configured_projects():
    documents = json.loads(gzip.decompress((SAMPLE / "documents.json.gz").read_bytes()))
    counts = Counter(row["project"] for row in documents)
    assert set(counts) == set(PROJECT_ANNOUNCEMENTS)
    assert len(documents) == 487
    assert all(row["url"].startswith(("https://", "http://")) for row in documents)
