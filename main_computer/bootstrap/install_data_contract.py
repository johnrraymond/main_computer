"""Package-bound data revisions, not Python source equality.

The one historical bridge certifies exactly the shipped RC04M2 owner. It is
not a general source-comparison rule or an admission of pre-migration builds.
Unknown owners, revisions, altered history and unregistered reverse paths fail
closed. Never execute code from a retained package to discover its contract.
"""
from __future__ import annotations
import hashlib
from pathlib import Path
from . import install_migrations as I, upgrade as U
from main_computer import navigation_receipt_migrations as N

PATH = 'main_computer/install_data_contract.json'
SCHEMA = 'mc.install-data-contract.v1'
OWNER = 'navigation-export-receipts'
LEGACY_SOURCES = {
    'main_computer/bootstrap/install_migrations.py':'6dd083205d0881993f59efb48e8cb7919e581a67baaa356cb0611b5ef6ef2930',
    'main_computer/bootstrap/install_state_migrations.py':'8c58ce649d19405da54525821fd0f06e8fb8d65647071c0d306399314ff42f22',
    'main_computer/navigation_receipt_migrations.py':'bd1aaf740d5b966cc8053844a38893b4dec384c9201c0182bdc5c2e3d06b02ee',
    'main_computer/mcel_navigation_receipts.py':'519863701089bd659eaddc81f2e485e8d2acdd6257170c7789ee45d9cd6c1b7a',
}


def _steps(entries):
    return [{'revision':m.revision, 'name':m.name, 'checksum':m.checksum} for m in entries]


def declaration(*, revision=None):
    from . import install_state_migrations as M
    if {o.name for o in M.OWNERS} != {OWNER}:
        raise RuntimeError('ROLLBACK_UNREGISTERED_CONTRACT_OWNER')
    registry = I._registry(N.REGISTRY)
    reverse = I.reverse_registry(registry, N.REVERSE_REGISTRY)
    n = len(registry) if revision is None else revision
    if type(n) is not int or not 1 <= n <= len(registry):
        raise RuntimeError(f'ROLLBACK_UNKNOWN_CONTRACT_REVISION: {n}')
    return {'schema':SCHEMA, 'owners':{OWNER:{'scope':'navigation-library-sha256-v1',
        'witness':'export-receipts-semantic-v1', 'revision':n, 'history':_steps(registry[:n]),
        'reverse':{str(r):v.checksum for r,v in reverse.items() if r<=n}}}}


def verify_declaration(value):
    try:
        n = value['owners'][OWNER]['revision']
        expected = declaration(revision=n)
        # A retained release need not advertise reverse transitions registered
        # later. Every advertised transition must still match the authority.
        actual = value['owners'][OWNER]['reverse']
        if not isinstance(actual, dict) or any(expected['owners'][OWNER]['reverse'].get(k)!=v for k,v in actual.items()):
            raise ValueError('unknown reverse registration')
        expected['owners'][OWNER]['reverse'] = actual
        if value != expected:
            raise ValueError('unknown owner, scope, witness or migration history')
        return n
    except (KeyError, TypeError, ValueError, RuntimeError) as exc:
        raise RuntimeError(f'ROLLBACK_DATA_CONTRACT_INCOMPATIBLE: {exc}') from exc


def _raw(tree, rel, inventory):
    path = tree / rel
    U.check_ancestry(path)
    if not path.is_file() or path.stat().st_nlink != 1 or rel not in inventory:
        raise RuntimeError(f'ROLLBACK_CONTRACT_FILE_NOT_IN_PACKAGE: {rel}')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=inventory[rel]:
        raise RuntimeError(f'ROLLBACK_PACKAGE_HASH_MISMATCH: {path}')
    return raw


def normalized(raw):
    return raw.removeprefix(b'\xef\xbb\xbf').replace(b'\r\n',b'\n').replace(b'\r',b'\n')


def read(tree, inventory, *, label):
    import json
    if PATH in inventory:
        value = json.loads(_raw(tree, PATH, inventory).decode('utf-8-sig'))
        verify_declaration(value)
        # These executable authorities must be present and intact, but their
        # source is not compared against any other build.
        for rel in (*LEGACY_SOURCES, 'main_computer/bootstrap/install_data_contract.py'):
            _raw(tree,rel,inventory)
        return value
    if (tree / PATH).exists():
        raise RuntimeError(f'ROLLBACK_CONTRACT_FILE_NOT_IN_PACKAGE: {PATH}')
    # Exact, bounded bridge for the migration-enabled RC04M2 release. New
    # packages must declare their data contract; never infer it from a diff.
    for rel, digest in LEGACY_SOURCES.items():
        if rel not in inventory:
            raise RuntimeError(f'ROLLBACK_{label.upper()}_MIGRATION_CONTRACT_ABSENT: {rel} not-in-package-inventory')
        observed = hashlib.sha256(normalized(_raw(tree,rel,inventory))).hexdigest()
        if observed != digest:
            raise RuntimeError(f'ROLLBACK_UNCERTIFIED_LEGACY_CONTRACT: {label}:{rel} expected={digest} observed={observed}')
    value = declaration(revision=1)
    if value['owners'][OWNER]['history'][0]['checksum'] != 'f25dc9a5e13847ba594850850f62bef566a8fc15814143b996f6dabf2e2c7388':
        raise RuntimeError('ROLLBACK_LEGACY_REVISION_HISTORY_CHANGED')
    value['owners'][OWNER]['reverse'] = {}
    return value


def validate_shipped(root):
    """Installer/runtime verify the declaration against their own registry."""
    path = Path(root)/PATH
    U.check_ancestry(path)
    manifest = Path(root)/'scripts/windows/post-install-manifest.json'
    expected = None
    if manifest.is_file():
        U.check_ancestry(manifest)
        expected = U.read_json(manifest).get('files',{}).get(PATH)
    if expected is not None and (not path.is_file() or U.sha(path)!=expected):
        raise RuntimeError('INSTALL_DATA_CONTRACT_PACKAGE_HASH_MISMATCH')
    if path.exists():
        U.check_ancestry(path)
        if U.read_json(path) != declaration():
            raise RuntimeError('INSTALL_DATA_CONTRACT_REGISTRY_DRIFT')


def transitions(current, target):
    a,b = verify_declaration(current),verify_declaration(target)
    if b>a:
        raise RuntimeError(f'ROLLBACK_TARGET_DATA_REVISION_NEWER: current={a} target={b}')
    reverse = current['owners'][OWNER]['reverse']
    missing = [n for n in range(a,b,-1) if str(n) not in reverse]
    if missing:
        raise RuntimeError(f'ROLLBACK_REVERSE_MIGRATION_NOT_REGISTERED: owner={OWNER} revisions={missing}')
    return a,b


def validate(path, revision):
    return I.verify(path,N.REGISTRY[:revision])


def transform(path, current, target):
    a,b = transitions(current,target)
    validate(path,a)
    if a==b:
        return {'from_revision':a,'to_revision':b,'applied':[],'reverted':[], 'status':'PASS','store':Path(path).name}
    return I.downgrade(path,N.REGISTRY[:a],tuple(r for r in N.REVERSE_REGISTRY if r.revision<=a),
                       target=b,witness=N.logical_digest_connection)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description='Generate or check the shipped install data contract')
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    root=Path(__file__).resolve().parents[2]
    if a.check:
        if not (root/PATH).is_file(): raise SystemExit('INSTALL_DATA_CONTRACT_MISSING')
        validate_shipped(root)
    else:
        U.atomic_json(root/PATH,declaration())
    print(f'MC INSTALL DATA CONTRACT PASS path={root/PATH}',flush=True)
