"""CM03 native Email management authority. CM02 owns remote lifecycle.

Installation-owned registry and protected journals, no browser-held credentials.
Disposable CM02 campaigns are never adopted into the managed inventory.
"""
from __future__ import annotations

import re
import secrets
import threading
from pathlib import Path
from urllib.parse import urlsplit
from main_computer import mcel_email_rfc as r, mcel_email_coolify_deployment as d
from main_computer.mcel_email_coolify import registered_controller, discover
from main_computer.auth_bootstrap import _private_folder
from main_computer import gofer_service as g
from main_computer import mcel_email_task_lease as lease

LOCK = threading.RLock()
ACTIVE = set()
NETWORKS = ('mainnet', 'testnet', 'test', 'dev')

def require(ok, code):
    r.require(ok, 'EMAIL_RFC_CM03_' + code)


def safe_error(exc):
    code = str(exc) if isinstance(exc, g.GoferError) else ''
    return code if re.fullmatch(r'[A-Z][A-Z0-9_]{1,140}', code) else 'EMAIL_RFC_CM03_' + type(exc).__name__.upper()


def state_root(root):
    return Path(root) / 'runtime' / 'state'


def controllers(root):
    # Reuse the existing Mother verified registry reader/writer, not the SEH
    # deployment engine. No SEH selection or runtime state is modified.
    from tools.seh_control import identity as st
    try:
        _, binding, doc = st.read(state_root(root), 'mainnet')
        rows = [{'name': row['identity'], 'network': row['network'], 'url': row['url'] or ''}
                for row in st.sources(doc) if row['kind'] == 'network-controller' and row['enabled'] is True and row['network'] in NETWORKS]
        return {'ok': True, 'controllers': rows, 'generation': binding.binding.generation}
    except Exception:
        raise r.RFCError('EMAIL_RFC_CM03_CONTROLLER_REGISTRY_UNAVAILABLE') from None


def register(root, p):
    from tools.seh_control import identity as st
    name, network = p.get('name'), p.get('network')
    require(isinstance(name,str) and re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,116}', name) and network in NETWORKS, 'CONTROLLER_INVALID')
    generation = p.get('generation')
    require(type(generation) is int and generation > 0, 'GENERATION_REQUIRED')
    c = r.Coolify(p.get('url'), p.get('password'), registered_controller=True)
    require(c.management_transport != 'OPERATOR_ACCEPTED_HTTP' or p.get('confirm_http') is True, 'HTTP_CONFIRMATION_REQUIRED')
    try:
        # Registration only, CAS against the generation shown in the UI.
        st.mutate(state_root(root), network, generation, 'email-cm03-'+secrets.token_hex(12),
                  lambda doc, gen, base: st.register_coolify_controller(doc, network, name, {'url': c.url, 'api_token': c.token}))
    except Exception:
        raise r.RFCError('EMAIL_RFC_CM03_CONTROLLER_REGISTRATION_REFUSED') from None
    return controllers(root)


def client(root, host, network):
    url, token, hints, generation, net = registered_controller(state_root(root), network, host, secrets.token_hex(12))
    return r.Coolify(url, token, registered_controller=True), hints, generation, net


def journal(root, uid):
    j = d.Journal(root, uid)
    require(j.data is not None and j.data['plan'].get('managed') is True, 'MANAGED_SERVER_NOT_FOUND')
    return j


def journals(root):
    directory = _private_folder(g.private_state(root).parent / 'cm02-deployments')
    result = []
    for path in sorted(directory.glob('*.json')):
        if not d.OPID.fullmatch(path.stem): continue
        j = d.Journal(root, path.stem)
        if j.data and j.data['plan'].get('managed') is True and j.data['state'] != 'REMOVED': result.append(j)
    return result


def reconcile_task(root, j):
    """Persist interruption only after both cross-process locks are free.
    Reload under locks: never overwrite a newer journal from a stale projection.
    No remote mutation; callers must explicitly recover the operation.
    """
    if j.data.get('cm03_task', {}).get('state') != 'RUNNING':
        return j
    uid = j.data['plan']['operation_id']
    key = (str(Path(root).resolve()), uid)
    with LOCK:
        if key in ACTIVE:
            return j
        with lease.attempt(root, 'cm03-task-lock') as task:
            if task is None:
                return j
            with lease.attempt(root, 'cm02-lifecycle-lock') as lifecycle:
                if lifecycle is None:
                    return j
                current = journal(root, uid)
                receipt = current.data.get('cm03_task', {})
                if receipt.get('state') == 'RUNNING':
                    current.set(cm03_task={**receipt, 'state':'INTERRUPTED',
                                           'error':'EMAIL_RFC_CM03_WORKER_INTERRUPTED'})
                return current


def public(root, j):
    j = reconcile_task(root, j)
    p, data = j.data['plan'], j.data
    task = dict(data.get('cm03_task', {}))
    return {'id': p['operation_id'], 'name': p.get('display_name',p['domain']), 'domain': p['domain'], 'host': p['host'],
            'controller': p['controller'], 'network': p['network'], 'placement': p['placement'], 'ports': p['ports'], 'admin_port': p['admin_port'], 'mx_port': p.get('mx_port'),
            'tls_mode': p['tls_mode'], 'connection_host': d.connection_host(p),
            'state': data['state'], 'checks': dict(data['checks']), 'task': task,
            'bootstrap_email': p['initial_email'], 'authority': bool(data.get('admin_token')),
            'pending': {email: val['state'] for email,val in data.get('managed_mailboxes',{}).items()},
            'create_intent': data['create_intent'], 'delete_intent': data['delete_intent']}


def binding(root, j, *, prepared=False):
    p = j.data['plan']; c,hints,gen,net=client(root,p['controller'],p['network'])
    place=d.placement(c,hints,{k:p['placement'][k] for k in ('server_uuid','project_uuid','environment_uuid')})
    d.check_binding(j,p['controller'],net,gen,c.url,place,cleanup=not prepared)
    return c


def prepare(root,p,owner):
    c,hints,gen,net=client(root,p.get('controller'),p.get('network'))
    place=d.placement(c,hints,{k:p.get(k) or None for k in ('server_uuid','project_uuid','environment_uuid')})
    domain, host = p.get('domain',''),p.get('host','')
    target=r.Target(domain,host)
    name=p.get('name','')
    require(isinstance(name,str) and 0<len(name)<=100 and name.isprintable(), 'NAME_INVALID')
    server=c.request('GET','/servers/'+place['server_uuid'])
    require(isinstance(server,dict) and server.get('uuid')==place['server_uuid'], 'SERVER_UNVERIFIED')
    endpoint=server.get('ip')
    if server.get('name')=='localhost' and endpoint in (None,'localhost','127.0.0.1','::1','host.docker.internal'):
        endpoint=urlsplit(c.url).hostname
    require(isinstance(endpoint,str) and bool(endpoint),'SERVER_ENDPOINT_UNKNOWN')
    ip=d.resolved_ipv4(endpoint)
    ports={'imap':993,'tls':465,'starttls':587}
    mode=p.get('tls_mode','host-letsencrypt')
    require(mode in ('host-letsencrypt','fixture-ca'),'TLS_MODE_INVALID')
    if mode=='fixture-ca':
        # Explicit UI-only test choice; never reinterpret a production domain.
        match=re.fullmatch(r'cm02-([0-9a-f]{24})\.test',domain)
        require(match is not None and host=='mail.'+domain,'FIXTURE_DOMAIN_REQUIRED')
        plan=d.make_fixture_plan(c,match.group(1),p['controller'],net,gen,place,d.DEFAULT_PORTS)
        require(plan['domain']==domain and plan['host']==host and plan['target_ip']==ip,'FIXTURE_ENDPOINT_MISMATCH')
        plan.update(managed=True,scope='native disposable authenticated SMTP/IMAP; no public MX or port 25')
    else:
        plan=d.make_plan(secrets.token_hex(12),p['controller'],net,gen,c.url,place,target.domain,target.host,ip,ports,managed=True)
    plan['display_name']=name
    d.dns_preflight(plan);d.external_ports_free(plan);c.services()
    with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
        _, legacy=r.registry(root,owner)
        require(not any(x['domain']==domain or x['host']==host for x in legacy.values()),'MANAGED_SERVER_EXISTS')
        require(not any(x.data['plan']['domain']==domain or x.data['plan']['host']==host for x in journals(root)),'MANAGED_SERVER_EXISTS')
        j=d.Journal(root,plan['operation_id']);j.create(plan)
        j.check('registered-controller');j.check('placement');j.check('dns-preflight')
        return {'ok':True,'server':public(root,j)}


def admin(j):
    require(j.data['state']=='READY' and not j.data['delete_intent'] and bool(j.data.get('admin_token')), 'MAILBOX_AUTHORITY_UNAVAILABLE')
    return d.FixtureAdmin(j.data['plan'],j.data['admin_token'])


def connected(root,email):
    return any(x.get('email','').casefold()==email.casefold() for x in g.operation(root,{'action':'status'},local_only=True)['senders'].values())


def mailbox(root,j,action,email):
    p=j.data['plan'];r.address(email,p['domain']);a=admin(j)
    records=dict(j.data.get('managed_mailboxes',{})); previous=records.get(email)
    if action=='recover-mailbox':
        require(previous and previous['state']=='PENDING','MAILBOX_RECOVERY_NOT_REQUIRED')
        pw=previous['password']
    else:
        require(email!=p['initial_email'],'BOOTSTRAP_IDENTITY_RESERVED')
        require(not connected(root,email),'EXISTING_ENROLLMENT_UPDATE_REQUIRED')
        require(not previous or previous['state']=='ENROLLED','MAILBOX_OPERATION_REQUIRES_RECOVERY')
        observed=a.identities()
        require((email not in observed) if action=='create-mailbox' else (email in observed),'MAILBOX_MEMBERSHIP_MISMATCH')
        pw=r.new_password();records[email]={'state':'PENDING','password':pw};j.set(managed_mailboxes=records)
        # Intent persisted first. An uncertain write is never repeated.
        a.change('add' if action=='create-mailbox' else 'reset',email,pw)
    def witness():
        try:return email in a.identities() and d.login(p,email,pw)
        except (OSError, r.RFCError, d.imaplib.IMAP4.error,d.smtplib.SMTPException):return False
    d.poll(witness,90,'MANAGED_MAILBOX_READINESS_NOT_OBSERVED')
    records[email]={'state':'READY','password':pw};j.set(managed_mailboxes=records)
    j.check('mailbox-readiness')


def enroll(root,j,email,password):
    p=j.data['plan'];r.address(email,p['domain'])
    require(j.data['state']=='READY' and not j.data['delete_intent'],'SERVER_NOT_READY')
    observed=g.operation(root,{'action':'status'},local_only=True)['senders']
    matching=[aid for aid,value in observed.items() if value.get('email','').casefold()==email.casefold()]
    records=dict(j.data.get('managed_mailboxes',{})); entry=records.get(email,{})
    if entry.get('state')=='ENROLL_INTENT':
        # Reconcile an uncertain enrollment from a fresh inventory, never
        # submit it twice. The original pre-write account IDs are protected.
        require(len(matching)==1 and matching[0] not in entry.get('prior_ids',[]),'ENROLLMENT_UNCERTAIN_REFRESH')
        records[email]={'state':'ENROLLED'};j.set(managed_mailboxes=records)
        return {'ok':True,'account':matching[0]}
    require(not matching,'ALREADY_CONNECTED')
    # Existing mailbox with its user-supplied password remains a normal
    # connection. Managed generated credentials never leave the journal.
    if entry.get('state')=='READY': pw=entry['password']
    elif email==p['initial_email']: pw=j.data['password']
    else:
        require(entry.get('state') not in ('PENDING','ENROLL_INTENT') and isinstance(password,str) and bool(password),'MAILBOX_CREDENTIAL_REQUIRED');pw=password
    d.login(p,email,pw)
    # Journal the enrollment intent before calling Gofer. Never blindly retry
    # if a transport failure leaves its outcome uncertain.
    records[email]={'state':'ENROLL_INTENT','password':pw,'prior_ids':list(observed)};j.set(managed_mailboxes=records)
    target=r.Target(p['domain'],p['host'],imap_port=p['ports']['imap'],smtp_port=p['ports']['tls'])
    payload=target.enrollment(email,pw)
    payload.update(imap_host=d.connection_host(p),smtp_host=d.connection_host(p))
    result=g.operation(root,payload,local_only=True)
    require(result.get('ok') is True and bool(result.get('account')),'ENROLLMENT_UNVERIFIED')
    records[email]={'state':'ENROLLED'};j.set(managed_mailboxes=records)
    return {'ok':True,'account':result['account']}


def work(root,uid,action,email,confirmed,task_lease=None):
    key=(str(Path(root).resolve()),uid)
    try:
        with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
            j=journal(root,uid)
            try:
                require(not j.data.get('credential_change'),'CREDENTIAL_RECOVERY_REQUIRED')
                if action=='deploy':
                    c=binding(root,j,prepared=True);d.deploy(c,j,300,host_prerequisites_confirmed=confirmed)
                    d.roundtrip(j,300);admin(j).identities();j.check('mailbox-administration-ready')
                elif action=='recover':
                    c=binding(root,j)
                    require(j.data['create_intent'] and not j.data['delete_intent'],'RECOVERY_STATE_INVALID')
                    if not j.data['start_intent']:d.start(c,j,300)
                    else:d.status(c,j,300,wait_ready=True)
                    d.roundtrip(j,300);admin(j).identities();j.check('mailbox-administration-ready')
                elif action=='diagnostics':
                    c=binding(root,j);require(j.data['create_intent'],'NOT_DEPLOYED');d.status(c,j,60,wait_ready=True)
                    if j.data['state']=='READY' and j.data.get('admin_token'):admin(j).identities();j.check('mailbox-administration-ready')
                elif action=='undeploy':
                    # Do not remove a server behind an enrolled Gofer account.
                    if j.data['create_intent']:
                        addresses=g.operation(root,{'action':'status'},local_only=True)['senders'].values()
                        require(not any(x.get('email','').casefold().endswith('@'+j.data['plan']['domain']) for x in addresses),'DISCONNECT_HOSTED_ACCOUNTS_FIRST')
                        d.undeploy(binding(root,j),j,300)
                    else:j.set(state='REMOVED',password=None,admin_token=None)
                    j.set(managed_mailboxes={})
                elif action=='withdraw':
                    a=admin(j)
                    if not j.data.get('admin_withdraw_intent'):
                        j.set(admin_withdraw_intent=True);a.revoke()
                    a.rejected();j.set(admin_token=None)
                else:mailbox(root,j,action,email)
                j.set(cm03_task={'action':action,'state':'PASS'})
            except Exception as exc:
                j.set(cm03_task={'action':action,'state':'FAIL','error':safe_error(exc)})
    finally:
        with LOCK:
            ACTIVE.discard(key)
            if task_lease is not None: task_lease.close()


def operation(root,p,owner):
    require(isinstance(owner,str) and bool(owner),'OWNER_REQUIRED')
    action=p.get('action','').removeprefix('rfc-cm03-')
    if action=='controllers':return controllers(root)
    if action=='register':return register(root,p)
    if action=='discover':
        c,_,_,_=client(root,p.get('controller'),p.get('network'))
        return discover(c,project_uuid=p.get('project_uuid') or None)
    if action=='list':
        _,old=r.registry(root,owner)
        return {'ok':True,'servers':[public(root,j) for j in journals(root)],'legacy':[{'id':k,'domain':v['domain'],'host':v['host'],'state':v['state']} for k,v in old.items()]}
    if action=='prepare':return prepare(root,p,owner)
    uid=p.get('server_id');j=journal(root,uid)
    if action=='status':return {'ok':True,'server':public(root,j)}
    if action=='identities':
        values=admin(j).identities();return {'ok':True,'identities':sorted(values),'server':public(root,j)}
    key=(str(Path(root).resolve()),uid)
    with LOCK:
        require(not any(k[0]==key[0] for k in ACTIVE),'OPERATION_RUNNING')
        j=journal(root,uid)
        require(not j.data.get('credential_change'),'CREDENTIAL_RECOVERY_REQUIRED')
        if action=='enroll':
            # Synchronous enrollment, serialized against deployment/mailbox mutations.
            with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
                j=journal(root,uid)
                require(not j.data.get('credential_change'),'CREDENTIAL_RECOVERY_REQUIRED')
                return enroll(root,j,p.get('email'),p.get('password',''))
        require(action in ('deploy','recover','diagnostics','undeploy','withdraw','create-mailbox','reset-mailbox','recover-mailbox'),'ACTION_INVALID')
        email=p.get('email','');plan=j.data['plan']; confirmed=p.get('confirm') is True
        if action in ('deploy','undeploy','withdraw'):
            require(confirmed and p.get('confirmation')==plan['domain'],'EXACT_SERVER_CONFIRMATION_REQUIRED')
        if action in ('create-mailbox','reset-mailbox','recover-mailbox'):
            r.address(email,plan['domain']);require(p.get('confirmation')==email,'EXACT_MAILBOX_CONFIRMATION_REQUIRED')
        if action=='deploy':require(j.data['state']=='PREPARED' and not j.data['create_intent'],'DEPLOYMENT_ALREADY_ATTEMPTED')
        if action=='recover' and j.data['delete_intent']:raise r.RFCError('EMAIL_RFC_CM03_USE_UNDEPLOY_TO_RECONCILE')
        task_lease=lease.acquire(root,'cm03-task-lock')
        require(task_lease is not None,'OPERATION_RUNNING')
        try:
            # Serialize journal admission with the lifecycle and credential writers.
            with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
                j=journal(root,uid)
                require(not j.data.get('credential_change'),'CREDENTIAL_RECOVERY_REQUIRED')
                if action=='deploy':require(j.data['state']=='PREPARED' and not j.data['create_intent'],'DEPLOYMENT_ALREADY_ATTEMPTED')
                if action=='recover':require(not j.data['delete_intent'],'USE_UNDEPLOY_TO_RECONCILE')
                j.set(cm03_task={'action':action,'state':'RUNNING'})
            ACTIVE.add(key)
            try:
                threading.Thread(target=work,args=(root,uid,action,email,confirmed,task_lease),daemon=True).start()
            except Exception:
                ACTIVE.discard(key)
                with g._auth_lock(_private_folder(g.private_state(root).parent/'cm02-lifecycle-lock')/'lock'):
                    j=journal(root,uid);j.set(cm03_task={'action':action,'state':'INTERRUPTED'})
                raise
        except BaseException:
            task_lease.close();raise
        return {'ok':True,'server':public(root,j)}
