from copy import deepcopy
from pathlib import Path
from tools import fa11_native_requester as n, release_acceptance as r
from tools import fa06_fa08_acceptance as c
from tools.fa11_scope_revision import BEFORE, AFTER, HELPER, previous_manifest


def test_native_boundary_requires_live_receipt_and_current_guard(tmp_path):
    def status(found):return r.evaluate_functional(tmp_path,observations=(found,[]))['gates']['P0-11']
    for found in ({'R03A':{}},{'fa11-native-requester':{}},{'R03B':{},'browser-requester-enforcement':{}}):
        assert status(found)['subgates']['positive']['status']!='PASS'
    assert status({'R03A':{},'fa11-native-requester':{},'fa06-requester-isolated':{}})['status']=='PASS'


def test_all_core_proofs_need_no_browser_requester_receipt(tmp_path):
    keys={k for ident,keys in r.FUNCTIONAL_PROOFS.items() if not ident.startswith('P0-15/') for k in keys}
    assert 'browser-requester-enforcement' not in keys and 'R03B' not in keys
    result=r.evaluate_functional(tmp_path,observations=({k:{} for k in keys},[]))
    assert result['core_p0_passed']==14 and result['subgates_passed']==36
    assert result['p0_total']==15 and result['subgates_total']==40
    assert result['next_action']['gate']=='P0-15'
    assert result['status']!='PASS_FUNCTIONAL_ACCEPTANCE'


def test_exact_requester_guard_witnesses_and_current_source(monkeypatch,tmp_path):
    cases=[]
    for target in n.TARGETS:
        module,name=target.split('::')
        names=[name+'[command0]',name+'[command1]'] if name=='test_data_shortcut_forwards_testnet_to_captain_o3' else [name]
        cases.extend({'module':'tests.'+Path(module).stem,'name':x,'outcome':'passed'} for x in names)
    manifest={'example.py':'a'*64}; fingerprint=c.manifest_fingerprint(manifest)
    monkeypatch.setattr(n,'manifest',lambda root:manifest)
    row={'schema':n.SCHEMA,'scope':n.SCOPE,'public_mutations':False,'status':'PASS','source_manifest':dict(manifest),
        'source_fingerprint':fingerprint,'source_fingerprint_after':fingerprint,
        'tests':{'targets':list(n.TARGETS),'returncode':0,'cases':cases}}
    assert n.valid_report(tmp_path,row)
    for i in range(len(cases)):
        bad=deepcopy(row);bad['tests']['cases'].pop(i);assert not n.valid_report(tmp_path,bad)
    bad=deepcopy(row);bad['tests']['cases'][0]['outcome']='skipped';assert not n.valid_report(tmp_path,bad)
    bad=deepcopy(row);bad['tests']['cases'].append(bad['tests']['cases'][0]);assert not n.valid_report(tmp_path,bad)
    manifest['example.py']='b'*64;assert not n.valid_report(tmp_path,row)


def test_exact_acceptance_revision_preserves_prior_receipts_only(monkeypatch,tmp_path):
    current={**AFTER,HELPER:'a'*64,'main_computer/stable_hub.py':'b'*64}
    old={**BEFORE,'main_computer/stable_hub.py':'b'*64}
    assert previous_manifest(current)==old
    monkeypatch.setattr(c,'source_manifest',lambda root:current)
    row={'status':'PASS','source_manifest':old,'source_fingerprint':c.manifest_fingerprint(old)}
    assert c.source_matches(tmp_path,row)
    assert not c.source_matches(tmp_path,{**row,'status':'BLOCKED'})
    current['main_computer/stable_hub.py']='c'*64
    assert not c.source_matches(tmp_path,row)
    current['main_computer/stable_hub.py']='b'*64
    current[c.RUNNER_PATH]='f'*64
    assert not c.source_matches(tmp_path,row)


def test_native_core_rejects_live_flags_and_never_launches_browser(monkeypatch,tmp_path):
    from tools import worker_consolidated_acceptance as w, fa10b_native_worker as worker
    import pytest
    for flags in (['--run-missing'],['--authorize-testnet-work'],['--authorize-mainnet-work'],['--authorize-mainnet-settlement']):
        with pytest.raises(SystemExit):w.main(['--native-core',*flags])
    calls=[]
    monkeypatch.setattr(w,'run_lane',lambda *a:pytest.fail('live lane called'))
    monkeypatch.setattr(worker,'run',lambda:calls.append('worker') or True)
    monkeypatch.setattr(n,'run',lambda:calls.append('requester') or True)
    monkeypatch.setattr(c,'run_isolated',lambda lane:calls.append(lane) or True)
    monkeypatch.setattr(r,'evaluate_functional',lambda root:{'core_p0_passed':14,'core_p0_total':14,'gates':{k:{'status':'PASS'} for k in ('P0-10','P0-11')}})
    assert w.main(['--native-core'])==0
    assert calls==['worker','requester','requester']
