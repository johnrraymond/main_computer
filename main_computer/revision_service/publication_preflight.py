"""MAIN02A: inspect configured remotes and test trusted checkout's GitHub origin.
No remote configuration, commit, push execution, or legacy application dependency.
"""
from __future__ import annotations

import re
import json
import os
import threading
from urllib.parse import urlsplit

from .service import Git, fail

REMOTE = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\Z')
GITHUB = re.compile(r'https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?\Z', re.IGNORECASE)
OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')
NETWORK_SLOTS = threading.BoundedSemaphore(2)


class CheckoutGit(Git):
    """Use the actual user's system/global credential helpers, only for the
    exact admitted source checkout. Ordinary registered repos remain isolated.
    Git's normal credential helper may refresh/cache credentials; no credentials
    or Git diagnostics are returned to the browser.
    """
    def command(self, root, args, **kwargs):
        kwargs['global_config'] = True
        argv, env = super().command(root, args, **kwargs)
        env.pop('GIT_CONFIG_NOSYSTEM', None)  # Git for Windows installs GCM here
        env['GCM_INTERACTIVE'] = 'Never'
        if args[0] == 'push':
            env['GIT_ALLOW_PROTOCOL'] = 'https'
            options = {'credential.interactive': 'never', 'http.sslVerify': 'true',
                       'http.followRedirects': 'false', 'push.followTags': 'false',
                       'push.recurseSubmodules': 'no', 'push.gpgSign': 'false',
                       'remote.origin.mirror': 'false', 'gc.auto': '0',
                       'maintenance.auto': 'false'}
            argv[1:1] = [v for k, value in options.items() for v in ('-c', k+'='+value)]
        return argv, env


def github_destination(value):
    match = GITHUB.fullmatch(value)
    if not match or any(p in ('.', '..') for p in match[1].split('/')):
        return None
    return 'github.com/'+match[1].lower()


def descriptor(value):
    """Never return arbitrary raw URLs, embedded credentials, queries or paths."""
    github = github_destination(value)
    if github:
        return {'kind': 'https', 'host': 'github.com', 'repository': github.split('/',1)[1],
                'destination': github, 'github_preflight_supported': True}
    try:
        u = urlsplit(value)
        if u.scheme in ('https','http','ssh','git') and u.hostname and re.fullmatch(r'[A-Za-z0-9.-]+',u.hostname):
            # Arbitrary endpoints and paths are deliberately not echoed. This
            # also covers URLs containing credentials and query strings.
            result={'kind':u.scheme,'host':u.hostname,'github_preflight_supported':False}
            # Clean two-component paths identify local Gitea repositories too.
            # Do not expose paths when URL credentials or parameters are present.
            if not (u.username or u.password or u.query or u.fragment):
                path=u.path.strip('/')
                if re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',path) and all(p not in ('.','..') for p in path.split('/')):
                    result['repository']=path
                    if u.port is not None:result['port']=u.port
            return result
        if re.fullmatch(r'[^@:/\s]+@[A-Za-z0-9.-]+:[^\s]+',value):
            return {'kind':'ssh','github_preflight_supported':False}
    except ValueError:
        pass
    return {'kind':'unsupported_or_local','github_preflight_supported':False}


def trusted(service,root):
    from .cutover import installation_descendant
    return (root == service.checkout_root and root in service.production_paths
            and not installation_descendant(service.main_root,root))


def website_origin_grant(service,root):
    """Exact host-controlled website/origin pair, independent of checkout trust."""
    from .cutover import installation_descendant
    if not installation_descendant(service.main_root,root) or root not in service.production_paths:
        return None
    raw=os.environ.get('MAIN_COMPUTER_REVISION_WEBSITE_ORIGINS','{}')
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result: raise ValueError('duplicate project')
            result[key]=value
        return result
    try:
        if len(raw)>131072: raise ValueError('oversized map')
        grants=json.loads(raw,object_pairs_hook=unique)
        if not isinstance(grants,dict) or len(grants)>32: raise ValueError('invalid map')
        from pathlib import Path
        for path,destination in grants.items():
            if (not Path(path).is_absolute() or str(Path(path))!=path or not isinstance(destination,str)
                    or github_destination('https://'+destination)!=destination):
                raise ValueError('invalid pair')
    except (ValueError,TypeError):
        fail('INVALID_WEBSITE_ORIGINS','Expected bounded exact project to canonical GitHub origin map.',503)
    destination=grants.get(str(root))
    # Recheck live host policy even for a worker holding an earlier service instance.
    live=os.environ.get('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS','').split(os.pathsep)
    if destination and str(root) in live and service.writable(root):
        return destination
    return None


def origin_admitted(service,root):
    return trusted(service,root) or website_origin_grant(service,root) is not None


def admitted_origin(service,root,git):
    if trusted(service,root):
        return origin_target(git,root)
    granted=website_origin_grant(service,root)
    if granted is None:
        fail('REMOTE_WRITE_SCOPE_DENIED','Origin publication requires an explicitly admitted repository and destination.',403)
    actual=origin_target(git,root)
    if actual!=granted:
        fail('ORIGIN_DESTINATION_REFUSED','Configured origin differs from the exact website origin grant.',403)
    return actual


def context(service,pid):
    with service.db() as db:
        row,root=service.record(db,pid)
        project=service.public(row)
    service.git.require(root)
    return project,root,CheckoutGit() if origin_admitted(service,root) else service.git


def lines(git,root,*args):
    _,raw=git.run(root,*args)
    return raw.decode('utf-8','strict').splitlines()


def urls(git,root,remote,push=False):
    args=['remote','get-url']+(['--push'] if push else [])+['--all',remote]
    values=lines(git,root,*args)
    if not values or len(values)>16:
        fail('REMOTE_URL_LIMIT','Expected one to sixteen configured remote URLs.',422)
    return values


def configured_urls(git,root,key):
    rc,raw=git.run(root,'config','--null','--get-all',key,allow=(0,1))
    return [] if rc else raw.decode('utf-8','strict').rstrip('\0').split('\0')


def origin_target(git,root):
    # Reject multi-destination pushes, URL rewrites to another repository,
    # embedded credentials, and non-HTTPS transports. Only the ordinary
    # configured origin is admitted, never an arbitrary request-supplied URL.
    raw=configured_urls(git,root,'remote.origin.pushurl') or configured_urls(git,root,'remote.origin.url')
    effective=urls(git,root,'origin',True)
    if len(raw)!=1 or len(effective)!=1:
        fail('ORIGIN_DESTINATION_REFUSED','Origin must have exactly one configured and effective push URL.',422)
    destination=github_destination(raw[0])
    if not destination or github_destination(effective[0])!=destination:
        fail('ORIGIN_DESTINATION_REFUSED','Expected a clean HTTPS GitHub origin with no destination rewrite.',422)
    # Custom receive-pack/remote helpers are outside this contract.
    for key in ('remote.origin.receivepack','remote.origin.vcs'):
        if configured_urls(git,root,key):
            fail('ORIGIN_TRANSPORT_REFUSED','Custom origin transport is not supported.',422)
    return destination


def effective_identity(git,root):
    result={}
    for field in ('AUTHOR','COMMITTER'):
        rc,raw=git.run(root,'var','GIT_'+field+'_IDENT',allow=(0,1,128))
        value=raw.decode('utf-8','replace').strip()
        match=re.fullmatch(r'([^<>\r\n]{1,256}) <([^<>\s]{1,256})> \d+ [+-]\d{4}',value) if rc==0 else None
        result[field.lower()]={'available':bool(match),'name':match[1] if match else None,
                               'email':match[2] if match else None}
    return result


def discover(service,pid):
    project,root,git=context(service,pid)
    head=service.git.state(root)
    names=lines(git,root,'remote')
    if len(names)>32 or any(not REMOTE.fullmatch(n) for n in names):
        fail('REMOTE_INVENTORY_UNSUPPORTED','Expected up to 32 ordinary named remotes.',422)
    remotes=[]
    admitted=trusted(service,root)
    origin_allowed=origin_admitted(service,root)
    for name in names:
        fetch=urls(git,root,name);push=urls(git,root,name,True)
        eligible=False;reason='PREFLIGHT_NOT_IMPLEMENTED_FOR_REMOTE'
        if name=='origin' and origin_allowed:
            from .service import RevisionError
            try: admitted_origin(service,root,git);eligible=True;reason=None
            except RevisionError as exc:reason=exc.code
        if name=='local-gitea' and admitted:
            from .local_gitea_publication import configured_target
            from .service import RevisionError
            try:
                t=configured_target(service,root);eligible=True;reason=None
            except RevisionError as exc:reason=exc.code
        remotes.append({'name':name,'fetch':[descriptor(v) for v in fetch],
                        'push':[descriptor(v) for v in push],
                        'preflight_supported':eligible,'preflight_blocker':reason})
        if name=='local-gitea' and eligible:remotes[-1]['push'][0]['destination']=t['destination']
    upstream=None;tracking=None
    if head['branch']:
        values=lines(git,root,'for-each-ref','--format=%(upstream:short)','refs/heads/'+head['branch'])
        upstream=values[0] if len(values)==1 and values[0] else None
        # Branch tracking configuration exists even before a fetch has created
        # the local remote-tracking ref. Do not invent upstream status.
        remote=configured_urls(git,root,'branch.'+head['branch']+'.remote')
        merge=configured_urls(git,root,'branch.'+head['branch']+'.merge')
        if len(remote)==1 and remote[0] in names and len(merge)==1 and merge[0].startswith('refs/heads/'):
            tracking={'remote':remote[0],'ref':merge[0]}
    local=service.git.identity(root)['identity']
    local_name=local['user.name']['local'];local_email=local['user.email']['local']
    local_ready=bool(local_name and local_name.strip() and local_email and '@' in local_email and not any(c.isspace() for c in local_email))
    return {'project':project,'head':head,'upstream':upstream,'tracking':tracking,'remotes':remotes,
            'effective_identity':effective_identity(git,root) if admitted else None,
            'local_commit_identity_configured':local_ready,'local_commit_identity_required':not admitted,
            'network_contacted':False,'configured_origin_push_enabled':any(r['name']=='origin' and r['preflight_supported'] for r in remotes),
            'credential_scope':'trusted_user_checkout' if admitted else 'explicit_website_origin' if origin_allowed else 'isolated_observation'}


def preflight(service,pid,body):
    project,root,git=context(service,pid)
    incumbent=trusted(service,root)
    if not incumbent and (body['remote']!='origin' or not origin_admitted(service,root)):
        fail('PREFLIGHT_SCOPE_DENIED','Existing user credentials require an admitted checkout or exact website origin grant.',403)
    if project['archived']:
        fail('PREFLIGHT_SCOPE_DENIED','Archived repositories cannot contact a publication destination.',403)
    if type(body['expected_version']) is not int or body['expected_version']!=project['version']:
        fail('STALE_VERSION','Project registry changed.',412)
    if body['remote'] not in ('origin','local-gitea'):
        fail('PREFLIGHT_REMOTE_UNSUPPORTED','Expected origin or local-gitea.',422)
    head=service.git.state(root)
    revision=body['revision'];branch=body['branch']
    if (not isinstance(revision,str) or not OID.fullmatch(revision) or not isinstance(branch,str)
            or head['head_state']!='attached' or head['head_oid']!=revision or head['branch']!=branch):
        fail('STALE_REVISION','Expected the current attached branch and exact committed revision.',412)
    ref='refs/heads/'+branch
    git.run(root,'check-ref-format',ref)
    if body['remote']=='local-gitea':
        from .local_gitea_publication import resolve,transport,verify_repository
        target=resolve(service,root,body['destination']);destination=target['destination']
    else:destination=admitted_origin(service,root,git)
    if body['destination']!=destination:
        fail('STALE_DESTINATION','Origin destination differs from the observed destination.',412)
    if not NETWORK_SLOTS.acquire(blocking=False):
        fail('PREFLIGHT_BUSY','Publication preflight capacity is busy.',503)
    try:
        if body['remote']=='local-gitea':
            t=transport(target);account,repo=verify_repository(t,target)
            with t.scratch(root,service.state_root) as (scratch,fmt):
                t.exact(scratch,revision,fmt)
                rc,_=t.run(scratch,'push','--dry-run','--no-verify','--no-follow-tags','--recurse-submodules=no','--porcelain',target['url'],revision+':'+ref,target=target,allow=tuple(range(256)),timeout=60)
            if verify_repository(t,target)!=(account,repo):fail('STALE_PREFLIGHT','Gitea repository changed during preflight.',412)
        elif not incumbent:
            # Use the same isolated transport as publication, not local push
            # hooks, refspecs or HTTP configuration of the website checkout.
            from .origin_publication import resolve_origin, OriginTransport
            from .remote_ops import translated
            target=resolve_origin(service,root,destination)
            with translated():
                t=OriginTransport(root,target,service=service)
                with t.scratch(root,service.state_root) as (scratch,fmt):
                    t.exact(scratch,revision,fmt)
                    rc,_=t.run(scratch,'push','--dry-run','--no-verify','--no-signed','--no-follow-tags',
                               '--recurse-submodules=no','--porcelain',target['url'],revision+':'+ref,
                               target=target,allow=tuple(range(256)),timeout=60)
        else:
            git.TIMEOUT=60
            rc,_=git.run(root,'push','--dry-run','--no-verify','--no-signed','--no-follow-tags',
                     '--recurse-submodules=no','--porcelain','origin',revision+':'+ref,
                     allow=tuple(range(256)),output_limit=64*1024)
    finally:
        NETWORK_SLOTS.release()
    # A successful observation cannot be reused as write authorization. Reject
    # a changed project, HEAD or effective destination during the observation.
    current,newroot,checkgit=context(service,pid)
    if (newroot!=root or current['version']!=project['version'] or current['archived'] or not origin_admitted(service,root)
            or service.git.state(root)!=head or (resolve(service,root,destination)!=target if body['remote']=='local-gitea' else admitted_origin(service,root,checkgit)!=destination)):
        fail('STALE_PREFLIGHT','Repository or destination changed during preflight.',412)
    return {'project_id':pid,'project_version':project['version'],'remote':body['remote'],
            **({'remote_repository_id':repo['id'],'gitea_account':account,'private':repo['private']} if body['remote']=='local-gitea' else {}),
            'destination':destination,'branch':branch,'revision':revision,'locked':project['locked'],
            'state':(('PASS_GITEA_PUSH_DRY_RUN' if rc==0 else 'GITEA_PUSH_DRY_RUN_REFUSED') if body['remote']=='local-gitea' else ('PASS_ORIGIN_PUSH_DRY_RUN' if rc==0 else 'ORIGIN_PUSH_DRY_RUN_REFUSED')),
            'passed':rc==0,'git_exit_code':rc,'network_attempted':True,'dry_run':True,
            'remote_refs_mutated':False,'publication_authorized':False,
            'outgoing_security_scan_completed':False,'content_inspection':'not_performed_by_revision_control','live_push_verified':False}
