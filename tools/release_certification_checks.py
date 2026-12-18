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
            and not row.get('source_manifest_baseline_error') and not row.get('source_manifest_final_error')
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
# Audited leaf revisions only. The selected disposable installation tests
# execute bootstrap/storage/installer scripts, not the Chat Console browser
# controller or standalone experimental game and agent campaigns. Keep the
# original manifest, including these paths, and never exempt additions/deletions.
# Shared runtime, build/export code, test inputs and unknown paths remain bound.
_INSTALL_FIXTURE_UNRELATED_LEAVES = {
    'main_computer/web/applications/scripts/chat-thread-controller.js': 'CHAT_CONSOLE_BROWSER_CONTROLLER_NOT_EXECUTED',
    'tools/byzantine_agent_live.py': 'EXPERIMENTAL_AGENT_CAMPAIGN_NOT_EXECUTED',
    'tools/byzantine_agent_smoke.py': 'EXPERIMENTAL_AGENT_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_action_audit.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_adviser_probe.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_calibrate.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_game_surface.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_origins_intelligence.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_origins_math.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_origins_replay.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_origins_smoke.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_play_test.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_question_calibrate.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_semantic_mine.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
    'tools/mcel_space_captain_smoke.py': 'GAME_CAMPAIGN_NOT_EXECUTED',
}


def installation_fixture_comparison(old, current):
    from tools.fa12_evidence_scope import valid_manifest
    if not valid_manifest(old) or not valid_manifest(current):
        return {'equivalent':False, 'changed_paths':[], 'blocking_paths':[],
                'scope_exemptions':{}, 'reason':'MANIFEST_INVALID'}
    changed = sorted(p for p in old.keys() | current.keys() if old.get(p) != current.get(p))
    exemptions = {p: _INSTALL_FIXTURE_UNRELATED_LEAVES[p] for p in changed
                  if p in _INSTALL_FIXTURE_UNRELATED_LEAVES and p in old and p in current}
    blocked = [p for p in changed if p not in exemptions]
    return {'equivalent':not blocked, 'changed_paths':changed, 'blocking_paths':blocked,
            'scope_exemptions':exemptions, 'reason':'SCOPED_SOURCE_EQUIVALENT' if not blocked
            else 'RELEVANT_OR_UNCLASSIFIED_SOURCE_CHANGED'}


def installation_fixture_proof(root, report_path):
    return _installation_fixture_result(root, report_path, diagnostic=False)


def installation_fixture_diagnostic(root, report_path):
    return _installation_fixture_result(root, report_path, diagnostic=True)


def _installation_fixture_result(root, report_path, *, diagnostic):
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
    invalidation = row.get('error')
    require((row.get('status') == 'FAIL' and invalidation in ('SOURCE_CHANGED_DURING_RUN', 'SOURCE_STABILITY_UNVERIFIED'))
            if diagnostic else (row.get('status') == 'PASS' and not invalidation
                                and not row.get('source_baseline_error') and not row.get('source_final_error')),
            'INSTALL_FIXTURE_ENVELOPE_INVALID')
    require(row.get('schema') == 'mc.install-recovery-smoke.v1'
            and row.get('scope') == 'disposable-installations-real-storage'
            and row.get('release_fixtures') is True and row.get('platform') == 'win32'
            and row.get('selectors') == list(RELEASE_TESTS)
            and type(row.get('exit_code')) is int
            and row['exit_code'] == 0 and row.get('failures') == [] and row.get('skipped') == []
            and all(row.get(k) is False for k in
                ('native_installed_lifecycle', 'live_state_mutated', 'financial_replay')),
            'INSTALL_FIXTURE_ENVELOPE_INVALID')
    from datetime import datetime, timezone
    require(timestamp(row['started_at']) <= timestamp(row['finished_at']) <= datetime.now(timezone.utc),
            'INSTALL_FIXTURE_TIME_INVALID')
    before = row.get('source_before')
    paths = row.get('changed_paths_during_run', [])
    if diagnostic and invalidation == 'SOURCE_STABILITY_UNVERIFIED':
        require(bool(row.get('source_baseline_error') or row.get('source_final_error')), 'INSTALL_FIXTURE_SOURCE_UNBOUND')
    else:
        require(isinstance(before,str) and re.fullmatch(r'[0-9a-f]{64}',before), 'INSTALL_FIXTURE_SOURCE_UNBOUND')
        if diagnostic:
            after = row.get('source_after')
            require(isinstance(after,str) and re.fullmatch(r'[0-9a-f]{64}',after) and before != after
                    and isinstance(paths,list) and bool(paths) and all(isinstance(p,str) for p in paths)
                    and valid_manifest(dict.fromkeys(paths,'0'*64)), 'INSTALL_FIXTURE_SOURCE_UNBOUND')
        else:
            require(before == row.get('source_after') and not paths, 'INSTALL_FIXTURE_SOURCE_UNBOUND')
    scope = row.get('source_scope')
    manifest = row.get('source_manifest')
    if diagnostic and invalidation == 'SOURCE_CHANGED_DURING_RUN':
        require(scope == RELEASE_FIXTURE_SOURCE_SCOPE and isinstance(manifest,dict), 'INSTALL_FIXTURE_SOURCE_MANIFEST_INVALID')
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
    if diagnostic:
        return {'functional_result':'PASS', 'execution_tests_passed':True, 'tests_passed':len(cases),
                'status':'SOURCE_INVALIDATED' if invalidation == 'SOURCE_CHANGED_DURING_RUN' else 'RECEIPT_NOT_ADMITTED',
                'reason':invalidation, 'invalidating_paths':sorted(set(paths)) if invalidation == 'SOURCE_CHANGED_DURING_RUN' else [],
                'diagnostic_report':rel.as_posix(), 'evidence_admitted':False}
    applicability = {}
    if scope == RELEASE_FIXTURE_SOURCE_SCOPE:
        snapshot = release_fixture_snapshot(root)
        current = snapshot['digest']
        present = snapshot['manifest']
        comparison = installation_fixture_comparison(manifest, present)
        applicability = {'source_scope_policy':scope, 'source_scope_comparison':comparison,
            'source_provenance':'SCOPED_SOURCE_EQUIVALENT' if comparison['equivalent']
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


# Exact executable evidence. The existing NSIS producer and Setup-path runner
# own execution; this module only inventories bytes and admits their receipts.
SETUP_BUILD_SCHEMA = 'mc.release-setup-build.v1'
SETUP_PATH_SCHEMA = 'mc.setup-path-verification.v1'
SETUP_MANIFEST = 'scripts/windows/post-install-manifest.json'
SETUP_PAYLOAD = 'payload/main_computer_test/'
SETUP_EXPORTERS = ('export-main-computer-test.ps1', 'export-main-computer-test.py',
                   'export-main-computer-test-deprecated.ps1')
SETUP_WRAPPER = 'Install-MainComputer-from-Package.nsis-experimental-v7.ps1'
SETUP_METADATA = 'installer-package.json'
SETUP_NSI = 'MainComputer.experimental-v7.generated.nsi'
SETUP_REPORTS = Path('runtime/reports/setup-path-verification')


def _setup_json(path):
    from main_computer.bootstrap.installed_verification import read
    value = read(path)
    require(isinstance(value, dict), 'SETUP_JSON_OBJECT_REQUIRED')
    return value


def _setup_sha(path):
    from main_computer.bootstrap.installed_verification import safe, sha
    require(safe(path).is_file(), 'SETUP_REGULAR_FILE_REQUIRED')
    return sha(path)


def _setup_write(path, value):
    # Never overwrite a completed receipt. The caller owns a fresh path.
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.write('\n')


def _setup_digest(value):
    from tools.release_acceptance import digest
    return digest(value)


def setup_source(root):
    from tools.release_acceptance import source_identity
    from tools.release_diagnosis import build_source_manifest, source_manifest_digest
    identity = source_identity(root)
    require(identity.get('clean') is True and identity.get('commit'), 'CLEAN_GIT_CANDIDATE_REQUIRED')
    manifest = source_manifest_digest(build_source_manifest(root))
    require(source_identity(root) == identity, 'SETUP_SOURCE_CHANGED')
    return {'commit': identity['commit'], 'source_manifest_sha256': manifest}


def _setup_inventory(stage, *, extracted=False):
    from main_computer.bootstrap.installed_verification import safe
    stage = safe(stage.absolute())
    payload = safe(stage / SETUP_PAYLOAD)
    require(payload.is_dir(), 'SETUP_PAYLOAD_MISSING')
    paths = [stage / SETUP_WRAPPER, stage / SETUP_METADATA]
    # Check directory ancestry too; do not walk a junction or symlink.
    import os
    for base, dirs, files in os.walk(payload, followlinks=False):
        for name in dirs:
            safe(Path(base) / name)
        for name in files:
            path = Path(base) / name
            # Running the real bootstrap can create Python bytecode in the
            # extracted source. Never admit it as a shipped package member.
            if extracted and '__pycache__' in path.relative_to(payload).parts and path.suffix == '.pyc':
                safe(path)
                continue
            paths.append(path)
    inventory = {p.relative_to(stage).as_posix(): _setup_sha(p) for p in sorted(paths)}
    _validate_setup_inventory(inventory)
    return inventory


def _validate_setup_inventory(inventory):
    require(isinstance(inventory, dict) and len(inventory) > 2 and
            {SETUP_WRAPPER, SETUP_METADATA, SETUP_PAYLOAD + SETUP_MANIFEST} <= inventory.keys(),
            'SETUP_INVENTORY_INCOMPLETE')
    require(len({p.casefold() for p in inventory}) == len(inventory), 'SETUP_INVENTORY_ALIAS')
    for path, digest in inventory.items():
        require(isinstance(path, str) and (path in (SETUP_WRAPPER, SETUP_METADATA) or path.startswith(SETUP_PAYLOAD))
                and all(p not in ('', '.', '..') and not p.endswith(('.', ' '))
                        and not any(c in '<>:"|?*\\' or ord(c) < 32 for c in p) for p in path.split('/'))
                and isinstance(digest, str) and re.fullmatch(r'[a-f0-9]{64}', digest), 'SETUP_INVENTORY_INVALID')


def _setup_source_payload(root, inventory):
    # The generated manifest and NSIS wrapper/metadata are the only generated
    # members. All other staged files must be exact tracked checkout bytes.
    import subprocess
    try:
        tracked = set(subprocess.check_output(['git', '-C', str(root), 'ls-files', '-z'], timeout=30).decode('utf-8').split('\0'))
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise ValueError('SETUP_TRACKED_SOURCE_UNAVAILABLE') from exc
    for name, digest in inventory.items():
        if not name.startswith(SETUP_PAYLOAD) or name == SETUP_PAYLOAD + SETUP_MANIFEST:
            continue
        rel = name[len(SETUP_PAYLOAD):]
        require(rel in tracked and _setup_sha(root / rel) == digest, 'SETUP_PAYLOAD_SOURCE_MISMATCH')


def prepare_setup_build(root, stage, baseline, version):
    require(setup_source(root) == baseline, 'SETUP_SOURCE_CHANGED')
    inventory = _setup_inventory(stage)
    _setup_source_payload(root, inventory)
    for rel in SETUP_EXPORTERS:
        require(SETUP_PAYLOAD + rel in inventory, 'SETUP_EXPORTER_MISSING')
    manifest = _setup_json(stage / SETUP_PAYLOAD / SETUP_MANIFEST)
    require(manifest.get('schema') == 'mc.post-install-manifest.v1' and manifest.get('version') == version
            and re.fullmatch(r'[a-f0-9]{32}', str(manifest.get('build_id', '')))
            and bool(manifest.get('files')) and all(inventory.get(SETUP_PAYLOAD + p) == h for p,h in manifest['files'].items()),
            'SETUP_MANIFEST_INVALID')
    metadata = _setup_json(stage / SETUP_METADATA)
    require(metadata.get('version') == version and metadata.get('mode') == 'nsis-experimental-v7'
            and metadata.get('postInstallVerification', {}).get('buildId') == manifest['build_id']
            and metadata['postInstallVerification'].get('manifestSha256') == inventory[SETUP_PAYLOAD + SETUP_MANIFEST],
            'SETUP_METADATA_MISMATCH')
    return {'schema': SETUP_BUILD_SCHEMA, 'version': version, 'source': baseline,
            'build_id': manifest['build_id'], 'manifest_sha256': inventory[SETUP_PAYLOAD + SETUP_MANIFEST],
            'inventory': inventory, 'inventory_sha256': _setup_digest(inventory),
            'nsis_definition_sha256': _setup_sha(stage / SETUP_NSI)}


def setup_build_path(package):
    return package.with_name(package.name + '.release.json')


def _require_setup_pe(package):
    from main_computer.bootstrap.installed_verification import safe
    with safe(package).open('rb') as stream:
        header = stream.read(64)
        require(len(header) == 64 and header[:2] == b'MZ', 'SETUP_EXECUTABLE_INVALID')
        offset = int.from_bytes(header[60:64], 'little')
        require(offset >= 64 and offset < package.stat().st_size - 4, 'SETUP_EXECUTABLE_INVALID')
        stream.seek(offset)
        require(stream.read(4) == b'PE\0\0', 'SETUP_EXECUTABLE_INVALID')


def seal_setup_build(root, stage, package, prepared):
    require(prepare_setup_build(root, stage, prepared['source'], prepared['version']) == prepared,
            'SETUP_BUILD_INPUT_CHANGED')
    require(package.suffix.lower() == '.exe' and package.is_file(), 'SETUP_EXECUTABLE_REQUIRED')
    _require_setup_pe(package)
    _setup_write(setup_build_path(package), {**prepared, 'setup_sha256': _setup_sha(package)})


def verify_setup_candidate(root, package, commit, version):
    from tools.release_acceptance import reference
    sidecar = setup_build_path(package)
    row = _setup_json(sidecar)
    require(row.get('schema') == SETUP_BUILD_SCHEMA and row.get('version') == version
            and row.get('source', {}).get('commit') == commit and row['source'] == setup_source(root)
            and row.get('setup_sha256') == _setup_sha(package), 'SETUP_BUILD_IDENTITY_MISMATCH')
    _require_setup_pe(package)
    inventory = row.get('inventory')
    _validate_setup_inventory(inventory)
    require(row.get('inventory_sha256') == _setup_digest(inventory)
            and re.fullmatch(r'[a-f0-9]{64}', str(row.get('nsis_definition_sha256', '')))
            and row.get('manifest_sha256') == inventory[SETUP_PAYLOAD + SETUP_MANIFEST]
            and re.fullmatch(r'[a-f0-9]{32}', str(row.get('build_id', ''))), 'SETUP_BUILD_INVENTORY_MISMATCH')
    _setup_source_payload(root, inventory)
    for rel in SETUP_EXPORTERS:
        require(SETUP_PAYLOAD + rel in inventory, 'SETUP_EXPORTER_MISSING')
    ref = reference(root, {'path':sidecar.relative_to(root).as_posix(), 'sha256':_setup_sha(sidecar)}, evidence=False)
    return {'kind':'nsis-setup-exe', 'build_id':row['build_id'], 'manifest_sha256':row['manifest_sha256'],
            'inventory_sha256':row['inventory_sha256'], 'build_receipt':ref, 'files':len(inventory)}


def verify_setup_extraction(stage, package):
    row = _setup_json(setup_build_path(package))
    require(row.get('setup_sha256') == _setup_sha(package) and
            _setup_inventory(stage, extracted=True) == row['inventory'], 'SETUP_EXTRACTED_PAYLOAD_MISMATCH')
    return row['inventory_sha256']


def expected_installed_inventory(inventory):
    from main_computer.bootstrap.install_root import repo_path_allowed
    from main_computer.bootstrap.upgrade import regenerated, MUTABLE_DEFAULTS
    result = {}
    for name, digest in inventory.items():
        if not name.startswith(SETUP_PAYLOAD):
            continue
        rel = name[len(SETUP_PAYLOAD):]
        if (regenerated(rel) or rel in MUTABLE_DEFAULTS or not repo_path_allowed(rel, is_dir=False)
                or any(not repo_path_allowed(parent.as_posix(), is_dir=True)
                       for parent in PurePosixPath(rel).parents if str(parent) != '.')):
            continue
        result[rel] = digest
    require(SETUP_MANIFEST in result, 'SETUP_INSTALLED_INVENTORY_INCOMPLETE')
    return result


def verify_installed_payload(installed, package):
    from main_computer.bootstrap.upgrade import old_inventory
    row = _setup_json(setup_build_path(package))
    require(row.get('setup_sha256') == _setup_sha(package), 'SETUP_EXECUTABLE_CHANGED')
    expected = expected_installed_inventory(row['inventory'])
    require(old_inventory(installed) == expected, 'SETUP_INSTALLED_PACKAGE_INVENTORY_MISMATCH')
    require(all(_setup_sha(installed / p) == h for p,h in expected.items()), 'SETUP_INSTALLED_PACKAGE_BYTES_MISMATCH')
    return _setup_digest(expected)


def setup_lifecycle_proof(root, candidate, evidence, subgate):
    from datetime import datetime, timezone
    from main_computer.bootstrap.installed_verification import receipt_kind
    from tools.release_acceptance import reference, timestamp
    package = candidate['package']
    verification = package.get('verification', {})
    require(verification.get('kind') == 'nsis-setup-exe', 'EXACT_INSTALLED_CANDIDATE_EVIDENCE_REQUIRED')
    reference(root, verification['build_receipt'], evidence=False)
    build = _setup_json(root / verification['build_receipt']['path'])
    expected_installed = expected_installed_inventory(build['inventory'])
    operations = ('install',) if subgate == 'PACKAGE/clean-install' else ('upgrade','revert')
    rows = {}
    for ref in evidence:
        rel = Path(ref['path'])
        if rel.parent != SETUP_REPORTS or not re.fullmatch(r'[a-f0-9]{32}\.json', rel.name):
            continue
        reference(root, ref)
        row = _setup_json(root / rel)
        op = row.get('operation')
        require(op in operations and op not in rows, 'SETUP_LIFECYCLE_OPERATION_MISMATCH')
        run = rel.stem
        require(row.get('schema') == SETUP_PATH_SCHEMA and row.get('run_id') == run and row.get('release_candidate') is True
                and row.get('status') == 'PASS' and row.get('mode') == 'debug' and row.get('platform') == 'win32'
                and row.get('financial_replay') is False and row.get('release_approval') is False
                and row.get('setup_sha256') == package['sha256'] and row.get('setup_sha256_after') == package['sha256']
                and row.get('build_receipt_sha256') == verification['build_receipt']['sha256']
                and all(type(row.get(k)) is int and row[k] == 0 for k in ('setup_exit_code','native_exit_code','stop_exit_code'))
                and row.get('stop_verified') is True, 'SETUP_LIFECYCLE_RECEIPT_INVALID')
        start,end = timestamp(row['started_at']),timestamp(row['finished_at'])
        require(start <= end <= datetime.now(timezone.utc), 'SETUP_LIFECYCLE_TIME_INVALID')
        details = row['release_details']
        expected = {'operation.txt','native.json','installed-manifest.json'}
        if op != 'revert': expected |= {'installed-package.json'}
        if op == 'upgrade': expected |= {'upgrade-journal.json'}
        if op == 'revert': expected |= {'rollback-preview.json','rollback-apply.json','rollback-journal.json'}
        require(set(details) == expected, 'SETUP_LIFECYCLE_DETAILS_INCOMPLETE')
        paths = {}
        for name in expected:
            path = SETUP_REPORTS / run / name
            reference(root, {'path':path.as_posix(),'sha256':details[name]})
            require(_setup_sha(root / path) == details[name], 'EVIDENCE_HASH_MISMATCH')
            paths[name] = root / path
        detail = paths.__getitem__
        action = {'install':'new','upgrade':'upgrade','revert':'maintenance'}[op]
        recovery = 'revert' if op == 'revert' else ''
        require(detail('operation.txt').read_text(encoding='utf-8-sig').strip() == f'{run[:12]}|debug|{op}|{action}|{recovery}',
                'SETUP_OPERATION_RECEIPT_MISMATCH')
        manifest = _setup_json(detail('installed-manifest.json'))
        digest = details['installed-manifest.json']
        require(manifest.get('schema') == 'mc.post-install-manifest.v1' and manifest.get('build_id') == row.get('after_build')
                and row.get('installed_manifest_sha256') == digest, 'SETUP_INSTALLED_MANIFEST_MISMATCH')
        native = _setup_json(detail('native.json'))
        require(receipt_kind(native, 0, 'debug', row['after_build'], digest, start) == 'PASS'
                and timestamp(native['finished_at']) <= end, 'SETUP_NATIVE_READINESS_INVALID')
        if op != 'revert':
            installed = _setup_json(detail('installed-package.json'))
            require(installed.get('schema') == 'mc.installed-package-files.v1' and installed.get('files') == expected_installed
                    and row.get('installed_inventory_sha256') == _setup_digest(expected_installed), 'SETUP_INSTALLED_PACKAGE_INVENTORY_MISMATCH')
            require(row.get('after_build') == verification['build_id'] and digest == verification['manifest_sha256']
                    and row.get('manifest_sha256') == digest and row.get('extracted_inventory_sha256') == verification['inventory_sha256']
                    and type(row.get('startup_exit_code')) is int and row['startup_exit_code'] == 0 and row.get('migration_verified') is True,
                    'SETUP_INSTALLED_CANDIDATE_MISMATCH')
        if op == 'install':
            require(row.get('before_build') is None and row.get('before_manifest_sha256') is None
                    and row.get('prior_preservation') is None, 'SETUP_CLEAN_INSTALL_REQUIRED')
        elif op == 'upgrade':
            journal = _setup_json(detail('upgrade-journal.json'))
            require(re.fullmatch(r'[a-f0-9]{32}', str(row.get('before_build',''))) and row['before_build'] != verification['build_id']
                    and re.fullmatch(r'[a-f0-9]{64}', str(row.get('before_manifest_sha256',''))) and row['before_manifest_sha256'] != digest and row.get('upgrade_state_verified') is True
                    and row.get('prior_preservation') and journal.get('schema') == 'mc.install-upgrade.v1'
                    and journal.get('status') == 'INSTALLED_AWAITING_VERIFICATION' and journal.get('financial_replay') is False
                    and journal.get('root') == row.get('install_root') and Path(row['upgrade_journal'].replace('\\','/')).name == 'upgrade-' + journal['id'] + '.json'
                    and isinstance(journal.get('carried_files'),dict) and bool(journal['carried_files'])
                    and journal.get('migration_receipt', {}).get('status') == 'PASS'
                    and journal.get('migration_receipt', {}).get('financial_replay') is False
                    and bool(journal['migration_receipt'].get('stores')), 'SETUP_UPGRADE_STATE_UNVERIFIED')
        else:
            preview = _setup_json(detail('rollback-preview.json')); apply = _setup_json(detail('rollback-apply.json'))
            journal = _setup_json(detail('rollback-journal.json'))
            for rec in (preview,apply):
                require(rec.get('schema') == 'mc.install-recovery-command.v1' and rec.get('action') == 'ROLLBACK'
                        and rec.get('status') == 'PASS' and rec.get('financial_replay') is False
                        and start <= timestamp(rec['started_at']) <= timestamp(rec['finished_at']) <= end,
                        'SETUP_ROLLBACK_REPORT_INVALID')
                result = rec['result']
                require(result.get('current_build') == verification['build_id'] and result.get('target_build') == row['after_build']
                        and result.get('external_state') == 'retained; never rewound' and result.get('financial_replay') is False,
                        'SETUP_ROLLBACK_BUILD_MISMATCH')
            require(preview['result'].get('writes') is False and apply['result'].get('writes') is True
                    and apply['result'].get('startup_verified') is True and type(apply['result'].get('state_files_preserved')) is int
                    and apply['result']['state_files_preserved'] > 0 and journal.get('schema') == 'mc.install-software-rollback.v1'
                    and journal.get('status') == 'COMMITTED' and journal.get('root') == row.get('install_root')
                    and preview['result'].get('source_journal') == apply['result'].get('source_journal')
                    and apply['result'].get('source_journal') == row.get('rollback_source_journal')
                    and preview['result'].get('root') == apply['result'].get('root') == row.get('install_root')
                    and journal.get('startup_verified') is True and journal.get('financial_replay') is False
                    and journal.get('current_build') == verification['build_id'] and journal.get('target_build') == row['after_build']
                    and journal.get('source_journal') == apply['result'].get('source_journal'), 'SETUP_ROLLBACK_STATE_UNVERIFIED')
        rows[op] = row
    require(set(rows) == set(operations), 'EXACT_INSTALLED_CANDIDATE_EVIDENCE_REQUIRED')
    if 'revert' in rows:
        u,v = rows['upgrade'],rows['revert']
        require(timestamp(u['finished_at']) <= timestamp(v['started_at']) and u['after_build'] == v['before_build']
                and u['before_build'] == v['after_build'] and v['before_manifest_sha256'] == u['installed_manifest_sha256']
                and u['before_manifest_sha256'] == v['installed_manifest_sha256']
                and u['install_root'] == v['install_root'] and u['upgrade_journal'] == v['rollback_source_journal'],
                'SETUP_UPGRADE_ROLLBACK_CHAIN_MISMATCH')
    return {'setup_lifecycle_operations':list(operations), 'setup_lifecycle_runs':{op:rows[op]['run_id'] for op in operations}}


def _setup_main():
    import argparse
    import sys
    p = argparse.ArgumentParser(description='Existing NSIS release evidence adapter; no installation actions.')
    p.add_argument('action', choices=('snapshot','prepare','seal','check-build','check-payload','check-installed'))
    p.add_argument('--root', type=Path, default=Path.cwd())
    p.add_argument('--stage', type=Path)
    p.add_argument('--package', type=Path)
    p.add_argument('--installed', type=Path)
    p.add_argument('--record', type=Path)
    p.add_argument('--output', type=Path)
    p.add_argument('--version', default='0.1.0')
    a = p.parse_args()
    root = a.root.resolve()
    try:
        if a.action == 'snapshot': _setup_write(a.output, setup_source(root))
        elif a.action == 'prepare': _setup_write(a.output, prepare_setup_build(root,a.stage,_setup_json(a.record),a.version))
        elif a.action == 'seal': seal_setup_build(root,a.stage,a.package,_setup_json(a.record))
        elif a.action == 'check-build':
            from tools.release_acceptance import source_identity
            print(json.dumps(verify_setup_candidate(root,a.package.resolve(),source_identity(root).get('commit'),a.version)))
        elif a.action == 'check-payload': print(verify_setup_extraction(a.stage,a.package))
        else: print(verify_installed_payload(a.installed,a.package))
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError) as exc:
        print('SETUP RELEASE EVIDENCE BLOCKED: '+str(exc),file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(_setup_main())
