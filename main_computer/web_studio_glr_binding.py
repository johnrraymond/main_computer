"""Installation-scoped operator binding to an external Great Library package.

No automatic discovery, Git checkout, package execution or per-site path override.
The existing package capture and deployment admission retain source-digest authority.
"""
import json
import yaml
from pathlib import Path
from main_computer.website_mutation_authority import authority, atomic_bytes, linked

SCHEMA = 'mcwp.web-studio.glr-binding.v1'
RELATIVE = Path('runtime/state/web-studio/great-library-package.json')


def _binding_path(root):
    root = Path(root).resolve()
    path = root / RELATIVE
    if path.resolve() != path or any(linked(p) for p in (path, *path.parents)):
        raise ValueError('Indirect Great Library binding path refused')
    return path


def _external(root, value):
    if not isinstance(value, str) or not value or len(value) > 4096 or any(ord(c) < 32 for c in value):
        raise ValueError('Absolute local Great Library package directory required')
    # Do not initiate SMB/device-path access from an operator form.
    if value.startswith(('//', '\\')):
        raise ValueError('Network or device package paths are not admitted')
    path = Path(value)
    if not path.is_absolute() or '..' in path.parts or not path.is_dir():
        raise ValueError('Absolute existing Great Library package directory required')
    if path.resolve() != path or any(linked(p) for p in (path, *path.parents)):
        raise ValueError('Indirect Great Library package directory refused')
    root = Path(root).resolve()
    if path == root or root in path.parents or path in root.parents:
        raise ValueError('Great Library package must be external to Main Computer')
    return path


def package_root(root):
    path = _binding_path(root)
    if not path.is_file():
        raise ValueError('External Great Library package is not registered')
    try:
        with path.open('rb') as stream:
            raw = stream.read(16385)
        if len(raw) > 16384:
            raise ValueError('Binding exceeds budget')
        value = json.loads(raw)
        if set(value) != {'schema', 'path'} or value['schema'] != SCHEMA:
            raise ValueError('Invalid binding schema')
        return _external(root, value['path'])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError('External Great Library package binding invalid or unavailable') from exc


def inspect(root):
    try:
        path = package_root(root)
        from main_computer.web_studio_glr_provision import package
        evidence, _ = package(root, source=path)
        return {'status':'registered', 'path':str(path), 'runtime_version':evidence['runtime_version'], 'source_digest':evidence['source_digest']}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError):
        return {'status':'unavailable', 'path':'', 'reason':'Register a valid external Great Library package directory'}


def register(root, value, *, write=False):
    from main_computer.web_studio_glr_provision import package
    with authority(root):
        path = _external(root, value)
        dest = _binding_path(root)
        try:
            evidence, _ = package(root, source=path)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, yaml.YAMLError) as exc:
            raise ValueError('External Great Library package failed contract or source validation') from exc
        if write:
            atomic_bytes(dest, (json.dumps({'schema':SCHEMA, 'path':str(path)}, indent=2)+'\n').encode())
        return {'status':'registered' if write else 'validated_not_written', 'path':str(path), 'runtime_version':evidence['runtime_version'], 'source_digest':evidence['source_digest'], 'write_performed':write}
