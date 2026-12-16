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


# Source-fixture proof only. The separately reviewed native executable must
# still establish clean installation and upgrade/rollback on the exact bytes.
def installation_fixture_proof(root, report_path):
    from xml.etree import ElementTree
    from collections import Counter
    from tools.install_recovery_smoke import (RELEASE_TESTS, RELEASE_BASE, release_source_digest,
        RELEASE_FIXTURE_SOURCE_SCOPE, release_fixture_digest, release_fixture_snapshot,
        release_fixture_includes)
    from tools.fa12_evidence_scope import valid_manifest
    from tools.release_acceptance import reference, sha, timestamp
    root = Path(root).resolve()
    path = Path(report_path)
    if not path.is_absolute():
        path = root / path
    rel = path.resolve().relative_to(root)
    require(rel.parts[:len(RELEASE_BASE.parts)] == RELEASE_BASE.parts
            and len(rel.parts) == len(RELEASE_BASE.parts)+2
            and rel.name == 'report.json', 'INSTALL_FIXTURE_REPORT_PATH_INVALID')
    row = json.loads(path.read_text(encoding='utf-8'))
    require(row.get('schema') == 'mc.install-recovery-smoke.v1'
            and row.get('scope') == 'disposable-installations-real-storage'
            and row.get('release_fixtures') is True and row.get('platform') == 'win32'
            and row.get('selectors') == list(RELEASE_TESTS)
            and row.get('status') == 'PASS' and type(row.get('exit_code')) is int
            and row['exit_code'] == 0 and row.get('failures') == [] and row.get('skipped') == []
            and not row.get('error') and all(row.get(k) is False for k in
                ('native_installed_lifecycle', 'live_state_mutated', 'financial_replay')),
            'INSTALL_FIXTURE_ENVELOPE_INVALID')
    from datetime import datetime, timezone
    require(timestamp(row['started_at']) <= timestamp(row['finished_at']) <= datetime.now(timezone.utc),
            'INSTALL_FIXTURE_TIME_INVALID')
    before = row.get('source_before')
    require(isinstance(before,str) and re.fullmatch(r'[0-9a-f]{64}',before)
            and before == row.get('source_after'), 'INSTALL_FIXTURE_SOURCE_UNBOUND')
    scope = row.get('source_scope')
    manifest = row.get('source_manifest')
    require(not row.get('changed_paths_during_run'), 'INSTALL_FIXTURE_SOURCE_UNBOUND')
    if scope is not None or manifest is not None:
        require(scope == RELEASE_FIXTURE_SOURCE_SCOPE and valid_manifest(manifest)
                and set((*RELEASE_TESTS, 'tests/conftest.py')) <= manifest.keys()
                and all(release_fixture_includes(PurePosixPath(p)) for p in manifest)
                and release_fixture_digest(manifest) == before, 'INSTALL_FIXTURE_SOURCE_MANIFEST_INVALID')
    # The XML is owned by this run; never trust arbitrary paths in a report.
    xml = rel.parent / 'pytest.xml'
    detail = reference(root, {'path':xml.as_posix(),'sha256':row.get('junit_sha256','')})
    tree = ElementTree.parse(root/xml).getroot()
    cases = tree.findall('.//testcase')
    names = [(case.get('classname',''),case.get('name','')) for case in cases]
    require(bool(cases) and len(set(names)) == len(cases) and all(all(n) for n in names)
            and all(not any(case.find(k) is not None for k in ('failure','error','skipped')) for case in cases)
            and row.get('total') == row.get('passed') == len(cases), 'INSTALL_FIXTURE_JUNIT_INVALID')
    expected = {Path(test).stem for test in RELEASE_TESTS}
    observed = [(next((part for part in classname.split('.') if part in expected), ''), name) for classname,name in names]
    counts = Counter(module for module,_ in observed)
    require(set(counts) == expected, 'INSTALL_FIXTURE_SUITE_INCOMPLETE')
    required_witnesses = {
        ('test_installed_readiness_boundary','test_windows_native_powershell_driver_and_caller'),
        ('test_post_install_verification','test_real_install_copy_preserves_manifest_and_verifier'),
        ('test_installer_recovery_integration','test_native_nsis_definition_compiles'),
        ('test_installer_recovery_integration','test_setup_revert_uses_production_swap'),
        ('test_installer_recovery_integration','test_setup_backup_restore_real_bytes_and_other_lane_untouched'),
        ('test_windows_nsis_installer_v7_host_requirements','test_v7_hard_gates_selected_container_runtime_with_runtime_specific_guidance'),
        ('test_managed_install_upgrade','test_confirmed_replacement_not_builder_preflight_owns_shutdown'),
    }
    require(required_witnesses <= set(observed),'INSTALL_FIXTURE_REQUIRED_WITNESS_MISSING')
    # Existing recovery runner already enforces these coverage minima. Keep
    # the migration and added readiness witnesses mandatory as well.
    minima = {'test_install_user_file_revert':12,'test_install_recovery_inventory':15,
              'test_install_software_rollback':34,'test_install_data_recovery':22,
              'test_install_migrations':15}
    require(all(counts[key] >= minimum for key,minimum in minima.items()) and
            all(counts[key] == row.get(field+'_cases') == row.get(field+'_passed') for key,field in (
                ('test_install_user_file_revert','user_file'),('test_install_recovery_inventory','cleanup'),
                ('test_install_software_rollback','rollback'),('test_install_data_recovery','recovery'))),
            'INSTALL_FIXTURE_COVERAGE_INCOMPLETE')
    applicability = {}
    if scope == RELEASE_FIXTURE_SOURCE_SCOPE:
        snapshot = release_fixture_snapshot(root)
        current = snapshot['digest']
        present = snapshot['manifest']
        changed = sorted(p for p in manifest.keys() | present.keys() if manifest.get(p) != present.get(p))
        applicability = {'source_scope_policy':scope, 'source_scope_comparison':{
            'equivalent':not changed and before == current, 'changed_paths':changed,
            'blocking_paths':changed, 'scope_exemptions':{},
            'reason':'SCOPED_SOURCE_EQUIVALENT' if not changed and before == current
                     else 'RELEVANT_OR_UNCLASSIFIED_SOURCE_CHANGED'},
            'source_provenance':'SCOPED_SOURCE_EQUIVALENT' if not changed and before == current
                                else 'ORIGINAL_MANIFEST_VERIFIED'}
    else:
        current = release_source_digest(root)
        applicability = {'source_scope_policy':'legacy-full-harness-digest',
                         'limitation':'Original full-source digest has no path manifest; cannot infer scoped equivalence.'}
    return {**reference(root,{'path':rel.as_posix(),'sha256':sha(root/rel)}),
            'detail_path':detail['path'],'detail_sha256':detail['sha256'],
            'source_fingerprint':before,'current_source_fingerprint':current,
            'matches_current_source':before == current, **applicability,
            'disposition':'HISTORICAL_SCOPED_ONLY','scope':'disposable-windows-installation-fixtures',
            'native_installed_lifecycle':False,'tests_passed':len(cases)}
