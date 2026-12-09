"""Canonical MCEL Terminal host; same element and authority port as Code Editor."""
import json
from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_applications_registry import attach_inert_presentation

ROOT = Path(__file__).resolve().parents[1]
WEB = Path('main_computer/web/applications')
TERMINAL_SCRIPTS = tuple(str(WEB/'scripts'/name) for name in (
    'mcel-element-registry.js', 'mcel-elements-core.js',
    'mcel-terminal-surface-element.js', 'mcel-terminal-port.js', 'mcel-terminal-sessions.js'))
TERMINAL_CSS = WEB/'styles/mcel-terminal-surface-element.css'


def compile_terminal_application(repo=ROOT):
    report = compile_dsl_application(repo/'mcel_apps/terminal/application.js')
    if not report.valid:
        raise ValueError(f'Terminal compilation failed: {report.diagnostics}')
    ir = report.normalized_ir
    nodes = [n for surface in ir['surfaces'] for n in surface['nodes']]
    terminal = next((n for n in nodes if n['nodeKind'] == 'terminal-surface'), {})
    navigation = next((n for n in nodes if n['nodeKind'] == 'terminal-navigation'), {})
    if (ir['application']['appId'] != 'terminal' or len(nodes) != 2
            or terminal.get('elementId') != 'element.compute.terminal'
            or navigation.get('terminal', {}).get('ref') != terminal.get('id')):
        raise ValueError('Unexpected Terminal element contract')
    return ir


def render_terminal_page(repo=ROOT):
    ir = compile_terminal_application(repo)
    def asset(path, tag):
        text = (repo/path).read_text(encoding='utf-8')
        if f'</{tag}' in text.lower():
            raise ValueError(f'Unsafe terminal asset: {path}')
        return f'<{tag}>\n{text}\n</{tag}>'
    styles = ''.join(asset(path, 'style') for path in (WEB/'styles/mcel-semantic-workbench.css', TERMINAL_CSS))
    scripts = ''.join(asset(path, 'script') for path in (WEB/'scripts/mcel-resource-navigation.js', *TERMINAL_SCRIPTS, WEB/'scripts/mcel-semantic-layout-inference.js', WEB/'scripts/mcel-semantic-operational-runtime.js'))
    payload = json.dumps(ir, ensure_ascii=True).replace('<', '\\u003c')
    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Terminal</title>{styles}
<style>#mcel-workbench [data-mcel-purpose="workspace"][data-mcel-priority="primary"]{{grid-column:2/-1;min-height:0}}@media(max-width:640px){{#mcel-workbench [data-mcel-purpose="workspace"][data-mcel-priority="primary"]{{grid-column:1/-1}}}}</style></head><body class="mcel-workbench-page">
<div id="mcel-workbench" aria-label="Native MCEL Terminal"></div><div id="mcel-workbench-status" role="status"></div>
<script type="application/json" id="mcel-workbench-ir">{payload}</script>{scripts}
<script>(function(){{"use strict";const root=document.getElementById('mcel-workbench'),status=document.getElementById('mcel-workbench-status');try{{const ir=JSON.parse(document.getElementById('mcel-workbench-ir').textContent);const app=McelSemanticOperationalRuntime.mount(root,ir,{{presentation:'expert',terminalPort:McelTerminalPort.create(),terminalWorkspaceAddress:location.pathname==='/applications/terminal'}});window.__mcelWorkbench=Object.freeze({{app,appId:'terminal'}});status.textContent='MCEL Terminal mounted';}}catch(e){{status.dataset.error='true';status.textContent='Terminal unavailable: '+String(e.message||e);throw e;}}}})();</script></body></html>'''
    return attach_inert_presentation(page, repo, 'terminal', 'mcel-workbench', promoted=True)
