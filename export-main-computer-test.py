#!/usr/bin/env python3
"""IEX01 smoke exporter. Python 3.10+, standard library only.
Policy snapshot: export-main-computer-test.ps1 from 2026-12-17.
Normal runs reuse source fingerprints by filesystem metadata; hash changed files,
compress cache misses, and link changed ZIPs.
Cache is local, trusted build state; outputs are conventional ZIP/ZIP64 files.
"""
from __future__ import annotations
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import tempfile
import time
import threading
import uuid
import zipfile
import zlib
from dataclasses import dataclass

retainedNanoJevToolPaths = ('tools/nanojev_game_native_objectives_v6.py',
 'tools/nanojev_game_transformation_library.py',
 'tools/nanojev_gamer_v1_balanced_repair.py',
 'tools/nanojev_gamer_v1_boundary_isolation_v12.py',
 'tools/nanojev_gamer_v1_c0_boundary.py',
 'tools/nanojev_gamer_v1_c0_information_preservation.py',
 'tools/nanojev_gamer_v1_c0_sign_causality.py',
 'tools/nanojev_gamer_v1_c0_sign_head.py',
 'tools/nanojev_gamer_v1_candidate_span_causality_v27.py',
 'tools/nanojev_gamer_v1_capacity_retention_v11.py',
 'tools/nanojev_gamer_v1_catalog_extensions.py',
 'tools/nanojev_gamer_v1_causal_path.py',
 'tools/nanojev_gamer_v1_compositional_belief_lab.py',
 'tools/nanojev_gamer_v1_conflict_projection_v10.py',
 'tools/nanojev_gamer_v1_corrected_margin_v14.py',
 'tools/nanojev_gamer_v1_deconfounded_operand_audit.py',
 'tools/nanojev_gamer_v1_dual_sign_head.py',
 'tools/nanojev_gamer_v1_encoder_bypass.py',
 'tools/nanojev_gamer_v1_exact_belief_lab.py',
 'tools/nanojev_gamer_v1_expanded_head.py',
 'tools/nanojev_gamer_v1_generalization.py',
 'tools/nanojev_gamer_v1_gradient_sign_audit_v17.py',
 'tools/nanojev_gamer_v1_handoff.py',
 'tools/nanojev_gamer_v1_head_only_lab.py',
 'tools/nanojev_gamer_v1_information_localization.py',
 'tools/nanojev_gamer_v1_joint_constraint_v18.py',
 'tools/nanojev_gamer_v1_joint_head_repair.py',
 'tools/nanojev_gamer_v1_joint_sign_magnitude_lab.py',
 'tools/nanojev_gamer_v1_lora_sign_stress.py',
 'tools/nanojev_gamer_v1_margin_consolidation_v13.py',
 'tools/nanojev_gamer_v1_margin_feasibility_v15.py',
 'tools/nanojev_gamer_v1_math_retention_v9.py',
 'tools/nanojev_gamer_v1_math_transition_v8.py',
 'tools/nanojev_gamer_v1_mathematical_acquisition_v22.py',
 'tools/nanojev_gamer_v1_nonlinear_feasibility_v16.py',
 'tools/nanojev_gamer_v1_number_distance.py',
 'tools/nanojev_gamer_v1_operand_causality_v23.py',
 'tools/nanojev_gamer_v1_operand_span_causality_v26.py',
 'tools/nanojev_gamer_v1_operand_sufficiency_audit.py',
 'tools/nanojev_gamer_v1_operand_token_causality_v24.py',
 'tools/nanojev_gamer_v1_ordered_token_causality_v25.py',
 'tools/nanojev_gamer_v1_pairs.py',
 'tools/nanojev_gamer_v1_payoff_precision_lab.py',
 'tools/nanojev_gamer_v1_polarity_magnitude_repair.py',
 'tools/nanojev_gamer_v1_polarity_magnitude_v2.py',
 'tools/nanojev_gamer_v1_positional_digit_audit.py',
 'tools/nanojev_gamer_v1_precision_continuation_v19.py',
 'tools/nanojev_gamer_v1_precision_resolution_v20.py',
 'tools/nanojev_gamer_v1_protected_alignment_lab.py',
 'tools/nanojev_gamer_v1_protected_math_repair_v7.py',
 'tools/nanojev_gamer_v1_radius_activations.py',
 'tools/nanojev_gamer_v1_representation_transfer_audit.py',
 'tools/nanojev_gamer_v1_role_reversal_retention_v29.py',
 'tools/nanojev_gamer_v1_s_payoff_operational_acceptance.py',
 'tools/nanojev_gamer_v1_selector_retention_training_v28.py',
 'tools/nanojev_gamer_v1_separability.py',
 'tools/nanojev_gamer_v1_shadow_precision_v21.py',
 'tools/nanojev_gamer_v1_shared_digit_repair_lab.py',
 'tools/nanojev_gamer_v1_sign_information_probe.py',
 'tools/nanojev_gamer_v1_sign_only.py',
 'tools/nanojev_gamer_v1_structured_head_lab.py',
 'tools/nanojev_gamer_v1_sufficiency.py',
 'tools/nanojev_gamer_v1_threshold_calibration.py',
 'tools/nanojev_gamer_v1_to_numerical_shadow.py',
 'tools/nanojev_gamer_v1_token_localization_lab.py',
 'tools/nanojev_gamer_v1_transition_games.py',
 'tools/nanojev_gamer_v1_upstream_path.py',
 'tools/nanojev_gamer_v1_v30_live_inference.py',
 'tools/nanojev_gamer_v1_v31_live_regression.py',
 'tools/nanojev_gamer_v1_v33_game_learning.py',
 'tools/nanojev_gamer_v1_v34_grounded_game_learning.py',
 'tools/nanojev_gamer_v1_zero_line_decoder_v30.py',
 'tools/nanojev_gamer_v1_zero_sign_frob.py',
 'tools/nanojev_hub_request.py',
 'tools/nanojev_image_bootstrap.py',
 'tools/nanojev_lifecycle_service.py',
 'tools/nanojev_objective_api.py',
 'tools/nanojev_three_backbone_clef_sized_live_train.py',
 'tools/nanojev_three_backbone_clef_sized_live_train_smoke.py',
 'tools/nanojev_three_backbone_clef_tinystories_structured_supervision_train.py',
 'tools/nanojev_two_game_spine_smoke.py')

retainedNanoJevTestPaths = ('tests/test_bridge_boarding_nanojev_choices.py',
 'tests/test_bridge_nanojev_captain_decisions.py',
 'tests/test_bridge_nanojev_live_endpoint_smoke.py',
 'tests/test_nanojev_clef_service.py',
 'tests/test_nanojev_gamer_v1_v30_live_inference.py',
 'tests/test_nanojev_gamer_v1_v31_live_regression.py',
 'tests/test_nanojev_hub_integration.py',
 'tests/test_nanojev_image_bootstrap.py',
 'tests/test_nanojev_managed_startup.py',
 'tests/test_nanojev_provider_local.py',
 'tests/test_nanojev_shared_head_patch2.py',
 'tests/test_nanojev_source_image_refresh.py',
 'tests/test_nanojev_startup.py')

excludedNanoJevResearchToolPaths = ('tools/clef_flash_joint_head_train_smoke.py',
 'tools/hawk_dove_continuation_head.py',
 'tools/hawk_dove_head_smoke.py')

gameNativeOwnedPaths = ('nanojev/tools/sc08b_gs04b3a.js',
 'nanojev/tools/sc08b_gs04b3c.js',
 'nanojev/tools/sc08b_smoke_game.js',
 'nanojev/tools/sc08b_transform_game.js',
 'nanojev/tools/sc13a_expanded_game.js',
 'nanojev/tools/sc14b_network_flow.js',
 'nanojev/tools/sc14b_network_trade.js',
 'nanojev/tools/sc17a_competitive_probe.js',
 'nanojev/tools/sc17b_security_v2_probe.js',
 'nanojev/tools/sc17c_security_probe.js',
 'nanojev/tools/sc17e_offense_probe.js',
 'nanojev/tools/sc17f_relative_probe.js',
 'nanojev/tools/sc17l_synthesis.js',
 'nanojev/tools/sc27j_resident_game.js',
 'nanojev/tools/sc28a_astrometric_adapter.js',
 'nanojev/tools/sc28a_captain_surface.py',
 'nanojev/tools/sc28a_smoke_hud.html',
 'nanojev/tools/space_captain_security.js')

allowedGeneratedExactPaths = ('runtime/main-computer-runtime.json',
 'runtime/deployments/dev/latest.json',
 'runtime/deployments/test/latest.json',
 'runtime/deployments/testnet/latest.json',
 'runtime/deployments/mainnet/latest.json')

allowedGeneratedPrefixes = ('runtime/websites/hub-site/', 'runtime/websites/johnrraymond/')

blockedGeneratedExactPaths = ('deploy/local-platform/generated/docker-compose.websites.yml',)

blockedGeneratedPrefixes = ('deploy/local-platform/generated/',)

blockedGeneratedSuffixes = ('/.main-computer/local-platform/docker-compose.yml',)

blockedDirectoryNames = ('node_modules',
 '__pycache__',
 '.pytest_cache',
 '.mypy_cache',
 '.ruff_cache',
 '.git',
 '.venv',
 'venv',
 'chat_console_shared_variables',
 'spreadsheets',
 '.tmp',
 'harness_output',
 'harness_output_pretty_docs',
 'harness_output_game_editor',
 'migration',
 'release_reports',
 'debug_assets',
 '.main_computer_browser_profile',
 'cache')

blockedDirectoryNameSuffixes = ('.egg-info',)

blockedExactPaths = ('.prod.lock',
 'aider.log',
 'runtime',
 'energy_credits',
 'release_reports',
 'generated_component_docs/work',
 'generated_component_docs/archive',
 'generated_component_docs/doc-build.json',
 'generated_component_docs/doc-health.json',
 'generated_component_docs/graph.json',
 'main_computer/.main_computer_browser_profile',
 'main_computer/debug_assets',
 'contracts/cache',
 'contracts/out')

blockedPrefixes = ('runtime/',
 'energy_credits/',
 'release_reports/',
 'aider.log/',
 'generated_component_docs/work/',
 'generated_component_docs/archive/',
 'tools/documentation/plan-',
 'main_computer/.main_computer_browser_profile/',
 'main_computer/debug_assets/',
 'contracts/cache/',
 'contracts/out/',
 'revision_control/',
 'tools/patching/',
 'tools/mcos01/webview2/windows-storage/')

blockedFileNames = ('.DS_Store',
 'Thumbs.db',
 '.env',
 'aider.log',
 'small_aider.log',
 'solidity-files-cache.json',
 'ssh_password.local')

blockedFileNamePrefixes = ('.env.',)

blockedExtensions = ('.pyc', '.pyo', '.tmp', '.bak', '.pid', '.local')

mainExportItems = ('main_computer',
 'tests',
 'contracts',
 'dev-diagnosis.py',
 'dev-chain-diagnosis.py',
 'dev-chain-reset.py',
 'dev-chain-flow.py',
 'dev-chain-ledger-bridge.py',
 'dev-chain-wallet-smoke-guide.py',
 'exp-fdb-hub.py',
 'exp-fdb-agent.py',
 'docker-compose.executor.yml',
 'Dockerfile.full_executor',
 'Dockerfile.executor',
 'start-main-computer-docker-windows.ps1',
 'bootstrap-main-computer-windows.ps1',
 'bootstrap-main-computer-python-windows.ps1',
 'run-main-computer-test.ps1',
 'install-main-computer-python-target.ps1',
 'pretty_docs',
 'new_patch.py',
 'new_diff.py',
 'git-control.py',
 'git_dirty.py',
 'missing.txt',
 'README.md',
 'ENVIRONMENT.md',
 'TODO.md',
 'generated_component_docs',
 'pyproject.toml',
 'requirements.txt',
 '.dockerignore',
 'docker-compose.dev.yml',
 'docker-compose.onlyoffice.yml',
 'docker-compose.onlyoffice.hardened.yml',
 'deploy/onlyoffice-hardened-nginx.conf',
 'deploy/onlyoffice-editor-host.html',
 'deploy/onlyoffice-editor-host.js',
 'deploy/onlyoffice-workbook-capabilities.js',
 'deploy/onlyoffice-workbook-plugin',
 'docker-compose.applications.yml',
 'docker-compose.gitea.yml',
 'Dockerfile.hub.exp-fdb',
 'docker-compose.nanojev.yml',
 'docker-compose.astrometric.yml',
 'docker/astrometric-renderer/',
 'run-exp-fdb-hub.py',
 '.githooks',
 'docker',
 'fdb_mutate_harness.py',
 'hub_mutate_harness.py',
 'seh_mutate_harness.py',
 'deploy/seh/Dockerfile',
 'deploy/seh/target.example.json',
 'deploy/local-platform',
 'deploy/scheduler-lab/docker-compose.worker-lab.yml',
 'deploy/scheduler-lab/Dockerfile.simulator',
 'deploy/scheduler-lab/README.md',
 'deploy/coolify/local-docker',
 'deploy/coolify/push_site_scp.py',
 'deploy/coolify/remote_site_release.py',
 'deploy/hub-topology',
 'proto-dev',
 'control-main-computer.ps1',
 'dev-control.ps1',
 'prod-command.py',
 'export-main-computer-test.ps1',
 'export-main-computer-test.py',
 'export-main-computer-test-deprecated.ps1',
 'mother_mutate_harness.py',
 'mcel_apps',
 'tools',
 'scripts',
 'runtime/main-computer-runtime.json',
 'runtime/deployments/dev/latest.json',
 'runtime/deployments/test/latest.json',
 'runtime/deployments/testnet/latest.json',
 'runtime/deployments/mainnet/latest.json',
 'runtime/websites/hub-site',
 'runtime/websites/johnrraymond',
 'diagnosis-docker-windows-host-paths-v5.ps1',
 'start.bat',
 'stop.bat',
 'start_v2.bat',
 'stop_v2.bat',
 'start.sh',
 'stop.sh',
 'coolify_twiddle.py',
 'coolify_deploy_twiddle.py',
 '.gitignore',
 'conftest.py')

gameExportItems = ('game_projects',
 'mcel_apps/space-captain',
 'main_computer',
 'tools',
 'tests',
 'pretty_docs',
 'nanojev/tools')

nanojevExportItems = ('nanojev',)

py2bendExportItems = ('deploy/py2bend', 'tools', 'tests', 'pyproject.toml', 'requirements.txt', 'conftest.py')

COMPONENTS = ('main', 'game', 'nanojev', 'py2bend')
ARCHIVE_PREFIXES = {'main': 'main_computer', 'game': 'game_mc',
                    'nanojev': 'nanojev_mc', 'py2bend': 'bend_mc'}

def archive_prefix(project, component):
    # The project name remains the shared ZIP member root and cache namespace.
    # Explicit custom project names retain their existing naming convention.
    if project == 'main_computer_test':
        return ARCHIVE_PREFIXES[component]
    return project + ('' if component == 'main' else '-' + component)

def current_archive_name(name, project, component):
    return re.fullmatch(re.escape(archive_prefix(project, component)) +
                        r'-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.zip', name) is not None

ITEMS = dict(zip(COMPONENTS, (mainExportItems, gameExportItems, nanojevExportItems, py2bendExportItems)))
REQUIRED = {
    'main': ('deploy/seh/Dockerfile', 'deploy/seh/target.example.json'),
    'py2bend': ('tools/python3_to_bend2/__main__.py', 'tests/fixtures/python3_to_bend2/',
                'tests/test_python3_to_bend2_cli.py', 'deploy/py2bend/Dockerfile',
                'deploy/py2bend/smoke.sh', 'deploy/py2bend/requirements-toolchain.txt'),
}
GAME_PARENTS = frozenset(('main_computer', 'main_computer/web', 'main_computer/web/applications',
    'main_computer/web/applications/scripts', 'mcel_apps', 'tools', 'tests', 'tests/fixtures',
    'pretty_docs', 'nanojev', 'nanojev/tools'))
PY2_SHARED = frozenset(('tools', 'tests', 'tests/fixtures', 'deploy', 'tools/__init__.py',
                        'pyproject.toml', 'requirements.txt', 'conftest.py'))
GAME_RE = re.compile(r'^(?:(?:game_projects|mcel_apps/space-captain)(?:/|$)|'
    r'(?:main_computer|tools)/mcel_space_captain_[^/]+\.py$|'
    r'main_computer/web/applications/scripts/mcel-space-captain-[^/]+\.js$|'
    r'tests/test_mcel_space_captain[^/]*\.py$|tests/fixtures/space_captain[^/]*\.json$|'
    r'pretty_docs/sc[0-9]{2}[^/]*\.md$|nanojev/tools/sc(?:29|30)[^/]*\.(?:js|py|html|json)$)')
PY2_RE = re.compile(r'^(?:(?:tools/python3_to_bend2|tests/fixtures/python3_to_bend2|deploy/py2bend)(?:/|$)|tests/test_python3_to_bend2[^/]*\.py$)')
# PowerShell's comparisons are case-insensitive. Preserve spelling in archive names.
for _name in ('retainedNanoJevToolPaths','retainedNanoJevTestPaths','excludedNanoJevResearchToolPaths',
              'gameNativeOwnedPaths','allowedGeneratedExactPaths','allowedGeneratedPrefixes',
              'blockedGeneratedExactPaths','blockedGeneratedPrefixes','blockedGeneratedSuffixes',
              'blockedDirectoryNames','blockedDirectoryNameSuffixes','blockedExactPaths','blockedPrefixes',
              'blockedFileNames','blockedFileNamePrefixes','blockedExtensions'):
    globals()[_name] = tuple(x.lower() for x in globals()[_name])

def prefixed(p, prefixes):
    return any(p == q.rstrip('/') or p.startswith(q) for q in prefixes)

def allowed(path, directory, component):
    p = path.lower().strip('/')
    if p != 'agents.md':
        game = bool(GAME_RE.match(p)) or p in gameNativeOwnedPaths
        if component == 'game':
            if not (game or directory and p in GAME_PARENTS): return False
        elif game: return False
        py2 = bool(PY2_RE.match(p)) or p in ('tools/seh_lifetime_certify.py','tests/test_seh_lifetime_certify.py')
        if component == 'py2bend':
            if not (py2 or p in PY2_SHARED): return False
        elif py2: return False
        nano = p == 'nanojev' or p.startswith('nanojev/')
        if component == 'nanojev':
            if not nano: return False
        elif component != 'game':
            if nano: return False
            if p.startswith('tools/') and (p in excludedNanoJevResearchToolPaths or
                    ('nanojev' in p and p not in retainedNanoJevToolPaths)): return False
            if p.startswith('tests/') and 'nanojev' in p and p not in retainedNanoJevTestPaths: return False
            if p.startswith(('pretty_docs/','scripts/')) and 'nanojev' in p: return False
    if p in allowedGeneratedExactPaths: return True
    generated = prefixed(p, allowedGeneratedPrefixes)
    if p in blockedGeneratedExactPaths or prefixed(p, blockedGeneratedPrefixes) or p.endswith(blockedGeneratedSuffixes): return False
    if not generated and (p in blockedExactPaths or prefixed(p, blockedPrefixes)): return False
    if any(part in blockedDirectoryNames or part.endswith(blockedDirectoryNameSuffixes) for part in p.split('/')): return False
    if not directory:
        name = p.rsplit('/',1)[-1]
        if name in blockedFileNames or name.startswith(blockedFileNamePrefixes) or Path(name).suffix in blockedExtensions: return False
    return True

WINDOWS = os.name == 'nt'


class SourceChanged(RuntimeError):
    """A transient source-tree race; safe to retry without publishing."""


def source_error(exc):
    return isinstance(exc, (FileNotFoundError, NotADirectoryError)) or getattr(exc, 'winerror', None) in (32, 33)


def source_signature(path):
    try:
        st = path.lstat()
    except OSError as exc:
        if not source_error(exc): raise
        raise SourceChanged(f'Source temporarily unavailable: {path}') from exc
    if stat.S_ISLNK(st.st_mode) or getattr(st, 'st_file_attributes', 0) & 0x400:
        raise RuntimeError(f'Eligible link/reparse point not supported: {path}')
    if not stat.S_ISREG(st.st_mode):
        raise SourceChanged(f'Source no longer a regular file: {path}')
    return signature(st)


def open_source(path):
    try: return path.open('rb')
    except OSError as exc:
        if not source_error(exc): raise
        raise SourceChanged(f'Source temporarily unavailable: {path}') from exc



def signature(s):
    return (s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino, s.st_dev, s.st_mode)


def check_source_path(path, expected):
    # Compare path-based metadata only with the path-based scan snapshot.
    observed = source_signature(path)
    if observed != expected:
        raise SourceChanged(f'Source changed (path metadata): {path}; expected={expected}; observed={observed}')


def check_source_handle(f, path, expected, opened=None):
    # Windows path and descriptor stat implementations may expose different
    # metadata for the same file. Do not require cross-API tuple equality there.
    # Still compare size across APIs and all handle fields against their own
    # baseline on subsequent reads. POSIX retains the original exact check.
    observed = signature(os.fstat(f.fileno()))
    if opened is None:
        if observed[0] != expected[0] or (not WINDOWS and observed != expected):
            raise SourceChanged(f'Source changed (open metadata): {path}; expected={expected}; observed={observed}')
    elif observed != opened:
        raise SourceChanged(f'Source changed (handle metadata): {path}; expected={opened}; observed={observed}')
    check_source_path(path, expected)
    return observed

class DirectoryIndex:
    """Membership cache only: directory mtime is NOT a file-content clock."""
    def __init__(self, root, cache_root):
        self.root=root
        key=hashlib.sha256(str(root).encode()).hexdigest()
        self.path=cache_root/'directory-index'/(key+'.json')
        data=json_read(self.path)
        self.records=data.get('directories',{}) if isinstance(data,dict) and data.get('version')==1 else {}
        if not isinstance(self.records,dict): self.records={}
        self.changed=False
        self.stats={'directories_enumerated':0,'directory_cache_hits':0,'file_metadata_reads':0,'directory_metadata_reads':0,'path_probes':0,'full_scans':0}

    def children(self,path,rel,s):
        sig=list(signature(s)); record=self.records.get(rel)
        if isinstance(record,dict) and record.get('stat')==sig:
            names=record.get('names')
            if isinstance(names,list) and all(isinstance(n,str) and n not in ('','.','..') and '/' not in n and '\\' not in n for n in names):
                self.stats['directory_cache_hits']+=1
                return names
        self.stats['directories_enumerated']+=1
        try:
            with os.scandir(path) as it: names=sorted(e.name for e in it)
            if signature(path.lstat())!=tuple(sig): raise SourceChanged(f'Directory changed during enumeration: {path}')
            self.stats['directory_metadata_reads']+=1
        except OSError as exc:
            if not source_error(exc): raise
            raise SourceChanged(f'Directory changed during enumeration: {path}') from exc
        self.records[rel]={'stat':sig,'names':names}; self.changed=True
        return names

    def invalidate(self,rel=None):
        if rel is None:
            self.records.clear(); self.changed=True; return
        # Invalidate membership for the parent and the changed subtree, including case-only renames.
        key=rel.casefold(); parent=key.rpartition('/')[0]
        for p in list(self.records):
            q=p.casefold()
            if q==parent or q==key or q.startswith(key+'/'):
                del self.records[p]; self.changed=True

    def save(self):
        if self.changed:
            json_write(self.path,{'version':1,'directories':self.records}); self.changed=False


def within_path(path, parent):
    p=path.casefold(); q=parent.casefold()
    return p==q or p.startswith(q+'/')


def has_ancestor(path, roots, include_self=True):
    p=path.casefold()
    if include_self and p in roots: return True
    while '/' in p:
        p=p.rpartition('/')[0]
        if p in roots: return True
    return False

def event_roots(rel,component):
    """Find eligible scan roots affected by a path, without touching disk."""
    roots=[]
    for item in (*ITEMS[component],'AGENTS.md'):
        item=item.rstrip('/')
        if within_path(item,rel):
            roots.append(rel if item.casefold()==rel.casefold() else item)
        elif within_path(rel,item):
            parts=rel.split('/'); start=len(item.split('/'))
            if all(allowed('/'.join(parts[:n]),True,component) for n in range(start,len(parts))) and (allowed(rel,False,component) or allowed(rel,True,component)):
                roots.append(rel)
    return tuple(p for p in dict.fromkeys(roots) if not any(p.casefold()!=q.casefold() and within_path(p,q) for q in roots))


def validate_snapshot(root,component,result):
    if not result: raise RuntimeError(f'{component}: no source files under {root}')
    folded=[p.casefold() for p in result]
    if len(set(folded))!=len(folded): raise RuntimeError('Case-insensitive archive path collision')
    for required in REQUIRED.get(component,()):
        if not (any(p.startswith(required) for p in result) if required.endswith('/') else required in result):
            raise RuntimeError(f'{component}: required source omitted: {required}')
    return dict(sorted(result.items()))


def scan(root,component,directories=None,roots=None):
    result={}
    if directories and roots is None: directories.stats['full_scans']+=1
    def visit(path,rel):
        if directories: directories.stats['path_probes']+=1
        try: s=path.lstat()
        except (FileNotFoundError,NotADirectoryError): return
        directory=stat.S_ISDIR(s.st_mode)
        if not allowed(rel,directory,component): return
        if stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400:
            raise RuntimeError(f'Eligible link/reparse point not supported: {path}')
        if directory:
            if directories:
                directories.stats['directory_metadata_reads']+=1
                names=directories.children(path,rel,s)
            else:
                try: names=sorted(p.name for p in path.iterdir())
                except OSError as exc:
                    if not source_error(exc): raise
                    raise SourceChanged(f'Source directory changed during scan: {path}') from exc
            for name in names: visit(path/name,rel+'/'+name)
        elif stat.S_ISREG(s.st_mode):
            if directories: directories.stats['file_metadata_reads']+=1
            result[rel]=signature(s)
        else: raise RuntimeError(f'Not a regular source file: {path}')
    for item in roots if roots is not None else (*ITEMS[component],'AGENTS.md'):
        item=item.rstrip('/')
        parent=root
        for part in item.split('/')[:-1]:
            parent=parent/part
            if directories: directories.stats['path_probes']+=1; directories.stats['directory_metadata_reads']+=1
            try: ps=parent.lstat()
            except (FileNotFoundError,NotADirectoryError): break
            if stat.S_ISLNK(ps.st_mode) or getattr(ps,'st_file_attributes',0)&0x400:
                raise RuntimeError(f'Eligible source parent is a link: {parent}')
        visit(root/item,item)
    return validate_snapshot(root,component,result) if roots is None else result


class ChangeQueue:
    """Bounded, coalescing mailbox. None means notification loss/reconciliation."""
    def __init__(self,components):
        self.components=components; self.cv=threading.Condition(); self.paths={}; self.overflow=False; self.failure=None
    def push(self,events):
        with self.cv:
            if events is None: self.overflow=True; self.paths.clear()
            elif not self.overflow:
                for rel,action in events:
                    # Short-name aliases are ambiguous; reconcile rather than miss an edit.
                    if '~' in rel: self.overflow=True; self.paths.clear(); break
                    if any(event_roots(rel,c) for c in self.components):
                        # Retain both spellings on case-only rename; current filesystem decides membership.
                        self.paths[rel]=action if action!=3 else self.paths.get(rel,3)
                    if len(self.paths)>32768: self.overflow=True; self.paths.clear(); break
            if self.paths or self.overflow: self.cv.notify_all()
    def fail(self,exc):
        with self.cv: self.failure=exc; self.overflow=True; self.cv.notify_all()
    def drain(self):
        with self.cv:
            if self.failure: raise RuntimeError(f'Windows watcher failed: {self.failure}')
            result=None if self.overflow else dict(self.paths)
            self.paths.clear(); self.overflow=False
            return result
    def wait(self,timeout=None):
        with self.cv:
            return self.cv.wait_for(lambda: self.paths or self.overflow or self.failure,timeout)


def decode_notifications(data):
    events=[]; pos=0
    if not data: return None
    while True:
        if pos+12>len(data): return None
        offset,action,length=struct.unpack_from('<III',data,pos)
        if action not in (1,2,3,4,5) or length%2 or length==0 or pos+12+length>len(data): return None
        try: rel=data[pos+12:pos+12+length].decode('utf-16-le').replace('\\','/')
        except UnicodeError: return None
        if any(p in ('','.','..') or ':' in p or '\0' in p for p in rel.split('/')): return None
        events.append((rel,action))
        if not offset: return events
        if offset<12+length or offset%4 or pos+offset>=len(data): return None
        pos+=offset


class WindowsWatcher:
    """ReadDirectoryChangesW, overlapped, armed before startup reconciliation."""
    def __init__(self,root,mailbox):
        self.root=root; self.mailbox=mailbox; self.ready=threading.Event(); self.stop=threading.Event()
        self.thread=threading.Thread(target=self.run,name='iex-win-notify',daemon=True)
    def __enter__(self):
        self.thread.start()
        if not self.ready.wait(10): self.__exit__(None,None,None); raise RuntimeError('Windows watcher startup timed out')
        if self.mailbox.failure: self.__exit__(None,None,None); raise RuntimeError(f'Windows watcher failed: {self.mailbox.failure}')
        return self
    def __exit__(self,*args):
        self.stop.set(); self.thread.join(5)
    def run(self):
        try: self.read_loop()
        except Exception as exc:
            if not self.stop.is_set(): self.mailbox.fail(exc)
        finally: self.ready.set()
    def read_loop(self):
        import ctypes as C
        from ctypes import wintypes as W
        class OVERLAPPED(C.Structure):
            _fields_=[('Internal',C.c_size_t),('InternalHigh',C.c_size_t),('Offset',W.DWORD),('OffsetHigh',W.DWORD),('hEvent',W.HANDLE)]
        K=C.WinDLL('kernel32',use_last_error=True)
        def api(name,args,result):
            f=getattr(K,name); f.argtypes=args; f.restype=result; return f
        create=api('CreateFileW',[W.LPCWSTR,W.DWORD,W.DWORD,C.c_void_p,W.DWORD,W.DWORD,W.HANDLE],W.HANDLE)
        create_event=api('CreateEventW',[C.c_void_p,W.BOOL,W.BOOL,W.LPCWSTR],W.HANDLE)
        read=api('ReadDirectoryChangesW',[W.HANDLE,C.c_void_p,W.DWORD,W.BOOL,W.DWORD,C.POINTER(W.DWORD),C.POINTER(OVERLAPPED),C.c_void_p],W.BOOL)
        result=api('GetOverlappedResult',[W.HANDLE,C.POINTER(OVERLAPPED),C.POINTER(W.DWORD),W.BOOL],W.BOOL)
        wait=api('WaitForSingleObject',[W.HANDLE,W.DWORD],W.DWORD)
        reset=api('ResetEvent',[W.HANDLE],W.BOOL)
        cancel=api('CancelIoEx',[W.HANDLE,C.POINTER(OVERLAPPED)],W.BOOL)
        close=api('CloseHandle',[W.HANDLE],W.BOOL)
        h=create(str(self.root),1,7,None,3,0x42000000,None) # LIST_DIRECTORY, all sharing, backup semantics + overlapped
        if h==C.c_void_p(-1).value or not h: raise C.WinError(C.get_last_error())
        event=None; active=False; ov=OVERLAPPED(); buf=(W.DWORD*16384)(); n=W.DWORD()
        try:
            event=create_event(None,True,False,None)
            if not event: raise C.WinError(C.get_last_error())
            while not self.stop.is_set():
                if not reset(event): raise C.WinError(C.get_last_error())
                ov=OVERLAPPED(); ov.hEvent=event
                if not read(h,buf,C.sizeof(buf),True,0x5f,None,C.byref(ov),None): # names, size, last write, creation, attributes
                    err=C.get_last_error()
                    if err==1022: self.mailbox.push(None); continue
                    if err!=997: raise C.WinError(err)
                active=True; self.ready.set()
                while not self.stop.is_set():
                    status=wait(event,200)
                    if status==0: break
                    if status!=258: raise C.WinError(C.get_last_error())
                if self.stop.is_set(): break
                ok=result(h,C.byref(ov),C.byref(n),False); active=False
                if not ok:
                    err=C.get_last_error()
                    if err==1022: self.mailbox.push(None); continue
                    raise C.WinError(err)
                self.mailbox.push(decode_notifications(C.string_at(buf,n.value)))
        finally:
            if active:
                cancel(h,C.byref(ov)); result(h,C.byref(ov),C.byref(n),True)
            if event: close(event)
            close(h)


class Discovery:
    """Live component manifests; only notification paths are refreshed after startup."""
    def __init__(self,root,cache,components,mailbox):
        self.root=root; self.components=components; self.mailbox=mailbox
        self.dirs=DirectoryIndex(root,cache); self.snapshots={}; self.dirty=set(components); self.recovery_scans=0
    def reconcile(self,overflow=False):
        if overflow:
            self.dirs.invalidate(); self.recovery_scans+=1
            debug('FOLLOW notification loss: full reconciliation')
        new={c:scan(self.root,c,self.dirs) for c in self.components}
        self.dirty.update(c for c in self.components if self.snapshots.get(c)!=new[c]); self.snapshots=new
    def sync(self):
        events=self.mailbox.drain()
        if events is None or not self.snapshots:
            self.reconcile(events is None); return
        if not events: return
        # Collapse notifications below changed directory paths. Directory modification
        # events are normally absent for file edits; avoid walking a known unchanged directory.
        try:
            expanded={}
            for rel,action in events.items():
                record=self.dirs.records.get(rel)
                if action==3 and record:
                    self.dirs.stats['directory_metadata_reads']+=1; self.dirs.stats['path_probes']+=1
                    try: st=(self.root/rel).lstat()
                    except (FileNotFoundError,NotADirectoryError): pass
                    else:
                        sig=signature(st); oldsig=record.get('stat',[])
                        if (stat.S_ISDIR(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x400
                                and len(oldsig)==6 and tuple(oldsig[3:5])==sig[3:5]):
                            old_names=set(record.get('names',[]))
                            new_names=set(self.dirs.children(self.root/rel,rel,st))
                            for name in sorted(old_names-new_names): expanded.setdefault(rel+'/'+name,2)
                            for name in sorted(new_names-old_names): expanded.setdefault(rel+'/'+name,1)
                            continue
                expanded[rel]=action if action!=3 else expanded.get(rel,3)
            events=expanded
            for rel,action in events.items():
                if action!=3: self.dirs.invalidate(rel)
            updated={}
            for c in self.components:
                old=self.snapshots[c]; roots=[]
                for rel,action in events.items():
                    roots.extend(event_roots(rel,c))
                if not roots: continue
                roots=list(dict.fromkeys(roots))
                root_keys={p.casefold() for p in roots}
                roots=[p for p in roots if not has_ancestor(p,root_keys,False)]
                root_keys={p.casefold() for p in roots}
                new=dict(old)
                # Remove all old paths first, then insert current existing paths. Handles both sides of a rename.
                for p in list(new):
                    if has_ancestor(p,root_keys): del new[p]
                refreshed=scan(self.root,c,self.dirs,roots)
                if WINDOWS:
                    # Windows accepts both spellings of a case-only rename; keep the last (new) spelling.
                    folded={p.casefold():(p,s) for p,s in refreshed.items()}
                    refreshed=dict(folded.values())
                new.update(refreshed); new=validate_snapshot(self.root,c,new)
                if new!=old: updated[c]=new
            self.snapshots.update(updated); self.dirty.update(updated)
        except (SourceChanged,RuntimeError,OSError):
            # Events have been drained; force a fresh reconciliation on retry, never lose them.
            self.mailbox.push(None); raise
    def snapshot(self,c): return dict(self.snapshots[c])


CHUNK = 1024*1024
LEVEL = 6
PROFILE = f'raw-deflate-v1-level{LEVEL}-zlib-{zlib.ZLIB_RUNTIME_VERSION}'
# Fixed, single-file artifact header: magic, source SHA, compressed SHA, CRC, raw size, compressed size.
HEADER = struct.Struct('<8s32s32sIQQ')
MAGIC = b'IEX01A01'

def hash_stream(f):
    h = hashlib.sha256()
    while chunk := f.read(CHUNK): h.update(chunk)
    return h.digest()

def hash_file(p, advance=None):
    with p.open('rb') as f:
        if advance is None: return hash_stream(f)
        h = hashlib.sha256()
        while chunk := f.read(CHUNK):
            h.update(chunk); advance(len(chunk))
        return h.digest()

def temp_path(parent):
    fd, name = tempfile.mkstemp(prefix='.iex-', suffix='.tmp', dir=parent)
    os.close(fd)
    return Path(name)

@dataclass(frozen=True)
class Artifact:
    path: Path
    source: bytes
    compressed: bytes
    crc: int
    size: int
    packed: int

class Cache:
    def __init__(self, root):
        self.root = root / 'objects' / PROFILE
        self.root.mkdir(parents=True, exist_ok=True)
        self.calls = 0
        self.raw_bytes = 0
        self.hits = 0
        self.repairs = 0
        self.metadata_hits = 0
        self.source_reads = 0
    def locate(self, digest):
        key = digest.hex()
        return self.root / key[:2] / (key+'.deflate')
    def load(self, path, digest, size):
        try:
            with path.open('rb') as f:
                magic, source, compressed, crc, raw, packed = HEADER.unpack(f.read(HEADER.size))
                if magic != MAGIC or source != digest or raw != size or path.stat().st_size != HEADER.size+packed:
                    return None
                if hash_stream(f) != compressed: return None
                return Artifact(path, source, compressed, crc, raw, packed)
        except (OSError, struct.error): return None
    def from_index(self, expected, record):
        # The index is trusted local build state, like the object cache.
        # On a metadata hit neither the source nor compressed payload is read.
        try:
            if tuple(record['source_stat']) != expected:
                return None
            digest = bytes.fromhex(record['source'])
            compressed = bytes.fromhex(record['compressed'])
            crc, packed = record['crc'], record['packed']
            if len(digest) != 32 or len(compressed) != 32 or not isinstance(crc, int) or not 0 <= crc <= 0xffffffff or not isinstance(packed, int) or packed < 0:
                return None
            target = self.locate(digest)
            observed = signature(target.lstat())
            if observed != tuple(record['artifact_stat']) or observed[0] != HEADER.size+packed or not stat.S_ISREG(observed[5]):
                return None
            self.metadata_hits += 1
            self.hits += 1
            return Artifact(target,digest,compressed,crc,expected[0],packed)
        except (KeyError, TypeError, ValueError, OSError, AttributeError):
            return None

    def index_record(self, expected, a):
        return {'source_stat': list(expected), 'source': a.source.hex(),
                'compressed': a.compressed.hex(), 'crc': a.crc, 'packed': a.packed,
                'artifact_stat': list(signature(a.path.lstat()))}

    def get(self, path, expected):
        self.source_reads += 1
        check_source_path(path, expected)
        with open_source(path) as f:
            opened = check_source_handle(f, path, expected)
            source_hash = hashlib.sha256(); source_crc = 0; source_size = 0
            while chunk := f.read(CHUNK):
                source_hash.update(chunk); source_crc = zlib.crc32(chunk,source_crc)
                source_size += len(chunk)
            digest = source_hash.digest()
            if source_size != expected[0]:
                raise SourceChanged(f'Source changed (read size): {path}; expected={expected[0]}; observed={source_size}')
            check_source_handle(f, path, expected, opened)
            target = self.locate(digest)
            a = self.load(target,digest,expected[0])
            if a is not None and a.crc == source_crc:
                self.hits += 1
                return a
            if target.exists(): self.repairs += 1
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = temp_path(target.parent)
            try:
                f.seek(0)
                self.calls += 1  # actual compressor construction, not inferred from timings
                compressor = zlib.compressobj(LEVEL,zlib.DEFLATED,-15)
                raw_hash, packed_hash = hashlib.sha256(), hashlib.sha256()
                raw_size = packed_size = crc = 0
                with tmp.open('wb') as out:
                    out.write(b'\0'*HEADER.size)
                    while chunk := f.read(CHUNK):
                        raw_hash.update(chunk); raw_size += len(chunk)
                        crc = zlib.crc32(chunk,crc)
                        packed = compressor.compress(chunk)
                        out.write(packed); packed_hash.update(packed); packed_size += len(packed)
                    packed = compressor.flush()
                    out.write(packed); packed_hash.update(packed); packed_size += len(packed)
                    if raw_hash.digest() != digest or raw_size != expected[0]:
                        raise SourceChanged(f'Source changed during compression: {path}')
                    check_source_handle(f, path, expected, opened)
                    out.seek(0)
                    out.write(HEADER.pack(MAGIC,digest,packed_hash.digest(),crc,raw_size,packed_size))
                os.replace(tmp,target)
                self.raw_bytes += raw_size
                return Artifact(target,digest,packed_hash.digest(),crc,raw_size,packed_size)
            finally: tmp.unlink(missing_ok=True)

# ZIP link editor. Local and central headers are new; payload bytes are copied verbatim.
# ZIP64 is emitted when required, including large offsets and high entry counts.
U32 = 0xffffffff
U16 = 0xffff
DOS_DATE = 33  # 1980-01-01, deterministic; timestamp-only changes do not affect exports

def extra64(values):
    return struct.pack('<HH',1,8*len(values)) + struct.pack('<'+'Q'*len(values),*values) if values else b''

# Stable lexical radix tree: splits use path bits, not positions or payload
# sizes. A content edit cannot move any unrelated entry into another leaf.
# Each leaf caches concatenated complete ZIP local records. Branches contain
# only child identities and aggregate sizes; no duplicated subtree payloads.
LINK_PROFILE = 'zip-radix-v1-leaf64'
LINK_LEAF_FILES = 64

@dataclass(frozen=True)
class LinkNode:
    key: str
    size: int
    count: int
    left: LinkNode | None = None
    right: LinkNode | None = None
    rows: tuple = ()


def link_key(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()


def local_record(name,a):
    large_raw,large_packed=a.size>=U32,a.packed>=U32
    extra=extra64([v for flag,v in ((large_raw,a.size),(large_packed,a.packed)) if flag])
    version=45 if extra else 20
    return (struct.pack('<I5H3I2H',0x04034b50,version,0x800,8,0,DOS_DATE,a.crc,
            U32 if large_packed else a.packed,U32 if large_raw else a.size,len(name),len(extra))
            +name+extra)


def central_record(name,a,offset):
    large_raw,large_packed,large_offset=a.size>=U32,a.packed>=U32,offset>=U32
    extra=extra64([v for flag,v in ((large_raw,a.size),(large_packed,a.packed),(large_offset,offset)) if flag])
    version=45 if extra else 20
    return (struct.pack('<I6H3I5H2I',0x02014b50,version,version,0x800,8,0,DOS_DATE,a.crc,
            U32 if large_packed else a.packed,U32 if large_raw else a.size,len(name),len(extra),0,0,0,0,
            U32 if large_offset else offset)+name+extra)


def radix_split(rows):
    # NUL terminates the path key, so a path that is a prefix of another
    # sorts first. Split at the first differing bit of the extreme paths.
    first,last=rows[0][0],rows[-1][0]
    i=0
    while i<len(first) and i<len(last) and first[i]==last[i]: i+=1
    a=first[i] if i<len(first) else 0
    b=last[i] if i<len(last) else 0
    mask=1<<((a^b).bit_length()-1)
    lo,hi=0,len(rows)
    while lo<hi:
        mid=(lo+hi)//2; name=rows[mid][0]
        if (name[i] if i<len(name) else 0)&mask: hi=mid
        else: lo=mid+1
    if not 0<lo<len(rows): raise RuntimeError('Invalid ZIP radix split')
    return lo


class LinkTree:
    def __init__(self,root):
        self.root=root/LINK_PROFILE
        self.stats=dict.fromkeys(('leaf_hits','leaf_builds','branch_hits','branch_builds',
            'artifact_payload_reads','artifact_payload_bytes','chunk_rebuilt_bytes','chunk_reused_bytes',
            'chunk_repairs','output_bytes'),0)

    def location(self,key,suffix):
        return self.root/key[:2]/(key+suffix)

    def has_root(self,key):
        # A cheap readiness check, not an exhaustive audit of every cached leaf.
        # Missing or damaged descendants are repaired when next used by copy_leaf.
        if not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{64}',key):
            return False
        branch=json_read(self.location(key,'.node.json'))
        if (isinstance(branch,list) and len(branch)==8 and
                branch[:2]==[LINK_PROFILE,'branch'] and link_key(branch)==key):
            return True
        leaf=json_read(self.location(key,'.leaf.json'))
        try:
            return (isinstance(leaf,dict) and leaf.get('key')==key and
                    isinstance(leaf.get('sha256'),str) and
                    self.location(key,'.local').stat().st_size==leaf.get('size'))
        except OSError:
            return False

    def prepare(self,rows):
        if len(rows)<=LINK_LEAF_FILES:
            key=link_key([LINK_PROFILE,'leaf',[(name.hex(),a.source.hex(),a.compressed.hex(),a.crc,a.size,a.packed)
                       for name,a in rows]])
            size=sum(len(local_record(name,a))+a.packed for name,a in rows)
            return LinkNode(key,size,len(rows),rows=tuple(rows))
        split=radix_split(rows)
        left=self.prepare(rows[:split]); right=self.prepare(rows[split:])
        value=[LINK_PROFILE,'branch',left.key,left.size,left.count,right.key,right.size,right.count]
        key=link_key(value); target=self.location(key,'.node.json')
        if json_read(target)==value: self.stats['branch_hits']+=1
        else:
            json_write(target,value); self.stats['branch_builds']+=1
        return LinkNode(key,left.size+right.size,left.count+right.count,left,right)

    def leaves(self,node):
        if node.left is None: yield node
        else:
            yield from self.leaves(node.left)
            yield from self.leaves(node.right)

    def rebuild(self,node,chunk,meta):
        chunk.parent.mkdir(parents=True,exist_ok=True)
        tmp=temp_path(chunk.parent)
        h=hashlib.sha256()
        try:
            with tmp.open('wb') as out:
                for name,a in node.rows:
                    header=local_record(name,a); out.write(header); h.update(header)
                    payload=hashlib.sha256(); count=0
                    self.stats['artifact_payload_reads']+=1
                    with a.path.open('rb') as f:
                        f.seek(HEADER.size)
                        while data:=f.read(CHUNK):
                            out.write(data); h.update(data); payload.update(data); count+=len(data)
                    self.stats['artifact_payload_bytes']+=count
                    if count!=a.packed or payload.digest()!=a.compressed:
                        raise RuntimeError(f'Cache changed while linking: {a.path}')
                if out.tell()!=node.size: raise RuntimeError('ZIP chunk size mismatch')
            os.replace(tmp,chunk)
            record={'key':node.key,'size':node.size,'sha256':h.hexdigest()}
            json_write(meta,record)
            self.stats['leaf_builds']+=1; self.stats['chunk_rebuilt_bytes']+=node.size
            return record
        finally: tmp.unlink(missing_ok=True)

    def copy_leaf(self,node,out):
        chunk=self.location(node.key,'.local'); meta=self.location(node.key,'.leaf.json')
        record=json_read(meta)
        try:
            valid=(isinstance(record,dict) and record.get('key')==node.key and record.get('size')==node.size
                   and isinstance(record.get('sha256'),str) and len(record['sha256'])==64
                   and chunk.stat().st_size==node.size)
        except OSError: valid=False
        reused=valid
        if not valid:
            if chunk.exists() or meta.exists(): self.stats['chunk_repairs']+=1
            record=self.rebuild(node,chunk,meta)
        offset=out.tell()
        # Verify bytes in the same pass used to assemble the output. A damaged
        # cached chunk is replaced, not published; unrelated leaves stay intact.
        for attempt in range(2):
            h=hashlib.sha256(); count=0
            try:
                with chunk.open('rb') as f:
                    while data:=f.read(CHUNK):
                        out.write(data); h.update(data); count+=len(data)
                good=count==node.size and h.hexdigest()==record['sha256']
            except OSError:
                # Do not hide errors writing the output (disk full, etc.).
                raise
            if good:
                if reused:
                    self.stats['leaf_hits']+=1; self.stats['chunk_reused_bytes']+=count
                return
            if attempt: raise RuntimeError(f'ZIP chunk changed during linking: {chunk}')
            out.seek(offset); out.truncate()
            self.stats['chunk_repairs']+=1; reused=False
            record=self.rebuild(node,chunk,meta)


def link_zip(path, project, entries, verify=False, advance=None, verify_advance=None, tree_cache=None):
    # All callers use the same lexical order as the original linker. The
    # tree layout never depends on content size or filesystem timestamps.
    if tree_cache is None:
        with tempfile.TemporaryDirectory(prefix='iex-link-') as td:
            return link_zip(path,project,entries,verify,advance,verify_advance,Path(td))
    tree=LinkTree(tree_cache)
    rows=[]
    for rel,a in sorted(entries.items()):
        name=(project+'/'+rel).encode('utf-8')
        if len(name)>U16 or b'\0' in name: raise RuntimeError(f'Invalid ZIP path: {rel}')
        rows.append((name,a))
    root=tree.prepare(rows)
    with path.open('wb') as out:
        for leaf in tree.leaves(root):
            tree.copy_leaf(leaf,out)
            if advance is not None: advance(leaf.count)
        start=out.tell()
        if start!=root.size: raise RuntimeError('ZIP tree size mismatch')
        # Central records contain absolute offsets and must be rebased if an
        # earlier leaf changes length. No compressed data is touched here.
        offset=0
        for name,a in rows:
            out.write(central_record(name,a,offset))
            offset+=len(local_record(name,a))+a.packed
        size=out.tell()-start; n=root.count
        if n>=U16 or start>=U32 or size>=U32:
            pos=out.tell()
            out.write(struct.pack('<IQ2H2I4Q',0x06064b50,44,45,45,0,0,n,n,size,start))
            out.write(struct.pack('<IIQI',0x07064b50,0,pos,1))
        out.write(struct.pack('<I4H2IH',0x06054b50,0,0,min(n,U16),min(n,U16),min(size,U32),min(start,U32),0))
        tree.stats['output_bytes']=out.tell()
    with zipfile.ZipFile(path) as z:
        expected=[(name.decode('utf-8'),a.crc,a.size,a.packed) for name,a in rows]
        actual=[(i.filename,i.CRC,i.file_size,i.compress_size) for i in z.infolist()]
        if expected!=actual: raise RuntimeError('ZIP central directory mismatch')
        if verify: verify_zip(z,verify_advance)
    return dict(tree.stats,root=root.key)

def verify_zip(z, advance=None):
    # Reading each entry to EOF performs zipfile's CRC check, without hiding
    # the entire operation inside testzip(). Keep memory bounded.
    for info in z.infolist():
        try:
            with z.open(info) as f:
                while f.read(CHUNK): pass
        except zipfile.BadZipFile as exc:
            raise RuntimeError(f'ZIP CRC verification failed: {info.filename}') from exc
        if advance is not None: advance()

@contextlib.contextmanager
def lock(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root/'export.lock').open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0: f.write(b'0'); f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try: yield
        finally:
            f.seek(0)
            if os.name=='nt': msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else: fcntl.flock(f,fcntl.LOCK_UN)

def json_write(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=temp_path(path.parent)
    try:
        tmp.write_text(json.dumps(value,sort_keys=True,indent=2),encoding='utf-8')
        os.replace(tmp,path)
    finally: tmp.unlink(missing_ok=True)

def json_read(path):
    try: return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError): return {}

VERBOSE = False

def log(message): print(message,flush=True)

def debug(message):
    if VERBOSE: log(message)


def entry_manifest(project, entries):
    return hashlib.sha256(json.dumps([PROFILE,project,sorted(entries.items())],
                                    ensure_ascii=True,separators=(',',':')).encode()).hexdigest()


def previous_entries(state, old, archive, project, current, manifest):
    """Use the last published content manifest, never a retry's source cache.

    A legacy manifest with identical content needs no ZIP read. If it differs,
    recover its exact hashes once from the last published archive. If recovery
    is impossible, report an unknown baseline rather than invent a count.
    """
    if state.get('manifest') == manifest: return current
    recorded = state.get('entries')
    if isinstance(recorded,dict) and entry_manifest(project,recorded)==state.get('manifest'):
        return recorded
    if not state: return {}
    if old.parent != archive or not old.is_file(): return None
    try:
        prefix=project+'/'
        with zipfile.ZipFile(old) as z:
            result={}
            for info in z.infolist():
                if info.is_dir(): continue
                if not info.filename.startswith(prefix): return None
                with z.open(info) as f: result[info.filename[len(prefix):]]=hash_stream(f).hex()
        if entry_manifest(project,result)==state.get('manifest'): return result
    except (OSError,RuntimeError,ValueError,zipfile.BadZipFile,NotImplementedError): pass
    return None


def changed_count(previous, current):
    if previous is None: return None
    return sum(previous.get(p)!=current.get(p) for p in previous.keys()|current.keys())


def summarize(result):
    for component, stats in result['components'].items():
        n=stats['changed_files']
        count='change count unavailable' if n is None else f'{n} file{"" if n==1 else "s"} changed'
        suffix=f" -> {Path(result['archives'][component]).name}" if stats['linked'] else ''
        log(f'{component}: {count}{suffix}')

class ExportProgress:
    """Flush bounded, work-driven progress; no timer-generated dots."""
    def __init__(self, component):
        self.active = True
        print(f'EXPORT {component}'+(' [scan]' if VERBOSE else ' '), end='', flush=True)

    def phase(self, label, total, dots):
        if VERBOSE: print(f' [{label}] ', end='', flush=True)
        done = emitted = 0
        total = max(1, total)
        def advance(amount=1):
            nonlocal done, emitted
            done += amount
            target = min(dots, done * dots // total)
            if target > emitted:
                print('.' * (target-emitted), end='', flush=True)
                emitted = target
        return advance

    def close(self):
        if self.active:
            print(flush=True)
            self.active = False


def build(root, archive, cache_root, project, components, force=False, verify=False, rehash=False, discovery=None):
    start=time.perf_counter()
    cache=Cache(cache_root)
    dirs=discovery.dirs if discovery else DirectoryIndex(root,cache_root)
    if rehash and not discovery: dirs.invalidate()
    initial_stats=dict(dirs.stats)
    retries=0
    while True:
        try:
            if discovery:
                discovery.sync()
                components=tuple(c for c in discovery.components if c in discovery.dirty)
                if not components: return None
            result=build_attempt(root,archive,cache_root,project,components,force,verify,rehash,cache,dirs,discovery)
            if discovery: discovery.dirty.difference_update(components)
            dirs.save()
            result.update(elapsed_seconds=round(time.perf_counter()-start,3), build_retries=retries)
            result['discovery']={k:v-initial_stats[k] for k,v in dirs.stats.items()}
            if discovery: result['recovery_scans']=discovery.recovery_scans
            summarize(result)
            if VERBOSE: log('IEX01 '+json.dumps(result,sort_keys=True))
            return result
        except SourceChanged as exc:
            retries += 1
            debug(f'EXPORT RETRY {retries}: {exc}; retaining completed compression artifacts and fingerprints')
            if discovery:
                # Recover even if a write notification is delayed or coalesced.
                # A retry after final notification reconciliation can reuse its updated snapshot.
                previous=dict(discovery.snapshots)
                discovery.sync()
                if previous==discovery.snapshots and not getattr(exc,'notifications_reconciled',False):
                    discovery.reconcile(True)
            else:
                dirs.invalidate()
            time.sleep(min(2.0, 0.25 * retries))


def build_attempt(root, archive, cache_root, project, components, force, verify, rehash, cache, dirs, discovery=None):
    archive.mkdir(parents=True,exist_ok=True)
    state_key=hashlib.sha256(json.dumps([str(root),str(archive),project]).encode()).hexdigest()
    source_key=hashlib.sha256(json.dumps([str(root),PROFILE]).encode()).hexdigest()
    index_path=cache_root/'source-index'/ (source_key+'.json')
    index=json_read(index_path)
    if not isinstance(index,dict) or index.get('version')!=1 or not isinstance(index.get('files'),dict):
        index={'version':1,'files':{}}
    old_records=index['files']; new_records=dict(old_records)
    pending=[]; outputs={}; counts={}; snapshots={}; artifacts_by_path={}; state_updates={}; entry_maps={}
    stamp=time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]
    progress = None
    try:
        for component in components:
            progress = ExportProgress(component)
            before=cache.calls; before_hits=cache.hits; before_reads=cache.source_reads; before_meta=cache.metadata_hits
            snapshot=discovery.snapshot(component) if discovery else scan(root,component,dirs); snapshots[component]=snapshot
            entries={}
            file_step = progress.phase('files', len(snapshot), 35)
            for rel,sig in snapshot.items():
                if rel in artifacts_by_path:
                    old_sig,a=artifacts_by_path[rel]
                    if sig!=old_sig: raise SourceChanged(f'Shared source changed: {rel}')
                    cache.hits += 1
                else:
                    # Retry an edited file in place. A deletion or repeated churn
                    # requires a fresh membership scan, not an old entry in the ZIP.
                    for attempt in range(4):
                        try:
                            record=new_records.get(rel,{})
                            a=None if rehash else cache.from_index(sig,record)
                            if a is None:
                                a=cache.get(root/rel,sig)
                                new_records[rel]=cache.index_record(sig,a)
                            break
                        except SourceChanged:
                            if attempt==3: raise
                            if VERBOSE: print(f' [redo {rel}] ', end='', flush=True)
                            time.sleep(0.05 * (attempt+1))
                            parent=root
                            for part in rel.split('/')[:-1]:
                                parent=parent/part
                                try: ps=parent.lstat()
                                except (FileNotFoundError, NotADirectoryError) as exc:
                                    raise SourceChanged(f'Source parent changed: {parent}') from exc
                                if stat.S_ISLNK(ps.st_mode) or getattr(ps,'st_file_attributes',0)&0x400:
                                    raise RuntimeError(f'Eligible source parent is a link: {parent}')
                            sig=source_signature(root/rel)
                            snapshot[rel]=sig
                            if discovery: discovery.mailbox.push(((rel,3),))
                    artifacts_by_path[rel]=(sig,a)
                entries[rel]=a
                file_step()
            current={p:a.source.hex() for p,a in entries.items()}
            entry_maps[component]=current
            manifest=entry_manifest(project,current)
            state_path=cache_root/'manifests'/state_key/(component+'.json')
            state=json_read(state_path)
            if not isinstance(state,dict): state={}
            old=archive/str(state.get('archive',''))
            nchanged=changed_count(previous_entries(state,old,archive,project,current,manifest),current)
            valid=False
            remaining = 35
            if not force and old.parent==archive and old.is_file() and state.get('manifest')==manifest:
                # A current ZIP alone is insufficient after a linker upgrade or
                # loss of the tree cache. Automatically prepare the current tree.
                tree_ready=(state.get('link_profile')==LINK_PROFILE and
                            LinkTree(cache_root/'link-tree').has_root(state.get('link_root')))
                if not tree_ready:
                    if VERBOSE: print(' [initialize link cache] ',end='',flush=True)
                name_ready = current_archive_name(old.name, project, component)
                if not name_ready:
                    if VERBOSE: print(' [migrate archive name] ',end='',flush=True)
                if tree_ready and name_ready:
                    budget = 15 if verify else 35
                    hash_step = progress.phase('archive hash', old.stat().st_size, budget)
                    valid=hash_file(old, hash_step).hex()==state.get('archive_sha256')
                    remaining -= budget
            calls=cache.calls-before
            if valid and not force:
                outputs[component]=old
                if verify:
                    with zipfile.ZipFile(old) as z:
                        verify_zip(z, progress.phase('verify CRC', len(z.infolist()), remaining))
                progress.close()
                counts[component]={'files':len(entries),'compressions':calls,'hits':cache.hits-before_hits,'source_reads':cache.source_reads-before_reads,'metadata_hits':cache.metadata_hits-before_meta,'linked':False,'link_tree':None,'changed_files':nchanged}
                if state.get('entries')!=current: state_updates[state_path]=dict(state,entries=current)
                debug(f'EXPORT {component}: UP TO DATE files={len(entries)} compressions={calls} hits={cache.hits-before_hits} source_reads={cache.source_reads-before_reads} metadata_hits={cache.metadata_hits-before_meta}')
                continue
            base=archive_prefix(project,component)
            target=archive/(base+'-'+stamp+'.zip'); tmp=temp_path(archive)
            pending.append((tmp,target,state_path,manifest,component))
            verify_budget = min(15, remaining // 2) if verify else 0
            link_step = progress.phase('link', len(entries), remaining-verify_budget)
            # Announce verification only after linking actually completes.
            link_stats=link_zip(tmp,project,entries,False,advance=link_step,tree_cache=cache_root/'link-tree')
            if verify:
                with zipfile.ZipFile(tmp) as z:
                    verify_zip(z, progress.phase('verify CRC', len(z.infolist()), verify_budget))
            progress.close()
            counts[component]={'files':len(entries),'compressions':calls,'hits':cache.hits-before_hits,'source_reads':cache.source_reads-before_reads,'metadata_hits':cache.metadata_hits-before_meta,'linked':True,'link_tree':link_stats,'changed_files':nchanged}
            if VERBOSE: log(f'EXPORT {component}: TREE '+json.dumps(link_stats,sort_keys=True))
            debug(f'EXPORT {component}: LINK files={len(entries)} compressions={calls} hits={cache.hits-before_hits} source_reads={cache.source_reads-before_reads} metadata_hits={cache.metadata_hits-before_meta}')
        digests={tmp:hash_file(tmp).hex() for tmp,*_ in pending}
        # Check membership and source metadata before publishing any archive.
        debug('EXPORT checking source stability before publication')
        if discovery:
            discovery.sync()
            for component,snapshot in snapshots.items():
                if discovery.snapshots[component]!=snapshot:
                    exc=SourceChanged(f'Source changed during build: {component}; retry')
                    exc.notifications_reconciled=True
                    raise exc
            # Include other dirty components if notifications arrived while linking.
            # Shared sources must be assembled from a consistent set of manifests.
            if discovery.dirty.difference(components):
                exc=SourceChanged('Additional components changed during build; retry')
                exc.notifications_reconciled=True
                raise exc
        else:
            for component, snapshot in snapshots.items():
                if scan(root,component,dirs)!=snapshot: raise SourceChanged(f'Source changed during build: {component}; retry')
        for tmp,target,state_path,manifest,component in pending:
            digest=digests[tmp]
            os.replace(tmp,target)
            json_write(state_path,{'manifest':manifest,'archive':target.name,'archive_sha256':digest,
                                   'link_profile':LINK_PROFILE,'link_root':counts[component]['link_tree']['root'],
                                   'entries':entry_maps[component]})
            outputs[component]=target
            debug(f'created {target}')
        for state_path,state in state_updates.items(): json_write(state_path,state)
        if new_records != old_records:
            json_write(index_path,{'version':1,'files':new_records})
        result={'components':counts,'compressor_calls':cache.calls,'compression_hits':cache.hits,
                'compressed_input_bytes':cache.raw_bytes,'cache_repairs':cache.repairs,
                'source_reads':cache.source_reads,'metadata_hits':cache.metadata_hits,
                'archives':{k:str(v) for k,v in outputs.items()}}
        return result
    except SourceChanged:
        # Successfully built content-addressed objects are safe to keep even if
        # the entire export attempt is invalidated. Records remain keyed by the
        # precise observed source signature; a new scan cannot reuse stale ones.
        if new_records != old_records:
            json_write(index_path,{'version':1,'files':new_records})
        raise
    finally:
        if progress is not None: progress.close()
        for tmp,*_ in pending: tmp.unlink(missing_ok=True)

def smoke_source_metadata(base):
    from types import SimpleNamespace
    from unittest.mock import patch

    path = base/'metadata-probe.py'
    path.write_bytes(b'unchanged source')
    expected = signature(path.lstat())
    real_fstat = os.fstat
    probe_cache = Cache(base/'metadata-cache')
    calls = 0

    def differing_fstat(fd):
        # Simulate a Windows descriptor returning different metadata than the
        # directory/path API, without changing the contents or the file size.
        s = real_fstat(fd)
        return SimpleNamespace(st_size=s.st_size, st_mtime_ns=s.st_mtime_ns,
            st_ctime_ns=s.st_ctime_ns, st_ino=0, st_dev=0,
            st_mode=s.st_mode ^ stat.S_IXUSR)

    with patch.dict(globals(), {'WINDOWS': True}), patch.object(os, 'fstat', differing_fstat):
        a = probe_cache.get(path, expected)
        assert a.source == hashlib.sha256(path.read_bytes()).digest()
        assert probe_cache.calls == 1
        assert probe_cache.get(path, expected) == a
        assert probe_cache.calls == 1
    log('SMOKE Windows path/handle metadata mismatch PASS')

    def changing_fstat(fd):
        nonlocal calls
        calls += 1
        s = differing_fstat(fd)
        if calls > 1: s.st_mtime_ns += 1
        return s

    with patch.dict(globals(), {'WINDOWS': True}), patch.object(os, 'fstat', changing_fstat):
        try: probe_cache.get(path, expected)
        except RuntimeError as exc: assert 'handle metadata' in str(exc), str(exc)
        else: raise AssertionError('Changed open handle was accepted')
    assert probe_cache.calls == 1
    log('SMOKE changed handle rejected PASS')

    # Force a same-size source edit with a different modification time.
    path.write_bytes(b'modified! source')
    assert path.stat().st_size == expected[0]
    os.utime(path, ns=(path.stat().st_atime_ns, expected[1]+4_000_000_000))
    try: probe_cache.get(path, expected)
    except RuntimeError as exc: assert 'path metadata' in str(exc), str(exc)
    else: raise AssertionError('Changed path was accepted')
    assert probe_cache.calls == 1
    log('SMOKE changed path rejected PASS')


def smoke_progress():
    from unittest.mock import patch
    from io import StringIO
    from contextlib import redirect_stdout
    stream = StringIO()
    with redirect_stdout(stream), patch('builtins.print', wraps=print) as printer:
        progress = ExportProgress('probe')
        files = progress.phase('files', 4931, 35)
        for _ in range(4931): files()
        verify = progress.phase('verify CRC', 3, 35)
        for _ in range(3): verify()
        progress.close()
        assert all(c.kwargs.get('flush') is True for c in printer.call_args_list)
    assert stream.getvalue().count('.') == 70, stream.getvalue()
    log('SMOKE progress budget and flush PASS')


def smoke_link_tree():
    with tempfile.TemporaryDirectory(prefix='iex-tree-smoke-') as td:
        base=Path(td); source=base/'source'; source.mkdir(); cache=Cache(base/'cache')
        entries={}
        def put(rel,data):
            p=source/rel; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(data)
            entries[rel]=cache.get(p,source_signature(p))
        for i in range(512): put(f'main_computer/f{i:04d}.py',f'initial {i}'.encode())
        tree_cache=base/'tree'; output=base/'output.zip'
        def run():
            stats=link_zip(output,'project',entries,True,tree_cache=tree_cache)
            with zipfile.ZipFile(output) as z:
                assert set(z.namelist())=={'project/'+p for p in entries}
                assert all(z.read('project/'+p)==(source/p).read_bytes() for p in entries)
            return stats
        cold=run(); assert cold['leaf_builds']>1 and cold['artifact_payload_reads']==512,cold
        assert LinkTree(tree_cache).has_root(cold['root'])
        warm=run(); assert warm['leaf_builds']==warm['branch_builds']==warm['artifact_payload_reads']==0,warm
        assert warm['leaf_hits']==cold['leaf_builds'] and warm['root']==cold['root'],warm
        log('SMOKE tree cold/warm reuse PASS')
        before={p:p.stat().st_mtime_ns for p in tree_cache.rglob('*.local')}
        put('main_computer/f0256.py',b'changed length '*1000)
        edit=run(); assert edit['leaf_builds']==1 and edit['leaf_hits']==warm['leaf_hits']-1,edit
        assert 0<edit['artifact_payload_reads']<=LINK_LEAF_FILES and edit['branch_builds']<cold['branch_builds'],edit
        assert all(p.stat().st_mtime_ns==v for p,v in before.items()),edit
        log('SMOKE one changed leaf, ancestor branches only, unchanged chunks not rewritten PASS')
        put('main_computer/f0256-extra.py',b'added in middle')
        added=run(); assert added['leaf_hits']>0 and added['leaf_builds']<cold['leaf_builds'],added
        del entries['main_computer/f0256-extra.py']
        deleted=run(); assert deleted['root']==edit['root'] and deleted['leaf_builds']==0,deleted
        log('SMOKE middle insertion/deletion preserves unrelated leaves PASS')
        fresh=base/'fresh.zip'; link_zip(fresh,'project',entries,True,tree_cache=base/'fresh-tree')
        assert hash_file(output)==hash_file(fresh)
        log('SMOKE length change rebases ZIP directory; clean/incremental byte equality PASS')
        tree=LinkTree(tree_cache); root=tree.prepare([( ('project/'+p).encode(),a) for p,a in sorted(entries.items())]); leaf=next(tree.leaves(root))
        chunk=tree.location(leaf.key,'.local')
        with chunk.open('r+b') as f:
            f.seek(-1,2); b=f.read(1); f.seek(-1,2); f.write(bytes([b[0]^255]))
        repaired=run(); assert repaired['chunk_repairs']==repaired['leaf_builds']==1,repaired
        assert repaired['leaf_hits']==warm['leaf_hits']-1 and hash_file(output)==hash_file(fresh),repaired
        log('SMOKE corrupt linked chunk repaired independently PASS')
        # Simulate ZIP64 boundary with a small artificial offset; inspect the
        # ZIP64 central extra and ensure local records remain offset-independent.
        name=b'project/a'; a=next(iter(entries.values()))
        record=central_record(name,a,U32)
        assert struct.unpack_from('<I',record,42)[0]==U32 and record.endswith(extra64([U32]))
        assert struct.unpack_from('<H',local_record(name,a),4)[0]==20
        log('SMOKE ZIP64 offset-dependent central record and independent local record PASS')


def self_test():
    smoke_progress()
    smoke_follow_grace()
    smoke_link_tree()
    with tempfile.TemporaryDirectory(prefix='iex01-smoke-') as td:
        base=Path(td); root=base/'repo'; archive=base/'archive'; cache=base/'cache'
        smoke_source_metadata(base)
        paths={
            'AGENTS.md':'shared guide', 'main_computer/a.py':'main alpha',
            'main_computer/b.py':'main beta', 'main_computer/empty.py':'',
            'main_computer/é.py':'unicode', 'game_projects/demo/game.json':'game',
            'nanojev/model.py':'nano', 'tools/python3_to_bend2/__main__.py':'compiler',
            'tests/fixtures/python3_to_bend2/sample.c':'fixture',
            'tests/test_python3_to_bend2_cli.py':'cli', 'deploy/py2bend/Dockerfile':'docker',
            'deploy/py2bend/smoke.sh':'smoke', 'deploy/py2bend/requirements-toolchain.txt':'deps',
            'deploy/seh/Dockerfile':'seh', 'deploy/seh/target.example.json':'target',
            'tools/__init__.py':'tools', 'pyproject.toml':'project', 'requirements.txt':'requirements',
            'conftest.py':'conftest', 'runtime/main-computer-runtime.json':'runtime',
            'runtime/websites/hub-site/src/a.js':'website',
            'main_computer/node_modules/bad.js':'excluded', 'main_computer/.env':'excluded',
            'runtime/reports/bad.json':'excluded', 'deploy/local-platform/generated/bad.yml':'excluded',
            'tools/nanojev_unlisted.py':'excluded', 'nanojev/tools/sc29_demo.py':'native game',
        }
        def put(p, data):
            target=root/p; target.parent.mkdir(parents=True,exist_ok=True); target.write_text(data,encoding='utf-8')
        for p,data in paths.items(): put(p,data)
        def run(force=False):
            with lock(cache): return build(root,archive,cache,'main_computer_test',COMPONENTS,force,True)
        def check(result, n, linked):
            assert result['compressor_calls']==n, result
            assert {c for c,v in result['components'].items() if v['linked']}==set(linked),result
            for component,name in result['archives'].items():
                with zipfile.ZipFile(name) as z:
                    expected={f'main_computer_test/{p}':(root/p).read_bytes() for p in scan(root,component)}
                    assert set(z.namelist())==set(expected),component
                    assert all(z.read(p)==data for p,data in expected.items()),component
        cold=run(); check(cold,len({(root/p).read_bytes() for c in COMPONENTS for p in scan(root,c)}),COMPONENTS)
        warm=run(); check(warm,0,()); assert warm['source_reads']==0, warm; log('SMOKE cold/warm zero source reads PASS')
        assert all(v['changed_files']==v['files'] for v in cold['components'].values()),cold
        assert all(v['changed_files']==0 for v in warm['components'].values()),warm
        # Simulate upgrade from the flat linker or IEX01G's unversioned
        # manifests. No force flag, source edit, or recompression is necessary.
        state_key=hashlib.sha256(json.dumps([str(root),str(archive),'main_computer_test']).encode()).hexdigest()
        state_dir=cache/'manifests'/state_key
        # The new names are external only. Legacy manifests migrate on a normal
        # run, retaining historical snapshots and all compression/tree artifacts.
        assert all(current_archive_name(Path(cold['archives'][c]).name, 'main_computer_test', c) for c in COMPONENTS)
        assert [archive_prefix('main_computer_test', c) for c in COMPONENTS] == ['main_computer','game_mc','nanojev_mc','bend_mc']
        assert archive_prefix('custom', 'game') == 'custom-game'
        legacy = {}
        for c in COMPONENTS:
            path=state_dir/(c+'.json'); record=json_read(path)
            old=Path(record['archive']); suffix=old.name[len(ARCHIVE_PREFIXES[c]):]
            legacy_name='main_computer_test'+('' if c=='main' else '-'+c)+suffix
            (archive/old).rename(archive/legacy_name)
            legacy[c]=archive/legacy_name
            record['archive']=legacy_name; json_write(path,record)
        renamed=run(); check(renamed,0,COMPONENTS)
        assert renamed['source_reads']==0
        for c in COMPONENTS:
            stats=renamed['components'][c]['link_tree']
            assert stats['leaf_builds']==stats['branch_builds']==stats['artifact_payload_reads']==0,stats
            assert current_archive_name(Path(renamed['archives'][c]).name,'main_computer_test',c)
            assert legacy[c].is_file() and hash_file(legacy[c])==hash_file(Path(renamed['archives'][c]))
        check(run(),0,()); log('SMOKE automatic archive naming migration, unchanged payload and tree reuse PASS')
        cold=renamed
        for c in COMPONENTS:
            path=state_dir/(c+'.json'); record=json_read(path)
            record.pop('link_profile'); record.pop('link_root'); json_write(path,record)
        shutil.rmtree(cache/'link-tree')
        migrated=run(); check(migrated,0,COMPONENTS)
        assert migrated['source_reads']==0 and all(x['link_tree']['leaf_builds']>0 for x in migrated['components'].values()),migrated
        assert all(hash_file(Path(migrated['archives'][c]))==hash_file(Path(cold['archives'][c])) for c in COMPONENTS)
        check(run(),0,()); log('SMOKE automatic legacy linker migration and warm skip PASS')
        # An obsolete profile must invalidate only its owning component.
        path=state_dir/'game.json'; record=json_read(path); record['link_profile']='obsolete'; json_write(path,record)
        upgrade=run(); check(upgrade,0,('game',)); assert upgrade['source_reads']==0
        check(run(),0,()); log('SMOKE automatic component linker profile upgrade PASS')
        # Simulate lost root cache while a valid archive and manifest survive.
        record=json_read(path); tree=LinkTree(cache/'link-tree')
        for suffix in ('.node.json','.leaf.json','.local'):
            tree.location(record['link_root'],suffix).unlink(missing_ok=True)
        recovered=run(); check(recovered,0,('game',)); assert recovered['source_reads']==0
        check(run(),0,()); log('SMOKE missing tree root automatically restored PASS')
        # Native follow startup shares this build path via its discovery index.
        record=json_read(path); record.pop('link_profile'); record.pop('link_root'); json_write(path,record)
        mailbox=ChangeQueue(COMPONENTS); discovery=Discovery(root,cache,COMPONENTS,mailbox)
        with lock(cache):
            follow_upgrade=build(root,archive,cache,'main_computer_test',COMPONENTS,False,False,False,discovery)
        check(follow_upgrade,0,('game',)); assert follow_upgrade['source_reads']==0 and not discovery.dirty
        log('SMOKE event-driven follow startup migrates automatically PASS')
        with lock(cache):
            checked=build(root,archive,cache,'main_computer_test',COMPONENTS,False,True,True)
        check(checked,0,()); assert checked['source_reads']>0,checked; log('SMOKE explicit source rehash PASS')
        # Simulate a legacy manifest on the first changed export. Exact count
        # must be recovered from the old ZIP, without rehashing source files.
        legacy_state=state_dir/'game.json'; record=json_read(legacy_state)
        record.pop('entries'); json_write(legacy_state,record)
        put('game_projects/demo/game.json','new game')
        import io
        captured=io.StringIO()
        with contextlib.redirect_stdout(captured): changed=run()
        check(changed,1,('game',)); assert changed['source_reads']==1,changed
        assert changed['components']['game']['changed_files']==1,changed
        assert all(v['changed_files']==0 for c,v in changed['components'].items() if c!='game'),changed
        assert 'game: 1 file changed -> game_mc-' in captured.getvalue(),captured.getvalue()
        if not VERBOSE:
            assert 'TREE {' not in captured.getvalue() and 'IEX01 {' not in captured.getvalue(),captured.getvalue()
            assert any(line.startswith('EXPORT game ') and line.count('.')==70 for line in captured.getvalue().splitlines()),captured.getvalue()
        log('SMOKE component isolation and quiet legacy change counting PASS')
        put('main_computer/a.py','new alpha'); put('main_computer/b.py','new beta'); r=run(); check(r,2,('main',)); assert r['components']['main']['changed_files']==2; log('SMOKE multiple edits PASS')
        os.utime(root/'main_computer/a.py',None); r=run(); check(r,0,()); assert r['components']['main']['changed_files']==0; log('SMOKE timestamp PASS')
        (root/'main_computer/a.py').rename(root/'main_computer/renamed.py'); r=run(); check(r,0,('main',)); assert r['components']['main']['changed_files']==2; log('SMOKE rename PASS')
        (root/'main_computer/b.py').unlink(); r=run(); check(r,0,('main',)); assert r['components']['main']['changed_files']==1; log('SMOKE deletion PASS')
        put('main_computer/copy.py','new alpha'); r=run(); check(r,0,('main',)); assert r['components']['main']['changed_files']==1; log('SMOKE identical content PASS')
        put('AGENTS.md','new guide'); check(run(),1,COMPONENTS); log('SMOKE shared dependency PASS')
        p=Cache(cache).locate(hashlib.sha256(b'new alpha').digest())
        with p.open('r+b') as f: f.seek(-1,2); b=f.read(1); f.seek(-1,2); f.write(bytes([b[0]^255]))
        repaired=run(True); check(repaired,1,COMPONENTS); assert repaired['cache_repairs']==1; log('SMOKE corrupt artifact repair PASS')
        broken=Path(repaired['archives']['game']); broken.write_bytes(b'broken'); check(run(),0,('game',)); log('SMOKE corrupt output repair PASS')
        final=run(True); check(final,0,COMPONENTS)
        with lock(base/'clean-cache'):
            clean=build(root,base/'clean-archive',base/'clean-cache','main_computer_test',COMPONENTS,False,True)
        for c in COMPONENTS:
            assert hash_file(Path(final['archives'][c]))==hash_file(Path(clean['archives'][c])),c
        log('SMOKE clean versus incremental byte equality PASS')
        # Deterministically inject edits at the precise scan/read/link boundaries.
        from unittest.mock import patch
        watched=root/'main_computer/renamed.py'
        real_get=Cache.get
        changed_once=False
        put('main_computer/renamed.py','before local race')
        def racing_get(self,path,expected):
            nonlocal changed_once
            if path==watched and not changed_once:
                changed_once=True
                path.write_bytes(b'after local race: new size')
            return real_get(self,path,expected)
        with patch.object(Cache,'get',racing_get):
            local=run()
        assert changed_once and local['build_retries']==0,local
        check(local,1,('main',)); assert local['source_reads']==2,local
        log('SMOKE concurrent source edit retried in place PASS')

        # A file deleted between discovery and opening must be removed from
        # the plan. A new file must appear, and successful artifacts survive.
        put('main_computer/aaa.py','completed before deletion')
        put('main_computer/zzz.py','will disappear')
        deleted=False
        def disappearing_get(self,path,expected):
            nonlocal deleted
            if path==root/'main_computer/zzz.py' and not deleted:
                deleted=True
                path.unlink()
                put('main_computer/new.py','new during scan')
            return real_get(self,path,expected)
        with patch.object(Cache,'get',disappearing_get):
            membership=run()
        assert deleted and membership['build_retries']==1,membership
        check(membership,2,('main',)); assert membership['source_reads']==3,membership
        log('SMOKE concurrent deletion/addition retains completed cache PASS')

        # Invalidate a candidate after linking; never publish it, even if its
        # CRC is valid. Only the subsequently edited source needs compression.
        put('main_computer/aaa.py','first late-race change')
        previous_zips=set(archive.glob('*.zip'))
        previous_main=Path(membership['archives']['main'])
        previous_hash=hash_file(previous_main)
        real_link=link_zip
        late=False
        def late_link(*args,**kwargs):
            nonlocal late
            result=real_link(*args,**kwargs)
            if not late:
                late=True
                put('main_computer/new.py','second late-race change')
                assert set(archive.glob('*.zip'))==previous_zips
                assert hash_file(previous_main)==previous_hash
            return result
        with patch.dict(globals(),{'link_zip':late_link}):
            late_result=run()
        assert late and late_result['build_retries']==1,late_result
        check(late_result,2,('main',)); assert late_result['source_reads']==2,late_result
        assert len(set(archive.glob('*.zip'))-previous_zips)==1
        assert hash_file(previous_main)==previous_hash
        assert not list(archive.glob('.iex-*.tmp'))
        log('SMOKE late edit retries without recompressing stable artifacts PASS')

        # Shared files must be consistent across all components, even if an
        # edit occurs after the main component has already been linked.
        put('AGENTS.md','first shared edit')
        shared=False
        def shared_link(*args,**kwargs):
            nonlocal shared
            result=real_link(*args,**kwargs)
            if not shared:
                shared=True
                put('AGENTS.md','second shared edit')
            return result
        with patch.dict(globals(),{'link_zip':shared_link}):
            shared_result=run()
        assert shared and shared_result['build_retries']==1,shared_result
        check(shared_result,2,COMPONENTS); assert shared_result['source_reads']==2,shared_result
        log('SMOKE shared file race preserves component consistency PASS')
        check(run(),0,())
        log('SMOKE warm build after retries PASS')
        smoke_discovery(root,archive,cache,put)
        if WINDOWS: smoke_native_watcher(root,put)
        else: log('SMOKE native Windows notifications SKIP (non-Windows host)')
    log('IEX01 SELF TEST PASS')

def smoke_discovery(root,archive,cache,put):
    from unittest.mock import patch
    # Seed a persisted membership cache, then restart with no directory enumeration.
    mailbox=ChangeQueue(COMPONENTS)
    d=Discovery(root,cache,COMPONENTS,mailbox); d.sync(); d.dirs.save()
    assert d.dirs.stats['directories_enumerated']==0,d.dirs.stats
    log('SMOKE persisted directory membership: zero warm enumerations PASS')
    def run():
        with lock(cache): return build(root,archive,cache,'main_computer_test',COMPONENTS,False,True,False,d)
    def delta(before): return {k:v-before[k] for k,v in d.dirs.stats.items()}
    def notify(*events): mailbox.push(events)
    def linked(r): return tuple(c for c,x in r['components'].items() if x['linked'])
    run(); before=dict(d.dirs.stats)
    assert not mailbox.wait(.01); assert run() is None and delta(before)==dict.fromkeys(before,0)
    log('SMOKE idle event-driven exporter: zero discovery operations PASS')
    before=dict(d.dirs.stats)
    put('main_computer/renamed.py','event-driven single-file modification')
    notify(('main_computer/renamed.py',3)); r=run(); work=delta(before)
    assert linked(r)==('main',) and r['compressor_calls']==1 and r['source_reads']==1,r
    assert work['full_scans']==0 and work['directories_enumerated']==0 and work['file_metadata_reads']==1,work
    log('SMOKE single-file event: one source metadata read, no directory enumeration, one compression PASS')
    before=dict(d.dirs.stats)
    put('game_projects/demo/game.json','event-driven game change'); notify(('game_projects/demo/game.json',3)); r=run()
    assert linked(r)==('game',) and set(r['components'])=={'game'} and delta(before)['file_metadata_reads']==1,r
    log('SMOKE native-event component isolation PASS')
    before=dict(d.dirs.stats)
    put('main_computer/new_child.py','new child'); notify(('main_computer/new_child.py',1),('main_computer',3)); r=run()
    assert linked(r)==('main',) and 'main_computer/new_child.py' in d.snapshots['main'],r
    assert delta(before)['file_metadata_reads']==1 and delta(before)['full_scans']==0,delta(before)
    log('SMOKE directory membership event refreshes only changed children PASS')
    put('main_computer/fresh/sub/file.py','new subtree'); notify(('main_computer/fresh',1)); r=run()
    assert linked(r)==('main',) and 'main_computer/fresh/sub/file.py' in d.snapshots['main'],r
    (root/'main_computer/fresh').rename(root/'main_computer/moved')
    notify(('main_computer/fresh',4),('main_computer/moved',5)); r=run()
    assert linked(r)==('main',) and r['compressor_calls']==0,r
    assert 'main_computer/moved/sub/file.py' in d.snapshots['main'] and not any(p.startswith('main_computer/fresh/') for p in d.snapshots['main'])
    shutil.rmtree(root/'main_computer/moved'); notify(('main_computer/moved',2)); r=run()
    assert linked(r)==('main',) and not any(p.startswith('main_computer/moved/') for p in d.snapshots['main']),r
    log('SMOKE subtree addition, rename and deletion PASS')
    before=dict(d.dirs.stats)
    put('runtime/reports/noise.json','ignored'); notify(('runtime/reports/noise.json',1))
    assert not mailbox.wait(.01) and run() is None and delta(before)==dict.fromkeys(before,0)
    log('SMOKE excluded runtime noise does not wake exporter PASS')
    put('AGENTS.md','event-driven shared source'); notify(('AGENTS.md',3)); r=run()
    assert linked(r)==COMPONENTS and r['compressor_calls']==1,r
    log('SMOKE event-driven shared-file propagation PASS')
    # An event arriving during link invalidates the candidate and widens the dirty set.
    put('main_computer/renamed.py','before event race'); notify(('main_computer/renamed.py',3))
    real_link=link_zip; injected=False
    def raced_link(*a,**kw):
        nonlocal injected
        result=real_link(*a,**kw)
        if not injected:
            injected=True; put('AGENTS.md','during event race'); notify(('AGENTS.md',3))
        return result
    before=dict(d.dirs.stats)
    with patch.dict(globals(),{'link_zip':raced_link}): r=run()
    assert r['build_retries']==1 and linked(r)==COMPONENTS and r['compressor_calls']==2,r
    assert delta(before)['full_scans']==0 and not d.dirty,delta(before)
    log('SMOKE concurrent notification retries without full scan and expands dirty components PASS')
    # Overflow must discover changes with no corresponding individual event.
    put('nanojev/model.py','missed event'); mailbox.push(None); before=dict(d.dirs.stats); r=run()
    assert linked(r)==('nanojev',) and d.recovery_scans==1 and delta(before)['full_scans']==4,r
    for c in COMPONENTS: assert d.snapshots[c]==scan(root,c),c
    log('SMOKE notification overflow reconciliation matches fresh scan PASS')
    # Windows record parser checks malformed/truncated buffers and multi-record batches.
    def record(name,action,last=False):
        b=name.encode('utf-16-le'); n=12+len(b); padded=(n+3)&~3
        return struct.pack('<III',0 if last else padded,action,len(b))+b+b'\0'*(padded-n)
    data=record('main_computer\\a.py',4)+record('main_computer\\é.py',5,True)
    assert decode_notifications(data)==[('main_computer/a.py',4),('main_computer/é.py',5)]
    assert decode_notifications(b'') is None and decode_notifications(data[:-6]) is None
    log('SMOKE Windows notification record decoding and loss detection PASS')


def smoke_native_watcher(root,put):
    mailbox=ChangeQueue(('main',))
    name='main_computer/native_watcher_probe.py'; new='main_computer/native_watcher_renamed.py'
    put(name,'before watcher')
    with WindowsWatcher(root,mailbox):
        def expect(paths):
            seen=set(); deadline=time.monotonic()+15
            while not set(paths)<=seen and time.monotonic()<deadline:
                if mailbox.wait(.2):
                    events=mailbox.drain()
                    assert events is not None,'unexpected overflow during native test'
                    seen.update(events)
            assert set(paths)<=seen,(paths,seen)
        put(name,'native watcher edit, different size'); expect([name])
        (root/name).rename(root/new); expect([name,new])
        (root/new).unlink(); expect([new])
    log('SMOKE native Windows edit, rename, delete notifications PASS')


def inside(path, root):
    return path==root or root in path.parents

class WatcherUnavailable(RuntimeError): pass


def wait_follow_grace(mailbox,calm):
    # Announce the grace period before waiting, not after discovery or locking.
    log(f'FOLLOW change detected; {calm}-second grace period (waiting for quiet)')
    # Coalesce a patch's burst of notifications, bounded by 4*calm.
    deadline=time.monotonic()+4*calm
    with mailbox.cv:
        while not mailbox.failure and time.monotonic()<deadline:
            left=min(calm,max(0,deadline-time.monotonic()))
            if not mailbox.cv.wait(left): break
    if mailbox.failure: raise WatcherUnavailable(str(mailbox.failure))
    debug('FOLLOW grace period ended; processing queued changes')


def smoke_follow_grace():
    import io
    from unittest.mock import patch
    mailbox=ChangeQueue(('main',))
    mailbox.push([('main_computer/a.py',3)])
    assert mailbox.wait(0)
    output=io.StringIO()
    waits=[]
    def wait(timeout):
        # The status must already be visible at the first quiet-period wait.
        assert output.getvalue().splitlines()==[
            'FOLLOW change detected; 4-second grace period (waiting for quiet)']
        waits.append(timeout)
        return False
    with contextlib.redirect_stdout(output), patch.object(mailbox.cv,'wait',side_effect=wait):
        wait_follow_grace(mailbox,4)
    assert len(waits)==1 and 0<waits[0]<=4,waits
    assert output.getvalue().splitlines()[-1]==('FOLLOW grace period ended; processing queued changes' if VERBOSE else 'FOLLOW change detected; 4-second grace period (waiting for quiet)')
    assert mailbox.drain()=={'main_computer/a.py':3}
    log('SMOKE follow grace period announced before wait PASS')


def follow_native(root,archive,cache,project,components,calm,force,verify,rehash):
    mailbox=ChangeQueue(components)
    try:
        watcher=WindowsWatcher(root,mailbox)
        watcher.__enter__()
    except (OSError,RuntimeError) as exc:
        raise WatcherUnavailable(str(exc)) from exc
    try:
        discovery=Discovery(root,cache,components,mailbox)
        if rehash: discovery.dirs.invalidate()
        log('FOLLOW initial reconciliation')
        debug('FOLLOW Windows ReadDirectoryChangesW armed')
        initial=True; last_error=None
        while True:
            if mailbox.failure: raise WatcherUnavailable(str(mailbox.failure))
            if not initial and not discovery.dirty:
                # No periodic scans, metadata reads or compression while idle.
                if not mailbox.wait(0.5): continue
                if mailbox.failure: raise WatcherUnavailable(str(mailbox.failure))
                wait_follow_grace(mailbox,calm)
            before=dict(discovery.dirs.stats)
            try:
                with lock(cache):
                    discovery.sync()
                    result=build(root,archive,cache,project,components,force and initial,verify,rehash,discovery) if discovery.dirty else None
                    discovery.dirs.save()
                delta={k:v-before[k] for k,v in discovery.dirs.stats.items()}
                if VERBOSE: log('FOLLOW discovery '+json.dumps(delta,sort_keys=True))
                last_error=None
                if initial: log('FOLLOW waiting for filesystem changes; no idle scans; Ctrl+C to stop')
                initial=False
            except (OSError,RuntimeError) as exc:
                if mailbox.failure: raise WatcherUnavailable(str(mailbox.failure)) from exc
                if isinstance(exc,SourceChanged): debug(f'FOLLOW retry: {exc}')
                elif VERBOSE or str(exc)!=last_error:
                    log(f'FOLLOW retry: {exc}'); last_error=str(exc)
                mailbox.push(None)
                time.sleep(min(calm,2))
    finally:
        watcher.__exit__(None,None,None)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root','-SourceRoot',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--archive-root','-ArchiveRoot',type=Path)
    parser.add_argument('--cache-root',type=Path,default=Path.home()/'.main-computer-tools'/'export-cache'/'v1')
    parser.add_argument('--project-name','-ProjectName',default='main_computer_test')
    parser.add_argument('--follow','-Follow','-f',action='store_true')
    parser.add_argument('--follow-calm-seconds','-FollowCalmSeconds',type=int,default=4)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--game-only','-GameOnly',action='store_true')
    group.add_argument('--component',choices=COMPONENTS,action='append')
    parser.add_argument('--force-snapshot',action='store_true')
    parser.add_argument('--verify',action='store_true',help='Also decompress and check each ZIP entry CRC')
    parser.add_argument('--rehash',action='store_true',help='Bypass source metadata index; hash source files and check compressed cache payloads')
    parser.add_argument('--self-test',action='store_true')
    parser.add_argument('--verbose',action='store_true',help='Show detailed cache, discovery, retry and linker diagnostics')
    parser.add_argument('--installer-rehome','-InstallerReHome','-ForInstallerReHome',action='store_true')
    parser.add_argument('--installer-rehome-root','-InstallerReHomeRoot',type=Path)
    args=parser.parse_args()
    global VERBOSE
    VERBOSE=args.verbose
    if args.self_test: self_test(); return
    root=args.source_root.resolve(strict=True)
    if not root.is_dir(): parser.error('source root must be a directory')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',args.project_name) or args.project_name.endswith('.'):
        parser.error('project name must be a safe single directory name')
    if not 1<=args.follow_calm_seconds<=3600: parser.error('follow interval must be 1..3600 seconds')
    components=('game',) if args.game_only else tuple(dict.fromkeys(args.component or COMPONENTS))
    cache=args.cache_root.resolve()
    archive=(args.archive_root or root.parent/'archive').resolve()
    rehome=None
    if args.installer_rehome:
        if args.follow or components!=COMPONENTS: parser.error('installer rehome requires a one-shot four-component export')
        public=Path(os.environ['PUBLIC']) if os.environ.get('PUBLIC') else Path(tempfile.gettempdir())
        rehome=(args.installer_rehome_root or public/'mcrh').resolve()/uuid.uuid4().hex[:8]
        if inside(rehome,root): parser.error('installer rehome must be outside source root')
        if not args.archive_root: archive=rehome/'z'
    if inside(cache,root) or inside(archive,root): parser.error('archive and cache must be outside the source tree')
    if inside(cache,archive) or inside(archive,cache): parser.error('cache and archive roots must not overlap')
    def invoke(force):
        with lock(cache): return build(root,archive,cache,args.project_name,components,force,args.verify or bool(rehome),args.rehash or bool(rehome))
    if args.follow and WINDOWS:
        try:
            follow_native(root,archive,cache,args.project_name,components,args.follow_calm_seconds,args.force_snapshot,args.verify,args.rehash)
            return
        except WatcherUnavailable as exc:
            log(f'FOLLOW native notifications unavailable: {exc}; falling back to polling with full reconciliation')
            with lock(cache):
                dirs=DirectoryIndex(root,cache); dirs.invalidate(); dirs.save()
    result=invoke(args.force_snapshot or bool(rehome))
    if rehome:
        dest=rehome/'x'; dest.mkdir(parents=True,exist_ok=False)
        for c in COMPONENTS:
            with zipfile.ZipFile(result['archives'][c]) as z: z.extractall(dest)
        repo=dest/args.project_name
        for p in ('tools/bootstrap_main_computer.py','game_projects','nanojev',
                  'export-main-computer-test.ps1','export-main-computer-test.py',
                  'export-main-computer-test-deprecated.ps1'):
            if not (repo/p).exists(): raise RuntimeError(f'Installer rehome missing: {p}')
        log(f'installer rehome export ready: {repo}')
        # Last stdout line is the existing PowerShell installer handoff contract.
        log(str(repo))
    if args.follow:
        log(f'FOLLOW polling fallback every {args.follow_calm_seconds}s; Ctrl+C to stop')
        while True:
            time.sleep(args.follow_calm_seconds)
            try: invoke(False)
            except (OSError,RuntimeError) as exc: log(f'FOLLOW retry on next poll: {exc}')

if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: log('Stopped')
    except (OSError,RuntimeError,zipfile.BadZipFile) as exc:
        raise SystemExit(f'IEX01 FAILED: {exc}') from exc
