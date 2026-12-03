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
