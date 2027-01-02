"""The settings that keep the hosted server private and cheap. CI has no `modal`, so this reads the
file instead of importing it."""

from __future__ import annotations

import ast

from preflight.paths import REPO_ROOT

TREE = ast.parse((REPO_ROOT / "deploy" / "modal_app.py").read_text())


def function(name: str) -> ast.FunctionDef:
    (found,) = [n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name]
    return found


def settings(call: ast.Call) -> dict[str, str]:
    return {k.arg: ast.unparse(k.value) for k in call.keywords if k.arg}


def calls(tree: ast.AST, name: str) -> list[ast.Call]:
    found = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    return [c for c in found if ast.unparse(c.func) == name]


def test_only_our_website_gets_in() -> None:
    (web,) = calls(TREE, "modal.asgi_app")
    assert settings(web) == {"requires_proxy_auth": "True"}


def test_at_most_one_server_runs_and_it_stops_when_idle() -> None:
    (hardware,) = [
        n.value
        for n in ast.walk(TREE)
        if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "HARDWARE"
    ]
    assert "'max_containers': 1}" in ast.unparse(hardware)
    functions = calls(TREE, "app.function")
    assert len(functions) == 2
    for found in functions:
        assert "HARDWARE" in {ast.unparse(k.value) for k in found.keywords if k.arg is None}
        assert not {"min_containers", "buffer_containers", "max_containers"} & set(settings(found))
    assert int(settings(functions[0])["scaledown_window"]) <= 300


def test_the_server_has_limits_saves_questions_and_writes_no_answers() -> None:
    (app,) = calls(function("search"), "create_app")
    assert [ast.unparse(a) for a in app.args] == ["load"]
    assert settings(app) == {"log": "log", "limit": "RateLimit()"}
