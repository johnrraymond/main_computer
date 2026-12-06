"""REVCTRL-02D additive integration with the accepted B2/B3/C operation journal.
The local revision executor continues to own approval, worker capacity and recovery.
"""
from __future__ import annotations
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

from main_computer.revision_remote import GitRemote, Targets, RemoteError, DEFAULT_PATTERNS, canonical, digest, name, refuse
from .service import RevisionError, fail
from .selected import ACTIVE, TTL, process_may_be_alive

INTENTS=('publish_revision','publish_checkpoint','fetch_remote_revision','provision_gitea_repository','create_gitea_release')
GATE='''import os, subprocess, sys
marker=sys.argv[1]
if sys.stdin.buffer.read(1)!=b'1': status='not_released'
else:
    try: status=str(subprocess.run(sys.argv[2:],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=90,shell=False).returncode)
    except subprocess.TimeoutExpired: status='timeout'
    except OSError: status='unavailable'
with open(marker,'xb') as f:
    f.write(status.encode('ascii')); f.flush(); os.fsync(f.fileno())
'''

@contextmanager
def translated():
    try: yield
    except RemoteError as exc: raise RevisionError(exc.code,str(exc),exc.status) from None

class RemoteOperations:
    def __init__(self,a): self.a=a;self.s=a.s
    def transport(self,target=None):
        targets=Targets()
        # Only server-resolved, identity-pinned fixture targets select the
        # incumbent credential compatibility mode. Never change global targets.
        if target and 'fixture_repository_id' in target:
            from main_computer.revision_remote import Gitea
            targets.gitea=Gitea(targets.env,incumbent_fixture=True)
        return GitRemote(targets)
    def schema(self,db):
        db.execute('CREATE TABLE IF NOT EXISTS revision_remote_bindings(pid TEXT PRIMARY KEY, version INTEGER NOT NULL, target TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS revision_publication_policy(pid TEXT PRIMARY KEY, version INTEGER NOT NULL, payload TEXT NOT NULL)')
    def config(self,db,pid):
        self.s.record(db,pid);self.schema(db)
        binding=db.execute('SELECT version,target FROM revision_remote_bindings WHERE pid=?',(pid,)).fetchone()
        policy=db.execute('SELECT payload FROM revision_publication_policy WHERE pid=?',(pid,)).fetchone()
        return (dict(binding) if binding else None),json.loads(policy[0]) if policy else {'version':0,'blocked_names':[],'deny_patterns':{}}
    def configure(self,pid,body,kind):
        with translated(),self.a.db(write=True) as db:
            row,_=self.s.record(db,pid)
            if type(body['expected_version']) is not int or body['expected_version']!=row['version']: fail('STALE_VERSION','Project registry changed.',412)
            if row['locked'] or row['archived']: fail('WRITE_SCOPE_DENIED','Project locked or archived.',403)
            if db.execute('SELECT 1 FROM revision_operations WHERE pid=? AND state IN (?,?,?,?)',(pid,*ACTIVE)).fetchone(): fail('REPOSITORY_BUSY','Finish or reconcile active operation.',409)
            binding,policy=self.config(db,pid)
            if kind=='binding':
                version=binding['version'] if binding else 0
                if type(body['expected_binding_version']) is not int or body['expected_binding_version']!=version: fail('STALE_VERSION','Remote binding changed.',412)
                from .live_fixture import PREFIX
                if isinstance(body['target'],str) and body['target'].startswith(PREFIX):fail('LIVE_FIXTURE_SCOPE_DENIED','Fixture bindings are issued only by acceptance provisioning.',403)
                target=Targets().get(body['target'])
                db.execute('INSERT INTO revision_remote_bindings VALUES(?,?,?) ON CONFLICT(pid) DO UPDATE SET version=excluded.version,target=excluded.target',(pid,version+1,target['alias']))
                return {'version':version+1,'target':target['alias']}
            if type(body['expected_policy_version']) is not int or body['expected_policy_version']!=policy['version']: fail('STALE_VERSION','Publication policy changed.',412)
            names=body['blocked_names'];patterns=body['deny_patterns']
            if not isinstance(names,list) or len(names)>100 or any(not isinstance(n,str) or not n or len(n)>128 or any(c in n for c in '/\\\0\r\n') for n in names): fail('INVALID_SECURITY_POLICY','Expected bounded literal blocked basenames.')
            if not isinstance(patterns,dict) or len(patterns)>20: fail('INVALID_SECURITY_POLICY','Expected bounded named literal deny patterns.')
            for k,v in patterns.items():
                name(k)
                if k in DEFAULT_PATTERNS or not isinstance(v,str) or not 4<=len(v)<=128 or any(c in v for c in '\0\r\n'): fail('INVALID_SECURITY_POLICY','Invalid literal deny rule.')
            policy={'version':policy['version']+1,'blocked_names':sorted(set(n.casefold() for n in names)),'deny_patterns':patterns}
            db.execute('INSERT INTO revision_publication_policy VALUES(?,?,?) ON CONFLICT(pid) DO UPDATE SET version=excluded.version,payload=excluded.payload',(pid,policy['version'],canonical(policy)))
            return self.public_policy(policy)
    @staticmethod
    def public_policy(policy): return {'version':policy['version'],'blocked_names':policy['blocked_names'],'literal_rule_names':sorted(policy['deny_patterns']),'builtin_rule_names':sorted(DEFAULT_PATTERNS),'production_security_certified':False}
    def context(self,pid,version=None,write=False):
        with self.a.db(write=True) as db:
            row,root=self.s.record(db,pid)
            if write: root=self.a.project(db,pid,version)
            binding,policy=self.config(db,pid)
        return root,binding,policy
    def target(self,binding,write=False,root=None,pid=None):
        if not binding: fail('REMOTE_NOT_CONFIGURED','Configure an explicit named remote binding.',409)
        from .live_fixture import PREFIX, resolve
        if binding['target'].startswith(PREFIX):return resolve(self.s,pid,binding['target'])
        targets=Targets();target=targets.get(binding['target'])
        if write:
            allowed={x.strip() for x in os.environ.get('MAIN_COMPUTER_REVISION_REMOTE_WRITE_TARGETS','').split(',') if x.strip()}
            if target['alias'] not in allowed: fail('REMOTE_WRITE_SCOPE_DENIED','Target is not explicitly enabled for isolated remote writes.',403)
            if target['kind']=='gitea' and not target['repo'].startswith('revctrl-fixture-'):
                from .cutover import production_target
                production_target(self.s,root,target,targets.gitea.repository(target['owner'],target['repo']))
            if target['kind']=='https' and not target['url'].rsplit('/',1)[-1].startswith('revctrl-fixture-'):fail('REMOTE_WRITE_SCOPE_DENIED','Only explicitly named disposable HTTPS targets may be mutated in 02D.',403)
        return target
    def observe(self,pid,kind,query):
        with translated():
            root,binding,policy=self.context(pid);transport=self.transport()
            if kind=='remote-binding':return {'binding':binding,'targets':[{'alias':v['alias'],'kind':v['kind'],'owner':v.get('owner'),'repo':v.get('repo')} for v in transport.targets.inventory()]}
            if kind=='publication-policy':return {'policy':self.public_policy(policy)}
            target=self.target(binding,pid=pid);transport=self.transport(target)
            if kind=='remote-status':return transport.compare(root,self.s.state_root,target,query['branch'])
            if target['kind']!='gitea':fail('UNSUPPORTED_TARGET','Gitea inventory requires an existing Gitea target.',422)
            if kind=='remote-repository':return {'repository':transport.targets.gitea.repository(target['owner'],target['repo'])}
            return {'items':transport.targets.gitea.inventory(target['owner'],target['repo'],query['kind'],query.get('page',1))}
    def evidence(self,pid,version,kind,params):
        root,binding,policy=self.context(pid,version,write=True)
        self.a.check_repo(root) # retain the existing B2/C isolation and hook refusal
        target=self.target(binding,write=kind!='fetch_remote_revision',root=root,pid=pid);transport=self.transport(target)
        if 'fixture_repository_id' in target and (kind!='publish_revision' or params.get('branch')!='main'):
            fail('LIVE_FIXTURE_SCOPE_DENIED','Acceptance grant authorizes only initial main publication.',403)
        if target['kind']=='test-bare':
            from urllib.parse import urlsplit, unquote
            from urllib.request import url2pathname
            dest=Path(url2pathname(urlsplit(target['url']).path)).resolve()
            install=getattr(self.s,'main_root',None)
            if dest==root or dest in root.parents or root in dest.parents or (install is not None and (dest==install or dest in install.parents or install in dest.parents)):
                fail('REMOTE_WRITE_SCOPE_DENIED','Disposable bare remote must be outside source and installation trees.',403)
        repo_info=transport.targets.gitea.repository(target['owner'],target['repo']) if target['kind']=='gitea' else None
        if 'fixture_repository_id' in target and (not repo_info or repo_info['id']!=target['fixture_repository_id'] or repo_info.get('private') is not True or repo_info.get('empty') is not True):
            fail('LIVE_FIXTURE_REMOTE_UNVERIFIED','Fixture must still be the exact private empty repository.',409)
        if root in self.s.production_paths and kind!='fetch_remote_revision':
            from .cutover import production_target
            production_target(self.s,root,target,repo_info)
            if kind=='provision_gitea_repository':fail('REMOTE_WRITE_SCOPE_DENIED','Production repository must already exist.',403)
        base={'binding':binding,'target':target,'remote_repository_id':repo_info['id'] if repo_info else None,'policy_digest':digest(policy)}
        if kind=='provision_gitea_repository':
            if target['kind']!='gitea' or target['owner']!=transport.targets.gitea.user: fail('PROVISION_SCOPE_DENIED','Only an approved incumbent-account repository can be provisioned.',403)
            if repo_info is not None: fail('REMOTE_EXISTS','Existing repository will not be modified.',409)
            base['gitea_account']=transport.targets.gitea.identity()
            return root,base
        if target['kind']=='gitea' and repo_info is None: fail('REMOTE_NOT_FOUND','Provision or select an existing Gitea repository.',404)
        if repo_info and (repo_info.get('archived') or repo_info.get('mirror')) and kind!='fetch_remote_revision':fail('REMOTE_READ_ONLY','Remote repository is archived or is a pull mirror.',409)
        if target['kind']=='gitea' and kind!='fetch_remote_revision':
            base['gitea_account']=transport.targets.gitea.identity()
            if transport.targets.gitea.inventory(target['owner'],target['repo'],'push_mirrors'):
                fail('REMOTE_FANOUT_UNPROVEN','Configured push mirrors can publish elsewhere; governed mirror policy required.',409)
            if any(v.get('active') is not False for v in transport.targets.gitea.inventory(target['owner'],target['repo'],'hooks')):
                fail('REMOTE_FANOUT_UNPROVEN','Active Gitea hooks require explicit governance.',409)
        if kind=='create_gitea_release':
            if target['kind']!='gitea':fail('UNSUPPORTED_TARGET','Release requires Gitea.',422)
            tag=name(params['tag']);title=params['title'];draft=params['draft']
            if not isinstance(title,str) or not 1<=len(title)<=128 or any(ord(c)<32 for c in title) or type(draft) is not bool:fail('INVALID_RELEASE','Expected explicit bounded title and draft flag.')
            for rule,pat in DEFAULT_PATTERNS.items():
                if re.search(pat,title.encode()):fail('SECURITY_SCAN_BLOCKED','Release title blocked by security policy.',409)
            if any(x in title for x in policy['deny_patterns'].values()):fail('SECURITY_SCAN_BLOCKED','Release title blocked by security policy.',409)
            with transport.scratch(root,self.s.state_root) as (scratch,fmt):
                revision=transport.exact(scratch,params['revision'],fmt);ref='refs/tags/'+tag
                if transport.remote_ref(scratch,target,ref)!=revision:fail('REMOTE_TAG_NOT_PROVEN','Publish exact checkpoint before creating a release.',409)
            if transport.targets.gitea.release(target['owner'],target['repo'],tag) is not None:fail('RELEASE_EXISTS','Existing release will not be changed.',409)
            return root,{**base,'ref':ref,'new_oid':revision}
        if kind in ('publish_revision','publish_checkpoint'):
            e=transport.publication(root,self.s.state_root,target,params['branch'] if kind=='publish_revision' else params['tag'],params['revision'],policy,tag=kind=='publish_checkpoint')
            if 'fixture_repository_id' in target and e['old_oid'] is not None:fail('LIVE_FIXTURE_REMOTE_UNVERIFIED','Fixture branch must be absent.',409)
            return root,{**base,**e}
        if kind=='fetch_remote_revision':
            with transport.scratch(root,self.s.state_root) as (scratch,fmt):
                ref=transport.branch(scratch,params['branch']);remote=transport.remote_ref(scratch,target,ref)
                if remote is None:fail('REMOTE_REF_NOT_FOUND','Requested remote branch does not exist.',404)
                track='refs/revision-service/remotes/'+target['alias']+'/'+params['branch']
                if transport.run(root,'symbolic-ref','-q',track,allow=(0,1,128))[0]==0:fail('INDIRECT_REF','Symbolic tracking ref refused.',422)
                rc,old=transport.run(root,'rev-parse','--verify',track,allow=(0,128))
                prior=old.strip().decode() if rc==0 else None
                if prior==remote:fail('ALREADY_FETCHED','Exact remote branch is already tracked.',409)
                return root,{**base,'ref':ref,'tracking_ref':track,'old_oid':prior,'new_oid':remote}
        raise AssertionError(kind)
    def plan(self,pid,version,kind,params):
        with translated():
            root,e=self.evidence(pid,version,kind,params)
            payload={'id':uuid.uuid4().hex,'kind':kind,'project_id':pid,'expected_version':version,'evidence':e,'expires_at':time.time()+TTL,'source':'remote',**params,
                     'effects':{'working_files_written':False,'index_changed':False,'remote_mutation':kind!='fetch_remote_revision','automatic_integration':False}}
            d=digest(payload)
            with self.a.db(write=True) as db:
                self.a.project(db,pid,version);binding,policy=self.config(db,pid)
                if binding!=e['binding'] or digest(policy)!=e['policy_digest']:fail('STALE_PLAN','Remote binding or security policy changed.',412)
                db.execute('INSERT INTO revision_plans VALUES(?,?,?,?)',(payload['id'],pid,d,canonical(payload)))
            return {**payload,'digest':d}
    def marker(self,op): return self.s.state_root/'remote-receipts'/op
    def prepare(self,op,plan,receipt):
        with self.a.db(write=True) as db:
            self.a.project(db,plan['project_id'],plan['expected_version'])
            if self.a.get_op(db,op)['state']!='running':fail('OPERATION_CANCELLED','Operation cancelled.',409)
            binding,policy=self.config(db,plan['project_id'])
            if binding!=plan['evidence']['binding'] or digest(policy)!=plan['evidence']['policy_digest']:fail('STALE_PLAN','Remote binding or policy changed.',412)
            self.a.change(db,op,'prepared',receipt=receipt)
    def gated(self,op,plan,argv,env):
        marker=self.marker(op);marker.parent.mkdir(parents=True,exist_ok=True)
        proc=subprocess.Popen([sys.executable,'-c',GATE,str(marker),*argv],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env,shell=False)
        released=False
        try:
            with self.a.db(write=True) as db:
                self.a.project(db,plan['project_id'],plan['expected_version']);v=self.a.get_op(db,op);v['remote_child_pid']=proc.pid
                db.execute('UPDATE revision_operations SET payload=? WHERE id=?',(canonical(v),op))
            target=plan['evidence']['target']
            if 'fixture_repository_id' in target:
                from .live_fixture import active
                # Child PID is committed before release. Serialize the release
                # byte against revocation in a second registry transaction.
                with self.a.db(write=True) as db:
                    active(self.s,db,plan['project_id'],target)
                    released=True;proc.stdin.write(b'1');proc.stdin.flush();proc.stdin.close();proc.stdin=None
            released=True
            try:proc.communicate(None if 'fixture_repository_id' in target else b'1',timeout=105)
            except subprocess.TimeoutExpired:fail('REMOTE_OUTCOME_UNKNOWN','Remote child may still be active; reconcile after completion.',503)
        finally:
            if not released:proc.communicate(b'',timeout=5)
        exit_status=marker.read_text(encoding='ascii') if marker.is_file() else 'missing'
        with self.a.db(write=True) as db:
            v=self.a.get_op(db,op);v['remote_exit_status']=exit_status;v['remote_marker']='remote-receipts/'+op
            db.execute('UPDATE revision_operations SET payload=? WHERE id=?',(canonical(v),op))
        if exit_status!='0':fail('REMOTE_OUTCOME_UNKNOWN','Remote operation did not report verified completion.',409)
    def execute(self,op,plan,root):
        with translated():
            kind=plan['kind'];expected=plan['evidence'];_,observed=self.evidence(plan['project_id'],plan['expected_version'],kind,plan)
            if observed!=expected:fail('STALE_PLAN','Remote ref, binding, policy or outgoing content changed.',412)
            target=expected['target'];transport=self.transport(target);receipt={'kind':kind,'target':target,'remote_repository_id':expected['remote_repository_id'],'verified':False,'working_files_written':False,'index_changed':False}
            if kind=='provision_gitea_repository':
                self.prepare(op,plan,receipt)
                # A remote HTTP request can have an unknown outcome after crash;
                # reconciliation never automatically repeats it.
                repo=transport.targets.gitea.provision(target['owner'],target['repo'])
                receipt['repository']=repo
            elif kind=='create_gitea_release':
                receipt.update(ref=expected['ref'],new_oid=expected['new_oid'],tag=plan['tag'])
                self.prepare(op,plan,receipt)
                release=transport.targets.gitea.create_release(target['owner'],target['repo'],plan['tag'],plan['revision'],plan['title'],plan['draft'])
                with transport.scratch(root,self.s.state_root) as (scratch,fmt):
                    if transport.remote_ref(scratch,target,expected['ref'])!=expected['new_oid']:fail('REMOTE_UNVERIFIED','Release tag changed during creation.',409)
                receipt['release']=release
            elif kind in ('publish_revision','publish_checkpoint'):
                if expected['security']['status']!='passed':fail('SECURITY_SCAN_BLOCKED','Outgoing history contains blocked content; inspect the plan findings.',409)
                receipt.update(ref=expected['ref'],old_oid=expected['old_oid'],new_oid=expected['new_oid'],outgoing_count=len(expected['outgoing_commits']),policy_digest=expected['policy_digest'])
                with transport.scratch(root,self.s.state_root) as (scratch,fmt):
                    self.prepare(op,plan,receipt)
                    # Scratch has no original repository remote config, hooks,
                    # credential helpers or push refspecs. Exact CAS lease only.
                    self.gated(op,plan,transport.push_args(scratch,expected),transport.env(target))
                    if transport.remote_ref(scratch,target,expected['ref'])!=expected['new_oid']:fail('REMOTE_UNVERIFIED','Remote ref does not match the approved revision.',409)
            else:
                receipt.update(ref=expected['ref'],tracking_ref=expected['tracking_ref'],old_oid=expected['old_oid'],new_oid=expected['new_oid'])
                with transport.scratch(root,self.s.state_root,write_objects=True) as (scratch,fmt):
                    # Read-only network fetch; store Git objects locally without
                    # modifying the user's HEAD/index/worktree or FETCH_HEAD.
                    transport.run(scratch,'fetch','--no-tags','--no-write-fetch-head','--no-auto-maintenance','--no-recurse-submodules',target['url'],expected['ref']+':refs/heads/incoming',target=target,objects=root/'.git/objects',timeout=60)
                    fetched=transport.run(scratch,'rev-parse','refs/heads/incoming',objects=root/'.git/objects')[1].strip().decode()
                    if fetched!=expected['new_oid'] or transport.remote_ref(scratch,target,expected['ref'])!=fetched:fail('STALE_PLAN','Remote moved during fetch; no tracking ref published.',412)
                self.prepare(op,plan,receipt)
                old=expected['old_oid'] or '0'*len(expected['new_oid'])
                self.gated(op,plan,transport.argv(root,('update-ref','--no-deref',expected['tracking_ref'],expected['new_oid'],old)),transport.env())
                if transport.run(root,'rev-parse','--verify',expected['tracking_ref'])[1].strip().decode()!=expected['new_oid']:fail('REMOTE_UNVERIFIED','Tracking ref publication unverified.',409)
            if target['kind']=='gitea' and kind!='provision_gitea_repository':
                remote_identity=transport.targets.gitea.repository(target['owner'],target['repo'])
                if not remote_identity or remote_identity['id']!=expected['remote_repository_id'] or ('fixture_repository_id' in target and remote_identity.get('private') is not True):fail('REMOTE_UNVERIFIED','Gitea repository identity changed during execution.',409)
            with self.a.db(write=True) as db:
                self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True},remote_child_finished=True)
    def reconcile(self,op,confirm):
        if confirm is not True:fail('APPROVAL_REQUIRED','Explicit reconciliation approval required.')
        with translated(),self.a.operation_lock(op),self.a.db(write=True) as db:
            value=self.a.get_op(db,op);plan=self.a.get_plan(db,value['plan_id']);row,root=self.s.record(db,plan['project_id']);root=self.a.project(db,plan['project_id'],row['version'])
            if value['state'] not in ACTIVE:return value
            receipt=value.get('receipt')
            if not receipt:return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_PREPARE')
            child=value.get('remote_child_pid');marker=self.marker(op)
            if child and not value.get('remote_child_finished') and process_may_be_alive(child):fail('OPERATION_ACTIVE','Remote child may still be active.',409)
            if child and not marker.is_file():fail('RECOVERY_BLOCKED','Remote child outcome cannot be proven; no retry.',409)
            expected=plan['evidence'];target=self.target(expected['binding'],write=plan['kind']!='fetch_remote_revision',root=root,pid=plan['project_id'])
            if target!=expected['target']:fail('RECOVERY_BLOCKED','Remote target configuration changed.',409)
            if root in self.s.production_paths and plan['kind']!='fetch_remote_revision':
                from .cutover import production_target
                production_target(self.s,root,target,Targets().gitea.repository(target['owner'],target['repo']) if target['kind']=='gitea' else None)
            transport=self.transport(target);kind=plan['kind']
            if kind in ('provision_gitea_repository','create_gitea_release'):
                # No stable pre-existing identity for create: an observed same
                # name after interruption could be another actor's creation.
                fail('RECOVERY_BLOCKED','Remote resource creation outcome requires operator identity verification; no automatic replay.',409)
            if target['kind']=='gitea':
                r=transport.targets.gitea.repository(target['owner'],target['repo'])
                if not r or r['id']!=receipt['remote_repository_id']:fail('RECOVERY_BLOCKED','Gitea repository identity changed.',409)
            if kind=='fetch_remote_revision':
                rc,raw=transport.run(root,'rev-parse','--verify',expected['tracking_ref'],allow=(0,128));actual=raw.strip().decode() if rc==0 else None
            else:
                with transport.scratch(root,self.s.state_root) as (scratch,fmt):actual=transport.remote_ref(scratch,target,expected['ref'])
            if actual==expected['new_oid']:return self.a.change(db,op,'succeeded',receipt={**receipt,'verified':True,'reconciled':True},code='RECONCILED')
            # Old ref alone does not establish that an in-flight remote request
            # cannot still publish; never infer failed and automatically replay.
            if not child and actual==expected['old_oid']:return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_REMOTE_RELEASE')
            if child and marker.read_bytes()==b'not_released' and actual==expected['old_oid']:return self.a.change(db,op,'failed',code='INTERRUPTED_BEFORE_REMOTE_RELEASE')
            fail('RECOVERY_BLOCKED','Remote ref differs from approved outcome. Inspect remotely; no blind retry or force.',409)
