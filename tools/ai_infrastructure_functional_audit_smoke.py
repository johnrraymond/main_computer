"""AI02: trace reviewed existing fixture tests, then build a conservative authority map.

No production services are contacted intentionally. Tests run against a disposable
source copy with a temporary user home; this is not an operating-system sandbox.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from tools import ai_infrastructure_audit_smoke as ai01

# Exact reviewed node selectors; no automatic execution of discovered tests.
def nodes(file, *names):
    return tuple(f'tests/{file}.py::{name}' for name in names)

GATES = {
    'AI02A': ('Application entrypoints', ('app_integration','agent_execution'),
        nodes('test_chat_ai_subprocess_chat_console_result','test_chat_console_ai_child_returns_completed_streamed_model_response') +
        nodes('test_rag_assisted_thinking_route','ViewportRagAssistedThinkingRouteTests::test_chat_console_rag_assisted_thinking_route_returns_output_cell_and_activity'),
        ('main_computer/chat_ai_subprocess.py','main_computer/viewport_routes_rag_assisted_thinking.py'),
        'Real Python application child handler and isolated loopback HTTP route; fake model.'),
    'AI02B': ('Inference and control', ('inference','ai_control','model_management'),
        nodes('test_providers','ProviderTests::test_ollama_provider_posts_chat','ProviderTests::test_ollama_provider_stream_error_is_terminal_with_counters','ProviderTests::test_openai_provider_calls_responses') +
        nodes('test_model_execution_contract_patch1','test_no_implicit_model_or_operation_and_no_alias_matching','test_explicit_model_operation_and_result_must_agree','test_worker_advertisements_require_real_model_and_operation','test_shared_hub_market_selects_exact_model_instead_of_cheapest_other_model') +
        nodes('test_ai_control_observer','test_observed_provider_records_prompt_messages_without_changing_response','test_ai_control_prompt_override_is_runtime_only_and_explicit','test_ai_control_profiles_are_named_sets_of_editable_composables'),
        ('main_computer/providers/ollama.py','main_computer/providers/openai_provider.py','main_computer/model_execution_contract.py','main_computer/ai_control.py'),
        'Mock transport/provider; model-operation selection, stream failure and prompt policy contracts; no live inference or provisioning.'),
    'AI02C': ('Retrieval and RAG orchestration', ('retrieval','rag_orchestration','research'),
        nodes('test_rag_retriever','test_deterministic_retriever_selects_path_and_content_matches','test_retriever_inventory_loads_upload_metadata') +
        nodes('test_rag_assisted_thinking_v4','test_v4_general_answer_does_not_use_heuristic_fast_path','test_v4_read_only_skips_docker_and_sends_chunk_context','test_v4_provider_stream_error_fails_terminal_and_skips_json_repair','test_v4_preserves_primary_trace_after_thinking_only_json_repair_failure') +
        nodes('test_rag_assisted_thinking_v2','test_v2_repairs_malformed_control_json_once','test_v2_normal_repo_file_proposal_still_blocked_by_low_retrieval_quality') +
        nodes('test_tor_web_search','DuckDuckGoHtmlParserTests::test_parse_results_extracts_real_target_from_uddg'),
        ('main_computer/rag_retriever.py','main_computer/ai/rag/orchestration.py','main_computer/ai/rag/control.py'),
        'Real retrieval and orchestration over temporary source corpus; scripted model, offline search parsing; no deep research proof.'),
    'AI02D': ('Context, recurrent knowledge and procedural skills', ('context','cognitive_memory','skills','multimodal'),
        nodes('test_text_console_clob_production','test_large_terminal_stdout_is_saved_as_side_loaded_clob','test_clob_lookup_context_uses_retrieved_lines_not_full_payload','test_clob_grounded_answer_path_bypasses_operator_scaffold_and_thread_bulk') +
        nodes('test_recurrent_thinking','test_scan_recurrent_thinking_finds_repeated_visible_project_context') +
        nodes('test_ecc_workflow','test_developer_profile_is_context_bounded_and_repo_aware','test_delivery_gate_blocks_rationalized_or_unreviewed_completion') +
        nodes('test_local_model_prompt_component_v1','test_local_model_prompt_component_calls_provider_once_and_emits_raw_result'),
        ('main_computer/ai/context.py','main_computer/text_console_clobs.py','main_computer/recurrent_thinking.py','main_computer/ecc_workflow.py','main_computer/local_model_prompt_component_v1.py'),
        'Context side-loading, recurrent artifact scan and procedural workflow fixtures; no dreaming or multimodal inference proof.'),
    'AI02E': ('Native tool and semantic execution', ('native_tools','semantic_capabilities','external_tools'),
        nodes('test_executor_tool_loop','test_tool_loop_returns_approval_request_when_auto_run_is_disabled','test_tool_loop_runs_command_output_back_into_model_until_final') +
        nodes('test_mcel_calculator_ai_tool','test_model_issued_action_round_trips_through_actual_ai_tool_dispatcher','test_tool_action_is_refused_if_extra_fields_claim_external_authority','test_missing_semantic_intent_refuses_before_node') +
        nodes('test_mcel_computer_knowledge','ComputerKnowledgeTests::test_operations_never_authorize_or_execute','ComputerKnowledgeTests::test_no_snapshot_mutation_and_exact_evidence') +
        nodes('test_mcel_knowledge_ir_bridge','BridgeTests::test_registered_multiapp_models_validate_under_existing_ir','BridgeTests::test_readonly_ops_do_not_become_runtime_intents') +
        nodes('test_mcel_promise_wave7b1a','Wave7B1ATests::test_no_fabricated_authority_identity_or_catalog_operations'),
        ('main_computer/executor_tool_loop.py','main_computer/executor_backend.py','main_computer/executor_models.py','main_computer/mcel_calculator_ai_tool.py','main_computer/mcel_knowledge/semantic_graph.py'),
        'Fake model and Docker runner; actual calculator JS engine if Node exists; semantic contracts, no production MCP integration.'),
    'AI02F': ('Governance and artifact transactions', ('compute_governance','artifact_governance'),
        nodes('test_requester_spend_enforcement','test_backend_denies_forged_authorization_and_never_calls_hub','test_approval_is_one_shot_bound_to_exact_request_and_real_gateway_path','test_atomic_budget_concurrency_and_restart','test_unknown_outcome_keeps_hold_and_refuses_excess_charge') +
        nodes('test_mcel_project_edit_transaction','test_prepare_stages_validates_packages_and_dry_runs_multi_file_overlay','test_reviewed_apply_rechecks_and_writes_complete_set_with_receipt','test_apply_blocks_touched_file_drift_without_partial_writes','test_apply_requires_explicit_review_authorization'),
        ('main_computer/requester_spend_guard.py','main_computer/mcel_project_edit_transaction.py'),
        'Disposable ledger and project; mocked hub, no paid work or live settlement.'),
    'AI02G': ('Trust, scheduling and experimental dependencies', ('consensus','scheduled_agents'),
        nodes('test_rag_trust_contract_chat_mode','TrustContractChatModeTests::test_provider_candidate_is_verified_against_cited_evidence','TrustContractChatModeTests::test_provider_cheating_claim_is_rejected','TrustContractChatModeTests::test_chat_ai_subprocess_dispatch_function_supports_trust_contract_mode') +
        nodes('test_conductor','test_conductor_schedules_and_runs_due_job','test_future_schedule_requires_explicit_confirm') +
        nodes('test_rag_code_edit_agent_guidance_smoke','test_docker_agent_command_shape_contract','test_report_contract_shape_ignores_adapter_mode_but_not_schema'),
        ('main_computer/rag_trust_contract_chat.py','main_computer/conductor.py','main_computer/rag_code_edit_agent_guidance_smoke.py'),
        'Evidence verification and disposable scheduler jobs; agent harness contract only, not live Byzantine consensus.'),
    'AI02H': ('Evaluation infrastructure', ('evaluation','model_comparison'),
        nodes('test_rag_harness','test_rag_harness_no_model_writes_replayable_artifacts','test_rag_harness_emits_activity_monitor_events') +
        nodes('test_rag_model_smoke_assembly_v1','test_rag_model_smoke_assembly_v1_lists_versioned_contracts'),
        ('main_computer/rag_harness.py','main_computer/rag_model_smoke_assembly_v1.py'),
        'Deterministic replay and benchmark assembly contract discovery; no model quality or comparison workspace certification.'),
}

# Explicit policy proposals, not inferred from names or from successful tests.
# Destinations refer to current modules unless marked proposed (new).
HOME = {
 'inference': ('main_computer/providers/ + main_computer/model_execution_contract.py','Preserve provider adapters and exact model/operation contract; inspect bypasses before routing changes.'),
 'model_management': ('main_computer/ai/model_catalog.py (proposed)','Unify existing model inventories, worker advertisements and provisioning only after inventory/selection parity.'),
 'ai_control': ('main_computer/ai_control.py','Preserve invocation observer, prompt catalog and overrides; route shared policy here.'),
 'retrieval': ('main_computer/rag_retriever.py + main_computer/rag_harness.py (review boundary)','Preserve deterministic retrieval, replay evidence, source scope and ranking; separate harness-only orchestration.'),
 'rag_orchestration': ('main_computer/ai/rag/orchestration.py','Preserve shared control, artifact and activity behavior; retire old source paths only after parity and import review.'),
 'context': ('main_computer/ai/context.py','Unify message assembly, budget accounting, attachment and CLOB retrieval; preserve provenance and redaction.'),
 'cognitive_memory': ('main_computer/ai/memory/ (proposed)','Recurrent artifact extraction is not personal dreaming; preserve existing scan and independently specify consolidation and activation.'),
 'native_tools': ('main_computer/executor_tool_loop.py + main_computer/executor_backend.py + MCEL authority','Keep model dispatch, shared request and receipt contracts, selected input mounts and MCEL intent validation; executor_service supervises infrastructure, not model tool admission.'),
 'external_tools': ('main_computer/ai/mcp_adapter.py (proposed)','MCP interoperability behind existing tool authority; standalone MCP smoke is not a production tool path.'),
 'skills': ('main_computer/ecc_workflow.py (reuse candidate); main_computer/ai/skills.py (proposed)','Preserve ECC workflow rules; distinguish developer profiles from reusable user skills.'),
 'agent_execution': ('main_computer/executor_tool_loop.py + main_computer/chat_ai_subprocess.py (current seams)','Retain child process and application adapters; consolidate shared planning and tool execution only where contracts overlap.'),
 'research': ('main_computer/ai/research.py (proposed)','Compose search and RAG with provenance and verification; do not equate search parsing with deep research.'),
 'model_comparison': ('main_computer/ai/evaluation/ (proposed)','Keep benchmark harness separate from proposed user comparison workflow; do not infer model quality.'),
 'consensus': ('main_computer/rag_trust_contract_chat.py + main_computer/ring_admission.py (review boundary)','Separate Ring 3 authorization, evidence verification and experimental guidance; do not promote CLI smoke to authority.'),
 'scheduled_agents': ('main_computer/conductor.py + main_computer/conductor_worker.py','Keep scheduling and recovery authority; agent-specific authorization and budgets need separate proof.'),
 'semantic_capabilities': ('main_computer/mcel_knowledge/ + MCEL application authority','Keep semantic graph, argument contracts, IR and evidence; semantic descriptions do not authorize side effects.'),
 'artifact_governance': ('main_computer/mcel_project_edit_transaction.py + artifact/result contracts','Preserve staging, validation, explicit approval, rollback and independent verification.'),
 'multimodal': ('main_computer/models.py + main_computer/ai/context.py','Preserve attachment/model contracts; test actual media inference separately.'),
 'compute_governance': ('main_computer/model_execution_contract.py + main_computer/requester_spend_guard.py','Preserve exact operation, identity, approval, atomic budget holds and settlement boundaries.'),
 'evaluation': ('tools/ + tests/; extract shared helpers to main_computer/ai/evaluation/ only where needed (proposed)','Separate production-used helpers from evaluation drivers; retain operator entrypoints until migration verified.'),
 'app_integration': ('Existing application route/MCEL adapters over shared AI services','Retain application-specific state, selection, revision checks and authorization; no generic app rewrite.'),
}
RAG_MIGRATION = {
 'main_computer/rag_assisted_thinking.py': ('main_computer/ai/rag/artifacts.py', 'Policy/result contracts, safe paths, verification, apply and repair helpers; preserve legacy entrypoint until callers migrate.'),
 'main_computer/rag_assisted_thinking_v2.py': ('main_computer/ai/rag/control.py', 'Intent, tool plan, retrieval quality, sanitized context, JSON recovery and payload validation; preserve callable seams.'),
 'main_computer/rag_assisted_thinking_v3.py': ('main_computer/ai/rag/activity.py', 'Activity bus, provider wrapper, history and session trace; preserve activity events and policy/result contracts.'),
 'main_computer/rag_assisted_thinking_v4.py': ('main_computer/ai/rag/orchestration.py', 'Preserve current public behavior, chunk budgeting, redaction, read-only paths and terminal failures; do not overwrite V1 in place.'),
}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding='utf-8')
    tmp.replace(path)


class TracePlugin:
    """Record function invocations during the test body, never module import alone."""
    def __init__(self, root, output):
        self.root = Path(root).resolve()
        self.output = Path(output)
        self.records = {}
        self.active = None
        self.edges = defaultdict(int)
        self.overflow = False
        self.limit = 20000

    @lru_cache(maxsize=32768)
    def rel(self, filename):
        if filename.startswith('<'):
            return None
        try:
            p = Path(filename)
            if not p.is_absolute():
                p = self.root / p
            return p.resolve().relative_to(self.root).as_posix()
        except (ValueError, OSError):
            return None

    def label(self, frame):
        if frame is None:
            return None
        path = self.rel(frame.f_code.co_filename)
        if not path or not path.startswith(('main_computer/','tests/','tools/')):
            return None
        return (path, getattr(frame.f_code,'co_qualname',frame.f_code.co_name),frame.f_code.co_firstlineno)

    def profile(self, frame, event, arg):
        if event != 'call' or self.active is None or frame.f_code.co_name.startswith('<'):
            return
        callee = self.label(frame)
        if not callee or not callee[0].startswith('main_computer/'):
            return
        caller = self.label(frame.f_back)
        key = (caller, callee)
        if key in self.edges or len(self.edges) < self.limit:
            self.edges[key] += 1
        else:
            self.overflow = True

    def pytest_runtest_logreport(self, report):
        rec = self.records.setdefault(report.nodeid, {'nodeid':report.nodeid,'phases':{},'edges':[],'trace_truncated':False})
        rec['phases'][report.when] = report.outcome
        if getattr(report,'wasxfail',None):
            rec['xfail'] = True
        # setup failures, skips, and interrupted tests are not successful traces.
        if report.when == 'teardown':
            rec['status'] = ('PASS' if rec['phases'] == {'setup':'passed','call':'passed','teardown':'passed'} and not rec.get('xfail') else
                             'FAIL' if 'failed' in rec['phases'].values() else 'SKIP_OR_INCOMPLETE')
            self.output.parent.mkdir(parents=True, exist_ok=True)
            with self.output.open('a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False)+'\n')

    def start(self, item):
        self.active = item.nodeid
        self.edges = defaultdict(int)
        self.overflow = False
        self.old_sys = sys.getprofile()
        self.old_thread = threading.getprofile()
        # Old threads retain their creation-time profiler; never let a lingering
        # fixture thread contribute evidence to a later test.
        generation = object()
        self.generation = generation
        def scoped(frame, event, arg):
            if self.generation is generation:
                self.profile(frame, event, arg)
        threading.setprofile(scoped)
        sys.setprofile(scoped)

    def stop(self, item):
        sys.setprofile(self.old_sys)
        threading.setprofile(self.old_thread)
        self.active = None
        self.generation = None
        rec = self.records.setdefault(item.nodeid, {'nodeid':item.nodeid,'phases':{}})
        rec['edges'] = [{'caller':list(caller) if caller else None,'callee':list(callee),'calls':count}
                        for (caller,callee),count in sorted(self.edges.items(),key=lambda item: str(item[0]))]
        rec['trace_truncated'] = self.overflow


def probe(output, selectors):
    import pytest
    plugin = TracePlugin(Path.cwd(), output)
    @pytest.hookimpl(hookwrapper=True, tryfirst=True)
    def pytest_runtest_call(item):
        plugin.start(item)
        try:
            yield
        finally:
            plugin.stop(item)
    # A module-like plugin plus the result collector; no extra dependency.
    import types
    hooks = types.ModuleType("ai02_trace_hooks"); hooks.pytest_runtest_call = pytest_runtest_call
    return pytest.main(['-q','-p','no:cacheprovider','--tb=short','--continue-on-collection-errors',*selectors],plugins=[plugin,hooks])


ROOT_FILES = {'pyproject.toml','conftest.py','README.md','TODO.md','ENVIRONMENT.md','setup.py','setup.cfg','pytest.ini','requirements.txt','new_patch.py','start.bat','start.ps1'}
COPY_ROOTS = {'main_computer','mcel_apps','tools','tests','scripts','pretty_docs','deploy','docker','contracts','.githooks'}
ASSET_SUFFIXES = ai01.SUFFIXES | {'.html','.css','.svg','.png','.jpg','.jpeg','.webp','.ico','.woff','.woff2','.ttf','.map','.tmpl','.csv','.tsv','.xlsx','.docx','.bin','.sol','.sh','.xml','.sql','.lock','.wasm','.mjs','.cjs','.txt','.ini','.cfg'}


def mirror_paths(root):
    if ai01.source_selection(root) == 'git_index_and_nonignored_worktree':
        proc = subprocess.run(['git','-C',str(root),'ls-files','-z','--cached','--others','--exclude-standard'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
        candidates = sorted(set(os.fsdecode(proc.stdout).split('\0'))-{''})
    else:
        candidates = []
        for base, dirs, names in os.walk(root, followlinks=False):
            parent=Path(base)
            dirs[:] = sorted(d for d in dirs if ai01.source_path((parent/d/'_').relative_to(root).as_posix()) and not ai01.is_link(parent/d))
            candidates.extend((parent/n).relative_to(root).as_posix() for n in names)
    for rel in candidates:
        if not ai01.source_path(rel):
            continue
        parts=rel.split('/')
        if len(parts)==1 and rel not in ROOT_FILES and not rel.startswith(('docker-compose','Dockerfile')):
            continue
        if len(parts)>1 and parts[0] not in COPY_ROOTS:
            continue
        p=root/rel
        if not p.is_file() or not p.resolve().is_relative_to(root):
            continue
        if any(ai01.is_link(q) for q in (p,*p.parents) if q!=root and root in q.parents):
            continue
        if p.suffix.lower() not in ASSET_SUFFIXES and p.name not in {'LICENSE','Dockerfile','Makefile'}:
            continue
        # Do not carry local credential material or environments into fixtures.
        if any(x.lower() in {'.env','.ssh','.aws','.gnupg','secrets','credentials'} for x in parts) or p.name.lower().startswith('.env.'):
            continue
        yield rel,p
    # Viewport imports its built-in game bundle at module import time. The game
    # can be a separately installed source component (and absent from Git).
    # Admit only the fixed bundled project, never arbitrary user game projects.
    game = root/'game_projects'/'webgl-demo'
    if game.is_dir() and not ai01.is_link(game) and not ai01.is_link(game.parent):
        for base, dirs, names in os.walk(game, followlinks=False):
            parent = Path(base)
            dirs[:] = sorted(d for d in dirs if d.lower() not in ai01.SKIP and not ai01.is_link(parent/d) and not d.startswith('.'))
            for name in sorted(names):
                p=parent/name
                if p.is_file() and not ai01.is_link(p) and p.resolve().is_relative_to(game.resolve()) and p.suffix.lower() in ASSET_SUFFIXES and not name.startswith('.'):
                    yield p.relative_to(root).as_posix(),p


def copy_snapshot(root, destination):
    count=0; digest=hashlib.sha256()
    for rel,p in mirror_paths(root):
        target=destination/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        data=p.read_bytes()
        target.write_bytes(data)
        digest.update(rel.encode('utf-8')+b'\0'+hashlib.sha256(data).digest())
        count+=1
    return {'files':count,'source_sha256':digest.hexdigest(),'bundled_game_manifest_present':(destination/'game_projects/webgl-demo/game.json').is_file()}


def clean_env(scratch, mirror):
    allowed={'PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','SYSTEMDRIVE','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE','OS','LANG','LC_ALL','TERM','USER','USERNAME'}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed}
    home=scratch/'home'; temp=scratch/'tmp'
    home.mkdir(exist_ok=True); temp.mkdir(exist_ok=True)
    for k in ('HOME','USERPROFILE','APPDATA','LOCALAPPDATA'):
        env[k]=str(home)
    for k in ('TEMP','TMP','TMPDIR'):
        env[k]=str(temp)
    env.update(PYTHONPATH=str(mirror),PYTHONDONTWRITEBYTECODE='1',PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONUTF8='1',PYTHONIOENCODING='utf-8',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
    return env


def read_trace(path):
    if not path.exists():
        return []
    result=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        try: result.append(json.loads(line))
        except json.JSONDecodeError: continue
    return result


def matches_selector(node, selector):
    return node == selector or node.startswith(selector+'[')


def evaluate_gate(gate, selectors, expected, records, exit_code, timed_out=False):
    passed=[r for r in records if r.get('status')=='PASS' and not r.get('trace_truncated')]
    observed={e['callee'][0] for r in passed for e in r.get('edges',[])}
    missing=[s for s in selectors if not any(matches_selector(r['nodeid'],s) for r in passed)]
    absent=[p for p in expected if p not in observed]
    if timed_out: status='TIMEOUT'
    elif any(r.get('status')=='FAIL' for r in records): status='FAIL_FIXTURE'
    elif exit_code != 0: status='BLOCKED_OR_TEST_ERROR'
    elif not missing and not absent and records and all(r.get('status')=='PASS' and not r.get('trace_truncated') for r in records): status='PASS_FIXTURE'
    else: status='PARTIAL_FIXTURE'
    return {'gate':gate,'status':status,'selectors':list(selectors),'expected_modules':list(expected),'missing_successful_selectors':missing,'missing_observed_modules':absent,'observed_modules':sorted(observed),'tests_passed':len(passed),'tests_recorded':len(records),'exit_code':exit_code,'live_certification':'NOT_RUN'}


def run_gate(gate, mirror, env, out, timeout):
    name,caps,selectors,expected,scope=GATES[gate]
    print(f'AI02 {gate} BEGIN {name} selectors={len(selectors)}',flush=True)
    trace=out/f'{gate}.trace.jsonl'; log=out/f'{gate}.pytest.log'
    command=[sys.executable,'-m','tools.ai_infrastructure_functional_audit_smoke','--_probe',str(trace),*selectors]
    start=time.monotonic(); timed_out=False
    with log.open('wb') as fh:
        process=subprocess.Popen(command,cwd=mirror,env=env,stdout=fh,stderr=subprocess.STDOUT)
        while True:
            try:
                code=process.wait(timeout=min(15,max(0.01,timeout-(time.monotonic()-start))))
                break
            except subprocess.TimeoutExpired:
                if time.monotonic()-start>=timeout:
                    timed_out=True;process.kill();code=process.wait();break
                print(f'AI02 {gate} PROGRESS elapsed={int(time.monotonic()-start)}s',flush=True)
    records=read_trace(trace)
    row=evaluate_gate(gate,selectors,expected,records,code,timed_out)
    row.update(name=name,capabilities=list(caps),scope=scope,elapsed_s=round(time.monotonic()-start,3),trace_file=trace.name,log_file=log.name)
    print(f"AI02 {gate} {row['status']} tests={row['tests_passed']}/{row['tests_recorded']} missing_modules={len(row['missing_observed_modules'])}",flush=True)
    return row,records


def build_map(inventory, gates, traces):
    evidence=defaultdict(lambda:{'tests':set(),'functions':set(),'incoming':set(),'gates':set()})
    for gate, records in traces.items():
        for record in records:
            if record.get('status')!='PASS' or record.get('trace_truncated'):
                continue
            for edge in record.get('edges',[]):
                p,fn,line=edge['callee']; e=evidence[p]
                e['tests'].add(record['nodeid']);e['functions'].add((fn,line));e['gates'].add(gate)
                if edge.get('caller'):
                    e['incoming'].add(tuple(edge['caller']))
    components=[]
    for item in inventory['inventory']:
        if item['kind']!='runtime_source':continue
        p=item['path']; e=evidence.get(p); chain=item.get('entrypoint_import_chain',[])
        caps=item.get('capabilities',[]); candidate=item.get('proposed_authority_for',[])
        destination=[HOME[c][0] for c in (candidate or caps) if c in HOME]
        action='UNRESOLVED'; reason='No sufficient behavioral evidence; retain pending review.'
        if p in RAG_MIGRATION:
            dest,reason=RAG_MIGRATION[p];destination=[dest]
            action='CONSOLIDATE_INTO' if p.endswith('_v4.py') else 'EXTRACT_SHARED_COMPONENT'
        elif p.startswith('main_computer/viewport_routes_'):
            action='RETAIN_APPLICATION_ADAPTER';reason='Keep route and authorization boundary; move only genuinely shared logic.'
        elif 'smoke' in Path(p).name or 'smoke' in item.get('classification','').lower():
            action='EXTRACT_SHARED_COMPONENT' if chain else 'MOVE_TO_EVALUATION_REVIEW'
            reason='Reachable harness must be split before relocation.' if chain else 'Evaluation candidate; review operator launch and indirect dependencies before any move.'
        elif candidate and e:
            action='KEEP_CANONICAL_CANDIDATE';reason='Proposed authority with observed passing fixture calls; production authority still unverified.'
        elif e:
            action='RETAIN_AND_REVIEW';reason='Executed during passing fixture; preserve observed callable behavior.'
        components.append({'path':p,'capabilities':caps,'proposed_authority_for':candidate,'static_chain':chain,'static_runtime_callers':item.get('direct_runtime_callers',[]),'launch_references':item.get('launch_configuration_references',[]),'fixture_observed':bool(e),'passing_tests':sorted(e['tests']) if e else [],'observed_functions':[{'symbol':f,'line':l} for f,l in sorted(e['functions'])] if e else [],'observed_callers':[list(c) for c in sorted(e['incoming'])] if e else [],'observed_gates':sorted(e['gates']) if e else [],'proposed_disposition':action,'target_homes':sorted(set(destination)),'preserve_or_review':reason,'deletion_authorized':False,'production_observed':False})
    # Include functions actually invoked even if AI01's candidate rules missed them.
    known={i['path'] for i in components}
    additional=[{'path':p,'passing_tests':sorted(e['tests']),'observed_functions':[{'symbol':f,'line':l} for f,l in sorted(e['functions'])],'observed_callers':[list(c) for c in sorted(e['incoming'])]} for p,e in sorted(evidence.items()) if p not in known]
    capabilities=[]
    for cap in inventory['capabilities']:
        c=cap['id']; target,note=HOME.get(c,(cap['target_home'],'Review required'))
        source=sorted(set(cap.get('authority_candidates',[])+cap.get('related_sources',[])))
        covered=[p for p in source if p in evidence]
        assigned=[g for g in gates if c in g['capabilities']]
        capabilities.append({'id':c,'proposed_home':target,'required_outcome':cap['required_outcome'],'preservation_requirement':note,'static_status':cap['status'],'observed_fixture_modules':covered,'gate_results':{g['gate']:g['status'] for g in assigned},'unobserved_authority_candidates':sorted(set(cap.get('authority_candidates',[]))-set(covered)),'status':'PARTIAL_FIXTURE_EVIDENCE' if covered else 'NOT_EXERCISED','production_certification':'NOT_RUN','gap_status':'UNRESOLVED_REQUIRES_REQUIREMENT_LEVEL_PROOF'})
    return components,capabilities,additional


def summary(report):
    lines=['# AI02 functional authority audit','',f"Status: {report['status']}",'','## Fixture gates','','| Gate | Result | Passing tests | Scope |','|---|---|---:|---|']
    for g in report['gates']:
        lines.append(f"| {g['gate']} {g['name']} | {g['status']} | {g['tests_passed']}/{g['tests_recorded']} | {g['scope']} |")
    lines+=['','## Proposed authority homes','','| Capability | Observed modules | Destination | Preserve / review |','|---|---:|---|---|']
    for c in report['capabilities']:
        lines.append(f"| {c['id']} | {len(c['observed_fixture_modules'])} | {c['proposed_home']} | {c['preservation_requirement']} |")
    lines+=['','## RAG migration candidates','']
    for c in report['components']:
        if c['path'] in RAG_MIGRATION:
            lines += [f"- `{c['path']}` → {', '.join(c['target_homes'])}: {c['preserve_or_review']} ({len(c['observed_functions'])} observed callable symbols)."]
    lines+=['','## Limitations','']+['- '+x for x in report['limitations']]
    return '\n'.join(lines)+'\n'


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0]=='--_probe':
        return int(probe(Path(argv[1]),argv[2:]))
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gate',choices=GATES,action='append',help='Run only selected gate(s); default all eight')
    parser.add_argument('--timeout',type=float,default=240,help='Per-gate timeout in seconds')
    parser.add_argument('--inventory-only',action='store_true',help='Produce source-based map without executing fixtures')
    args=parser.parse_args(argv)
    if args.timeout<=0:parser.error('--timeout must be positive')
    root=Path(__file__).resolve().parents[1]
    out=root/'runtime'/'reports'/'ai_infrastructure_functional_audit_smoke'/uuid.uuid4().hex
    out.mkdir(parents=True)
    print('AI02 inventory BEGIN fresh AI01 scope',flush=True)
    inventory=ai01.audit(root)
    write_json(out/'ai01_inventory.json',inventory)
    if any(inventory['checks'].get(k)!='PASS' for k in ('repository_roots','python_parse','capability_inventory','dependency_graph')):
        write_json(out/'report.json',{'schema':'mc.ai-infrastructure-functional-audit.v1','status':'BLOCKED_INVENTORY','checks':inventory['checks']})
        print(f'AI02 BLOCKED_INVENTORY report={out / "report.json"}',flush=True);return 2
    gates=[]; traces={}; snapshot=None
    if not args.inventory_only:
        with tempfile.TemporaryDirectory(prefix='mc-ai02-') as td:
            scratch=Path(td); mirror=scratch/'main_computer_test';mirror.mkdir()
            print('AI02 source-copy BEGIN',flush=True)
            snapshot=copy_snapshot(root,mirror)
            env=clean_env(scratch,mirror)
            print(f"AI02 source-copy PASS files={snapshot['files']} bundled_game_manifest={snapshot['bundled_game_manifest_present']}",flush=True)
            if not snapshot['bundled_game_manifest_present']:
                print('AI02 source-copy NOTE default game bundle absent; viewport-dependent fixtures may be blocked',flush=True)
            for gate in dict.fromkeys(args.gate or GATES):
                row,records=run_gate(gate,mirror,env,out,args.timeout)
                gates.append(row);traces[gate]=records
                write_json(out/'gate_progress.json',gates)
    components,caps,additional=build_map(inventory,gates,traces)
    status=('INVENTORY_ONLY' if args.inventory_only else ('PASS_FIXTURE_REVIEW_REQUIRED' if len(gates)==len(GATES) else 'PASS_SELECTED_FIXTURES_REVIEW_REQUIRED') if gates and all(g['status']=='PASS_FIXTURE' for g in gates) else 'REVIEW_REQUIRED_INCOMPLETE_OR_FAILED_FIXTURES')
    report={'schema':'mc.ai-infrastructure-functional-audit.v1','timestamp':datetime.now(timezone.utc).isoformat(),'status':status,'source_snapshot':snapshot,'ai01_report':'ai01_inventory.json','gates':gates,'capabilities':caps,'components':components,'additional_observed_runtime_modules':additional,'unmapped_runtime_candidates':inventory.get('unmapped_runtime_candidates',[]),'version_families':inventory.get('version_families',[]),'production_certification':'NOT_RUN','deletion_authorized':False,'limitations':['Function calls are recorded only during selected fixture test bodies in the pytest process and newly created Python threads; subprocesses, existing threads, JavaScript and native code are not traced.','Only passed, non-xfail, non-truncated tests contribute positive evidence; skipped, failed, timed out or unexecuted tests cannot prove absence.','Mocks validate the named boundary, not the substituted model, network or command execution. A CLI smoke or passing fixture does not establish production authority.','The disposable source copy and scrubbed environment isolate ordinary fixture writes; this is not an OS security sandbox. Only explicitly reviewed tests are selected; no live MCP, inference, mail, browser, paid work or settlement commands are launched intentionally.','Source copy omits runtime, history, Git metadata, ignored files (except the fixed built-in webgl-demo game dependency), unknown asset types and credential directories; missing generated or machine-specific dependencies can block a gate.','Architectural homes are proposals; no relocation or deletion is approved. Live production usage, real model quality, end-to-end authorization and untested feature requirements remain unresolved.']}
    write_json(out/'report.json',report);(out/'summary.md').write_text(summary(report),encoding='utf-8')
    for c in caps:print(f"AI02 {c['id']} {c['status']} observed={len(c['observed_fixture_modules'])} home={c['proposed_home']}",flush=True)
    print(f"AI02 {status} gates={len(gates)}/{len(GATES)} observed_candidates={sum(c['fixture_observed'] for c in components)} report={out/'report.json'}",flush=True)
    return 0 if status in {'INVENTORY_ONLY','PASS_FIXTURE_REVIEW_REQUIRED','PASS_SELECTED_FIXTURES_REVIEW_REQUIRED'} else 1


if __name__=='__main__':
    raise SystemExit(main())
