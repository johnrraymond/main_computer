"""Strict RC01A release inputs. No installation, network access, or publication.

A ZIP here is a portable *source* package, not an installed-product witness.
Deployment observations establish identity, not candidate binary equivalence.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def valid_preflight(row, root):
    """Reject partial diagnostic runs and reports not bound across execution."""
    from tools.release_diagnosis import REPORT_SCHEMA, source_manifest_digest, complete_preflight_steps
    if not isinstance(row, dict) or row.get('schema') != REPORT_SCHEMA or row.get('release_status') != 'candidate-preflight-passed':
        return False
    manifest = row.get('source_manifest')
    return (isinstance(manifest,dict) and bool(manifest.get('files'))
            and row.get('source_manifest_unchanged') is True
            and row.get('source_manifest_before_sha256') == source_manifest_digest(manifest)
            and complete_preflight_steps(row.get('preflight'),root))


def verify_source_zip(root, package):
    """Verify a portable source ZIP against the current clean-source manifest.

    No archive extraction. Reject Windows aliases, traversal, special files,
    encrypted members, missing or extra bytes, and obvious local secret paths.
    The manifest itself is not a secret-content scanner or installer verifier.
    """
    from tools.release_diagnosis import build_source_manifest
    require(package.suffix.lower() == '.zip', 'PACKAGE_FORMAT_VALIDATOR_UNAVAILABLE')
    require(zipfile.is_zipfile(package), 'INVALID_RELEASE_ZIP')
    manifest = build_source_manifest(root)
    expected = {r['path']:r for r in manifest['files']}
    require(bool(expected), 'EMPTY_SOURCE_MANIFEST')
    for name in expected:
        source = root/name
        require(source.resolve().is_relative_to(root) and not source.is_symlink(), 'SOURCE_LINK_UNSAFE')
    # Require the portable package to be outside the source manifest itself.
    require(package.relative_to(root).as_posix() not in expected, 'PACKAGE_INSIDE_SOURCE_MANIFEST')
    aliases = set()
    # Windows treats these names as devices, even with extensions.
    reserved = re.compile(r'(?i)(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?\Z')
    def normalize(raw):
        name = raw.replace('\\','/')
        require(bool(name) and not name.startswith('/') and '\x00' not in name, 'UNSAFE_PACKAGE_MEMBER')
        parts = name.rstrip('/').split('/')
        require(all(p not in ('', '.', '..') and not p.endswith(('.', ' ')) and not reserved.fullmatch(p)
                    and not any(c in '<>:"|?*' or ord(c)<32 for c in p) for p in parts), 'UNSAFE_PACKAGE_MEMBER')
        # Explicit fail-closed checks beyond the source manifest exclusions.
        lower = [p.casefold() for p in parts]
        require(not any(p in {'.git','.env','.venv','venv','runtime','energy_credits','cookies','login data','local state','.main_computer_browser_profile','id_rsa','id_ed25519'}
                        or p.startswith('.env.') or p.endswith(('.pem','.key','.pfx','.p12')) for p in lower), 'PRIVATE_PACKAGE_MEMBER')
        return '/'.join(parts)
    try:
        with zipfile.ZipFile(package) as archive:
            entries = []
            directories = set()
            for info in archive.infolist():
                name = normalize(info.orig_filename)
                alias = name.casefold()
                require(alias not in aliases, 'DUPLICATE_PACKAGE_MEMBER')
                aliases.add(alias)
                kind = stat.S_IFMT(info.external_attr >> 16)
                require(kind in (0, stat.S_IFREG, stat.S_IFDIR) and not (info.flag_bits & 1), 'UNSAFE_PACKAGE_MEMBER_TYPE')
                if info.is_dir() or info.orig_filename.endswith('\\'):
                    require(kind in (0, stat.S_IFDIR) and info.file_size == 0, 'UNSAFE_PACKAGE_MEMBER_TYPE')
                    directories.add(name)
                    continue
                require(kind in (0, stat.S_IFREG), 'UNSAFE_PACKAGE_MEMBER_TYPE')
                entries.append((name, info))
            require(bool(entries), 'EMPTY_RELEASE_ZIP')
            names = {name for name,_ in entries}
            # Either flat or one enclosing directory; never mix roots.
            prefix = ''
            if names != set(expected):
                roots = {name.split('/')[0] for name in names}
                if len(roots) == 1 and all('/' in name for name in names):
                    prefix = next(iter(roots))+'/'
            actual = {name.removeprefix(prefix):info for name,info in entries}
            require(set(actual)==set(expected), 'PACKAGE_SOURCE_INVENTORY_MISMATCH')
            allowed_dirs = {str(parent) for name in names for parent in PurePosixPath(name).parents if str(parent) != '.'}
            require(directories <= allowed_dirs, 'PACKAGE_UNEXPECTED_DIRECTORY')
            paths = names | allowed_dirs
            require(len({p.casefold() for p in paths})==len(paths) and not names & allowed_dirs, 'PACKAGE_PATH_ALIAS')
            require(len({name.casefold() for name in actual})==len(actual), 'DUPLICATE_PACKAGE_MEMBER')
            for name,info in actual.items():
                row = expected[name]
                require(info.file_size==row['bytes'], 'PACKAGE_SOURCE_BYTES_MISMATCH')
                h = hashlib.sha256()
                with archive.open(info) as stream:
                    for chunk in iter(lambda:stream.read(1024*1024),b''):
                        h.update(chunk)
                require(h.hexdigest()==row['sha256'], 'PACKAGE_SOURCE_BYTES_MISMATCH')
    except (OSError,zipfile.BadZipFile,RuntimeError,NotImplementedError) as exc:
        raise ValueError('INVALID_RELEASE_ZIP') from exc
    return {'kind':'portable-source-zip','files':len(expected),'source_manifest_sha256':hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()).hexdigest()}


def deployment_observation(name, report):
    """Validate actual scope and derive identity, never accept free-form labels.

    A single FA01 report can legitimately cover both chains and both Hub sets.
    The digest binds the relevant distinct projection, not the whole report.
    These legacy reports do NOT establish deployed binary/commit equivalence.
    """
    from tools.chain_hub_functional_acceptance import valid_proof
    if name in ('mainnet_chain','testnet_chain'):
        n = name.split('_')[0]
        require(valid_proof(report,'topology-finality'), 'CHAIN_DEPLOYMENT_OBSERVATION_INVALID')
        row = report['results']['chain-'+n]
        projection = {k:row[k] for k in ('network','chain_id','genesis_hashes','genesis_artifact_sha256','topology_sha256','controllers','validator_set','runtime_equivalence')}
    elif name in ('mainnet_hubs','testnet_hubs'):
        n = name.split('_')[0]
        require(valid_proof(report,'all-hubs'), 'HUB_DEPLOYMENT_OBSERVATION_INVALID')
        row = report['results']['hubs-'+n]
        projection = {k:row[k] for k in ('network','chain_id','members','hubs')}
    elif name == 'resident_slh':
        from tools.slh_seh_lab.resident_restart import valid_lifecycle
        require(valid_lifecycle(report), 'RESIDENT_SLH_OBSERVATION_INVALID')
        # The full scoped restart/lifecycle witness is used because the legacy
        # report has no independently attested deployed image digest.
        projection = report
    elif name == 'deployed_seh':
        from tools.fa04_seh_acceptance import valid_lifecycle
        require(valid_lifecycle(report), 'DEPLOYED_SEH_OBSERVATION_INVALID')
        row = report['primaryAfter']
        projection = {k:row[k] for k in ('uri','signingIdentitySha256')}
    else:
        raise ValueError('UNKNOWN_DEPLOYMENT_SCOPE')
    value = json.dumps({'scope':name,'observed_identity':projection},sort_keys=True,separators=(',',':')).encode()
    return hashlib.sha256(value).hexdigest()
