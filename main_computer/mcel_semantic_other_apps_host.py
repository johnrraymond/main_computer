"""Opt-in semantic candidates backed by existing governed backend endpoints.

The source of UI structure and authority is the paired HTML/JavaScript IR.
These are bounded operational candidates, NOT complete production migrations.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from main_computer.mcel_applications_registry import attach_inert_presentation, CONTROLLER_JS
from main_computer.mcel_signal_scheduler_rollout import start_certified
from main_computer.mcel_navigation_contract import task_manager_navigation_routes
from main_computer.mcel_terminal_application import TERMINAL_SCRIPTS, TERMINAL_CSS
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace, verify_semantic_workspace_plan
from main_computer.mcel_phase2c_candidate_host import ROOT, CandidateHostError

APPS = {
    "file-manager": ("file-explorer", {"load-roots", "choose-root", "browse", "enter-directory", "search", "choose-entry", "preview-entry", "open-with", "open-repository"},
                     {"filesystem-read", "application-navigation"}),
    "task-manager": ("task-manager", {"refresh", "choose-process", "choose-all-process", "choose-schedule", "server-status", "switch-view", "refresh-all", "refresh-connections", "refresh-hardware", "list-schedules", "task-ai", "terminate-process", "kill-process", "start-server", "restart-server", "shutdown-server", "create-schedule", "delete-schedule", "run-schedule"}, {"monitor", "task-control", "task-scheduling"}),
    "pantry": ("pantry", {"switch-workspace", "list-items", "shopping-list", "expiring-items", "add-item", "adjust-quantity", "update-settings"}, {"pantry-store", "pantry-edit"}),
    "byzantine-scheduler": ("byzantine-scheduler", {"switch-workspace","list-chats","list-obligations","list-findings","list-remedies","mark-questionable","grant-consent","validate-work","update-policy","regenerate-work"}, {"scheduler-ledger","scheduler-remedy"}),
    "code-editor": ("code-editor", {"list-files", "select-file", "open-source", "browse-directory", "save-source", "prepare-reviewed-change", "apply-reviewed-change", "preview-aider-plan", "aider-context", "aider-jobs", "run-aider", "archive-aider-context", "reset-aider-context", "load-aider-archive", "list-component-docs", "choose-component-doc", "read-component-doc", "read-component-doc-viewport-config", "run-component-doc-script", "inspect-scm-component-contract", "inspect-scm-route-contract", "check-studio-draft", "preview-studio-serialization", "studio-runtime-mount", "studio-runtime-validate", "studio-runtime-serialize", "studio-runtime-repair", "studio-runtime-stage", "studio-runtime-commit", "studio-runtime-route-enter", "studio-runtime-route-leave", "studio-runtime-evidence", "studio-runtime-replay", "studio-proof-list", "studio-proof-select", "studio-proof-inspect", "studio-proof-export", "studio-regression-run", "studio-repair-packet"}, {"source-reader", "source-writer", "reviewer", "review-applier", "aider-preview", "aider-context", "aider-control", "component-docs", "sandboxed-viewport", "scm-definition", "studio-source-tools", "scm-runtime", "scm-proof"}),
}
ROUTE_PREFIX = "/applications/mcel-semantic-"
SOURCE_ROOT = Path("tools/fixtures/mcel_semantic_other_apps")
DIAGNOSTIC_ASSETS = (
    "main_computer/web/applications/scripts/mcel-diagnostic-early-bootstrap.js",
    "main_computer/web/applications/scripts/mcel-diagnostic-plugins.js",
    "main_computer/web/applications/scripts/mcel-reactivity-shadow-plugin.js",
    "main_computer/web/applications/scripts/mcel-app-parity-trace-plugin.js",
)
ASSETS = (
    "main_computer/web/applications/scripts/mcel-contract.js",
    "main_computer/web/applications/scripts/mcel-law-registry.js",
    "main_computer/web/applications/scripts/mcel-style-law.js",
    "main_computer/web/applications/scripts/mcel-semantic-color-presentation.js",
    "main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js",
    "main_computer/web/applications/scripts/mcel-semantic-read-ports.js",
    "main_computer/web/applications/scripts/code-editor-monaco-adapter.js",
)
WORKSPACE_LAYOUT_ASSET = "main_computer/web/applications/scripts/mcel-semantic-layout-inference.js"
DOCUMENT_WORKBENCH_ASSET = "main_computer/web/applications/scripts/mcel-semantic-document-workbench.js"
CSS = "main_computer/web/applications/styles/mcel-semantic-workbench.css"


def compile_semantic_app(name: str, repo: Path = ROOT) -> dict:
    if name not in APPS:
        raise CandidateHostError("Unknown semantic application")
    app_id, expected_intents, expected_caps = APPS[name]
    # Each live host reads its canonical paired package; no legacy fixture fallback.
    source = repo / "mcel_apps" / ("file-explorer" if name == "file-manager" else name) / "application.js"
    report = compile_dsl_application(source)
    if not report.valid or report.normalized_ir is None:
        raise CandidateHostError(f"Invalid paired source for {name}: {report.diagnostics}")
    ir = report.normalized_ir
    if ir.get("application", {}).get("appId") != app_id or ir.get("layouts"):
        raise CandidateHostError("Unexpected application identity or authored layout")
    surface = ir.get("surfaces", [])
    if len(surface) != 1 or not surface[0].get("interfaceIntent", {}).get("hierarchy"):
        raise CandidateHostError("Missing semantic HTML hierarchy")
    intents = {x["id"]: x for x in ir.get("intents", [])}
    caps = {x["id"]: x for x in ir.get("capabilities", [])}
    effects = {x["id"]: x for x in ir.get("effects", [])}
    if set(intents) != {"intent:" + x for x in expected_intents} or set(caps) != {"capability:" + x for x in expected_caps}:
        raise CandidateHostError("Declared intents/capabilities diverge from candidate allowance")
    if any(cap.get("risk") != ("consequential" if (name=="task-manager" and cap["id"] in {"capability:task-control","capability:task-scheduling"}) or (name=="pantry" and cap["id"]=="capability:pantry-edit") or (name=="byzantine-scheduler" and cap["id"]=="capability:scheduler-remedy") or (name=="code-editor" and cap["id"] == "capability:aider-control") else "source-write" if name=="code-editor" and cap["id"] in {"capability:source-writer","capability:review-applier"} else "external-read") for cap in caps.values()):
        raise CandidateHostError("Candidate elevated capability risk")
    for intent in intents.values():
        if intent.get("operationKind") != "capability":
            if intent.get("operationKind") != "interaction" or intent.get("risk") != "local-state" or intent.get("effectRefs"):
                raise CandidateHostError("Unexpected non-read operation")
            continue
        expected_risk = "consequential" if (name=="task-manager" and intent["id"] in {"intent:terminate-process","intent:kill-process","intent:start-server","intent:restart-server","intent:shutdown-server","intent:create-schedule","intent:delete-schedule","intent:run-schedule"}) or (name=="pantry" and intent["id"] in {"intent:add-item","intent:adjust-quantity","intent:update-settings"}) or (name=="byzantine-scheduler" and intent["id"] in {"intent:mark-questionable","intent:grant-consent","intent:validate-work","intent:update-policy","intent:regenerate-work"}) or (name=="code-editor" and intent["id"] in {"intent:run-aider","intent:archive-aider-context","intent:reset-aider-context","intent:load-aider-archive"}) else "source-write" if name=="code-editor" and intent["id"] in {"intent:save-source","intent:apply-reviewed-change"} else "external-read"
        if intent.get("risk") != expected_risk or len(intent.get("effectRefs", [])) != 1:
            raise CandidateHostError("Operation risk/effect invalid")
        effect = effects.get(intent["effectRefs"][0]["ref"])
        if not effect or effect.get("effectKind") != "capability-request" or effect.get("risk") != expected_risk or effect.get("owner") != {"ref": intent["id"]}:
            raise CandidateHostError("Invalid effect authority")
        cap = caps.get(effect.get("authority", {}).get("ref"))
        if not cap or effect.get("target") != {"ref": cap["id"]} or not any(
            op.get("name") == intent.get("operation") and op.get("runtimeMethod") == intent.get("runtimeMethod") and op.get("risk") == expected_risk
            for op in cap.get("operations", [])
        ):
            raise CandidateHostError("Capability operation missing or mismatched")
    if len(effects) != sum(i.get("operationKind") == "capability" for i in intents.values()):
        raise CandidateHostError("Undeclared effects detected")
    if name == "task-manager":
        # Contract/IR drift is an authoring failure, not a second runtime map.
        route_views = task_manager_navigation_routes()
        view_intent = intents["intent:switch-view"]
        view_state = next(s for s in ir["states"] if s["id"] == "state:view")
        if (list(route_views) != view_intent["input"][0]["schema"]["enum"] or
                list(route_views) != view_state["schema"]["enum"] or
                view_state["initial"] != next(iter(route_views))):
            raise CandidateHostError("Task Manager addressable view declaration mismatch")
    if name == "code-editor":
        # The Code Editor host owns its external-job policy. MCEL only
        # interprets the generic document-editor contract; it never matches
        # operation identifiers or backend-specific job states itself.
        editor = next((node for node in ir["surfaces"][0]["nodes"]
                       if node.get("nodeKind") == "document-editor"), None)
        if editor is None:
            raise CandidateHostError("Code Editor document surface missing")
        editor["externalJob"] = {
            "launchIntent": {"ref": "intent:run-aider"},
            "statusIntent": {"ref": "intent:aider-jobs"},
            "pathArgument": "path", "filesArgument": "files",
            "pendingStatus": "aider-pending",
            "unverifiedStatus": "aider-outcome-unverified",
            "acceptedPrefix": "Aider job accepted (not completed): ",
            "acceptedMessage": "Aider accepted; job still running. Refresh Aider jobs before reopening source.",
            "pendingMessage": "Aider job pending. Refresh Aider jobs before reopening source; saving is blocked.",
            "unverifiedMessage": "Aider submission outcome unverified. Source writes are blocked for this session.",
        }
    return ir


def render_semantic_page(name: str, repo: Path = ROOT, *, promoted: bool = False, initial_view: str | None = None) -> str:
    ir = compile_semantic_app(name, repo)
    payload = json.dumps(ir, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    # Paired semantic application sources are the only authorities for the
    # verified workspace plan. Document-centric apps use declared docking
    # preferences, while existing data-monitoring plans remain unchanged.
    plan = plan_semantic_workspace(ir, repo)
    verify_semantic_workspace_plan(ir, plan, repo)
    plan_payload = json.dumps(plan, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    plan_markup = f'<script type="application/json" id="mcel-workbench-plan">{plan_payload}</script>'
    def script(path):
        content = (repo / path).read_text(encoding="utf-8")
        if "</script" in content.lower():
            raise CandidateHostError("Unsafe script asset")
        return "<script>\n" + content + "\n</script>"
    style = (repo / CSS).read_text(encoding="utf-8")
    if "</style" in style.lower():
        raise CandidateHostError("Unsafe style asset")
    if name == "code-editor":
        style += "\n" + (repo / TERMINAL_CSS).read_text(encoding="utf-8")
    title = {"file-manager":"File Manager", "task-manager":"Task Manager", "code-editor":"Code Editor", "pantry":"Pantry", "byzantine-scheduler":"Byzantine Scheduler"}[name]
    # Only the old canonical Task Manager notebook has deep-link tabs.
    # Translate a bookmarked tab to its semantic renderer-local view state.
    routes = task_manager_navigation_routes() if name == "task-manager" else {}
    if initial_view is not None and initial_view not in routes:
        raise CandidateHostError("Invalid canonical initial view")
    initial_view_payload = json.dumps(initial_view)
    navigation_routes_payload = json.dumps(routes if promoted and routes else None)
    ready_label = "Semantic application ready" if promoted else "Semantic candidate ready"
    context_label = "MCEL application" if promoted else "Candidate · Original application unchanged"
    assets = (*DIAGNOSTIC_ASSETS, WORKSPACE_LAYOUT_ASSET,
              *((DOCUMENT_WORKBENCH_ASSET,) if plan and plan.get("documentWorkbench") else ()), *ASSETS, *(("main_computer/web/applications/scripts/mcel-scm.js", "main_computer/web/applications/scripts/code-editor-scm-manifest.js", "main_computer/web/applications/scripts/mcel-sandboxed-viewport.js") if name == "code-editor" else ()))
    assets = list(assets)
    if name == "code-editor":
        assets.extend(TERMINAL_SCRIPTS)
        assets.append("main_computer/web/applications/scripts/mcel-code-editor-workspace.js")
    if promoted and (repo / CONTROLLER_JS).is_file():
        assets.insert(assets.index("main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js"), str(CONTROLLER_JS))
    if name in {"task-manager", "file-manager", "code-editor"}:
        assets.insert(0, "main_computer/web/applications/scripts/mcel-resource-navigation.js")
    scripts = "\n".join(script(x) for x in assets)
    initial_canvas = '<meta name="color-scheme" content="dark">' if name == "code-editor" else ""
    page_title = title if name == "task-manager" else f"MCEL Semantic {title}"
    mount_label = title if name == "task-manager" else f"Generated semantic {title}"
    if name == "task-manager":
        ready_label = "Task Manager ready"
    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">{initial_canvas}<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{page_title}</title><style>{style}</style></head><body class="mcel-workbench-page">
<div id="mcel-workbench" aria-label="{mount_label}"></div>
<div id="mcel-workbench-status" role="status" aria-live="polite"></div>
<script type="application/json" id="mcel-workbench-ir">{payload}</script>
{plan_markup}
{scripts}
<script>window.__mcelAppMountReady=(async function(){{"use strict";
 const status=document.getElementById("mcel-workbench-status");
 try{{const ir=JSON.parse(document.getElementById("mcel-workbench-ir").textContent);
 const repositoryWorkspace={str(name == "code-editor" and promoted).lower()}&&location.pathname==='/applications/code-editor'?await McelCodeEditorWorkspace.prepare(document.getElementById("mcel-workbench"),status):null;
 {'const port=McelSemanticReadPorts.create({appId:ir.application.appId,editorRepository:repositoryWorkspace?.repository,navigate:typeof window.__mcelDevLoopNavigate==="function"?window.__mcelDevLoopNavigate:undefined});' if name == 'code-editor' else 'const port=McelSemanticReadPorts.create({appId:ir.application.appId,navigate:typeof window.__mcelDevLoopNavigate==="function"?window.__mcelDevLoopNavigate:undefined});'}
 const workspacePlan=JSON.parse(document.getElementById("mcel-workbench-plan").textContent);
 const initialView={initial_view_payload};
 const app=McelSemanticOperationalRuntime.mount(document.getElementById("mcel-workbench"),ir,{{capabilities:port,editorWorkspace:repositoryWorkspace?.options,presentation:"expert",workspacePlan,expectedAppId:{json.dumps(APPS[name][0])},
    terminalPort:window.McelTerminalPort?.create(repositoryWorkspace?{{repository:repositoryWorkspace.repository}}:{{}}),fileWorkspaceAddress:{str(name == "file-manager" and promoted).lower()}&&location.pathname==='/applications/file-explorer',
    navigationContextLabel:"{context_label}",navigationRoutes:{navigation_routes_payload},
    initialNavigationPath:{json.dumps(routes.get(initial_view) if promoted and initial_view else None)},
    signalSchedulerIntegration:{str(name == "task-manager" or (name == "code-editor" and promoted)).lower()},
    signalSchedulerStartEnabled:{str(promoted and ((name == "task-manager" and start_certified("task-manager")) or (name == "code-editor" and start_certified("code-editor")))).lower()}}});
 window.__mcelWorkbench=Object.freeze({{app,appId:ir.application.appId}});
 if(!{str(promoted).lower()} && initialView && initialView!=="server-processes") app.execute("intent:switch-view",{{choice:initialView}}).catch(e=>{{status.dataset.error="true";status.textContent="Initial view refused: "+String(e?.message||e);}});
 status.textContent={json.dumps(ready_label)};
 if(repositoryWorkspace)await repositoryWorkspace.mount(app);
 }}catch(e){{status.dataset.error="true";status.textContent="Semantic candidate refused: "+String(e?.message||e);}}
 }})();</script></body></html>'''

    # Registry is queried on the promoted page, after the accepted app mount.
    return attach_inert_presentation(page, repo, "file-explorer" if name == "file-manager" else name, "mcel-workbench", promoted=promoted, mount_pending=name == "code-editor")
