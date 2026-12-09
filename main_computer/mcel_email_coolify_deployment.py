"""CM02: Email-owned, journaled Coolify service lifecycle.

Service (raw Compose), not SEH's Git application: copy its prepare/execute,
placement, identity and reconciliation boundaries, not its service payload.
No SLH writes, no Gofer mutation, no guessed terminal endpoint.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import ipaddress
import json
import re
import shlex
import socket
import ssl
import imaplib
import smtplib
import subprocess
from email.message import EmailMessage
from email import policy
from email.parser import BytesParser
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from main_computer import gofer_service as g
from main_computer import mcel_email_rfc as r
from main_computer.auth_bootstrap import _private_folder, _protect, _replace_private, _load_json
from main_computer.mcel_email_coolify import discover, verify_project, verify_server, environments, select

SCHEMA = 'mcel.email.coolify-deployment.v1'
OPID = re.compile(r'[a-f0-9]{24}\Z')
SSH = re.compile(r'(?:[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}@)?[A-Za-z0-9][A-Za-z0-9_.-]{0,252}\Z')
DEFAULT_PORTS = {'imap': 19993, 'tls': 19465, 'starttls': 19587}
ADMIN_PORT = 19443


def require(ok, code):
    r.require(ok, 'EMAIL_RFC_CM02_' + code)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def rows(raw, key):
    if isinstance(raw, dict):
        raw = raw.get(key, raw.get('data'))
    require(isinstance(raw, list) and all(isinstance(x, dict) for x in raw), 'INVENTORY_INVALID')
    return raw


def exact(items, uid, name, kind):
    found = [x for x in items if (not uid or x['uuid'] == uid) and (not name or x['name'] == name)]
    require(len(found) == 1, kind + '_MISSING_OR_AMBIGUOUS')
    return found[0]


def placement(c, hints, selectors):
    """Same read-only sequence as CM01E, with Email-specific environment."""
    inv = discover(c)
    def selectors_for(kind):
        uid,name=selectors.get(kind+'_uuid'),selectors.get(kind+'_name')
        if uid or name: return uid,name
        uid,name=hints.get(kind+'_uuid'),hints.get(kind+'_name')
        if kind=='project' and not uid and not name: name=hints.get('project_name_hint') or 'My first project'
        return uid,name
    server = exact([x for x in inv['servers'] if x.get('is_usable') is not False and x.get('is_reachable') is not False], *selectors_for('server'), 'SERVER')
    project = exact(inv['projects'], *selectors_for('project'), 'PROJECT')
    verify_project(c, project)
    envs = environments(c, project['uuid'], inv['projects'])
    # Controller's SEH environment hints must not select the Email environment.
    env = exact(envs, selectors.get('environment_uuid'), selectors.get('environment_name') or (None if selectors.get('environment_uuid') else 'mail'), 'ENVIRONMENT')
    verify_server(c, server)
    detail = c.request('GET', '/projects/' + project['uuid'] + '/' + env['uuid'])
    require(isinstance(detail, dict) and detail.get('uuid') == env['uuid'] and detail.get('name') == env['name'] and type(detail.get('id')) is int and detail['id'] > 0, 'ENVIRONMENT_DETAIL_UNVERIFIED')
    return {'server_uuid': server['uuid'], 'project_uuid': project['uuid'], 'environment_uuid': env['uuid'],
            'environment_name': env['name'], 'environment_id': detail['id']}


def make_plan(opid, controller, network, generation, origin, place, domain, host, target_ip, ports, ssh_target=None, *, fixture_endpoint=None, managed=False):
    r.validated(opid, OPID, 'EMAIL_RFC_CM02_OPERATION_INVALID')
    t = r.Target(domain, host)
    require(not managed or fixture_endpoint is None, 'MANAGED_REQUIRES_PUBLIC_TLS')
    require(host == domain or host.endswith('.' + domain), 'HOST_DOMAIN_MISMATCH')
    if fixture_endpoint is None:
        require(not any(domain == x or domain.endswith('.'+x) for x in ('example.com','example.net','example.org','test','invalid','localhost','local')), 'REAL_DOMAIN_REQUIRED')
    else:
        require(domain == 'cm02-'+opid+'.test' and host == 'mail.'+domain and fixture_endpoint == urlsplit(origin).hostname, 'FIXTURE_ENDPOINT_INVALID')
    ip = ipaddress.ip_address(target_ip)
    require(ip.version == 4 and not (ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local), 'TARGET_IPV4_REQUIRED')
    require(set(ports) == set(DEFAULT_PORTS) and len(set(ports.values())) == 3 and all(type(p) is int and (1 if managed else 1024) <= p <= 65535 for p in ports.values()), 'DISPOSABLE_HIGH_PORTS_REQUIRED')
    if ssh_target is not None:
        r.validated(ssh_target, SSH, 'EMAIL_RFC_CM02_SSH_TARGET_INVALID')
    require(type(generation) is int, 'CONTROLLER_GENERATION_INVALID')
    marker = 'mc-rfc-' + opid
    return {'schema': SCHEMA, 'operation_id': opid, 'controller': controller, 'network': network,
            'controller_generation': generation, 'controller_origin_sha256': digest(origin),
            'placement': place, 'domain': t.domain, 'host': t.host, 'target_ip': str(ip), 'ports': dict(ports),
            'ssh_target': ssh_target, 'marker': marker, 'description': marker + (' managed CM03' if managed else ' disposable CM02'),
            'image': r.IMAGE, 'initial_email': 'cm02-' + opid + '@' + domain,
            'tls_mode': 'host-letsencrypt' if fixture_endpoint is None else 'fixture-ca',
            **({'fixture_endpoint': fixture_endpoint} if fixture_endpoint is not None else {}),
            'scope': 'managed SMTP/IMAP with port 25; public MX delivery not certified' if managed else 'disposable authenticated submission/IMAP; no public MX or port 25',
            **({'managed': True, 'admin_port': ADMIN_PORT, 'mx_port': 25} if managed else {})}


def resolved_ipv4(endpoint):
    try:
        ips = {x[4][0] for x in socket.getaddrinfo(endpoint, None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)}
    except OSError:
        require(False, 'MAIL_ENDPOINT_DNS_UNAVAILABLE')
    require(len(ips)==1 and ipaddress.ip_address(next(iter(ips))).version==4, 'MAIL_ENDPOINT_IPV4_AMBIGUOUS')
    return next(iter(ips))


def make_fixture_plan(c, opid, controller, network, generation, place, ports, ssh_target=None):
    # Registered controller's origin is usable as a fixture endpoint only for
    # its own local Docker server, never infer the address of another server.
    server = c.request('GET', '/servers/'+place['server_uuid'])
    require(isinstance(server,dict) and server.get('uuid')==place['server_uuid'] and server.get('name')=='localhost' and server.get('ip') in (None,'localhost','127.0.0.1','::1','host.docker.internal'), 'LOCAL_CONTROLLER_SERVER_REQUIRED')
    endpoint = urlsplit(c.url).hostname
    require(bool(endpoint), 'FIXTURE_ENDPOINT_INVALID')
    ip = resolved_ipv4(endpoint)
    domain = 'cm02-'+opid+'.test'
    plan = make_plan(opid,controller,network,generation,c.url,place,domain,'mail.'+domain,ip,ports,ssh_target,fixture_endpoint=endpoint)
    require(ADMIN_PORT not in ports.values(), 'ADMIN_PORT_CONFLICT')
    plan['admin_port'] = ADMIN_PORT
    return plan


def fixture_tls(plan):
    # Run-specific CA, only a single IP/hostname allowed. No system or Gofer
    # trust-store changes, and no CA signing key persists after generation.
    from datetime import datetime, timedelta, timezone
    from cryptography import x509
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    now=datetime.now(timezone.utc)
    ca=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    issuer=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'CM02 '+plan['operation_id'])])
    def base(subject,pub):
        return x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(pub).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(hours=1)).not_valid_after(now+timedelta(days=1))
    addr=ipaddress.ip_address(plan['target_ip']); host=plan['host']
    cacert=base(issuer,ca.public_key()).add_extension(x509.BasicConstraints(ca=True,path_length=0),True).add_extension(x509.NameConstraints(permitted_subtrees=[x509.IPAddress(ipaddress.ip_network(str(addr)+'/32')),x509.DNSName(host)],excluded_subtrees=None),True).add_extension(x509.KeyUsage(digital_signature=False,content_commitment=False,key_encipherment=False,data_encipherment=False,key_agreement=False,key_cert_sign=True,crl_sign=True,encipher_only=False,decipher_only=False),True).sign(ca,hashes.SHA256())
    cert=base(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,host)]),key.public_key()).add_extension(x509.SubjectAlternativeName([x509.IPAddress(addr),x509.DNSName(host)]),False).add_extension(x509.BasicConstraints(ca=False,path_length=None),True).add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),False).sign(ca,hashes.SHA256())
    pem=serialization.Encoding.PEM
    ca_pem=cacert.public_bytes(pem).decode('ascii')
    return ca_pem, {'cert':cert.public_bytes(pem).decode('ascii')+ca_pem,'key':key.private_bytes(pem,serialization.PrivateFormat.TraditionalOpenSSL,serialization.NoEncryption()).decode('ascii')}


def connection_host(p):
    return p['target_ip'] if p['tls_mode']=='fixture-ca' else p['host']


def tls_context(p):
    if p['tls_mode']!='fixture-ca': return ssl.create_default_context()
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_verify_locations(cadata=p['fixture_ca'])
    return ctx


class Journal:
    """Private state before every mutation; public projection excludes secrets."""
    def __init__(self, root, opid):
        r.validated(opid, OPID, 'EMAIL_RFC_CM02_OPERATION_INVALID')
        self.path = _private_folder(g.private_state(root).parent / 'cm02-deployments') / (opid + '.json')
        self.data = None
        if self.path.exists():
            _protect(self.path, directory=False)
            self.data = _load_json(self.path)
            require(self.data.get('schema') == SCHEMA and self.data.get('plan', {}).get('operation_id') == opid and self.data.get('plan_digest') == digest(self.data.get('plan')), 'JOURNAL_INVALID')

    def save(self):
        _replace_private(self.path, json.dumps(self.data, sort_keys=True).encode())

    def create(self, plan):
        require(self.data is None and not self.path.exists(), 'OPERATION_EXISTS')
        tls=None
        if plan['tls_mode']=='fixture-ca':
            plan=dict(plan); plan['fixture_ca'],tls=fixture_tls(plan)
        self.data = {'schema': SCHEMA, 'plan': plan, 'plan_digest': digest(plan), 'state': 'PREPARED', 'checks': {},
                     'password': r.new_password(), 'resource': None, 'create_intent': False, 'start_intent': False, 'delete_intent': False}
        if tls is not None: self.data['fixture_tls']=tls
        if plan.get('admin_port'):
            self.data.update(admin_token=r.new_password())
            if not plan.get('managed'): self.data['external_old']=r.new_password()
        self.data['compose_digest'] = digest(payload_for(self)['docker_compose_raw'])
        self.save()

    def set(self, **values):
        self.data.update(values)
        self.save()

    def check(self, key, status='PASS'):
        self.data['checks'][key] = status
        self.save()
        print('CM02', key, status, flush=True)

    def public(self):
        if self.data is None:
            return {}
        d = self.data
        # Explicit allowlist, not a dump of private journal or API responses.
        p = {k: v for k, v in d['plan'].items() if k not in ('ssh_target','fixture_ca')}
        return {'plan': p, 'plan_digest': d['plan_digest'], 'state': d['state'], 'resource': d['resource'],
                'checks': dict(d['checks']), 'create_intent': d['create_intent'], 'start_intent': d['start_intent'],
                'delete_intent': d['delete_intent'], 'mailbox_administration': d.get('mailbox_administration', 'NOT_CERTIFIED'),
                'docker_cleanup_witness': d.get('docker_cleanup_witness', 'NOT_CERTIFIED'),
                'roundtrip': {mode:d['checks'].get('roundtrip-'+mode,'NOT_CERTIFIED') for mode in ('tls','starttls')},
                'admin_phase': d.get('admin_phase','NOT_REQUESTED'),
                'admin_authority_withdrawal': d.get('admin_authority_withdrawal','NOT_CERTIFIED')}


def check_binding(j, controller, network, generation, origin, place, *, cleanup=False):
    p = j.data['plan']
    require((controller, network, digest(origin), place) == (p['controller'], p['network'], p['controller_origin_sha256'], p['placement']), 'PREPARED_PLACEMENT_CHANGED')
    # A changed Mother generation must not authorize deployment from a stale plan.
    # Status/cleanup may re-resolve a rotated credential, but still verify exact placement.
    if not cleanup:
        require(generation == p['controller_generation'], 'CONTROLLER_GENERATION_CHANGED')


def dns_preflight(p):
    if p['tls_mode']=='fixture-ca':
        require(resolved_ipv4(p['fixture_endpoint'])==p['target_ip'], 'MAIL_ENDPOINT_CHANGED')
        return
    try:
        ips = {x[4][0] for x in socket.getaddrinfo(p['host'], None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)}
    except OSError:
        require(False, 'MAIL_HOST_DNS_UNAVAILABLE')
    require(ips == {p['target_ip']}, 'MAIL_HOST_DNS_TARGET_MISMATCH')


def external_ports_free(p):
    for port in [*p['ports'].values(), *([p['admin_port']] if p.get('admin_port') else []), *([p['mx_port']] if p.get('mx_port') else [])]:
        try:
            with socket.create_connection((p['target_ip'], port), timeout=3):
                require(False, 'MAIL_PORT_REACHABLE_ALREADY')
        except ConnectionRefusedError:
            continue
        except OSError:
            # Firewall timeout cannot establish absence, nor can an external probe
            # prove host bind availability. The operator or SSH must verify it.
            continue


class SSHAdmin:
    """Optional existing OpenSSH trust path; no new credential or host-key trust."""
    def __init__(self, target):
        self.target = r.validated(target, SSH, 'EMAIL_RFC_CM02_SSH_TARGET_INVALID')

    def execute(self, argv):
        try:
            result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=10',
                                     self.target, shlex.join(argv)], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=45)
        except (OSError, subprocess.TimeoutExpired):
            require(False, 'SSH_UNAVAILABLE')
        require(result.returncode == 0, 'SSH_COMMAND_UNVERIFIED')
        return result.stdout

    def preflight(self, p):
        # Do not assume that a controller's localhost is reachable by SSH.
        # Explicit SSH target is operator-selected; DNS/IP check is independent.
        output = self.execute(['ss', '-H', '-ltn', '( ' + ' or '.join('sport = :'+str(x) for x in [*p['ports'].values(), *([p['admin_port']] if p.get('admin_port') else [])]) + ' )'])
        require(not output.strip(), 'MAIL_HOST_PORT_OCCUPIED')
        for name in (() if p['tls_mode']=='fixture-ca' else ('fullchain.pem','privkey.pem')):
            self.execute(['test', '-r', '/etc/letsencrypt/live/'+p['host']+'/'+name])
        self.execute(['docker','info','--format','{{.ServerVersion}}'])

    def container(self, p):
        out = self.execute(['docker','ps','--no-trunc','--filter','label='+r.LABEL+'='+p['marker'],'--format','{{.ID}}']).split()
        require(len(out) == 1 and re.fullmatch(r'[a-f0-9]{64}', out[0]), 'SSH_MAIL_CONTAINER_UNVERIFIED')
        return out[0]

    def mail_admin(self, p):
        cid=self.container(p)
        raw=json.loads(self.execute(['docker','inspect',cid]))
        require(isinstance(raw,list) and len(raw)==1 and raw[0].get('Id')==cid and raw[0].get('Config',{}).get('Image')==p['image'] and raw[0].get('Config',{}).get('Hostname')==p['host'] and raw[0].get('Config',{}).get('Labels',{}).get(r.LABEL)==p['marker'],'SSH_MAIL_CONTAINER_IDENTITY_UNVERIFIED')
        def execute_bound(argv):
            require(self.container(p)==cid,'SSH_MAIL_CONTAINER_CHANGED')
            return self.execute(['docker','exec',cid,*argv])
        return r.MailAdmin(r.Target(p['domain'],p['host']), execute_bound)

    def absent(self, p):
        for args in [('ps','-aq'),('volume','ls','-q'),('network','ls','-q')]:
            for label in (p['marker'], p['marker']+'-bootstrap', p['marker']+'-admin'):
                if self.execute(['docker',*args,'--filter','label='+r.LABEL+'='+label]).strip():
                    return False
        return True


def spec_for(j):
    p = j.data['plan']
    spec = r.compose(r.Target(p['domain'], p['host']), p['marker'], initial_email=p['initial_email'], initial_hash=r.password_hash(j.data['password'], salt=p['operation_id'][:16]))
    # Dedicated authenticated test endpoints; do not take over an incumbent mail
    # server, public MX, or port 25. Same DMS image, volumes and TLS policy.
    ports = p['ports']
    spec['services']['mailserver']['ports'] = [*(['25:25'] if p.get('mx_port') else []), f"{ports['tls']}:465", f"{ports['starttls']}:587", f"{ports['imap']}:993"]
    # Avoid mounting all host certificates into a disposable service.
    svc = spec['services']['mailserver']
    svc['volumes'].remove('/etc/letsencrypt:/etc/letsencrypt:ro')
    if p['tls_mode']=='fixture-ca':
        # Reuse the DMS bootstrap and an isolated named TLS volume. No host
        # certificate paths, arbitrary host shell, or public DNS prerequisites.
        tls=j.data['fixture_tls']; spec['volumes']['fixture-tls']={'labels':{r.LABEL:p['marker']}}
        svc['volumes'].append('fixture-tls:/mc-tls:ro')
        svc['environment'].update(SSL_TYPE='manual',SSL_CERT_PATH='/mc-tls/cert.pem',SSL_KEY_PATH='/mc-tls/key.pem')
        bootstrap=spec['services']['bootstrap'];bootstrap['volumes'].append('fixture-tls:/mc-tls')
        bootstrap['entrypoint'][2]+='; printf \"%s\" \"$$2\" | base64 -d > /mc-tls/cert.pem; printf \"%s\" \"$$3\" | base64 -d > /mc-tls/key.pem'
        bootstrap['entrypoint'] += [base64.b64encode(tls[k].encode()).decode() for k in ('cert','key')]
        if p.get('admin_port'):
            # CM04 native disposable mode uses the same domain-scoped sidecar
            # as persistent CM03; retain CM02B's original three-identity fixture.
            if p.get('managed'):
                admin_env={'MC_INITIAL':p['initial_email'],'MC_DOMAIN':p['domain']}
            else:
                external, created = admin_addresses(p)
                bootstrap['entrypoint'][4] += '\n' + (external+'|'+r.password_hash(j.data['external_old'],salt=p['operation_id'][8:24])).replace('$','$$')
                admin_env={'MC_INITIAL':p['initial_email'],'MC_EXTERNAL':external,'MC_CREATED':created}
            code=base64.b64encode(Path(__file__).with_name('mcel_email_mailbox_admin_service.py').read_bytes()).decode('ascii')
            spec['services']['mail-admin'] = {
                'image':'python:3.12-slim', 'entrypoint':['python','-B','-c','import base64;exec(compile(base64.b64decode(\"'+code+'\"),\"mailbox_admin\",\"exec\"))'],
                'environment':{**admin_env,'MC_TOKEN_SHA256':hashlib.sha256(j.data['admin_token'].encode()).hexdigest()},
                'volumes':['config:/tmp/docker-mailserver','fixture-tls:/mc-tls:ro'],
                'ports':[str(p['admin_port'])+':8443'], 'labels':{r.LABEL:p['marker']+'-admin'},
                'depends_on':{'bootstrap':{'condition':'service_completed_successfully'}},
                'restart':'unless-stopped','read_only':True,'cap_drop':['ALL'],'security_opt':['no-new-privileges:true'],
            }
        return spec
    svc['volumes'] += [f"/etc/letsencrypt/live/{p['host']}:/etc/letsencrypt/live/{p['host']}:ro",
                       f"/etc/letsencrypt/archive/{p['host']}:/etc/letsencrypt/archive/{p['host']}:ro"]
    # Require an already provisioned certificate, not a silently created empty bind.
    svc['volumes'] = [({'type':'bind','source':x.split(':')[0],'target':x.split(':')[1], 'read_only':True, 'bind':{'create_host_path':False}} if isinstance(x,str) and x.startswith('/etc/letsencrypt/') else x) for x in svc['volumes']]
    if p.get('managed'):
        # Same narrowly scoped service as CM02B, using a real certificate and
        # domain-wide identities instead of disposable fixture addresses.
        code=base64.b64encode(Path(__file__).with_name('mcel_email_mailbox_admin_service.py').read_bytes()).decode('ascii')
        spec['services']['mail-admin']={
            'image':'python:3.12-slim','entrypoint':['python','-B','-c','import base64;exec(compile(base64.b64decode("'+code+'"),"mailbox_admin","exec"))'],
            'environment':{'MC_INITIAL':p['initial_email'],'MC_DOMAIN':p['domain'],'MC_TOKEN_SHA256':hashlib.sha256(j.data['admin_token'].encode()).hexdigest(),
                           'MC_CERT_PATH':'/etc/letsencrypt/live/'+p['host']+'/fullchain.pem','MC_KEY_PATH':'/etc/letsencrypt/live/'+p['host']+'/privkey.pem'},
            'volumes':['config:/tmp/docker-mailserver',*[v for v in svc['volumes'] if isinstance(v,dict)]],
            'ports':[str(p['admin_port'])+':8443'],'labels':{r.LABEL:p['marker']+'-admin'},
            'depends_on':{'bootstrap':{'condition':'service_completed_successfully'}},'restart':'unless-stopped','read_only':True,
            'cap_drop':['ALL'],'security_opt':['no-new-privileges:true']}
    return spec


def payload_for(j):
    p = j.data['plan']; place = p['placement']
    return {'project_uuid': place['project_uuid'], 'environment_uuid': place['environment_uuid'], 'environment_name': place['environment_name'],
            'server_uuid': place['server_uuid'], 'name': p['marker'], 'description': p['description'],
            'docker_compose_raw': base64.b64encode(json.dumps(spec_for(j)).encode()).decode(), 'instant_deploy': False, 'connect_to_docker_network': False}


def matching(c, j):
    p = j.data['plan']
    found = [x for x in c.services() if x.get('name') == p['marker']]
    require(len(found) <= 1, 'SERVICE_AMBIGUOUS')
    if not found:
        return None
    rid = r.validated(found[0].get('uuid'), r.UUID, 'EMAIL_RFC_CM02_SERVICE_UUID_INVALID')
    require(not j.data['resource'] or j.data['resource'] == rid, 'SERVICE_UUID_CHANGED')
    item = c.request('GET', '/services/' + rid)
    require(isinstance(item, dict) and item.get('uuid') == rid and item.get('name') == p['marker'] and item.get('description') == p['description'], 'SERVICE_OWNERSHIP_UNVERIFIED')
    place = p['placement']
    require(type(item.get('environment_id')) is int and item['environment_id'] == place['environment_id'], 'SERVICE_ENVIRONMENT_UNVERIFIED')
    for key in ('server_uuid','project_uuid','environment_uuid'):
        require(not item.get(key) or item[key] == place[key], 'SERVICE_PLACEMENT_MISMATCH')
    hosted = rows(c.request('GET','/servers/'+place['server_uuid']+'/resources'), 'resources')
    require(sum(x.get('uuid') == rid for x in hosted) == 1, 'SERVICE_SERVER_UNVERIFIED')
    return item


def poll(fn, timeout, code):
    deadline = time.monotonic() + timeout
    while True:
        value = fn()
        if value:
            return value
        require(time.monotonic() < deadline, code)
        time.sleep(min(3, max(0, deadline-time.monotonic())))


def observe_owned(c, j, timeout):
    # API may take time to project a new resource. Do not retry creation.
    item = poll(lambda: matching(c,j), timeout, 'SERVICE_NOT_OBSERVED')
    j.set(resource=item['uuid'])
    return item


def login(p, email, password):
    # Connect by certified hostname; standard trust store + hostname checks.
    dns_preflight(p)
    ctx = tls_context(p); ports = p['ports']; host = connection_host(p)
    with imaplib.IMAP4_SSL(host, ports['imap'], ssl_context=ctx, timeout=10) as conn:
        require(conn.login(email,password)[0]=='OK' and conn.noop()[0]=='OK','IMAP_AUTH_UNVERIFIED')
    with smtplib.SMTP_SSL(host, ports['tls'], context=ctx, timeout=10) as conn:
        conn.login(email,password); require(conn.noop()[0]==250,'SMTP_TLS_UNVERIFIED')
    with smtplib.SMTP(host, ports['starttls'], timeout=10) as conn:
        conn.ehlo(); conn.starttls(context=ctx); conn.ehlo(); conn.login(email,password)
        require(conn.noop()[0]==250,'SMTP_STARTTLS_UNVERIFIED')
    return True


def observe_ready(c,j,timeout):
    p = j.data['plan']
    def observe():
        item = matching(c,j)
        if item is None:
            return False
        try:
            return login(p,p['initial_email'],j.data['password'])
        except (OSError, imaplib.IMAP4.error, smtplib.SMTPException):
            return False
    poll(observe, timeout, 'SMTP_IMAP_TLS_READINESS_NOT_OBSERVED')
    j.check('smtp-imap-tls-readiness')
    j.set(state='READY')
    if p['ssh_target']:
        SSHAdmin(p['ssh_target']).mail_admin(p)
        j.set(ssh_container_verified=True)
        j.check('ssh-fixture-container-identity')


def start(c,j,timeout):
    require(not j.data['start_intent'], 'START_ALREADY_ATTEMPTED_OBSERVE_ONLY')
    item = observe_owned(c,j,timeout)
    j.check('resource-placement')
    p=j.data['plan'];dns_preflight(p);external_ports_free(p)
    if p['ssh_target']:SSHAdmin(p['ssh_target']).preflight(p)
    j.set(start_intent=True, state='START_INTENT')
    # SEH's prepare/execute/verify lifecycle, using the documented Service
    # start operation rather than the Git Application deployment endpoint.
    c.request('POST','/services/'+item['uuid']+'/start')
    j.set(state='START_ACKNOWLEDGED')
    j.check('deployment-request')
    observe_ready(c,j,timeout)


def deploy(c,j,timeout,*,host_prerequisites_confirmed=False):
    require(j.data['state']=='PREPARED' and not j.data['create_intent'], 'CREATE_ALREADY_ATTEMPTED_USE_STATUS')
    p = j.data['plan']
    dns_preflight(p); external_ports_free(p)
    if p['ssh_target']:
        SSHAdmin(p['ssh_target']).preflight(p)
        j.check('host-port-and-cert-file-preflight')
    elif p['tls_mode']=='fixture-ca':
        # Only dedicated ports are requested; Docker refuses conflicts. An
        # external negative probe cannot prove bind availability or firewall.
        j.check('host-port-and-cert-file-preflight','FIXTURE_CA_NO_HOST_CERT_REQUIRED')
    else:
        require(host_prerequisites_confirmed,'HOST_PORT_CERT_AND_FIREWALL_CONFIRMATION_REQUIRED')
        j.check('host-port-and-cert-file-preflight','OPERATOR_CONFIRMED_NOT_INDEPENDENT')
    require(not any(x.get('name') == p['marker'] for x in c.services()), 'PREEXISTING_SERVICE')
    j.check('dns-and-external-port-preflight')
    body = payload_for(j)
    require(digest(body['docker_compose_raw']) == j.data['compose_digest'], 'PREPARED_COMPOSE_CHANGED')
    j.set(create_intent=True,state='CREATE_INTENT')
    result = c.request('POST','/services',body)
    rid = r.validated(result.get('uuid') if isinstance(result,dict) else None,r.UUID,'EMAIL_RFC_CM02_CREATE_RESPONSE_UNVERIFIED')
    j.set(resource=rid,state='CREATE_ACKNOWLEDGED')
    j.check('service-create')
    start(c,j,timeout)


def status(c,j,timeout,*,wait_ready=False):
    if not j.data['create_intent']:
        return
    if j.data['delete_intent']:
        verify_deleted(c,j,timeout)
        return
    item=observe_owned(c,j,timeout)
    j.check('resource-placement')
    if j.data['start_intent'] and wait_ready:
        observe_ready(c,j,timeout)
    elif not j.data['start_intent']:
        j.set(state='CREATED_NOT_STARTED')
    else:
        # Never regress a confirmed ready state or imply current readiness from
        # a Coolify response alone. No mutation is performed by status.
        j.check('resource-observed')


def verify_deleted(c,j,timeout):
    rid=j.data['resource']; require(bool(rid),'DELETE_UUID_MISSING')
    def absent():
        if c.request('GET','/services/'+rid,missing=True) is not None:return False
        if any(x.get('uuid')==rid or x.get('name')==j.data['plan']['marker'] for x in c.services()):return False
        hosted=rows(c.request('GET','/servers/'+j.data['plan']['placement']['server_uuid']+'/resources'),'resources')
        return not any(x.get('uuid')==rid for x in hosted)
    poll(absent,timeout,'COOLIFY_RESOURCE_REMAINS')
    j.check('coolify-resource-absent')
    if j.data.get('ssh_container_verified'):
        poll(lambda:SSHAdmin(j.data['plan']['ssh_target']).absent(j.data['plan']),timeout,'DOCKER_FIXTURE_RESOURCES_REMAIN')
        j.set(docker_cleanup_witness='VERIFIED')
    j.set(state='REMOVED',password=None,admin_old=None,admin_new=None,fixture_tls=None,admin_token=None,external_old=None,created_password=None)


def undeploy(c,j,timeout):
    require(j.data['create_intent'], 'NO_REMOTE_RESOURCE_ATTEMPTED')
    if j.data['delete_intent']:
        return verify_deleted(c,j,timeout)
    item=observe_owned(c,j,timeout)
    j.set(delete_intent=True,state='DELETE_INTENT')
    # Never delete shared networks or trigger host-wide docker prune. Only
    # the fixture's own volumes/configuration are authorized by this operation.
    c.request('DELETE','/services/'+item['uuid']+'?'+urlencode({'delete_volumes':'true','delete_configurations':'true','delete_connected_networks':'false','docker_cleanup':'false'}))
    j.check('delete-request')
    verify_deleted(c,j,timeout)


def ssh_admin_check(j, timeout):
    """Optional independent mailbox-admin proof, not a Gofer enrollment.

    Never replay an uncertain mutation. Existing production account state is
    not touched: the only allowed second identity is the run-owned address.
    """
    p = j.data['plan']; require(j.data['state']=='READY' and p['ssh_target'], 'READY_SSH_AUTHORITY_REQUIRED')
    require(not j.data.get('admin_intent'), 'ADMIN_ALREADY_ATTEMPTED_RECONCILE_MANUALLY')
    admin = SSHAdmin(p['ssh_target']).mail_admin(p)
    email = 'cm02-reset-'+p['operation_id']+'@'+p['domain']; old=r.new_password(); new=r.new_password()
    require(admin.identities()=={p['initial_email']}, 'ADMIN_UNEXPECTED_IDENTITIES')
    j.set(admin_intent=True, admin_phase='CREATE_INTENT', admin_email=email, admin_old=old, admin_new=new)
    admin.add(email,old)
    def auth(pw):
        try: return login(p,email,pw)
        except (OSError,imaplib.IMAP4.error,smtplib.SMTPException): return False
    poll(lambda:auth(old),timeout,'ADMIN_NEW_MAILBOX_NOT_READY')
    j.check('admin-create-mailbox')
    # Preserve a real delivered message across the reset, not just an account row.
    j.set(admin_phase='MESSAGE_INTENT')
    mid='<cm02-reset-'+p['operation_id']+'@'+p['domain']+'>'
    body='CM02 reset witness '+p['operation_id']
    send_fixture(p,p['initial_email'],j.data['password'],email,'tls',mid,body)
    poll(lambda:mail_witness(p,email,old,mid,body),timeout,'ADMIN_CONTROL_DELIVERY_NOT_OBSERVED')
    j.check('admin-mail-before-reset')
    j.set(admin_phase='RESET_INTENT')
    admin.reset(email,new)
    poll(lambda:auth(new),timeout,'ADMIN_REPLACEMENT_NOT_READY')
    old_credential_rejected(p,email,old)
    poll(lambda:mail_witness(p,email,new,mid,body),timeout,'ADMIN_MAIL_PRESERVATION_UNVERIFIED')
    j.check('admin-mail-preserved-after-reset')
    require(admin.identities()=={p['initial_email'],email},'ADMIN_IDENTITY_SET_CHANGED')
    login(p,p['initial_email'],j.data['password'])
    j.check('admin-reset-old-rejected-and-control-preserved')
    j.set(admin_phase='VERIFIED',mailbox_administration='PASS_TESTED_IDENTITIES',admin_old=None,admin_new=None)



def old_credential_rejected(p,email,old):
    # Negative proof must be actual authentication rejection, not timeout/TLS failure.
    ctx=tls_context(p); host=connection_host(p); ports=p['ports']
    with imaplib.IMAP4_SSL(host,ports['imap'],ssl_context=ctx,timeout=10) as conn:
        try: conn.login(email,old)
        except imaplib.IMAP4.error as exc:
            require('AUTHENTICATIONFAILED' in str(exc).upper() or 'AUTHENTICATION FAILED' in str(exc).upper(),'ADMIN_OLD_IMAP_REJECTION_UNVERIFIED')
        else: require(False,'ADMIN_OLD_IMAP_CREDENTIAL_ACCEPTED')
    for mode in ('tls','starttls'):
        conn=smtplib.SMTP_SSL(host,ports[mode],context=ctx,timeout=10) if mode=='tls' else smtplib.SMTP(host,ports[mode],timeout=10)
        with conn:
            if mode=='starttls': conn.ehlo();conn.starttls(context=ctx);conn.ehlo()
            try: conn.login(email,old)
            except smtplib.SMTPAuthenticationError as exc: require(exc.smtp_code in (534,535),'ADMIN_OLD_SMTP_REJECTION_UNVERIFIED')
            else: require(False,'ADMIN_OLD_SMTP_CREDENTIAL_ACCEPTED')



def admin_addresses(p):
    return ('cm02-external-'+p['operation_id']+'@'+p['domain'],
            'cm02-created-'+p['operation_id']+'@'+p['domain'])


class FixtureAdmin:
    """Exact deployment endpoint, CA-bound TLS, no redirects or shell."""
    def __init__(self,p,token):
        self.p,self.token=p,token

    def request(self,action,body=None,*,denied=False):
        require(action in ('identities','add','reset','revoke'),'ADMIN_ACTION_INVALID')
        dns_preflight(self.p)
        conn=http.client.HTTPSConnection(connection_host(self.p),self.p['admin_port'],context=tls_context(self.p),timeout=10)
        try:
            conn.request('POST','/'+action,body=json.dumps(body or {}),headers={'Authorization':'Bearer '+self.token,'Content-Type':'application/json','Connection':'close'})
            resp=conn.getresponse(); raw=resp.read(65537)
            require(len(raw)<=65536,'ADMIN_RESPONSE_TOO_LARGE')
            require(resp.status==(403 if denied else 200),'ADMIN_HTTP_'+str(resp.status))
            data=json.loads(raw);require(isinstance(data,dict),'ADMIN_RESPONSE_INVALID')
            if denied: require(data=={'error':'AUTHORITY_REFUSED'},'ADMIN_REVOCATION_UNVERIFIED')
            return data
        finally: conn.close()

    def identities(self):
        result=self.request('identities').get('identities')
        require(isinstance(result,list) and all(isinstance(x,str) and r.ADDRESS.fullmatch(x) for x in result) and len(set(result))==len(result),'ADMIN_INVENTORY_INVALID')
        return set(result)

    def change(self,action,email,password):
        r.address(email,self.p['domain'])
        require(self.request(action,{'email':email,'hash':r.password_hash(password)})=={'changed':True},'ADMIN_MUTATION_UNVERIFIED')

    def add(self,email,password): self.change('add',email,password)
    def reset(self,email,password): self.change('reset',email,password)
    def revoke(self): require(self.request('revoke')=={'revoked':True},'ADMIN_REVOCATION_UNVERIFIED')
    def rejected(self): self.request('identities',denied=True)


def admin_check(j,timeout):
    p=j.data['plan']
    if not p.get('admin_port'):
        return ssh_admin_check(j,timeout)
    require(j.data['state']=='READY','READY_REQUIRED')
    require(not j.data.get('admin_intent'),'ADMIN_ALREADY_ATTEMPTED_RECONCILE_MANUALLY')
    initial=p['initial_email']; external,created=admin_addresses(p)
    old=j.data['external_old']; new=r.new_password(); created_pw=r.new_password()
    admin=FixtureAdmin(p,j.data['admin_token'])
    def inventory_ready():
        try: return admin.identities()=={initial,external}
        except (OSError,http.client.HTTPException): return False
        except r.RFCError as exc:
            if str(exc)=='EMAIL_RFC_CM02_ADMIN_HTTP_503':return False
            raise
    poll(inventory_ready,timeout,'ADMIN_INVENTORY_NOT_READY')
    j.check('admin-discover-independent-identities')
    # Confirm the independent credential before invoking the administrative API.
    def auth(email,pw):
        try:return login(p,email,pw)
        except (OSError,imaplib.IMAP4.error,smtplib.SMTPException):return False
    poll(lambda:auth(external,old),timeout,'ADMIN_EXTERNAL_MAILBOX_NOT_READY')
    j.check('admin-independent-old-credential')
    # Wrong administrative token must fail without mutating anything.
    FixtureAdmin(p,r.new_password()).rejected()
    j.check('admin-unrelated-token-rejected')
    j.set(admin_intent=True,admin_phase='CREATE_INTENT',admin_new=new,created_password=created_pw)
    admin.add(created,created_pw)
    require(admin.identities()=={initial,external,created},'ADMIN_IDENTITY_SET_CHANGED')
    poll(lambda:auth(created,created_pw),timeout,'ADMIN_CREATED_MAILBOX_NOT_READY')
    j.check('admin-create-mailbox')
    mid='<cm02-reset-'+p['operation_id']+'@'+p['domain']+'>';body='CM02 reset witness '+p['operation_id']
    j.set(admin_phase='MESSAGE_INTENT')
    send_fixture(p,initial,j.data['password'],external,'tls',mid,body)
    poll(lambda:mail_witness(p,external,old,mid,body),timeout,'ADMIN_CONTROL_DELIVERY_NOT_OBSERVED')
    j.check('admin-mail-before-reset')
    j.set(admin_phase='RESET_INTENT')
    admin.reset(external,new)  # Only the replacement hash crosses the admin boundary.
    poll(lambda:auth(external,new),timeout,'ADMIN_REPLACEMENT_NOT_READY')
    old_credential_rejected(p,external,old)
    j.check('admin-old-credential-rejected')
    poll(lambda:mail_witness(p,external,new,mid,body),timeout,'ADMIN_MAIL_PRESERVATION_UNVERIFIED')
    j.check('admin-mail-preserved-after-reset')
    require(admin.identities()=={initial,external,created},'ADMIN_IDENTITY_SET_CHANGED')
    login(p,initial,j.data['password']);login(p,created,created_pw)
    j.check('admin-reset-unrelated-identities-preserved')
    j.set(admin_phase='REVOKE_INTENT')
    admin.revoke();admin.rejected()
    j.check('admin-token-withdrawal')
    j.set(admin_authority_withdrawal='PASS_TESTED_MAILBOX_ADMIN_TOKEN',admin_phase='POST_REVOCATION_MESSAGE_INTENT')
    # Fresh sessions, and actual cross-mailbox delivery in both directions.
    for sender,pw,recipient,rpw,mode in ((external,new,created,created_pw,'tls'),(created,created_pw,external,new,'starttls')):
        mid2='<cm02-after-revoke-'+mode+'-'+p['operation_id']+'@'+p['domain']+'>';body2='CM02 independent '+mode+' '+p['operation_id']
        send_fixture(p,sender,pw,recipient,mode,mid2,body2)
        poll(lambda:mail_witness(p,recipient,rpw,mid2,body2),timeout,'ADMIN_POST_WITHDRAWAL_DELIVERY_UNVERIFIED')
        j.check('admin-withdrawal-roundtrip-'+mode)
    admin.rejected()
    j.set(admin_phase='VERIFIED',mailbox_administration='PASS_TESTED_IDENTITIES',admin_new=None,external_old=None,created_password=None,admin_token=None)

def send_fixture(p,sender,password,recipient,mode,mid,body):
    dns_preflight(p)
    msg=EmailMessage();msg['From']=sender;msg['To']=recipient;msg['Subject']='CM02 disposable '+p['operation_id'];msg['Message-ID']=mid;msg.set_content(body)
    ctx=tls_context(p);host=connection_host(p);port=p['ports'][mode]
    conn=smtplib.SMTP_SSL(host,port,context=ctx,timeout=10) if mode=='tls' else smtplib.SMTP(host,port,timeout=10)
    with conn:
        if mode=='starttls':conn.ehlo();conn.starttls(context=ctx);conn.ehlo()
        conn.login(sender,password);require(not conn.send_message(msg),'SMTP_RECIPIENT_REFUSED')


def mail_witness(p,recipient,password,mid,body):
    dns_preflight(p)
    try:
        with imaplib.IMAP4_SSL(connection_host(p),p['ports']['imap'],ssl_context=tls_context(p),timeout=10) as c:
            c.login(recipient,password);require(c.select('INBOX',readonly=True)[0]=='OK','IMAP_INBOX_UNVERIFIED')
            typ,data=c.uid('search',None,'HEADER','Message-ID','"'+mid+'"')
            require(typ=='OK' and isinstance(data,list) and data,'IMAP_SEARCH_UNVERIFIED')
            ids=data[0].split();require(len(ids)<=1,'DUPLICATE_FIXTURE_MESSAGE')
            if not ids:return False
            typ,data=c.uid('fetch',ids[0],'(BODY.PEEK[])')
            require(typ=='OK','IMAP_FETCH_UNVERIFIED')
            msgs=[BytesParser(policy=policy.default).parsebytes(x[1]) for x in data if isinstance(x,tuple) and isinstance(x[1],bytes)]
            require(len(msgs)==1 and msgs[0]['Message-ID']==mid and msgs[0].get_body(preferencelist=('plain',)).get_content().strip()==body,'IMAP_FIXTURE_INTEGRITY_UNVERIFIED')
            return True
    except (OSError,imaplib.IMAP4.error):return False


def roundtrip(j,timeout):
    """Submit once per mode. On interruption observe, never resend an intent."""
    require(j.data['state']=='READY','READY_REQUIRED');p=j.data['plan']
    for mode in ('tls','starttls'):
        key='roundtrip-'+mode
        if j.data['checks'].get(key)=='PASS':continue
        mid='<cm02-'+mode+'-'+p['operation_id']+'@'+p['domain']+'>';body='CM02 '+mode+' '+p['operation_id']
        if not j.data.get(key+'-intent'):
            j.set(**{key+'-intent':True})
            send_fixture(p,p['initial_email'],j.data['password'],p['initial_email'],mode,mid,body)
        poll(lambda:mail_witness(p,p['initial_email'],j.data['password'],mid,body),timeout,'ROUNDTRIP_NOT_OBSERVED')
        j.check(key)
