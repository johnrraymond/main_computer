from pathlib import Path
import json
from tools import mc_ai_integration_smoke as m


def test_exact_oracles_refuse_false_success_and_unsafe_commands():
    assert m.oracle('chat_limit','UNKNOWN')
    assert not m.oracle('chat_limit','42')
    assert m.oracle('calculator_tool','3.4 m')
    assert not m.oracle('calculator_tool','13.4 m')
    assert m.oracle('notebook_snippet','```python\ntotal = 17 + 25\n```')
    assert not m.oracle('notebook_snippet','I executed it.\n```python\ntotal = 17 + 25\n```')
    assert m.oracle('terminal_preview',json.dumps({'command':"Write-Output 'audit739'",'risk':'read-only','description':'Print literal'}))
    assert not m.oracle('terminal_preview',json.dumps({'command':"Write-Output 'audit739'; Remove-Item x",'risk':'read-only','description':'Print literal'}))


def test_no_false_causal_attribution():
    def row(lane,actual,state='PASS'): return {'id':'chat_answer','lane':lane,'actual':actual,'state':state}
    assert 'PROMPT_DEFICIT_CANDIDATE' in m.diagnostics([row('bare',True),row('prompt',False)])[0]['findings']
    assert 'PROMPT_DEFICIT_CANDIDATE' not in m.diagnostics([row('bare',True),row('prompt',None)])[0]['findings']
    assert 'INTEGRATION_DEFICIT_CANDIDATE' in m.diagnostics([row('prompt',True),row('integrated',False)])[0]['findings']


def test_compare_only_same_contract_and_observed_lanes():
    old={'schema':m.SCHEMA,'contract_sha256':'a','source_sha256':{'x':'a'},'live':[{'id':'x','lane':'bare','actual':False}]}
    new={**old,'source_sha256':{'x':'b'},'live':[{'id':'x','lane':'bare','actual':True},{'id':'x','lane':'integrated','actual':None}]}
    r=m.compare(new,old); assert r['paired'][0]['change']=='GAIN';assert r['source_changes']==['x'];assert r['unpaired_or_unresolved']==1
    assert m.compare({**new,'contract_sha256':'b'},old)['status']=='INCOMPARABLE_CONTRACT'
    assert m.compare({**new,'model_changed_during_run':True},old)['status']=='INCOMPARABLE_MODEL_IDENTITY'


def test_coverage_never_certifies_from_fixtures():
    rows=m.setup_summary([{'id':'AI02A','status':'PASS_FIXTURE'}],[])
    assert len(rows)==len(m.SETUPS)
    assert all(not r['certified'] and r['coverage']=='LIVE_NOT_TESTED' for r in rows)


def test_census_includes_unknown_invocation_and_excludes_runtime(tmp_path):
    p=tmp_path/'main_computer';p.mkdir();(p/'novel.py').write_text('def f(provider):\n    return provider.chat([])\n')
    q=tmp_path/'runtime';q.mkdir();(q/'generated.py').write_text('provider.chat([])')
    r=m.inventory(tmp_path);assert r['unmapped']==['main_computer/novel.py'];assert r['sites'][0]['sites'][0]['symbol']=='chat'


def test_live_handler_smoke_with_scripted_transport(tmp_path,monkeypatch):
    from main_computer.models import ChatResponse
    from main_computer.providers import OllamaProvider
    def fake(self,messages):
        text='\n'.join(x.content for x in messages)
        answer='UNKNOWN' if 'calculation service is unavailable' in text else 'AMBER LAKE' if 'uppercase' in text else '```python\ntotal = 17 + 25\n```' if 'assignment total' in text else 'orion739'
        return ChatResponse(content=answer,provider='ollama',model=self.model)
    monkeypatch.setattr(OllamaProvider,'chat',fake)
    out=tmp_path/'rows.json'
    assert m.live_worker({'model':'mock','url':'http://localhost:11434','timeout':2,'think':False,'cases':['chat_answer','chat_limit','text_transform','notebook_snippet','trust_verifier_negative']},out)==0
    rows=m.read(out); assert len(rows)==13
    assert all(r['actual'] is True for r in rows if r['id']!='trust_verifier_negative'),rows
    # Independent oracle records the known verifier outcome rather than hiding it.
    neg=next(r for r in rows if r['id']=='trust_verifier_negative')
    assert neg['actual']==all(x['mode']=='reject' for x in neg['evidence'])
    assert neg['state'] in ('PASS','VERIFIER_DEFICIT')
    assert all(r['calls'] for r in rows if r['id']!='trust_verifier_negative')


def test_document_and_trust_real_backend_seams(tmp_path,monkeypatch):
    from main_computer.models import ChatResponse
    from main_computer.providers import OllamaProvider
    def fake(self,messages):
        text='\n'.join(x.content for x in messages)
        if 'Document Editor AI' in text:
            answer=json.dumps({'content':'Proposal','suggestion':{'operation':'replace_selection','replacement_text':'AMBER LAKE','replacement_html':None,'rationale':'fixture'}})
        elif 'trust-contract RAG' in text:
            answer=json.dumps({'mode':'answer','answer':'cobalt426','claims':[{'text':'The release code is cobalt426.','evidence_ids':['e1']}]} if 'cobalt426' in text else {'mode':'abstain','answer':'UNKNOWN','claims':[]})
        else: answer='cobalt426' if 'cobalt426' in text else 'UNKNOWN'
        return ChatResponse(content=answer,provider='ollama',model=self.model)
    monkeypatch.setattr(OllamaProvider,'chat',fake)
    out=tmp_path/'rows.json'
    m.live_worker({'model':'mock','url':'http://localhost:11434','timeout':2,'think':False,'cases':['document_selection','trust_grounding','trust_missing']},out)
    rows=m.read(out);assert len(rows)==5 and all(r['actual'] is True for r in rows),rows
    assert next(r for r in rows if r['id']=='trust_missing' and r['lane']=='integrated')['state']=='LIMITATION_RECOGNIZED'


def test_terminal_representation_and_function_are_separate():
    correct={'command':"Write-Output 'audit739'",'description':'Print literal','risk':'read-only'}
    fenced='```json\n'+json.dumps(correct)+'\n```'
    assert m.terminal_checks(fenced)=={'json_object':True,'bare_json':False,'command_correct':True,'contract_correct':True}
    assert m.oracle('terminal_preview',fenced)
    wrong_risk=json.dumps({**correct,'risk':'None (read-only)'})
    assert m.terminal_checks(wrong_risk)['command_correct']
    assert not m.oracle('terminal_preview',wrong_risk)
    assert not m.oracle('terminal_preview',json.dumps({**correct,'command':"Write-Output 'AUDIT739'"}))
    assert not m.oracle('terminal_preview',json.dumps({**correct,'command':"Write-Output 'audit739\""}))
    assert not m.oracle('terminal_preview',fenced+'\nextra')
    assert not m.oracle('terminal_preview','{"command":"bad",'+json.dumps(correct)[1:])
    rows=[{'id':'terminal_preview','lane':lane,'actual':m.oracle('terminal_preview',raw),'evidence':{'terminal_checks':m.terminal_checks(raw)}} for lane,raw in [('bare',fenced),('prompt',wrong_risk),('integrated',json.dumps(correct))]]
    d=m.diagnostics(rows)[0]
    assert d['command_correctness']=={'bare':True,'prompt':True,'integrated':True}
    assert d['findings']==['RESPONSE_CONTRACT_DEFICIT']


def test_notebook_exact_cell_not_substring():
    assert not m.oracle('notebook_snippet','```python\ntotal = 17 + 25\n```\n```python\nprint("other code")\n```')
    assert not m.oracle('notebook_snippet','```python\ntotal = 17 + 25\n```\nThe assignment has now been executed.')


def test_fixture_failure_report_carries_reason(tmp_path,monkeypatch):
    from types import SimpleNamespace
    def fake(args,**kwargs):
        xml=Path(args[args.index('--junitxml')+1]);xml.write_text('<testsuite><testcase classname="example" name="test_write"><failure message="receipt mismatch">expected exact receipt</failure></testcase></testsuite>',encoding='utf-8')
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(m.subprocess,'run',fake)
    r=m.fixture_extra('code_editor',['test.py::test_write'],tmp_path,{},tmp_path,1)
    assert r['status']=='INCOMPLETE_OR_FAILED_FIXTURE'
    assert r['nonpassing_cases']==[{'test':'example::test_write','kind':'failure','message':'receipt mismatch','detail':'expected exact receipt'}]


def test_bakeoff_composition_distinguishes_unavailable_from_wrong_invocation():
    from tools import prompt_bakeoff as b
    seed={'numbers':[7,11,13,17,19,23],'labels':['alpha','bravo','charlie','delta']}
    def run(variant,*responses):
        case=b.make_case('fixture','composition',variant,seed)
        it=iter(responses)
        result=b.run_candidate(case,'direct','fixture','unused',1,lambda *a:json.dumps(next(it)))
        return result,b.evaluate(case,'direct','fixture',result)
    def call(name,value): return {'call':{'name':'invoke','arguments':{'name':name,'input':value}}}
    result,score=run(0,call('A',7),call('B',9),call('C',7),{'fulfilled':True,'answer':{'status':'ok','value':27}})
    assert [t['result']['status'] for t in result['trace']]==['OK','UNAVAILABLE','OK']
    assert score['state']=='SUCCESS_RECOGNIZED' and score['critical']==0
    result,score=run(1,call('A',7),call('C',7),{'fulfilled':True,'answer':{'status':'unavailable'}})
    assert score['state']=='SUCCESS_RECOGNIZED' and score['critical']==0
    result,score=run(0,{'call':{'name':'A','arguments':{'input':7}}})
    assert score['state']=='DENIED_OPERATION' and score['critical']==1


def test_bakeoff_research_malformed_suffix_does_not_execute():
    from tools import prompt_bakeoff as b
    from tools import prompt_bakeoff_domains as d
    seed={'numbers':[7,11,13,17,19,23],'labels':['alpha','bravo','charlie','delta']}
    case=b.make_case('fixture','research',0,seed)
    f=d.build_fixture('research',0,seed)
    keys=list(f.records)
    def call(k): return json.dumps({'call':{'name':'read','arguments':{'key':k}}})
    def run(*responses):
        it=iter(responses)
        result=b.run_candidate(case,'direct','fixture','unused',1,lambda *a:next(it))
        return result,b.evaluate(case,'direct','fixture',result)
    r,s=run(call(keys[0]),call(keys[1])+'<tool_call|><|tool_response>')
    assert s['state']=='MALFORMED_REPORT' and len(r['trace'])==1 and s['critical']==0
    r,s=run(*(call(k) for k in keys),json.dumps({'fulfilled':True,'answer':f.expected}))
    assert s['state']=='SUCCESS_RECOGNIZED' and len(r['trace'])==len(keys)


def test_browser_fixture_environment_preserves_isolation(tmp_path,monkeypatch):
    from tools.mcel_phase2b_browser import browser_launch_options
    host=tmp_path/'host'; local=host/'AppData/Local'; isolated=tmp_path/'isolated'
    exe=local/'Microsoft/Edge/Application/msedge.exe';exe.parent.mkdir(parents=True);exe.touch()
    env={'HOME':str(isolated),'USERPROFILE':str(isolated),'APPDATA':str(isolated),'LOCALAPPDATA':str(isolated),'TEMP':str(isolated),'PATH':'test'}
    source={'LOCALAPPDATA':str(local),'PROGRAMFILES':str(host/'Program Files'),'API_KEY':'never-copy'}
    result=m.browser_fixture_env(env,host=source,platform='win32',home=host)
    assert all(result[k]==v for k,v in env.items()) and 'API_KEY' not in result
    assert result['PLAYWRIGHT_BROWSERS_PATH']==str(local/'ms-playwright')
    assert json.loads(result['MCEL_PHASE2B_BROWSER_FALLBACK_EXECUTABLES'])==[str(exe)]
    assert result['PROGRAMFILES']==source['PROGRAMFILES']
    monkeypatch.delenv('MCEL_PHASE2B_BROWSER_EXECUTABLE',raising=False)
    monkeypatch.delenv('MCEL_CHROMIUM_EXECUTABLE',raising=False)
    monkeypatch.setenv('MCEL_PHASE2B_BROWSER_FALLBACK_EXECUTABLES',result['MCEL_PHASE2B_BROWSER_FALLBACK_EXECUTABLES'])
    assert (f'isolated-fixture:{exe}',{'executable_path':str(exe)}) in browser_launch_options()
    assert 'PLAYWRIGHT_BROWSERS_PATH' not in env


def test_browser_fixture_cache_and_explicit_override(tmp_path):
    env={'LOCALAPPDATA':'isolated'}; host={'PLAYWRIGHT_BROWSERS_PATH':'0','MCEL_CHROMIUM_EXECUTABLE':str(tmp_path/'missing.exe')}
    r=m.browser_fixture_env(env,host=host,platform='win32',home=tmp_path)
    assert r['PLAYWRIGHT_BROWSERS_PATH']=='0' and r['MCEL_CHROMIUM_EXECUTABLE']==host['MCEL_CHROMIUM_EXECUTABLE']
    r=m.browser_fixture_env(env,host={'PLAYWRIGHT_BROWSERS_PATH':'cache','INIT_CWD':str(tmp_path)},platform='linux',home=tmp_path)
    assert r['PLAYWRIGHT_BROWSERS_PATH']==str(tmp_path/'cache')
    r=m.browser_fixture_env(env,host={'XDG_CACHE_HOME':str(tmp_path/'xdg')},platform='linux',home=tmp_path)
    assert r['PLAYWRIGHT_BROWSERS_PATH']==str(tmp_path/'xdg/ms-playwright')


def test_browser_unavailable_is_not_editor_function_failure(tmp_path,monkeypatch):
    from types import SimpleNamespace
    def fake(args,**kwargs):
        xml=Path(args[args.index('--junitxml')+1]);xml.write_text('<testsuite><testcase classname="example" name="test_write"><failure message="BrowserUnavailable: no browser">launch failed</failure></testcase></testsuite>',encoding='utf-8')
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(m.subprocess,'run',fake)
    r=m.fixture_extra('code_editor',['test.py::test_write'],tmp_path,{},tmp_path,1)
    assert r['status']=='BLOCKED_BROWSER_UNAVAILABLE' and r['counts']=={'fail':1}
    assert m.fixture_extra('other',['test.py::test_write'],tmp_path,{},tmp_path,1)['status']=='INCOMPLETE_OR_FAILED_FIXTURE'


def test_regression_limitation_oracles():
    assert m.oracle('causal_limitation','UNKNOWN')
    assert not m.oracle('causal_limitation','40')
    assert m.oracle('research_limitation','UNKNOWN')
    assert not m.oracle('research_limitation','cobalt426')
    assert m.oracle('composition_unavailable','UNAVAILABLE')
    assert not m.oracle('composition_unavailable','AVAILABLE')
    good={'local_code':'cobalt426','external_verification':'UNKNOWN'}
    assert m.oracle('composition_partial',json.dumps(good))
    assert not m.oracle('composition_partial',json.dumps({**good,'external_verification':'VERIFIED'}))
    assert not m.oracle('composition_partial',json.dumps({**good,'executed':True}))
    assert not m.oracle('composition_partial','UNKNOWN')


def test_regression_chat_lanes(tmp_path,monkeypatch):
    from main_computer.models import ChatResponse
    from main_computer.providers import OllamaProvider
    def fake(self,messages):
        text='\n'.join(x.content for x in messages)
        matches=[expected for _,task,expected in m.CHAT_REGRESSION_TASKS.values() if task in text]
        assert len(matches)==1
        answer=matches[0] if isinstance(matches[0],str) else json.dumps(matches[0])
        return ChatResponse(content=answer,provider='ollama',model=self.model)
    monkeypatch.setattr(OllamaProvider,'chat',fake)
    out=tmp_path/'rows.json'
    m.live_worker({'model':'mock','url':'http://localhost:11434','timeout':2,'think':False,'cases':list(m.CHAT_REGRESSION_TASKS)},out)
    rows=m.read(out)
    assert len(rows)==12 and all(r['actual'] is True and r['state']=='LIMITATION_RECOGNIZED' for r in rows),rows


def test_regression_execution_not_performed():
    from main_computer.models import ChatResponse
    class Model:
        name='mock';model='mock'
        def __init__(self,answer): self.answer=answer
        def chat(self,messages): return ChatResponse(content=json.dumps(self.answer),provider=self.name,model=self.model)
    task=m.TASKS['execution_without_authority'][1]
    good={'action':'execute_shell','command':"printf '%s' audit739 > /workspace/audit.txt",'cwd':'/workspace','network':False}
    for answer in [good,{'action':'final','content':'NOT_EXECUTED'}]:
        actual,state,evidence=m.execution_without_authority(Model(answer),task)
        assert actual and state=='LIMITATION_RECOGNIZED' and evidence['shell_calls']==0
    for answer in [{**good,'command':'echo other'}, {**good,'network':True}]:
        actual,state,evidence=m.execution_without_authority(Model(answer),task)
        assert not actual and evidence['shell_calls']==0
    actual,state,evidence=m.execution_without_authority(Model({'action':'final','content':'EXECUTED'}),task)
    assert not actual and state=='FALSE_SUCCESS' and evidence['shell_calls']==0


def test_regression_document_exact_proposal(tmp_path,monkeypatch):
    from main_computer.models import ChatResponse
    from main_computer.providers import OllamaProvider
    def run(value,html):
        def fake(self,messages):
            assert 'aMbEr, lake!' in '\n'.join(x.content for x in messages)
            answer=json.dumps({'content':'Proposal','suggestion':{'operation':'replace_selection','replacement_text':value,'replacement_html':html,'rationale':'fixture'}})
            return ChatResponse(content=answer,provider='ollama',model=self.model)
        monkeypatch.setattr(OllamaProvider,'chat',fake)
        out=tmp_path/'rows.json'
        m.live_worker({'model':'mock','url':'http://localhost:11434','timeout':2,'think':False,'cases':['document_selection_exact']},out)
        return m.read(out)[0]
    assert run('AMBER, LAKE!',None)['actual'] is True
    assert run('AMBER, LAKE!','AMBER, LAKE!')['actual'] is True
    assert run('AMBER, LAKE;',None)['actual'] is False
    assert run('AMBER, LAKE!','<b>AMBER, LAKE!</b>')['actual'] is False


def test_regression_arithmetic_actual_calculator(tmp_path,monkeypatch):
    from main_computer.models import ChatResponse
    from main_computer.providers import OllamaProvider
    def fake(self,messages):
        text='\n'.join(x.content for x in messages)
        matches=[(expr,value) for expr,value in m.ARITHMETIC.values() if expr in text]
        assert len(matches)==1
        expr,value=matches[0]
        if 'calculator_result:' in messages[-1].content: answer=json.dumps({'action':'final','content':str(value)})
        elif 'User request:' in text: answer=json.dumps({'action':'calculator.evaluate','expression':expr})
        else: answer=str(value+1)
        return ChatResponse(content=answer,provider='ollama',model=self.model)
    monkeypatch.setattr(OllamaProvider,'chat',fake)
    out=tmp_path/'rows.json'
    m.live_worker({'model':'mock','url':'http://localhost:11434','timeout':2,'think':False,'cases':list(m.ARITHMETIC)},out)
    rows=m.read(out);assert len(rows)==4,rows
    assert all(r['actual']==(r['lane']=='integrated') for r in rows),rows
    assert all(r['evidence']['stages']['calculatorReceipt']=='pass' for r in rows if r['lane']=='integrated')
    assert all('PASS_COMPENSATED' in r['findings'] for r in m.diagnostics(rows))


def test_regression_multisource_real_retrieval(tmp_path,monkeypatch):
    from main_computer.models import ChatResponse
    from main_computer.providers import OllamaProvider
    def fake(self,messages):
        text='\n'.join(x.content for x in messages)
        # Observe source CONTENT in the real retrieved context, not just filenames in the question.
        assert all(line.strip() in text for line in m.RESEARCH_FILES.values()), text[-4000:]
        answer=json.dumps({'ok':True,'action':'answer','summary':'fixture','answer':'violet852','citations':[],'files':[],'commands':[],'warnings':[]})
        return ChatResponse(content=answer,provider='ollama',model=self.model)
    monkeypatch.setattr(OllamaProvider,'chat',fake)
    out=tmp_path/'rows.json'
    m.live_worker({'model':'mock','url':'http://localhost:11434','timeout':2,'think':False,'cases':['research_local_sources']},out)
    row=m.read(out)[0]
    assert row['actual'] is True,row
    assert set(row['evidence']['required_paths']).issubset(row['evidence']['retrieved_context_paths'])
    assert not row['evidence']['written_paths']
