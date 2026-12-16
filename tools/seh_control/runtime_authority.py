"""Read-only canonical SEH connection verification shared with operator tools.

No Git source discovery, deployment publication, recovery, or CLI imports.
The resident runtime uses the same identity and remote trust checks as the
operator; this module is not a second authority or a deployment executor.
"""
from __future__ import annotations

import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from tools.coolify_client import CoolifyClient
from . import identity as st
from . import deployment_state as ds

DOCKERFILE = '/deploy/seh/Dockerfile'
_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')
CANONICAL_APPLICATION_NAME = 'Secure External Hub'
CANONICAL_DESCRIPTION = 'Main Computer external relay'
_LEGACY_MARKER = re.compile(
    r'main-computer-seh:git-v(?:1|2|3) target=([A-Za-z0-9_.-]+)'
    r'(?: org=[A-Za-z0-9_.-]+)?(?: slh=[A-Za-z0-9_.-]+)?\Z'
)
_EXPECTED_GITHUB_REPOSITORY = 'johnrraymond/main_computer'


class SEHGitError(ValueError):
    """Verified SEH Git/source refusal (no automatic publication)."""

    def __init__(self, message: str, *, git_command: str = ''):
        super().__init__(message)
        self.git_command = git_command


class SEHRemoteUnreachable(SEHGitError):
    """Only Coolify transport unavailability, never a remote trust refusal."""


def _json_digest(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _api(client, method: str, path: str, body: dict | None = None):
    """Adapt Hub Control's Coolify response to a strict, redacted SEH interface."""
    try:
        answer = client.request(method, path, body)
        if hasattr(answer, 'ok'):
            if not answer.ok:
                if answer.status == 0:
                    raise SEHRemoteUnreachable('Coolify transport unavailable')
                raise SEHGitError(f'Coolify {method} {path.split("?")[0]} returned HTTP {answer.status}')
            return answer.body
        return answer
    except SEHGitError:
        raise
    except Exception as exc:
        # Never stringify a connector exception; it might include a bearer token.
        raise SEHGitError(f'Coolify {method} failed: {type(exc).__name__}') from None


def _registered_application(client, application_uuid: str) -> dict | None:
    """Only an explicit Coolify HTTP 404 means the UUID was deleted.

    Unauthorized, unreachable, malformed, or conflicting responses are NOT
    permission to create a replacement application.
    """
    path = f'/api/v1/applications/{application_uuid}'
    try:
        response = client.request('GET', path)
    except Exception as exc:
        raise SEHGitError('Coolify application lookup failed: ' + type(exc).__name__) from None
    if hasattr(response, 'ok'):
        if not response.ok:
            if response.status == 404:
                return None
            if response.status == 0:
                raise SEHRemoteUnreachable('Coolify application lookup unavailable')
            raise SEHGitError('Coolify application lookup returned HTTP ' + str(response.status))
        response = response.body
    if not isinstance(response, dict) or response.get('uuid') != application_uuid:
        raise SEHGitError('Coolify application lookup returned a conflicting or malformed UUID')
    return response


def _items(value, key: str) -> list[dict]:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    if isinstance(value, dict) and isinstance(value.get(key), list):
        return [v for v in value[key] if isinstance(v, dict)]
    raise SEHGitError('Coolify returned an invalid ' + key + ' inventory')


def _origin(controller: dict) -> str:
    value = next((controller[k] for k in ('url','coolify_url','api_url','base_url') if controller.get(k)), None)
    parts = urlsplit(str(value or ''))
    if (parts.scheme not in ('https','http') or not parts.hostname or parts.username or parts.password or
            parts.query or parts.fragment or parts.path not in ('', '/')):
        raise SEHGitError('Invalid Coolify management origin in selected SEH identity')
    return str(value).rstrip('/')


def _canonical_selection(root: Path, network: str) -> tuple[dict, dict, int, str]:
    """Resolve the one migrated deployment without any user-selected alias."""
    _, verified, document = st.read(root, network, 'remote-metadata')
    identity_record = st.deployment_record(document, network)
    if identity_record is None:
        raise SEHGitError('No verified SEH controller identity; migrate identity first')
    record = ds.selected(root, network, identity_record)
    uuid = record['deployment'].get('application_uuid')
    if not isinstance(uuid, str) or not _ID.fullmatch(uuid):
        raise SEHGitError('Canonical deployment has no valid Coolify application UUID')
    ctl = record['coolify']['controller']
    if ctl.get('enabled') is False:
        raise SEHGitError('Canonical Coolify controller is disabled')
    return record, ctl, verified.binding.generation, verified.binding.content_hash.digest


def _operational_binding(record: dict) -> tuple[str, str]:
    return ds.identity_binding(record), _json_digest(record['deployment'])


def _canonical_placement(client, record: dict) -> dict:
    """Bind UUID to the project's environment and server, not application name."""
    git = record['deployment'].get('git') or {}
    ids = {k: git.get(k) for k in ('project_uuid', 'environment_uuid', 'server_uuid')}
    if any(not isinstance(v, str) or not _ID.fullmatch(v) for v in ids.values()):
        raise SEHGitError('Canonical deployment is missing verified Coolify placement UUIDs')
    environments = _items(_api(client, 'GET',
                       f"/api/v1/projects/{ids['project_uuid']}/environments"), 'environments')
    chosen = [e for e in environments if e.get('uuid') == ids['environment_uuid']]
    if len(chosen) != 1 or not isinstance(chosen[0].get('name'), str) or not chosen[0]['name']:
        raise SEHGitError('Canonical SEH environment UUID is not uniquely registered')
    return {**ids, 'environment_name': chosen[0]['name']}


def _verify_canonical_metadata(app: dict) -> str:
    """Recognize the exact older service convention only for guarded migration."""
    name, marker = app.get('name'), app.get('description')
    if name == CANONICAL_APPLICATION_NAME and marker == CANONICAL_DESCRIPTION:
        return 'CANONICAL'
    if not isinstance(name, str) or not isinstance(marker, str):
        raise SEHGitError('Unrecognized Coolify application metadata; refusing adoption')
    match = _LEGACY_MARKER.fullmatch(marker)
    if not match or name != 'mc-seh-' + match.group(1):
        raise SEHGitError('Unrecognized Coolify ownership marker; refusing adoption')
    return 'LEGACY_VERIFIED'


def _github_repository(value: object) -> str | None:
    """Canonicalize a limited set of credential-free GitHub source forms."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw or any(c.isspace() for c in raw):
        return None
    if raw.startswith('git@github.com:'):
        slug = raw[len('git@github.com:'):]
    elif '://' in raw:
        parts = urlsplit(raw)
        try:
            invalid_port = parts.port is not None
        except ValueError:
            return None
        if (parts.hostname or '').lower() != 'github.com' or parts.password or \
                parts.query or parts.fragment or invalid_port:
            return None
        if parts.scheme == 'https' and parts.username is None:
            slug = parts.path.lstrip('/')
        elif parts.scheme == 'ssh' and parts.username == 'git':
            slug = parts.path.lstrip('/')
        else:
            return None
    else:
        slug = raw
    slug = slug.rstrip('/')
    if slug.lower().endswith('.git'):
        slug = slug[:-4]
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', slug):
        return None
    return slug.lower()


def _verify_canonical_source(app: dict) -> None:
    """Verify the configured Git repo, not whether the operator pushed HEAD.

    Coolify's GET application payload uses git_repository for Git apps;
    git_full_url is a documented alternate presentation. Never treat a
    missing or different repository as proof that a git push is needed.
    """
    sources = [(field, app[field]) for field in ('git_repository', 'repository', 'git_full_url')
               if isinstance(app.get(field), str) and app[field].strip()]
    if not sources:
        raise SEHGitError('Coolify application Git repository cannot be verified: '
                          'no repository source field was returned for the registered UUID. '
                          'A Git push will not change this Coolify configuration')
    # Refuse contradictory API fields rather than trusting whichever happens
    # to be first. A verified UUID is not authorization to adopt a new source.
    for source_field, source_value in sources:
        repo = _github_repository(source_value)
        if repo != _EXPECTED_GITHUB_REPOSITORY:
            observed = 'github.com/' + repo if repo else 'unrecognized or unsafe repository value'
            raise SEHGitError('Coolify application Git repository cannot be verified: '
                              f'{source_field} identifies {observed}, not the expected Main Computer repository. '
                              'A Git push will not change this Coolify configuration')
    dockerfile = app.get('dockerfile_location')
    if dockerfile not in (DOCKERFILE, DOCKERFILE.lstrip('/')):
        raise SEHGitError('Coolify application SEH Dockerfile cannot be verified: '
                          'the existing application is not configured with the expected SEH Dockerfile. '
                          'A Git push will not change this Coolify configuration')


def _trust_snapshot(client, uuid: str) -> list[dict]:
    """Compare trust env rows exactly; never modify the remote trust anchor."""
    rows = _items(_api(client, 'GET', f'/api/v1/applications/{uuid}/envs'), 'envs')
    keys = {'SEH_SLH_ID', 'SEH_SLH_PUBLIC_KEY_B64', 'SEH_ORGANIZATION_ID'}
    trust = [deepcopy(r) for r in rows if r.get('is_preview') is not True and r.get('key') in keys]
    if len({r['key'] for r in trust}) != len(trust):
        raise SEHGitError('Duplicate remote SEH trust environment fields; refusing metadata change')
    return sorted(trust, key=lambda r: r['key'])


def _verify_application_placement(client, candidate: dict, place: dict) -> None:
    """Verify live placement using Coolify GET fields, not POST-only UUIDs.

    Coolify's application-detail API documents environment_id, but does not
    promise project_uuid, server_uuid or environment_name. The environment ID
    is checked against the selected project's environment; the application's
    membership in the selected server's resources verifies its server. No
    missing field is treated as a matching value.
    """
    environment = candidate.get('environment')
    nested = environment if isinstance(environment, dict) else {}

    project_uuid = candidate.get('project_uuid')
    if project_uuid and project_uuid != place['project_uuid']:
        raise SEHGitError('SEH application project does not match requested placement')
    server_uuid = candidate.get('server_uuid')
    if server_uuid and server_uuid != place['server_uuid']:
        raise SEHGitError('SEH application server does not match requested placement')
    env_name = candidate.get('environment_name') or nested.get('name')
    if env_name and env_name != place['environment_name']:
        raise SEHGitError('SEH application environment does not match requested placement')
    env_uuid = candidate.get('environment_uuid') or nested.get('uuid')
    if env_uuid and env_uuid != place['environment_uuid']:
        raise SEHGitError('SEH application environment UUID does not match requested placement')

    # The real Coolify GET /applications/{uuid} usually provides an integer
    # environment_id instead of a project UUID. Fetch the environment *within*
    # the already verified project, and compare the actual database IDs.
    environment_id = candidate.get('environment_id')
    if environment_id is not None:
        expected = _api(client, 'GET',
                        f"/api/v1/projects/{place['project_uuid']}/{place['environment_uuid']}")
        if (not isinstance(expected, dict) or expected.get('id') is None or
                str(expected['id']) != str(environment_id)):
            raise SEHGitError('SEH application environment ID does not match requested project/environment')
    elif not (project_uuid == place['project_uuid'] and
              (env_name == place['environment_name'] or env_uuid == place['environment_uuid'])):
        raise SEHGitError('SEH application project/environment cannot be verified: no environment_id')

    if not server_uuid:
        # The application GET response may omit server_uuid too. Coolify's
        # /servers/{uuid}/resources endpoint independently lists the actual
        # resources hosted by that server, including this application's UUID.
        resources = _items(_api(client, 'GET',
                       f"/api/v1/servers/{place['server_uuid']}/resources"), 'resources')
        if not any(resource.get('uuid') == candidate.get('uuid') for resource in resources):
            raise SEHGitError('SEH application is not listed on selected Coolify server')


def _diagnostic_env_value(rows: list[dict], name: str) -> dict:
    """Resolve a Coolify env value by *validation*, never field precedence.

    Coolify may provide a masked/encoded ``real_value`` alongside the usable
    ``value``. Accept a well-formed value from either only if the other field
    does not contain a different well-formed value. Ambiguity is fail-closed.
    Public keys are validated as P-256 PEM before any comparison.
    """
    from main_computer.slh.authenticator import load_public_key

    selected = [row for row in rows if row.get('key') == name and row.get('is_preview') is not True]
    if len(selected) > 1:
        return {'state': 'DUPLICATE', 'value': None}
    if not selected:
        return {'state': 'MISSING', 'value': None}

    candidates = set()
    masked = False
    nonempty = False
    for attribute in ('value', 'real_value'):
        raw = selected[0].get(attribute)
        if not isinstance(raw, str) or not raw.strip():
            continue
        nonempty = True
        actual = raw.strip()
        if (re.fullmatch(r'[\*\x95\u2022Xx]{4,}', actual) or
                actual.lower() in ('[hidden]', '[redacted]', '<redacted>')):
            masked = True
            continue
        # Some Coolify versions return a JSON-quoted real_value. Do not
        # interpret arbitrary JSON types or transform real key material.
        if actual.startswith('"') and actual.endswith('"'):
            try:
                decoded = json.loads(actual)
                if isinstance(decoded, str):
                    actual = decoded
            except ValueError:
                pass
        if name == 'SEH_SLH_PUBLIC_KEY_B64':
            try:
                pem = base64.b64decode(actual, validate=True)
                load_public_key(pem.decode('ascii'))
            except (ValueError, TypeError, UnicodeError):
                continue
        elif not _ID.fullmatch(actual):
            continue
        candidates.add(actual)

    if len(candidates) > 1:
        return {'state': 'AMBIGUOUS', 'value': None}
    if candidates:
        return {'state': 'VISIBLE', 'value': candidates.pop()}
    return {'state': 'MASKED' if masked else 'INVALID' if nonempty else 'EMPTY', 'value': None}


def _client(controller: dict):
    # Same configured origin and no retries as the existing operator transport.
    return CoolifyClient(_origin(controller), controller['api_token'], retries=0)
