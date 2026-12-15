import ast
from pathlib import Path

import pytest

SERVICES_DIR = Path(__file__).resolve().parents[1] / "app" / "services"
FORBIDDEN_TOP_LEVEL = {"pymongo", "bson", "asyncpg", "motor"}


def _imported_modules(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


def _is_forbidden(module: str) -> bool:
    if module.split(".")[0] in FORBIDDEN_TOP_LEVEL:
        return True
    parts = module.split(".")
    return (len(parts) >= 4 and parts[0] == "app" and parts[1] == "repositories"
            and parts[3].startswith(("mongo_", "postgres_")))


@pytest.mark.parametrize("path", sorted(SERVICES_DIR.rglob("*.py")), ids=lambda p: str(p.relative_to(SERVICES_DIR)))
def test_service_module_does_not_import_a_database_technology(path):
    offenders = sorted(module for module in _imported_modules(path) if _is_forbidden(module))

    assert offenders == [], f"{path.relative_to(SERVICES_DIR)} imports database-specific modules: {offenders}"
