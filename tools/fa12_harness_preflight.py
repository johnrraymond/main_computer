"""FA12 readiness. No public paid operations, wallet signing, or settings changes.

Run the supervisor regressions and real Chromium fixture before using a live
browser gate. Optional real pinned MetaMask onboarding is local-only and
produces a single-use disposable profile for the next marketplace gate.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid
from tools.fa12_supervisor import Attempt, Journal, save, supervised

ROOT=Path(__file__).resolve().parents[1]
BASE=Path('runtime/reports/mcel-worker-live-functional/fa12')
SCHEMA='mcel.fa12.preflight.v1'
NODE_DIR=Path('tools/worker_browser_acceptance')
NODE_TESTS=('metamask_onboarding.test.mjs','metamask_cached_unlock.test.mjs',
            'metamask_sidepanel_cdp.test.mjs','worker_wallet_approvals.test.mjs',
            'worker_work_cycle.test.mjs','fa12_observer.test.mjs','fa12_shutdown.test.mjs')

def fingerprint(root):
    files=[*(root/NODE_DIR).glob('*.mjs'),root/NODE_DIR/'package-lock.json',
           *(root/p for p in ('tools/fa12_supervisor.py','tools/fa12_harness_preflight.py',
                              'tools/mcel_worker_live_functional_acceptance.py','tools/worker_live_failure_bundle.py',
                              'tests/test_fa12_supervisor.py','tests/test_mcel_worker_live_functional_acceptance.py',
                              'tests/test_worker_live_failure_bundle.py'))]
    digest=hashlib.sha256()
    for path in sorted(set(files)):
        digest.update(path.relative_to(root).as_posix().encode()+b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()

def preflight_valid(root):
    try:
        row=json.loads((root/BASE/'preflight.json').read_text(encoding='utf-8'))
        return (row.get('schema')==SCHEMA and row.get('status')=='PASS' and
                row.get('source_fingerprint')==fingerprint(root) and
                row.get('supervisor_tests') is True and row.get('node_tests') is True and
                row.get('chromium_fixture') is True)
    except (OSError,ValueError,TypeError):return False

def _test(command,cwd,timeout):
    # Unit tests contain synthetic data only. Do not capture external browser
    # process logs; the real browser rehearsal has its own supervised journal.
    try:return subprocess.run(command,cwd=cwd,timeout=timeout,check=False).returncode==0
    except (OSError,subprocess.TimeoutExpired):return False

def fixture_valid(path):
    try:
        j=Journal(path);j.poll()
        rows=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        text=path.read_text(encoding='utf-8')
        shutdown=[r['data'].get('operation') for r in rows if r['kind']=='checkpoint' and r['surface']=='harness' and r['code']=='shutdown-confirmed']
        return (j.terminal=='completed' and not j.pending and not j.fault and not j.shutdown_failure and not j.fixture_failure and j.cdp and
            shutdown==['observer','browser','http-server','profile'] and
            any(r['kind']=='stage' and r['code']=='fixture-cleanup-verified' for r in rows) and
            {'worker','wallet'}<=j.coverage and 'FA12-CANARY-SECRET-DO-NOT-RECORD' not in text and
            sum(r['kind']=='provider' and r['code']=='connect.ethers.requestAccounts.start' for r in rows)>=2 and
            any(r['kind']=='http' and r['code']=='response' and r['data'].get('status')==403 for r in rows) and
            any(r['kind']=='http' and r['code']=='failed' for r in rows) and
            any(r['kind']=='snapshot' and r['surface']=='wallet' and r['data'].get('wallet',{}).get('matching')==1 for r in rows) and
            any(r['kind']=='stage' and r['code']=='fixture-remount-verified' for r in rows) and
            any(r['kind']=='snapshot' and r['surface']=='fixture' and r['code']=='isolated-renderer' and r['data'].get('category')=='cdp-isolated' and r['data'].get('controls',{}).get('decline-analytics',{}).get('enabled')==1 and r['data'].get('passwordFields')==1 for r in rows) and
            any(r['kind']=='snapshot' and r['surface']=='fixture' and r['code']=='isolated-remount' and r['data'].get('category')=='cdp-isolated' and r['data'].get('controls',{}).get('finish',{}).get('enabled')==1 for r in rows) and
            any(r['kind']=='checkpoint' and r['surface']=='fixture' and r['code']=='isolated-renderer-verified' and r['data'].get('verified') is True for r in rows))
    except (OSError,ValueError,TypeError,KeyError):return False

def run_preflight(root=ROOT):
    base=root/BASE;base.mkdir(parents=True,exist_ok=True)
    run=base/('preflight-'+uuid.uuid4().hex);run.mkdir()
    receipt=base/'preflight.json';receipt.unlink(missing_ok=True)
    before=fingerprint(root)
    row={'schema':SCHEMA,'status':'BLOCKED','source_fingerprint':before,'run':run.name}
    save(receipt,row)
    node=shutil.which('node')
    if not node:print('FA12 PREFLIGHT BLOCKED node unavailable',flush=True);return False
    row['supervisor_tests']=_test([sys.executable,'-m','pytest','-q','--confcutdir=tests','-o','addopts=','tests/test_fa12_supervisor.py','tests/test_mcel_worker_live_functional_acceptance.py','tests/test_worker_live_failure_bundle.py'],root,120)
    row['node_tests']=_test([node,'--test',*NODE_TESTS],root/NODE_DIR,240)
    if row['supervisor_tests'] and row['node_tests']:
        env={k:v for k,v in os.environ.items() if not k.startswith('MC_FA12_')}
        code,reason,_=supervised([node,str(root/NODE_DIR/'fa12_fixture.mjs')],cwd=root/NODE_DIR,env=env,folder=run,phase='fixture',timeout=90,required=('worker','wallet'),startup=40)
        row['chromium_fixture']=code==0 and fixture_valid(run/'fixture.jsonl')
        row['fixture_reason']=reason if code!=0 or row['chromium_fixture'] else 'fixture-witness-incomplete'
    else:row['chromium_fixture']=False
    if all(row.get(k) is True for k in ('supervisor_tests','node_tests','chromium_fixture')) and fingerprint(root)==before:row['status']='PASS'
    save(receipt,row);print('FA12 PREFLIGHT',row['status'],'report='+str(receipt),flush=True)
    return row['status']=='PASS'

def _verify_profile(paths,root):
    from tools import worker_browser_acceptance as legacy
    wallet,profile,marker=paths
    owned=(legacy.WALLET_STATE/'isolated-live-msk').resolve()
    parent=wallet.parent.resolve()
    if parent.parent!=owned or not parent.name.startswith('wallet-msk-') or wallet.name!='wallet.json' or profile!=wallet.parent/'chromium-profile' or marker!=wallet.parent/'profile-wallet-address.txt' or any(p.is_symlink() for p in (wallet.parent,wallet,profile,marker)):
        raise ValueError('unowned-prepared-wallet')
    address=json.loads(wallet.read_text(encoding='utf-8'))['address']
    import re
    if not isinstance(address,str) or not re.fullmatch(r'0x[0-9a-fA-F]{40}',address) or marker.read_text(encoding='utf-8').strip().lower()!=address.lower() or not profile.is_dir():raise ValueError('prepared-wallet-identity-unverified')
    return paths

def prepare_wallet(root=ROOT):
    from tools import worker_browser_acceptance as legacy
    from tools import mcel_worker_live_functional_acceptance as live
    base=root/BASE
    if not preflight_valid(root):return False
    try:attempt=Attempt(base,'onboarding-only')
    except FileExistsError:print('FA12 REFUSED unresolved attempt',flush=True);return False
    ok=False
    try:
        node=shutil.which('node')
        if not node or not legacy.METAMASK_DIR.is_dir():raise ValueError('wallet-dependencies-missing')
        ext=legacy.ensure_metamask_extension()
        paths=live.provision_fresh_live_wallet(node=node,node_dir=root/NODE_DIR,extension_dir=ext,observation_dir=attempt.folder)
        _verify_profile(paths,root)
        save(base/'prepared-wallet.json',{'schema':SCHEMA,'source_fingerprint':fingerprint(root),'created':datetime.now(timezone.utc).isoformat(),'run_id':attempt.id,'paths':[str(p.resolve()) for p in paths]})
        ok=True;print('FA12 REAL METAMASK ONBOARDING PASS; single-use disposable profile prepared',flush=True)
    except Exception as exc:
        # The supervisor writes its classified reason independently of the child.
        # Read only the generated fixed category, never arbitrary exception text.
        reason=type(exc).__name__
        for phase in ('onboarding','generation'):
            try:
                report=json.loads((attempt.folder/(phase+'-supervisor.json')).read_text(encoding='utf-8'))
                value=report.get('reason','')
                if report.get('status')!='PASS' and isinstance(value,str) and __import__('re').fullmatch(r'[a-z0-9-]{1,100}',value):reason=value;break
            except (OSError,ValueError,TypeError):pass
        print('FA12 REAL METAMASK ONBOARDING BLOCKED',reason,flush=True)
    finally:attempt.finish(safe=True,reason='onboarding-only-no-public-mutations')
    return ok

def take_prepared_wallet(root,attempt):
    base=root/BASE;pointer=base/'prepared-wallet.json'
    if not pointer.is_file():return None
    row=json.loads(pointer.read_text(encoding='utf-8'))
    if row.get('schema')!=SCHEMA or row.get('source_fingerprint')!=fingerprint(root):raise ValueError('prepared-wallet-source-changed')
    age=datetime.now(timezone.utc)-datetime.fromisoformat(row['created'])
    if not timedelta(0)<=age<=timedelta(hours=12):raise ValueError('prepared-wallet-expired')
    paths=_verify_profile(tuple(Path(x) for x in row['paths']),root)
    # Consume before any live effects. Never automatically reuse a profile that
    # might now hold a fresh MSK. The onboarding journal stays in its own folder.
    if not isinstance(row.get('run_id'),str) or not __import__('re').fullmatch(r'[a-f0-9]{32}',row['run_id']):raise ValueError('prepared-run-invalid')
    old=base/row['run_id']
    for phase in ('generation','onboarding'):
        journal=old/(phase+'.jsonl');summary=old/(phase+'-supervisor.json')
        j=Journal(journal);j.poll()
        witness=json.loads(summary.read_text(encoding='utf-8'))
        if j.terminal!='completed' or j.pending or j.fault or (phase=='onboarding' and not j.selected_extension_observed) or witness.get('status')!='PASS' or witness.get('journal_sha256')!=hashlib.sha256(journal.read_bytes()).hexdigest():raise ValueError('prepared-observation-invalid')
        shutil.copyfile(journal,attempt.folder/journal.name);shutil.copyfile(summary,attempt.folder/summary.name)
    os.replace(pointer,attempt.folder/'prepared-wallet-consumed.json')
    return paths

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wallet-onboarding',action='store_true')
    p.add_argument('--status',action='store_true')
    a=p.parse_args(argv)
    if a.status:
        path=ROOT/BASE/'active'/'attempt.json'
        print(path.read_text(encoding='utf-8') if path.is_file() else 'FA12 unresolved lock without metadata' if path.parent.exists() else 'FA12 no unresolved attempt')
        print('FA12 preflight', 'PASS' if preflight_valid(ROOT) else 'REQUIRED')
        return 0
    if (ROOT/BASE/'active').exists():print('FA12 REFUSED unresolved or running attempt; use --status',flush=True);return 2
    if not preflight_valid(ROOT) and not run_preflight():return 1
    return 0 if not a.wallet_onboarding or prepare_wallet() else 1
if __name__=='__main__':raise SystemExit(main())
