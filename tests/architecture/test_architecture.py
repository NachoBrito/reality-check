"""ArchUnit-style structural and purity checks for the reality_check package."""

import ast
import dataclasses
import importlib
import pkgutil
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[2] / "src"
PACKAGE_ROOT = SRC_ROOT / "reality_check"
DOMAIN_ROOT = PACKAGE_ROOT / "domain"

ALLOWED_DOMAIN_STDLIB_MODULES: frozenset[str] = frozenset(
    {
        "__future__",
        "abc",
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "fractions",
        "functools",
        "itertools",
        "math",
        "re",
        "types",
        "typing",
        "uuid",
    }
)


def _iter_python_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*.py") if path.is_file())


def _module_name_for_path(path: Path) -> str:
    relative = path.relative_to(SRC_ROOT).with_suffix("")
    parts = list(relative.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _extract_imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
    return imported


def test_domain_imports_only_pure_stdlib_and_domain() -> None:
    violations: list[str] = []

    for path in _iter_python_files(DOMAIN_ROOT):
        for module_name in sorted(_extract_imported_modules(path)):
            if module_name == "reality_check.domain" or module_name.startswith(
                "reality_check.domain."
            ):
                continue
            top_level = module_name.split(".", maxsplit=1)[0]
            if top_level not in ALLOWED_DOMAIN_STDLIB_MODULES:
                rel_path = path.relative_to(SRC_ROOT)
                violations.append(f"{rel_path} imports forbidden module '{module_name}'")

    assert not violations, "Domain purity violations:\n" + "\n".join(violations)


def test_no_cyclic_imports_in_package() -> None:
    files = _iter_python_files(PACKAGE_ROOT)
    known_modules = {_module_name_for_path(path) for path in files}
    graph: dict[str, set[str]] = {module: set() for module in known_modules}

    for path in files:
        source_module = _module_name_for_path(path)
        for imported in _extract_imported_modules(path):
            if imported in known_modules and imported != source_module:
                graph[source_module].add(imported)

    visiting: set[str] = set()
    visited: set[str] = set()
    cycles: list[list[str]] = []

    def _dfs(node: str, trail: list[str]) -> None:
        visiting.add(node)
        for neighbor in sorted(graph[node]):
            if neighbor in visiting:
                cycle_start = trail.index(neighbor)
                cycles.append([*trail[cycle_start:], neighbor])
            elif neighbor not in visited:
                _dfs(neighbor, [*trail, neighbor])
        visiting.remove(node)
        visited.add(node)

    for module in sorted(known_modules):
        if module not in visited:
            _dfs(module, [module])

    assert not cycles, "Cyclic imports detected: " + ", ".join(" -> ".join(c) for c in cycles)


def test_domain_dataclasses_are_frozen() -> None:
    unfrozen: list[str] = []

    for module_info in pkgutil.walk_packages([str(DOMAIN_ROOT)], prefix="reality_check.domain."):
        module = importlib.import_module(module_info.name)
        for attr_name, obj in vars(module).items():
            if (
                isinstance(obj, type)
                and obj.__module__ == module.__name__
                and dataclasses.is_dataclass(obj)
            ):
                params = getattr(obj, "__dataclass_params__", None)
                if params is None or not params.frozen:
                    unfrozen.append(f"{module.__name__}.{attr_name}")

    assert not unfrozen, "Domain dataclasses must be frozen=True: " + ", ".join(unfrozen)
