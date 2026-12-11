"""Check the direction of dependencies between engineering modules."""

import ast
from pathlib import Path


def test_module_dependencies_point_toward_shared_logic():
    root = Path(__file__).resolve().parents[1]
    modules = {"backend", "database", "domain", "ingest", "retrieval", "web"}
    allowed = {
        "domain": {"domain"},
        "database": {"database", "domain"},
        "ingest": {"ingest", "database", "domain"},
        "retrieval": {"retrieval", "domain"},
        "backend": {"backend", "database", "domain", "retrieval"},
    }
    violations = []
    for layer, allowed_imports in allowed.items():
        for path in (root / layer).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    roots = {item.name.split(".")[0] for item in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    roots = {node.module.split(".")[0]}
                else:
                    continue
                for dependency in sorted((roots & modules) - allowed_imports):
                    violations.append(f"{path.relative_to(root)}:{node.lineno} → {dependency}")
    assert not violations, "\n".join(violations)
