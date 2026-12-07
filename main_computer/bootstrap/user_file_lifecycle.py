"""Versioned, non-authoritative user files across upgrades and reverts.

Only registered portable document owners may transform or defer files. No
receipt, database, identity, runtime configuration or external authority is
eligible. The existing moved/displaced trees are the byte-preserving backups.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import re
import os
from . import upgrade as U
from .install_root import install_archive_root

CONTRACT = 'main_computer/install_user_file_contract.json'
PENDING = 'runtime/install-lifecycle/deferred-user-files.json'
SCHEMA = 'mc.install-user-files.v1'
PORTABLE = ('documents/', 'spreadsheets/', 'runtime/document_editor_drafts/',
            'runtime/mcel_document_candidate_drafts/', 'runtime/onlyoffice/workbooks/')


@dataclass(frozen=True)
class Owner:
    name: str
    suffix: str
    write_revision: int
    readable: tuple[int, ...]
    known: tuple[int, ...]
    inspect: object  # bytes -> int; validate full format, not just header
    forward: object  # (bytes, target revision) -> bytes
    witness: object  # bytes -> semantic preservation witness
    prefixes: tuple[str, ...] = ('documents/', 'spreadsheets/')


# Add a real owner only when a shipped user-file format changes. Existing
# ordinary document formats are carried byte-for-byte. Tests register a
# disposable format; no fictitious production migration is shipped.
OWNERS: tuple[Owner, ...] = ()


def registry():
    result = {}
    suffixes = set()
    for o in OWNERS:
        if (not re.fullmatch(r'[a-z0-9-]+', o.name) or o.name in result
                or not re.fullmatch(r'\.[a-z0-9]+', o.suffix) or o.suffix in suffixes
                or o.suffix in ('.db', '.sqlite', '.sqlite3', '.wal', '.shm', '.journal')
                or not o.prefixes or not set(o.prefixes) <= set(PORTABLE)
                or o.write_revision not in o.readable or not set(o.readable) <= set(o.known)):
            raise RuntimeError('USER_FILE_INVALID_OWNER_REGISTRY')
        result[o.name] = o; suffixes.add(o.suffix)
    return result


def declaration():
    return {'schema': SCHEMA, 'owners': {o.name: {'suffix': o.suffix,
            'write_revision': o.write_revision, 'readable': list(o.readable), 'prefixes': list(o.prefixes)} for o in registry().values()}}


def relative(rel):
    from .data_recovery import safe_relative
    safe_relative(rel)
    return rel


def owner_for(rel):
    relative(rel)
    if not rel.casefold().startswith(PORTABLE) or any(part.startswith('.') for part in rel.split('/')):
        return None
    return next((o for o in registry().values() if Path(rel).suffix.lower() == o.suffix and rel.casefold().startswith(o.prefixes)), None)


def regular(root, rel):
    relative(rel)
    p = root / rel
    U.check_ancestry(p)
    if not p.is_file() or p.stat().st_nlink != 1:
        raise RuntimeError(f'USER_FILE_REGULAR_FILE_REQUIRED: {p}')
    return p


def digest_if_present(root, rel):
    p = root / relative(rel)
    U.check_ancestry(p)
    return U.sha(regular(root, rel)) if p.exists() else None


def read_contract(tree, inventory, *, incoming=False):
    p = tree / CONTRACT
    if CONTRACT not in inventory:
        U.check_ancestry(p)
        if p.exists(): raise RuntimeError('USER_FILE_UNBOUND_CONTRACT')
        if incoming and registry(): raise RuntimeError('USER_FILE_INCOMING_CONTRACT_REQUIRED')
        return {'schema': SCHEMA, 'owners': {}}
    if U.sha(regular(tree, CONTRACT)) != inventory[CONTRACT]:
        raise RuntimeError('USER_FILE_CONTRACT_HASH_MISMATCH')
    # The contract is also bound to the installer build, not only to inventory.
    build = U.read_json(regular(tree, 'scripts/windows/post-install-manifest.json'))
    if build.get('files', {}).get(CONTRACT) != inventory[CONTRACT]:
        raise RuntimeError('USER_FILE_CONTRACT_NOT_BOUND_TO_BUILD')
    value = U.read_json(p)
    if value.get('schema') != SCHEMA or not isinstance(value.get('owners'), dict):
        raise RuntimeError('USER_FILE_CONTRACT_INVALID')
    for name, d in value['owners'].items():
        o = registry().get(name)
        if (o is None or set(d) != {'suffix','write_revision','readable','prefixes'} or d['suffix'] != o.suffix
                or d['prefixes'] != list(o.prefixes)
                or type(d['write_revision']) is not int or not isinstance(d['readable'], list)
                or not all(type(n) is int for n in d['readable'])
                or d['write_revision'] not in d['readable'] or not set(d['readable']) <= set(o.known)):
            raise RuntimeError(f'USER_FILE_UNKNOWN_CONTRACT: {name}')
    if incoming and value != declaration():
        raise RuntimeError('USER_FILE_INCOMING_REGISTRY_DRIFT')
    return value


def contents(path, o):
    raw = path.read_bytes()
    if raw.startswith(b'SQLite format 3\x00'):
        raise RuntimeError(f'USER_FILE_AUTHORITY_NOT_ELIGIBLE: {path}')
    rev = o.inspect(raw)
    if type(rev) is not int or rev not in o.known:
        raise RuntimeError(f'USER_FILE_UNKNOWN_FORMAT: {path}')
    return raw, rev


def guard_authority(tree,rel):
    # An ordered-save journal binds workbook bytes to a durable callback
    # authority. Until that owner supplies a coordinated migration, refuse
    # changes to tracked workbooks rather than invalidating the journal.
    prefix = 'runtime/onlyoffice/workbooks/'
    if rel.casefold().startswith(prefix):
        from hashlib import sha256
        locks = tree / prefix / '.shadow-document-locks'
        U.check_ancestry(locks)
        if locks.exists():
            name = sha256(rel[len(prefix):].encode()).hexdigest()
            for p in locks.iterdir():
                U.check_ancestry(p)
                if p.name.startswith(name+'.'):
                    raise RuntimeError(f'USER_FILE_WORKBOOK_AUTHORITY_BOUND: {rel}')
                if p.name.endswith('.sequence.json'):
                    U.check_ancestry(p)
                    if U.read_json(p).get('relative','').casefold()==rel[len(prefix):].casefold():
                        raise RuntimeError(f'USER_FILE_WORKBOOK_AUTHORITY_BOUND: {rel}')


def forward(path, o, decl):
    raw, rev = contents(path, o)
    target = decl['write_revision']
    if rev == target or rev > target and rev in decl['readable']:
        return
    if rev > target:
        raise RuntimeError(f'USER_FILE_FORWARD_INCOMPATIBLE: {path}')
    new = o.forward(raw, target)
    if not isinstance(new, bytes) or o.inspect(new) != target or o.witness(new) != o.witness(raw):
        raise RuntimeError(f'USER_FILE_FORWARD_PRESERVATION_FAILED: {path}')
    # Only stage is writable; retain the ACL of the existing staged file.
    with path.open('wb') as f:
        f.write(new); f.flush()
        os.fsync(f.fileno())
    print(f'MC USER FILE MIGRATE {path} {rev}->{target}', flush=True)


def marker_hash(tree):
    return digest_if_present(tree, PENDING)


def pending(tree, logical_root):
    if marker_hash(tree) is None:
        return []
    value = U.read_json(regular(tree, PENDING))
    if value.get('schema') != SCHEMA or not isinstance(value.get('entries'), list):
        raise RuntimeError('USER_FILE_DEFERRED_INDEX_INVALID')
    result = value['entries']; seen = set()
    for row in result:
        ident = row['rollback_id']; rel = row['path']; o = owner_for(rel)
        if not re.fullmatch(r'[0-9a-f]{32}', ident) or not o or o.name != row['owner'] or (ident, rel) in seen:
            raise RuntimeError('USER_FILE_DEFERRED_IDENTITY_INVALID')
        seen.add((ident, rel))
        work = install_archive_root(logical_root) / ('software-rollback-' + ident)
        record = U.read_json(regular(work, 'journal.json'))
        if (record.get('schema') != 'mc.install-software-rollback.v1' or record.get('id') != ident
                or Path(record.get('root','')).resolve() != logical_root.resolve() or record.get('status') != 'COMMITTED'
                or record.get('financial_replay') is not False or row not in record.get('deferred_user_files', [])):
            raise RuntimeError('USER_FILE_DEFERRED_JOURNAL_INVALID')
        if digest_if_present(work/'displaced', rel) != row['newer_sha256']:
            raise RuntimeError(f'USER_FILE_DEFERRED_BYTES_CHANGED: {rel}')
    return result


def write_pending(stage, entries):
    p = stage / PENDING
    if entries:
        U.atomic_json(p, {'schema': SCHEMA, 'entries': entries})
    elif p.exists():
        p.unlink()
    return marker_hash(stage)


def copy_into(source, stage, rel, destination=None):
    src = regular(source, rel); destrel = relative(destination or rel)
    dst = stage / destrel
    U.check_ancestry(dst)
    # Keep the established staged parent ACL; on newly created paths copy
    # the source directory ACL first. Never copy arbitrary archive paths.
    if not dst.parent.exists():
        missing = []
        parent = dst.parent
        while not parent.exists():
            missing.append(parent); parent = parent.parent
        for parent in reversed(missing):
            parent.mkdir()
            if os.name == 'nt':
                from main_computer.auth_windows_acl import copy_directory_security
                source_parent = source / parent.relative_to(stage)
                U.check_ancestry(source_parent)
                copy_directory_security(source_parent,parent)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists(): regular(stage, destrel).unlink()
    # Existing copy authority preserves file ACLs; a conflict name requires
    # an explicit rename after copying a file with its original basename.
    if destrel == rel:
        U.copy_user_files(source, stage, [(rel, src)])
    else:
        import shutil
        # Copy to a new private temporary directory in stage, then rename;
        # never overwrite the active variant.
        from . import data_recovery as R
        from uuid import uuid4
        temp = stage/'runtime/install-lifecycle'/('file-copy-'+uuid4().hex)
        temp.parent.mkdir(parents=True,exist_ok=True)
        R.private_dir(temp)
        try:
            U.copy_user_files(source, temp, [(src.name, src)])
            (temp/src.name).rename(dst)
        finally:
            shutil.rmtree(temp)
    if U.sha(dst) != U.sha(src): raise RuntimeError(f'USER_FILE_COPY_MISMATCH: {rel}')
    return dst


def revert(root, previous, stage, state, upgrade_record, current, target, ident):
    """Select current compatible bytes or verified original; defer newer bytes."""
    entries = pending(root, root)
    target_state = dict(state); new = []
    for rel, digest in state.items():
        o = owner_for(rel)
        if not o: continue
        cur = current['owners'].get(o.name); dest = target['owners'].get(o.name)
        if not cur and not dest: continue
        path = regular(stage, rel); raw, rev = contents(path,o)
        if U.sha(path)!=digest: raise RuntimeError(f'USER_FILE_STAGED_BYTES_CHANGED: {rel}')
        if not cur or rev not in cur['readable']:
            raise RuntimeError(f'USER_FILE_CURRENT_CONTRACT_INCOMPATIBLE: {rel}')
        if dest and rev in dest['readable']:
            continue
        guard_authority(stage,rel)
        # Exact historical bytes only, certified by the completed upgrade's
        # pre-migration carried hashes. A deleted/new file has no fallback.
        original = upgrade_record.get('carried_files', {}).get(rel)
        if original is not None:
            if digest_if_present(previous, rel) != original:
                raise RuntimeError(f'USER_FILE_PREUPGRADE_BACKUP_CHANGED: {rel}')
            if dest:
                _, oldrev = contents(regular(previous,rel), o)
                if oldrev not in dest['readable']:
                    raise RuntimeError(f'USER_FILE_PREUPGRADE_FORMAT_INCOMPATIBLE: {rel}')
            copy_into(previous,stage,rel)
            target_state[rel] = original
        else:
            if digest_if_present(previous,rel) is not None:
                raise RuntimeError(f'USER_FILE_PREUPGRADE_ORIGINAL_UNPROVEN: {rel}')
            path.unlink(); target_state.pop(rel)
        row = {'rollback_id':ident,'owner':o.name,'path':rel,'revision':rev,
               'newer_sha256':digest,'fallback_sha256':original}
        new.append(row)
        print(f'MC USER FILE DEFER {rel} revision={rev} fallback={original is not None}',flush=True)
    return target_state, new, write_pending(stage,entries+new)


def conflict_path(stage, rel, ident, inventory):
    p = Path(rel)
    for i in range(1,10001):
        name = p.with_name(f'{p.stem}.recovered-{ident[:8]}-{i}{p.suffix}').as_posix()
        if not (stage/name).exists() and name.casefold() not in inventory:
            return name
    raise RuntimeError('USER_FILE_CONFLICT_NAME_EXHAUSTED')


def upgrade(root, stage, carried, incoming):
    decl = read_contract(stage,incoming,incoming=True)
    old_pending = pending(root,root)
    changes = {}; remaining = []; recovered = []
    for rel, digest in carried.items():
        o = owner_for(rel)
        if not o or o.name not in decl['owners']: continue
        path = regular(stage,rel)
        _, revision = contents(path,o)
        if revision != decl['owners'][o.name]['write_revision']:
            guard_authority(stage,rel)
        forward(path,o,decl['owners'][o.name])
        if U.sha(path) != digest: changes[rel] = {'before_sha256':digest,'after_sha256':U.sha(path)}
    # Rehydrate only after checking what happened to the reverted file. An
    # edited or deleted fallback is user intent; keep it and recover newer
    # work under a separate filename. No automatic merge or overwrite.
    occupied = {x.casefold() for x in (*incoming,*carried)}
    for row in old_pending:
        rel = row['path']; o = owner_for(rel); dest = decl['owners'].get(o.name)
        if not dest or row['revision'] > dest['write_revision'] and row['revision'] not in dest['readable']:
            remaining.append(row); continue
        active = digest_if_present(root, rel)
        out = rel if active == row['fallback_sha256'] and not any(r['destination']==rel for r in recovered) else conflict_path(stage,rel,row['rollback_id'],occupied)
        if out.casefold() in {x.casefold() for x in incoming} or (out == rel and active is None and (stage/out).exists()):
            out = conflict_path(stage,rel,row['rollback_id'],occupied)
        source = install_archive_root(root)/('software-rollback-'+row['rollback_id'])/'displaced'
        guard_authority(stage,out)
        path = copy_into(source,stage,rel,out)
        if U.sha(path)!=row['newer_sha256']:
            raise RuntimeError(f'USER_FILE_DEFERRED_BYTES_CHANGED: {rel}')
        forward(path,o,dest)
        occupied.add(out.casefold())
        changes[out] = {'before_sha256':carried.get(out),'after_sha256':U.sha(path)}
        recovered.append({**row,'destination':out})
        print(f'MC USER FILE REACTIVATE {rel} -> {out}',flush=True)
    return {'changes':changes,'recovered':recovered,'pending_sha256':write_pending(stage,remaining),
            'source_pending_sha256':marker_hash(root)}


def verify_upgrade(root, previous, receipt):
    if marker_hash(root) != receipt['pending_sha256'] or marker_hash(previous) != receipt['source_pending_sha256']:
        raise RuntimeError('USER_FILE_DEFERRED_INDEX_CHANGED')
    for rel, row in receipt['changes'].items():
        if digest_if_present(previous,rel)!=row['before_sha256'] or digest_if_present(root,rel)!=row['after_sha256']:
            raise RuntimeError(f'USER_FILE_UPGRADE_WITNESS_CHANGED: {rel}')
