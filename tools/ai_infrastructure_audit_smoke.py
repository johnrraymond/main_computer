"""AI01 read-only AI/RAG authority audit. No application imports or model calls."""
from __future__ import annotations
import argparse
import ast
from collections import defaultdict, deque
from datetime import datetime, timezone
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import subprocess
import warnings
import tokenize
import uuid

# Proposed logical homes and candidate patterns, not findings or move orders.
# capability | target home | candidate authority | related source | acceptance objective
POLICY = '''inference|providers/ + model execution contract|models.py providers/*.py model_execution_contract.py|raw_ollama_stream.py nanojev_hub_request.py remote_overflow.py|Unified local, remote and distributed inference contract
model_management|shared model catalog and provisioning service||providers/*.py ai_control.py worker_runtime_supervisor.py *model*smoke*.py|Inventory, hardware suitability, provisioning, benchmarking and selection
ai_control|ai_control.py + shared AI policy|ai_control.py|local_model_prompt_component_v1.py strategic_ai_definition.py tactical_ai_service.py|Observable invocation policy, prompt registry and diagnostics
retrieval|rag_retriever.py + shared retrieval service|rag_retriever.py thinking_models.py rag_harness.py|rag_activity.py *retrieval*smoke*.py rag_quality* rag_advanced_eval* website_builder_rag_pipeline.py|Scoped ingestion, ranking, packing, provenance and evaluation
rag_orchestration|ai/rag/orchestration.py|ai/rag/orchestration.py|ai/rag/control.py ai/rag/artifacts.py ai/rag/activity.py rag_assisted_thinking_v4.py rag_assisted_thinking.py rag_assisted_thinking_v2.py rag_assisted_thinking_v3.py viewport_routes_rag_assisted_thinking.py rag_activity.py|Consolidate public orchestration; preserve reused earlier seams
context|ai/context.py|ai/context.py|catalog.py chat_console.py text_console.py text_console_clobs.py recurrent_thinking.py local_model_prompt_component_v1.py rag_assisted_thinking*.py ai/rag/control.py ai/rag/orchestration.py *logpack* *compaction*|Budgeting, compaction, attachments and provenance
cognitive_memory|shared cognitive memory and dreaming service||recurrent_thinking.py ecc_workflow.py mcel_knowledge/continuity.py *memory* *dreaming*|Observation, consolidation, reconciliation, abstraction and activation
native_tools|executor_tool_loop.py + executor_backend.py + MCEL capability authority|executor_tool_loop.py executor_backend.py executor_models.py mcel_calculator_ai_tool.py|executor_service.py docker_executor.py wsl_executor.py viewport_routes_executor.py mcel_*_ai_tool.py|Authorized discovery, validation, execution and audit
external_tools|MCP adapter behind native tool authority||*mcp* openclaw_bridge.py|User-configurable third-party tools, lifecycle, permissions and enrollment
skills|shared procedural knowledge service||ecc_workflow.py *skill*|Reusable, composable, versioned procedures
agent_execution|shared agent orchestration + native executor|executor_tool_loop.py chat_ai_subprocess.py|aider_agent.py aider_web_context.py exp_fdb_agent*.py agent_shape_smoke.py text_console.py chat_console.py openclaw_bridge.py|Plan, invoke, verify, recover and report
research|shared research workflow over RAG and search||ai_web_search.py duckduckgo_web_search.py tor_web_search.py aider_web_context.py rag_assisted_thinking*.py ai/rag/control.py ai/rag/orchestration.py *research* *web_search*|Iterative research, source verification, citations and reports
model_comparison|shared comparison and evaluation service||*model*smoke*.py *falsification* *compare* *comparison*|Parallel or blind execution, scoring and synthesis
consensus|Ring 3 and Byzantine decision boundary|rag_code_edit_agent_guidance_smoke.py|ring_admission.py *consensus* *byzantine* rag_trust_contract_chat.py|Independent reasoning, poisoning resistance and deterministic promotion
scheduled_agents|Conductor + authorized agent execution|conductor.py|conductor_worker.py viewport_routes_conductor.py *scheduled*agent*|Scheduling, recovery, cancellation, budgets and authority
semantic_capabilities|mcel_knowledge/ + MCEL authority|mcel_knowledge/*.py|mcel_application_authority.py mcel_application_ir.py|Canonical semantic capabilities and argument contracts
artifact_governance|shared artifact validation and transaction boundary|rag_terminal_artifact_contract.py rag_terminal_result_contract.py mcel_project_edit_transaction.py|rag_generated_editor* website_builder_generated_editor_pipeline.py *patch*artifact* mcel_evidence_provenance.py|Proposal, validation, approval, apply and independent verification
multimodal|shared multimodal context and retrieval service||*image*recognition* *multimodal* *png*rag* models.py|Media ingestion, model capability checks and grounding
compute_governance|existing requester, identity and worker authority|requester_spend_guard.py model_execution_contract.py|worker_runtime_supervisor.py nanojev_hub_request.py providers/hub.py providers/nanojev*.py ring_admission.py|Identity, approvals, spending limits and settlement
evaluation|shared AI evaluation and acceptance harnesses|rag_smoke_framework.py|rag_*smoke*.py rag_smoke*/*.py agent_shape_smoke.py|Separate deterministic contracts, model quality, live integration and operator diagnostics; preserve imported production seams
app_integration|application adapters over shared AI services||viewport_routes_chat_console.py viewport_routes_rag_assisted_thinking.py viewport_routes_aider.py viewport_routes_editor.py mcel_chat_console_host.py mcel_document* mcel_onlyoffice* mcel_calculator_ai_tool.py website_builder*rag* *operator*smoke*.py|Applications consume shared capabilities rather than duplicating them'''
ROOTS = ('main_computer/viewport_server.py','main_computer/viewport_route_dispatch.py','main_computer/cli.py','main_computer/viewport.py','main_computer/conductor_worker.py','main_computer/worker_runtime_supervisor.py')
SKIP = set('.git .venv venv env node_modules __pycache__ .pytest_cache .mypy_cache .ruff_cache runtime dist build diagnostics_output debug_assets debug_asset_revisions vendor site-packages reports new_patch_runs undo_bundle undo_files'.split())
SOURCE_ROOTS = {'main_computer','tools','tests','scripts','mcel_apps','pretty_docs','deploy','docker','contracts','.githooks'}
SUFFIXES = {'.py','.js','.ts','.tsx','.jsx','.md','.toml','.txt','.json','.yaml','.yml','.ps1','.bat'}
# Explicit artifact boundaries apply even to accidentally tracked files.
EXCLUDED_TREES = ('tools/patching/reports',)

SELF = {'tools/ai_infrastructure_audit_smoke.py','tests/test_ai_infrastructure_audit_smoke.py'}
DISCOVERY = re.compile(r'(?:^|[/_\-])(?:rag|ai|llm|mcp|agent|agents|aider|thinking|memory|dreaming|embedding|retrieval|retriever|prompt|prompts|inference|consensus|byzantine|skill|skills|research|context|compaction|executor|multimodal|nanojev|clobs|ecc|openclaw|model)(?:[/_\-.]|$)',re.I)
PACKAGES = set('mcp ollama openai chromadb faiss sentence_transformers langchain llama_index graphify graphifyy transformers anthropic playwright'.split())

def source_path(rel):
    parts = rel.split('/')
    if not parts or any(x in {'', '.', '..'} for x in parts):
        return False
    if len(parts) > 1 and parts[0].lower() not in SOURCE_ROOTS:
        return False
    if any(x.lower() in SKIP for x in parts[:-1]):
        return False
    return not any(rel.lower() == x or rel.lower().startswith(x + '/') for x in EXCLUDED_TREES)


def is_link(path):
    return path.is_symlink() or getattr(path, 'is_junction', lambda: False)()


def eligible(root, rel):
    if rel in SELF or not source_path(rel):
        return None
    p = root / rel
    if p.suffix.lower() not in SUFFIXES or not p.is_file():
        return None
    # Check ancestors as well as the file itself for Windows junctions/symlinks.
    if any(is_link(q) for q in (p, *p.parents) if q != root and root in q.parents):
        return None
    if not p.resolve().is_relative_to(root):
        return None
    return p


def source_selection(root):
    return 'git_index_and_nonignored_worktree' if (root / '.git').exists() else 'source_archive_allowlist'


def files(root):
    if source_selection(root) == 'git_index_and_nonignored_worktree':
        # Scan current worktree bytes, not HEAD or cached historical content.
        # Include newly applied, untracked source patches unless ignored.
        # If Git fails, fail closed rather than recursively scanning the tree.
        command = ['git', '-C', str(root), 'ls-files', '-z', '--cached', '--others', '--exclude-standard']
        command += ['--exclude=' + pattern for pattern in sorted(SKIP)]
        command += ['--exclude=tools/patching/reports/']
        proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        for rel in sorted(set(os.fsdecode(proc.stdout).split('\0')) - {''}):
            p = eligible(root, rel)
            if p is not None:
                yield rel, p
        return
    # Exported source archives lack Git metadata. Restrict traversal to known
    # source roots, and prune excluded trees before entering them.
    for base, dirs, names in os.walk(root, followlinks=False):
        parent = Path(base)
        dirs[:] = sorted(d for d in dirs
                         if source_path((parent / d / '_').relative_to(root).as_posix())
                         and not is_link(parent / d))
        for name in sorted(names):
            rel = (parent / name).relative_to(root).as_posix()
            p = eligible(root, rel)
            if p is not None:
                yield rel, p

def module_name(p):
    return p[:-3].replace('/','.').removesuffix('.__init__')

def kind(p):
    if p.startswith('tests/') or '/tests/' in p or Path(p).name.startswith('test_'): return 'test'
    if p.startswith(('tools/','scripts/')): return 'operator'
    if p.startswith('main_computer/'): return 'runtime_source'
    return 'other'

def matches(p, patterns):
    local=p.removeprefix('main_computer/')
    return any(fnmatchcase(local,s) for s in patterns.split())

def import_edges(tree, module, package, modules):
    edges=defaultdict(set)
    def add(name,line):
        if name in modules and name!=module: edges[modules[name]].add(line)
    for n in ast.walk(tree):
        if isinstance(n,ast.Import):
            for a in n.names: add(a.name,n.lineno)
        elif isinstance(n,ast.ImportFrom):
            parts=package.split('.') if package else []
            if n.level>len(parts): continue
            prefix='.'.join(parts[:len(parts)-n.level+1]) if n.level else ''
            name='.'.join(x for x in (prefix,n.module or '') if x)
            add(name,n.lineno)
            for a in n.names: add('.'.join(x for x in (name,a.name) if x),n.lineno)
        elif isinstance(n,ast.Call) and n.args and isinstance(n.args[0],ast.Constant) and isinstance(n.args[0].value,str):
            f=n.func
            if (isinstance(f,ast.Name) and f.id in {'import_module','__import__'}) or (isinstance(f,ast.Attribute) and f.attr=='import_module'): add(n.args[0].value,n.lineno)
    return {p:sorted(v) for p,v in sorted(edges.items())}

def reachable(graph,roots):
    chains={r:[r] for r in roots}; queue=deque(roots)
    while queue:
        p=queue.popleft()
        for d in graph.get(p,{}):
            if d not in chains: chains[d]=chains[p]+[d]; queue.append(d)
    return chains

def audit(root):
    root=Path(root).resolve(); paths=dict(files(root))
    modules={module_name(p):p for p in paths if p.endswith('.py')}
    graph={}; errors=[]; parse_warnings=[]; external=defaultdict(set); symbols={}
    for p in sorted(modules.values()):
        try:
            with warnings.catch_warnings(record=True) as captured:
                warnings.simplefilter('always', SyntaxWarning)
                warnings.simplefilter('always', DeprecationWarning)
                with tokenize.open(paths[p]) as f: tree=ast.parse(f.read(),filename=p)
            for w in captured:
                parse_warnings.append({'path':p,'line':w.lineno,'category':w.category.__name__,'message':str(w.message)})
        except (SyntaxError,UnicodeError,OSError,ValueError) as e:
            errors.append({'path':p,'error_type':type(e).__name__,'line':getattr(e,'lineno',None)}); continue
        name=module_name(p); package=name if p.endswith('/__init__.py') else name.rpartition('.')[0]
        graph[p]=import_edges(tree,name,package,modules)
        symbols[p]=[n.name for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))]
        for n in ast.walk(tree):
            names=[a.name for a in n.names] if isinstance(n,ast.Import) else [n.module or ''] if isinstance(n,ast.ImportFrom) and not n.level else []
            for name in names:
                if name.split('.')[0] in PACKAGES: external[name].add(p)
    reverse=defaultdict(set)
    for p,deps in graph.items():
        for d in deps: reverse[d].add(p)
    roots=[p for p in ROOTS if p in graph]; chains=reachable(graph,roots)
    runtime={p for p in graph if kind(p)=='runtime_source'}
    candidates={p for p in graph if DISCOVERY.search(p) and kind(p)!='other'}
    policies={}
    for line in POLICY.splitlines():
        cid,home,authority,related,objective=line.split('|')
        a={p for p in runtime if matches(p,authority)}; b={p for p in runtime if matches(p,related)}-a
        candidates.update(a|b); policies[cid]=(home,a,b,objective)
    core={p for _,a,b,_ in policies.values() for p in a|b}
    candidates.update(p for q in core for p in reverse[q] if p in graph and kind(p)!='other')
    named_tests=defaultdict(list)
    for p in sorted(graph):
        if kind(p)=='test': named_tests[Path(p).stem].append(p)
    launch_refs=defaultdict(set)
    launch_re=re.compile(r'\b(?:main_computer|tools|scripts)\.[A-Za-z_][A-Za-z_0-9.]*')
    for p,f in paths.items():
        if f.suffix.lower() not in {'.ps1','.bat','.toml','.yml','.yaml','.json'}: continue
        try:
            if f.stat().st_size>2_000_000: continue
            content=f.read_text(encoding='utf-8-sig',errors='replace')
        except OSError: continue
        for name in set(launch_re.findall(content)):
            target=modules.get(name)
            if target in candidates: launch_refs[target].add(p)
    rows={}
    for p in sorted(candidates):
        roles=[c for c,(_,a,b,_) in policies.items() if p in a|b]; proposed=[c for c,(_,a,_,_) in policies.items() if p in a]
        callers=sorted(reverse[p]); typ=kind(p)
        if typ=='test': status,action='TEST_EVIDENCE','Retain; execute separately.'
        elif p in chains and proposed: status,action='REACHABLE_AUTHORITY_CANDIDATE','Certify contract and authority; retain.'
        elif p in chains: status,action='REACHABLE_DEPENDENCY','Retain; review role and shared seams.'
        elif typ=='operator': status,action='OPERATOR_OR_HARNESS','Review purpose; retain pending evaluation.'
        elif proposed: status,action='AUTHORITY_CANDIDATE_UNVERIFIED','Trace entrypoint and certify.'
        elif 'smoke' in Path(p).stem or 'rag_smoke' in p: status,action='EVALUATION_OR_OPERATOR_CANDIDATE','Verify evaluation purpose and retain until acceptance dependencies are understood.'
        elif callers or launch_refs[p]: status,action='REFERENCED_UNMOUNTED','Review callers and launch evidence; determine role.'
        else: status,action='NO_STATIC_CALLERS_FOUND','Investigate dynamic/CLI entrypoints before retirement.'
        consumer_of=sorted({c for d in graph[p] for c,(_,a,b,_) in policies.items() if d in a|b})
        rows[p]={'path':p,'kind':typ,'classification':status,'capabilities':roles,'proposed_authority_for':proposed,'consumes_capabilities':consumer_of,'target_homes':sorted({policies[c][0] for c in roles}) or (['test and acceptance suite'] if typ=='test' else ['operator tooling'] if typ=='operator' else ['consumer adapter; review boundary'] if consumer_of else ['UNASSIGNED: manual review']),'entrypoint_import_chain':chains.get(p,[]),'direct_callers':callers,'direct_runtime_callers':[q for q in callers if q in runtime],'direct_test_imports':[q for q in callers if kind(q)=='test'],'name_matched_tests':named_tests['test_'+Path(p).stem],'imports':graph[p],'top_level_symbols':symbols[p],'launch_configuration_references':sorted(launch_refs[p]),'action':action}
    caps=[]
    for cid,(home,a,b,objective) in policies.items():
        associated=a|b; tests=sorted({q for p in associated for q in rows[p]['direct_test_imports']+rows[p]['name_matched_tests']})
        consumers=sorted({q for p in associated for q in reverse[p] if q in runtime and q not in associated})
        reachable_a=sorted(a&chains.keys())
        state='AUTHORITY_CANDIDATE_REACHABLE' if reachable_a else 'AUTHORITY_CANDIDATE_UNVERIFIED' if a else 'RELATED_SOURCE_ONLY' if b else 'NO_MATCHED_IMPLEMENTATION'
        # Include smoke and test evidence separately even for not-yet-native capabilities.
        probes=sorted(p for p,r in rows.items() if r['kind']!='runtime_source' and ((cid=='external_tools' and 'mcp' in Path(p).stem) or (cid=='cognitive_memory' and re.search('memory|dreaming',Path(p).stem))))
        caps.append({'id':cid,'target_home':home,'required_outcome':objective,'status':state,'authority_candidates':sorted(a),'reachable_authority_candidates':reachable_a,'related_sources':sorted(b),'reachable_related_sources':sorted(b&chains.keys()),'direct_runtime_consumers':consumers,'test_evidence':tests,'additional_probe_candidates':probes,'functional_certification':'NOT_RUN','action':'Certify authority and resolve overlapping responsibilities.' if a else 'Inspect related source; establish shared authority; implement only verified gaps.' if b else 'Investigate missing capability; define acceptance contract.'})
    versions=defaultdict(list)
    for p in sorted(candidates):
        if p in runtime: versions[re.sub(r'_v\d+(?=\.py$)','',p)].append(p)
    families=[{'family':base,'members':members,'reachable_members':[p for p in members if p in chains],'internal_dependencies':[{'from':p,'to':d,'lines':graph[p][d]} for p in members for d in graph[p] if d in members],'action':'Review overlap; preserve referenced versions; no deletion inferred.'} for base,members in sorted(versions.items()) if len(members)>1]
    unmapped=[p for p,r in rows.items() if r['kind']=='runtime_source' and not r['capabilities'] and DISCOVERY.search(p)]
    checks={'repository_roots':'PASS' if roots and 'main_computer/providers/base.py' in graph else 'FAIL','python_parse':'PASS' if not errors else 'INCOMPLETE','capability_inventory':'PASS' if len(caps)==len(POLICY.splitlines()) else 'FAIL','dependency_graph':'PASS' if roots and graph else 'FAIL','policy_review':'REVIEW_REQUIRED','functional_acceptance':'NOT_RUN'}
    return {'schema':'mc.ai-infrastructure-audit.v1','timestamp':datetime.now(timezone.utc).isoformat(),'status':'FAIL' if 'FAIL' in checks.values() else 'INCOMPLETE' if errors else 'PASS_AUDIT_REVIEW_REQUIRED','checks':checks,'scope':{'python_files_parsed':len(graph),'files_seen':len(paths),'entrypoints':roots,'missing_entrypoints':sorted(set(ROOTS)-set(roots)),'excluded_directories':sorted(SKIP),'excluded_trees':list(EXCLUDED_TREES),'source_selection':source_selection(root),'source_roots':sorted(SOURCE_ROOTS)},'capabilities':caps,'inventory':list(rows.values()),'version_families':families,'unmapped_runtime_candidates':unmapped,'external_package_imports':{k:sorted(v) for k,v in sorted(external.items())},'parse_errors':errors,'parse_warnings':parse_warnings,'remediation_queue': [{'capability':c['id'],'target_home':c['target_home'],'action':c['action'],'acceptance_objective':c['required_outcome']} for c in caps], 'limitations':['Policy targets are proposed logical homes, not file move orders.','Static reachability is not proof of runtime execution, authority or feature completeness. Conditional, type-only and unused imports can appear reachable; computed imports and non-Python wiring can be missed.','Test imports and name matches establish test presence, not coverage or a passing result.','No application code, model, server or network operation is executed.','Git mode includes tracked and nonignored untracked source in the current worktree; archive mode uses known source roots without Git ignore metadata. Historical reports and generated trees are excluded in both modes. New source roots require explicit enrollment.','No-match and related-only findings require semantic review. No file is approved for deletion.']}


def markdown(report):
    lines=['# AI01 — AI infrastructure authority audit','',f"Status: `{report['status']}`",'',f"Python files parsed: {report['scope']['python_files_parsed']}; inventoried candidates: {len(report['inventory'])}; source selection: {report['scope']['source_selection']}; parse warnings: {len(report['parse_warnings'])}",'','| Capability | Proposed home | Evidence status | Authority | Related | Tests |','|---|---|---|---:|---:|---:|']
    for c in report['capabilities']:
        lines.append(f"| {c['id']} | {c['target_home']} | {c['status']} | {len(c['authority_candidates'])} | {len(c['related_sources'])} | {len(c['test_evidence'])} |")
    for c in report['capabilities']:
        lines+=['','## '+c['id'],'',c['required_outcome'],'','Proposed home: '+c['target_home'],'','Action: '+c['action']]
        for key,label in [('authority_candidates','Authority candidates'),('related_sources','Related sources'),('direct_runtime_consumers','Direct runtime consumers'),('test_evidence','Test evidence (not executed)'),('additional_probe_candidates','Additional smoke candidates')]:
            lines+=['',label+': '+(', '.join(f'`{p}`' for p in c[key]) or 'None identified')]
    lines+=['','## Version families','']
    for f in report['version_families']:
        lines.append('- '+f['family']+': '+', '.join(f['members'])+'; '+f['action'])
        for e in f['internal_dependencies']: lines.append(f"  - `{e['from']}` imports `{e['to']}` at lines {e['lines']}")
    lines+=['','## Unmapped runtime candidates','']+['- `'+p+'`' for p in report['unmapped_runtime_candidates']]
    lines+=['','## Limitations','']+['- '+s for s in report['limitations']]
    return '\n'.join(lines+['','See report.json for per-file import edges, entrypoint chains, callers, symbols, tests and parse errors.',''])


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--root',type=Path,default=Path.cwd(),help='MC repository root'); args=parser.parse_args(argv); root=args.root.resolve()
    if not (root/'main_computer').is_dir() or not (root/'tools').is_dir(): parser.error('root must contain main_computer/ and tools/')
    print(f'AI01 inventory BEGIN source_selection={source_selection(root)}',flush=True)
    try:
        report=audit(root)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f'AI01 source-selection FAIL {exc}',flush=True)
        return 1
    print(f"AI01 inventory files={report['scope']['files_seen']} python={report['scope']['python_files_parsed']} parse_warnings={len(report['parse_warnings'])}",flush=True)
    for check,state in report['checks'].items(): print(f'AI01 {check} {state}',flush=True)
    for c in report['capabilities']: print(f"AI01 {c['id']} {c['status']} authority={len(c['authority_candidates'])} related={len(c['related_sources'])} tests={len(c['test_evidence'])} home={c['target_home']}",flush=True)
    out=root/'runtime'/'reports'/'ai_infrastructure_audit_smoke'/uuid.uuid4().hex; out.mkdir(parents=True,exist_ok=False)
    (out/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8'); (out/'summary.md').write_text(markdown(report),encoding='utf-8')
    print(f"AI01 {report['status']} inventory={len(report['inventory'])} unmapped={len(report['unmapped_runtime_candidates'])} report={out/'report.json'}",flush=True)
    return 0 if report['status']=='PASS_AUDIT_REVIEW_REQUIRED' else 1

if __name__=='__main__': raise SystemExit(main())
