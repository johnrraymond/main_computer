from copy import deepcopy
from pathlib import Path
from tools import fa10_acceptance as f, fa10b_native_worker as n, release_acceptance as r


def proofs():
    return {k: {} for ident,keys in r.FUNCTIONAL_PROOFS.items() if not ident.startswith('P0-15/') for k in keys}


def test_managed_evidence_and_guard_are_separate_from_browser(tmp_path):
    found={'R03A':{},'fa10b-native-worker':{}}
    out=r.evaluate_functional(tmp_path,observations=(found,[]))
    assert out['gates']['P0-10']['status']=='PASS'
    assert out['gates']['P0-15']['status']!='PASS'
    assert out['gates']['P0-15']['execution_deferred']
    for key in found:
        out=r.evaluate_functional(tmp_path,observations=({key:{}},[]))
        assert out['gates']['P0-10']['status']!='PASS'


def test_meta_mask_remains_mandatory(tmp_path,monkeypatch):
    # Synthetic positive requester completion is for testing the scheduling
    # predicate only; no actual proof key or positive criterion is changed.
    monkeypatch.setitem(r.FUNCTIONAL_PROOFS,'P0-11/positive',('test-only-positive',))
    found=proofs()
    out=r.evaluate_functional(tmp_path,observations=(found,[]))
    assert out['core_p0_passed']==14 and out['p0_total']==15
    assert out['next_action']['gate']=='P0-15' and not out['metamask_deferred']
    assert out['status']!='PASS_FUNCTIONAL_ACCEPTANCE'
    found['browser-work-cycle']={}
    assert r.evaluate_functional(tmp_path,observations=(found,[]))['gates']['P0-15']['status']!='PASS'
    found.update({'fa05-wallet-msk':{},'fa05-offer-registration':{}})
    assert r.evaluate_functional(tmp_path,observations=(found,[]))['gates']['P0-15']['status']!='PASS'
    found['browser-requester-enforcement']={}
    assert r.evaluate_functional(tmp_path,observations=(found,[]))['status']=='PASS_FUNCTIONAL_ACCEPTANCE'


def test_final_runner_requires_authorization_and_all_core_gates(monkeypatch):
    calls=[]
    report={'gates':{'P0-10':{'status':'PASS'},'P0-11':{'status':'BLOCKED'},'P0-15':{'status':'BLOCKED','subgates':{k:{'status':'NOT_RUN'} for k in ('requester-policy','wallet-msk','offer-registration','work-cycle')}}}}
    monkeypatch.setattr(r,'evaluate_functional',lambda root:report)
    def browser(*args):
        calls.append(args)
        if args[0]=='requester-enforcement':
            report['gates']['P0-15']['subgates']['requester-policy']['status']='PASS'
        return True
    monkeypatch.setattr(f,'_browser',browser)
    assert not f.final_metamask(authorized=True) and not calls
    report['gates']['P0-11']['status']='PASS'
    assert not f.final_metamask(authorized=False) and not calls
    assert f.final_metamask(authorized=True) and calls[0][0]=='requester-enforcement'
    assert calls[1][0]=='work-cycle' and '--marketplace-campaign' in calls[1]
    report['gates']['P0-15']['status']='PASS'
    assert f.final_metamask(authorized=True) and len(calls)==2


def test_core_refresh_never_launches_wallet(monkeypatch):
    calls=[]
    monkeypatch.setattr(f.campaign,'run_isolated',lambda lane:True)
    monkeypatch.setattr(f.campaign,'run_readiness',lambda:True)
    monkeypatch.setattr(f.campaign,'browser_verified',lambda:False)
    monkeypatch.setattr(n,'run',lambda:True)
    monkeypatch.setattr(f.native_requester,'run',lambda:True)
    monkeypatch.setattr(f,'_browser',lambda *args:calls.append(args) or True)
    assert f.refresh(authorize_testnet_org_signing=True,authorize_testnet_browser_campaign=True)
    assert calls==[]


def test_guard_receipt_requires_every_exact_witness_and_matching_source(monkeypatch,tmp_path):
    cases=[]
    for target in n.TARGETS:
        module,name=target.split('::')
        names=[name+'[revoked]',name+'[expired]'] if name.startswith('test_pending_offer_refuses_revoked_or_expired_msk') else [name]
        cases.extend({'module':'tests.'+Path(module).stem,'name':name,'outcome':'passed'} for name in names)
    result={'targets':list(n.TARGETS),'returncode':0,'cases':cases}
    manifest={'example.py':'a'*64}; fingerprint=n.campaign.manifest_fingerprint(manifest)
    monkeypatch.setattr(n,'manifest',lambda root:manifest)
    row={'schema':n.SCHEMA,'scope':n.SCOPE,'public_mutations':False,'status':'PASS','source_manifest':dict(manifest),'source_fingerprint':fingerprint,'source_fingerprint_after':fingerprint,'tests':result}
    assert n.valid_report(tmp_path,row)
    for index in range(len(cases)):
        bad=deepcopy(row);bad['tests']['cases'].pop(index)
        assert not n.valid_report(tmp_path,bad)
    bad=deepcopy(row);bad['tests']['cases'][0]['outcome']='skipped'
    assert not n.valid_report(tmp_path,bad)
    bad=deepcopy(row);bad['tests']['cases'].append(bad['tests']['cases'][0])
    assert not n.valid_report(tmp_path,bad)
    manifest['example.py']='b'*64
    assert not n.valid_report(tmp_path,row)
