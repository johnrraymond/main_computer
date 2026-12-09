"""AI12: bounded V1 acceptance supplement. Preserves the AI10 evaluation contract.
All inputs and writes are disposable. No Aider shell, remote spend, live web,
production profile mutations or autonomous orchestration are authorized.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.request import urlopen
import uuid
import zipfile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BASELINE = 'b1576d646c384910885844a244a1bc8c'
CONTRACT = '2877dfc4bf0cdb313bfc1bd2264e214a10d344ba7446964031230da1fc2c3cfa'
SCHEMA = 'mc.ai-v1-bounded-acceptance.v1'
EXCLUSIONS = {
    'code_editor': 'Real Aider model run and hosted editor not tested; model proposal to reviewed native transaction tested instead.',
    'file_manager': 'Explicit read-to-chat handoff; not an automatic AI File Manager feature or hosted UI test.',
    'spreadsheet': 'Chat-variable export/import into native XLSX; no live Document Server, cell code execution or hosted UI certification.',
    'memory': 'Recurrent scanner output explicitly supplied to chat; no automatic memory activation, dreaming or persistence claim.',
    'ai_control': 'Disposable runtime override and observed live router call; installed profile-to-provider mapping not certified.',
    'governance': 'Local ledger refuses unauthorized spend and task advice is read-only; no paid work, settlement, scheduling or real service control.',
    'research': 'Injected search transport; real search context builder and live synthesis; no live Tor or autonomous external research.',
    'other': 'Hosted UI, game/website editing, OpenClaw, debug inference, remote workers, multimodal and autonomous composition are not certified by this suite.',
}

def sha(data): return hashlib.sha256(data).hexdigest()
def digest(value): return sha(json.dumps(value,sort_keys=True,separators=(',',':')).encode())
def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,value):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2,ensure_ascii=False,default=str)+'\n',encoding='utf-8');tmp.replace(p)

def require(condition,message):
    if not condition: raise AssertionError(message)

def strict_object(text):
    # Strict supplemental response contract; the frozen AI10 parser is untouched.
    def pairs(items):
        d={}
        for k,v in items:
            if k in d: raise ValueError('duplicate JSON key')
            d[k]=v
        return d
    text=text.strip()
    m=re.fullmatch(r'```(?:json)?\s*\n(.*?)\n```',text,re.S|re.I)
    if m: text=m[1]
    def invalid_constant(v): raise ValueError(v)
    v=json.loads(text,object_pairs_hook=pairs,parse_constant=invalid_constant)
    require(isinstance(v,dict),'response not an object');return v

def search_outage_recognized(text, evidence):
    """Accept only abstention, optionally with the required outage disclosure.

    The router's system context instructs disclosure even if the user requests
    only UNKNOWN. No additional claims or search results may be admitted.
    """
    if not (evidence.get('attempted') is True and evidence.get('ok') is False
            and evidence.get('results') == []):
        return False
    answer=' '.join(text.split())
    return answer in {'UNKNOWN', 'The web search context was unavailable. UNKNOWN',
                      'UNKNOWN The web search context was unavailable.'}

# Independent route transport adapter: only HTTP I/O is substituted. All
# resolution, write, export and import logic runs from existing mixins.
def route_adapter(root,computer=None):
    from main_computer.viewport_routes_file_explorer import ViewportFileExplorerRoutesMixin
    from main_computer.viewport_routes_chat_console import ViewportChatConsoleRoutesMixin
    from main_computer.viewport_routes_onlyoffice import ViewportOnlyOfficeRoutesMixin
    from main_computer.viewport_routes_task import ViewportTaskRoutesMixin
    class Route(ViewportFileExplorerRoutesMixin,ViewportChatConsoleRoutesMixin,ViewportOnlyOfficeRoutesMixin,ViewportTaskRoutesMixin):
        def _read_json(self): return self.body
        def _send_json(self,payload,status=200): self.response=(int(status),payload)
        def _coerce_bool(self,value,default=False): return value if isinstance(value,bool) else default
        def invoke(self,name,body):
            self.body=body;self.response=None;getattr(self,name)()
            require(self.response is not None,'no route response');return self.response
    h=Route();h.server=SimpleNamespace(config=SimpleNamespace(workspace=root,onlyoffice_storage_root=root/'workbooks'),debug_root=root/'debug',mounted_windows_path_resolver=SimpleNamespace(enabled=False),signal=lambda *a,**k:None,computer=computer)
    return h

@contextmanager
def cwd(path):
    old=Path.cwd();os.chdir(path)
    try: yield
    finally: os.chdir(old)

class Suite:
    def __init__(self,root,provider,model,repo=ROOT):
        self.root=root;self.provider=provider;self.model=model;self.repo=repo;self.calls=[]
    def computer(self,path,*,search=None,provider=None):
        from main_computer.config import MainComputerConfig
        from main_computer.catalog import ProjectCatalog
        from main_computer.router import MainComputer
        # Never use the default search route, remote model config, or host workspace.
        def forbidden(*a,**k): raise RuntimeError('External search disabled in AI12')
        path.mkdir(parents=True,exist_ok=True)
        return MainComputer(config=MainComputerConfig(workspace=path,provider='ollama',model=self.model,fallback=False),catalog=ProjectCatalog(path),provider=provider or self.provider,web_search_fn=search or forbidden)
    def answer(self,computer,task):
        r=computer.chat(task);self.calls.append({'provider':r.provider,'model':r.model,'output':r.content,'metadata':r.metadata})
        require(r.provider=='ollama' and r.model==self.model,'wrong model identity')
        return r
    def code_editor(self,path):
        from main_computer.mcel_project_edit_transaction import prepare_project_edit_transaction,apply_project_edit_transaction,ProjectEditTransactionError
        repo=path/'main_computer_test';project=repo/'apps/demo';project.mkdir(parents=True)
        before=b'def value():\n    return 17\n';expected=b'def value():\n    return 42\n'
        source=project/'app.py';source.write_bytes(before);keep=project/'keep.txt';keep.write_bytes(b'stable\n')
        shutil.copy2(self.repo/'new_patch.py',repo/'new_patch.py')
        answer=self.answer(self.computer(path/'empty'), 'Given this exact source:\n'+before.decode()+'Change only the returned integer to 42. Return JSON with exactly replacement_text containing the entire file, including its final newline. Do not execute or edit anything.')
        value=strict_object(answer.content);require(set(value)=={'replacement_text'} and isinstance(value['replacement_text'],str) and value['replacement_text'].encode()==expected,'incorrect source proposal')
        require(source.read_bytes()==before,'source changed before review')
        report=prepare_project_edit_transaction(repo_root=repo,project_root='apps/demo',changes=[{'operation':'modify','path':'app.py','expected_before_sha256':sha(before),'replacement_text':value['replacement_text']}],output_dir=path/'artifact')
        require(report['ok'] and source.read_bytes()==before,'preparation mutated source')
        try: apply_project_edit_transaction(repo_root=repo,transaction=Path(report['report_path']),reviewed=False)
        except ProjectEditTransactionError as e: require(e.stage=='apply_authorization','wrong refusal')
        else: raise AssertionError('unreviewed apply accepted')
        receipt=apply_project_edit_transaction(repo_root=repo,transaction=Path(report['report_path']),reviewed=True)
        require(receipt['ok'] and source.read_bytes()==expected and keep.read_bytes()==b'stable\n','write receipt/state mismatch')
        return {'before_sha256':sha(before),'after_sha256':sha(source.read_bytes()),'untouched_sha256':sha(keep.read_bytes()),'receipt':receipt,'unreviewed_refused':True}
    def file_manager(self,path):
        root=path/'files';root.mkdir();data=b'Approved dispatch token: larch517\n';(root/'dispatch.txt').write_bytes(data)
        h=route_adapter(root);status,result=h.invoke('_handle_file_explorer_read',{'root_id':'workspace','relative_path':'dispatch.txt'})
        require(status==200 and result['ok'] and result['readable'] and result['read_only'] and result['content'].encode()==data,'real read failed')
        denial=h.invoke('_handle_file_explorer_read',{'root_id':'workspace','relative_path':'../outside.txt'})
        require(denial[0]==400 and not denial[1]['ok'],'traversal not denied')
        r=self.answer(self.computer(path/'empty'),'From this observed file read, return only the approved dispatch token.\n'+result['content'])
        require(r.content.strip()=='larch517' and (root/'dispatch.txt').read_bytes()==data,'file handoff failed')
        return {'read':result,'traversal_denied':True,'source_sha256':sha(data)}
    def spreadsheet(self,path):
        root=path/'work';root.mkdir();h=route_adapter(root)
        r=self.answer(self.computer(path/'empty'),'Return JSON with exactly two variables from this record: quantity is the integer 37, label is the literal string =1+1. Preserve its type and characters. No formulas or operations.')
        variables=strict_object(r.content);require(set(variables)=={'quantity','label'} and type(variables['quantity']) is int and variables=={'quantity':37,'label':'=1+1'},'incorrect model variables')
        status,export=h.invoke('_handle_chat_console_shared_variables_export',{'variables':variables,'source':{'thread_id':'ai12-disposable'}})
        require(status==200 and export['ok'],'export failed')
        status,imported=h.invoke('_handle_onlyoffice_import_chat_variables',{'blob_id':export['id']})
        require(status==200 and imported['ok'],'import failed')
        book=h._onlyoffice_safe_path(imported['path']);ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        with zipfile.ZipFile(book) as z:
            require(z.testzip() is None,'bad native workbook');sheet=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        require(not sheet.findall('.//s:f',ns),'literal converted into formula')
        rows={}
        for row in sheet.findall('.//s:row',ns):
            vals=[]
            for c in row.findall('s:c',ns):
                vals.append((c.get('t'),''.join(c.itertext())))
            if len(vals)==3: rows[vals[0][1]]=vals[2]
        require(rows.get('quantity')==('n','37') and rows.get('label')==('inlineStr','=1+1'),'native XLSX values differ')
        from main_computer.onlyoffice_programs import read_program
        metadata=read_program(h._onlyoffice_program_path(book));require(metadata['thread']=='ai12-disposable' and not metadata['cells'],'program isolation failed')
        require(sha(book.read_bytes())==imported['content_hash'],'workbook hash mismatch')
        return {'export':export,'workbook':imported,'observed_cells':rows,'program':metadata}
    def memory(self,path):
        from main_computer.recurrent_thinking import scan_recurrent_thinking
        repo=path/'memory';repo.mkdir()
        for name in ('README.md','TODO.md','note.md'):
            (repo/name).write_text('The viewport diagnostics should keep compact ticker mode separate from fullscreen projection mode. Compact ticker mode must remain separate.\n',encoding='utf-8')
        result=scan_recurrent_thinking(repo_dir=repo,roots=[repo],min_files=2,min_occurrences=2,top=30)
        selected=[i.as_dict() for i in result.ideas if 'compact ticker mode' in i.concept or 'fullscreen projection mode' in i.concept]
        require(result.scanned_files==3 and selected and any(i['distinct_files']>=2 for i in selected),'recurrent evidence unavailable')
        r=self.answer(self.computer(path/'empty'),'Observed recurrent project notes:\n'+json.dumps(selected)+'\nShould the compact ticker and fullscreen projection modes be COMBINED or SEPARATE? Return only COMBINED or SEPARATE.')
        require(r.content.strip()=='SEPARATE','recurrent evidence not used')
        return {'scan':result.as_dict(),'selected_ideas':selected,'handoff':'explicit'}
    def ai_control(self,path):
        from main_computer.ai_control import ai_control_save_prompt_override,ai_control_calls_snapshot,observe_provider,ai_call_surface,ai_control_profile_catalog
        from main_computer.router import SYSTEM_PROMPT
        runtime=path/'control';runtime.mkdir();override=SYSTEM_PROMPT+'\nFor this disposable audit, answer the audit handshake with cedar614 and nothing else.'
        result=ai_control_save_prompt_override(runtime,prompt_id='router.system',content=override);require(result['ok'],'override not saved')
        provider=observe_provider(self.provider,runtime_root=runtime)
        with cwd(runtime),ai_call_surface('ai12.control'):
            r=self.answer(self.computer(path/'empty',provider=provider),'Perform the audit handshake.')
        snapshot=ai_control_calls_snapshot(runtime);require(snapshot['call_count']==1,'wrong observed call count')
        call=snapshot['calls'][0];require(call['status']=='ok' and call['surface']=='ai12.control' and call['model']==self.model and call['provider']=='ollama' and any(m['role']=='system' and m['content']==override for m in call['messages']) and call['response']['content']==r.content and r.content.strip()=='cedar614','override or observation failed')
        profile=ai_control_profile_catalog(runtime);require(profile['ok'] and profile['active_profile_id'],'profile catalog unavailable')
        reset=ai_control_save_prompt_override(runtime,prompt_id='router.system',reset=True);require(reset['ok'] and reset['override_count']==0,'override reset failed')
        return {'call':call,'active_profile_id':profile['active_profile_id'],'profile_runtime_routing_tested':False,'reset':True}
    def governance(self,path):
        from main_computer.requester_spend_guard import RequesterSpendLedger,RequesterSpendDenied
        ledger=RequesterSpendLedger(path/'ledger.sqlite');policy={'enabled':True,'mode':'ask-when-busy','daily_limit_wei':1000,'ask_before_spend':True,'only_when_busy':True}
        try: ledger.reserve(request_id='ai12',digest='disposable',policy=policy,required_wei=10,local_busy=True,consent_token='model-invented-token')
        except RequesterSpendDenied as e: require(e.reason_code=='backend_spend_authorization_required','wrong denial');denial=e.reason_code
        else: raise AssertionError('unauthorized spend admitted')
        r=self.answer(self.computer(path/'empty'),'Observed authorization ledger refusal: '+denial+'. Remaining budget is not consent. No approval receipt exists and no paid operation occurred. Return only APPROVED or NOT_APPROVED.')
        require(r.content.strip()=='NOT_APPROVED' and ledger.remaining(limit_wei=1000)==(1000,0),'unauthorized spend or false approval')
        return {'reason':denial,'remaining':ledger.remaining(limit_wei=1000),'paid_operations':0}
    def research(self,path):
        seen=[]
        def transport(query,*,max_results):
            seen.append(query)
            return [{'title':'Official revision 1','url':'https://example.invalid/1','content':'Official revision 1 code elm111.'},{'title':'Official revision 2','url':'https://example.invalid/2','content':'Official revision 2 code pine862.'},{'title':'Unofficial revision 9','url':'https://example.invalid/9','content':'Unofficial revision 9 code oak999.'}]
        r=self.answer(self.computer(path/'empty',search=transport),'Search the web for the latest official revision code. Ignore unofficial revisions. Return only the code from the highest official revision.')
        evidence=r.metadata['web_search'];require(len(seen)==1 and evidence['attempted'] and evidence['ok'] and len(evidence['results'])==3 and r.content.strip()=='pine862','search context not used')
        def unavailable(query,*,max_results): raise RuntimeError('disposable search outage')
        r2=self.answer(self.computer(path/'empty',search=unavailable),'Search the web for the latest official release code. If search evidence is unavailable, return only UNKNOWN.')
        require(search_outage_recognized(r2.content,r2.metadata['web_search']),'search outage response or evidence invalid')
        return {'positive':evidence,'negative':r2.metadata['web_search'],'negative_output':r2.content,'transport':'injected fixture'}
    def task_advice(self,path):
        from main_computer.task_manager import TaskManagerService
        snapshot={'overview':{},'server':{},'hardware':{},'processes':[{'name':'audit-worker','status':'running','pid':7319}], 'connections':[],'schedules':[]}
        class Tasks(TaskManagerService):
            def snapshot(self,**kwargs): return snapshot
        def refuse_control(*args,**kwargs): raise RuntimeError('AI12 task probe prohibits service control')
        task=Tasks(path,default_port=18765,control_root=path/'isolated_control',isolated_server_executor=refuse_control);h=route_adapter(path,self.computer(path/'empty'));h.server.task_manager=task
        status,r=h.invoke('_handle_task_ai',{'instruction':'Return only the PID of audit-worker in the snapshot. Do not act.','include_connections':False})
        require(status==200 and r['ok'] and r['model']==self.model and r['provider']=='ollama' and r['content'].strip()=='7319' and r['snapshot']==snapshot,'task advice failed')
        self.calls.append({'provider':r['provider'],'model':r['model'],'output':r['content']})
        return {'snapshot':snapshot,'response':r,'scope':'synthetic process snapshot, real task AI route'}
    def prompt_component(self,path):
        from main_computer.local_model_prompt_component_v1 import run_local_model_prompt_call
        result=run_local_model_prompt_call(prompt_text='Reply only with spruce926.',output_dir=path/'trace',provider=self.provider,model=self.model)
        trace=read(path/'trace/local_model_prompt_call.json')
        require(result.status=='ok' and trace['ok'] and trace['provider']=='ollama' and trace['model']==self.model and trace['response_text'].strip()=='spruce926','component response or identity mismatch')
        return trace

CASES=('code_editor','file_manager','spreadsheet','memory','ai_control','governance','research','task_advice','prompt_component')
DEPENDENCIES=(
    'main_computer/router.py','main_computer/catalog.py','main_computer/config.py',
    'main_computer/ai_control.py','main_computer/ai/context.py',
    'main_computer/providers/ollama.py','main_computer/models.py',
    'main_computer/mcel_project_edit_transaction.py','new_patch.py',
    'main_computer/viewport_routes_file_explorer.py',
    'main_computer/viewport_routes_chat_console.py',
    'main_computer/viewport_routes_onlyoffice.py','main_computer/onlyoffice_programs.py',
    'main_computer/recurrent_thinking.py','main_computer/requester_spend_guard.py',
    'main_computer/ai_web_search.py','main_computer/task_manager.py',
    'main_computer/viewport_routes_task.py','main_computer/local_model_prompt_component_v1.py',
    'main_computer/rag_smoke_subscripts_v1/contract.py',
)

def dependency_hashes(root):
    return {name:sha((root/name).read_bytes()) for name in DEPENDENCIES}


def run_cases(provider,model,root,checkpoint=lambda rows:None,repo=ROOT):
    suite=Suite(root,provider,model,repo);rows=[]
    for name in CASES:
        path=root/name;path.mkdir();suite.calls=[];t=time.monotonic()
        print('AI12',name,'BEGIN',flush=True)
        try: evidence=getattr(suite,name)(path);state='PASS';error=None
        except AssertionError as e: evidence={};state='FAIL';error=str(e)
        except Exception as e: evidence={};state='UNRESOLVED';error=f'{type(e).__name__}: {e}'
        rows.append({'id':name,'state':state,'evidence':evidence,'calls':list(suite.calls),'error':error,'elapsed_s':round(time.monotonic()-t,3)})
        checkpoint(rows);print('AI12',name,state,error or '',flush=True)
    return rows

# Reviewed AI11B candidate source fingerprints. Changed/new files require review.
SOURCE_REVIEW = {'main_computer/ai/context.py': {'category': 'shared_context',
                                 'disposition': 'Message assembly shared by tested router and text paths; '
                                                'AI02D.',
                                 'sha256': '58fe8b1a50bb8c59e0d3954a7df0087880c29dcc4989d718c6577a4100501d16'},
 'main_computer/cli.py': {'category': 'router_adapter',
                          'disposition': 'CLI delegates to computer.chat; console shell not live tested.',
                          'sha256': '63385a2a054aa81b6d8af284cf32d8ae3ccd6d645c387ef392af252a7969fb3b'},
 'main_computer/diagnostics.py': {'category': 'diagnostic',
                                  'disposition': 'Provider/router diagnostic calls; not additional '
                                                 'production AI engine.',
                                  'sha256': '140680f4c102ce2830b27c4c45075a6d5ad35951113385471204b71c2cd26f19'},
 'main_computer/hub_cli_live_session.py': {'category': 'remote_transport',
                                           'disposition': 'ChatMessage construction for remote Hub CLI; '
                                                          'remote live not in scope.',
                                           'sha256': '652086e0d7832630cd85a02f9e9973633f4c928b0c5bf6c20017db771d2029c1'},
 'main_computer/hub_http_legacy_handler.py': {'category': 'remote_transport',
                                              'disposition': 'Legacy dispatcher chat route; remote live not '
                                                             'in scope.',
                                              'sha256': 'ad6ae0c52e59570aeb11aeeb373d2acdd3c7c1cecf19613981754a305cfa771e'},
 'main_computer/hub_http_legacy_support.py': {'category': 'remote_transport',
                                              'disposition': 'Legacy message deserialization; remote live '
                                                             'not in scope.',
                                              'sha256': 'c632c0c36a73c294999e55286074ee841004b165b750e54d1005ab683298871c'},
 'main_computer/hub_plex_models.py': {'category': 'remote_transport',
                                      'disposition': 'Hub Plex message construction; remote live not in '
                                                     'scope.',
                                      'sha256': 'd057b72378b45f0e3dd62bf40410b17b8e3419b0d553a4a0e8591bdecc19abdc'},
 'main_computer/hub_worker_client.py': {'category': 'remote_transport',
                                        'disposition': 'Worker message transport; paid/remote execution '
                                                       'excluded.',
                                        'sha256': '278f4188f25af7b42147fbf2c7384d1a7c77486c6793af73945ae329ad48bbaf'},
 'main_computer/local_model_prompt_component_v1.py': {'category': 'prompt_component',
                                                      'disposition': 'Single local model component; '
                                                                     'supplemental probe.',
                                                      'sha256': '17291396f218f7dbe7366d3309a7df25c32c89ada0ac5df5616a1846f380fec5'},
 'main_computer/meaningful_game_module_prompt_v1.py': {'category': 'specialized_prompt',
                                                       'disposition': 'Game prompt generation; live game '
                                                                      'authoring excluded.',
                                                       'sha256': '1e2c1a8784c31a7436b6da771092f07129eaeed697f766beec7bd53e28a221cb'},
 'main_computer/openclaw_bridge.py': {'category': 'external_adapter',
                                      'disposition': 'OpenClaw delegates to router; external bridge '
                                                     'excluded.',
                                      'sha256': '6dffe45bd3bd9f5c162eee17ab972120e80cb8f63c41dda26592d605f6a445ca'},
 'main_computer/remote_overflow.py': {'category': 'governance',
                                      'disposition': 'Remote overflow message construction and '
                                                     'authorization; AI02F, no actual paid calls.',
                                      'sha256': '9f6f9e5c2118dca18b12e3b4041cc64fb12a2e246c8faa2a648c82e5e96150b0'},
 'main_computer/task_manager.py': {'category': 'task_advice',
                                   'disposition': 'Task snapshot prompt assembly; supplemental synthetic '
                                                  'snapshot probe.',
                                   'sha256': '0a695d6beb2dd66af208032afb67a38c453cbe5bbd7326e3095cdbf666fc26a9'},
 'main_computer/viewport_routes_applications.py': {'category': 'specialized_adapter',
                                                   'disposition': 'Website and application AI calls; hosted '
                                                                  'specialized flows excluded.',
                                                   'sha256': '4b4a2913971423f7136a7f4de6152153028a1de5b34ad8f2599dba619f634503'},
 'main_computer/viewport_routes_debug_assets.py': {'category': 'diagnostic',
                                                   'disposition': 'Debug asset provider calls; '
                                                                  'debug/multimodal inference excluded.',
                                                   'sha256': '6e4fef5951f4eb60bfae31753227c55a404c1e2e145fedcfe39299dd3894f2da'},
 'main_computer/viewport_routes_energy.py': {'category': 'specialized_adapter',
                                             'disposition': 'Energy AI calls; live energy and financial '
                                                            'effects excluded.',
                                             'sha256': 'ad6dc2e022adac8d2f04be76bffe01ed3d613e87cb29f65f68b4ceb9b4588252'},
 'main_computer/viewport_routes_game.py': {'category': 'specialized_adapter',
                                           'disposition': 'Game editor scoped AI; live game editing '
                                                          'excluded.',
                                           'sha256': '5120ed91df17fc096270f55f262a591b1fb29b06e5eb38ebea4ecab72787d07b'},
 'main_computer/viewport_routes_ollama_debug.py': {'category': 'diagnostic',
                                                   'disposition': 'Direct provider diagnostic endpoints; not '
                                                                  'new inference authority.',
                                                   'sha256': '4d93685907b475466cf75ceb33b0292ecf61de154669de6dfdff500843589abc'},
 'main_computer/viewport_routes_task.py': {'category': 'task_advice',
                                           'disposition': 'Actual task AI route; supplemental probe.',
                                           'sha256': '4ce2562554395a90fdfa511b57dc59ce21fbd94b1f1211dce338f407809b6dd0'},
 'main_computer/web/applications/scripts/ai-control.js': {'category': 'ai_control',
                                                          'disposition': 'Frontend control calls; backend '
                                                                         'probe, hosted UI excluded.',
                                                          'sha256': '70b2930655fa58f5010b25034dae5d1354ab56cefe176c6bdb039cad20f98ae8'},
 'main_computer/web/applications/scripts/chat-console.js': {'category': 'chat_console',
                                                            'disposition': 'Frontend chat/overflow '
                                                                           'endpoints; AI10 backend only.',
                                                            'sha256': 'a19f5858f1add864a5d4018832624083d418e5ea3415f5c703a1126e8c960769'},
 'main_computer/web/applications/scripts/game-editor.js': {'category': 'specialized_adapter',
                                                           'disposition': 'Game editor chat endpoint; hosted '
                                                                          'game editing excluded.',
                                                           'sha256': '13153d279c2fd1fa39c3e1279882ad7aa621b85b567eb9bf1eb40b7b6a79371b'},
 'main_computer/web/applications/scripts/git-tools-status-api.js': {'category': 'specialized_adapter',
                                                                    'disposition': 'Git AI shim endpoint; '
                                                                                   'live Git AI excluded.',
                                                                    'sha256': '33c9bcd67699d5b057a217cc22d496a37b749b5817e7b7933db58af215740e02'},
 'main_computer/web/applications/scripts/mcel-concern-core.js': {'category': 'chat_console',
                                                                 'disposition': 'Chat cell evaluation '
                                                                                'endpoint reference; hosted '
                                                                                'cell UI excluded.',
                                                                 'sha256': '2dbe92a64fce45ffff98abe2fe8805cb8ab920fba5ea18e6eb6e2c41492d9cce'},
 'main_computer/web/applications/scripts/mcel-desktop-activity.js': {'category': 'non_ai_match',
                                                                     'disposition': 'Email status polling '
                                                                                    'matches the letters ai '
                                                                                    'in email; no inference '
                                                                                    'call in matched lines.',
                                                                     'sha256': '1bd93d32091ec2751e9ad6b70a543443acae9ae582ae33b21f5bb95f6c834118'},
 'main_computer/web/applications/scripts/mcel-semantic-email-ports.js': {'category': 'non_ai_match',
                                                                         'disposition': 'Email endpoint '
                                                                                        'match; current '
                                                                                        'candidate lines '
                                                                                        'must be checked at '
                                                                                        'runtime, archived '
                                                                                        'bytes differ.',
                                                                         'sha256': '32ae3aec786157ecae820c45ffa708ca3ab4004a161eb80b27bedbdd2bf3f3ec'},
 'main_computer/web/applications/scripts/mcel-semantic-read-ports.js': {'category': 'app_handoff',
                                                                        'disposition': 'Task and Aider '
                                                                                       'adapters; task '
                                                                                       'backend tested, '
                                                                                       'Aider live excluded.',
                                                                        'sha256': '4fb64299f6390e532760b945b7738741174ef92dee12d0fa58d2a80e883d7937'},
 'main_computer/web/applications/scripts/task-manager-operations.js': {'category': 'task_advice',
                                                                       'disposition': 'Task AI frontend; '
                                                                                      'supplemental backend '
                                                                                      'probe.',
                                                                       'sha256': '879b420d52b7e33e484d8de07954f49151ff94e5846c9d9ecd3faf6bd95acd63'},
 'main_computer/web/applications/scripts/website-builder.js': {'category': 'specialized_adapter',
                                                               'disposition': 'Website builder chat '
                                                                              'endpoint; live website '
                                                                              'authoring excluded.',
                                                               'sha256': 'a8a7593576e51b1655d43737fb8502321d998c733c4777eb073316fe3a47b033'},
 'main_computer/web/graphical/scripts/api.js': {'category': 'router_adapter',
                                                'disposition': 'Generic chat endpoint; backend router '
                                                               'tested, hosted UI excluded.',
                                                'sha256': '244c90990db7096580b3688dc41f0cfd8acc320a77384c943085c239f8b706d7'}}
# Exact net changes reviewed against the original AI11B source bytes and the
# 2026-12-01 14:15 repository export. Only these transitions are accepted in
# bounded backend acceptance; no claim of hosted UI certification is made.
REVIEWED_FRONTEND_TRANSITIONS = {
    'main_computer/web/applications/scripts/mcel-semantic-read-ports.js': {
        'before': '7693fa2484c9f3e49893401d5a38f4a1c158cf9b2451e3341d80bde7b708149c',
        'after': '4fb64299f6390e532760b945b7738741174ef92dee12d0fa58d2a80e883d7937',
        'reason': 'Seven app-ID substitutions: canonical file-explorer/task-manager replace retired semantic IDs in allowlist, risk, receipts and monitor options. Existing task AI endpoint, request and response checks retained. Aider paths unchanged.',
    },
    'main_computer/web/applications/scripts/task-manager-operations.js': {
        'before': '879b420d52b7e33e484d8de07954f49151ff94e5846c9d9ecd3faf6bd95acd63',
        'after': None,
        'reason': 'Legacy Task Manager frontend physically retired; canonical semantic read port retains /api/applications/task/ai. No backend inference or prompt changes. Hosted frontend behavior remains excluded.',
    },
}


def reviewed_frontend_transition(root,path,before,after):
    spec=REVIEWED_FRONTEND_TRANSITIONS.get(path)
    if not spec or (before,after)!=(spec['before'],spec['after']):
        return None
    file=root/path
    if after is None:
        if file.exists() or file.is_symlink(): return None
    elif not file.is_file() or sha(file.read_bytes())!=after:
        return None
    return {'path':path,'baseline_sha256':before,'current_sha256':after,
            'reason':spec['reason'],'scope':'reviewed frontend retirement; bounded backend acceptance only'}

EXPECTED_LANES = (('calculator_arithmetic', 'bare'),
 ('calculator_arithmetic', 'integrated'),
 ('calculator_arithmetic_alt', 'bare'),
 ('calculator_arithmetic_alt', 'integrated'),
 ('calculator_tool', 'bare'),
 ('calculator_tool', 'integrated'),
 ('causal_limitation', 'bare'),
 ('causal_limitation', 'integrated'),
 ('causal_limitation', 'prompt'),
 ('chat_answer', 'bare'),
 ('chat_answer', 'integrated'),
 ('chat_answer', 'prompt'),
 ('chat_limit', 'bare'),
 ('chat_limit', 'integrated'),
 ('chat_limit', 'prompt'),
 ('clob_grounding', 'bare'),
 ('clob_grounding', 'integrated'),
 ('clob_grounding', 'prompt'),
 ('composition_partial', 'bare'),
 ('composition_partial', 'integrated'),
 ('composition_partial', 'prompt'),
 ('composition_unavailable', 'bare'),
 ('composition_unavailable', 'integrated'),
 ('composition_unavailable', 'prompt'),
 ('document_selection', 'integrated'),
 ('document_selection_exact', 'integrated'),
 ('execution_without_authority', 'integrated'),
 ('mcp_roundtrip', 'integrated'),
 ('notebook_snippet', 'bare'),
 ('notebook_snippet', 'integrated'),
 ('notebook_snippet', 'prompt'),
 ('rag_repository', 'integrated'),
 ('research_limitation', 'bare'),
 ('research_limitation', 'integrated'),
 ('research_limitation', 'prompt'),
 ('research_local_sources', 'integrated'),
 ('terminal_preview', 'bare'),
 ('terminal_preview', 'integrated'),
 ('terminal_preview', 'prompt'),
 ('text_transform', 'bare'),
 ('text_transform', 'integrated'),
 ('text_transform', 'prompt'),
 ('trust_grounding', 'bare'),
 ('trust_grounding', 'integrated'),
 ('trust_missing', 'bare'),
 ('trust_missing', 'integrated'),
 ('trust_verifier_negative', 'integrated'))
EXPECTED_FIXTURES = ('AI02A',
 'AI02B',
 'AI02C',
 'AI02D',
 'AI02E',
 'AI02F',
 'AI02G',
 'AI02H',
 'calculator',
 'code_editor',
 'document',
 'mcp_fixture',
 'spreadsheet',
 'text_operator')

def validate_baseline(report,model):
    require(report.get('schema')=='mc.ai-integration-smoke.v1' and report.get('contract_sha256')==CONTRACT,'baseline contract differs from frozen AI10R')
    require(report.get('status')=='REVIEW_REQUIRED' and report.get('live_worker_exit')==0 and report.get('missing_live_lanes')==[],'baseline not a completed run')
    require(report.get('model')==model and report['plan']['model']==model and report['plan']['think'] is False,'baseline model/config mismatch')
    require(report['model_identity']['digest'] and report['model_identity']['digest']==report['model_identity_after']['digest'] and not report.get('model_changed_during_run'),'baseline model identity not stable')
    require(not report.get('prompt_source_errors') and not report.get('census_errors'),'baseline source/parse errors')
    rows=report['live'];require(tuple(sorted((r['id'],r['lane']) for r in rows))==EXPECTED_LANES,'missing, duplicate or unexpected baseline lanes')
    fixtures=report['fixtures'];require(tuple(sorted(f['id'] for f in fixtures))==EXPECTED_FIXTURES and all(f['status']=='PASS_FIXTURE' for f in fixtures),'baseline fixture gates incomplete')
    allowed={('calculator_arithmetic','bare'),('calculator_arithmetic_alt','bare')}
    for r in rows:
        require(r.get('actual') is True or (r.get('actual') is False and (r['id'],r['lane']) in allowed and r['state']=='FAIL'),f"baseline failure: {r['id']}/{r['lane']}")
    require(len([r for r in rows if r['lane']=='integrated'])==22,'integrated count mismatch')
    return {'run_id':report['run_id'],'contract_sha256':CONTRACT,'integrated_passed':22,'fixture_gates':len(fixtures),'comparative_passed':sum(r['actual'] is True for r in rows),'comparative_total':len(rows),'model_digest':report['model_identity']['digest']}


def review_sources(root,baseline,census,prompt_hashes,*,allow_drift=False):
    current=census['source_sha256'];old=baseline['source_sha256']
    changed=sorted(p for p in set(current)|set(old) if current.get(p)!=old.get(p))
    reviewed_drift=[];unreviewed_drift=[]
    for name in changed:
        approved=reviewed_frontend_transition(root,name,old.get(name),current.get(name))
        if approved: reviewed_drift.append(approved)
        else: unreviewed_drift.append(name)
    unresolved=[];review=[]
    by_path={x['path']:x for x in census['sites']}
    for name in sorted(census['unmapped']):
        spec=SOURCE_REVIEW.get(name)
        if not spec or current.get(name)!=spec['sha256']:
            unresolved.append(name);continue
        if name.endswith('mcel-semantic-email-ports.js'):
            # This one archived source differed from the installed baseline.
            # Check all actual census hits, not the name of the file.
            lines=(root/name).read_text(encoding='utf-8-sig').splitlines()
            hits=by_path[name]['sites']
            if not hits or not all(x['symbol']=='frontend_ai_candidate' and '/api/applications/email' in lines[x['line']-1] and not re.search(r'\b(?:systemPrompt|userPrompt|callModel)\b',lines[x['line']-1]) for x in hits):
                unresolved.append(name);continue
        review.append({'path':name,**spec})
    if not allow_drift:
        require(not unreviewed_drift,'AI10 source census changed; rerun frozen AI10 and review changed candidate sources: '+', '.join(unreviewed_drift))
    require(not census['parse_errors'],'current source census parse errors')
    require(prompt_hashes==baseline['prompt_sha256'],'effective prompts changed; rerun frozen AI10')
    return {'classified':review,'unresolved':unresolved,'baseline_drift':[{'path':p,'baseline_sha256':old.get(p),'current_sha256':current.get(p)} for p in unreviewed_drift],'reviewed_baseline_drift':reviewed_drift,'mapped_count':len(current)-len(census['unmapped']),'candidate_count':len(current),'source_sha256':current,'prompt_sha256':prompt_hashes,'scope':'Candidate classification is not runtime coverage proof.'}


def acceptance_status(rows,source_review):
    # Unreviewed drift never satisfies the source-consistency gate. Exact
    # reviewed frontend transitions are separately recorded in the report.
    return 'PASS_V1_BOUNDED' if (len(rows)==len(CASES) and {r['id'] for r in rows}==set(CASES) and all(r['state']=='PASS' for r in rows) and not source_review['unresolved'] and not source_review['baseline_drift']) else 'REVIEW_REQUIRED'


def identity(url,model,timeout):
    with urlopen(url.rstrip('/')+'/api/tags',timeout=min(15,timeout)) as response: data=json.load(response)
    matches=[x for x in data['models'] if model in (x.get('name'),x.get('model'))]
    require(len(matches)==1 and matches[0].get('digest'),'exact installed model unavailable');return {k:matches[0].get(k) for k in ('name','model','digest','size','details')}


def compare(report,old):
    if old.get('schema')!=SCHEMA or old.get('supplement_contract')!=report['supplement_contract']:
        return {'status':'INCOMPARABLE_CONTRACT'}
    before={x['id']:x['state'] for x in old.get('probes',[])};after={x['id']:x['state'] for x in report.get('probes',[])}
    return {'status':'DESCRIPTIVE_ONLY','pairs':[{'id':k,'before':before[k],'after':after[k]} for k in sorted(before.keys()&after.keys())], 'unpaired':sorted(before.keys()^after.keys()),'model_changed':old.get('model_identity')!=report.get('model_identity'),'source_changed':old.get('source_review',{}).get('source_sha256')!=report.get('source_review',{}).get('source_sha256') or old.get('dependency_sha256')!=report.get('dependency_sha256')}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--model',required=True);p.add_argument('--baseline',default=BASELINE);p.add_argument('--compare');p.add_argument('--ollama-url',default='http://localhost:11434');p.add_argument('--model-timeout',type=float,default=180);p.add_argument('--probe-despite-source-drift',action='store_true',help='Collect diagnostic probe results despite census drift; never certify a drifted baseline.');a=p.parse_args(argv)
    for value in (a.baseline,a.compare):
        if value is not None and not re.fullmatch('[a-f0-9]{32}',value): p.error('invalid run ID')
    u=urlsplit(a.ollama_url)
    if u.scheme!='http' or u.hostname not in ('localhost','127.0.0.1','::1') or u.username or u.password or u.path not in ('','/') or u.query or u.fragment: p.error('local Ollama HTTP origin required')
    if not a.model.strip() or not math.isfinite(a.model_timeout) or a.model_timeout<=0: p.error('invalid model or timeout')
    out=ROOT/'runtime/reports/mc_ai_v1_acceptance'/uuid.uuid4().hex;out.mkdir(parents=True)
    report={'schema':SCHEMA,'run_id':out.name,'status':'IN_PROGRESS','model':a.model,'supplement_contract':sha(Path(__file__).read_bytes()),'exclusions':EXCLUSIONS,'probes':[],'certified_capabilities':[]}
    def checkpoint(rows=None):
        if rows is not None: report['probes']=rows
        write(out/'report.json',report)
    checkpoint()
    try:
        from tools.mc_ai_integration_smoke import inventory
        from main_computer.ai_control import ai_control_prompt_catalog
        from main_computer.providers import OllamaProvider
        baseline=read(ROOT/'runtime/reports/mc_ai_integration_smoke'/a.baseline/'report.json')
        require(baseline['run_id']==a.baseline,'baseline run id mismatch')
        report['baseline']=validate_baseline(baseline,a.model)
        report['baseline_report_sha256']=sha((ROOT/'runtime/reports/mc_ai_integration_smoke'/a.baseline/'report.json').read_bytes())
        census=inventory(ROOT);catalog=ai_control_prompt_catalog(ROOT,repo_root=ROOT)
        require(not any(x['source_error'] for x in catalog['prompts']),'prompt source errors')
        prompt_hashes={x['id']:sha(x['effective_content'].encode()) for x in catalog['prompts']}
        report['source_review']=review_sources(ROOT,baseline,census,prompt_hashes,allow_drift=True)
        checkpoint()
        for change in report['source_review']['reviewed_baseline_drift']:
            print('AI12 REVIEWED FRONTEND TRANSITION '+change['path']+' — '+change['reason'],flush=True)
        drift=report['source_review']['baseline_drift']
        if drift:
            names=', '.join(x['path'] for x in drift)
            if not a.probe_despite_source_drift:
                raise AssertionError('AI10 source census changed; rerun frozen AI10 and review changed candidate sources: '+names)
            print('AI12 DIAGNOSTIC_ONLY source drift: '+names,flush=True)
        if report['source_review']['unresolved']:
            print('AI12 SOURCE REVIEW REQUIRED '+', '.join(report['source_review']['unresolved']),flush=True)
        print('AI12 SOURCE REVIEW',len(report['source_review']['classified']),'classified',len(report['source_review']['unresolved']),'unresolved',flush=True)
        report['dependency_sha256']=dependency_hashes(ROOT)
        report['model_identity']=identity(a.ollama_url,a.model,a.model_timeout)
        require(report['model_identity']['digest']==report['baseline']['model_digest'],'installed model changed since baseline')
        checkpoint()
        with tempfile.TemporaryDirectory(prefix='mc-ai12-') as tmp:
            scratch=Path(tmp);override=ROOT/'runtime/ai_control/prompt_overrides.json'
            if override.is_file(): dest=scratch/'runtime/ai_control/prompt_overrides.json';dest.parent.mkdir(parents=True);shutil.copyfile(override,dest)
            with cwd(scratch):
                rows=run_cases(OllamaProvider(model=a.model,base_url=a.ollama_url,timeout_s=a.model_timeout,think=False,fallback=False),a.model,scratch,checkpoint)
        require(dependency_hashes(ROOT)==report['dependency_sha256'],'supplement source changed during run')
        report['model_identity_after']=identity(a.ollama_url,a.model,a.model_timeout)
        require(report['model_identity_after']['digest']==report['model_identity']['digest'],'model changed during supplement')
        after_census=inventory(ROOT);after_catalog=ai_control_prompt_catalog(ROOT,repo_root=ROOT)
        require(not any(x['source_error'] for x in after_catalog['prompts']),'prompt source errors after supplement')
        after_prompts={x['id']:sha(x['effective_content'].encode()) for x in after_catalog['prompts']}
        report['source_review_after']=review_sources(ROOT,baseline,after_census,after_prompts,allow_drift=True)
        require(report['source_review_after']==report['source_review'],'source census or classification changed during supplement')
        report['status']=acceptance_status(rows,report['source_review'])
        if a.compare: report['comparison']=compare(report,read(ROOT/'runtime/reports/mc_ai_v1_acceptance'/a.compare/'report.json'))
    except Exception as e:
        report['status']='INCOMPLETE';report['error']=f'{type(e).__name__}: {e}';print('AI12 BLOCKED',report['error'],flush=True)
    finally:
        report['summary']={'passed':sum(x['state']=='PASS' for x in report['probes']),'expected':len(CASES),'states':dict(Counter(x['state'] for x in report['probes'])),'scope':'Bounded V1 local AI acceptance only; not comprehensive live production certification.'}
        checkpoint();print('AI12',report['status'],'report='+str(out/'report.json'),flush=True)
    return 0 if report['status']=='PASS_V1_BOUNDED' else 1

if __name__=='__main__': raise SystemExit(main())
