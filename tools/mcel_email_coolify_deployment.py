"""CM02 operator entry point. Uses CM01E registered controllers; no prompts.

Default: authorized disposable campaign (prepare/deploy/witness/cleanup).
Explicit lifecycle operations remain available for operator/UI use.
All operations share the Email-owned lifecycle implementation.
"""
from __future__ import annotations
import argparse
import json
import re
import secrets
from pathlib import Path
from main_computer import mcel_email_rfc as r
from main_computer import mcel_email_coolify_deployment as d
from main_computer.mcel_email_coolify import registered_controller
from main_computer.auth_bootstrap import _private_folder
from main_computer import gofer_service as g


def error_code(exc):
    code=str(exc) if isinstance(exc,r.RFCError) else ''
    return code if re.fullmatch(r'EMAIL_RFC_[A-Z0-9_]{1,140}',code) else type(exc).__name__


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('action',nargs='?',default='campaign',choices=('campaign','prepare','deploy','status','recover','admin-check','undeploy'))
    parser.add_argument('--host',required=True)
    parser.add_argument('--network',choices=('mainnet','testnet','test','dev'))
    parser.add_argument('--runtime-state-root',type=Path,default=Path('runtime/state'))
    parser.add_argument('--operation-id')
    parser.add_argument('--domain');parser.add_argument('--mail-host');parser.add_argument('--target-ip')
    parser.add_argument('--ssh-target',help='Optional existing known-host OpenSSH alias or user@host; no interactive login')
    for k in ('server','project','environment'):
        parser.add_argument('--'+k+'-uuid');parser.add_argument('--'+k+'-name')
    for k,v in d.DEFAULT_PORTS.items(): parser.add_argument('--'+k+'-port',type=int,default=None)
    parser.add_argument('--timeout',type=int,default=300)
    parser.add_argument('--execute','--authorize-disposable-writes',dest='execute',action='store_true',help='Authorize the disposable resource mutations for this operation')
    parser.add_argument('--confirm-host-prerequisites',action='store_true',help='Confirm target host/IP, free selected ports, firewall and existing matching host Lets Encrypt certificate')
    a=parser.parse_args(argv)
    if not re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}',a.host): parser.error('registered coolify-* host required')
    if not 5<=a.timeout<=1800: parser.error('timeout must be 5–1800 seconds')
    if a.action=='campaign':
        if not a.execute: parser.error('--authorize-disposable-writes required for the disposable campaign')
        if any(x is not None for x in (a.domain,a.mail_host,a.target_ip,a.operation_id)) or a.confirm_host_prerequisites: parser.error('campaign derives its own dedicated fixture endpoint and TLS; use prepare for explicit domain configuration')
    elif a.action=='prepare':
        if not all((a.domain,a.mail_host,a.target_ip)): parser.error('prepare requires --domain, --mail-host and --target-ip for a dedicated real DNS/TLS fixture')
        if a.execute or a.confirm_host_prerequisites: parser.error('prepare is read-only; authorize mutations on deploy')
    else:
        if not a.operation_id: parser.error('--operation-id from prepare is required')
        if any(getattr(a,k) is not None for k in ('domain','mail_host','target_ip','ssh_target','server_uuid','server_name','project_uuid','project_name','environment_uuid','environment_name','imap_port','tls_port','starttls_port')): parser.error('deployment settings are fixed by the prepared plan')
    if a.action in ('deploy','recover','admin-check','undeploy') and not a.execute: parser.error('--execute required for mutations')
    if a.action=='status' and a.execute: parser.error('status is observation only')
    opid=a.operation_id or secrets.token_hex(12)
    if not d.OPID.fullmatch(opid): parser.error('invalid operation id')
    root=Path.cwd().resolve(); rid=secrets.token_hex(12)
    path=root/'runtime'/'reports'/'mcel_email_coolify_deployment'/rid/'report.json'
    report={'schema':d.SCHEMA,'run_id':rid,'operation_id':opid,'action':a.action,'controller':a.host,'status':'INCOMPLETE','stage':'journal'}
    j=None
    try:
        with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
            j=d.Journal(root,opid)
            if a.action in ('prepare','campaign'): d.require(j.data is None,'OPERATION_EXISTS')
            else: d.require(j.data is not None,'OPERATION_NOT_FOUND')
            report['stage']='registered-controller'
            url,token,hints,generation,network=registered_controller(a.runtime_state_root,a.network or (j.data['plan']['network'] if j.data else None),a.host,rid)
            client=r.Coolify(url,token,registered_controller=True)
            request=client.request
            def tracked(method,path,body=None,**kw):
                # Capture exact method/path without headers, tokens, or raw bodies.
                report['last_api_request']={'method':method,'path':'/api/v1'+path}
                return request(method,path,body,**kw)
            client.request=tracked
            report['network']=network;report['management_transport']=client.management_transport
            print('CM02 controller',a.host,'network',network,flush=True)
            report['stage']='placement'
            if j.data:
                old=j.data['plan']['placement']; selectors={k:old[k] for k in ('server_uuid','project_uuid','environment_uuid')}
            else: selectors={k:getattr(a,k) for k in ('server_uuid','server_name','project_uuid','project_name','environment_uuid','environment_name')}
            place=d.placement(client,hints,selectors)
            if a.action in ('prepare','campaign'):
                ports={k:(getattr(a,k+'_port') if getattr(a,k+'_port') is not None else v) for k,v in d.DEFAULT_PORTS.items()}
                if a.action=='campaign':
                    report['stage']='fixture-endpoint'
                    plan=d.make_fixture_plan(client,opid,a.host,network,generation,place,ports,a.ssh_target)
                else:
                    plan=d.make_plan(opid,a.host,network,generation,client.url,place,a.domain,a.mail_host,a.target_ip,ports,a.ssh_target)
                report['stage']='dns-preflight';d.dns_preflight(plan)
                # A non-listable service inventory is not sufficient for safe creation.
                client.services()
                j.create(plan);j.check('registered-controller');j.check('placement');j.check('dns-preflight')
                if a.action=='campaign':
                    # Always preserve the original failure and reconcile only the
                    # exact journal-owned resource; cleanup never resubmits a create.
                    failure=None
                    try:
                        report['stage']='deploy';d.deploy(client,j,a.timeout)
                        report['stage']='roundtrip';d.roundtrip(j,a.timeout)
                        if j.data['plan'].get('admin_port') or a.ssh_target:
                            report['stage']='admin-check';d.observe_owned(client,j,a.timeout);d.admin_check(j,a.timeout)
                    except (Exception,KeyboardInterrupt) as exc:
                        failure=exc
                        report['primary_failure']={'stage':report['stage'],'last_api_request':report.get('last_api_request',{}),'error':error_code(exc)}
                    finally:
                        if j.data['create_intent']:
                            report['stage']='cleanup'
                            try:
                                d.undeploy(client,j,a.timeout)
                                report['cleanup']='PASS'
                            except (Exception,KeyboardInterrupt) as exc:
                                report['cleanup']='INCOMPLETE';report['cleanup_error']=error_code(exc)
                                if failure is None: failure=exc
                        else:
                            report['cleanup']='NOT_REQUIRED'
                    if failure is not None:
                        if 'primary_failure' in report: report['stage']=report['primary_failure']['stage']
                        raise failure
            else:
                d.check_binding(j,a.host,network,generation,client.url,place,cleanup=a.action in ('status','undeploy'))
                report['stage']=a.action
                if a.action=='deploy':
                    d.deploy(client,j,a.timeout,host_prerequisites_confirmed=a.confirm_host_prerequisites);d.roundtrip(j,a.timeout)
                elif a.action=='status': d.status(client,j,a.timeout,wait_ready=True)
                elif a.action=='recover':
                    d.require(j.data['create_intent'] and not j.data['delete_intent'],'RECOVERY_STATE_INVALID')
                    # Only start an observed owned resource if no prior start intent;
                    # otherwise reconcile readiness without resubmitting anything.
                    if j.data['start_intent']: d.status(client,j,a.timeout,wait_ready=True)
                    else: d.start(client,j,a.timeout)
                    d.roundtrip(j,a.timeout)
                elif a.action=='admin-check':
                    d.observe_owned(client,j,a.timeout);d.admin_check(j,a.timeout)
                elif a.action=='undeploy': d.undeploy(client,j,a.timeout)
            report['status']='PASS';report['stage']='complete'
    except (Exception,KeyboardInterrupt) as exc:
        report['error']=error_code(exc)
    if j is not None: report.update(j.public())
    path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_suffix('.tmp');temp.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');temp.replace(path)
    print('CM02',report['status'],report.get('error',''))
    if report['status']!='PASS':print('CM02 failed-stage',report['stage'],json.dumps(report.get('last_api_request',{})))
    print('OPERATION',opid);print('REPORT',path)
    return 0 if report['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
