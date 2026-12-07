"""WS02 transport: explicit project identity and optimistic revision admission."""
from http import HTTPStatus
from urllib.parse import parse_qs, urlsplit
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
        with _PROJECT_LOCK:
            if method == 'GET' and path.path == BASE:
                result = {'sites': [{'id': p.id, 'name': p.name, 'kind': p.kind} for p in list_website_projects(root, ensure_defaults=False)]}
            elif method == 'GET' and path.path == BASE + '/open':
                query = parse_qs(path.query, strict_parsing=True)
                if set(query) != {'site'} or len(query['site']) != 1:
                    raise WebsiteProjectError('Exact website address required')
                result = read_website_project_files(root, exact_id(query['site'][0]))
            elif method == 'POST':
                body = handler._read_json()
                if path.path == BASE + '/preview/release' and set(body) == {'token'}:
                    from main_computer.web_studio_preview import SERVICE
                    SERVICE.release(root, body['token'])
                    handler._send_json({'ok': True})
                    return
                site = exact_id(body.get('site_id'))
                if path.path == BASE + '/preview' and set(body) == {'site_id', 'revision', 'overlay', 'mode'}:
                    from main_computer.web_studio_preview import SERVICE
                    result = SERVICE.create(root, site, body['revision'], body['overlay'], body['mode'])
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
                elif path.path == BASE + '/save' and set(body) == {'site_id', 'revision', 'files'}:
                    files = body['files']
                    if (not isinstance(files, dict) or not files or not set(files) <= FIELDS
                            or not all(isinstance(value, str) for value in files.values())
                            or not isinstance(body['revision'], str) or not body['revision']):
                        raise WebsiteProjectError('Exact editable files, text and observed revision required')
                    # One revision check and one shared authority operation, not
                    # a sequence of independently admitted HTML/CSS saves.
                    save_website_project_files(root, site, expected_revision=body['revision'], **files)
                    result = read_website_project_files(root, site)
                elif path.path == BASE + '/archive' and set(body) == {'site_id', 'revision', 'confirm'} and body['confirm'] is True and isinstance(body['revision'], str) and body['revision']:
                    result = {'archive': archive_website_project(root, site, expected_revision=body['revision'])}
                else:
                    raise WebsiteProjectError('Unsupported Web Studio operation or invalid arguments')
            else:
                raise WebsiteProjectError('Unsupported Web Studio operation')
        handler._send_json({'ok': True, **result})
    except WebsiteRevisionConflict as exc:
        handler._send_json({'ok': False, 'error': str(exc)}, HTTPStatus.CONFLICT)
    except (WebsiteProjectError, ValueError, TypeError) as exc:
        handler._send_json({'ok': False, 'error': str(exc)}, HTTPStatus.BAD_REQUEST)
    except Exception as exc:
        handler.server.signal('web-studio-project-error', error=exc)
        handler._send_json({'ok': False, 'error': 'Website project operation failed; inspect server evidence before retrying.'}, HTTPStatus.INTERNAL_SERVER_ERROR)
