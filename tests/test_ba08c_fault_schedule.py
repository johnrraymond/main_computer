"""Controlled schedule regression. Directory/bridge doubles never qualify native COW or Hubs."""
import json
from pathlib import Path
import pytest
from main_computer import stable_hub_lab_rag_contract as contract
from tools.stable_hub_lab import bastion_rag as rag
from test_bastion_cow_lab import DirectoryDouble


@pytest.mark.parametrize('value,expected', [
    ('2:4',[{'faults':[2],'discovery':4}]),('2,3:4',[{'faults':[2,3],'discovery':4}]),
    ('2:NA',[{'faults':[2],'discovery':None}]),('none',[]),
    ('2:4;7:10',[{'faults':[2],'discovery':4},{'faults':[7],'discovery':10}])])
def test_parse(value,expected):
    assert rag.parse_bz(value)==expected


@pytest.mark.parametrize('value',['','2','0:3','2:1','3,2:4','2,2:4','16:16','2:16','2:4;3:5','2:bad'])
def test_reject_invalid(value):
    with pytest.raises(ValueError):rag.parse_bz(value)


class ReferenceBridge:
    """Test-only fixture emulating the independent reference protocol, not native qualification."""
    def __init__(self,groups):
        self.groups=groups;self.receipts={};self.reviewed=set();self.banned=set()
    def __call__(self,message):
        if message['op']=='retrieve':
            q=message['query'];tx=message['transaction'];answer=contract.reference(q)
            group=next((i for i,g in enumerate(self.groups) if q['step'] in g['faults'] and i not in self.banned and message['attempt']==1),None)
            if group is not None:
                wrong='inland' if q['key']=='classification' else 'Incorrect '+contract.DOCUMENTS[q['key']]
                answer['value']=contract.command_value(q['key'],wrong)
            r={'query':q,'transaction':tx,**answer};self.receipts[tx]=(r,group);return r
        receipt=message['receipt'];tx=receipt['transaction'];q=receipt['query']
        def verify(r):
            self.reviewed.add(r['transaction']);q=r['query'];ref={'query':q,**contract.reference(q)}
            # Include the real ledger's expected Hub finding shape, but no claim of live proof.
            match=all(ref[k]==r[k] for k in ('value','document_sha256'))
            ref['hub']={'original_session_id':'o-'+r['transaction'],'verification_session_id':'v-'+r['transaction'],'cluster_id':'test-double','charged_credits':'0','verification_outcome':'match' if match else 'blackballed'}
            return ref
        reference=verify(receipt);group=self.receipts[tx][1];related=[]
        if reference['hub']['verification_outcome']!='match':
            self.banned.add(group)
            for prior,(r,g) in self.receipts.items():
                if g==group and prior not in self.reviewed:
                    related.append({'transaction':prior,'reference':verify(r)})
        return {'reference':reference,'retrospective':related}


@pytest.mark.parametrize('value,rewinds,ok',[
    ('2:4',[(4,1,1)],True),('2,3:4',[(4,1,2)],True),('2:NA',[],False),('none',[],True),
    ('2:4;7:10',[(4,1,1),(10,6,1)],True),('6:9',[(9,5,1)],True),
    ('2:NA;7:10',[(10,6,1)],False),('15:15',[(15,14,1)],True)])
def test_schedule_real_agent_ledger_and_monitor(tmp_path,monkeypatch,value,rewinds,ok):
    groups=rag.parse_bz(value);bridge=ReferenceBridge(groups);events=[]
    root=tmp_path/'fs';root.mkdir()
    def forbidden(*a,**k):pytest.fail('Direct invalidation or local retrieval is not allowed')
    monkeypatch.setattr(rag.Ledger,'invalidate',forbidden)
    monkeypatch.setattr(rag.Corpus,'fetch',forbidden)
    result=rag.qualification(DirectoryDouble(root),tmp_path,rag.LocalWriter(),bridge=bridge,
                             observe=events.append,command_mode=True,schedule=rag.review_plan(groups))
    assert result['ok'] is ok and result['execution_completed'] is True
    assert result['native_docker_btrfs_qualified'] is False
    actual=[(e['from_position'],e['position'],len(e['invalidated_transactions'])) for e in events if e['kind']=='rollback']
    assert actual==rewinds
    assert result['restart_new_retrieval_calls']==0 and result['corrected_committed']==15
    assert result['ledger']['invalidated']==sum(x[2] for x in rewinds)
    assert sum(e['kind']=='checkpoint' for e in events)==16+sum(x[0]-x[1] for x in rewinds)
    assert any(e['kind']==('workspace_accepted' if ok else 'workspace_rejected') for e in events)
    for e in events:
        if e['kind']=='rollback':
            prior=events[:events.index(e)]
            assert all(any(x['kind']=='finding' and x['evidence']['verdict']=='mismatch' and x['evidence']['transaction']==tx for x in prior) for tx in e['invalidated_transactions'])


def test_cli_default_and_explicit(monkeypatch):
    from tools import byzantine_agent_smoke as smoke
    received=[]
    monkeypatch.setattr(smoke,'_serve',lambda *args,**kw:received.append(kw['schedule']) or 0)
    assert smoke.main(['--run','--open'])==0
    assert smoke.main(['--run','--bz=2,3:4'])==0
    assert smoke.main(['--run','-bz=2:NA'])==0
    assert received==[rag.parse_bz('2:4'),rag.parse_bz('2,3:4'),rag.parse_bz('2:NA')]
    with pytest.raises(SystemExit):smoke.main(['--run','--bz=2:1'])


@pytest.mark.skipif(__import__('os').environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium')
def test_timeline_grows_and_preserves_multiple_branches():
    import shutil
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text().replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text()
    state={'status':'running','mode':'run','waiting':False,'events':[],'fault_schedule':rag.parse_bz('2:4;7:10'),'result':None,'error':None}
    def checkpoint(n,branch='original',kind='checkpoint',**kwargs):
        seq=len(state['events'])+1
        state['events'].append({'kind':kind,'sequence':seq,'position':n,'branch':branch,'checkpoint':f'{branch}-{n}','files':{},'manifest':{},'receipt':None,'next_query':None,**kwargs})
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=shutil.which('chromium'),args=['--no-sandbox'])
        try:
            page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_binding('ragFixture',lambda *_:state)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            blocks=page.locator('#ba-rag-original button, #ba-rag-recovered button')
            expect(blocks).to_have_count(0)
            checkpoint(0);expect(blocks).to_have_count(1)
            for i in range(1,5):checkpoint(i)
            expect(blocks).to_have_count(5)
            checkpoint(1,'recovered','rollback',from_position=4,from_branch='original',invalidated_transactions=[],discarded_checkpoint_ids=['original-2','original-3','original-4'])
            expect(blocks).to_have_count(6)
            expect(page.locator('#ba-rag-original [data-discarded=true]')).to_have_count(3)
            for i in range(2,11):checkpoint(i,'recovered')
            expect(blocks).to_have_count(15)
            checkpoint(6,'recovered-2','rollback',from_position=10,from_branch='recovered',invalidated_transactions=[],discarded_checkpoint_ids=['recovered-7','recovered-8','recovered-9','recovered-10'])
            expect(blocks).to_have_count(16)
            expect(page.locator('[data-branch="recovered"] [data-discarded=true]')).to_have_count(4)
            expect(page.locator('[data-branch="recovered-2"] button')).to_have_count(1)
            expect(page.locator('#ba-rag-progress')).to_have_text('6 · recovered-2')
            assert not errors
        finally:browser.close()
