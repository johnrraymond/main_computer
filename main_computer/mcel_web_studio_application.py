"""WS04: canonical Web Studio host and explicit project capability ports."""
from __future__ import annotations
import json
from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace, verify_semantic_workspace_plan
from main_computer.mcel_applications_registry import attach_inert_presentation, CONTROLLER_JS
from main_computer.mcel_phase2c_candidate_host import ROOT, CandidateHostError
from main_computer.mcel_chat_console_host import compile_chat_console

BASE = "main_computer/web/applications/scripts/"
ASSETS = tuple(BASE + name for name in (
    "mcel-resource-navigation.js", "mcel-diagnostic-early-bootstrap.js",
    "mcel-diagnostic-plugins.js", "mcel-reactivity-shadow-plugin.js",
    "mcel-app-parity-trace-plugin.js", "mcel-semantic-layout-inference.js",
    "mcel-contract.js", "mcel-law-registry.js", "mcel-style-law.js",
    "mcel-semantic-color-presentation.js")) + (str(CONTROLLER_JS), BASE + "mcel-semantic-operational-runtime.js", BASE + "mcel-web-studio-design.js", BASE + "mcel-web-studio-preview.js", BASE + "mcel-web-studio-ports.js") + tuple(BASE + name for name in (
    "calculator-core.js", "dom-bindings/chat-console.js", "chat-thread-store.js",
    "chat-thread-controller.js", "chat-console-state.js", "chat-console-code-runtime.js",
    "mcel-semantic-chat-console.js", "chat-console.js", "mcel-web-studio-chat.js", "mcel-web-studio-configuration.js", "mcel-web-studio-bootstrap.js"))
CSS = "main_computer/web/applications/styles/mcel-semantic-workbench.css"


def compile_web_studio(repo: Path = ROOT):
    report = compile_dsl_application(repo / "mcel_apps/web-studio/application.js", write_candidate=False)
    if not report.valid or report.normalized_ir is None:
        raise CandidateHostError(f"Web Studio paired source invalid: {report.diagnostics}")
    ir = report.normalized_ir
    if (ir["application"]["appId"] != "web-studio" or ir["layouts"] or len(ir["surfaces"]) != 1
            or {i["id"] for i in ir["intents"]} != {"intent:" + n for n in ("list-sites", "choose-site", "open-site", "open-file", "open-design", "stage-design", "discard-draft", "create-site", "save-file", "archive-site", "open-preview", "resize-preview", "close-preview", "set-preview-refresh", "inspect-runtime", "register-glr-package", "open-directus", "configure-backend", "configure-runtimes", "select-blog", "prepare-sqlite", "bind-directus", "prepare-blog", "start-directus", "inspect-publishing", "manage-local", "reconcile-publishing", "plan-publishing", "publish-site", "configure-target", "discover-controller", "inspect-repository", "open-revisions", "propose-ai", "propose-ai-batch", "cancel-ai", "stage-ai")}):
        raise CandidateHostError("Unexpected WS08A application contract")
    return ir


def render_web_studio_page(repo: Path = ROOT):
    ir = compile_web_studio(repo)
    plan = plan_semantic_workspace(ir, repo)
    verify_semantic_workspace_plan(ir, plan, repo)
    def payload(value):
        return json.dumps(value, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    def asset(path, tag):
        text = (repo / path).read_text(encoding="utf-8")
        if f"</{tag}" in text.lower():
            raise CandidateHostError(f"Unsafe {tag} asset: {path}")
        return f"<{tag}>\n{text}\n</{tag}>"
    scripts = "\n".join(asset(p, "script") for p in ASSETS)
    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Web Studio</title>{asset(CSS,"style")}{asset("main_computer/web/applications/styles/chat-console.css","style")}{asset("main_computer/web/applications/styles/mcel-semantic-chat-console.css","style")}</head>
<body class="mcel-workbench-page"><div id="mcel-workbench" aria-label="Web Studio"></div><div id="mcel-workbench-status" role="status" aria-live="polite"></div>
<script type="application/json" id="mcel-workbench-ir">{payload(ir)}</script>
<script type="application/json" id="mcel-workbench-plan">{payload(plan)}</script>
<script type="application/json" id="mcel-web-studio-chat-ir">{payload(compile_chat_console(repo))}</script>
{scripts}
<script>window.__mcelAppMountReady=McelWebStudioBootstrap.start();</script></body></html>'''
    return attach_inert_presentation(page, repo, "web-studio", "mcel-workbench", promoted=True)
