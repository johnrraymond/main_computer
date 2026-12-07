"""MAIN02C: exact configured incumbent loopback Gitea destination.
No legacy app dependency, credential reset, implicit provisioning or remote edits.
"""
from main_computer.revision_remote import Gitea, GitRemote, Targets, refuse
from .publication_preflight import CheckoutGit, configured_urls, urls, trusted
from .service import fail
import re


def configured_target(service, root):
    if not trusted(service, root):
        fail('REMOTE_WRITE_SCOPE_DENIED','Local Gitea publication requires the admitted user checkout.',403)
    git=CheckoutGit(); gitea=Gitea()
    raw=configured_urls(git,root,'remote.local-gitea.pushurl') or configured_urls(git,root,'remote.local-gitea.url')
    if not raw:fail('GITEA_REMOTE_MISSING','Configure the existing local-gitea remote first.',422)
    effective=urls(git,root,'local-gitea',True)
    # Only the incumbent service and its exact checkout-name repository.
    # Visibility is observed, not used as a write-permission gate.
    base=gitea.base
    pattern=re.escape(base)+r'/local/([A-Za-z0-9_-][A-Za-z0-9_.-]*?)(?:\.git)?/?'
    def parse(v):
        m=re.fullmatch(pattern,v)
        return m[1] if m and m[1].casefold()==root.name.casefold() else None
    if len(raw)!=1 or len(effective)!=1 or not parse(raw[0]) or parse(raw[0])!=parse(effective[0]):
        fail('GITEA_DESTINATION_REFUSED','Expected one unrewritten HTTP loopback local-account repository matching the checkout.',422)
    for key in ('remote.local-gitea.receivepack','remote.local-gitea.vcs'):
        if configured_urls(git,root,key):fail('GITEA_TRANSPORT_REFUSED','Custom Gitea transport is unsupported.',422)
    repo=parse(raw[0]);destination=base.removeprefix('http://')+'/local/'+repo
    return {'alias':'local-gitea','kind':'gitea','owner':'local','repo':repo,'url':base+'/local/'+repo+'.git','destination':destination,'configured_checkout_gitea':True}


def transport(target):
    targets=Targets();targets.gitea=Gitea(targets.env,incumbent_checkout=True)
    if target['url']!=targets.gitea.base+'/'+target['owner']+'/'+target['repo']+'.git':
        refuse('GITEA_DESTINATION_REFUSED','Loopback service configuration changed.',412)
    return GitRemote(targets)


def resolve(service,root,destination):
    target=configured_target(service,root)
    if destination!=target['destination']:fail('STALE_DESTINATION','Configured Gitea destination changed.',412)
    return target


def verify_repository(t,target):
    g=t.targets.gitea; account=g.identity(); repo=g.repository(target['owner'],target['repo'])
    if repo is None:fail('REMOTE_NOT_FOUND','Existing Gitea repository is missing; explicit provisioning required.',404)
    if repo.get('full_name')!=target['owner']+'/'+target['repo'] or type(repo.get('id')) is not int:
        fail('REMOTE_UNVERIFIED','Gitea repository identity does not match the configured destination.',409)
    # Both public and private destinations use the same authenticated Git
    # publication path. Visibility is metadata, not a write permission.
    if type(repo.get('private')) is not bool:
        fail('REMOTE_UNVERIFIED','Gitea repository visibility metadata is missing or invalid.',409)
    if repo.get('archived') or repo.get('mirror'):fail('REMOTE_READ_ONLY','Gitea repository is archived or a pull mirror.',409)
    if g.inventory(target['owner'],target['repo'],'push_mirrors') or any(v.get('active') is not False for v in g.inventory(target['owner'],target['repo'],'hooks')):
        fail('REMOTE_FANOUT_UNPROVEN','Gitea mirrors or active hooks require explicit governance.',409)
    return account,repo
