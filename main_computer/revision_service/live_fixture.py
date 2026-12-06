"""REVCTRL-04E: bounded one-use acceptance grants, never global remote grants.

The admitted development operator can provision only a new private Gitea
repository for a fresh, empty, isolated acceptance project. No caller-selected
URL, remote identity, credential or arbitrary target. Journal the reservation
before contacting Gitea; ambiguous creation is not retried or deleted.
"""
from __future__ import annotations
import re
import time
from pathlib import Path
from main_computer.revision_remote import Gitea, Targets
from .service import fail
from .selected import SelectedRevisions, ACTIVE

PREFIX='revctrl-auto-'
RUN=re.compile(r'revctrl-fixture-[0-9a-f]{12}\Z')
ALIAS=re.compile(r'revctrl-auto-[0-9a-f]{12}\Z')
LEASE_SECONDS=900


def schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS revision_live_fixtures (
      pid TEXT PRIMARY KEY, root TEXT NOT NULL, alias TEXT UNIQUE NOT NULL,
      repo TEXT UNIQUE NOT NULL, repository_id INTEGER, account_id INTEGER,
      base TEXT, state TEXT NOT NULL, expires REAL NOT NULL)''')


def row_for(db,pid):
    schema(db)
    return db.execute('SELECT * FROM revision_live_fixtures WHERE pid=?',(pid,)).fetchone()


def check_development(service):
    main=service.main_root
    if main is None or any(p.casefold()=='.main-computer-tools' for p in main.parts) or any((main/p).exists() for p in ('main-computer-install.json','runtime/main-computer-install.json')):
        fail('LIVE_FIXTURE_SCOPE_DENIED','Fixture provisioning is limited to the development checkout.',403)
    if not service.write_roots:fail('LIVE_FIXTURE_SCOPE_DENIED','Configure an existing isolated acceptance root.',403)


def check_root(service,row,root):
    check_development(service);main=service.main_root
    if (any(p.casefold()=='.main-computer-tools' for p in root.parts)
        or root==main or root in main.parents or main in root.parents
        or root in service.production_paths or root.parent not in service.write_roots
        or not RUN.fullmatch(root.name) or row['name']!=root.name
        or root.is_symlink() or getattr(root.lstat(),'st_file_attributes',0)&0x400):
        fail('LIVE_FIXTURE_SCOPE_DENIED','Expected a dedicated acceptance repository directly under an approved isolated write root, outside the development installation.',403)


def reserve(service,pid,version):
    a=SelectedRevisions(service)
    targets=Targets()
    with a.db(write=True) as db:
        row,_=service.record(db,pid);root=a.project(db,pid,version);check_root(service,row,root)
        if time.time()-row['created_at']>LEASE_SECONDS:
            fail('LIVE_FIXTURE_SCOPE_DENIED','Acceptance project must be newly registered.',403)
        if row_for(db,pid):fail('LIVE_FIXTURE_ALREADY_RESERVED','Fixture creation is not replayed; use a fresh acceptance run.',409)
        from .remote_ops import RemoteOperations
        binding,_=RemoteOperations(a).config(db,pid)
        if binding or db.execute('SELECT 1 FROM revision_plans WHERE pid=?',(pid,)).fetchone():fail('LIVE_FIXTURE_NOT_FRESH','Existing binding or operation history refused.',409)
        state=a.check_repo(root)
        if state['head_state']!='unborn' or a.git(root,'for-each-ref') or any(p.name!='.git' for p in root.iterdir()) or a.git(root,'ls-files','-z'):
            fail('LIVE_FIXTURE_NOT_FRESH','Acceptance repository must be empty, including all refs and staged files.',409)
        if state['branch']!='main':fail('LIVE_FIXTURE_NOT_FRESH','Acceptance branch must be main.',409)
        alias=PREFIX+root.name.rsplit('-',1)[-1];repo=root.name
        if alias in targets.targets or any(isinstance(v,dict) and v.get('kind')=='gitea' and str(v.get('owner','')).casefold()=='local' and str(v.get('repo','')).casefold()==repo.casefold() for v in targets.targets.values()):
            fail('LIVE_FIXTURE_TARGET_COLLISION','Fixture name conflicts with configured operator target.',409)
        if db.execute("SELECT COUNT(*) FROM revision_live_fixtures WHERE state IN ('reserved','active') AND expires>?",(time.time(),)).fetchone()[0]>=4:
            fail('LIVE_FIXTURE_LIMIT','Too many outstanding live acceptance grants.',409)
        db.execute('INSERT INTO revision_live_fixtures VALUES(?,?,?,?,NULL,NULL,NULL,?,?)',(pid,str(root),alias,repo,'reserved',time.time()+LEASE_SECONDS))
    return root,alias,repo


def provision(service,pid,version):
    root,alias,repo=reserve(service,pid,version)
    # The reservation is durable before any remote effect. If the response is
    # lost, report the reserved name, not an inferred ownership claim.
    gitea=Gitea(incumbent_fixture=True);account=gitea.identity();remote=gitea.provision('local',repo)
    if gitea.identity()!=account:fail('LIVE_FIXTURE_REMOTE_UNVERIFIED','Gitea account changed during provisioning.',409)
    if (type(remote.get('id')) is not int or remote['id']<=0 or remote.get('full_name')!='local/'+repo or remote.get('private') is not True or remote.get('empty') is not True or remote.get('mirror') or remote.get('archived')):
        fail('LIVE_FIXTURE_REMOTE_UNVERIFIED','New private empty fixture could not be proven.',409)
    a=SelectedRevisions(service)
    with a.db(write=True) as db:
        row,_=service.record(db,pid);check_root(service,row,a.project(db,pid,version))
        lease=row_for(db,pid)
        if lease['state']!='reserved' or lease['expires']<=time.time():fail('LIVE_FIXTURE_REVOKED','Fixture reservation no longer active.',409)
        from .remote_ops import RemoteOperations
        binding,_=RemoteOperations(a).config(db,pid)
        if binding:fail('LIVE_FIXTURE_NOT_FRESH','A remote binding appeared during provisioning.',409)
        db.execute("UPDATE revision_live_fixtures SET repository_id=?,account_id=?,base=?,state='active' WHERE pid=?",(remote['id'],account['id'],gitea.base,pid))
        db.execute('INSERT INTO revision_remote_bindings VALUES(?,?,?)',(pid,1,alias))
    return {'binding':{'version':1,'target':alias},'repository':remote,'account':account,'expires_at':lease['expires']}


def active(service,db,pid,target=None):
    lease=row_for(db,pid)
    if not lease or lease['state']!='active' or lease['expires']<=time.time():fail('LIVE_FIXTURE_AUTHORIZATION_EXPIRED','Fixture grant is absent, revoked or expired.',403)
    row,root=service.record(db,pid);check_root(service,row,root)
    if row['locked'] or row['archived'] or str(root)!=lease['root'] or (target is not None and (target['alias']!=lease['alias'] or target['fixture_repository_id']!=lease['repository_id'] or target['fixture_account_id']!=lease['account_id'])):
        fail('LIVE_FIXTURE_SCOPE_DENIED','Fixture grant does not match the exact current project.',403)
    return lease


def resolve(service,pid,alias):
    if not pid or not ALIAS.fullmatch(alias):fail('LIVE_FIXTURE_SCOPE_DENIED','Reserved fixture alias requires exact project scope.',403)
    with service.db() as db:
        lease=active(service,db,pid)
        if lease['alias']!=alias:fail('LIVE_FIXTURE_SCOPE_DENIED','Fixture grant belongs to another project.',403)
    gitea=Gitea(incumbent_fixture=True)
    if gitea.base!=lease['base']:fail('LIVE_FIXTURE_REMOTE_UNVERIFIED','Gitea origin changed.',409)
    info=gitea.repository('local',lease['repo']);account=gitea.identity()
    if (not info or info.get('id')!=lease['repository_id'] or info.get('full_name')!='local/'+lease['repo'] or info.get('private') is not True or info.get('archived') or info.get('mirror') or account['id']!=lease['account_id']):
        fail('LIVE_FIXTURE_REMOTE_UNVERIFIED','Fixture repository or account identity changed.',409)
    return {'alias':alias,'kind':'gitea','owner':'local','repo':lease['repo'],'url':gitea.base+'/local/'+lease['repo']+'.git','fixture_repository_id':lease['repository_id'],'fixture_account_id':lease['account_id']}


def revoke(service,pid):
    a=SelectedRevisions(service)
    with a.db(write=True) as db:
        lease=row_for(db,pid)
        if not lease:return {'state':'not_created','authorization_revoked':True}
        row,root=service.record(db,pid);check_root(service,row,root)
        if str(root)!=lease['root']:fail('LIVE_FIXTURE_SCOPE_DENIED','Fixture path changed.',403)
        db.execute("UPDATE revision_live_fixtures SET state='revoked' WHERE pid=?",(pid,))
        in_flight=bool(db.execute('SELECT 1 FROM revision_operations WHERE pid=? AND state IN (?,?,?,?)',(pid,*ACTIVE)).fetchone())
        return {'state':'revoked','authorization_revoked':True,'alias':lease['alias'],'repository':'local/'+lease['repo'],'repository_id':lease['repository_id'],'expires_at':lease['expires'],'active_operation_present':in_flight,'remote_disposition':'retained_for_evidence' if lease['repository_id'] else 'creation_unverified_or_not_attempted'}


def dispatch_fixture(service,method,parts,query,body):
    from main_computer.viewport_routes_revision_service import ID,fields,query_fields
    if parts==['live-fixture-capabilities']:
        query_fields(query)
        if method!='GET':fail('METHOD_NOT_ALLOWED','Fixture capability observation is read only.',405)
        check_development(service)
        gitea=Gitea(incumbent_fixture=True);account=gitea.identity()
        return 200,{'ok':True,'account':account,'credential_source':gitea.credential_source(),'lease_seconds':LEASE_SECONDS,'grant_mode':'exact-project-private-initial-main','global_configuration_changed':False}
    if len(parts) not in (3,4) or parts[0]!='repositories' or not ID.fullmatch(parts[1]) or parts[2]!='live-fixture':return None
    query_fields(query)
    if method!='POST':fail('METHOD_NOT_ALLOWED','Explicit POST fixture approval required.',405)
    if len(parts)==3:
        b=fields(body,('expected_version','confirm'))
        if b['confirm'] is not True:fail('APPROVAL_REQUIRED','Explicit fixture creation approval required.',403)
        return 201,{'ok':True,**provision(service,parts[1],b['expected_version'])}
    if parts[3]!='revoke':fail('INVALID_FIXTURE_ROUTE','Unknown fixture action.',404)
    b=fields(body,('confirm',))
    if b['confirm'] is not True:fail('APPROVAL_REQUIRED','Explicit fixture revocation approval required.',403)
    return 200,{'ok':True,**revoke(service,parts[1])}
