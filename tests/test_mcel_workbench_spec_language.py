from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
WEB_APP = PROJECT_ROOT / "main_computer/web/applications"


def run_node_json(script: str) -> dict:
    completed = subprocess.run(
        ["node", "-e", script],
        cwd=PROJECT_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_mwsl_elements_define_workbench_capability_projection_and_git_history() -> None:
    elements = (WEB_APP / "scripts" / "mcel-elements-core.js").read_text(encoding="utf-8")

    required_elements = [
        "element.workbench.specification",
        "element.app.dominant-object",
        "element.app.workflow-map",
        "element.app.capability-projection",
        "element.app.layout-slot",
        "element.app.action-hierarchy",
        "element.app.evidence-flow",
        "element.app.visual-policy",
        "element.layout.document-workbench",
        "element.layout.document-menu-zone",
        "element.layout.document-toolbar-zone",
        "element.layout.document-navigation-zone",
        "element.layout.document-page-zone",
        "element.layout.document-companion-zone",
        "element.layout.document-status-zone",
        "element.version.git-backed-history",
        "element.version.autosave-controller",
        "element.version.revision-timeline",
        "element.version.diff-preview",
        "element.version.restore-intent",
    ]
    for element_id in required_elements:
        assert element_id in elements

    assert "MWSL app contract that binds dominant object, workflow, capability projection" in elements
    assert "no-raw-provider-dump" in elements
    assert "restore as new version" in elements
    assert "git reset --hard" in elements
    assert "commit every keystroke" in elements
    assert "no-visible-spec-cards" in elements
    assert "Document page owns the center lane" in elements


def test_mwsl_toolkit_patterns_resolve_to_workbench_composition_shell() -> None:
    source_path = WEB_APP / "scripts" / "mcel-toolkit-core.js"
    script = textwrap.dedent(
        f"""
        const fs = require("fs");
        const vm = require("vm");
        const source = fs.readFileSync({json.dumps(str(source_path))}, "utf8");
        const sandbox = {{console}};
        sandbox.window = sandbox;
        vm.runInNewContext(source, sandbox, {{filename: "mcel-toolkit-core.js"}});
        const api = sandbox.McelToolkitCore;
        const workbench = api.CONTRACT_PATTERNS.workbenchSpecification;
        const gitHistory = api.CONTRACT_PATTERNS.gitBackedDocumentHistory;
        const documentWorkbench = api.CONTRACT_PATTERNS.documentEditorWorkbench;
        const readiness = api.buildToolkitReadinessReport();
        const workbenchResolution = api.resolveViews(workbench)[0];
        const gitResolution = api.resolveViews(gitHistory)[0];
        const documentResolution = api.resolveViews(documentWorkbench)[0];
        process.stdout.write(JSON.stringify({{
          primitiveCount: readiness.primitiveCount,
          workbenchBestView: readiness.workbenchBestView,
          documentEditorWorkbenchBestView: readiness.documentEditorWorkbenchBestView,
          workbenchEligibleViewCount: readiness.workbenchEligibleViewCount,
          gitBackedDocumentHistoryEligibleViewCount: readiness.gitBackedDocumentHistoryEligibleViewCount,
          documentEditorWorkbenchEligibleViewCount: readiness.documentEditorWorkbenchEligibleViewCount,
          workbenchResolution: workbenchResolution.id,
          gitResolution: gitResolution.id,
          documentResolution: documentResolution.id,
          gitRejects: gitHistory.mustReject,
          documentRejects: documentWorkbench.mustReject,
        }}));
        """
    )
    result = run_node_json(script)

    assert result["workbenchBestView"] == "workbench-composition-shell"
    assert result["documentEditorWorkbenchBestView"] == "document-authoring-workbench"
    assert result["workbenchResolution"] == "workbench-composition-shell"
    assert result["gitResolution"] == "workbench-composition-shell"
    assert result["documentResolution"] == "document-authoring-workbench"
    assert result["workbenchEligibleViewCount"] >= 1
    assert result["gitBackedDocumentHistoryEligibleViewCount"] >= 1
    assert result["documentEditorWorkbenchEligibleViewCount"] >= 1
    assert "raw-git-log-primary" in result["gitRejects"]
    assert "git-reset-as-restore" in result["gitRejects"]
    assert "visible-mwsl-card" in result["documentRejects"]
    assert "toolbar-feature-dump" in result["documentRejects"]


def test_mwsl_planner_projects_git_tools_code_editor_and_document_by_dominant_object() -> None:
    source_path = WEB_APP / "scripts" / "mcel-specimen-planner.js"
    script = textwrap.dedent(
        f"""
        const fs = require("fs");
        const vm = require("vm");
        const source = fs.readFileSync({json.dumps(str(source_path))}, "utf8");
        const sandbox = {{console, window: {{}}}};
        sandbox.window.window = sandbox.window;
        vm.runInNewContext(source, sandbox, {{filename: "mcel-specimen-planner.js"}});
        const planner = sandbox.window.McelSpecimenPlanner;
        const git = planner.planFor("git-tools");
        const code = planner.planFor("code-editor");
        const documentPlan = planner.planFor("document");
        const snapshot = planner.plannerSnapshot("document");
        process.stdout.write(JSON.stringify({{
          version: planner.PLANNER_VERSION,
          slots: planner.WORKBENCH_LAYOUT_SLOTS,
          documentZones: planner.DOCUMENT_WORKBENCH_LAYOUT_ZONES,
          gitObject: git.workbenchSpec.dominantObject,
          gitAdvanced: git.workbenchSpec.layout.advanced,
          gitFindings: planner.workbenchFindingsFor(git),
          codeObject: code.workbenchSpec.dominantObject,
          codePrimaryFocus: code.workbenchSpec.visualPolicy.primaryFocus,
          docObject: documentPlan.workbenchSpec.dominantObject,
          docProvider: documentPlan.workbenchSpec.capabilityProjections[0].provider,
          docExpose: documentPlan.workbenchSpec.capabilityProjections[0].expose,
          docHidePrimary: documentPlan.workbenchSpec.capabilityProjections[0].hidePrimary,
          docLaws: Object.keys(documentPlan.workbenchSpec.laws),
          docLayout: documentPlan.workbenchSpec.layout,
          docGrammar: documentPlan.workbenchSpec.layoutGrammar,
          docLayoutBinding: documentPlan.workbenchSpec.layoutBinding,
          docFindings: planner.workbenchFindingsFor(documentPlan),
          docLayoutSummary: planner.documentWorkbenchLayoutSummary(documentPlan),
          docPlacementSummary: planner.documentWorkbenchPlacementSummary(documentPlan),
          docWorkbenchFindings: planner.documentWorkbenchFindingsFor(documentPlan),
          documentWorkbenchReady: snapshot.documentWorkbenchReady,
          workbenchSpecReady: snapshot.workbenchSpecReady,
          semanticTruthGateVersion: snapshot.semanticTruthGateVersion,
          semanticRuntimeReady: snapshot.semanticRuntimeReady,
          structuralOnly: snapshot.structuralOnly,
          domainEnrichmentOnly: snapshot.domainEnrichmentOnly,
          gitRuntimeStatus: git.semanticRuntimeStatus,
          codeRuntimeStatus: code.semanticRuntimeStatus,
          docRuntimeStatus: documentPlan.semanticRuntimeStatus,
          docReadiness: planner.semanticReadinessForPlan(documentPlan),
          readinessFields: planner.SEMANTIC_READINESS_FIELDS,
          capabilitySummary: planner.workbenchCapabilitySummary(documentPlan),
          layoutSummary: planner.workbenchLayoutSlotSummary(documentPlan),
        }}));
        """
    )
    result = run_node_json(script)

    assert result["version"] == "0.3.3"
    assert result["slots"] == ["identity", "primary", "actions", "inspector", "evidence", "advanced", "status"]
    assert result["documentZones"] == ["menu", "toolbar", "navigation", "primary", "companion", "evidence", "status", "advanced"]
    assert result["gitObject"] == "Repository"
    assert "ManualCommand" in result["gitAdvanced"]
    assert result["gitFindings"] == []
    assert result["codeObject"] == "SourceWorkspace"
    assert result["codePrimaryFocus"] == "SourceEditor"
    assert result["docObject"] == "Document"
    assert result["docProvider"] == "GitTools"
    assert "AutosaveStatus" in result["docExpose"]
    assert "RestoreAsNewVersion" in result["docExpose"]
    assert "ManualGitCommand" in result["docHidePrimary"]
    assert "RestorePreservesHistory" in result["docLaws"]
    assert result["docLayout"]["actions"] == ["AutosaveStatus", "AIQuickAction"]
    assert result["docGrammar"]["shell"] == "page-centered-writing-workbench"
    assert "DocumentPage" in result["docGrammar"]["zones"]["primary"]
    assert result["docLayoutBinding"]["root"] == "[data-mcel-workbench='document-editor']"
    assert result["docLayoutBinding"]["zones"]["companion"] == "[data-mcel-layout-zone='companion']"
    assert "AIAssistant" in result["docGrammar"]["zones"]["companion"]
    assert "OutlineTree" in result["docGrammar"]["zones"]["navigation"]
    assert "visible-mwsl-card" in result["docGrammar"]["forbiddenProductUi"]
    assert "GitTechnicalDetails" in result["docLayout"]["advanced"]
    assert result["docFindings"] == []
    assert result["docWorkbenchFindings"] == []
    assert result["documentWorkbenchReady"] is True
    assert result["semanticTruthGateVersion"] == "mcel-semantic-truth-gate-v2"
    assert result["semanticRuntimeReady"] == 0
    assert result["structuralOnly"] >= 1
    assert result["domainEnrichmentOnly"] >= 1
    assert result["gitRuntimeStatus"] == "domain-enrichment-only"
    assert result["codeRuntimeStatus"] == "structural-only"
    assert result["docRuntimeStatus"] == "structural-only"
    assert result["docReadiness"]["structuralSpecReady"] is True
    assert result["docReadiness"]["semanticRuntimeReady"] is False
    assert result["docReadiness"]["adapterExecutable"] is False
    assert "actionPlannerReady" in result["docReadiness"]["missingSemantics"]
    assert "semanticRuntimeReady" in result["readinessFields"]
    assert "companion:" in result["docLayoutSummary"]
    assert "aiAssistant->companion" in result["docPlacementSummary"]
    assert result["workbenchSpecReady"] >= 3
    assert "DocumentEditor consumes GitBackedHistory from GitTools" in result["capabilitySummary"]
    assert "identity:" in result["layoutSummary"]
    assert "advanced:" in result["layoutSummary"]


def test_semantic_truth_gate_ignores_authored_executable_runtime_flags_without_registry_proof() -> None:
    source_path = WEB_APP / "scripts" / "mcel-specimen-planner.js"
    script = textwrap.dedent(
        f"""
        const fs = require("fs");
        const vm = require("vm");
        const source = fs.readFileSync({json.dumps(str(source_path))}, "utf8");
        const sandbox = {{console}};
        sandbox.window = sandbox;
        vm.runInNewContext(source, sandbox, {{filename: "mcel-specimen-planner.js"}});
        const planner = sandbox.McelSpecimenPlanner;
        const fakeExecutablePlan = planner.planFor("git-tools", {{
          semanticRuntime: {{
            executable: true,
            adapterExecutable: true,
            stateMachineReady: true,
            actionPlannerReady: true,
            capabilityProviderReady: true,
            recoveryReady: true,
            adapterKind: "executable-semantic-workbench"
          }}
        }});
        const readiness = planner.semanticReadinessForPlan(fakeExecutablePlan);
        console.log(JSON.stringify({{
          requiredAuthority: readiness.requiredSemanticRuntimeAuthority,
          authority: readiness.semanticRuntimeAuthority,
          status: readiness.semanticRuntimeStatus,
          ready: readiness.semanticRuntimeReady,
          adapterExecutable: readiness.adapterExecutable,
          stateMachineReady: readiness.stateMachineReady,
          actionPlannerReady: readiness.actionPlannerReady,
          capabilityProviderReady: readiness.capabilityProviderReady,
          recoveryReady: readiness.recoveryReady,
          ignored: readiness.authoredRuntimeClaimsIgnored,
          authoredClaims: readiness.authoredRuntimeClaims,
          missing: readiness.missingSemantics,
          claim: readiness.claim,
          proofFields: planner.SEMANTIC_RUNTIME_PROOF_FIELDS
        }}));
        """
    )
    result = run_node_json(script)

    assert result["requiredAuthority"] == "mcel-domain-adapter-registry"
    assert result["authority"] == "none"
    assert result["status"] == "domain-enrichment-only"
    assert result["ready"] is False
    assert result["adapterExecutable"] is False
    assert result["stateMachineReady"] is False
    assert result["actionPlannerReady"] is False
    assert result["capabilityProviderReady"] is False
    assert result["recoveryReady"] is False
    assert result["ignored"] is True
    assert result["authoredClaims"] == result["proofFields"]
    assert result["missing"] == result["proofFields"]
    assert "semanticRuntime flags are not semantic intelligence" in result["claim"]


def test_mcel_lab_surfaces_mwsl_workbench_projection_in_planner_panel() -> None:
    lab = (WEB_APP / "scripts" / "mcel-lab.js").read_text(encoding="utf-8")
    planner = (WEB_APP / "scripts" / "mcel-specimen-planner.js").read_text(encoding="utf-8")

    assert "MWSL workbench" in lab
    assert "Layout projection" in lab
    assert "Capability projections" in lab
    assert "Workbench findings" in lab
    assert "Semantic runtime" in lab
    assert "semanticReadinessForPlan" in lab
    assert "normalizeWorkbenchSpec" in lab
    assert "workbenchLayoutSlotSummary" in lab
    assert "workbenchCapabilitySummary" in lab
    assert "documentWorkbenchLayoutSummary" in planner
    assert "DOCUMENT_WORKBENCH_LAYOUT_ZONES" in planner

    assert 'capability: "GitBackedHistory"' in planner
    assert 'provider: "GitTools"' in planner
    assert 'consumer: "DocumentEditor"' in planner
    assert "RawGitControlsInPrimaryLayout" in planner
    assert "RestoreAsNewVersion" in planner


def test_mwsl_workbench_contract_stays_hidden_from_product_apps() -> None:
    app_layout_css = (WEB_APP / "styles" / "app-layout.css").read_text(encoding="utf-8")
    app_files = [
        WEB_APP / "apps" / "git-tools.html",
        PROJECT_ROOT / "mcel_apps" / "code-editor" / "application.html",
        PROJECT_ROOT / "mcel_apps" / "document" / "application.html",
        WEB_APP / "apps" / "mcel-lab.html",
    ]

    assert ".mwsl-workbench-card" not in app_layout_css

    for app_file in app_files:
        source = app_file.read_text(encoding="utf-8")
        assert "mwsl-workbench-card" not in source
        assert "MWSL workbench contract" not in source
        assert "data-mwsl-slot" not in source

    document = (PROJECT_ROOT / "mcel_apps" / "document" / "application.html").read_text(encoding="utf-8")
    assert 'data-mcel-id="document"' in document
    assert 'data-mcel-content-kind="document"' in document
    assert 'data-mcel-id="library" data-mcel-purpose="navigation"' in document
    assert 'data-mcel-id="companion" data-mcel-purpose="inspection"' in document
