from __future__ import annotations

from main_computer.mcel_calculator_expanded_host import compile_expanded, render_expanded_page

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CALCULATOR_JS = ROOT / "main_computer" / "web" / "applications" / "scripts" / "calculator.js"
CAPABILITIES_JS = ROOT / "main_computer" / "web" / "applications" / "scripts" / "calculator-capabilities.js"
CALCULATOR_HTML = ROOT / "main_computer" / "web" / "applications" / "apps" / "calculator.html"
CALCULATOR_ROUTES = ROOT / "main_computer" / "viewport_routes_calculator.py"


def _javascript_function(source: str, name: str) -> str:
    match = re.search(rf"\b(?:async\s+)?function\s+{re.escape(name)}\s*\(", source)
    assert match, f"missing JavaScript function: {name}"

    paren = source.find("(", match.start())
    assert paren >= 0, f"missing parameter list for JavaScript function: {name}"
    paren_depth = 0
    quote = ""
    escaped = False
    index = paren
    while index < len(source):
        char = source[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
        elif char in {'"', "'", "`"}:
            quote = char
        elif char == "(":
            paren_depth += 1
        elif char == ")":
            paren_depth -= 1
            if paren_depth == 0:
                break
        index += 1
    opening = source.find("{", index + 1)
    assert opening >= 0, f"missing body for JavaScript function: {name}"

    depth = 0
    quote = ""
    escaped = False
    line_comment = False
    block_comment = False
    index = opening
    while index < len(source):
        char = source[index]
        following = source[index + 1] if index + 1 < len(source) else ""

        if line_comment:
            if char == "\n":
                line_comment = False
            index += 1
            continue
        if block_comment:
            if char == "*" and following == "/":
                block_comment = False
                index += 2
                continue
            index += 1
            continue
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = ""
            index += 1
            continue
        if char == "/" and following == "/":
            line_comment = True
            index += 2
            continue
        if char == "/" and following == "*":
            block_comment = True
            index += 2
            continue
        if char in {'"', "'", "`"}:
            quote = char
            index += 1
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[match.start(): index + 1]
        index += 1

    raise AssertionError(f"unterminated JavaScript function: {name}")


def test_calculator_basic_evaluate_and_graph_are_local_only():
    ir = compile_expanded(ROOT)
    port = (ROOT / "main_computer/web/applications/scripts/mcel-calculator-expanded-port.js").read_text()
    for name in ("evaluate", "graph"):
        body = port.split(f'case "{name}": {{', 1)[1].split('case "', 1)[0]
        assert "core." in body
        for token in ("fetch(", "/api/", "provider", "checkpoint", "revision", "terminal"):
            assert token not in body.lower()
    assert {c["id"] for c in ir["capabilities"]} == {"capability:calculator-core", "capability:calculator-service"}


def test_calculator_model_and_mathics_actions_have_non_mutating_boundaries():
    ir = compile_expanded(ROOT)
    assert {e["risk"] for e in ir["effects"]} == {"external-read"}
    assert all(not i.get("writes") for i in ir["intents"])
    capabilities = CAPABILITIES_JS.read_text(encoding="utf-8")
    routes = CALCULATOR_ROUTES.read_text(encoding="utf-8")
    for endpoint in ("/api/chat", "/api/applications/calculator/mathics/ask", "/api/applications/calculator/mathics/evaluate", "/api/applications/calculator/qa"):
        assert endpoint in capabilities
    for token in ("/api/applications/files", "/api/applications/git", "/api/git", "writefile", "checkpoint", "/terminal"):
        assert token not in capabilities.lower()
    for token in ("git commit", "git push", "write_text(", "write_bytes(", "subprocess"):
        assert token not in routes.lower()
    assert "evaluate_mathics_expression" in routes
    assert "Mathics" in render_expanded_page(ROOT, promoted=True)
