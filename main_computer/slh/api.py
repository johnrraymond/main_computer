"""Phase 2A versioned API: fully functional identity core, explicit service stubs.

This HTTP transport is deliberately LOOPBACK ONLY. Do not expose it over LAN,
proxy it through SEH, or rely on a bearer token over unencrypted remote HTTP.
"""
from __future__ import annotations
from dataclasses import dataclass
import json
import re
from typing import Any
from .authority import SLHAuthority, SLHError
from .control import SLHControlBackend
from .schemas import AUTH_REQUESTS, KNOWN_RESPONSES
from .ports import DEFAULT_SLH_API_ORIGIN
from .scheduler_policy import SchedulerPolicyStore
from .local_authenticator_api import LocalAuthenticatorAPI


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str
    handler: str
    access: str = 'admin'
    state: str = 'implemented'


ENDPOINTS = (
    Endpoint('GET','/v1/bootstrap/status','bootstrap_status','public'),
    Endpoint('GET','/v1/local/status','local_status','public'),
    Endpoint('GET','/v1/local/services','local_services','admin'),
    Endpoint('GET','/v1/local/organization/config','local_org_config','admin'),
    Endpoint('PATCH','/v1/local/organization/config','local_org_configure','admin'),
    Endpoint('POST','/v1/local/organization/configure-and-enable','local_org_reconfigure_enable','admin'),
    Endpoint('POST','/v1/local/organization/enable','local_org_enable','admin'),
    Endpoint('POST','/v1/local/organization/admin/identities','local_root_register_admin','local_root'),
    Endpoint('POST','/v1/local/organization/disable','local_org_disable','admin'),
    Endpoint('POST','/v1/local/organization/stop','local_org_stop','admin'),
    Endpoint('POST','/v1/local/organization/restart','local_org_restart','admin'),
    Endpoint('POST','/v1/local/seh/activate','local_seh_activate','admin'),
    Endpoint('GET','/v1/local/seh/status','local_seh_status','admin'),
    Endpoint('POST','/v1/local/seh/disconnect','local_seh_disconnect','admin'),
    Endpoint('GET','/v1/local/seh/deployment','local_seh_management','local_management'),
    Endpoint('POST','/v1/local/seh/deployment/controllers','local_seh_management','local_management'),
    Endpoint('POST','/v1/local/seh/deployment/selection','local_seh_management','local_management'),
    Endpoint('POST','/v1/local/seh/deployment/harness','local_seh_management','local_management'),
    Endpoint('GET','/v1/local/seh/deployment/operations','local_seh_management','local_management'),
    Endpoint('GET','/v1/local/seh/deployment/operations/{id}','local_seh_management','local_management'),
    Endpoint('POST','/v1/local/seh/deployment/operations/{id}/cancel','local_seh_management','local_management'),
    Endpoint('GET','/v1/local/authenticator/status','local_authenticator_status','local_identity'),
    Endpoint('GET','/v1/local/authenticator/identities','local_authenticator_list','local_identity'),
    Endpoint('POST','/v1/local/authenticator/identities','local_authenticator_create','local_identity'),
    Endpoint('GET','/v1/local/authenticator/identities/{id}','local_authenticator_get','local_identity'),
    Endpoint('POST','/v1/local/authenticator/identities/{id}/sign','local_authenticator_sign','local_identity'),
    Endpoint('POST','/v1/local/authenticator/identities/{id}/software-otp','local_authenticator_software_otp','local_identity'),
    Endpoint('POST','/v1/bootstrap/begin','bootstrap_begin','local_bootstrap'),
    Endpoint('PUT','/v1/bootstrap/{id}/administrator','bootstrap_stage_admin','local_bootstrap'),
    Endpoint('GET','/v1/bootstrap/{id}/status','bootstrap_transaction_status','local_bootstrap'),
    Endpoint('POST','/v1/bootstrap/{id}/cancel','bootstrap_cancel','local_bootstrap'),
    Endpoint('POST','/v1/bootstrap/{id}/activate-p256','bootstrap_activate_p256','local_bootstrap'),
    Endpoint('POST','/v1/bootstrap/admin','bootstrap_admin','local_bootstrap'),
    Endpoint('GET','/v1/capabilities','capabilities','public'),
    Endpoint('POST','/v1/bootstrap/recovery','stub','local_bootstrap','unimplemented'),
    Endpoint('GET','/v1/enrollment/admins','admins','public'),
    Endpoint('POST','/v1/enrollment/requests','request_enrollment','public'),
    Endpoint('GET','/v1/enrollment/requests/{id}/status','enrollment_status','public'),
    Endpoint('POST','/v1/enrollment/approvals','approve_enrollment','optional_key'),
    Endpoint('POST','/v1/auth/challenge','challenge','public'),
    Endpoint('POST','/v1/auth/verify','verify','public'),
    Endpoint('GET','/v1/auth/session','session','known'),
    Endpoint('POST','/v1/auth/logout','logout','known'),
    Endpoint('POST','/v1/admin/root/identities','root_register_admin','root'),
    Endpoint('GET','/v1/admin/status','admin_status'),
    Endpoint('GET','/v1/admin/devices','devices'),
    Endpoint('GET','/v1/admin/devices/trash','trash_devices'),
    Endpoint('POST','/v1/admin/devices/trash/empty','empty_trash'),
    Endpoint('GET','/v1/admin/devices/{id}','device'),
    Endpoint('PATCH','/v1/admin/devices/{id}','edit_device'),
    Endpoint('POST','/v1/admin/devices/{id}/revoke','revoke_device'),
    Endpoint('POST','/v1/admin/devices/{id}/reactivate','reactivate_device'),
    Endpoint('POST','/v1/admin/devices/{id}/remove','remove_device'),
    Endpoint('GET','/v1/admin/users','users'),
    Endpoint('GET','/v1/admin/enrollments','enrollments'),
    Endpoint('POST','/v1/admin/enrollments/{id}/keys','issue_key'),
    Endpoint('GET','/v1/admin/authenticator/software-otp','software_otp_status'),
    Endpoint('POST','/v1/admin/authenticator/software-otp','provision_software_otp'),
    Endpoint('POST','/v1/admin/authenticator/software-otp/revoke','revoke_software_otp'),
    Endpoint('POST','/v1/admin/enrollments/{id}/inspect','inspect'),
    Endpoint('POST','/v1/admin/enrollments/{id}/deny','deny'),
    Endpoint('GET','/v1/admin/policies','get_policy'),
    Endpoint('PATCH','/v1/admin/policies','change_policy'),
    Endpoint('GET','/v1/admin/audit','audit'),
    Endpoint('GET','/v1/admin/scheduler/policy','scheduler_policy'),
    Endpoint('PATCH','/v1/admin/scheduler/policy','set_scheduler_policy'),
    Endpoint('GET','/v1/admin/scheduler/status','scheduler_status'),
    Endpoint('GET','/v1/connections','connections'),
    Endpoint('GET','/v1/connections/{id}/status','stub','admin','unimplemented'),
    Endpoint('GET','/v1/admin/seh/plan','stub','admin','unimplemented'),
    Endpoint('POST','/v1/admin/seh/deploy','stub','admin','unimplemented'),
    Endpoint('POST','/v1/admin/seh/start','stub','admin','unimplemented'),
    Endpoint('GET','/v1/seh/status','stub','admin','unimplemented'),
    Endpoint('POST','/v1/seh/pair','stub','known','unimplemented'),
    Endpoint('GET','/v1/seh/tunnels','stub','admin','unimplemented'),
    Endpoint('GET','/v1/workers','stub','known','unimplemented'),
    Endpoint('POST','/v1/workers/register','stub','known','unimplemented'),
    Endpoint('POST','/v1/workers/heartbeat','stub','known','unimplemented'),
    Endpoint('GET','/v1/requesters','stub','known','unimplemented'),
    Endpoint('POST','/v1/work','private_submit','known'),
    Endpoint('GET','/v1/work/{id}','private_status','known'),
    Endpoint('POST','/v1/routes','stub','known','unimplemented'),
    Endpoint('GET','/v1/marketplace','stub','admin','unimplemented'),
    Endpoint('POST','/v1/marketplace/workers','stub','admin','unimplemented'),
    Endpoint('GET','/v1/wallets','org_wallets','admin'),
    Endpoint('POST','/v1/wallets/transfer','org_transfer','admin'),
    Endpoint('POST','/v1/wallets/portfolio','org_portfolio','admin'),
    Endpoint('POST','/v1/wallets/managed-transfer','org_managed_transfer','admin'),
    Endpoint('POST','/v1/wallets/transfer-status','org_transfer_status','admin'),
    Endpoint('POST','/v1/wallets/managed-transfer-status','org_managed_transfer_status','admin'),
    Endpoint('GET','/v1/credits','org_credits','admin'),
    Endpoint('GET','/v1/accounting/obligations','pinky_obligations','admin'),
    Endpoint('GET','/v1/accounting/sweeps','pinky_sweep_status','admin'),
    Endpoint('POST','/v1/accounting/sweep','pinky_sweep_now','admin'),
    Endpoint('GET','/v1/admin/pinky-promise/policy','pinky_policy','admin'),
    Endpoint('PATCH','/v1/admin/pinky-promise/policy','pinky_policy_update','admin'),
    Endpoint('GET','/v1/accounting','stub','admin','unimplemented'),
    Endpoint('POST','/v1/accounting/reconcile','org_reconcile','admin'),
    Endpoint('POST','/v1/auth/people/challenge','stub','known','unimplemented'),
    Endpoint('POST','/v1/auth/people/verify','stub','known','unimplemented'),
)


def _match(pattern, path):
    expression='^'+re.sub(r'\{([a-z]+)\}',r'(?P<\1>[^/]+)',pattern)+'$'
    result=re.match(expression,path)
    return result.groupdict() if result else None


class SLHAPI:
    def __init__(self, authority: SLHAuthority, *, control=None, local_status_provider=None,
                 local_authenticator=None, organization_controller=None, local_root_registration=None, wallet_service=None, private_requests=None, pinky_sweeper=None, root_api_enabled=False, seh_deployment_manager=None, seh_ipc_key=None):
        self.authority=authority
        self.control=control or SLHControlBackend()
        self.local_status_provider=local_status_provider
        self.local_authenticator=local_authenticator or LocalAuthenticatorAPI()
        self.local_root_registration=local_root_registration
        self.organization_controller=organization_controller
        self.wallet_service=wallet_service
        self.private_requests=private_requests
        self.pinky_sweeper=pinky_sweeper
        self.root_api_enabled=root_api_enabled
        self.seh_deployment_manager=seh_deployment_manager
        from .seh_lms_ipc import ForwardAdmission
        self.seh_forward_admission=ForwardAdmission(seh_ipc_key) if seh_ipc_key else None

    def openapi(self):
        paths={}
        for e in ENDPOINTS:
            state = ('unimplemented' if self.wallet_service is None and
                     e.handler in ('org_wallets','org_credits','org_reconcile','org_transfer','org_portfolio','org_managed_transfer','org_transfer_status','org_managed_transfer_status') else
                     'unimplemented' if self.pinky_sweeper is None and
                     e.handler in ('pinky_sweep_status','pinky_sweep_now') else
                     'unimplemented' if self.private_requests is None and
                     e.handler in ('private_submit','private_status','pinky_obligations',
                                   'pinky_policy','pinky_policy_update') else e.state)
            op={
                'operationId':e.handler if e.handler!='stub' else (e.method+' '+e.path).replace('/','_'),
                'summary':e.path,'x-implementation':state,'x-required-access':e.access,
                'responses': {'200': {'description':'JSON result', 'content':{'application/json':{
                                     'schema': KNOWN_RESPONSES.get(e.handler,{'type':'object'})}}}
                             if state=='implemented' else {'description':'Not yet implemented'},
                              '401': {'description':'Authentication required'},
                              '403': {'description':'Permission refused'},
                              '501': {'description':'Not implemented'}},
            }
            if e.access in ('admin','known'):
                op['security']=[{'DeviceSession':[]}]
            elif e.access=='root':
                op['security']=[{'ORGLocalRoot':[]}]
                op['description']='Bearer LOCAL-AUTH-KEY plus fresh proof of the selected P-256 identity.'
            elif e.access=='optional_key':
                op['description']='An admin bearer session, a single-use enrollment_key, or an identity-bound software authenticator OTP.'
            if e.method in ('POST','PATCH','PUT'):
                op['requestBody']={'content':{'application/json':{'schema':AUTH_REQUESTS.get(e.handler,{'type':'object'})}}}
            paths.setdefault(e.path,{})[e.method.lower()]=op
        return {'openapi':'3.1.0','info':{'title':'Main Computer SLH API','version':'2A.1'},
                'servers':[{'url':DEFAULT_SLH_API_ORIGIN,'description':'Loopback development only; no remote listener'}],
                'paths':paths, 'components':{'securitySchemes':{'DeviceSession':{'type':'http','scheme':'bearer'},
                                               'ORGLocalRoot':{'type':'http','scheme':'bearer'}}}}

    def call(self, method: str, path: str, body: dict | None = None, *, token='', loopback=False):
        if path=='/openapi.json' and method=='GET':
            return 200,self.openapi()
        body={} if body is None else body
        if not isinstance(body,dict):
            return 400,{'error':{'code':'INVALID_JSON_OBJECT'}}
        try:
            found=None
            for endpoint in ENDPOINTS:
                if endpoint.method==method:
                    vars=_match(endpoint.path,path)
                    if vars is not None:
                        found=(endpoint,vars)
                        break
            if not found:raise SLHError('ENDPOINT_NOT_FOUND',404)
            e,params=found
            identity=None
            if e.access=='root' and not self.root_api_enabled:
                raise SLHError('ENDPOINT_NOT_FOUND', 404)
            if e.access=='local_identity':
                return self.local_authenticator.call(method,path,body,loopback=loopback)
            if e.access=='local_root' and not loopback:
                raise SLHError('LOCAL_TRANSPORT_ONLY',403)
            if e.access=='local_bootstrap' and not loopback:
                raise SLHError('BOOTSTRAP_LOCAL_ONLY',403)
            if e.path.startswith('/v1/local/') and not loopback:
                raise SLHError('LOCAL_TRANSPORT_ONLY',403)
            if e.access=='local_management' and not loopback:
                raise SLHError('LOCAL_TRANSPORT_ONLY',403)
            if e.access=='admin':identity=self.authority.authenticate(token,admin=True)
            elif e.access=='known':identity=self.authority.authenticate(token)
            elif e.access=='optional_key' and not body.get('enrollment_key') and not body.get('one_time_code'):
                identity=self.authority.authenticate(token,admin=True)
            if e.handler == 'local_seh_management':
                # The shared router contains no deployment executor. The LMS
                # supplies the manager; the organization listener forwards via IPC.
                from .seh_management_api import management_request, SEHManagementRefused
                if self.seh_deployment_manager is None:
                    raise SLHError('SEH_MANAGEMENT_UNAVAILABLE', 503)
                try:
                    return 200, management_request(self.seh_deployment_manager,
                                                   method, path, body)
                except SEHManagementRefused as exc:
                    raise SLHError(exc.code, exc.status) from None
            if e.state=='unimplemented' or (self.wallet_service is None and
                    e.handler in ('org_wallets','org_credits','org_reconcile','org_transfer','org_portfolio','org_managed_transfer','org_transfer_status','org_managed_transfer_status')) or (
                    self.pinky_sweeper is None and e.handler in ('pinky_sweep_status','pinky_sweep_now')) or (
                    self.private_requests is None and e.handler in (
                        'private_submit','private_status','pinky_obligations',
                        'pinky_policy','pinky_policy_update')):
                return 501,{'error':{'code':'NOT_IMPLEMENTED','operation':e.method+' '+e.path,'available':False}}
            result=self._invoke(e.handler,body,params,identity,token,loopback)
            status = 201 if e.handler in ('bootstrap_admin','bootstrap_begin','request_enrollment','approve_enrollment','issue_key') else 200
            if e.handler == 'root_register_admin' and result['status'] == 'REGISTERED':
                status = 201
            return status,result
        except SLHError as exc:
            return exc.status,{'error':{'code':exc.code}}
        except (ValueError,TypeError,KeyError):
            return 400,{'error':{'code':'INVALID_REQUEST'}}
        except Exception as exc:
            if method=='POST' and path=='/v1/local/seh/activate':
                # The deleted-application path can make remote changes before
                # an unexpected exception. Do not emit WSGI's non-JSON 500 page
                # or claim REFUSED/no mutation. Expose only a safe class name:
                # exception text may include a Coolify bearer credential.
                return 500,{'status':'INCOMPLETE',
                            'failed_stage':'resident_activation_unhandled',
                            'error_type':type(exc).__name__,
                            'remote_mutation':'UNKNOWN',
                            'outbound_tunnel_authenticated':False}
            raise

    def _invoke(self,op,b,p,ident,token,loopback):
        a=self.authority
        actor=ident['user_id'] if ident else None
        if op=='root_register_admin':return a.register_root_administrator(b,root_key=token)
        if op=='local_root_register_admin':
            if self.local_root_registration is None:
                raise SLHError('ROOT_REGISTRATION_UNAVAILABLE',503)
            return self.local_root_registration.register(b)
        if op=='bootstrap_status':return a.status()
        if op=='local_status':
            if self.local_status_provider is not None:
                return self.local_status_provider()
            from .local_status import local_status
            from .ports import DEFAULT_SLH_API_PORT
            return local_status(a, DEFAULT_SLH_API_PORT)
        if op=='bootstrap_begin':
            return a.begin_bootstrap(b,secret=b.get('bootstrap_secret') or token)
        if op=='bootstrap_stage_admin':
            return a.stage_bootstrap_administrator(p['id'],b,secret=b.get('bootstrap_secret') or token)
        if op=='bootstrap_transaction_status':
            return a.bootstrap_transaction_status(p['id'],secret=token)
        if op=='bootstrap_cancel':
            return a.cancel_bootstrap_transaction(p['id'],secret=b.get('bootstrap_secret') or token)
        if op=='bootstrap_activate_p256':
            return a.activate_bootstrap_without_totp(p['id'], secret=b.get('bootstrap_secret') or token,
                                                    explicit_defer=b.get('defer_totp') is True)
        if op.startswith('local_org_') or op.startswith('local_seh_') or op=='local_services':
            if self.organization_controller is None:
                raise SLHError('ORGANIZATION_CONTROLLER_UNAVAILABLE', 503)
            c=self.organization_controller
            if op=='local_services':return {'organization_service':c.status(),'local_service':'running'}
            if op=='local_org_config':return c.config()
            if op=='local_org_configure':return c.configure(b)
            if op=='local_org_reconfigure_enable':return c.reconfigure_and_enable(b)
            if op=='local_org_enable':return c.enable()
            if op=='local_org_disable':return c.disable()
            if op=='local_org_stop':return c.stop()
            if op=='local_org_restart':return c.restart()
            if op=='local_seh_activate':return c.activate_seh(
                execute=b.get('execute') is True,
                expected_generation=b.get('approve_generation'), token=token)
            if op=='local_seh_status':return c.seh_status()
            if op=='local_seh_disconnect':
                if b:
                    raise SLHError('INVALID_SEH_CONNECTION_OPERATION', 400)
                return c.disconnect_seh()
        if op=='bootstrap_admin':return a.bootstrap(b,loopback=loopback)
        if op=='capabilities':return {'schema':'main-computer.slh-capabilities.v1','operations':[
            {'method':e.method,'path':e.path,'status':e.state,'access':e.access} for e in ENDPOINTS]}
        if op=='admins':return {'admins':a.admin_directory()}
        if op=='request_enrollment':return a.enrollment_request(b)
        if op=='enrollment_status':
            row=next((r for r in a.queue() if r['id']==p['id']),None)
            if not row:raise SLHError('ENROLLMENT_NOT_FOUND',404)
            return {'request_id':p['id'],'status':row['status']}
        if op=='approve_enrollment':
            if 'one_time_code' in b:
                if set(b)!={'request_id','admin_identity','one_time_code'} or ident is not None:
                    raise SLHError('INVALID_APPROVAL_REQUEST',400)
                return a.approve_with_software_otp(b['request_id'],b['admin_identity'],b['one_time_code'])
            if set(b)-{'request_id','enrollment_key'}:
                raise SLHError('INVALID_APPROVAL_REQUEST',400)
            return a.approve(b.get('request_id'),admin_id=actor,
                             enrollment_key=b.get('enrollment_key'))
        if op=='challenge':return a.challenge(b.get('device_id'))
        if op=='verify':return a.verify_login(b)
        if op in ('private_submit','private_status'):
            if ident['role']!='requester':raise SLHError('REQUESTER_REQUIRED',403)
            if op=='private_submit':return self.private_requests.submit(ident,b)
            if b:raise SLHError('INVALID_PRIVATE_STATUS_REQUEST',400)
            return self.private_requests.get(ident,p['id'])
        if op in ('pinky_sweep_status','pinky_sweep_now'):
            if b:raise SLHError('INVALID_PINKY_SWEEP_REQUEST',400)
            return self.pinky_sweeper.status() if op=='pinky_sweep_status' else self.pinky_sweeper.sweep()
        if op in ('pinky_obligations','pinky_policy','pinky_policy_update'):
            if op == 'pinky_obligations':
                if b:raise SLHError('INVALID_PINKY_LEDGER_REQUEST',400)
                return self.private_requests.obligations()
            if op == 'pinky_policy':
                if b:raise SLHError('INVALID_PINKY_POLICY_REQUEST',400)
                return self.private_requests.policy()
            return self.private_requests.update_policy(b,actor)
        if op=='session':return {'active':True,'user_id':actor,'device_id':ident['device_id'],'role':ident['role']}
        if op=='logout':return a.logout(token)
        if op=='admin_status':return {'organization':a.status(),'policies':a.policy()}
        if op=='devices':return {'devices':a.devices()}
        if op=='device':
            item=next((d for d in a.devices() if d['id']==p['id']),None)
            if not item:raise SLHError('DEVICE_NOT_FOUND',404)
            return item
        if op=='edit_device':return a.update_device(p['id'],b,actor)
        if op=='revoke_device':return a.revoke_device(p['id'],actor)
        if op=='trash_devices':return {'devices':a.trash()}
        if op=='reactivate_device':
            if b:raise SLHError('INVALID_REACTIVATE_REQUEST')
            return a.reactivate_device(p['id'],actor)
        if op=='remove_device':
            if b != {'confirm':'REMOVE_DEVICE'}:raise SLHError('REMOVE_CONFIRMATION_REQUIRED',400)
            return a.remove_device(p['id'],actor)
        if op=='empty_trash':
            if b != {'confirm':'EMPTY_TRASH'}:raise SLHError('EMPTY_TRASH_CONFIRMATION_REQUIRED',400)
            return a.empty_trash(actor)
        if op=='users':return {'users':a.users()}
        if op=='enrollments':return {'enrollments':a.queue()}
        if op=='software_otp_status':
            if b:raise SLHError('INVALID_REQUEST',400)
            return a.software_otp_status(actor)
        if op=='revoke_software_otp':
            if b:raise SLHError('INVALID_REQUEST',400)
            return a.revoke_software_otp(actor)
        if op=='provision_software_otp':
            if set(b)!={'secret','code','service_fingerprint'} or b['service_fingerprint']!=a.service_fingerprint():
                raise SLHError('SOFTWARE_OTP_AUDIENCE_MISMATCH',403)
            return a.provision_software_otp(actor,ident['device_id'],b['secret'],b['code'])
        if op=='issue_key':return a.issue_key(p['id'],actor,ttl=b.get('ttl_seconds',300))
        if op=='inspect':return a.mark_inspected(p['id'],actor)
        if op=='deny':return a.deny(p['id'],actor)
        if op=='get_policy':return a.policy()
        if op=='change_policy':
            allowed={'physical_inspection_required','remove_trash_after_30_days'}
            if not b or set(b)-allowed or any(type(value) is not bool for value in b.values()):
                raise SLHError('INVALID_POLICY')
            return a.policy(b.get('physical_inspection_required'),actor,
                            remove_trash_after_30_days=b.get('remove_trash_after_30_days'))
        if op=='audit':return {'events':a.audit()}
        if op in ('org_wallets', 'org_credits', 'org_reconcile', 'org_transfer', 'org_portfolio', 'org_managed_transfer', 'org_transfer_status', 'org_managed_transfer_status'):
            if self.wallet_service is None:
                raise SLHError('ORG_WALLET_SERVICE_UNAVAILABLE', 503)
            if op == 'org_portfolio':
                return self.wallet_service.portfolio(b)
            if op == 'org_transfer_status':
                return self.wallet_service.transfer(b,status_only=True)
            if op == 'org_managed_transfer_status':
                return self.wallet_service.managed_transfer(b,status_only=True)
            if op == 'org_managed_transfer':
                return self.wallet_service.managed_transfer(b)
            if op == 'org_transfer':
                return self.wallet_service.transfer(b)
            if op == 'org_reconcile':
                if b:
                    raise SLHError('INVALID_WALLET_REQUEST')
                return self.wallet_service.reconcile()
            wallet = self.wallet_service.status()
            if op == 'org_wallets':
                return wallet
            return {'schema':'main-computer.slh-org-credit-view.v1',
                    'state':wallet['state'], 'reason':wallet.get('reason'),
                    'binding':wallet['binding'], 'balance':wallet['balance'],
                    'spendable_authorized':False}
        if op=='scheduler_policy':return SchedulerPolicyStore(a).get()
        if op=='set_scheduler_policy':
            return SchedulerPolicyStore(a).update(b.get('changes'),
                expected_revision=b.get('expected_revision'),actor=actor)
        if op=='scheduler_status':
            store=SchedulerPolicyStore(a)
            return {'policy':store.get(),'runtime':store.runtime_status(),
                    'credit_meter':'NOT_CONNECTED'}
        if op=='connections':return self.control.connection_catalog()
        raise SLHError('ENDPOINT_NOT_FOUND',404)

    def wsgi_app(self, environ, start_response):
        # Loopback-only server, no forwarded-address trust, no wildcard CORS.
        remote=environ.get('REMOTE_ADDR','')
        host=environ.get('HTTP_HOST','')
        bound_port=str(environ.get('SERVER_PORT',''))
        if remote not in ('127.0.0.1','::1') or host not in ('127.0.0.1:'+bound_port, 'localhost:'+bound_port):
            status,result=403,{'error':{'code':'LOCAL_TRANSPORT_ONLY'}}
        elif environ.get('HTTP_ORIGIN'):
            status,result=403,{'error':{'code':'CROSS_ORIGIN_DENIED'}}
        else:
            method=environ.get('REQUEST_METHOD','GET')
            try:
                length=int(environ.get('CONTENT_LENGTH','0') or 0)
            except (ValueError, TypeError):
                length=-1
            if length>131072 or length<0:
                status,result=413,{'error':{'code':'BODY_TOO_LARGE'}}
            elif length and environ.get('CONTENT_TYPE','').split(';')[0].strip()!='application/json':
                status,result=415,{'error':{'code':'JSON_REQUIRED'}}
            else:
                try:
                    raw_body=environ['wsgi.input'].read(length) if length else b''
                    body=json.loads(raw_body) if length else {}
                except (ValueError,UnicodeDecodeError):
                    body=None
                auth=environ.get('HTTP_AUTHORIZATION','')
                token=auth[7:] if auth.startswith('Bearer ') else ''
                path=environ.get('PATH_INFO','')
                if environ.get('QUERY_STRING'):
                    status,result=400,{'error':{'code':'LOCAL_QUERY_REFUSED'}}
                elif path.startswith('/v1/local/seh/deployment') and (
                        environ.get('HTTP_X_LMS_FORWARDED') or
                        environ.get('HTTP_X_LMS_SIGNATURE') or
                        environ.get('HTTP_X_LMS_TIMESTAMP') or
                        environ.get('HTTP_X_LMS_NONCE') or
                        environ.get('HTTP_X_LMS_PRINCIPAL')):
                    from .seh_lms_ipc import LMSForwardingError
                    try:
                        if self.seh_forward_admission is None:
                            raise LMSForwardingError('LMS_FORWARD_AUTH_REQUIRED',403)
                        raw = raw_body
                        verified_principal=self.seh_forward_admission.verify(method,path,raw,environ)
                        from .seh_lms_ipc import CURRENT_PRINCIPAL
                        scope=CURRENT_PRINCIPAL.set(verified_principal)
                        try:
                            status,result=self.call(method,path,body,token='',loopback=True)
                        finally:
                            CURRENT_PRINCIPAL.reset(scope)
                    except LMSForwardingError as exc:
                        status,result=exc.status,{'error':{'code':exc.code}}
                else:
                    status,result=self.call(method,path,body,token=token,loopback=True)
        raw=json.dumps(result,sort_keys=True).encode('utf-8')
        reasons={200:'OK',201:'Created',400:'Bad Request',401:'Unauthorized',403:'Forbidden',404:'Not Found',409:'Conflict',413:'Content Too Large',415:'Unsupported Media Type',500:'Internal Server Error',501:'Not Implemented',503:'Service Unavailable'}
        start_response(f'{status} {reasons.get(status,"Error")}',
                       [('Content-Type','application/json; charset=utf-8'),('Content-Length',str(len(raw))),
                        ('Cache-Control','no-store'),('X-Content-Type-Options','nosniff')])
        return [raw]
