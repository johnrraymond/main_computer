"""WS02 transport: explicit project identity and optimistic revision admission."""
from http import HTTPStatus
from urllib.parse import parse_qs, urlsplit
from main_computer.website_mutation_authority import authority, MutationRecoveryError
from main_computer.website_project_manifest import (
    WebsiteProjectError, WebsiteRevisionConflict, _PROJECT_LOCK, validate_site_id,
    list_website_projects, read_website_project_files, create_local_platform_website_project,
    save_website_project_files, archive_website_project,
)

BASE = '/api/applications/web-studio/projects'
FIELDS = {'html', 'css', 'js', 'builder'}


def exact_id(value):
    if not isinstance(value, str) or validate_site_id(value) != value:
        raise WebsiteProjectError('Exact canonical website id required')
    return value


def handle_web_studio_projects(handler, method):
    root = handler.server.debug_root
    path = urlsplit(handler.path)
    try:
        if method == 'POST' and path.path == BASE + '/ai/propose':
            from main_computer.web_studio_ai import propose, cancel
            body = handler._read_json()
            if not isinstance(body, dict) or path.query:
                raise WebsiteProjectError('Exact AI proposal request required')
            site = exact_id(body.get('site_id'))
            from main_computer import web_studio_glr_local as glr
            from main_computer.website_project_manifest import load_website_project
            if site==glr.SITE and glr.external(load_website_project(root,site)):
                raise WebsiteProjectError('Great Library source belongs to Backend-Frontend; static AI editing refused')
            if set(body) == {'site_id', 'cancel_request_id'}:
                result = cancel(root, site, body['cancel_request_id'])
            else:
                result = propose(root, site, body, getattr(handler.server, 'config', None))
            handler._send_json({'ok': True, **result})
            return
        if method == 'GET' and path.path == BASE + '/runtime':
            from main_computer.web_studio_runtime import inspect_runtime
            query = parse_qs(path.query, strict_parsing=True, keep_blank_values=True)
            if set(query) != {'site'} or len(query['site']) != 1:
                raise WebsiteProjectError('Exact website address required')
            result = inspect_runtime(root, exact_id(query['site'][0]))
            handler._send_json({'ok': True, **result})
            return
        with authority(root):
            if method == 'GET' and path.path == BASE:
                result = {'sites': [{'id': p.id, 'name': p.name, 'kind': p.kind} for p in list_website_projects(root, ensure_defaults=False)]}
            elif method == 'GET' and path.path in (BASE + '/open', BASE + '/publishing', BASE + '/assets'):
                query = parse_qs(path.query, strict_parsing=True, keep_blank_values=True)
                visit_request = path.path == BASE + '/publishing' and set(query) == {'site', 'lane'}
                if (not visit_request and set(query) != {'site'}) or any(len(values) != 1 for values in query.values()):
                    raise WebsiteProjectError('Exact website address required')
                site = exact_id(query['site'][0])
                if visit_request:
                    from main_computer.web_studio_publishing import visit
                    result = visit(root, site, query['lane'][0])
                elif path.path == BASE + '/publishing':
                    from main_computer.web_studio_publishing import inspect
                    result = inspect(root, site)
                elif path.path == BASE + '/assets':
                    from main_computer.website_assets import describe
                    from main_computer.website_project_manifest import load_website_project, _website_revision
                    project = load_website_project(root, site)
                    from pathlib import Path
                    expected = Path(root).resolve() / 'runtime/websites' / site
                    if expected.resolve() != expected.absolute() or expected != project.path:
                        raise WebsiteProjectError('Linked website asset root refused')
                    revision = _website_revision(project)
                    assets = describe(project.path)
                    if _website_revision(project) != revision:
                        raise WebsiteRevisionConflict('Website changed during asset observation')
                    result = {'site_id': site, 'revision': revision, 'assets': assets}
                else:
                    result = read_website_project_files(root, site)
            elif method == 'POST':
                # Bound asset-bearing JSON before the generic HTTP reader allocates it.
                if path.path in (BASE + '/save', BASE + '/preview') and hasattr(handler, 'headers'):
                    length = int(handler.headers.get('Content-Length', '0'))
                    if not 0 <= length <= 64 * 1024 * 1024:
                        raise WebsiteProjectError('Website draft request exceeds transport budget')
                body = handler._read_json()
                if path.path == BASE + '/preview/release' and set(body) == {'token'}:
                    from main_computer.web_studio_preview import SERVICE
                    SERVICE.release(root, body['token'])
                    handler._send_json({'ok': True})
                    return
                site = exact_id(body.get('site_id'))
                if path.path == BASE + '/publishing':
                    from main_computer.web_studio_publishing import operation
                    result = operation(root, site, body)
                elif path.path == BASE + '/runtime':
                    from main_computer.web_studio_runtime import mutation
                    result = mutation(root, site, body)
                elif path.path == BASE + '/preview' and set(body) in ({'site_id', 'revision', 'overlay', 'mode'}, {'site_id', 'revision', 'overlay', 'mode', 'assets'}):
                    from main_computer import web_studio_glr_local as glr
                    from main_computer.website_project_manifest import load_website_project
                    if site==glr.SITE and glr.external(load_website_project(root,site)):
                        raise WebsiteProjectError('Use the published local lane for Great Library')
                    from main_computer.web_studio_preview import SERVICE
                    result = SERVICE.create(root, site, body['revision'], body['overlay'], body['mode'], assets=body.get('assets', {}))
                elif path.path == BASE + '/create' and set(body) == {'site_id', 'name'}:
                    if not isinstance(body['name'], str) or not 0 < len(body['name'].strip()) <= 128:
                        raise WebsiteProjectError('Website name required (1–128 characters)')
                    project, _ = create_local_platform_website_project(root, site, body['name'], allocate_unique_id=True)
                    result = read_website_project_files(root, project.id)
                elif path.path == BASE + '/save' and set(body) == {'site_id', 'revision', 'file', 'body'}:
                    if body['file'] not in FIELDS or not isinstance(body['body'], str) or not isinstance(body['revision'], str) or not body['revision']:
                        raise WebsiteProjectError('Exact file, text and observed revision required')
                    save_website_project_files(root, site, expected_revision=body['revision'], **{body['file']: body['body']})
                    result = read_website_project_files(root, site)
                elif path.path == BASE + '/save' and set(body) in ({'site_id', 'revision', 'files'}, {'site_id', 'revision', 'files', 'assets'}):
                    files = body['files']
                    if (not isinstance(files, dict) or (not files and not body.get('assets')) or not set(files) <= FIELDS
                            or not all(isinstance(value, str) for value in files.values())
                            or not isinstance(body['revision'], str) or not body['revision']):
                        raise WebsiteProjectError('Exact editable files, text and observed revision required')
                    # One revision check and one shared authority operation, not
                    # a sequence of independently admitted HTML/CSS saves.
                    save_website_project_files(root, site, expected_revision=body['revision'], assets=body.get('assets', {}), **files)
                    result = read_website_project_files(root, site)
                elif path.path == BASE + '/archive' and set(body) == {'site_id', 'revision', 'confirm'} and body['confirm'] is True and isinstance(body['revision'], str) and body['revision']:
                    result = {'archive': archive_website_project(root, site, expected_revision=body['revision'])}
                else:
                    raise WebsiteProjectError('Unsupported Web Studio operation or invalid arguments')
            else:
                raise WebsiteProjectError('Unsupported Web Studio operation')
        handler._send_json({'ok': True, **result})
    except (WebsiteRevisionConflict, MutationRecoveryError) as exc:
        handler._send_json({'ok': False, 'error': str(exc)}, HTTPStatus.CONFLICT)
    except (WebsiteProjectError, ValueError, TypeError) as exc:
        handler._send_json({'ok': False, 'error': str(exc)}, HTTPStatus.BAD_REQUEST)
    except Exception as exc:
        handler.server.signal('web-studio-project-error', error=exc)
        handler._send_json({'ok': False, 'error': 'Website project operation failed; inspect server evidence before retrying.'}, HTTPStatus.INTERNAL_SERVER_ERROR)
