"""Read-only projection of the explicitly registered external Great Library package.
No site-supplied path, environment values, service creation or network requests.
"""
import hashlib
import json
from pathlib import Path
import re
import yaml

NAMESPACE = '/api/v1'

UPLOAD = ('POST', '/api/v1/publications/{pid}/editions')
DOWNLOADS = {('GET', '/api/v1/editions/{eid}/assets/{role}'), ('GET', '/api/v1/editions/{eid}/content')}
LIMIT = 1024 * 1024
UPLOAD_LIMIT = 12 * LIMIT
DOWNLOAD_LIMIT = 8 * LIMIT
METHODS = {'get', 'post', 'put', 'patch', 'delete', 'head', 'options'}


def _read(root, name, limit):
    path = root / name
    from main_computer.website_mutation_authority import linked
    if path.resolve() != path.absolute() or any(linked(p) for p in (path, *path.parents)) or not path.is_file():
        raise ValueError('Missing or indirect runtime contract file')
    with path.open('rb') as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('Runtime contract exceeds budget')
    return raw


def contract(root):
    root = Path(root).absolute()
    manifest = json.loads(_read(root, 'runtime.json', 65536))
    p = manifest['web_studio']; d = manifest['deployment']
    if (manifest['schema'] != 'mcwp.runtime.v1' or manifest['runtime_id'] != 'great-library'
            or manifest['api_version'] != 'v1' or p['schema'] != 'mcwp.packaged-runtime.v1'
            or p['api_namespace'] != NAMESPACE or p['openapi_file'] != 'contracts/openapi-v1.json'
            or p['capabilities'] != ['publication','catalogue','assets','identity','commerce','entitlements']
            or manifest['endpoints'] != {'health':'/healthz','readiness':'/readyz','identity':'/api/v1/runtime','openapi':'/openapi.json'}
            or p['production_commerce_enabled'] is not False
            or p['transport'] != {'request_bytes': UPLOAD_LIMIT, 'asset_response_bytes': DOWNLOAD_LIMIT}
            or d['mode'] != 'compose' or d['dockerfile'] != 'Dockerfile'
            or d['compose_file'] != 'compose.yaml' or d['container_port'] != 8080
            or set(d['persistent_volumes']) != {'database','assets','monetary_fence'}
            or d['required_environment'] != ['GLR_DB_PASSWORD']
            or set(d['optional_environment']) != {'GLR_NETWORK_SCOPE','GLR_OPERATOR_WALLETS'}):
        raise ValueError('Unqualified packaged runtime contract')
    raw = _read(root, p['openapi_file'], 256 * 1024)
    if hashlib.sha256(raw).hexdigest() != p['openapi_sha256']:
        raise ValueError('OpenAPI digest mismatch')
    spec = json.loads(raw)
    if spec['info']['version'] != manifest['runtime_version'] or not isinstance(spec['paths'], dict):
        raise ValueError('OpenAPI identity mismatch')
    routes = []
    for path, operations in sorted(spec['paths'].items()):
        if not re.fullmatch(r'/(?:[A-Za-z0-9_.-]+|\{[A-Za-z_][A-Za-z0-9_]*\})(?:/(?:[A-Za-z0-9_.-]+|\{[A-Za-z_][A-Za-z0-9_]*\}))*', path):
            raise ValueError('Invalid API path')
        for method, op in sorted(operations.items()):
            if method not in METHODS or not isinstance(op, dict):
                raise ValueError('Invalid API operation')
            key = (method.upper(), path)
            monetary = path.startswith(NAMESPACE + '/culturecoin/') or path.endswith('/offering')
            # Describe every operation; do not admit internal, operator or monetary writes.
            binding = ('internal' if not path.startswith(NAMESPACE + '/') or path.startswith(NAMESPACE+'/operator/')
                       else 'commerce_locked' if monetary and method != 'get' else 'website')
            routes.append({'method': key[0], 'path': path, 'binding': binding,
                           'operation_id': op['operationId'], 'bearer_declared': bool(op.get('security')),
                           'request_bytes': UPLOAD_LIMIT if key == UPLOAD else LIMIT,
                           'response_bytes': DOWNLOAD_LIMIT if key in DOWNLOADS else LIMIT})
    keys = {(r['method'],r['path']) for r in routes}
    if not {UPLOAD, *DOWNLOADS, ('GET',NAMESPACE+'/auth/scope')} <= keys:
        raise ValueError('Required runtime routes absent')
    compose = yaml.safe_load(_read(root,'compose.yaml',65536))
    services = compose['services']; volumes = compose['volumes']; api = services['great-library']; db = services['database']
    if (set(services) != {'great-library','database'} or set(volumes) != set(d['persistent_volumes'])
            or api['build'] != {'context':'.','dockerfile':'Dockerfile'} or api.get('ports') or db.get('ports')
            or api['depends_on'] != ['database'] or api['expose'] != ['8080']
            or db['image'] != 'postgres:16-alpine'
            or set(api['volumes']) != {'assets:/var/lib/great-library/assets','monetary_fence:/var/lib/great-library/fence'}
            or db['volumes'] != ['database:/var/lib/postgresql/data']):
        raise ValueError('Unqualified runtime dependency topology')
    _read(root,'Dockerfile',65536)
    return {'status':'described_not_provisioned','runtime_id':manifest['runtime_id'],
            'runtime_version':manifest['runtime_version'],'api_version':manifest['api_version'],
            'schema_version':manifest['schema_version'],'api_namespace':NAMESPACE,
            'capabilities':p['capabilities'],'endpoints':manifest['endpoints'],
            'database_image':db['image'],'persistent_volumes':d['persistent_volumes'],
            'configuration':{'secret_names':d['required_environment'],
                             'operator_configuration':d['optional_environment'],
                             'deployment_identity':'runtime-owned persistent database UUID'},
            'production_commerce_enabled':False,'openapi_sha256':p['openapi_sha256'],
            'routes':routes,'openapi':spec}


def inspect(repo_root, *, snapshot=None):
    try:
        from main_computer.web_studio_glr_binding import package_root
        return contract(package_root(repo_root, snapshot=snapshot))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError):
        return {'status':'unavailable','runtime_id':'great-library',
                'reason':'Register an available, compatible external Great Library package; provisioning blocked'}
