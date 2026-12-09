"""CM05A backend-only live password replacement on the retained CM04 fixture.
No browser, server reprovisioning, or account deletion/re-enrollment between
credential changes. Existing CM05 evidence is inherited rather than repeated.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import secrets
from unittest.mock import patch

from main_computer import mcel_email_credentials as cred
from tools import mcel_email_cm05_acceptance as cm05
from tools import mcel_email_managed_acceptance as h
from tools import mcel_email_rfc_functional as f
from tools.mcel_email_gofer_functional import observe_delivery, local_observation
from tools.mcel_email_full_functional_acceptance import require, gofer_witness

g,m,d,r=h.g,h.m,h.d,h.r
OWNER='cm05a-headless-acceptance'

class Report(h.Report):
    def __init__(self,root,fixture):
        self.run_id=secrets.token_hex(12)
        self.path=root/'runtime'/'reports'/'mcel_email_cm05a_acceptance'/self.run_id/'report.json'
        self.data={'schema':'mcel.email.cm05a-acceptance.v1','run_id':self.run_id,'fixture':fixture,'status':'RUNNING','checks':{},'mutations':{},'manual_sync':False,'manual_prefetch':False,'scope':'backend-only retained fixture; no UI certification; no reprovisioning','coverage_limits':{'restart-persistence':'NOT_CERTIFIED','local-principal-isolation':'NOT_CERTIFIED','production-mail':'NOT_CERTIFIED','UI':'NOT_CERTIFIED'}}
        self.save()


def evidence(root,run,fixture):
    raw=(root/'runtime'/'reports'/'mcel_email_cm05_acceptance'/run/'report.json').read_bytes();row=json.loads(raw)
    require(row.get('schema')=='mcel.email.cm05-acceptance.v1' and row.get('run_id')==run and row.get('fixture')==fixture and row.get('mailbox_operation_status')=='PASS' and row.get('manual_sync') is False and row.get('manual_prefetch') is False,'CM05A_PRIOR_EVIDENCE_INVALID')
    require(row.get('checks',{}).get('CM05-credential-replacement',{}).get('status')=='BLOCKED' and all(v.get('status')=='PASS' for k,v in row['checks'].items() if k!='CM05-credential-replacement'),'CM05A_PRIOR_CHECKS_INVALID')
    return row,hashlib.sha256(raw).hexdigest()


def enroll(root,j,plan,email,pw,mode):
    payload=r.Target(plan['domain'],plan['host'],imap_port=plan['ports']['imap'],smtp_port=plan['ports'][mode],smtp_mode=mode).enrollment(email,pw)
    payload.update(imap_host=d.connection_host(plan),smtp_host=d.connection_host(plan))
    # Cleanup obligation is recorded before calling the non-idempotent enrollment.
    j.set(enrollment_attempts=[*j.data['enrollment_attempts'],email])
    out=g.operation(root,payload,local_only=True)
    aid=out['account'];require(out['ok'] is True and aid not in j.data['baseline'],'CM05A_ENROLLMENT_UNVERIFIED')
    return aid


def op(root,action,**fields):
    return cred.operation(root,{'action':'rfc-cm05-'+action,**fields},OWNER)


def expect_refused(fn,code):
    try:fn()
    except g.GoferError as exc:require(str(exc)==code,'CM05A_UNEXPECTED_REFUSAL')
    else:require(False,'CM05A_EXPECTED_REFUSAL_MISSING')


def send(root,report,lane,aid,sender,recipient):
    tag=report.run_id;subject='MCEL CM05A '+lane+' '+tag;body='CM05A disposable '+lane+' '+tag
    with report.stage('CM05A-'+lane+'-submit'):
        require(lane not in report.data['mutations'],'CM05A_DUPLICATE_SUBMISSION')
        report.data['mutations'][lane]='ATTEMPTED_NO_AUTO_RETRY';report.save()
        out=g.operation(root,{'action':'send','account_id':aid,'from_email':sender,'to':recipient,'subject':subject,'body':body},local_only=True)
        require(out.get('ok') is True,'CM05A_SEND_REFUSED');report.data['mutations'][lane]='BACKEND_ACKNOWLEDGED';report.save()
    return subject,body


def preservation(c,aid,email,config,seed,other,tag):
    subject,body,match=seed
    require(cred.account_config(c,aid,email)==config,'CM05A_ACCOUNT_CONFIG_CHANGED')
    require(local_observation(c,aid,'inbox',other,email,subject,body,tag)['match']==match,'CM05A_LOCAL_MESSAGE_ID_OR_BODY_CHANGED')


def remaining(root,report,a,j,c,plan,w,a_id,b_id,sender,email,old,new,cfg,seed,seed_tag):
    # Do not re-send the original seed or repeat the external reset.
    subject,body=send(root,report,'after-local',b_id,email,sender)
    observe_delivery(report,'CM05A-local-outgoing',c,a_id,'inbox',email,sender,subject,body,report.run_id,a.timeout)
    subject,body=send(root,report,'after-local-inbound',a_id,sender,email)
    observe_delivery(report,'CM05A-local-incoming',c,b_id,'inbox',sender,email,subject,body,report.run_id,a.timeout)
    with report.stage('CM05A-managed-interruption'):
        # Real remote reset; inject loss of local completion before
        # the Gofer write. This is not a real process restart test.
        with patch.object(cred,'replace',side_effect=g.GoferError('EMAIL_CM05A_TEST_INTERRUPTED')):
            expect_refused(lambda:op(root,'managed-change',server_id=a.fixture,account=b_id,email=email,confirmation=email,password=old),'EMAIL_CM05A_TEST_INTERRUPTED')
        state=op(root,'managed-status',server_id=a.fixture)['pending']
        require(state=={'state':'REMOTE_VERIFIED','account':b_id,'email':email},'CM05A_MANAGED_INTENT_MISSING')
        w.accepted(email,old)
    return finish_managed(root,report,a,j,c,w,a_id,b_id,sender,email,old,new,cfg,seed,seed_tag)


def finish_managed(root,report,a,j,c,w,a_id,b_id,sender,email,old,new,cfg,seed,seed_tag):
    with report.stage('CM05A-managed-recover'):
        require(op(root,'managed-recover',server_id=a.fixture,account=b_id,email=email,confirmation=email)['account']==b_id,'CM05A_ACCOUNT_CHANGED')
        require(op(root,'managed-status',server_id=a.fixture)['pending'] is None,'CM05A_STAGED_SECRET_NOT_CLEARED')
        require(f.eventually(lambda:w.rejected(email,new),a.timeout,'CM05A_REPLACED_PASSWORD_ACCEPTED'),'CM05A_REPLACED_PASSWORD_ACCEPTED')
        preservation(c,b_id,email,cfg,seed,sender,seed_tag)
        # The original remote password and private READY entry are restored.
        remote=m.journal(root,a.fixture)
        require(remote.data['managed_mailboxes'][email]=={'state':'READY','password':old},'CM05A_FIXTURE_RESTORE_UNVERIFIED')
        j.set(cm05a={'run_id':report.run_id,'state':'RESTORED'})
    subject,body=send(root,report,'after-managed',b_id,email,sender)
    observe_delivery(report,'CM05A-managed-outgoing',c,a_id,'inbox',email,sender,subject,body,report.run_id,a.timeout)
    subject,body=send(root,report,'after-managed-inbound',a_id,sender,email)
    observe_delivery(report,'CM05A-managed-incoming',c,b_id,'inbox',sender,email,subject,body,report.run_id,a.timeout)
    with report.stage('CM05A-final-independent-witness'):
        f.independent(w,email,old,report.run_id,subject,'inbox',sender,email,a.timeout)
        preservation(c,b_id,email,cfg,seed,sender,seed_tag)
        require(set(c.sending_accounts())==set(j.data['baseline'])|{a_id,b_id},'CM05A_DUPLICATE_OR_MISSING_ACCOUNT')
    return True


def resume(root,a):
    report=Report(root,a.fixture);j=None;admitted=False
    try:
        with g._auth_lock(h._private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'):
            with report.stage('CM05A-resume-evidence'):
                prior,sha=evidence(root,a.cm05_report,a.fixture);source,_=cm05.load_evidence(root,a.live_report)
                require(cm05.live_evidence(source,a.fixture) and prior.get('inherited_evidence',{}).get('live-update',{}).get('run_id')==a.live_report,'CM05A_LIVE_EVIDENCE_INVALID')
                raw=(root/'runtime'/'reports'/'mcel_email_cm05a_acceptance'/a.resume/'report.json').read_bytes();previous=json.loads(raw)
                done=('CM05A-prior-evidence','CM05A-preflight','CM05A-fixture-trust','CM05A-headless-enrollment','CM05A-seed-submit','CM05A-seed-local','CM05A-invalid-candidate-refused','CM05A-external-password-change')
                require(previous.get('schema')=='mcel.email.cm05a-acceptance.v1' and previous.get('run_id')==a.resume and previous.get('fixture')==a.fixture and previous.get('status')=='INCOMPLETE' and cm05.all_pass(previous,done) and previous.get('mutations')=={'seed':'BACKEND_ACKNOWLEDGED'} and previous.get('checks',{}).get('CM05A-local-replace',{}).get('error','').startswith('EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN') and previous.get('checks',{}).get('CM05A-cleanup',{}).get('error')=='CM05A_CREDENTIAL_RECOVERY_REQUIRED_RETAINED','CM05A_RESUME_REPORT_INVALID')
                require(previous.get('inherited_evidence',{}).get('cm05',{}).get('sha256')==sha,'CM05A_RESUME_PRIOR_HASH_CHANGED')
                report.data['inherited_evidence']={'cm05':{'run_id':a.cm05_report,'sha256':sha,'mailbox_operation_status':'PASS'},'interrupted_cm05a':{'run_id':a.resume,'sha256':hashlib.sha256(raw).hexdigest(),'checks':list(done)}}
                report.data['coverage_limits']['original_pre_external_message_id']='NOT_RECORDED_IN_SOURCE_REPORT'
                report.save()
            with report.stage('CM05A-resume-admission'):
                require(g.local_store_mode(root),'CM05A_GOFER_CUTOVER_REQUIRED');gofer_witness(root)
                _,_,_,net=m.client(root,a.host,a.network)
                j=h.Journal(root,a.fixture);q=j.data;p=q.get('cm05a',{})
                require(p.get('run_id')==a.resume and p.get('state')=='EXTERNAL_RESET_INTENT' and q.get('cleanup_verified') is False and q.get('ca_attempted') is True and q.get('ca_ready') is True and q.get('controller')==a.host and q.get('network')==net and q.get('server_id')==a.fixture,'CM05A_RESUME_JOURNAL_INVALID')
                remote=m.journal(root,a.fixture);plan=h.owned_fixture(j,remote)
                require(remote.data.get('state')=='READY' and remote.data.get('cm03_task',{}).get('state')=='PASS' and not cred.pending(remote) and not remote.data.get('delete_intent') and not remote.data.get('admin_withdraw_intent'),'CM05A_RESUME_REMOTE_INVALID')
                require(source.get('controller')==a.host and source.get('network')==net and source.get('remote_resource')==remote.data.get('resource') and source.get('domain')==plan['domain'] and source.get('remote_service')==plan['marker'] and source.get('connection_endpoint')==plan['target_ip'] and source.get('ports')==h.PORTS,'CM05A_RESUME_RESOURCE_MISMATCH')
                item=d.matching(m.binding(root,remote),remote)
                require(item is not None and item.get('uuid')==remote.data['resource'],'CM05A_RESUME_RESOURCE_UNVERIFIED')
                sender=plan['initial_email'];email=p['email'];b_id=p['account'];old=cred.password(p['original']);new=cred.password(p['candidate'])
                require(email==q['emails'][1] and email!=sender and old!=new and set(q['enrollment_attempts'])=={sender,email} and len(q['enrollment_attempts'])==2 and m.admin(remote).identities()=={sender,email} and remote.data.get('managed_mailboxes',{}).get(email)=={'state':'READY','password':old},'CM05A_RESUME_MAILBOX_BINDING_INVALID')
                _,cname,cert=h.trust_target(root,j)
                require(not h.trust_absent(cname,cert) and g.docker('exec','-u','0',cname,'cat',cert).strip()==plan['fixture_ca'].strip()==q['fixture_ca'].strip(),'CM05A_RESUME_TRUST_INVALID')
                c=f.client(root);rows={k:v['email'] for k,v in c.sending_accounts().items()};base=q['baseline']
                extra={k:v for k,v in rows.items() if k not in base}
                require(all(rows.get(k)==v for k,v in base.items()) and len(extra)==2 and extra.get(b_id)==email and set(extra.values())=={sender,email},'CM05A_RESUME_ACCOUNT_BINDING_INVALID')
                a_id=next(k for k,v in extra.items() if v==sender)
                require(h.gofer_identity(root)==q['gofer_identity'],'CM05A_RESUME_GOFER_CHANGED')
                w=f.Witness(d.connection_host(plan),d.connection_host(plan),plan['ports']['imap'],{'tls':plan['ports']['tls'],'starttls':plan['ports']['starttls']},d.tls_context(plan))
                cfg=cred.managed_binding(c,remote,b_id,email)
                w.accepted(sender,remote.data['password']);w.accepted(email,new)
                require(f.eventually(lambda:w.rejected(email,old),a.timeout,'CM05A_OLD_REMOTE_PASSWORD_ACCEPTED'),'CM05A_OLD_REMOTE_PASSWORD_ACCEPTED')
            with report.stage('CM05A-resume-saved-credentials'):
                with cred.authority(root) as native:
                    require(cred.account_config(native,b_id,email)==cfg,'CM05A_RESUME_CONFIGURATION_CHANGED')
                    for route,form in (('/test-changes',cred.candidate(cfg,new)),('/test-changes',cfg),('/test?wizard=check',{})):
                        native.page('/settings/accounts');code,headers,_=native.call('/api/accounts/'+b_id+route,'POST',form=form,timeout=135)
                        require(code==200 and headers.get('X-Gofer-Connection-Test')=='ok','CM05A_RESUME_AUTHENTICATION_UNVERIFIED')
                subject='MCEL CM05A seed '+a.resume;body='CM05A disposable seed '+a.resume
                match=local_observation(c,b_id,'inbox',sender,email,subject,body,a.resume)['match']
                require(bool(match),'CM05A_RESUME_ORIGINAL_MESSAGE_MISSING');seed=(subject,body,match)
                report.data['resumed_from']=a.resume;report.save()
                j.set(cm05a={**p,'state':'RESUME_RUNNING','resume_run_id':report.run_id});admitted=True
            try:
                remaining(root,report,a,j,c,plan,w,a_id,b_id,sender,email,old,new,cfg,seed,a.resume)
            finally:
                if admitted and j.data.get('cm05a',{}).get('state')=='RESTORED':h.cleanup(root,j,report)
                elif admitted:report.check('CM05A-cleanup','BLOCKED',error='CM05A_CREDENTIAL_RECOVERY_REQUIRED_RETAINED')
    except BaseException as exc:report.check('CM05A-campaign','FAIL',error=h.error(exc))
    if report.data['checks'] and all(x['status']=='PASS' for x in report.data['checks'].values()):
        report.data['coverage_limits']['credential-replacement']='PASS_RECOVERED_EXTERNAL_AND_TESTED_MANAGED_BACKEND';report.save()
    return report.finish()



MANAGED_RESUME_CHECKS=('CM05A-resume-evidence','CM05A-resume-admission','CM05A-resume-saved-credentials','CM05A-after-local-submit','CM05A-local-outgoing','CM05A-after-local-inbound-submit','CM05A-local-incoming','CM05A-managed-interruption')
EXTERNAL_RESUME_CHECKS=('CM05A-prior-evidence','CM05A-preflight','CM05A-fixture-trust','CM05A-headless-enrollment','CM05A-seed-submit','CM05A-seed-local','CM05A-invalid-candidate-refused','CM05A-external-password-change')


def managed_resume_evidence(root,a,previous,sha):
    checks=previous.get('checks',{}); inherited=previous.get('inherited_evidence',{})
    require(previous.get('schema')=='mcel.email.cm05a-acceptance.v1' and previous.get('run_id')==a.resume and previous.get('fixture')==a.fixture and previous.get('status')=='INCOMPLETE' and previous.get('manual_sync') is False and previous.get('manual_prefetch') is False and cm05.all_pass(previous,MANAGED_RESUME_CHECKS) and previous.get('mutations')=={'after-local':'BACKEND_ACKNOWLEDGED','after-local-inbound':'BACKEND_ACKNOWLEDGED'} and checks.get('CM05A-managed-recover',{}).get('status')=='FAIL' and checks.get('CM05A-managed-recover',{}).get('error')=='EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN_WRITE_ACK' and checks.get('CM05A-cleanup',{}).get('error')=='CM05A_CREDENTIAL_RECOVERY_REQUIRED_RETAINED','CM05A_MANAGED_RESUME_REPORT_INVALID')
    require(inherited.get('cm05',{}).get('run_id')==a.cm05_report and inherited.get('cm05',{}).get('sha256')==sha,'CM05A_RESUME_PRIOR_HASH_CHANGED')
    chain=inherited.get('interrupted_cm05a',{});original_id=chain.get('run_id','')
    require(isinstance(original_id,str) and h.RUN.fullmatch(original_id) and previous.get('resumed_from')==original_id and original_id!=a.resume,'CM05A_MANAGED_RESUME_CHAIN_INVALID')
    raw=(root/'runtime'/'reports'/'mcel_email_cm05a_acceptance'/original_id/'report.json').read_bytes();original=json.loads(raw)
    require(hashlib.sha256(raw).hexdigest()==chain.get('sha256') and chain.get('checks')==list(EXTERNAL_RESUME_CHECKS) and original.get('schema')=='mcel.email.cm05a-acceptance.v1' and original.get('run_id')==original_id and original.get('fixture')==a.fixture and original.get('status')=='INCOMPLETE' and cm05.all_pass(original,EXTERNAL_RESUME_CHECKS) and original.get('mutations')=={'seed':'BACKEND_ACKNOWLEDGED'} and original.get('checks',{}).get('CM05A-local-replace',{}).get('error','').startswith('EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN') and original.get('checks',{}).get('CM05A-cleanup',{}).get('error')=='CM05A_CREDENTIAL_RECOVERY_REQUIRED_RETAINED' and original.get('inherited_evidence',{}).get('cm05',{}).get('sha256')==sha,'CM05A_MANAGED_RESUME_CHAIN_INVALID')
    return original_id,original_id,chain


def resume_managed(root,a):
    report=Report(root,a.fixture);j=None;admitted=False
    try:
        with g._auth_lock(h._private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'):
            with report.stage('CM05A-resume-evidence'):
                prior,sha=evidence(root,a.cm05_report,a.fixture);source,_=cm05.load_evidence(root,a.live_report)
                require(cm05.live_evidence(source,a.fixture) and prior.get('inherited_evidence',{}).get('live-update',{}).get('run_id')==a.live_report,'CM05A_LIVE_EVIDENCE_INVALID')
                raw=(root/'runtime'/'reports'/'mcel_email_cm05a_acceptance'/a.resume/'report.json').read_bytes();previous=json.loads(raw)
                original_id,seed_tag,chain=managed_resume_evidence(root,a,previous,sha)
                report.data['inherited_evidence']={'cm05':{'run_id':a.cm05_report,'sha256':sha,'mailbox_operation_status':'PASS'},'interrupted_cm05a':chain,'managed_interruption':{'run_id':a.resume,'sha256':hashlib.sha256(raw).hexdigest(),'checks':list(MANAGED_RESUME_CHECKS)}}
                report.data['coverage_limits']['original_pre_external_message_id']='NOT_RECORDED_IN_SOURCE_REPORT'
                report.data['coverage_limits']['original_pre_managed_message_id']='NOT_RECORDED_IN_SOURCE_REPORT'
                report.save()
            with report.stage('CM05A-resume-admission'):
                require(g.local_store_mode(root),'CM05A_GOFER_CUTOVER_REQUIRED');gofer_witness(root)
                _,_,_,net=m.client(root,a.host,a.network)
                j=h.Journal(root,a.fixture);q=j.data;p=q.get('cm05a',{})
                require(p.get('run_id')==original_id and p.get('state')=='RESUME_RUNNING' and p.get('resume_run_id')==a.resume and q.get('cleanup_verified') is False and q.get('ca_attempted') is True and q.get('ca_ready') is True and q.get('controller')==a.host and q.get('network')==net and q.get('server_id')==a.fixture,'CM05A_RESUME_JOURNAL_INVALID')
                remote=m.journal(root,a.fixture);plan=h.owned_fixture(j,remote)
                require(remote.data.get('state')=='READY' and remote.data.get('cm03_task',{}).get('state')=='PASS' and bool(cred.pending(remote)) and not remote.data.get('delete_intent') and not remote.data.get('admin_withdraw_intent'),'CM05A_RESUME_REMOTE_INVALID')
                require(source.get('controller')==a.host and source.get('network')==net and source.get('remote_resource')==remote.data.get('resource') and source.get('domain')==plan['domain'] and source.get('remote_service')==plan['marker'] and source.get('connection_endpoint')==plan['target_ip'] and source.get('ports')==h.PORTS,'CM05A_RESUME_RESOURCE_MISMATCH')
                item=d.matching(m.binding(root,remote),remote)
                require(item is not None and item.get('uuid')==remote.data['resource'],'CM05A_RESUME_RESOURCE_UNVERIFIED')
                sender=plan['initial_email'];email=p['email'];b_id=p['account'];old=cred.password(p['original']);new=cred.password(p['candidate'])
                require(email==q['emails'][1] and email!=sender and old!=new and set(q['enrollment_attempts'])=={sender,email} and len(q['enrollment_attempts'])==2 and m.admin(remote).identities()=={sender,email} and remote.data.get('managed_mailboxes',{}).get(email)=={'state':'READY','password':old},'CM05A_RESUME_MAILBOX_BINDING_INVALID')
                _,cname,cert=h.trust_target(root,j)
                require(not h.trust_absent(cname,cert) and g.docker('exec','-u','0',cname,'cat',cert).strip()==plan['fixture_ca'].strip()==q['fixture_ca'].strip(),'CM05A_RESUME_TRUST_INVALID')
                c=f.client(root);rows={k:v['email'] for k,v in c.sending_accounts().items()};base=q['baseline']
                extra={k:v for k,v in rows.items() if k not in base}
                require(all(rows.get(k)==v for k,v in base.items()) and len(extra)==2 and extra.get(b_id)==email and set(extra.values())=={sender,email},'CM05A_RESUME_ACCOUNT_BINDING_INVALID')
                a_id=next(k for k,v in extra.items() if v==sender)
                require(h.gofer_identity(root)==q['gofer_identity'],'CM05A_RESUME_GOFER_CHANGED')
                w=f.Witness(d.connection_host(plan),d.connection_host(plan),plan['ports']['imap'],{'tls':plan['ports']['tls'],'starttls':plan['ports']['starttls']},d.tls_context(plan))
                cfg=cred.managed_binding(c,remote,b_id,email)
                rec=cred.pending(remote)
                require(rec=={'owner':OWNER,'email':email,'account':b_id,'fields':cfg,'password':old,'state':'REMOTE_VERIFIED'},'CM05A_MANAGED_RESUME_INTENT_INVALID')
                w.accepted(sender,remote.data['password']);w.accepted(email,old)
                require(f.eventually(lambda:w.rejected(email,new),a.timeout,'CM05A_REPLACED_PASSWORD_ACCEPTED'),'CM05A_REPLACED_PASSWORD_ACCEPTED')
            with report.stage('CM05A-managed-resume-originals'):
                subject='MCEL CM05A seed '+seed_tag;body='CM05A disposable seed '+seed_tag
                match=local_observation(c,b_id,'inbox',sender,email,subject,body,seed_tag)['match']
                require(bool(match),'CM05A_RESUME_ORIGINAL_MESSAGE_MISSING');seed=(subject,body,match)
                # Preserve and compare the message received after the local
                # replacement as well as the original seed across this retry.
                insub='MCEL CM05A after-local-inbound '+a.resume
                inbody='CM05A disposable after-local-inbound '+a.resume
                inmatch=local_observation(c,b_id,'inbox',sender,email,insub,inbody,a.resume)['match']
                require(bool(inmatch),'CM05A_RESUME_INBOUND_MESSAGE_MISSING')
                inbound=(insub,inbody,inmatch)
                report.data['resumed_from']=a.resume;report.save();admitted=True
            try:
                # The original password is already restored remotely. Only
                # repeat the password-only LOCAL edit, through managed-recover.
                # This validates the corrected native acknowledgment and never
                # calls remote reset, enrollment, or the prior send stages.
                finish_managed(root,report,a,j,c,w,a_id,b_id,sender,email,old,new,cfg,seed,seed_tag)
                with report.stage('CM05A-managed-resume-preserved-inbound'):
                    preservation(c,b_id,email,cfg,inbound,sender,a.resume)
            finally:
                if admitted and j.data.get('cm05a',{}).get('state')=='RESTORED':h.cleanup(root,j,report)
                elif admitted:report.check('CM05A-cleanup','BLOCKED',error='CM05A_CREDENTIAL_RECOVERY_REQUIRED_RETAINED')
    except BaseException as exc:report.check('CM05A-campaign','FAIL',error=h.error(exc))
    if report.data['checks'] and all(x['status']=='PASS' for x in report.data['checks'].values()):
        report.data['coverage_limits']['credential-replacement']='PASS_RECOVERED_EXTERNAL_AND_TESTED_MANAGED_BACKEND';report.save()
    return report.finish()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',required=True);parser.add_argument('--network');parser.add_argument('--fixture',required=True)
    parser.add_argument('--live-report',required=True);parser.add_argument('--cm05-report',required=True);parser.add_argument('--resume',help='Exact interrupted CM05A report ID; no external reset replay');parser.add_argument('--resume-managed',action='store_true',help='Continue a managed recovery interruption; requires --resume')
    parser.add_argument('--timeout',type=int,default=300);parser.add_argument('--authorize-disposable-writes',action='store_true');parser.add_argument('--authorize-gofer-restart',action='store_true')
    a=parser.parse_args(argv)
    if not a.authorize_disposable_writes or not a.authorize_gofer_restart:parser.error('both authorization flags required (temporary fixture CA only)')
    if not all(h.RUN.fullmatch(x) for x in (a.fixture,a.live_report,a.cm05_report)) or not 60<=a.timeout<=1800:parser.error('invalid report ID or timeout')
    root=Path.cwd().resolve()
    if a.resume_managed and not a.resume:parser.error('--resume-managed requires --resume')
    if a.resume:
        if not h.RUN.fullmatch(a.resume):parser.error('invalid resume report ID')
        return resume_managed(root,a) if a.resume_managed else resume(root,a)
    report=Report(root,a.fixture);j=None;admitted=False;restored=True
    try:
        with g._auth_lock(h._private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'):
            with report.stage('CM05A-prior-evidence'):
                prior,sha=evidence(root,a.cm05_report,a.fixture);source,_=cm05.load_evidence(root,a.live_report)
                require(cm05.live_evidence(source,a.fixture) and prior.get('inherited_evidence',{}).get('live-update',{}).get('run_id')==a.live_report,'CM05A_LIVE_EVIDENCE_INVALID')
                report.data['inherited_evidence']={'cm05':{'run_id':a.cm05_report,'sha256':sha,'mailbox_operation_status':'PASS'}};report.save()
            with report.stage('CM05A-preflight'):
                require(g.local_store_mode(root),'CM05A_GOFER_CUTOVER_REQUIRED');gofer_witness(root)
                _,_,_,net=m.client(root,a.host,a.network)
                c=f.client(root);base={k:v['email'] for k,v in c.sending_accounts().items()}
                j=h.Journal(root,a.fixture);remote,pws=cm05.admit(root,j,source,a.host,net,base)
                require(not cred.pending(remote),'CM05A_MANAGED_RECOVERY_PENDING')
                plan=remote.data['plan'];sender=plan['initial_email'];email=next(x for x in pws if x!=sender);old=pws[email]
                j.set(cleanup_verified=False,enrollment_attempts=[],cm05a={'run_id':report.run_id,'state':'ENROLLING'});admitted=True
            try:
                with report.stage('CM05A-fixture-trust'):h.install_trust(root,j,remote)
                with report.stage('CM05A-headless-enrollment'):
                    a_id=enroll(root,j,plan,sender,pws[sender],'tls');b_id=enroll(root,j,plan,email,old,'starttls')
                    c=f.client(root);cfg=cred.account_config(c,b_id,email)
                    w=f.Witness(d.connection_host(plan),d.connection_host(plan),plan['ports']['imap'],{'tls':plan['ports']['tls'],'starttls':plan['ports']['starttls']},d.tls_context(plan))
                    w.accepted(email,old)
                subject,body=send(root,report,'seed',a_id,sender,email)
                match=observe_delivery(report,'CM05A-seed-local',c,b_id,'inbox',sender,email,subject,body,report.run_id,a.timeout)
                seed=(subject,body,match)
                with report.stage('CM05A-invalid-candidate-refused'):
                    expect_refused(lambda:op(root,'replace',account=b_id,email=email,password=r.new_password()),'EMAIL_CM05A_CANDIDATE_AUTHENTICATION_REFUSED')
                    preservation(c,b_id,email,cfg,seed,sender,report.run_id)
                    # Recheck the saved old credential through the native test.
                    c.page('/settings/accounts');code,headers,_=c.call('/api/accounts/'+b_id+'/test?wizard=check','POST',form={},timeout=135)
                    require(code==200 and headers.get('X-Gofer-Connection-Test')=='ok','CM05A_OLD_CREDENTIAL_DAMAGED')
                new=r.new_password()
                with report.stage('CM05A-external-password-change'):
                    # Simulate the provider changing its password outside MCEL.
                    # Record both candidates privately before touching the mailbox.
                    j.set(cm05a={'run_id':report.run_id,'state':'EXTERNAL_RESET_INTENT','account':b_id,'email':email,'original':old,'candidate':new});restored=False
                    with cred.authority(root):m.admin(m.journal(root,a.fixture)).reset(email,new)
                    f.eventually(lambda:w.rejected(email,old),a.timeout,'CM05A_OLD_REMOTE_PASSWORD_ACCEPTED')
                    f.eventually(lambda:d.login(plan,email,new),a.timeout,'CM05A_NEW_REMOTE_PASSWORD_UNVERIFIED')
                with report.stage('CM05A-local-replace'):
                    require(op(root,'replace',account=b_id,email=email,password=new)['account']==b_id,'CM05A_ACCOUNT_CHANGED')
                    preservation(c,b_id,email,cfg,seed,sender,report.run_id)
                restored=remaining(root,report,a,j,c,plan,w,a_id,b_id,sender,email,old,new,cfg,seed,report.run_id)
            finally:
                if admitted and (restored or j.data.get('cm05a',{}).get('state')=='RESTORED'):
                    h.cleanup(root,j,report)
                elif admitted:
                    # Keep the account and temporary trust until recovery can
                    # reconcile the actual remote state. Never destroy evidence.
                    report.check('CM05A-cleanup','BLOCKED',error='CM05A_CREDENTIAL_RECOVERY_REQUIRED_RETAINED')
    except BaseException as exc:report.check('CM05A-campaign','FAIL',error=h.error(exc))
    if all(x['status']=='PASS' for x in report.data['checks'].values()):report.data['coverage_limits']['credential-replacement']='PASS_TESTED_FIXTURE_BACKEND';report.save()
    return report.finish()

if __name__=='__main__':raise SystemExit(main())
