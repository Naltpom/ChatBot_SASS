"""Sens des dépendances de l'API (docs/ARCHITECTURE.md §3) : un service n'importe pas de routeur, un routeur n'importe
pas un autre routeur, pas d'import dans une fonction, pas d'import entre deux apps de src/cm/apps/.

Un ancien chemin devenu alias (`sys.modules[__name__] = …`) n'est pas lu : il ne fait que renvoyer au module déplacé.
Les écarts existants sont dans architecture_baseline.json, qui ne peut que diminuer : un écart nouveau fait échouer
le test, un écart corrigé aussi tant que sa ligne reste dans la baseline.
"""
import ast
import json
from collections import Counter
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
BASELINE = Path(__file__).resolve().parent / "architecture_baseline.json"


def _module_of(path: Path) -> str:
    parts = ("src",) + path.relative_to(SRC).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _targets(node: ast.AST, module: str, is_package: bool) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    assert isinstance(node, ast.ImportFrom)
    if node.level:
        base = module.split(".")
        base = base[: len(base) - node.level + (1 if is_package else 0)]
        prefix = ".".join(base + ([node.module] if node.module else []))
    else:
        prefix = node.module or ""
    if node.module is None or prefix in ("src.routers", "src.services"):
        return [f"{prefix}.{alias.name}" for alias in node.names]
    # « from src.cm.apps.x.feature import router » importe le module router, pas le paquet.
    base = SRC.parent.joinpath(*prefix.split("."))
    return sorted({f"{prefix}.{a.name}" if (base / f"{a.name}.py").exists() or (base / a.name).is_dir() else prefix
                   for a in node.names})


def _is_router(module: str) -> bool:
    return module.startswith("src.routers.") or module.endswith(".router")


def _router_name(module: str) -> str:
    return module.split(".")[2] if module.startswith("src.routers.") else module


_REGISTRY_MODULES = ("define", "registry")


def _app_of(module: str) -> str | None:
    parts = module.split(".")
    in_apps = len(parts) > 3 and parts[1:3] == ["cm", "apps"] and parts[3] not in _REGISTRY_MODULES
    return parts[3] if in_apps else None


def _function_imports(tree: ast.AST):
    def walk(node: ast.AST, in_function: bool):
        for child in ast.iter_child_nodes(node):
            if in_function and isinstance(child, (ast.Import, ast.ImportFrom)):
                yield child
            yield from walk(child, in_function or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)))

    yield from walk(tree, False)


def scan() -> dict:
    service_router: set[str] = set()
    router_router: set[str] = set()
    app_app: set[str] = set()
    in_function: Counter = Counter()
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC.parent).as_posix()
        module = _module_of(path)
        text = path.read_text(encoding="utf-8")
        if "sys.modules[__name__] = " in text:
            continue
        tree = ast.parse(text)
        lazy = {id(n) for n in _function_imports(tree)}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Import, ast.ImportFrom)):
                continue
            for target in _targets(node, module, path.name == "__init__.py"):
                if id(node) in lazy:
                    in_function[f"{rel} -> {target}"] += 1
                if module.startswith("src.services.") and _is_router(target):
                    service_router.add(f"{rel} -> {target}")
                if _is_router(module) and _is_router(target) and _router_name(target) != _router_name(module):
                    router_router.add(f"{rel} -> {target}")
                if _app_of(module) and _app_of(target) and _app_of(module) != _app_of(target):
                    app_app.add(f"{rel} -> {target}")
    return {
        "service_imports_router": sorted(service_router),
        "router_imports_router": sorted(router_router),
        "app_imports_app": sorted(app_app),
        "imports_in_function": dict(sorted(in_function.items())),
    }


def _baseline() -> dict:
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def _diff(kind: str) -> tuple[list[str], list[str]]:
    actual, allowed = scan()[kind], _baseline()[kind]
    if isinstance(actual, dict):
        new = [f"{k} ({n} > {allowed.get(k, 0)})" for k, n in actual.items() if n > allowed.get(k, 0)]
        fixed = [f"{k} ({actual.get(k, 0)} < {n})" for k, n in allowed.items() if actual.get(k, 0) < n]
    else:
        new = [k for k in actual if k not in allowed]
        fixed = [k for k in allowed if k not in actual]
    return new, fixed


def _check(kind: str, rule: str):
    new, fixed = _diff(kind)
    assert not new, f"{rule} : écart nouveau, à corriger (pas à ajouter à la baseline) :\n" + "\n".join(new)
    assert not fixed, f"{rule} : écart corrigé, retire ou baisse sa ligne dans {BASELINE.name} :\n" + "\n".join(fixed)


def test_un_service_n_importe_pas_de_routeur():
    _check("service_imports_router", "service → routeur")


def test_un_routeur_n_importe_pas_un_autre_routeur():
    _check("router_imports_router", "routeur → autre routeur")


def test_pas_d_import_entre_deux_apps():
    _check("app_imports_app", "app → autre app")


def test_pas_d_import_dans_une_fonction():
    _check("imports_in_function", "import dans une fonction")


def test_pas_d_import_entre_fichiers_de_test():
    tests = Path(__file__).resolve().parent
    found = []
    for path in sorted(tests.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                continue
            found += [f"{path.relative_to(tests)} -> {n}" for n in names if n.split(".")[-1].startswith("test_")]
    assert not found, "aide partagée à mettre dans tests/helpers/ :\n" + "\n".join(found)
