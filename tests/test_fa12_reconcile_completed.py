from __future__ import annotations
import copy
from collections import Counter
import json
from pathlib import Path
import os
import pytest
from zipfile import ZipFile
from tools import fa12_reconcile_completed as r


def encoded(row): return json.dumps(row).encode()

def row(kind,surface,code,data=None):
    return dict(v=1,seq=0,ms=0,kind=kind,surface=surface,code=code,data=data or {})

def put_journal(data,phase,rows,**meta):
    for i,x in enumerate(rows,1):x['seq']=x['ms']=i
    raw=b''.join(encoded(x)+b'\n' for x in rows)
    data[f'observations/{phase}.jsonl']=raw
    data[f'observations/{phase}-supervisor.json']=encoded(dict(phase=phase,journal_sha256=r.sha(raw),validated_bytes=len(raw),partial_line=False,fault=None,fixture_failure=None,events=len(rows),counts=dict(Counter(x['kind'] for x in rows)),terminal=rows[-1]['code'],**meta))

@pytest.fixture
def bundle_data():
    data={}
    for p in ('generation','onboarding'):
        put_journal(data,p,[row('terminal','harness','completed')],status='PASS',reason='exited-0',selected_extension_observed=True,coverage=['metamask'])
    rows=[]
    for mark in r.MARKS:
        if mark=='captainCompleted':
            rows += [row('risk','harness','captain-paid-submission'),row('ledger','hub','captain-completed',dict(status='completed',request='a'*24,session='b'*24))]
        if mark=='workerDelivered':
            rows += [row('ledger','worker','delivery-correlated',dict(matched=True,request='a'*24,session='b'*24))]
        rows.append(row('checkpoint','worker',mark,{'verified':True}))
    rows.extend([row('checkpoint','harness','shutdown-confirmed',{'operation':'observer'}),row('fault','harness','shutdown-step-failed',{'operation':'browser','reason':'timeout'}),row('checkpoint','gateway','revocation',{'verified':True}),row('terminal','harness','failed')])
    put_journal(data,'live',rows,status='UNVERIFIED',reason='shutdown-browser-timeout',shutdown_failure='shutdown-browser-timeout',cdp=True,selected_extension_observed=True,coverage=['metamask','wallet','worker'])
    data['observations/effect-intent.json']=encoded(dict(run_id='a'*32,gate='work-cycle',status='LIVE_EFFECTS_POSSIBLE',schema='mcel.fa12.supervision.v1'))
    data['evidence/live-gate-evidence.json']=encoded(dict(schema='mcel.worker.native-live-evidence.v1',stage='workerDelivered',gate='work-cycle',network='testnet',surface='native-mcel',ok=True,cleanupOk=False,errorClass=None,marketplaceCampaign='FA05-v1',campaignCleanup='VERIFIED',gatewayAuthenticated=True,gatewaySessionRevoked=True,campaignPaidSubmissionAttempted=True,campaignSpendAttempted=True,proofs=dict.fromkeys(r.MARKS,True)))
    data['evidence/live-run-report.json']=encoded(dict(gates={'work-cycle':{'reason':'browser-cleanup-unverified','status':'UNVERIFIED'}}))
    return data

def modify_live(data, change):
    rows=[json.loads(x) for x in data['observations/live.jsonl'].splitlines()];change(rows)
    meta=json.loads(data['observations/live-supervisor.json']);meta={k:v for k,v in meta.items() if k in ('status','reason','shutdown_failure','cdp','selected_extension_observed','coverage')}
    put_journal(data,'live',rows,**meta)

def test_completed_bundle(bundle_data):
    assert r.verify_bundle(bundle_data)[3]['assertions']==18

@pytest.mark.parametrize('change,reason',[
    (lambda rows: next(x for x in rows if x['code']=='delivery-correlated')['data'].update(session='c'*24),'delivery-correlation-invalid'),
    (lambda rows: rows.insert(1,row('risk','harness','captain-paid-submission')),'paid-operation-ambiguous'),
    (lambda rows: rows.remove(next(x for x in rows if x['code']=='workerWithdrawn')),'checkpoint-missing-or-duplicate'),
    (lambda rows: next(x for x in rows if x['code']=='revocation')['data'].update(verified=False),'shutdown-or-revocation-not-proven'),
    (lambda rows: rows.insert(1,row('terminal','harness','completed')),'journal-terminal-invalid'),
])
def test_bad_journal_refused(bundle_data,change,reason):
    modify_live(bundle_data,change)
    with pytest.raises(r.Refusal,match=reason):r.verify_bundle(bundle_data)

@pytest.mark.parametrize('key,value',[('ok',False),('campaignCleanup','UNVERIFIED'),('gatewaySessionRevoked',False),('network','mainnet')])
def test_unverified_functional_evidence_refused(bundle_data,key,value):
    e=json.loads(bundle_data['evidence/live-gate-evidence.json']);e[key]=value;bundle_data['evidence/live-gate-evidence.json']=encoded(e)
    with pytest.raises(r.Refusal,match='functional-postconditions-incomplete'):r.verify_bundle(bundle_data)

def write_zip(path,data,bad_hash=False):
    manifest=dict(schema='mcel.worker.failure-bundle.v1',gate='work-cycle',status='UNVERIFIED',stage='workerDelivered',reason='browser-cleanup-unverified',process='shutdown-browser-timeout',missing=[],files=[dict(path=k,bytes=len(v),sha256='0'*64 if bad_hash else r.sha(v)) for k,v in data.items()])
    with ZipFile(path,'w') as z:
        for k,v in data.items():z.writestr(k,v)
        z.writestr('manifest.json',encoded(manifest))

def test_hash_validation(tmp_path,bundle_data):
    p=tmp_path/'bundle.zip';write_zip(p,bundle_data);assert r.read_bundle(p)==bundle_data
    write_zip(p,bundle_data,True)
    with pytest.raises(r.Refusal,match='bundle-hash-mismatch'):r.read_bundle(p)

@pytest.mark.parametrize('name,cmd,pid,reason',[
    ('chrome.exe',None,40,'chromium-process-present'),
    ('chrome_crashpad_handler.exe','unrelated',40,'chromium-process-present'),
    ('python.exe','python -m tools.fa10_acceptance',40,'acceptance-process-present'),
    ('node.exe',None,40,'process-command-line-unavailable'),
    ('notepad.exe','notepad',55,'original-supervisor-pid-present'),
])
def test_process_refusal(name,cmd,pid,reason):
    assert r.classify_processes([dict(Name=name,ProcessId=pid,CommandLine=cmd)],55)==[reason]

def test_venv_launcher_not_confused_with_other_campaign():
    me=os.getpid();rows=[dict(Name='python.exe',ProcessId=me,ParentProcessId=71,CommandLine='python -m tools.fa12_reconcile_completed'),dict(Name='python.exe',ProcessId=71,ParentProcessId=72,CommandLine='python -m tools.fa12_reconcile_completed'),dict(Name='powershell.exe',ProcessId=72,ParentProcessId=0,CommandLine='powershell'),dict(Name='msedge.exe',ProcessId=73,ParentProcessId=0,CommandLine='msedge')]
    assert not r.classify_processes(rows,999)
    rows.append(dict(Name='python.exe',ProcessId=74,ParentProcessId=0,CommandLine='python -m tools.fa12_reconcile_completed'))
    assert r.classify_processes(rows,999)==['acceptance-process-present']
