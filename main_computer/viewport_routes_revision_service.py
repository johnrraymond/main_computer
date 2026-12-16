"""Narrow singular revision API mount; called only after hardened ingress admits.

No global API dispatch changes and no dependency on the legacy application.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

from main_computer.hardened_ingress import enabled
from main_computer.revision_service import RevisionError, RevisionService
from main_computer.revision_service.selected import SelectedRevisions, KEY
from main_computer.revision_service.history import History, MAX_CHUNK
from main_computer.revision_service.historical_ops import HistoricalOperations
from main_computer.revision_service.advanced import Advanced, REF_INTENTS, COMPOSE_INTENTS

ROOT = '/api/revision'
MAX_BODY = 128 * 1024
MAX_RESPONSE = 512 * 1024
ID = re.compile(r'[0-9a-f]{32}\Z')
SEGMENT = re.compile(r'[a-z0-9_-]+\Z')


def candidate(path):
    # Claim malformed encodings of our own mount, never the plural snapshot API.
    raw = urlsplit(path).path
    decoded = unquote(raw).replace('\\', '/')
    return any(p == ROOT or p.startswith(ROOT + '/') for p in (raw, decoded))


def error(code, message, status=400):
    raise RevisionError(code, message, status)


def user_source_checkout(installation):
    """One exact per-user checkout, not a recursive home-directory grant."""
    candidate = Path.home() / 'main_computer'
    try:
        if (not candidate.is_dir() or candidate.resolve() != candidate or candidate.is_symlink()
                or getattr(candidate.lstat(), 'st_file_attributes', 0) & 0x400):
            return None
        marker = candidate / '.git'
        if (not marker.is_dir() or marker.is_symlink()
                or getattr(marker.lstat(), 'st_file_attributes', 0) & 0x400):
            return None
        if candidate != installation and (candidate in installation.parents or installation in candidate.parents):
            return None
        return candidate
    except (OSError, RuntimeError):
        return None


def scope_config(server):
    root = Path(server.debug_root).resolve()
    def paths(name):
        return [Path(value) for value in os.environ.get(name, '').split(os.pathsep) if value]
    read = [root, *paths('MAIN_COMPUTER_REVISION_READ_ROOTS')]
    write = paths('MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS')
    if any(not p.is_absolute() for p in read + write):
        error('INVALID_SERVER_SCOPE', 'Revision roots must be absolute.', 503)
    # Never allow the installation tree or its ancestors as a writable root.
    # Isolated writes must be explicitly configured outside the installation.
    if any(p.resolve() == root or p.resolve() in root.parents or root in p.resolve().parents for p in write):
        error('INVALID_SERVER_SCOPE', 'Isolated write roots must be outside the installation.', 503)
    from main_computer.revision_service.cutover import production_paths
    production=production_paths(root)
    # Home discovery is a trusted host choice, never an implicit property of
    # arbitrary service contexts (fixtures, migration tools, isolated hosts).
    checkout=user_source_checkout(root) if getattr(server, 'revision_discover_user_checkout', False) is True else None
    if checkout is not None:
        # Explicit operator configuration (including an empty value) wins.
        # Otherwise admit only the ordinary user checkout for local preservation.
        # Registry lock and all remote target/credential/security gates remain.
        if 'MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS' not in os.environ:
            production=[checkout]
        read.append(checkout)
    return RevisionService(root / 'runtime' / 'revision-service', [*read,*production], write_roots=write,
                           main_root=root, checkout_root=checkout, production_paths=production)


def register_main_for_viewport(server):
    """Trusted process startup, not a browser read or a migration preview."""
    try:
        result = scope_config(server).ensure_main_project()
        project = result.get('project', {})
        server.signal('revision-main-project', state=result['state'],
                      reason=result.get('reason'), project_id=project.get('id'),
                      path=project.get('path', str(server.debug_root)), locked=project.get('locked'))
        return result
    except (RevisionError, OSError, ValueError) as exc:
        server.signal('revision-main-project-refused', code=getattr(exc, 'code', type(exc).__name__),
                      detail=str(exc), path=str(server.debug_root))
        return {'state': 'refused', 'reason': getattr(exc, 'code', type(exc).__name__)}


def fields(body, required=(), optional=()):
    if not isinstance(body, dict) or set(body) - set(required) - set(optional) or not set(required) <= set(body):
        error('INVALID_FIELDS', 'Unexpected or missing request fields.')
    return body


def query_fields(query, allowed=()):
    try:
        values = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=10) if query else {}
    except ValueError:
        error('INVALID_QUERY', 'Malformed query.')
    if set(values) - set(allowed) or any(len(v) != 1 for v in values.values()):
        error('INVALID_QUERY', 'Unexpected or repeated query field.')
    return {k: v[0] for k,v in values.items()}


def integer(value, low, high):
    if not re.fullmatch(r'[0-9]{1,8}', value) or not low <= int(value) <= high:
        error('INVALID_QUERY', 'Pagination value outside allowed range.')
    return int(value)


def body_json(handler):
    try:
        size = int(handler.headers.get('Content-Length', '0'))
        if not 0 < size <= MAX_BODY:
            error('INVALID_BODY_LENGTH', 'Request body outside allowed range.')
        raw = handler.rfile.read(size)
        if len(raw) != size:
            error('INVALID_BODY_LENGTH', 'Truncated request body.')
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    error('INVALID_FIELDS', 'Duplicate JSON field.')
                result[key] = value
            return result
        return json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
    except (UnicodeError, ValueError, RecursionError):
        error('INVALID_JSON', 'Expected bounded JSON object.')


def dispatch(service, method, path, query, body=None):
    if path != ROOT and not path.startswith(ROOT + '/'):
        error('INVALID_PATH', 'Noncanonical revision path.')
    parts = path[len(ROOT)+1:].split('/') if path != ROOT else []
    if any(not SEGMENT.fullmatch(p) for p in parts):
        error('INVALID_PATH', 'Noncanonical revision path.')
    if parts and parts[0]=='binaries':
        from main_computer.revision_service.official_binaries import OfficialBinaries,publish_staged
        from main_computer.revision_service.binary_publication import Publication,publication_root,observation
        from main_computer.revision_service.native_preparation import Preparation
        svc=OfficialBinaries(service.state_root);root=publication_root(service)
        query_fields(query)
        if method=='GET' and parts==['binaries']:return 200,{'ok':True,**observation(root,svc)}
        if method=='GET' and parts==['binaries','history']:return 200,{'ok':True,'releases':svc.history()}
        if method=='POST' and len(parts)==2:
            action=parts[1]
            if action=='auto-update':result=svc.set_auto(fields(body,('enabled',))['enabled'])
            elif action=='pull':fields(body);result=svc.pull_latest()
            elif action=='select':result=svc.select(fields(body,('revision',))['revision'])
            elif action=='prepare':
                fields(body)
                if root is None:error('BINARY_PUBLICATION_SCOPE_REFUSED','Publish Preparation requires the admitted user source checkout.',403)
                Preparation(root,policy=svc).prepare(no_build=True)
                result=svc.status()
            elif action=='publication-review':
                fields(body)
                if root is None:error('BINARY_PUBLICATION_SCOPE_REFUSED','Publication requires the admitted user source checkout.',403)
                return 200,{'ok':True,**Publication(root,policy=svc).review()}
            elif action=='publish':
                # Legacy no-approval call must remain refused (including when a
                # credential exists). No browser-selected repository or credential.
                fields(body,optional=('approval',))
                if not body.get('approval'):publish_staged(svc)
                if root is None:error('BINARY_PUBLICATION_SCOPE_REFUSED','Publication requires the admitted user source checkout.',403)
                receipt=publish_staged(svc,root=root,approval=body['approval'])
                result={**svc.status(),'publication_operation':receipt}
            else:error('BINARY_ROUTE_NOT_FOUND','Unknown binary operation.',404)
            return 200,{'ok':True,**observation(root,svc,result)}
        error('BINARY_ROUTE_NOT_FOUND','Unknown binary operation.',404)
    if method=='POST' and parts==['intents'] and isinstance(body,dict) and isinstance(body.get('project_id'),str) and ID.fullmatch(body['project_id']):
        from main_computer.revision_service.cutover import authorize_intent
        # The historical planner performs the exact website-bound admission.
        # No other installation intent bypasses the original guard.
        if not (body.get('kind')=='restore_historical_file' and 'site' in query_fields(query,('site',))):
            authorize_intent(service,body['project_id'],body.get('kind'),remote=body.get('remote'),destination=body.get('destination'))
    from main_computer.revision_service.editor_bridge import dispatch_editor
    editor_result = dispatch_editor(service, method, parts, query, body)
    if editor_result is not None:
        return editor_result
    from main_computer.revision_service.workspace import dispatch_workspace
    workspace_result = dispatch_workspace(service, method, parts, query)
    if workspace_result is not None:
        return workspace_result
    from main_computer.revision_service.remote_routes import dispatch_remote
    remote_result = dispatch_remote(service, method, parts, query, body)
    if remote_result is not None:
        return remote_result
    if method == 'GET':
        if parts == ['website-observation']:
            from main_computer.revision_service.website_scope import observe
            q=query_fields(query,('site','revision'))
            return 200, {'ok':True, **observe(service,q.get('site'),q.get('revision'))}
        if parts == ['website-scope']:
            from main_computer.revision_service.website_scope import resolve
            q=query_fields(query,('site','project','revision'))
            return 200, {'ok':True, **resolve(service,q.get('site'),q.get('project'),q.get('revision'))}
        if parts in ([], ['version']):
            query_fields(query)
            return 200, {'ok': True, 'version': '0.4.0', 'tranche': 'REVCTRL-02C', 'namespace': ROOT,
                         'capabilities': ['projects.list', 'projects.register', 'projects.get', 'projects.lock',
                                          'projects.unlock', 'projects.archive', 'projects.restore',
                                          'projects.evidence', 'repositories.status', 'repositories.changes',
                                          'repositories.identity.read', 'repositories.identity.set.isolated', 'repositories.initialize.isolated',
                                          'intents.preserve_selected_work.isolated', 'plans.read', 'plans.execute',
                                          'operations.read', 'operations.events', 'operations.cancel', 'operations.reconcile',
                                          'history.list', 'history.detail', 'history.content', 'history.compare', 'history.file_compare', 'history.refs',
                                          'intents.restore_historical_file.isolated', 'intents.reverse_revision.isolated', 'intents.establish_checkpoint.isolated',
                                          *['intents.'+kind+'.isolated' for kind in (*REF_INTENTS,*COMPOSE_INTENTS)],
                                          'changesets.manage','changesets.plan','branches.list','shelves.list','archives.list','recovery.reflog','precise.diff','patch.export','patch.git_export','exclusions.inspect','exclusions.rules','intents.edit_ignore_rules.isolated','intents.materialize_revision_file.isolated','intents.remove_archived_file.isolated','intents.switch_branch.isolated','intents.materialize_revision_absence.isolated'],
                         'git_writes_default': 'disabled', 'production_cutover': bool(service.production_paths)}
        if len(parts)==2 and parts[0]=='plans' and ID.fullmatch(parts[1]):
            query_fields(query)
            selected=SelectedRevisions(service)
            with selected.db() as db:
                return 200, {'ok':True,'plan':selected.get_plan(db,parts[1])}
        if parts==['operations']:
            q=query_fields(query,('idempotency_key','project_id'))
            if not KEY.fullmatch(q.get('idempotency_key','')) or not ID.fullmatch(q.get('project_id','')):
                error('INVALID_QUERY','Project and idempotency key required.')
            selected=SelectedRevisions(service)
            with selected.db() as db:
                service.record(db,q['project_id'])
                row=db.execute('SELECT id FROM revision_operations WHERE request_key=? AND pid=?',(q['idempotency_key'],q['project_id'])).fetchone()
                if row is None: error('NOT_FOUND','Unknown revision operation.',404)
                return 200, {'ok':True,'operation':selected.get_op(db,row['id'])}
        if len(parts) in (2,3) and parts[0]=='operations' and ID.fullmatch(parts[1]):
            selected=SelectedRevisions(service)
            if len(parts)==2:
                query_fields(query)
                return 200, {'ok':True,'operation':selected.read(parts[1])}
            if parts[2]=='events':
                q=query_fields(query,('after_seq','limit'))
                return 200, {'ok':True,**selected.events(parts[1],integer(q.get('after_seq','0'),0,99999999),integer(q.get('limit','40'),1,100))}
        if parts in (['projects'], ['repositories']):
            q = query_fields(query, ('after', 'limit'))
            after = q.get('after', '')
            if after and not ID.fullmatch(after):
                error('INVALID_QUERY', 'Invalid registry cursor.')
            return 200, {'ok': True, **service.list(after=after, limit=integer(q.get('limit','40'),1,40))}
        if len(parts) in (2,3) and parts[0] in ('projects','repositories') and ID.fullmatch(parts[1]):
            pid = parts[1]
            if len(parts)==2:
                query_fields(query)
                return 200, {'ok': True, 'project': service.get(pid)}
            kind = parts[2]
            if kind in ('evidence','status','identity','advice','incoming-advice'):
                query_fields(query)
                return 200, {'ok': True, **service.observe(pid,kind)}
            if parts[0]=='repositories' and kind in ('history','revision','refs','content','compare','file-compare'):
                h=History(service,pid)
                if kind=='history':
                    q=query_fields(query,('anchor','path','follow','author','search','since','until','offset','limit','site'))
                    if 'site' in q:
                        from main_computer.revision_service.website_scope import resolve, require_path
                        ws=resolve(service,q['site'],pid)
                        q['path']=require_path(ws,q['path'],directory=True) if q.get('path') else ws['path_prefix'] or None
                    if q.get('follow','false') not in ('true','false'): error('INVALID_QUERY','follow must be true or false.')
                    result=h.history(anchor=q.get('anchor'),path=q.get('path'),follow=q.get('follow')=='true',author=q.get('author'),search=q.get('search'),since=q.get('since'),until=q.get('until'),offset=integer(q.get('offset','0'),0,100000),limit=integer(q.get('limit','20'),1,50))
                elif kind=='revision':
                    q=query_fields(query,('oid',));result={'revision':h.detail(q.get('oid'))}
                elif kind=='refs':
                    q=query_fields(query,('offset','limit'));result=h.refs(integer(q.get('offset','0'),0,100000),integer(q.get('limit','40'),1,100))
                elif kind=='content':
                    q=query_fields(query,('oid','path','offset','limit','site'));
                    if 'site' in q:
                        from main_computer.revision_service.website_scope import resolve, require_path
                        require_path(resolve(service,q['site'],pid),q.get('path'))
                    result=h.content(q.get('oid'),q.get('path'),integer(q.get('offset','0'),0,16777216),integer(q.get('limit',str(MAX_CHUNK)),1,MAX_CHUNK))
                elif kind=='compare':
                    q=query_fields(query,('before','after','offset','limit','path','site'));ws=None
                    if 'site' in q:
                        from main_computer.revision_service.website_scope import resolve, require_path
                        ws=resolve(service,q['site'],pid);q['path']=require_path(ws,q['path'],directory=True) if q.get('path') else ws['path_prefix'] or None
                    result=h.compare(q.get('before'),q.get('after'),integer(q.get('offset','0'),0,100000),integer(q.get('limit','40'),1,100),q.get('path'),website_scope=ws)
                else:
                    q=query_fields(query,('before','after','path','old_path','site'));
                    if 'site' in q:
                        from main_computer.revision_service.website_scope import resolve, require_path
                        ws=resolve(service,q['site'],pid);require_path(ws,q.get('path'));
                        if q.get('old_path'):require_path(ws,q['old_path'])
                    result=h.file_compare(q.get('before'),q.get('after'),q.get('path'),q.get('old_path'))
                return 200, {'ok':True,'project':h.project,**result}
            if parts[0]=='repositories' and kind in ('branches','shelves','archives','recovery','precise-diff','changesets','ignore-rules'):
                a=Advanced(SelectedRevisions(service))
                q=query_fields(query,('path','site') if kind=='precise-diff' else ('path',) if kind=='ignore-rules' else ())
                if kind=='precise-diff':
                    if 'site' in q:
                        from main_computer.revision_service.website_scope import resolve, require_path
                        require_path(resolve(service,q['site'],pid),q.get('path'))
                    result=a.precise(pid,q.get('path'))
                elif kind=='ignore-rules': result=a.ignore_rules(pid,q.get('path'))
                elif kind=='recovery': result={'revisions':a.recovery(pid)}
                elif kind=='changesets': result={'changesets':a.changeset(pid,'list',{})}
                else: result={kind:a.list_refs(pid,kind)}
                return 200, {'ok':True,**result}
            if kind == 'changes':
                q = query_fields(query, ('ignored','offset','limit','token','site'))
                ws=None
                if 'site' in q:
                    from main_computer.revision_service.website_scope import resolve, admitted_change
                    ws=resolve(service,q['site'],pid)
                if q.get('ignored','false') not in ('true','false'):
                    error('INVALID_QUERY','ignored must be true or false.')
                ignored = q.get('ignored') == 'true'
                offset = integer(q.get('offset','0'),0,10000000)
                limit = integer(q.get('limit','40'),1,100)
                result = service.observe(pid,'changes',ignored=ignored)
                scope_token = (":"+q["site"]) if ws is not None else ""
                token = hashlib.sha256(f"{pid}:{result['project']['version']}:{ignored}{scope_token}:{result.pop('state_token')}".encode()).hexdigest()
                if (offset and not q.get('token')) or ('token' in q and q['token'] != token):
                    error('STALE_OBSERVATION','Status changed; restart pagination.',412)
                rows = result.pop('changes')
                if ws is not None:
                    rows=[row for row in rows if admitted_change(ws,row)]
                if offset > len(rows):
                    error('INVALID_QUERY','Offset exceeds observed changes.')
                page = rows[offset:offset+limit]
                # Cap response bytes as well as rows; never cut a path in half.
                while page and len(json.dumps(page, ensure_ascii=True)) > MAX_RESPONSE // 2:
                    page.pop()
                if not page and offset < len(rows):
                    error('OBSERVATION_TOO_LARGE','A single change exceeds response budget.',422)
                return 200, {'ok': True, **result,'observation_token':token,'changes':page,'total':len(rows),
                             'next_offset':offset+len(page) if offset+len(page)<len(rows) else None,
                             'token_is_write_authorization':False}
    elif method == 'POST':
        scoped=query_fields(query,('site',) if parts==['intents'] or (len(parts)==3 and parts[0]=='plans' and parts[2]=='execute') else ())
        if parts==['intents']:
            if not isinstance(body,dict) or not isinstance(body.get('project_id'),str) or not ID.fullmatch(body['project_id']):
                error('INVALID_INTENT','Typed intent and project ID required.')
            if 'site' in scoped:
                from main_computer.revision_service.website_scope import resolve, admit_intent
                admit_intent(resolve(service,scoped['site'],body['project_id']),body)
            kind=body.get('kind');selected=SelectedRevisions(service); historical=HistoricalOperations(selected)
            common=('kind','project_id','expected_version')
            if kind=='preserve_selected_work':
                value=fields(body,common+('paths','source','message'))
                if value['source'] not in ('worktree','index'): error('INVALID_INTENT','Expected worktree or index source.')
                plan=selected.plan(value['project_id'],value['expected_version'],value['paths'],value['source'],value['message'])
            elif kind=='reverse_revision':
                value=fields(body,common+('paths','revision','message'))
                plan=selected.plan(value['project_id'],value['expected_version'],value['paths'],'historical',value['message'],revision=value['revision'])
            elif kind=='restore_historical_file':
                value=fields(body,common+('revision','path'),('historical_path',))
                plan=historical.plan_restore(value['project_id'],value['expected_version'],value['revision'],value['path'],value.get('historical_path'),website_site=scoped.get('site'))
            elif kind=='establish_checkpoint':
                value=fields(body,common+('revision','name'))
                plan=historical.plan_checkpoint(value['project_id'],value['expected_version'],value['revision'],value['name'])
            elif kind=='switch_branch':
                from main_computer.revision_service.checkout import Checkout
                value=fields(body,common+('name','revision'))
                plan=Checkout(selected).plan(value['project_id'],value['expected_version'],value['name'],value['revision'])
            elif kind in REF_INTENTS:
                required={'create_branch':('name','revision'),'recover_revision':('name','revision'),
                          'rename_branch':('name','revision','new_name'),'retire_branch':('name','revision'),
                          'retire_shelf':('name','revision'),'preserve_shelf':('name','paths','source','message'),'archive_selected_work':('name','paths','source','message')}[kind]
                value=fields(body,common+required);params={k:value[k] for k in required}
                if kind in ('preserve_shelf','archive_selected_work'):
                    from main_computer.revision_service.service import clean_text
                    if params['source'] not in ('worktree','index'): error('INVALID_INTENT','Expected worktree or index source.')
                    params['message']=clean_text(params['message'],'shelf message',1024)
                plan=Advanced(selected).plan_ref(value['project_id'],value['expected_version'],kind,**params)
            elif kind in COMPOSE_INTENTS:
                required={'preserve_precise_work':('path','before_sha256','after_sha256','choices','message'),
                          'apply_revision_patch':('patch','message'),'apply_git_patch':('data','paths','reverse','message'),'integrate_revision':('revision','message'),
                          'integrate_branch':('revision','message'),'stop_tracking_selected':('paths','message')}[kind]
                value=fields(body,common+required)
                plan=Advanced(selected).plan_composition(value['project_id'],value['expected_version'],kind,**{k:value[k] for k in required})
            elif kind in ('materialize_revision_file','edit_ignore_rules','remove_archived_file','materialize_revision_absence'):
                required=('revision','path','expected_sha256','name') if kind=='remove_archived_file' else ('revision','path','expected_sha256') if kind in ('materialize_revision_file','materialize_revision_absence') else ('path','expected_sha256','lines','newline','terminal_newline')
                optional=('historical_path',) if kind=='materialize_revision_file' else ()
                value=fields(body,common+required,optional)
                plan=Advanced(selected).plan_file_replacement(value['project_id'],value['expected_version'],kind,**{k:value[k] for k in (*required,*optional) if k in value})
            elif kind=='preserve_changeset':
                value=fields(body,common+('changeset_id','changeset_version','source','message'))
                if value['source'] not in ('worktree','index'): error('INVALID_INTENT','Expected worktree or index source.')
                if not isinstance(value['changeset_id'],str) or not ID.fullmatch(value['changeset_id']): error('INVALID_INPUT','Invalid change set ID.')
                c=Advanced(selected).changeset(value['project_id'],'get',{'id':value['changeset_id']})
                if c['closed'] or type(value['changeset_version']) is not int or c['version']!=value['changeset_version']: error('STALE_VERSION','Change set changed or closed.',412)
                plan=selected.plan(value['project_id'],value['expected_version'],c['paths'],value['source'],value['message'],changeset=c)
            else: error('INVALID_INTENT','Unknown or unimplemented semantic intent.')
            return 201, {'ok':True,'plan':plan}
        if len(parts)==3 and parts[0]=='plans' and ID.fullmatch(parts[1]) and parts[2]=='execute':
            value=fields(body,('digest','idempotency_key','confirm'))
            selected=SelectedRevisions(service)
            with selected.db() as db:
                held=selected.get_plan(db,parts[1])
            if held.get('website_site') is not None and held['website_site']!=scoped.get('site'):
                error('WEBSITE_SCOPE_MISMATCH','Execute the reviewed restoration in its original website scope.',403)
            if 'site' in scoped:
                from main_computer.revision_service.website_scope import resolve, admit_intent
                admit_intent(resolve(service,scoped['site'],held['project_id']),held)
            op,created=selected.execute(parts[1],value['digest'],value['idempotency_key'],value['confirm'])
            return (202 if op['state'] in ('queued','running','prepared') else 200), {'ok':True,'operation':op,'created':created}
        if len(parts)==3 and parts[0]=='operations' and ID.fullmatch(parts[1]):
            selected=SelectedRevisions(service)
            if parts[2]=='cancel':
                value=fields(body,('confirm',))
                if value['confirm'] is not True: error('APPROVAL_REQUIRED','Confirm cancellation.')
                return 200, {'ok':True,'operation':selected.cancel(parts[1])}
            if parts[2]=='reconcile':
                value=fields(body,('confirm',))
                return 200, {'ok':True,'operation':selected.reconcile(parts[1],value['confirm'])}
        if len(parts)==3 and parts[0]=='repositories' and ID.fullmatch(parts[1]):
            a=Advanced(SelectedRevisions(service));pid=parts[1]
            if parts[2]=='changesets':
                value=fields(body,('name','paths'))
                return 201, {'ok':True,'changeset':a.changeset(pid,'create',value)}
            if parts[2]=='git-patch-export':
                value=fields(body,('before','after','paths'))
                return 200, {'ok':True,'patch':a.git_patch_export(pid,value['before'],value['after'],value['paths'])}
            if parts[2]=='patch-export':
                value=fields(body,('before','after','paths'))
                return 200, {'ok':True,'patch':a.patch_export(pid,value['before'],value['after'],value['paths'])}
            if parts[2]=='exclusions':
                value=fields(body,('paths',))
                return 200, {'ok':True,'exclusions':a.exclusions(pid,value['paths'])}
        if len(parts)==5 and parts[0]=='repositories' and ID.fullmatch(parts[1]) and parts[2]=='changesets' and ID.fullmatch(parts[3]) and parts[4] in ('update','close'):
            value=fields(body,('expected_version','name','paths') if parts[4]=='update' else ('expected_version',))
            return 200, {'ok':True,'changeset':Advanced(SelectedRevisions(service)).changeset(parts[1],parts[4],{**value,'id':parts[3]})}
        if parts == ['projects']:
            value = fields(body, ('path','name'))
            row, created = service.register(value['path'],value['name'])
            return (201 if created else 200), {'ok': True,'project':row,'created':created}
        if len(parts)==4 and parts[0]=='repositories' and ID.fullmatch(parts[1]) and parts[2:]==['identity','set']:
            value = fields(body, ('expected_version','field','value','expected_local','confirm'))
            return 200, {'ok': True, **service.set_identity(parts[1],value['expected_version'],field=value['field'],
                           value=value['value'],expected_local=value['expected_local'],confirm=value['confirm'])}
        if len(parts)==3 and ID.fullmatch(parts[1]):
            if parts[0]=='projects' and parts[2] in ('lock','unlock','archive','restore'):
                value = fields(body, ('expected_version',))
                return 200, {'ok': True,'project':service.transition(parts[1],parts[2],value['expected_version'])}
            if parts[0]=='repositories' and parts[2]=='initialize':
                value = fields(body, ('expected_version','confirm'))
                result = service.initialize(parts[1],value['expected_version'],confirm=value['confirm'])
                return (201 if result['created'] else 200), {'ok': True, **result}
    else:
        error('METHOD_NOT_ALLOWED','Only GET and POST are supported.',405)
    error('NOT_FOUND','Unknown or unimplemented revision endpoint.',404)


def handle_if_revision(handler, method):
    if not candidate(handler.path):
        return False
    try:
        # Caller is the ViewportHandler's post-admit branch. Legacy loopback
        # mode intentionally does not gain access to the new service.
        if not enabled() or getattr(handler.server, 'mc_gateway_verifier', None) is None:
            error('GATEWAY_AUTH_REQUIRED','Revision API requires authenticated hardened ingress.',403)
        path = urlsplit(handler.path)
        if path.fragment or path.scheme or path.netloc or '%' in path.path or '\\' in path.path:
            error('INVALID_PATH','Noncanonical revision path.')
        if path.path == ROOT + '/runtime-identity':
            # Signed ingress has already admitted this request. Observe the
            # live process without constructing a registry or probing Git.
            if method != 'GET':
                error('METHOD_NOT_ALLOWED', 'Runtime identity is read only.', 405)
            query_fields(path.query)
            status, payload = 200, {
                'ok': True, 'schema': 'revctrl.development-runtime.v1',
                'source_root': str(Path(__file__).resolve().parents[1]),
                'runtime_root': str(Path(handler.server.debug_root).resolve()),
                'pid': os.getpid(),
            }
        else:
            service = scope_config(handler.server)
            status, payload = dispatch(service,method,path.path,path.query,body_json(handler) if method=='POST' else None)
        if len(json.dumps(payload,ensure_ascii=True)) > MAX_RESPONSE:
            error('OBSERVATION_TOO_LARGE','Response exceeds revision API budget.',422)
    except RevisionError as exc:
        status,payload=exc.status,exc.payload()
    except (OSError, ValueError):
        status,payload=503,{'ok':False,'code':'REVISION_UNAVAILABLE','message':'Revision service could not complete the request.','retryable':True}
    handler._send_json(payload,status=status)
    return True
