"""Installation-scoped operator binding to an external Great Library package.

No automatic discovery, Git checkout, package execution or per-site path override.
The existing package capture and deployment admission retain source-digest authority.
"""
import json
import os
import subprocess
import yaml
from pathlib import Path
from main_computer.website_mutation_authority import authority, atomic_bytes, linked
from main_computer.web_studio_read_probe import run_read_probe

SCHEMA = 'mcwp.web-studio.glr-binding.v1'
RELATIVE = Path('runtime/state/web-studio/great-library-package.json')


def _binding_path(root):
    root = Path(root).resolve()
    path = root / RELATIVE
    if path.resolve() != path or any(linked(p) for p in (path, *path.parents)):
        raise ValueError('Indirect Great Library binding path refused')
    return path


def _nested_checkout(root, path):
    """Admit only a package inside an independently owned, ignored website checkout."""
    parts = path.relative_to(root).parts
    if (len(parts) != 4 or parts[:2] != ('runtime', 'websites')
            or parts[3] != 'great-library-runtime'):
        raise ValueError('Nested package must be in an independent website checkout')
    checkout = path.parent
    if not (checkout / '.git').is_dir() or linked(checkout / '.git'):
        raise ValueError('Nested website checkout requires its own Git directory')
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
    env['GIT_OPTIONAL_LOCKS'] = '0'
    def run(directory, *args):
        try:
            return run_read_probe(['git', '-C', str(directory), *args], env=env,
                                  timeout=15, check=True).stdout
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('Nested website Git ownership could not be verified') from exc
    for directory in (root, checkout):
        actual = Path(os.fsdecode(run(directory, 'rev-parse', '--show-toplevel').strip())).resolve()
        common = Path(os.fsdecode(run(directory, 'rev-parse', '--git-common-dir').strip()))
        common = (directory / common).resolve()
        if actual != directory or common != (directory / '.git').resolve():
            raise ValueError('Nested website requires independent Git authority')
    relative = checkout.relative_to(root).as_posix()
    if run(root, 'ls-files', '-z', '--', relative):
        raise ValueError('Nested website is tracked by Main Computer')
    run(root, 'check-ignore', '--quiet', '--', relative + '/')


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
    if path == root or path in root.parents:
        raise ValueError('Great Library package must be independently owned')
    if root in path.parents:
        _nested_checkout(root, path)
    return path


def binding_snapshot(root):
    """Bounded local binding input; no Git or external package traversal."""
    try:
        path = _binding_path(root)
        if not path.is_file():
            return b''
        with path.open('rb') as stream:
            return stream.read(16385)
    except (OSError, ValueError):
        return b''


def package_root(root, *, snapshot=None):
    if snapshot is None:
        path = _binding_path(root)
        if not path.is_file():
            raise ValueError('External Great Library package is not registered')
    elif not snapshot:
        raise ValueError('External Great Library package is not registered')
    try:
        if snapshot is None:
            with path.open('rb') as stream:
                raw = stream.read(16385)
        else:
            raw = snapshot
        if len(raw) > 16384:
            raise ValueError('Binding exceeds budget')
        value = json.loads(raw)
        if set(value) != {'schema', 'path'} or value['schema'] != SCHEMA:
            raise ValueError('Invalid binding schema')
        return _external(root, value['path'])
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise ValueError('External Great Library package binding invalid or unavailable') from exc


def inspect(root, *, snapshot=None):
    try:
        path = package_root(root, snapshot=snapshot)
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
