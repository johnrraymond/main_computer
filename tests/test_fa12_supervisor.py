import json
import os
from pathlib import Path
import sys
import pytest
from tools.fa12_supervisor import Journal, Attempt, supervised


def row(seq,kind,code,data=None):
    return dict(v=1,seq=seq,ms=seq,kind=kind,surface='harness',code=code,data=data or {})

def run(tmp,rows,tail='',**kw):
    script='import os,time,json,sys\np=os.environ["MC_FA12_JOURNAL"]\nwith open(p,"w") as f:\n'
    script+='    f.write('+repr(''.join(json.dumps(x)+'\n' for x in rows))+')\n    f.flush();os.fsync(f.fileno())\n'+tail+'\n'
    return supervised([sys.executable,'-S','-c',script],cwd=tmp,env=os.environ,folder=tmp,phase='test',timeout=12,startup=5,stall=1.5,**kw)

@pytest.mark.parametrize('end,expected', [('completed',0),('failed',None)])
def test_terminal(tmp_path,end,expected):
    code,_,_=run(tmp_path,[row(1,'heartbeat','sample',{'worker':True,'wallet':True,'cdp':True}),row(2,'terminal',end)],required=('worker','wallet'))
    assert code==expected

def test_lost_heartbeat_preserves_effect(tmp_path):
    code,reason,s=run(tmp_path,[row(1,'heartbeat','sample',{'cdp':True}),row(2,'risk','paid-submission')],tail='time.sleep(30)')
    assert code is None and reason=='observer-heartbeat-lost' and s['risk'] and s['events']==2

def test_startup_timeout(tmp_path):
    code,reason,_=run(tmp_path,[row(1,'stage','launch')],tail='time.sleep(30)')
    assert code is None and reason=='observer-startup-timeout'

def test_zero_exit_without_terminal_refused(tmp_path):
    code,_,_=run(tmp_path,[row(1,'heartbeat','sample',{'cdp':True})]);assert code is None

def test_missing_surface_refused(tmp_path):
    code,_,_=run(tmp_path,[row(1,'heartbeat','sample',{'worker':True,'cdp':True}),row(2,'terminal','completed')],required=('worker','wallet'));assert code is None

def test_crash_retains_partial_journal(tmp_path):
    code,_,s=run(tmp_path,[row(1,'risk','paid-submission')],tail='os._exit(7)');assert code==7 and s['risk'] and s['terminal'] is None

def test_sequence_gap_refused(tmp_path):
    code,reason,_=run(tmp_path,[row(2,'terminal','completed')],heartbeat=False);assert code is None and reason=='observer-journal-or-launch-failed'

def test_unknown_secret_field_refused(tmp_path):
    code,reason,_=run(tmp_path,[row(1,'checkpoint','x',{'mnemonic':'never-export'})],heartbeat=False);assert code is None and reason=='observer-journal-or-launch-failed'

def test_partial_line_cannot_pass(tmp_path):
    code,_,s=run(tmp_path,[row(1,'terminal','completed')],tail='open(p,"a").write("{")',heartbeat=False);assert code is None and s['partial_line']

def test_lock_refuses_duplicate_and_preserves_uncertain(tmp_path):
    a=Attempt(tmp_path,'work-cycle');a.arm();a.finish(safe=False,reason='uncertain')
    with pytest.raises(FileExistsError):Attempt(tmp_path,'work-cycle')
    assert (a.folder/'effect-intent.json').is_file()

def test_safe_attempt_unlocks(tmp_path):
    a=Attempt(tmp_path,'onboarding-only');a.finish(safe=True,reason='no effect');b=Attempt(tmp_path,'work-cycle');assert b.id!=a.id

def test_no_raw_stdio_saved(tmp_path):
    code,_,_=run(tmp_path,[row(1,'terminal','completed')],tail='print("secret-stdout");print("secret-stderr",file=sys.stderr)',heartbeat=False)
    assert code==0 and all('secret-stdout' not in x.read_text() and 'secret-stderr' not in x.read_text() for x in tmp_path.iterdir())


def test_navigation_checkpoint_recovers_without_fatal_fault(tmp_path):
    code,reason,s=run(tmp_path,[
        row(1,'heartbeat','sample',{'metamask':True,'currentMetamask':True,'cdp':True}),
        row(2,'fault','snapshot-unavailable',{'id':5,'reason':'navigation-context-replaced','route':'browser-error-page'}),
        row(3,'checkpoint','coverage-interrupted',{'surface':'metamask','elapsed':0}),
        row(4,'heartbeat','sample',{'metamask':True,'currentMetamask':False,'cdp':True}),
        row(5,'checkpoint','coverage-restored',{'surface':'metamask','elapsed':4000}),
        row(6,'heartbeat','sample',{'metamask':True,'currentMetamask':True,'cdp':True}),
        row(7,'terminal','completed')],required=('metamask',))
    assert code==0 and reason=='exited-0' and s['current_coverage']==['metamask'] and not s['fault']
    assert s['last_diagnostic']['data']['reason']=='navigation-context-replaced'


def test_sustained_coverage_loss_still_blocks(tmp_path):
    code,reason,s=run(tmp_path,[
        row(1,'heartbeat','sample',{'metamask':True,'currentMetamask':False,'cdp':True}),
        row(2,'fault','coverage-lost',{'surface':'metamask','elapsed':25000})],tail='time.sleep(30)',required=('metamask',))
    assert code is None and reason=='observer-coverage-lost' and s['fault']=='coverage-lost'
    assert not s['current_coverage'] and s['coverage']==['metamask']


def test_shutdown_timeout_distinguished_from_lost_heartbeat(tmp_path):
    code,reason,s=run(tmp_path,[row(1,'heartbeat','sample',{'cdp':True}),row(2,'stage','shutdown-browser')],tail='time.sleep(30)',shutdown_timeout=2.0)
    assert code is None and reason=='shutdown-browser-timeout' and s['shutdown_stage']=='shutdown-browser'


def test_shutdown_can_finish_after_ordinary_heartbeat_deadline(tmp_path):
    code,reason,s=run(tmp_path,[row(1,'heartbeat','sample',{'cdp':True,'worker':True}),row(2,'stage','shutdown-browser')],tail='time.sleep(2)\nopen(p,"a").write('+repr(json.dumps(row(3,'terminal','completed'))+'\n')+')',shutdown_timeout=4,required=('worker',))
    assert code==0 and reason=='exited-0'


def test_old_observer_stopped_trace_gets_shutdown_diagnosis(tmp_path):
    stopped=row(2,'lifecycle','stopped');stopped['surface']='observer'
    code,reason,s=run(tmp_path,[row(1,'heartbeat','sample',{'cdp':True}),stopped,row(3,'target','page-close')],tail='time.sleep(30)',shutdown_timeout=0.8)
    assert code is None and reason=='shutdown-browser-timeout' and s['terminal'] is None


def test_shutdown_fault_cannot_certify_even_with_zero_exit(tmp_path):
    code,reason,s=run(tmp_path,[row(1,'heartbeat','sample',{'cdp':True}),row(2,'stage','shutdown-browser'),row(3,'fault','shutdown-step-failed',{'operation':'browser','reason':'timeout'}),row(4,'terminal','completed')])
    assert code is None and reason=='shutdown-browser-timeout' and s['shutdown_failure']==reason


def test_terminal_does_not_excuse_hung_child(tmp_path):
    code,reason,_=run(tmp_path,[row(1,'heartbeat','sample',{'cdp':True}),row(2,'terminal','completed')],tail='time.sleep(30)',shutdown_timeout=0.8)
    assert code is None and reason=='child-exit-after-terminal-timeout'


def test_selected_extension_witness_must_correlate_snapshot_and_current_coverage(tmp_path):
    def make(matched=True,current=True,complete=True):
        sample=row(2,'snapshot','selected-renderer',{'id':8,'route':'home-root','category':'cdp-isolated','ready':'complete' if complete else 'loading'})
        sample['surface']='metamask-home'
        checkpoint=row(3,'checkpoint','selected-extension-observed',{'id':8 if matched else 9,'route':'home-root','category':'cdp-isolated'})
        checkpoint['surface']='observer'
        return [row(1,'heartbeat','sample',{'metamask':True,'currentMetamask':current,'cdp':True}),sample,checkpoint,row(4,'terminal','completed')]
    for i,(matched,current,complete,expected) in enumerate([(True,True,True,True),(False,True,True,False),(True,False,True,False),(True,True,False,False)]):
        path=tmp_path/f'{i}.jsonl';path.write_text(''.join(json.dumps(x)+'\n' for x in make(matched,current,complete)))
        j=Journal(path);j.poll();assert j.selected_extension_observed is expected


def test_onboarding_supervisor_refuses_historical_only_coverage(tmp_path):
    rows=[row(1,'heartbeat','sample',{'metamask':True,'currentMetamask':True,'cdp':True}),row(2,'terminal','completed')]
    script='import os,json\nwith open(os.environ["MC_FA12_JOURNAL"],"w") as f:f.write('+repr(''.join(json.dumps(x)+'\n' for x in rows))+')'
    code,reason,_=supervised([sys.executable,'-S','-c',script],cwd=tmp_path,env=os.environ,folder=tmp_path,phase='onboarding',timeout=12,required=('metamask',))
    assert code is None and reason=='selected-extension-observation-unverified'
