from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "main_computer" / "web" / "applications" / "scripts"
APPLICATIONS_HTML = ROOT / "main_computer" / "web" / "applications.html"


def test_code_editor_retired_runtime_scripts_are_not_loaded_in_shell() -> None:
    shell = APPLICATIONS_HTML.read_text(encoding="utf-8")
    expected_order = [
        "applications/scripts/code-editor-monaco-adapter.js",
        "applications/scripts/code-editor-mcel-studio.js",
        "applications/scripts/code-editor-core.js",
        "applications/scripts/code-editor-view-model.js",
        "applications/scripts/code-editor-capabilities.js",
        "applications/scripts/code-editor.js",
    ]

    assert all(item not in shell for item in expected_order)
    assert "applications/scripts/code-editor-semantic-adapter.js" not in shell




def test_code_editor_core_rejects_paths_outside_workspace() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is unavailable; Code Editor runtime tests cannot run")

    probe = f"""
const core = require({json.dumps(str(SCRIPTS / "code-editor-core.js"))});
const rejected = [];
for (const path of ["../secrets.txt", "/etc/passwd", "C:/tmp/file.txt", "https://example.test/x"]) {{
  try {{
    core.normalizeProjectPath(path);
  }} catch (error) {{
    rejected.push(error.code);
  }}
}}
const request = core.buildSaveRequest(core.applyDraftEdit(core.applyOpenedFile(core.initialState(), {{
  path: "src/app.js",
  content: "console.log(1);",
  sourceHash: "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}}), {{
  path: "src/app.js",
  text: "console.log(2);"
}}));
console.log(JSON.stringify({{
  rejected,
  request,
}}));
"""
    completed = subprocess.run([node, "-e", probe], check=True, capture_output=True, text=True)
    payload = json.loads(completed.stdout)

    assert payload["rejected"] == [
        "path-outside-workspace",
        "path-outside-workspace",
        "path-outside-workspace",
        "path-outside-workspace",
    ]
    assert payload["request"]["path"] == "src/app.js"
    assert payload["request"]["explicit_save"] is True
    assert payload["request"]["stale_source_checked"] is True
    assert payload["request"]["write_policy"] == "explicit-save"










