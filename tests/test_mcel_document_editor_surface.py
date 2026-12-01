from __future__ import annotations

import json
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "main_computer" / "web" / "applications"
SCRIPTS = WEB / "scripts"
APP_SHELL = ROOT / "main_computer" / "web" / "applications.html"
from main_computer.mcel_document_candidate_host import compile_document_candidate, render_document_candidate
SURFACE_JS = SCRIPTS / "mcel-document-editor-surface.js"
REGISTRY_JS = SCRIPTS / "mcel-app-surface-registry.js"
SELF_DIAGNOSIS_JS = SCRIPTS / "mcel-self-diagnosis.js"
DOC = ROOT / "pretty_docs" / "mcel-document-editor-surface.md"


def run_node_json(script: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is unavailable; Document Editor MCEL surface smoke test cannot run")
    completed = subprocess.run(
        [node, "-e", script],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def load_document_surface_stack(body: str) -> str:
    return textwrap.dedent(
        f"""
        const fs = require("fs");
        const vm = require("vm");
        const sandbox = {{console}};
        sandbox.window = sandbox;
        for (const name of [
          "mcel-semantic-surface-ridges.js",
          "mcel-semantic-surface-ir.js",
          "mcel-shared-layout-grammar.js",
          "mcel-surface-extractors.js",
          "mcel-app-surface-registry.js",
          "mcel-app-surface-conformance.js",
          "mcel-document-editor-surface.js"
        ]) {{
          vm.runInNewContext(fs.readFileSync({json.dumps(str(SCRIPTS))} + "/" + name, "utf8"), sandbox, {{filename: name}});
        }}
        const surface = sandbox.McelDocumentEditorSurface;
        {body}
        """
    )


def test_document_editor_surface_files_are_wired_without_visible_panel() -> None:
    page = render_document_candidate(ROOT)
    assert 'McelDocumentWorkspace.mount(root,app,port)' in page
    assert 'mcel-document-surface-element' in page
    assert 'id="document-app"' not in page
    assert 'id="mcel-blueprint-inspect-action"' not in page
    assert 'id="mcel-preview-inspect-selected"' not in page


def test_document_editor_compiles_canonical_paired_surface() -> None:
    ir = compile_document_candidate(ROOT)
    assert ir['application']['appId'] == 'document'
    nodes = [n for s in ir['surfaces'] for n in s['nodes']]
    primary = [n for n in nodes if n['nodeKind'] == 'document-surface']
    assert len(primary) == 1
    assert primary[0]['id'] == 'surface-node:document.draft'
    assert primary[0]['elementId'] == 'element.authoring.document-surface'
    expected = {'intent:list-documents','intent:open-document','intent:new-document',
        'intent:save-candidate-draft','intent:export-pdf','intent:request-ai-proposal','intent:apply-ai-proposal'}
    assert expected <= {i['id'] for i in ir['intents']}


def test_document_editor_surface_contract_builds_reusable_ir_and_layout() -> None:
    script = load_document_surface_stack(
        """
        const records = surface.buildStaticSurfaceRidgeRecords();
        const irResult = sandbox.McelSemanticSurfaceIR.buildSurfaceIRFromRidges(records, {requireSurface: true});
        const regionRecords = records
          .filter((record) => record["data-mcel-region"])
          .map((record) => ({
            id: record["data-mcel-region"],
            role: record["data-mcel-region-role"],
            x: Number(record["data-layout-x"]),
            y: Number(record["data-layout-y"]),
            width: Number(record["data-layout-region-width"]),
            height: Number(record["data-layout-region-height"])
          }));
        const nodePorts = Object.fromEntries(records
          .filter((record) => record["data-mcel-node-id"])
          .map((record) => [record["data-mcel-node-id"], ["north", "south", "east", "west"]]));
        const layoutResult = sandbox.McelSharedLayoutGrammar.buildSharedLayoutGrammar(irResult.ir, {
          viewport: {width: 1440, height: 900, safeMargin: 16},
          regions: regionRecords,
          nodePorts
        });
        process.stdout.write(JSON.stringify({
          recordCount: records.length,
          irValid: irResult.valid,
          layoutValid: layoutResult.valid,
          nodes: irResult.ir.graph.nodes.length,
          edges: irResult.ir.graph.edges.length,
          controls: irResult.ir.graph.controls.length,
          layoutDiagnostics: layoutResult.diagnostics.map((item) => item.code)
        }));
        """
    )
    data = run_node_json(script)

    assert data["recordCount"] == 39
    assert data["irValid"] is True
    assert data["layoutValid"] is True
    assert data["layoutDiagnostics"] == []
    assert data["nodes"] == 11
    assert data["edges"] == 8
    assert data["controls"] == 10


def test_document_editor_remains_enrolled_without_admitting_historical_proof() -> None:
    data = run_node_json(load_document_surface_stack('''
      process.stdout.write(JSON.stringify(sandbox.McelAppSurfaceRegistry.getAppPolicy("document")));
    '''))
    assert data['state'] == 'surface-aware'
    assert data['conformanceRequired'] is True
    from main_computer.mcel_application_authority import audit
    assert not [x for x in audit(ROOT)['findings'] if x.get('appId') == 'document']


def test_document_self_diagnosis_contract_is_available() -> None:
    source = SELF_DIAGNOSIS_JS.read_text(encoding="utf-8")

    assert 'document: "default"' in source
    assert 'contractId: "document-editor.contract.default.app-health"' in source
    assert 'appId: "document"' in source
    assert 'hostSelector: "#document-object-stage"' in source
    assert 'editorSelector: "#document-editor"' in source
    assert 'document-editor.region.content' in source


def test_document_editor_surface_is_domain_neutral_and_documented() -> None:
    script = SURFACE_JS.read_text(encoding="utf-8")
    doc = DOC.read_text(encoding="utf-8")

    assert "mcel.document-editor-surface.v1" in script
    assert "document-editor.surface.primary" in script
    assert "buildStaticSurfaceRidgeRecords" in script
    assert "extractCurrentSurface" in script
    assert "runtime-baseline" in doc

    forbidden_terms = ["Health", "BIO_HEALTH", "SYS_HEALTH", "patient", "clinical"]
    for text in [script, doc]:
        for term in forbidden_terms:
            assert term not in text


def test_patch24a_document_editor_spec_separates_outline_picker_and_companion() -> None:
    doc = " ".join(DOC.read_text(encoding="utf-8").split())

    required_phrases = [
        "Patch 24a target model",
        "left navigation -> headings for the current document",
        "File selection is a transient task",
        "The left rail MUST represent the structure of the currently loaded document",
        "document-outline-navigation",
        "Open Pretty Doc...",
        "document-editor.region.file-picker-modal",
        "explicit save/discard/cancel decision",
        "docked",
        "expanded",
        "active",
        "overlay",
        "Docking MUST preserve the thread, draft, result, and selection context",
        "MUST NOT be emitted as unbounded static application-surface layout nodes",
        "Only the center primary zone is the permanent width and document-scroll owner",
        "Document scrolling MUST NOT move the outline rail, the companion panel",
        "The outline body owns its own vertical scrollbar",
        "Only its internal conversation/result body scrolls",
        "Patch 24a is specification and contract-test work only",
        "Patch 24b is responsible for implementing those behaviors",
    ]
    for phrase in required_phrases:
        assert phrase in doc
