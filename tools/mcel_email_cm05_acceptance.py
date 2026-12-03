"""CM05: reconcile CM04 evidence; close missing mailbox-operation witnesses.

Reuse the exact retained live-update fixture. No server create/delete, password
reset, admin withdrawal, account replacement, or CLI restart. Existing-account
credential replacement remains a separate blocked feature gate.
"""
from __future__ import annotations

import argparse
from email.parser import BytesParser
from email.policy import default
import hashlib
import json
from pathlib import Path
import re
import secrets

from tools import mcel_email_managed_acceptance as h
from tools import mcel_email_rfc_functional as f
from tools.mcel_email_gofer_functional import (
    detail, local_observation, native, observe_delivery,
    outgoing_observer, outgoing_snapshot,
)
from tools.mcel_email_full_functional_acceptance import require, message_matches, gofer_witness

PRIOR_FULL = '55010953cbe6502335394798'
OPERATIONS = [('inbox','spam'), ('spam','inbox'), ('inbox','trash'),
              ('trash','inbox'), ('inbox','trash'), ('trash',None)]
CLEAN = ('CM04-CLEAN-gofer-accounts','CM04-CLEAN-gofer-trust','CM04-CLEAN-incumbent-gofer')
LIVE = ('CM04-PRE-resume-fixture','CM04-DEP-recovered-projection',
        'CM04-LIVE-enroll-sender','CM04-LIVE-enroll-receiver',
        'CM04-LIVE-independent-authentication','live-update-receiver-ready',
        'live-update-receiver-dwell','live-update-submission',
        'live-update-local-delivery','open-inbox-autonomous-ui-update',
        'CM04-LIVE-independent-delivery', *CLEAN)
FOLDER = ('rfc-folder-fixture-send','rfc-folder-fixture-receive',
          'rfc-independent-read-unread','rfc-folder-final-deletion-and-sender-copy',
          *(f'rfc-folder-{i}-{src}-{dst}-{suffix}'
            for i,(src,dst) in enumerate(OPERATIONS)
            for suffix in ('submission','independent-provider','local-membership','autonomous-ui')))
CORE = ('native-ui-forward-submission','automatic-forward-delivery-and-hydration',
        'forward-sent-local-copy','native-ui-read-search-and-reply',
        'automatic-reply-delivery-and-hydration','reply-sent-local-copy',
        'reply-thread-identity','unified-inbox-local-search','native-ui-star-and-unstar',
        'native-ui-attachment-submission','attachment-automatic-receive','attachment-local-sent-copy',
        'attachment-mime-byte-integrity','native-ui-attachment-download-integrity',
        'CM04-MAIL-independent-delivery-attachments',*CLEAN)

class Report(h.Report):
    def __init__(self,root,fixture):
        self.run_id=secrets.token_hex(12)
        self.path=root/'runtime'/'reports'/'mcel_email_cm05_acceptance'/self.run_id/'report.json'
        self.data={'schema':'mcel.email.cm05-acceptance.v1','run_id':self.run_id,
                   'fixture':fixture,'status':'RUNNING','checks':{},'mutations':{},
                   'manual_sync':False,'manual_prefetch':False,'inherited_evidence':{},
                   'coverage_limits':{'credential-replacement':'NOT_CERTIFIED',
                   'production-mail':'NOT_CERTIFIED','restart-persistence':'NOT_CERTIFIED',
                   'network-interruption-recovery':'NOT_CERTIFIED','local-principal-isolation':'NOT_CERTIFIED'},
                   'scope':'retained managed RFC fixture; evidence reconciliation and missing mailbox witnesses; no server reprovisioning'}
        self.save()


def all_pass(data,names):
    return all(data.get('checks',{}).get(n,{}).get('status')=='PASS' for n in names)


def load_evidence(root,run):
    require(h.RUN.fullmatch(run),'CM05_REPORT_ID_INVALID')
    path=root/'runtime'/'reports'/'mcel_email_managed_acceptance'/run/'report.json'
    raw=path.read_bytes(); data=json.loads(raw)
    require(data.get('schema')=='mcel.email.managed-acceptance.v1' and data.get('run_id')==run,
            'CM05_REPORT_SCHEMA_OR_ID_INVALID')
    require(data.get('manual_sync') is False and data.get('manual_prefetch') is False,
            'CM05_REPORT_AUTONOMY_UNVERIFIED')
    return data,hashlib.sha256(raw).hexdigest()


def live_evidence(data,fixture):
    witness=data.get('live_update_delivery_witness',{})
    return (data.get('source_run')==fixture and data.get('resumed_fixture')==fixture
            and data.get('suite')=='live-update-only' and data.get('status')=='PASS'
            and data.get('live_update_open_seconds',0)>=61 and all_pass(data,LIVE)
            and witness.get('status')=='VERIFIED' and witness.get('scope')=='independent recipient IMAP BODY.PEEK'
            and witness.get('exact_subject_count')==witness.get('exact_envelope_body_count')==1)


def prior_coverage(data,host,network):
    # A prior full run may be INCOMPLETE because only the live UI checkpoint
    # failed. Never promote an entire run based on a PASS subset.
    if (data.get('suite')=='live-update-only' or data.get('controller')!=host
            or data.get('network')!=network or not all_pass(data,CLEAN)
            or data.get('status') not in ('PASS','INCOMPLETE')
            or data.get('source_run')!=data.get('run_id')
            or data.get('domain')!='cm02-'+data.get('run_id','')+'.test'
            or data.get('remote_service')!='mc-rfc-'+data.get('run_id','')):
        return {'folder-and-read-unread':False,'core-and-attachments':False}
    return {'folder-and-read-unread':all_pass(data,FOLDER),
            'core-and-attachments':all_pass(data,CORE)}


def admit(root,j,source,host,network,base):
    q=j.data; uid=q['tag']
    require(q.get('controller')==host and q.get('network')==network and q.get('server_id')==uid,
            'CM05_FIXTURE_BINDING_MISMATCH')
    require(q.get('cleanup_verified') is True and q.get('prepare_intent') is True and q.get('deploy_intent') is True
            and not q.get('ca_attempted') and not q.get('ca_ready'),'CM05_PRIOR_CLEANUP_REQUIRED')
    require(base==q['baseline'] and h.gofer_identity(root)==q['gofer_identity'],'CM05_INCUMBENT_CHANGED')
    folder=h._private_folder(h.g.private_state(root).parent/'cm04-acceptance')
    with h.g._auth_lock(h._private_folder(h.g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
        for entry in folder.glob('*/journal.json'):
            require(h.RUN.fullmatch(entry.parent.name) and h.Journal(root,entry.parent.name).data.get('cleanup_verified') is True,'CM05_PRIOR_CLEANUP_REQUIRED')
        remote=h.m.journal(root,uid); p=h.owned_fixture(j,remote); data=remote.data
        require(source.get('controller')==host and source.get('network')==network and source.get('domain')==p['domain']
                and source.get('remote_service')==p['marker'] and source.get('remote_resource')==data.get('resource')
                and source.get('connection_endpoint')==p['target_ip'] and source.get('ports')==h.PORTS,
                'CM05_SOURCE_RESOURCE_MISMATCH')
        require(data.get('state')=='READY' and data.get('cm03_task',{}).get('state')=='PASS'
                and data.get('create_intent') is True and data.get('start_intent') is True
                and not data.get('delete_intent') and not data.get('admin_withdraw_intent')
                and bool(data.get('admin_token')),'CM05_FIXTURE_NOT_READY')
        require(all(data.get('checks',{}).get(k)=='PASS' for k in ('smtp-imap-tls-readiness','roundtrip-tls','roundtrip-starttls','mailbox-administration-ready')),'CM05_RECOVERY_EVIDENCE_MISSING')
        require(not any(email.casefold().endswith('@'+p['domain']) for email in base.values()),'CM05_HOSTED_ACCOUNTS_CONNECTED')
        _,cname,cert=h.trust_target(root,j);require(h.trust_absent(cname,cert),'CM05_CA_PRESENT')
        item=h.d.matching(h.m.binding(root,remote),remote)
        require(item is not None and item.get('uuid')==data['resource'],'CM05_RESOURCE_UNVERIFIED')
        sender=p['initial_email'];receiver=q['emails'][1];records=data.get('managed_mailboxes',{})
        require(sender!=receiver and receiver=='b-'+uid+'@'+p['domain']
                and set(records)=={receiver} and records[receiver].get('state')=='READY',
                'CM05_MAILBOX_INVENTORY_UNVERIFIED')
        require(h.m.admin(remote).identities()=={sender,receiver},'CM05_REMOTE_IDENTITIES_CHANGED')
        pws={sender:data['password'],receiver:records[receiver]['password']}
        require(all(h.d.login(p,email,pw) for email,pw in pws.items()),'CM05_MAILBOX_LOGIN_UNVERIFIED')
    return remote,pws


def enroll_pair(browser,root,j,report,remote,pws):
    p=remote.data['plan']; pair=[]
    for mode,(email,pw) in zip(('tls','starttls'),pws.items()):
        with report.stage('CM05-enroll-'+mode):
            payload=h.r.Target(p['domain'],p['host'],imap_port=h.PORTS['imap'],smtp_port=h.PORTS[mode],smtp_mode=mode).enrollment(email,pw)
            payload.update(imap_host=p['target_ip'],smtp_host=p['target_ip'])
            pair.append(f.enroll(browser,root,j,payload,report))
    w=f.Witness(p['target_ip'],p['target_ip'],h.PORTS['imap'],{'tls':h.PORTS['tls'],'starttls':h.PORTS['starttls']},h.d.tls_context(p))
    with report.stage('CM05-independent-authentication'):
        for email,pw in pws.items():w.accepted(email,pw)
    return pair,w


def flagged(w,email,pw,tag,subject,mid,sender,body):
    hits=[row for row in w.matches(email,pw,tag,subject=subject) if row[0]!='all']
    if len(hits)!=1 or hits[0][0]!='inbox':return None
    _,name,uid,_,_=hits[0]
    with w.imap(email,pw) as conn:
        require(conn.select(name,readonly=True)[0]=='OK','CM05_IMAP_SELECT_FAILED')
        typ,parts=conn.uid('FETCH',uid,'(BODY.PEEK[] FLAGS)')
        blobs=[x for x in parts if isinstance(x,tuple)]
        require(typ=='OK' and len(blobs)==1,'CM05_IMAP_FLAG_FETCH_FAILED')
        meta,raw=blobs[0]; msg=BytesParser(policy=default).parsebytes(raw)
        require(str(msg.get('Message-ID','')).strip('<>')==mid and message_matches(detail(msg),sender,email,subject,body),'CM05_FLAG_MESSAGE_MISMATCH')
        # Parse only the FLAGS field, not the body or another response token.
        flags=re.search(rb'\bFLAGS\s+\(([^)]*)\)',b' '.join([meta]+[x for x in parts if isinstance(x,bytes)]),re.I)
        require(flags is not None,'CM05_IMAP_FLAGS_MISSING')
        return b'\\flagged' in flags.group(1).lower().split()


def stars(report,browser,c,pair,w,pws,timeout):
    (a,ae,_),(b,be,_)=pair; tag=report.run_id
    subject='MCEL RFC star '+tag;body='MCEL disposable '+tag+' star'
    with report.stage('CM05-star-fixture-send'):
        baseline=outgoing_snapshot(c,a)
        with native(browser,pair) as ui:ui.send(report,'star-fixture',a,ae,be,subject,body)
    lid,mid=observe_delivery(report,'CM05-star-fixture-receive',c,b,'inbox',ae,be,subject,body,tag,timeout,outgoing=outgoing_observer(report,'star-fixture',c,a,subject,baseline))
    def provider(expected):
        f.eventually(lambda:flagged(w,be,pws[be],tag,subject,mid,ae,body) is expected,timeout,'CM05_PROVIDER_STAR_NOT_OBSERVED')
    def local(expected):
        def witness():
            obs=local_observation(c,b,'starred',ae,be,subject,body,tag)
            return not obs['uncached'] and (obs['match']==(lid,mid) if expected else obs['rows']==0)
        f.eventually(witness,timeout,'CM05_LOCAL_STAR_NOT_OBSERVED')
    with report.stage('CM05-star-initial-unflagged'):provider(False);local(False)
    for expected,lane in ((True,'star'),(False,'unstar')):
        with report.stage('CM05-'+lane+'-native-submission'):
            with native(browser,pair) as ui:
                row=ui.find(b,'inbox',ae,be,subject,body,tag,timeout)
                require(row and str(row['id'])==str(lid),'CM05_STAR_WRONG_MESSAGE')
                form=ui.form('flag');form.locator('[name=kind]').select_option('star')
                report.attempt(lane);ui.act('flag',form.locator('button[type=submit]').click);report.confirmed(lane)
        with report.stage('CM05-'+lane+'-independent-imap'):provider(expected)
        with report.stage('CM05-'+lane+'-local'):local(expected)
        with report.stage('CM05-'+lane+'-native-projection'):
            with native(browser,pair) as ui:
                rows=ui.search(b,'starred',subject,tag)
                require([str(row['id']) for row in rows]==([str(lid)] if expected else []),'CM05_STAR_UI_MISMATCH')
    with report.stage('CM05-star-preserved-inbox-and-sent'):
        require(local_observation(c,b,'inbox',ae,be,subject,body,tag)['match']==(lid,mid),'CM05_INBOX_MESSAGE_LOST')
        observe_delivery(report,'CM05-star-sender-copy',c,a,'sent',ae,be,subject,body,tag,timeout)
    report.data['coverage_limits']['star-unstar-independent-imap']='PASS_TESTED_FIXTURE';report.save()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host',required=True);parser.add_argument('--network');parser.add_argument('--fixture',required=True)
    parser.add_argument('--live-report',required=True);parser.add_argument('--prior-full-report',default=PRIOR_FULL)
    parser.add_argument('--timeout',type=int,default=300);parser.add_argument('--authorize-disposable-writes',action='store_true')
    parser.add_argument('--authorize-gofer-restart',action='store_true');parser.add_argument('--retest-folders',action='store_true')
    a=parser.parse_args(argv)
    if not a.authorize_disposable_writes or not a.authorize_gofer_restart:parser.error('both authorization flags required')
    if not re.fullmatch(r'coolify-[A-Za-z0-9_-]+',a.host) or not 60<=a.timeout<=1800 or not all(h.RUN.fullmatch(x) for x in (a.fixture,a.live_report,a.prior_full_report)):parser.error('invalid host, report ID or timeout')
    root=Path.cwd().resolve();report=Report(root,a.fixture);j=None;admitted=False
    try:
        with h.g._auth_lock(h._private_folder(h.g.private_state(root).parent/'functional-acceptance-lock')/'lock'):
            with report.stage('CM05-source-evidence'):
                source,sha=load_evidence(root,a.live_report);require(live_evidence(source,a.fixture),'CM05_LIVE_REPORT_UNVERIFIED')
                report.data['inherited_evidence']['live-update']={'run_id':a.live_report,'sha256':sha,'checks':list(LIVE)};report.save()
                _,_,_,net=h.m.client(root,a.host,a.network)
                prior={'folder-and-read-unread':False,'core-and-attachments':False}
                try:old,oldsha=load_evidence(root,a.prior_full_report)
                except FileNotFoundError:report.data['prior_full_report']='NOT_FOUND'
                else:
                    prior=prior_coverage(old,a.host,net)
                    for name,checks in (('folder-and-read-unread',FOLDER),('core-and-attachments',CORE)):
                        if prior[name]:report.data['inherited_evidence'][name]={'run_id':a.prior_full_report,'sha256':oldsha,'checks':list(checks)}
                report.save()
            with report.stage('CM05-gofer-preflight'):
                require(h.g.local_store_mode(root),'CM05_GOFER_CUTOVER_REQUIRED');gofer_witness(root)
                base={k:v['email'] for k,v in f.client(root).sending_accounts().items()}
            with report.stage('CM05-retained-fixture-admission'):
                j=h.Journal(root,a.fixture);remote,pws=admit(root,j,source,a.host,net,base)
                report.data.update(controller=a.host,network=net,remote_resource=remote.data['resource'],remote_cleanup='RETAINED',domain=remote.data['plan']['domain']);report.save()
                # Persist cleanup obligation before installing trust or enrolling.
                history=list(j.data.get('cm05_enrollment_history',[]));history.append({'run_id':report.run_id,'previous_attempts':list(j.data['enrollment_attempts'])})
                j.set(cleanup_verified=False,enrollment_attempts=[],cm05_enrollment_history=history);admitted=True
            try:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    browser,_=h.launch_semantic_browser(pw)
                    try:
                        with report.stage('CM05-fixture-trust'):h.install_trust(root,j,remote)
                        pair,w=enroll_pair(browser,root,j,report,remote,pws);c=f.client(root)
                        if a.retest_folders or not prior['folder-and-read-unread']:
                            f.folder_flags(report,browser,c,pair,w,pws,a.timeout,root=None)
                            report.data['coverage_limits']['folder-and-read-unread']=('PASS_TESTED_FIXTURE' if all_pass(report.data,FOLDER) else 'INCOMPLETE');report.save()
                        else:report.data['coverage_limits']['folder-and-read-unread']='INHERITED_PASS_TESTED_FIXTURE';report.save()
                        stars(report,browser,c,pair,w,pws,a.timeout)
                    finally:browser.close()
            except BaseException as exc:report.check('CM05-campaign','FAIL',error=h.error(exc))
            finally:
                if admitted:
                    try:h.cleanup(root,j,report)
                    except BaseException as exc:report.check('CM05-cleanup','FAIL',error=h.error(exc))
            # The supplied native Gofer adapter exposes only account creation,
            # not stable-ID credential replacement. Do not simulate a pass by
            # resetting or deleting/re-enrolling the connected mailbox.
            report.data['coverage_limits']['credential-replacement']='BLOCKED_NO_CERTIFIED_NATIVE_IN_PLACE_UPDATE'
            report.data['coverage_limits']['core-and-attachments']='INHERITED_PASS_TESTED_FIXTURE' if prior['core-and-attachments'] else 'PRIOR_EVIDENCE_NOT_VERIFIED'
            report.data['mailbox_operation_status']='PASS' if report.data['checks'] and all(x['status']=='PASS' for x in report.data['checks'].values()) else 'INCOMPLETE'
            report.check('CM05-credential-replacement','BLOCKED',error='NATIVE_IN_PLACE_CREDENTIAL_UPDATE_NOT_IMPLEMENTED')
    except BaseException as exc:report.check('CM05-campaign','FAIL',error=h.error(exc))
    return report.finish()

if __name__=='__main__':raise SystemExit(main())
