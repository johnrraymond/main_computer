"""F03 live, single-message folder mutations, exclusively on a fresh fixture.
All writes through native UI. Independent read-only local/remote witnesses.
Do not automatically retry uncertain writes or delete on failure.
"""
import json
from pathlib import Path
import subprocess
import time

from main_computer import gofer_service as g
from tools.mcel_email_full_functional_acceptance import require, restart_cli, gofer_witness
from tools.mcel_email_gofer_functional import native, local_observation, observe_delivery, outgoing_snapshot, outgoing_observer, say
from tools.mcel_email_gofer_flags_acceptance import current_client, restart_gofer, background_cycles, background_since


def remote_membership(record, entry, ae, be, subject, mid, remote_id=None):
    script=Path(__file__).with_name('mcel_email_gofer_delivery_probe.js').read_text(encoding='utf-8')
    script+='\nmodule.exports.probe(JSON.parse(require("node:fs").readFileSync(0,"utf8"))).then(r=>console.log(JSON.stringify(r))).catch(()=>console.log(JSON.stringify({error:"PROBE_FAILED"})));'
    args={'slot':entry['slot'],'expected':be,'sender':ae,'recipient':be,'subject':subject,'expectedMessageId':mid,'folderWitness':True}
    if remote_id:args['expectedRemoteId']=remote_id
    p=subprocess.run(['docker','exec','-i',g.container_name(record),'node','-e',script],input=json.dumps(args),capture_output=True,text=True,encoding='utf-8',timeout=100)
    require(p.returncode==0,'FOLDER_REMOTE_PROBE_PROCESS_FAILED')
    data=json.loads(p.stdout);require(isinstance(data,dict),'FOLDER_REMOTE_PROBE_INVALID')
    return data


def wait_remote(record,entry,ae,be,subject,mid,role,timeout,remote_id=None):
    deadline=time.monotonic()+timeout
    while True:
        result=remote_membership(record,entry,ae,be,subject,mid,remote_id)
        say('folder-provider-observation',json.dumps({'expected':role,'roles':result.get('roles'),'matches':result.get('exact_matches'),'deleted':result.get('deleted'),'error':result.get('error'),'auth_source':result.get('auth_source'),'token_gate':result.get('token_gate'),'session_http':(result.get('session') or {}).get('http'),'mint_http':(result.get('mint') or {}).get('http')}))
        if 'error' not in result and result.get('query_truncated') is False:
            if role is None and remote_id and result.get('deleted') is True and result.get('exact_matches')==0:return remote_id
            if role and result.get('exact_matches')==1 and result.get('roles')=={role:1} and isinstance(result.get('remote_id'),str) and result['remote_id'] and (not remote_id or result['remote_id']==remote_id):return result['remote_id']
        require(time.monotonic()<deadline,'REMOTE_FOLDER_MEMBERSHIP_NOT_OBSERVED')
        time.sleep(5)


def local_state(client,account,ae,be,subject,body,tag,mid,expected,source=None):
    # A fresh unique subject plus exact original Message-ID and body is needed
    # for presence. Absence is based on the complete source query, not a miss
    # during on-demand hydration. Moves may allocate a new local row ID.
    if source:
        obs=local_observation(client,account,source,ae,be,subject,body,tag)
        if obs['rows'] or obs['uncached'] or obs['match']:return None
    if expected is None:
        obs=local_observation(client,account,'all',ae,be,subject,body,tag)
        return True if obs['rows']==0 and not obs['uncached'] else None
    obs=local_observation(client,account,expected,ae,be,subject,body,tag)
    if obs['match']:
        require(obs['match'][1]==mid,'FOLDER_LOCAL_MESSAGE_ID_CHANGED')
        return obs['match'][0]
    return None


def wait_local(client,*args,timeout):
    deadline=time.monotonic()+timeout
    while True:
        result=local_state(client,*args)
        if result:return result
        require(time.monotonic()<deadline,'LOCAL_FOLDER_MEMBERSHIP_NOT_OBSERVED')
        time.sleep(2)


def open_exact(ui,account,folder,ae,be,subject,body,tag,local_id,timeout):
    row=ui.find(account,folder,ae,be,subject,body,tag,timeout)
    require(row and str(row['id'])==str(local_id),'FOLDER_NATIVE_MESSAGE_ID_MISMATCH')


def visible_source_absent(ui,account,source,subject,tag,old_id):
    # The mutation itself must return to the mailbox and refresh it without
    # invoking Search, navigation or any manual sync to force the new rows.
    ui.wait_state('mail-view','mail')
    ui.frame.wait_for_function('''([account,folder,id])=>{
       const a=window.__mcelEmail.app, holder=document.querySelector('[data-collection="surface-node:email.message-list"]');
       return a.readState('state:selected-account')===account&&a.readState('state:selected-folder')===folder&&
       Array.isArray(a.readState('state:messages'))&&!a.readState('state:messages').some(r=>String(r.id)===id)&&
       !!holder&&holder.getClientRects().length>0&&![...holder.querySelectorAll('[data-record-key]')].some(r=>r.getAttribute('data-record-key')===id);
    }''',arg=['account:'+account,'folder:'+json.dumps([account,source],separators=(',',':')),str(old_id)],timeout=90000)
    deadline=time.monotonic()+60
    while time.monotonic()<deadline:
        matches=[r for q,r in ui.completed_searches if q.get('account')==account and q.get('folder')==source and q.get('query')==tag]
        if matches:
            r=matches[-1]
            if r.get('truncated') is False and r.get('total')==0 and r.get('available')==0 and r.get('messages')==[]:
                ui.frame.wait_for_function('''()=>{const a=window.__mcelEmail.app,h=document.querySelector('[data-collection="surface-node:email.message-list"]');return a.readState('state:mail-view')==='mail'&&a.readState('state:messages')?.length===0&&h&&h.getClientRects().length>0&&h.querySelectorAll('[data-record-key]').length===0;}''',timeout=30000)
                return
        ui.page.wait_for_timeout(250)
    require(False,'FOLDER_AUTONOMOUS_UI_REFRESH_NOT_OBSERVED')


def folders(report,browser,client,pair,root,record,timeout):
    (a,ae,_),(b,be,entry)=pair
    tag=report.run_id;subject='MCEL functional '+tag;body='MCEL disposable '+tag+' folders'
    report.data['folder_test_policy']='fresh disposable recipient copy only; no auto-retry or cleanup delete on failure; sender copy retained';report.save()
    with report.stage('folder-disposable-fixture-submit'):
        baseline=outgoing_snapshot(client,a)
        with native(browser,pair) as ui:ui.send(report,'folder-fixture',a,ae,be,subject,body)
    local_id,mid=observe_delivery(report,'folder-disposable-fixture-receive',client,b,'inbox',ae,be,subject,body,tag,timeout,outgoing=outgoing_observer(report,'folder-fixture',client,a,subject,baseline))
    with report.stage('folder-provider-baseline'):
        remote_id=wait_remote(record,entry,ae,be,subject,mid,'inbox',timeout)
    def change(source,dest,role,intent,lane,old_id):
        with report.stage(lane):
            with native(browser,pair) as ui:
                open_exact(ui,b,source,ae,be,subject,body,tag,old_id,timeout)
                ui.completed_searches=[]
                if intent=='move-message':
                    form=ui.form(intent);form.locator('[name=target]').select_option(dest);click=form.locator('button[type=submit]').click
                elif intent=='permanent-delete':
                    form=ui.form(intent);form.locator('[name=confirmation]').fill('DELETE');click=form.locator('button[type=submit]').click
                else:click=ui.frame.locator('button[data-intent="intent:'+intent+'"]:visible').click
                report.attempt(lane);ui.act(intent,click,confirm=intent=='permanent-delete');report.confirmed(lane)
                visible_source_absent(ui,b,source,subject,tag,old_id)
                new_id=wait_local(client,b,ae,be,subject,body,tag,mid,dest,source,timeout=timeout)
                if dest:
                    rows=ui.search(b,dest,subject,tag)
                    require(len(rows)==1 and str(rows[0]['id'])==new_id,'FOLDER_DESTINATION_UI_NOT_OBSERVED')
                    ui.frame.locator('[data-select-key='+json.dumps(new_id)+']').wait_for(state='visible',timeout=30000)
            wait_remote(record,entry,ae,be,subject,mid,role,timeout,remote_id)
        return new_id
    # Use a regular concrete folder exposed by Atomic; disposable only.
    local_id=change('inbox','spam','junk','move-message','native-move-to-spam',local_id)
    local_id=change('spam','inbox','inbox','move-message','native-move-back-to-inbox',local_id)
    local_id=change('inbox','trash','trash','trash-message','native-move-to-trash',local_id)
    with report.stage('trash-browser-refresh-persistence'):
        with native(browser,pair) as ui:
            open_exact(ui,b,'trash',ae,be,subject,body,tag,local_id,timeout)
            ui.open();open_exact(ui,b,'trash',ae,be,subject,body,tag,local_id,timeout)
    with report.stage('trash-cli-restart-persistence'):
        restart_cli(root,timeout);gofer_witness(root);client=current_client(root)
        local_id=wait_local(client,b,ae,be,subject,body,tag,mid,'trash','inbox',timeout=timeout)
        with native(browser,pair) as ui:open_exact(ui,b,'trash',ae,be,subject,body,tag,local_id,timeout)
    with report.stage('trash-gofer-restart-persistence'):
        client=restart_gofer(root,record,timeout)
        local_id=wait_local(client,b,ae,be,subject,body,tag,mid,'trash','inbox',timeout=timeout)
        with native(browser,pair) as ui:open_exact(ui,b,'trash',ae,be,subject,body,tag,local_id,timeout)
    with report.stage('trash-background-sync-persistence'):
        since=background_since(record);deadline=time.monotonic()+timeout
        while True:
            require(local_state(client,b,ae,be,subject,body,tag,mid,'trash','inbox'),'BACKGROUND_SYNC_REVERSED_TRASH')
            cycles=background_cycles(record,b,since)
            if cycles>=2:break
            require(time.monotonic()<deadline,'FOLDER_BACKGROUND_CYCLES_NOT_OBSERVED');time.sleep(5)
        wait_remote(record,entry,ae,be,subject,mid,'trash',timeout,remote_id)
        report.data['folder_background_sync_cycles']=cycles;report.save()
    local_id=change('trash','inbox','inbox','restore-message','native-restore-to-inbox',local_id)
    local_id=change('inbox','trash','trash','trash-message','native-trash-before-permanent-delete',local_id)
    change('trash',None,None,'permanent-delete','native-permanent-delete-disposable',local_id)
    with report.stage('permanent-delete-survives-background-sync'):
        since=background_since(record);deadline=time.monotonic()+timeout
        while True:
            require(local_state(client,b,ae,be,subject,body,tag,mid,None,'trash'),'BACKGROUND_SYNC_RESTORED_DELETED_MESSAGE')
            if background_cycles(record,b,since)>=2:break
            require(time.monotonic()<deadline,'FOLDER_BACKGROUND_CYCLES_NOT_OBSERVED');time.sleep(5)
        wait_remote(record,entry,ae,be,subject,mid,None,timeout,remote_id)
        require(local_observation(client,a,'sent',ae,be,subject,body,tag)['match'],'SENDER_COPY_MISSING_AFTER_RECIPIENT_DELETE')
    with report.stage('permanent-delete-restart-persistence'):
        client=restart_gofer(root,record,timeout)
        restart_cli(root,timeout);gofer_witness(root);client=current_client(root)
        require(local_state(client,b,ae,be,subject,body,tag,mid,None,'trash'),'RESTART_RESTORED_DELETED_MESSAGE')
        with native(browser,pair) as ui:
            require(ui.search(b,'trash',subject,tag)==[],'DELETED_MESSAGE_RENDERED_AFTER_RESTART')
        wait_remote(record,entry,ae,be,subject,mid,None,timeout,remote_id)
    report.data['coverage_limits']['move-delete-native-mcel']='PASS_TESTED_FIXTURE';report.save()
