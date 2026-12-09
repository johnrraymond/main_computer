"""Typed group API inside existing admitted singular revision namespace."""
from __future__ import annotations
import json
import os
import time
from pathlib import Path
from main_computer.revision_group_store import GroupStore, GroupError, fields, valid_id, OID, fail
from main_computer.revision_group_runner import GroupRunner
from .group_adapter import RevisionGroupBackend
from .service import RevisionError


def dispatch_groups(service,method,parts,query,body):
    if not parts or parts[0] not in ('revision-groups','group-capabilities','group-scheduler'):return None
    from main_computer.viewport_routes_revision_service import query_fields, integer
    try:
        if parts==['group-capabilities'] and method=='GET':
            query_fields(query)
            return 200,{'ok':True,'version':'0.6.0','tranche':'REVCTRL-02E','commit_modes':['manual','on_save','debounced','interval'],'publication_modes':['manual','after_commit'],'scheduler_opt_in':True,'live_source_writes':False,'production_remote_writes':bool(service.production_paths),'production_target_requires_pinned_private_gitea':True,'native_onlyoffice_history':False}
        if parts==['group-scheduler'] and method=='GET':
            query_fields(query)
            configured=os.environ.get('MAIN_COMPUTER_REVISION_GROUPS_ENABLED')=='1'
            paths=[Path(service.state_root)/'group-scheduler-status.json']
            if service.main_root is not None:
                paths.append(Path(service.main_root)/'runtime/reports/revision-control/REVCTRL-02E-scheduler.json')
            from .group_runtime import read_scheduler_status
            records=read_scheduler_status(paths)
            current=[v for v in records if v.get('pid')==os.getpid()]
            if not configured:status={'state':'disabled','pid':os.getpid()}
            elif current:
                status=max(current,key=lambda v:v['updated_at'])
                if status.get('state') in ('running','starting') and time.time()-status['updated_at']>180:status={**status,'state':'stale','code':'GROUP_STATUS_EXPIRED'}
            elif records:
                last=max(records,key=lambda v:v['updated_at'])
                status={'state':'stale','code':'GROUP_STATUS_PROCESS_MISMATCH','expected_pid':os.getpid(),'observed_pid':last.get('pid'),'previous_state':last.get('state'),'report':str(paths[-1])}
            else:status={'state':'not_observed','pid':os.getpid(),'code':'GROUP_START_NOT_OBSERVED','report':str(paths[-1])}
            return 200,{'ok':True,'configured':configured,'status':status}
        store=GroupStore(service.state_root);backend=RevisionGroupBackend(service)
        if parts==['revision-groups']:
            query_fields(query)
            if method=='GET':return 200,{'ok':True,'groups':store.list()}
            if method=='POST':
                b=fields(body,('project_id','expected_version','name','members'))
                return 201,{'ok':True,'group':store.create(b['project_id'],b['expected_version'],b['name'],b['members'],validate=backend.validate_new)}
        if len(parts)<2:fail('INVALID_GROUP_ROUTE','Unsupported revision group route.',404)
        gid=valid_id(parts[1]);detail=store.details(gid);g=detail['group']
        if len(parts)==2 and method=='GET':query_fields(query);return 200,{'ok':True,**detail}
        if len(parts)==3:
            kind=parts[2]
            if method=='GET' and kind=='jobs':
                q=query_fields(query,('limit',));return 200,{'ok':True,'jobs':store.jobs(gid,integer(q.get('limit','50'),1,100))}
            if method=='GET' and kind in ('history','content','restore-preview'):
                allowed=('member_id','limit') if kind=='history' else ('member_id','revision','offset')
                q=query_fields(query,allowed);mid=valid_id(q.get('member_id'));m=next((m for m in g['members'] if m['id']==mid),None)
                if m is None:fail('GROUP_MEMBER_NOT_FOUND','Member not found in this group.',404)
                revisions=store.completed_revisions(gid)
                if kind=='history':
                    limit=integer(q.get('limit','50'),1,100)
                    rows=[]
                    for j in revisions:
                        snap=next((s for s in j['snapshots'] if s['member_id']==mid),None)
                        if snap:rows.append({'revision':j['commit_revision'],'job_id':j['id'],'at':j.get('committed_at',j['updated_at']),'sha256':snap['sha256'],'size':snap['size']})
                        if len(rows)>=limit:break
                    return 200,{'ok':True,'history':rows}
                revision=q.get('revision')
                if not isinstance(revision,str) or not OID.fullmatch(revision) or revision not in {j['commit_revision'] for j in revisions}:fail('GROUP_REVISION_NOT_FOUND','Revision not recorded by this group.',404)
                value=backend.member_content(g,m,revision,integer(q.get('offset','0'),0,16*1024*1024))
                if kind=='restore-preview':
                    value['restore_contract']='candidate_document_expected_token' if m['kind']=='document' else 'onlyoffice_upload_new_copy'
                    value['requires_editor_authorization']=True;value['overwrites_live_source']=False
                return 200,{'ok':True,**value}
            if method=='POST':
                query_fields(query)
                if kind=='policy':
                    b=fields(body,('expected_version','policy'));return 200,{'ok':True,'group':store.update_policy(gid,b['expected_version'],b['policy'],validate=backend.validate_policy)}
                if kind=='pause':
                    b=fields(body,('expected_version','paused'));return 200,{'ok':True,'group':store.pause(gid,b['expected_version'],b['paused'])}
                if kind=='rename':
                    b=fields(body,('expected_version','name'));return 200,{'ok':True,'group':store.rename(gid,b['expected_version'],b['name'])}
                if kind=='members':
                    b=fields(body,('expected_version','members'));return 200,{'ok':True,'group':store.add_members(gid,b['expected_version'],b['members'],validate=backend.validate_add)}
                if kind=='archive':
                    b=fields(body,('expected_version','confirm'))
                    if b['confirm'] is not True:fail('APPROVAL_REQUIRED','Explicit archival confirmation required.')
                    return 200,{'ok':True,'group':store.archive(gid,b['expected_version'])}
                if kind=='checkpoint':
                    b=fields(body,('expected_version','confirm'))
                    if b['confirm'] is not True:fail('APPROVAL_REQUIRED','Explicit checkpoint approval required.')
                    j=store.enqueue(gid,manual=True,version=b['expected_version']);return (202 if j else 200),{'ok':True,'job':j,'disposition':'queued' if j else 'nothing_queued'}
        if len(parts)==5 and parts[2]=='jobs' and method=='POST' and parts[4] in ('retry','finish-local-only'):
            query_fields(query);jid=valid_id(parts[3]);b=fields(body,('expected_version','confirm'))
            if b['confirm'] is not True:fail('APPROVAL_REQUIRED','Explicit recovery approval required.')
            runner=GroupRunner(store,backend);j=(runner.retry if parts[4]=='retry' else runner.finish_local_only)(gid,jid,b['expected_version']);return 200,{'ok':True,'job':j}
        fail('INVALID_GROUP_ROUTE','Unsupported revision group route.',404)
    except GroupError as exc:raise RevisionError(exc.code,str(exc),exc.status) from None
