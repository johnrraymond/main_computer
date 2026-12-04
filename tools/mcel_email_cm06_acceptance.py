"""CM06 live failure campaign on the retained, disposable managed RFC fixture.
No global backend termination, no incumbent mail mutation, no manual sync.
The child runs production managed operations and dies abruptly at a bounded
checkpoint. The optional endpoint outage stops ONLY the owned remote service.
"""
from __future__ import annotations
import argparse
from email.message import EmailMessage
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from unittest.mock import patch

from main_computer import mcel_email_credentials as cred
from tools import mcel_email_cm05a_acceptance as a1
from tools import mcel_email_cm05b_acceptance as b
from tools import mcel_email_managed_acceptance as h
from tools import mcel_email_rfc_functional as f
from tools.mcel_email_gofer_functional import observe_delivery
from tools.mcel_email_full_functional_acceptance import require, gofer_witness, message_matches

g,m,d,r=h.g,h.m,h.d,h.r
OWNER='cm06-disposable-acceptance'
FINAL=('CM05B-backend-evidence','CM05B-fixture-admission','CM05B-fixture-trust',
       'CM05B-enrollment','CM05B-seed-local','CM05B-invalid-candidate-ui',
       'CM05B-external-provider-change','CM05B-local-replacement-ui',
       'CM05B-after-local-outgoing','CM05B-managed-change-ui','CM05B-managed-status-ui',
       'CM05B-after-managed-incoming','CM05B-final-independent-witness',*b.cm05.CLEAN)

class Report(h.Report):
    def __init__(self,root,fixture):
        self.run_id=secrets.token_hex(12)
        self.path=root/'runtime'/'reports'/'mcel_email_cm06_acceptance'/self.run_id/'report.json'
        self.data={'schema':'mcel.email.cm06-acceptance.v1','run_id':self.run_id,'fixture':fixture,
                   'status':'RUNNING','checks':{},'mutations':{},'manual_sync':False,'manual_prefetch':False,
                   'scope':'live disposable fixture; real worker process death; existing Gofer stop/start; optional remote service outage',
                   'coverage_limits':{'supervised-MC-backend-restart':'NOT_CERTIFIED',
                   'local-principal-isolation':'INSTALLATION_WIDE_GOFER_NOT_CERTIFIED',
                   'live-ui-interruption-recovery':'NOT_CERTIFIED','network-partition':'NOT_CERTIFIED',
                   'remote-endpoint-outage':'NOT_REQUESTED','production-mail':'NOT_CERTIFIED'}}
        self.save()


def evidence(root,a):
    source,ref=b.evidence(root,a)
    raw=(root/'runtime'/'reports'/'mcel_email_cm05b_acceptance'/a.cm05b_report/'report.json').read_bytes()
    report=json.loads(raw)
    require(report.get('schema')=='mcel.email.cm05b-acceptance.v1' and report.get('run_id')==a.cm05b_report
            and report.get('fixture')==a.fixture and report.get('status')=='PASS'
            and report.get('manual_sync') is False and report.get('manual_prefetch') is False
            and report.get('inherited_evidence',{}).get('cm05a')==ref
            and b.cm05.all_pass(report,FINAL) and all(x.get('status')=='PASS' for x in report['checks'].values()),'CM06_UI_EVIDENCE_INVALID')
    return source,{'run_id':a.cm05b_report,'sha256':hashlib.sha256(raw).hexdigest()}


def op(root,action,**fields):
    return cred.operation(root,{'action':'rfc-cm05-'+action,**fields},OWNER)


def child(root,fixture,run,mode):
    # Every fault child is bound to the already-admitted protected journal.
    j=h.Journal(root,fixture);q=j.data;rec=q.get('cm06',{})
    require(q.get('cleanup_verified') is False and rec.get('run_id')==run
            and q.get('tag')==fixture and q.get('server_id')==fixture,'CM06_CHILD_ADMISSION_REFUSED')
    remote=m.journal(root,fixture);h.owned_fixture(j,remote)
    require(remote.data['plan']['tls_mode']=='fixture-ca','CM06_CHILD_NOT_DISPOSABLE')
    if mode=='task':
        require(rec.get('state')=='TASK_CRASH_INTENT','CM06_CHILD_STATE_INVALID')
        # Actual CM03 worker, lease and protected RUNNING receipt. No remote
        # mutation: kill the entire child when diagnostics reaches status.
        with patch.object(d,'status',side_effect=lambda *args,**kw:os._exit(71)):
            m.operation(root,{'action':'rfc-cm03-diagnostics','server_id':fixture},OWNER)
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                if m.journal(root,fixture).data.get('cm03_task',{}).get('state')=='FAIL':return 2
                time.sleep(.2)
        return 2
    require(mode=='credential' and rec.get('state')=='CREDENTIAL_CRASH_INTENT','CM06_CHILD_STATE_INVALID')
    # Real remote reset, independently verified, then abrupt process exit
    # before local replacement. No secrets in arguments or stdout.
    def die(*args,**kw):
        current=m.journal(root,fixture)
        require(cred.pending(current).get('state')=='REMOTE_VERIFIED','CM06_CHILD_CHECKPOINT_INVALID')
        os._exit(73)
    with patch.object(cred,'replace',side_effect=die):
        op(root,'managed-change',server_id=fixture,account=rec['account'],email=rec['email'],confirmation=rec['email'],password=rec['candidate'])
    return 2


def crash(root,j,report,mode,expected):
    proc=subprocess.run([sys.executable,'-m','tools.mcel_email_cm06_acceptance','--fault-child',mode,
                         '--fixture',j.data['tag'],'--child-run',report.run_id],cwd=root,
                        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=240)
    require(proc.returncode==expected,'CM06_FAULT_CHECKPOINT_NOT_REACHED')


def inventory(root,j,ids):
    require(b.inventory(root)=={**j.data['baseline'],**ids},'CM06_ACCOUNT_INVENTORY_CHANGED')
    require(h.gofer_identity(root)==j.data['gofer_identity'],'CM06_GOFER_IDENTITY_CHANGED')


def exact(w,pw,report,subject,body,sender,recipient,timeout):
    hit=f.independent(w,recipient,pw,report.run_id,subject,'inbox',sender,recipient,timeout)
    msg=hit[3]
    require(message_matches({'subject':str(msg.get('Subject','')),'from':str(msg.get('From','')),
        'to':str(msg.get('To','')),'body':g.body_text(msg)},sender,recipient,subject,body),'CM06_REMOTE_BODY_CHANGED')
    return str(msg.get('Message-ID',''))


def send(root,report,lane,aid,sender,recipient):
    subject='MCEL CM06 '+lane+' '+report.run_id;body='MCEL disposable CM06 '+lane+' '+report.run_id
    with report.stage('CM06-'+lane+'-submit'):
        report.attempt(lane)
        require(g.operation(root,{'action':'send','account_id':aid,'from_email':sender,'to':recipient,'subject':subject,'body':body},local_only=True).get('ok') is True,'CM06_SEND_REFUSED')
        report.data['mutations'][lane]='BACKEND_ACKNOWLEDGED';report.save()
    return subject,body


def offline_delivery(w,report,sender,pw,recipient):
    lane='offline-inbound';subject='MCEL CM06 '+lane+' '+report.run_id;body='MCEL disposable CM06 '+lane+' '+report.run_id
    msg=EmailMessage();msg['From']=sender;msg['To']=recipient;msg['Subject']=subject
    msg['Message-ID']='<cm06-'+report.run_id+'@'+sender.split('@',1)[1]+'>';msg.set_content(body)
    report.attempt(lane)
    with w.smtp(sender,pw,'tls') as c:require(not c.send_message(msg),'CM06_INDEPENDENT_SMTP_REFUSED')
    report.data['mutations'][lane]='INDEPENDENT_SMTP_ACKNOWLEDGED';report.save()
    return subject,body


def wait_task(root,uid,action,timeout):
    def done():
        task=m.reconcile_task(root,m.journal(root,uid)).data.get('cm03_task',{})
        if task.get('action')==action and task.get('state') in ('FAIL','INTERRUPTED'):
            require(False,'CM06_RECOVERY_TASK_'+task['state'])
        return task.get('action')==action and task.get('state')=='PASS'
    f.eventually(done,timeout,'CM06_RECOVERY_TASK_TIMEOUT')


def endpoint_down(plan):
    for port in plan['ports'].values():
        try:
            with socket.create_connection((d.connection_host(plan),port),timeout=2):return False
        except OSError:pass
    return True


def outage(root,j,report,remote,w,pws,ids,sender,email,timeout):
    # Revalidate ownership immediately before both mutations. Never delete or
    # recreate the service. Stop with docker cleanup disabled, observe actual
    # port loss, then issue one start. A failed/ambiguous stop or start retains
    # the recovery journal; it is not automatically retried.
    uid=j.data['tag'];plan=remote.data['plan'];rid=remote.data['resource']
    client=m.binding(root,remote)
    def owned():
        item=d.matching(client,m.journal(root,uid));require(item and item['uuid']==rid,'CM06_OUTAGE_RESOURCE_CHANGED')
    with report.stage('CM06-endpoint-stop'):
        owned();require(not endpoint_down(plan),'CM06_ENDPOINT_ALREADY_DOWN')
        j.set(cm06={**j.data['cm06'],'state':'ENDPOINT_STOP_INTENT'})
        client.request('POST','/services/'+rid+'/stop?docker_cleanup=false')
        f.eventually(lambda:endpoint_down(plan),timeout,'CM06_ENDPOINT_OUTAGE_NOT_OBSERVED')
        j.set(cm06={**j.data['cm06'],'state':'ENDPOINT_DOWN'})
    # No attempt to resend if queue submission fails. Restore the fixture in
    # finally even on a rejected submission, provided the stop was observed.
    try:
        subject,body=send(root,report,'endpoint-queued',next(k for k,v in ids.items() if v==sender),sender,email)
    finally:
        with report.stage('CM06-endpoint-start'):
            owned();j.set(cm06={**j.data['cm06'],'state':'ENDPOINT_START_INTENT'})
            client.request('POST','/services/'+rid+'/start')
            f.eventually(lambda:d.login(plan,sender,pws[sender]),timeout,'CM06_ENDPOINT_NOT_RECOVERED')
            w.accepted(email,pws[email]);owned();j.set(cm06={**j.data['cm06'],'state':'RESTORED'})
    c=f.client(root);bid=next(k for k,v in ids.items() if v==email)
    observe_delivery(report,'CM06-endpoint-queued-delivery',c,bid,'inbox',sender,email,subject,body,report.run_id,timeout)
    with report.stage('CM06-endpoint-independent-unique'):
        exact(w,pws[email],report,subject,body,sender,email,timeout);inventory(root,j,ids)
    report.data['coverage_limits']['remote-endpoint-outage']='PASS_STOP_START_AND_SINGLE_SUBMISSION';report.save()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('host','fixture','live-report','cm05-report','cm05a-report','cm05b-report','network','child-run'):p.add_argument('--'+name)
    p.add_argument('--fault-child',choices=('task','credential'));p.add_argument('--timeout',type=int,default=300)
    for flag in ('authorize-network-refresh','authorize-disposable-writes','authorize-gofer-restart','authorize-fixture-outage'):p.add_argument('--'+flag,action='store_true')
    a=p.parse_args(argv);root=Path.cwd().resolve()
    if a.fault_child:
        if not all(h.RUN.fullmatch(x or '') for x in (a.fixture,a.child_run)):p.error('invalid child binding')
        return child(root,a.fixture,a.child_run,a.fault_child)
    if not a.host or not all(h.RUN.fullmatch(x or '') for x in (a.fixture,a.live_report,a.cm05_report,a.cm05a_report,a.cm05b_report)) or not 60<=a.timeout<=1800:p.error('invalid fixture/report/timeout')
    if not a.authorize_disposable_writes or not a.authorize_gofer_restart:p.error('explicit disposable writes and Gofer restart authorization required')
    report=Report(root,a.fixture);j=None;admitted=False;safe=False
    try:
        with g._auth_lock(h._private_folder(g.private_state(root).parent/'functional-acceptance-lock')/'lock'):
            with report.stage('CM06-prior-evidence'):
                source,ref=evidence(root,a);report.data['inherited_evidence']={'cm05b':ref};report.save()
            with report.stage('CM06-fixture-admission'):
                require(g.local_store_mode(root),'CM06_GOFER_CUTOVER_REQUIRED');gofer_witness(root)
                _,_,_,net=m.client(root,a.host,a.network);base=b.inventory(root);j=h.Journal(root,a.fixture)
                remote,pws,refresh=b.admit_fixture(root,j,source,a.host,net,base,a.authorize_network_refresh)
                renewal={}
                if refresh:
                    renewal={'gofer_identity':refresh['current'],'cm05b_network_refresh_history':[*j.data.get('cm05b_network_refresh_history',[]),{**refresh,'run_id':report.run_id}]}
                    report.data['network_baseline_refresh']={'previous_sha256':b.identity_digest(refresh['previous']),'current_sha256':b.identity_digest(refresh['current'])}
                j.set(cleanup_verified=False,enrollment_attempts=[],cm06={'run_id':report.run_id,'state':'ADMITTED'},**renewal);admitted=True
                plan=remote.data['plan'];sender=plan['initial_email'];email=next(x for x in pws if x!=sender);old=pws[email]
                w=f.Witness(d.connection_host(plan),d.connection_host(plan),plan['ports']['imap'],{'tls':plan['ports']['tls'],'starttls':plan['ports']['starttls']},d.tls_context(plan))
            try:
                with report.stage('CM06-worker-process-death'):
                    j.set(cm06={'run_id':report.run_id,'state':'TASK_CRASH_INTENT'});crash(root,j,report,'task',71)
                    stale=m.journal(root,a.fixture);require(stale.data['cm03_task']=={'action':'diagnostics','state':'RUNNING'},'CM06_STALE_TASK_NOT_OBSERVED')
                    fixed=m.reconcile_task(root,stale);require(fixed.data['cm03_task']['state']=='INTERRUPTED' and m.journal(root,a.fixture).data['cm03_task']['state']=='INTERRUPTED','CM06_INTERRUPTION_NOT_PERSISTED')
                    require(fixed.data['resource']==remote.data['resource'],'CM06_RESOURCE_CHANGED')
                with report.stage('CM06-worker-recover'):
                    m.operation(root,{'action':'rfc-cm03-recover','server_id':a.fixture},OWNER);wait_task(root,a.fixture,'recover',a.timeout+300)
                    current=m.journal(root,a.fixture);require(current.data['state']=='READY' and current.data['resource']==remote.data['resource'],'CM06_RECOVERED_RESOURCE_CHANGED')
                    require(m.admin(current).identities()==set(pws),'CM06_REMOTE_MAILBOXES_CHANGED')
                    safe=True;j.set(cm06={'run_id':report.run_id,'state':'RESTORED'})
                with report.stage('CM06-fixture-trust'):h.install_trust(root,j,remote)
                with report.stage('CM06-enrollment'):
                    aid=a1.enroll(root,j,plan,sender,pws[sender],'tls');bid=a1.enroll(root,j,plan,email,old,'starttls');ids={aid:sender,bid:email}
                    inventory(root,j,ids);c=f.client(root);cfg=cred.account_config(c,bid,email)
                subject,body=send(root,report,'seed',aid,sender,email)
                seed=(subject,body,observe_delivery(report,'CM06-seed-local',c,bid,'inbox',sender,email,subject,body,report.run_id,a.timeout))
                with report.stage('CM06-gofer-offline-inbound'):
                    inventory(root,j,ids);_,record=g.state(root);before=g.inspect(record,require_running=True)
                    j.set(cm06={'run_id':report.run_id,'state':'GOFER_STOP_INTENT'});safe=False
                    try:
                        g.stop(root);stopped=g.inspect(record);require(stopped and stopped['Id']==before['Id'] and not stopped['State']['Running'],'CM06_GOFER_STOP_NOT_OBSERVED')
                        offline=offline_delivery(w,report,sender,pws[sender],email)
                        exact(w,old,report,*offline,sender,email,a.timeout)
                    finally:
                        # Never create a replacement container. Start only the exact existing ID.
                        obj=g.inspect(record);require(obj and obj['Id']==before['Id'],'CM06_GOFER_CONTAINER_CHANGED')
                        if not obj['State']['Running']:g.docker('start',before['Id'],timeout=90)
                        def ready():
                            try:return g.inspect(record,require_running=True)['State']['StartedAt']!=before['State']['StartedAt'] and g.Client(record).call('/healthz',timeout=5)[0]==200
                            except (OSError,g.GoferError):return False
                        f.eventually(ready,a.timeout,'CM06_GOFER_RESTART_NOT_OBSERVED');inventory(root,j,ids);safe=True
                        j.set(cm06={'run_id':report.run_id,'state':'RESTORED'})
                c=f.client(root)
                observe_delivery(report,'CM06-offline-backlog-recovered',c,bid,'inbox',sender,email,*offline,report.run_id,a.timeout)
                with report.stage('CM06-restart-preservation'):
                    a1.preservation(c,bid,email,cfg,seed,sender,report.run_id);inventory(root,j,ids);exact(w,old,report,*offline,sender,email,a.timeout)
                new=r.new_password();target={'server_id':a.fixture,'account':bid,'email':email,'confirmation':email}
                with report.stage('CM06-credential-process-death'):
                    safe=False;j.set(cm06={'run_id':report.run_id,'state':'CREDENTIAL_CRASH_INTENT','account':bid,'email':email,'candidate':new,'original':old})
                    crash(root,j,report,'credential',73)
                    require(op(root,'managed-status',server_id=a.fixture)['pending']=={'state':'REMOTE_VERIFIED','account':bid,'email':email},'CM06_CREDENTIAL_INTENT_NOT_PERSISTED')
                    w.accepted(email,new);f.eventually(lambda:w.rejected(email,old),a.timeout,'CM06_OLD_PASSWORD_ACCEPTED')
                with report.stage('CM06-foreign-owner-recovery-refused'):
                    a1.expect_refused(lambda:cred.operation(root,{'action':'rfc-cm05-managed-status','server_id':a.fixture},OWNER+'-foreign'),'EMAIL_CM05A_RECOVERY_BINDING_INVALID')
                    a1.expect_refused(lambda:cred.operation(root,{'action':'rfc-cm05-managed-recover',**target},OWNER+'-foreign'),'EMAIL_CM05A_RECOVERY_BINDING_INVALID')
                with report.stage('CM06-credential-process-recover'):
                    require(op(root,'managed-recover',**target)['account']==bid,'CM06_RECOVERY_ACCOUNT_CHANGED')
                    require(op(root,'managed-status',server_id=a.fixture)['pending'] is None,'CM06_PENDING_SECRET_RETAINED')
                    # Replaying recovery must be refused, not reset remotely again.
                    a1.expect_refused(lambda:op(root,'managed-recover',**target),'EMAIL_CM05A_RECOVERY_BINDING_INVALID')
                    c=f.client(root);a1.preservation(c,bid,email,cfg,seed,sender,report.run_id);inventory(root,j,ids)
                sub,body=send(root,report,'recovered-outgoing',bid,email,sender)
                observe_delivery(report,'CM06-recovered-outgoing',c,aid,'inbox',email,sender,sub,body,report.run_id,a.timeout)
                with report.stage('CM06-recovered-outgoing-witness'):exact(w,pws[sender],report,sub,body,email,sender,a.timeout)
                sub,body=send(root,report,'recovered-incoming',aid,sender,email)
                observe_delivery(report,'CM06-recovered-incoming',c,bid,'inbox',sender,email,sub,body,report.run_id,a.timeout)
                with report.stage('CM06-recovered-incoming-witness'):exact(w,new,report,sub,body,sender,email,a.timeout)
                with report.stage('CM06-restore-original-password'):
                    require(op(root,'managed-change',**target,password=old)['account']==bid,'CM06_RESTORE_ACCOUNT_CHANGED')
                    w.accepted(email,old);f.eventually(lambda:w.rejected(email,new),a.timeout,'CM06_REPLACED_PASSWORD_ACCEPTED')
                    require(not cred.pending(m.journal(root,a.fixture)) and m.journal(root,a.fixture).data['managed_mailboxes'][email]=={'state':'READY','password':old},'CM06_FIXTURE_RESTORE_UNVERIFIED')
                    a1.preservation(f.client(root),bid,email,cfg,seed,sender,report.run_id);inventory(root,j,ids)
                    safe=True;j.set(cm06={'run_id':report.run_id,'state':'RESTORED'})
                if a.authorize_fixture_outage:
                    safe=False
                    with g._auth_lock(h._private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
                        outage(root,j,report,remote,w,pws,ids,sender,email,a.timeout)
                    safe=True
                with report.stage('CM06-final-invariants'):
                    inventory(root,j,ids);a1.preservation(f.client(root),bid,email,cfg,seed,sender,report.run_id)
                    require(not cred.pending(m.journal(root,a.fixture)),'CM06_PENDING_RECOVERY')
            finally:
                if admitted and safe:
                    h.cleanup(root,j,report)
                    with report.stage('CM06-exact-cleanup'):inventory(root,j,{})
                elif admitted:report.check('CM06-cleanup','BLOCKED',error='CM06_RECOVERY_STATE_RETAINED')
    except BaseException as exc:report.check('CM06-campaign','FAIL',error=h.error(exc))
    return report.finish()

if __name__=='__main__':raise SystemExit(main())
