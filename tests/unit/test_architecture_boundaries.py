from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

from hybrid_qa_service.core.config import load_settings

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = ROOT / "hybrid_qa_service"

ALLOWED_LAYER_DEPS: dict[str, set[str]] = {
    "hybrid_qa_service": {"hybrid_qa_service"},
    "core": {"core"},
    "db": {"core", "db"},
    "ingestion": {"core", "ingestion"},
    "retrieval": {"core", "retrieval"},
    "runtime": {"core", "db", "ingestion", "retrieval", "runtime"},
    "api": {"core", "ingestion", "retrieval", "runtime", "api"},
    "workers": {"core", "db", "ingestion", "retrieval", "runtime", "workers"},
    "migrations": {"core", "db", "migrations"},
    "main": {"api", "main"},
}


def _module_name(path: Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _layer_of(module: str) -> str:
    parts = module.split(".")
    return parts[1] if len(parts) > 1 else parts[0]


def _internal_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("hybrid_qa_service"):
                    imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("hybrid_qa_service"):
            imports.add(node.module)
    return imports


def test_layer_dependencies_follow_architecture_rules() -> None:
    violations: list[str] = []
    for file_path in sorted(PACKAGE_ROOT.rglob("*.py")):
        src_mod = _module_name(file_path)
        src_layer = _layer_of(src_mod)
        allowed = ALLOWED_LAYER_DEPS.get(src_layer)
        assert allowed is not None, f"Unregistered layer {src_layer!r} for {src_mod}"
        for target_mod in _internal_imports(file_path):
            target_layer = _layer_of(target_mod)
            if target_layer not in allowed:
                violations.append(f"{src_mod} ({src_layer}) -> {target_mod} ({target_layer})")
    assert not violations, "Architecture layer violations:\n" + "\n".join(violations)


def test_no_circular_module_imports() -> None:
    graph: dict[str, set[str]] = defaultdict(set)
    modules: set[str] = set()
    for file_path in sorted(PACKAGE_ROOT.rglob("*.py")):
        src_mod = _module_name(file_path)
        modules.add(src_mod)
        for target_mod in _internal_imports(file_path):
            if target_mod != src_mod:
                graph[src_mod].add(target_mod)

    # Detect cycles via DFS coloring: 0=unvisited, 1=visiting, 2=done
    state: dict[str, int] = {}
    cycles: list[list[str]] = []

    def dfs(node: str, stack: list[str]) -> None:
        state[node] = 1
        stack.append(node)
        for nxt in sorted(graph.get(node, ())):
            if nxt not in modules:
                continue
            nxt_state = state.get(nxt, 0)
            if nxt_state == 1:
                idx = stack.index(nxt)
                cycles.append(stack[idx:] + [nxt])
            elif nxt_state == 0:
                dfs(nxt, stack)
        stack.pop()
        state[node] = 2

    for mod in sorted(modules):
        if state.get(mod, 0) == 0:
            dfs(mod, [])

    assert not cycles, f"Circular imports detected: {cycles}"


def test_no_unsafe_pickle_or_deprecated_utcnow() -> None:
    offenders: list[str] = []
    pickle_offenders: list[str] = []
    for search_root in (PACKAGE_ROOT, ROOT / "tests"):
        for file_path in sorted(search_root.rglob("*.py")):
            if file_path.name == "test_architecture_boundaries.py":
                continue
            source = file_path.read_text(encoding="utf-8")
            if "datetime.utcnow" in source or ".utcnow(" in source:
                offenders.append(str(file_path.relative_to(ROOT)))
            if search_root == PACKAGE_ROOT:
                tree = ast.parse(source, filename=str(file_path))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import) and any(alias.name == "pickle" for alias in node.names):
                        pickle_offenders.append(str(file_path.relative_to(ROOT)))
                    elif isinstance(node, ast.ImportFrom) and node.module == "pickle":
                        pickle_offenders.append(str(file_path.relative_to(ROOT)))
    assert not offenders, f"Deprecated utcnow usage found in: {offenders}"
    assert not pickle_offenders, f"Unsafe pickle import found in: {pickle_offenders}"


def test_kafka_client_imports_cleanly_on_current_python() -> None:
    from kafka import KafkaConsumer, KafkaProducer

    assert KafkaConsumer is not None and KafkaProducer is not None


def test_all_environment_configs_validate_cleanly() -> None:
    config_dir = ROOT / "configs"
    for env in ("dev", "prod"):
        settings = load_settings(config_dir=config_dir, app_env=env)
        assert settings.app.environment == env
