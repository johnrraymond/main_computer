"""Explicit exact production project/target admission and legacy route retirement.
No path-wide production grants; no remote fallback or automatic enablement.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
from urllib.parse import unquote, urlsplit

# Never switch the running installation's worktree. Selected commits may
# update its index and HEAD. An exact website-bound restoration is the only
# working-file exception; it is not a repository-wide intent grant.
INSTALL_INTENTS=frozenset({'preserve_selected_work','preserve_changeset','preserve_precise_work','establish_checkpoint','create_branch','publish_revision','publish_all','publish_checkpoint','fetch_remote_revision'})


def retired():
    # Completed hard cutover: no environment-dependent legacy admission.
    return True


def retired_path(path):
    if not retired():return False
    raw=unquote(urlsplit(path).path).replace('\\','/').rstrip('/')
    return raw=='/api/applications/git' or raw.startswith('/api/applications/git/') or any(raw==p or raw.startswith(p+'/') for p in ('/applications/git-tools','/apps/git-tools','/app/git-tools'))


def handle_retired(handler):
    if not retired_path(handler.path):return False
    handler._send_json({'ok':False,'code':'GIT_TOOLS_RETIRED','message':'Use native Revision Control. Legacy Git Tools operations are unavailable.','replacement':'/applications/revision-control'},status=410)
    return True


# GLR10B2 local preservation; GLR10B3 grants only exact origin publication.
# Worktree-wide mutations remain separate qualifications.
WEBSITE_INTENTS = frozenset({'preserve_selected_work','preserve_changeset','preserve_precise_work','establish_checkpoint','create_branch'})


def installation_descendant(installation, project):
    return installation is not None and installation in project.parents


def head_contains(git, repo, head, relative):
    # A deleted staged entry may still be present in HEAD. Examine each
    # literal component (case-insensitive for portable Windows ownership).
    oid = head
    parts = relative.split('/')
    for index, part in enumerate(parts):
        entries = git.run(repo, 'ls-tree', '-z', oid)[1].split(b'\0')
        matches = []
        for entry in entries:
            if not entry:
                continue
            meta, name = entry.split(b'\t',1)
            if os.fsdecode(name).casefold() == part.casefold():
                matches.append(meta.split(b' '))
        if not matches:
            return False
        if len(matches)!=1 or index==len(parts)-1:
            return True
        _, kind, obj = matches[0]
        if kind!=b'tree':
            return True  # an ancestor is itself tracked as a file/gitlink
        oid=obj.decode('ascii')
    return False


def independent_website(installation, project, git):
    """Prove an exact direct website repository and its local metadata boundary.

    No registration, initialization, mutation or remote access. Reused at
    admission and before local operations; a stale exclusion revokes writes.
    """
    from .service import fail, _indirect
    from .website_scope import SITE
    from main_computer.website_project_manifest import load_website_project
    def refuse(message):
        fail('INVALID_PRODUCTION_SCOPE', message, 503)
    if not installation_descendant(installation, project):
        refuse('Expected an installation website repository.')
    parts = project.relative_to(installation).parts
    if len(parts) != 3 or parts[:2] != ('runtime','websites') or not SITE.fullmatch(parts[2]):
        refuse('Only an exact registered website directory may be admitted inside the installation.')
    try:
        for path in (installation, installation/'runtime', installation/'runtime/websites', project, project/'.git', project/'site.json'):
            if _indirect(path) or path.resolve(strict=True) != path:
                refuse('Indirect website or metadata path refused.')
        manifest = project/'site.json'
        if not manifest.is_file() or manifest.stat().st_size > 65536:
            refuse('Expected a bounded local website manifest.')
        if load_website_project(installation, parts[2]).path != project:
            refuse('Website identity differs from the configured path.')
        if git.discover_owner(project, ceiling=installation).repository != project:
            refuse('Independent website Git ownership was not proven.')
        git.require(installation)
        for repo, relative in ((installation, project.relative_to(installation).as_posix()), (project, 'site.json')):
            # Literal case-insensitive checks also protect Windows aliases.
            spec = ':(icase,literal)' + relative
            if git.run(repo,'ls-files','-z','--',spec)[1]:
                refuse('Parent or local manifest is tracked in the Git index.')
            head = git.state(repo)['head_oid']
            if head and head_contains(git,repo,head,relative):
                refuse('Parent or local manifest is tracked in the current revision.')
            if git.run(repo,'check-ignore','--no-index','--quiet','--',relative + ('/' if repo==installation else ''),allow=(0,1))[0] != 0:
                refuse('Parent checkout and local website manifest must be Git-excluded.')
    except (OSError, RuntimeError, ValueError):
        refuse('Website repository or registration could not be verified.')
    return True


def production_paths(root):
    from .service import fail, Git
    result=[];root=Path(root).resolve()
    raw=os.environ.get('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS','')
    for value in raw.split(os.pathsep):
        if not value:continue
        p=Path(value)
        if not p.is_absolute() or not p.is_dir() or p.resolve()!=p or p.is_symlink() or getattr(p.lstat(),'st_file_attributes',0)&0x400:fail('INVALID_PRODUCTION_SCOPE','Exact direct existing project directory required.',503)
        if p in root.parents or p==Path(p.anchor):fail('INVALID_PRODUCTION_SCOPE','Production projects cannot cover installation ancestors or a filesystem root.',503)
        if installation_descendant(root,p): independent_website(root,p,Git())
        if not (p/'.git').is_dir():fail('INVALID_PRODUCTION_SCOPE','Production scope requires existing independent Git repository.',503)
        result.append(p)
    if len(result)>32 or len(set(result))!=len(result):fail('INVALID_PRODUCTION_SCOPE','Expected up to 32 distinct exact projects.',503)
    if any(a!=b and a in b.parents and a!=root for a in result for b in result):fail('INVALID_PRODUCTION_SCOPE','Overlapping production repositories refused.',503)
    return result


def protected_installation(service,root):
    return root in (service.main_root,service.checkout_root) and root in service.production_paths


def authorize_plan(service,root,plan):
    """Recheck a server-created, digest-bound exception without acquiring another DB lock.

    Initial planning resolves the actual website via website_scope.resolve.
    Execution and recovery recheck literal paths and repository boundaries;
    recovery must also work while the destination (possibly site.json) is absent.
    """
    from .service import fail
    kind=plan.get('kind')
    site=plan.get('website_site')
    if installation_descendant(service.main_root,root) and (root in service.production_paths or not service.writable(root)):
        if root not in service.production_paths or not service.writable(root):
            fail('WRITE_SCOPE_DENIED','Independent website admission is absent or no longer valid.',403)
        if kind=='publish_revision':
            from .publication_preflight import website_origin_grant
            destination=website_origin_grant(service,root)
            if destination is not None and plan.get('remote')=='origin' and plan.get('destination')==destination:
                return
        if not isinstance(kind,str) or kind not in WEBSITE_INTENTS:
            fail('WEBSITE_PRODUCTION_INTENT_REFUSED','Independent production websites admit local preservation and explicitly granted origin publication only.',403)
        return
    if site is None and (not protected_installation(service,root) or isinstance(kind,str) and kind in INSTALL_INTENTS):
        return
    if kind=='restore_historical_file' and root==service.main_root and isinstance(site,str):
        from .website_scope import SITE, admit_intent
        from .selected import safe_path
        if SITE.fullmatch(site):
            prefix='runtime/websites/'+site
            admit_intent({'path_prefix':prefix},plan)
            # safe_path refuses traversal, links, nested repositories and non-files.
            dest=safe_path(root,plan['path'])
            if not (root/prefix).is_dir() or not dest.parent.is_dir():
                fail('WEBSITE_SCOPE_UNAVAILABLE','Website or destination directory no longer exists.',403)
            return
    fail('INSTALLATION_WORKTREE_PROTECTED','Running installation permits preservation, publication and explicitly scoped website restoration only.',403)


def authorize_intent(service,pid,kind,*,remote=None,destination=None):
    with service.db() as db:_,root=service.record(db,pid)
    authorize_plan(service,root,{'kind':kind,'remote':remote,'destination':destination})


def production_target(service,root,target,repo_info):
    from .service import fail
    # Production publication is explicit per exact project, named private Gitea
    # repository and numeric repository identity. Existing fixture restrictions
    # remain unchanged. No production provisioning or arbitrary HTTPS target.
    try:config=json.loads(os.environ.get('MAIN_COMPUTER_REVISION_PRODUCTION_GITEA_TARGETS','{}'))
    except ValueError:fail('INVALID_PRODUCTION_TARGETS','Malformed production Gitea target map.',503)
    if not isinstance(config,dict) or len(config)>32:fail('INVALID_PRODUCTION_TARGETS','Expected bounded Gitea target map.',503)
    entry=config.get(target['alias'])
    if installation_descendant(service.main_root,root):
        fail('REMOTE_WRITE_SCOPE_DENIED','Independent website Gitea publication is not admitted.',403)
    if root not in service.production_paths or target['kind']!='gitea' or not isinstance(entry,dict) or set(entry)!= {'project','repository_id'} or entry['project']!=str(root) or type(entry['repository_id']) is not int or not repo_info or repo_info.get('id')!=entry['repository_id'] or repo_info.get('private') is not True:
        fail('REMOTE_WRITE_SCOPE_DENIED','Production publication requires exact project, explicitly bound private Gitea repository and matching repository ID.',403)
    return True
