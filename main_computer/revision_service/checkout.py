"""Bounded clean branch switching with explicit approval and durable outcomes.

Git's working-tree checkout is not a ref/index CAS transaction. Refuse dirty,
ignored, untracked, conversion-dependent and unsupported paths up front; never
force or retry a partially completed switch. Exact before/after witnesses and a
separately gated child distinguish complete from unresolved interrupted effects.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

from .service import fail
from .selected import ACTIVE, MAX_FILE, MAX_INDEX, canonical, file_bytes, parse_entries, process_may_be_alive, safe_path, sha, signature
from .advanced import Advanced
from .history import exact_commit

MAX_PATHS=256
MAX_BYTES=64*1024*1024
# Child cannot begin Git until the parent journals its PID and releases the gate.
# It writes a durable marker only after Git has exited (or timed out and been
# reaped). No automatic checkout retry, even if the parent process dies.
GATE='''import os, subprocess, sys
marker=sys.argv[1]
if sys.stdin.buffer.read(1)!=b'1':
    status='not_released'
else:
    try:
        status=str(subprocess.run(sys.argv[2:],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30,shell=False).returncode)
    except subprocess.TimeoutExpired:
        status='timeout'
    except OSError:
        status='unavailable'
with open(marker,'xb') as f:
    f.write(status.encode('ascii')); f.flush(); os.fsync(f.fileno())
'''


class Checkout:
    def __init__(self,selected): self.a=selected;self.s=selected.s;self.adv=Advanced(selected)
    def tree(self,root,oid):
        rows=self.adv.tree(root,oid)
        if len(rows)>MAX_PATHS: fail('CHECKOUT_SCOPE_TOO_LARGE','Clean branch switch is limited to 256 tracked paths.',422)
        folded=set()
        for key,entry in rows.items():
            try: path=key.decode('utf-8')
            except UnicodeError: fail('UNSUPPORTED_PATH','Checkout requires portable UTF-8 paths.',422)
            if path.casefold() in folded or entry[0] not in ('100644','100755') or path.split('/')[-1]=='.gitattributes': fail('UNSUPPORTED_CHECKOUT_TREE','Case collisions, attributes and nonregular entries are not supported.',422)
            folded.add(path.casefold());safe_path(root,path)
        return rows
    def clean(self,root,state,tree):
        if self.a.check_repo(root)!=state: fail('STALE_PLAN','Current branch or revision changed.',412)
        if (root/'.git/info/attributes').exists() or (root/'.git/worktrees').exists(): fail('UNSUPPORTED_CHECKOUT_TREE','Attributes or linked worktrees require separate governance.',422)
        raw=self.a.git(root,'status','--porcelain=v2','-z','--untracked-files=all','--ignored=matching','--ignore-submodules=none')
        if raw: fail('DIRTY_CHECKOUT','Preserve all working, staged, untracked and ignored content before switching.',409)
        if parse_entries(self.a.git(root,'ls-files','--stage','-z'))!=tree: fail('DIRTY_CHECKOUT','Index does not match the current committed tree.',409)
        fmt=self.a.git(root,'rev-parse','--show-object-format').strip().decode();total=0
        for key,(mode,oid) in tree.items():
            path=safe_path(root,key.decode());data=file_bytes(path,MAX_FILE)
            if data is None: fail('DIRTY_CHECKOUT','Tracked file is missing.',409)
            total+=len(data)
            if total>MAX_BYTES: fail('CHECKOUT_SCOPE_TOO_LARGE','Clean branch switch exceeds 64 MiB.',422)
            if hashlib.new(fmt,b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()!=oid or (os.name!='nt' and bool(path.stat().st_mode&stat.S_IXUSR)!=(mode=='100755')):
                fail('DIRTY_CHECKOUT','Working bytes or executable mode do not match committed tree.',409)
        return signature(file_bytes(root/'.git/index',MAX_INDEX))
    def evidence(self,root,name,revision):
        state=self.a.check_repo(root)
        if not state['head_oid']: fail('UNBORN_HEAD','Branch switching requires a committed current branch.',409)
        ref=self.adv.ref(root,'refs/heads/',name);exact_commit(self.s,root,revision)
        if self.adv.ref_oid(root,ref)!=revision: fail('STALE_PLAN','Destination branch moved.',412)
        if state['branch']==name: fail('NO_SELECTED_CHANGE','Branch already active.')
        source=self.tree(root,state['head_oid']);target=self.tree(root,revision)
        # Preflight target object availability and bounded size, without checkout.
        total=0
        for mode,oid in target.values():
            size=int(self.a.git(root,'cat-file','-s',oid))
            if size>MAX_FILE: fail('CHECKOUT_SCOPE_TOO_LARGE','Destination blob exceeds file limit.',422)
            total+=size
            if total>MAX_BYTES: fail('CHECKOUT_SCOPE_TOO_LARGE','Destination exceeds 64 MiB.',422)
        idx=self.clean(root,state,source)
        after={'branch':name,'head_oid':revision,'head_state':'attached'}
        return {'before':state,'after':after,'index_sha256':idx,'config_sha256':signature(file_bytes(root/'.git/config',MAX_INDEX)), 'source_paths':len(source),'target_paths':len(target)}
    def plan(self,pid,version,name,revision):
        root=self.adv.write_root(pid,version);e=self.evidence(root,name,revision)
        return self.adv.h.save_plan(pid,version,'switch_branch',e,name=name,revision=revision,effects={'working_tree_replaced':True,'index_changed':True,'commit':False,'push':False,'dirty_policy':'refuse'})
    def marker(self,op): return self.s.state_root/'checkout-receipts'/op
    def observe(self,root,expected,config):
        if self.s.git.state(root)!=expected or signature(file_bytes(root/'.git/config',MAX_INDEX))!=config: return False
        try: self.clean(root,expected,self.tree(root,expected['head_oid']))
        except Exception as exc:
            if hasattr(exc,'code'): return False
            raise
        return True
    def execute(self,op,plan,root):
        e=plan['evidence']
        if self.evidence(root,plan['name'],plan['revision'])!=e: fail('STALE_PLAN','Approved clean checkout changed.',412)
        marker=self.marker(op);marker.parent.mkdir(parents=True,exist_ok=True)
        receipt={'kind':'switch_branch','before':e['before'],'after':e['after'],'pushed':False}
        with tempfile.TemporaryDirectory(prefix='revision-checkout-',dir=self.s.state_root) as td:
            hooks=Path(td)/'hooks';hooks.mkdir()
            with self.a.db(write=True) as db:
                self.a.project(db,plan['project_id'],plan['expected_version'])
                if self.a.get_op(db,op)['state']!='running': fail('OPERATION_CANCELLED','Checkout cancelled.',409)
                self.a.change(db,op,'prepared',receipt=receipt)
            argv,env=self.s.git.command(root,('switch','--no-guess','--no-recurse-submodules','--no-overwrite-ignore',plan['name']),hooks_path=hooks)
            proc=subprocess.Popen([sys.executable,'-c',GATE,str(marker),*argv],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env,shell=False)
            released=False
            try:
                with self.a.db(write=True) as db:
                    self.a.project(db,plan['project_id'],plan['expected_version']);v=self.a.get_op(db,op);v['checkout_child_pid']=proc.pid
                    db.execute('UPDATE revision_operations SET payload=? WHERE id=?',(canonical(v),op))
                if self.evidence(root,plan['name'],plan['revision'])!=e: fail('STALE_PLAN','Checkout context changed before release.',412)
                released=True
                try: proc.communicate(b'1',timeout=45)
                except subprocess.TimeoutExpired: fail('CHECKOUT_UNCERTAIN','Checkout child may still be active; reconcile after it exits.',503)
            finally:
                if not released: proc.communicate(b'',timeout=5)
            if not marker.is_file() or marker.read_bytes()!=b'0' or not self.observe(root,e['after'],e['config_sha256']): fail('CHECKOUT_UNVERIFIED','Checkout requires explicit reconciliation.',409)
            with self.a.db(write=True) as db:
                self.a.project(db,plan['project_id'],plan['expected_version'])
                self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True},checkout_child_finished=True)
    def reconcile(self,op,confirm):
        if confirm is not True: fail('APPROVAL_REQUIRED','Explicit reconciliation approval required.')
        with self.a.operation_lock(op),self.a.db(write=True) as db:
            v=self.a.get_op(db,op);p=self.a.get_plan(db,v['plan_id']);row,_=self.s.record(db,p['project_id']);root=self.a.project(db,p['project_id'],row['version'])
            if v['state'] not in ACTIVE:return v
            if not v.get('receipt'):return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_PREPARE')
            child=v.get('checkout_child_pid');marker=self.marker(op)
            if child and not v.get('checkout_child_finished') and process_may_be_alive(child): fail('OPERATION_ACTIVE','Recorded checkout child may still be active.',409)
            if child and not marker.is_file(): fail('RECOVERY_BLOCKED','Checkout child outcome is unproven; retain state and inspect the process.',409)
            e=p['evidence'];receipt=v['receipt']
            if self.observe(root,e['after'],e['config_sha256']): return self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True,'reconciled':True},code='RECONCILED')
            if self.observe(root,e['before'],e['config_sha256']): return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_CHECKOUT_EFFECT')
            fail('RECOVERY_BLOCKED','Checkout is neither the verified initial nor final tree. No automatic reset or retry.',409)
