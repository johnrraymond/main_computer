"""One unattended installed Debug acceptance campaign using the RC04I3 Setup.exe runner."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
from datetime import datetime, timezone
from uuid import uuid4

from main_computer.bootstrap import data_recovery as R

REPO = Path(__file__).resolve().parents[1]
OWNERS = {'document-drafts', 'candidate-documents', 'workbooks', 'documents',
          'spreadsheets', 'runtime-config', 'navigation-receipts'}

NATIVE_CHECKS = set('platform critical-file-integrity installed-launcher installation-record install-migrations python-dependencies selected-container-runtime registered-installation authentication-file-acl trusted-https-and-proof anonymous-denied authentication-and-cookie authenticated-session canonical-worker-shell protected-backend-api disposable-session-revoked https-authenticated-operation direct-backend-denial'.split())

def now():
    return datetime.now(timezone.utc).isoformat()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Campaign:
    def __init__(self, setup, root, reports, backup_base, runtime='docker', fresh=False):
        self.setup, self.root = setup, root
        self.id = uuid4().hex
        self.folder = reports / self.id
        self.folder.mkdir(parents=True, exist_ok=False)
        self.report = self.folder / 'report.json'
        self.backup_dest = backup_base / ('debug-functional-' + self.id)
        self.runtime, self.fresh = runtime, fresh
        self.name = 'rc04-functional-' + self.id
        self.paths = {'documents': Path('documents') / (self.name + '.txt'),
                      'spreadsheets': Path('spreadsheets') / (self.name + '.csv')}
        self.canary = Path('runtime') / (self.name + '-not-user-data.py')
        self.record = {'schema': 'mc.debug-setup-functional.v1', 'status': 'RUNNING',
                       'mode': 'debug', 'scope': 'installed-debug-executable-paths',
                       'run_id': self.id, 'setup': str(setup), 'setup_sha256': R.sha(setup),
                       'root': str(root), 'backup_destination': str(self.backup_dest),
                       'started_at': now(), 'release_approval': False, 'financial_replay': False,
                       'stages': [], 'fixture_paths': [p.as_posix() for p in self.paths.values()],
                       'excluded_canary': self.canary.as_posix()}
        self.save()

    def save(self):
        R.atomic_json(self.report, self.record)

    def stage(self, name, fn):
        row = {'name': name, 'status': 'RUNNING', 'started_at': now()}
        self.record['stages'].append(row)
        self.save()
        print(f'MC DEBUG FUNCTIONAL BEGIN {name}', flush=True)
        try:
            row['result'] = fn()
            row['status'] = 'PASS'
            return row['result']
        except BaseException as exc:
            row.update(status='FAIL', error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            row['finished_at'] = now()
            self.save()
            print(f'MC DEBUG FUNCTIONAL {row["status"]} {name}', flush=True)

    def build(self):
        R.resolve_target('debug', self.root)
        return R.read_json(self.root / 'scripts/windows/post-install-manifest.json')['build_id']

    def invoke(self, operation, *, backup=None, fresh=False):
        require(R.sha(self.setup) == self.record['setup_sha256'], 'SETUP_EXECUTABLE_CHANGED')
        paths = REPO / 'runtime/reports/setup-path-verification'
        before = set(paths.glob('*.json'))
        args = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                str(REPO / 'scripts/windows/verify-main-computer-setup-path.ps1'),
                '-SetupExe', str(self.setup), '-Operation', operation, '-ContainerRuntime', self.runtime, '-Apply']
        if backup is not None:
            args += ['-BackupPath', str(backup)]
        if fresh:
            args += ['-AllowFreshInstall']
        # Inherit output; RC04I3 provides progress and heartbeats. No deadline.
        code = subprocess.run(args, cwd=REPO, check=False).returncode
        new = sorted(set(paths.glob('*.json')) - before)
        if len(new) == 1:
            path = new[0]
            evidence = R.read_json(path)
            self.record['stages'][-1]['path_report'] = str(path)
            if evidence.get('status') != 'PASS':
                self.record['stages'][-1]['failure_diagnostics'] = {k: evidence[k] for k in ('reason', 'recovery_failures', 'recovery_reports', 'native_report', 'native_failures') if k in evidence}
            self.save()
        else:
            raise RuntimeError(f'EXPECTED_ONE_NEW_SETUP_PATH_REPORT: count={len(new)} exit={code}')
        require(code == 0 and evidence.get('status') == 'PASS' and
                evidence.get('schema') == 'mc.setup-path-verification.v1' and
                evidence.get('operation') == operation.lower() and evidence.get('mode') == 'debug' and
                evidence.get('setup_sha256') == self.record['setup_sha256'] and
                evidence.get('financial_replay') is False and evidence.get('release_approval') is False,
                f'SETUP_PATH_FAILED: {path}')
        require(R.sha(self.setup) == self.record['setup_sha256'], 'SETUP_EXECUTABLE_CHANGED')
        require(evidence.get('after_build') == self.build(), 'ACTIVE_BUILD_MISMATCH')
        return evidence

    def contents(self, label):
        return {'documents': f'Main Computer Debug acceptance {self.id}\n{label}\n'.encode(),
                'spreadsheets': f'fixture,revision\n{self.id},{label}\n'.encode()}

    def write_fixture(self, path, data, *, previous=None):
        R.check_ancestry(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if previous is None:
            with path.open('xb') as stream:
                stream.write(data)
        else:
            self.assert_file(path, previous)
            path.write_bytes(data)

    @staticmethod
    def assert_file(path, data):
        R.check_ancestry(path)
        require(path.is_file() and path.stat().st_nlink == 1 and R.sha(path) == digest(data),
                f'FIXTURE_CONTENT_MISMATCH: {path}')

    def verify_fixtures(self, values):
        for owner, rel in self.paths.items():
            self.assert_file(self.root / rel, values[owner])
        return {owner: digest(data) for owner, data in values.items()}

    def create(self, values):
        R.resolve_target('debug', self.root)
        R.require_no_package_collision(self.root, OWNERS)
        for owner, rel in self.paths.items():
            self.write_fixture(self.root / rel, values[owner])
        self.write_fixture(self.root / self.canary, b'# unregistered backup exclusion fixture\n')
        return self.verify_fixtures(values)

    def backup(self, values):
        evidence = self.invoke('Backup', backup=self.backup_dest)
        backup = Path(evidence['verified_backup'])
        require(backup.parent == self.backup_dest, 'BACKUP_DESTINATION_MISMATCH')
        manifest = R.verify_backup(backup)
        require(manifest['schema'] == 'mc.install-data-backup.v2' and
                set(manifest['owners']) == OWNERS, 'BACKUP_SCOPE_MISMATCH')
        for owner, rel in self.paths.items():
            entry = manifest['owners'][owner]['files'].get(rel.name, {})
            require(entry.get('sha256') == digest(values[owner]), f'BACKUP_FIXTURE_MISSING: {owner}')
            self.assert_file(backup / 'data' / owner / rel.name, values[owner])
        require(not any(Path(name).name == self.canary.name
                        for owner in manifest['owners'].values() for name in owner['files']), 'BACKUP_INCLUDED_UNREGISTERED_CANARY')
        self.assert_file(self.root / self.canary, b'# unregistered backup exclusion fixture\n')
        self.record['verified_backup'] = str(backup)
        self.record['backup_owners'] = sorted(manifest['owners'])
        self.save()
        return str(backup)

    def change(self, old, new, *, delete_sheet=False):
        for owner, rel in self.paths.items():
            path = self.root / rel
            if delete_sheet and owner == 'spreadsheets':
                self.assert_file(path, old[owner]); path.unlink()
                require(not path.exists(), 'FIXTURE_DELETE_FAILED')
            else:
                self.write_fixture(path, new[owner], previous=old[owner])
        return self.change_evidence(new, delete_sheet)

    @staticmethod
    def change_evidence(values, delete_sheet=False):
        return {'spreadsheet_deleted': delete_sheet, 'document_sha256': digest(values['documents']),
                'spreadsheet_sha256': None if delete_sheet else digest(values['spreadsheets'])}

    @staticmethod
    def matches_change(record, values, delete_sheet=False):
        expected = Campaign.change_evidence(values, delete_sheet)
        legacy = {k:v for k,v in expected.items() if k != 'spreadsheet_sha256'}
        return record in (expected, legacy)

    def restore(self, backup, values, modified):
        evidence = self.invoke('Restore', backup=Path(backup))
        self.verify_fixtures(values)
        self.assert_file(self.root / self.canary, b'# unregistered backup exclusion fixture\n')
        # Restore keeps the displaced newer data, not merely the restored data.
        reports = [R.read_json(Path(p)) for p in evidence['recovery_reports']]
        applied = [r['result'] for r in reports if 'journal' in r['result']]
        require(len(applied) == 1, 'RESTORE_APPLY_REPORT_MISSING')
        prior = Path(applied[0]['prior'])
        self.assert_file(prior / 'documents' / self.paths['documents'].name, modified['documents'])
        return {'restored': self.verify_fixtures(values), 'displaced_data': str(prior)}

    def transition(self, operation, values, expected=None):
        evidence = self.invoke(operation)
        build = self.build()
        if expected is not None:
            require(build == expected, f'WRONG_{operation.upper()}_BUILD: {build}')
        return {'build': build, 'fixtures': self.verify_fixtures(values),
                'before_build': evidence['before_build']}

    def cleanup(self, values):
        self.verify_fixtures(values)
        self.assert_file(self.root / self.canary, b'# unregistered backup exclusion fixture\n')
        for rel in [*self.paths.values(), self.canary]:
            (self.root / rel).unlink()
        return {'removed_only_campaign_files': True}

    @classmethod
    def resume(cls, setup, root, reports, report, runtime='docker'):
        # Recover only a known committed restore or revert boundary. Never replay an
        # interrupted mutation or silently accept a different Setup binary.
        report = report.absolute()
        R.check_ancestry(report)
        rec = R.read_json(report)
        ident = rec.get('run_id', '')
        require(re.fullmatch('[0-9a-f]{32}', ident) and
                report == reports / ident / 'report.json', 'RESUME_REPORT_OUTSIDE_CAMPAIGN')
        require(rec.get('schema') == 'mc.debug-setup-functional.v1' and
                rec.get('scope') == 'installed-debug-executable-paths' and
                rec.get('status') == 'FAIL' and rec.get('mode') == 'debug' and
                rec.get('release_approval') is False and rec.get('financial_replay') is False and
                R.same_path(rec['root'], root) and R.same_path(rec['setup'], setup) and
                rec['setup_sha256'] == R.sha(setup), 'RESUME_CAMPAIGN_IDENTITY_MISMATCH')
        stages = rec['stages']
        names = [row['name'] for row in stages]
        prefix = ['install'] if names[:1] == ['install'] else []
        base = prefix + ['create-fixtures', 'backup', 'modify-and-delete', 'restore']
        allowed = (base, base + ['upgrade', 'edit-after-upgrade', 'revert'],
                   base + ['restore-verification', 'upgrade', 'edit-after-upgrade', 'revert'])
        require(names in allowed and stages[-1]['status'] == 'FAIL' and
                all(row['status'] == ('FAIL' if row['name'] == 'restore' and 'restore-verification' in names else 'PASS')
                    for row in stages[:-1]), 'RESUME_UNSUPPORTED_CHECKPOINT')
        self = cls.__new__(cls)
        self.setup, self.root, self.id = setup, root, ident
        self.folder, self.report, self.record = report.parent, report, rec
        self.backup_dest = Path(rec['backup_destination'])
        self.runtime, self.fresh = runtime, False
        self.name = 'rc04-functional-' + ident
        self.paths = {'documents': Path('documents') / (self.name + '.txt'),
                      'spreadsheets': Path('spreadsheets') / (self.name + '.csv')}
        self.canary = Path('runtime') / (self.name + '-not-user-data.py')
        require(rec['fixture_paths'] == [p.as_posix() for p in self.paths.values()] and
                rec['excluded_canary'] == self.canary.as_posix(), 'RESUME_FIXTURE_PATH_MISMATCH')
        return self

    @staticmethod
    def timestamp(value):
        # PowerShell timestamps may have seven fractional digits.
        return datetime.fromisoformat(value.replace('Z', '+00:00'))

    def path_evidence(self, row, op):
        path = Path(row['path_report'])
        R.check_ancestry(path)
        require(path.parent == REPO / 'runtime/reports/setup-path-verification', 'RESUME_PATH_REPORT_OUTSIDE_SCOPE')
        rec = R.read_json(path)
        require(rec.get('schema') == 'mc.setup-path-verification.v1' and rec.get('mode') == 'debug' and
                rec.get('operation') == op and rec.get('setup_sha256') == self.record['setup_sha256'] and
                R.same_path(rec['setup'], self.setup) and rec.get('financial_replay') is False and
                rec.get('release_approval') is False and path.stem == rec.get('run_id') and
                self.timestamp(row['started_at']) <= self.timestamp(rec['started_at']) <=
                self.timestamp(rec['finished_at']) <= self.timestamp(row['finished_at']), 'RESUME_PATH_REPORT_MISMATCH')
        return rec

    def verify_native(self, build):
        manifest = self.root / 'scripts/windows/post-install-manifest.json'
        R.check_ancestry(manifest)
        manifest_sha = R.sha(manifest)
        files = R.read_json(manifest)['files']
        for rel in ('scripts/windows/verify-main-computer-installation.ps1', 'scripts/windows/post-install-verify.py'):
            R.check_ancestry(self.root / rel)
            require(R.sha(self.root / rel) == files[rel], 'RESUME_INSTALLED_VERIFIER_HASH_MISMATCH')
        report = self.root / 'runtime/reports/post-install-verification' / ('setup-resume-' + uuid4().hex + '.json')
        R.check_ancestry(report)
        from main_computer.bootstrap.installed_verification import verify_installed
        try:
            verify_installed(self.root, 'debug', expected=manifest_sha, report=report)
        finally:
            if report.is_file():
                self.record['resume_native_report'] = str(report)
                self.save()
        code = 0
        require(report.is_file(), 'RESUME_NATIVE_REPORT_MISSING')
        result = R.read_json(report)
        require(code == 0 and result.get('schema') == 'mc.post-install-verification.v1' and
                result.get('status') == 'PASS' and result.get('mode') == 'debug' and
                result.get('build_id') == build and result.get('manifest_sha256') == manifest_sha and
                result.get('financial_replay') is False and result.get('release_approval') is False and
                set(result['checks']) == NATIVE_CHECKS and all(v.get('status') == 'PASS' for v in result['checks'].values()),
                'RESUME_NATIVE_VERIFICATION_FAILED')
        return str(report)

    def committed_restore(self, original, modified):
        rec = self.record
        rows = {row['name']: row for row in rec['stages']}
        a = self.build()
        expected_build = rows['install']['result']['after_build'] if 'install' in rows else rec['initial_build']
        require(a == expected_build,
                'RESUME_ACTIVE_BUILD_CHANGED')
        require(rows['create-fixtures']['result'] == {k: digest(v) for k,v in original.items()} and
                self.matches_change(rows['modify-and-delete']['result'], modified, True),
                'RESUME_FIXTURE_EVIDENCE_MISMATCH')
        b = self.path_evidence(rows['backup'], 'backup')
        f = self.path_evidence(rows['restore'], 'restore')
        backup = Path(rec['verified_backup'])
        require(b['status'] == 'PASS' and b.get('setup_exit_code') == 0 and b.get('before_build') == a and b.get('after_build') == a and
                R.same_path(b['verified_backup'], backup) and R.same_path(rows['backup']['result'], backup) and
                R.same_path(backup.parent, self.backup_dest) and f['status'] == 'FAIL' and f.get('setup_exit_code') == 1 and
                f.get('before_build') == a and R.same_path(f['backup_path'], backup), 'RESUME_BACKUP_OR_RESTORE_EVIDENCE_MISMATCH')
        manifest = R.verify_backup(backup)
        ident = R.identity(self.root)
        require(manifest['schema'] == R.SCHEMA and set(manifest['owners']) == OWNERS and manifest['identity'] == ident,
                'RESUME_BACKUP_SCOPE_MISMATCH')
        for owner, rel in self.paths.items():
            self.assert_file(backup / 'data' / owner / rel.name, original[owner])
        require(not any(Path(name).name == self.canary.name for entry in manifest['owners'].values() for name in entry['files']),
                'RESUME_BACKUP_INCLUDED_CANARY')
        archive = R.install_archive_root(self.root)
        R.check_ancestry(archive)
        for marker in (archive / 'upgrade.active', self.root / R.PENDING,
                       self.root / 'runtime/install-lifecycle/migration-pending.json'):
            R.check_ancestry(marker)
            require(not marker.exists(), 'RESUME_PENDING_LIFECYCLE_OPERATION')
        start, end = self.timestamp(f['started_at']), self.timestamp(f['finished_at'])
        # Old RC04I3A reports did not retain the failed command's journal path.
        # Recover it unambiguously from the existing production journal, not
        # from a fixture hash alone or from the newest arbitrary report.
        matches = []
        for path in archive.glob('data-recovery-*/journal.json'):
            R.check_ancestry(path)
            j = R.read_json(path)
            if j.get('action') != 'restore' or not j.get('started_at'):
                continue
            if start <= self.timestamp(j['started_at']) <= end:
                matches.append((path, j))
            elif self.timestamp(j['started_at']) > end:
                raise RuntimeError('RESUME_LATER_RESTORE_EXISTS')
        require(len(matches) == 1, 'RESUME_EXPECTED_ONE_RESTORE_JOURNAL')
        journal, j = matches[0]
        R.require_private_dir(journal.parent)
        require(j.get('schema') == R.JOURNAL and re.fullmatch('[0-9a-f]{32}', j.get('id','')) and
                journal.parent.name == 'data-recovery-' + j['id'] and j.get('identity') == ident and
                j.get('status') == 'RESTORE_COMMITTED' and j.get('startup_verified') is False and
                j.get('financial_replay') is False and j.get('portable') is False and
                R.same_path(j['backup'], backup) and set(j['selected']) == OWNERS and
                start <= self.timestamp(j['finished_at']) <= end, 'RESUME_RESTORE_NOT_COMMITTED')
        # Bind the failure to the actual installed verifier. A later passing
        # report alone is not sufficient to certify a failed mutation.
        require('verify-main-computer-installation.ps1' in j.get('startup_error',''), 'RESUME_NOT_VERIFIER_FAILURE')
        prior = journal.parent / 'previous'
        for owner, rel in self.paths.items():
            require(R.inventory(prior / owner) == j['before'][owner] and
                    R.inventory(self.root / owner) == j['after'][owner], 'RESUME_OWNER_INVENTORY_CHANGED')
        self.assert_file(prior / 'documents' / self.paths['documents'].name, modified['documents'])
        require(not (prior / 'spreadsheets' / self.paths['spreadsheets'].name).exists(), 'RESUME_DELETED_FIXTURE_PRESENT_IN_PRIOR')
        self.verify_fixtures(original)
        self.assert_file(self.root / self.canary, b'# unregistered backup exclusion fixture\n')
        native = self.verify_native(a)
        require(self.build() == a and R.sha(self.setup) == rec['setup_sha256'] and R.read_json(journal) == j,
                'RESUME_STATE_CHANGED_DURING_VERIFICATION')
        self.verify_fixtures(original)
        return {'restored':self.verify_fixtures(original), 'displaced_data':str(prior), 'journal':str(journal),
                'native_report':native, 'data_committed':True, 'startup_verified':True,
                'original_setup_exit_code':1, 'original_setup_status':'FAIL', 'build':a}

    def committed_revert(self, original, modified, latest):
        from main_computer.bootstrap import software_rollback as S, upgrade as U
        rec = self.record
        rows = {row['name']: row for row in rec['stages']}
        a = rows['install']['result']['after_build'] if 'install' in rows else rec['initial_build']
        b = rows['upgrade']['result']['build']
        require(self.build() == a and rec.get('distinct_builds_exercised') == (a != b),
                'RESUME_REVERT_ACTIVE_BUILD_MISMATCH')
        hashes = {k:digest(v) for k,v in original.items()}
        require(rows['create-fixtures']['result'] == hashes and
                self.matches_change(rows['modify-and-delete']['result'], modified, True) and
                self.matches_change(rows['edit-after-upgrade']['result'], latest) and
                rows['upgrade']['result']['fixtures'] == hashes and
                rows['upgrade']['result']['before_build'] == a, 'RESUME_FIXTURE_EVIDENCE_MISMATCH')
        upgrade = self.path_evidence(rows['upgrade'], 'upgrade')
        failed = self.path_evidence(rows['revert'], 'revert')
        bp = self.path_evidence(rows['backup'], 'backup')
        rp = self.path_evidence(rows['restore'], 'restore')
        backup = Path(rec['verified_backup'])
        require(bp['status'] == 'PASS' and bp.get('setup_exit_code') == 0 and
                bp.get('before_build') == bp.get('after_build') == a and
                R.same_path(bp['verified_backup'], backup) and R.same_path(rows['backup']['result'], backup) and
                R.same_path(backup.parent, self.backup_dest) and rp.get('before_build') == a and
                R.same_path(rp['backup_path'], backup), 'RESUME_BACKUP_OR_RESTORE_EVIDENCE_MISMATCH')
        if 'restore-verification' in rows:
            v = rows['restore-verification']['result']
            require(rp['status'] == 'FAIL' and rp.get('setup_exit_code') == 1 and
                    v['data_committed'] is True and v['startup_verified'] is True and v['build'] == a and
                    v['restored'] == hashes, 'RESUME_RESTORE_CHECKPOINT_MISMATCH')
        else:
            require(rp['status'] == 'PASS' and rp.get('setup_exit_code') == 0 and rp.get('after_build') == a and
                    rows['restore']['result']['restored'] == hashes, 'RESUME_RESTORE_CHECKPOINT_MISMATCH')
        manifest = R.verify_backup(backup)
        require(manifest['schema'] == R.SCHEMA and set(manifest['owners']) == OWNERS and
                manifest['identity'] == R.identity(self.root), 'RESUME_BACKUP_SCOPE_MISMATCH')
        for owner, rel in self.paths.items():
            self.assert_file(backup / 'data' / owner / rel.name, original[owner])
        require(not any(Path(name).name == self.canary.name for entry in manifest['owners'].values() for name in entry['files']),
                'RESUME_BACKUP_INCLUDED_CANARY')
        require(upgrade['status'] == 'PASS' and upgrade.get('setup_exit_code') == 0 and
                upgrade.get('before_build') == a and upgrade.get('after_build') == b and
                upgrade.get('upgrade_state_verified') is True and upgrade.get('migration_verified') is True and
                failed['status'] == 'FAIL' and failed.get('setup_exit_code') == 1 and failed.get('before_build') == b,
                'RESUME_UPGRADE_OR_REVERT_EVIDENCE_MISMATCH')
        source, u = U.journal_for_root(self.root, Path(upgrade['upgrade_journal']))
        require(u.get('status') == 'INSTALLED_AWAITING_VERIFICATION' and u.get('mode') == 'debug' and
                u.get('financial_replay') is False, 'RESUME_UPGRADE_JOURNAL_MISMATCH')
        previous = U.previous_tree(self.root, u)
        archive = R.install_archive_root(self.root)
        start, end = self.timestamp(failed['started_at']), self.timestamp(failed['finished_at'])
        def no_later_work():
            for marker in (archive / 'upgrade.active', self.root / R.PENDING,
                           self.root / 'runtime/install-lifecycle/migration-pending.json'):
                R.check_ancestry(marker)
                require(not marker.exists(), 'RESUME_PENDING_LIFECYCLE_OPERATION')
            for p in [*archive.glob('upgrade-*.json'), *archive.glob('data-recovery-*/journal.json'),
                      *archive.glob('software-rollback-*/journal.json')]:
                R.check_ancestry(p)
                require(datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) <= end,
                        'RESUME_LATER_LIFECYCLE_OPERATION_EXISTS')
        no_later_work()
        reports = []
        recovery_base = Path.home() / '.main-computer-tools/setup-recovery'
        for raw in failed['recovery_reports']:
            p = Path(raw)
            R.check_ancestry(p)
            require(p.is_relative_to(recovery_base) and p.name.startswith('rollback-') and p.suffix == '.json',
                    'RESUME_REVERT_REPORT_OUTSIDE_SCOPE')
            v = R.read_json(p)
            require(v.get('schema') == 'mc.install-recovery-command.v1' and v.get('action') == 'ROLLBACK' and
                    v.get('financial_replay') is False and start <= self.timestamp(v['started_at']) <=
                    self.timestamp(v['finished_at']) <= end, 'RESUME_REVERT_REPORT_MISMATCH')
            reports.append(v)
        previews = [v['result'] for v in reports if v['status'] == 'PASS' and v['result'].get('writes') is False]
        failures = [v for v in reports if v['status'] == 'FAIL']
        require(len(reports) == 2 and len(previews) == len(failures) == 1 and
                'verify-main-computer-installation.ps1' in failures[0].get('error',''),
                'RESUME_REVERT_NOT_VERIFIER_FAILURE')
        preview = previews[0]
        require(R.same_path(preview['root'], self.root) and R.same_path(preview['source_journal'], source) and
                R.same_path(preview['previous'], previous) and preview['current_build'] == b and preview['target_build'] == a,
                'RESUME_REVERT_PREVIEW_MISMATCH')
        # Failed startup journals do not have finished_at in RC04R2E.
        apply_start, apply_end = (self.timestamp(failures[0][k]) for k in ('started_at','finished_at'))
        matches = [p for p in archive.glob('software-rollback-*/journal.json')
                   if apply_start <= datetime.fromtimestamp(p.stat().st_mtime, timezone.utc) <= apply_end]
        require(len(matches) == 1, 'RESUME_EXPECTED_ONE_REVERT_JOURNAL')
        journal = matches[0]
        R.require_private_dir(journal.parent)
        j = R.read_json(journal)
        require(j.get('schema') == S.SCHEMA and re.fullmatch('[0-9a-f]{32}', j.get('id','')) and
                journal.parent.name == 'software-rollback-' + j['id'] and R.same_path(j['root'], self.root) and
                R.same_path(j['source_journal'], source) and j.get('status') == 'COMMITTED' and
                j.get('startup_verified') is False and j.get('financial_replay') is False and
                'verify-main-computer-installation.ps1' in j.get('startup_error','') and
                j['current_build'] == b and j['target_build'] == a and j.get('deferred_user_files') == [],
                'RESUME_REVERT_NOT_COMMITTED')
        displaced = journal.parent / 'displaced'
        def verify_selected():
            require(S.record_at(self.root, self.root) == j['target'] and
                    S.record_at(displaced, self.root) == j['current'] and
                    R.same_path(j['current']['upgrade_journal'], source) and
                    S.inventory_at(self.root) == j['target_package'] and
                    S.inventory_at(displaced) == j['current_package'] and
                    R.read_json(S.read_file(displaced, S.BUILD))['build_id'] == b,
                    'RESUME_REVERT_INSTALLATION_RECORD_MISMATCH')
            for owner, rel in self.paths.items():
                expected = digest(latest[owner])
                require(j['state'].get(rel.as_posix()) == expected and j['target_state'].get(rel.as_posix()) == expected,
                        'RESUME_REVERT_JOURNAL_FIXTURE_MISMATCH')
                self.assert_file(displaced / rel, latest[owner])
            self.verify_fixtures(latest)
            self.assert_file(self.root / self.canary, b'# unregistered backup exclusion fixture\n')
        verify_selected()
        native = self.verify_native(a)
        no_later_work()
        require(self.build() == a and R.sha(self.setup) == rec['setup_sha256'] and R.read_json(journal) == j,
                'RESUME_STATE_CHANGED_DURING_VERIFICATION')
        verify_selected()
        return {'build':a, 'upgraded_build':b, 'journal':str(journal), 'displaced':str(displaced),
                'fixtures':self.verify_fixtures(latest), 'data_committed':True, 'startup_verified':True,
                'native_report':native, 'original_setup_exit_code':1, 'original_setup_status':'FAIL'}

    def run_resume(self):
        # Validation failures do not append a mutation stage or replay Setup.
        original, modified, latest = (self.contents(v) for v in ('original','modified','post-upgrade'))
        print(f'MC DEBUG FUNCTIONAL RESUME report={self.report}', flush=True)
        revert = self.record['stages'][-1]['name'] == 'revert'
        evidence = self.committed_revert(original, modified, latest) if revert else self.committed_restore(original, modified)
        self.record['stages'].append({'name':'revert-verification' if revert else 'restore-verification', 'status':'PASS',
                                     'started_at':now(), 'finished_at':now(), 'result':evidence})
        self.record.setdefault('original_failure', self.record.get('error'))
        self.record.update(status='RUNNING', resumed_at=now(),
                           all_executable_paths_passed=False)
        self.record.pop('error', None)
        self.save()
        try:
            if revert:
                self.finish_reupgrade(evidence['upgraded_build'], latest)
            else:
                self.finish_cycle(evidence['build'], original, latest)
        except BaseException as exc:
            self.record.update(status='FAIL', error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            self.record['finished_at'] = now()
            self.save()
            print(f'MC DEBUG FUNCTIONAL {self.record["status"]} report={self.report}', flush=True)

    def finish_cycle(self, a, original, latest):
        b = self.stage('upgrade', lambda: self.transition('Upgrade', original))['build']
        self.record['distinct_builds_exercised'] = a != b
        self.stage('edit-after-upgrade', lambda: self.change(original, latest))
        self.stage('revert', lambda: self.transition('Revert', latest, expected=a))
        self.finish_reupgrade(b, latest)

    def finish_reupgrade(self, b, latest):
        self.stage('reupgrade', lambda: self.transition('Upgrade', latest, expected=b))
        self.stage('remove-test-fixtures', lambda: self.cleanup(latest))
        self.record.update(status='PASS', final_build=self.build(),
                           all_five_paths_exercised=self.record['install_path_exercised'],
                           recovered_restore_failure=any(r['name']=='restore-verification' for r in self.record['stages']),
                           recovered_revert_failure=any(r['name']=='revert-verification' for r in self.record['stages']),
                           all_executable_paths_passed=self.record['install_path_exercised'] and
                           not any(r['status'] != 'PASS' for r in self.record['stages']))

    def run(self):
        try:
            print(f'MC DEBUG FUNCTIONAL report={self.report}', flush=True)
            R.check_ancestry(self.root)
            existing = self.root.exists()
            if existing:
                self.record['initial_build'] = self.build()
            if not existing or self.fresh:
                self.stage('install', lambda: self.invoke('Install', fresh=existing))
                self.record['install_path_exercised'] = True
            else:
                self.record['install_path_exercised'] = False
                self.record['install_skip_reason'] = 'Occupied Debug slot; use --allow-fresh-install to archive and replace it.'
                print('MC DEBUG FUNCTIONAL SKIP install (occupied Debug slot)', flush=True)
            a = self.build()
            original, modified, latest = (self.contents(v) for v in ('original', 'modified', 'post-upgrade'))
            self.stage('create-fixtures', lambda: self.create(original))
            backup = self.stage('backup', lambda: self.backup(original))
            self.stage('modify-and-delete', lambda: self.change(original, modified, delete_sheet=True))
            self.stage('restore', lambda: self.restore(backup, original, modified))
            self.finish_cycle(a, original, latest)
        except BaseException as exc:
            self.record.update(status='FAIL', error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            self.record['finished_at'] = now()
            self.save()
            print(f'MC DEBUG FUNCTIONAL {self.record["status"]} report={self.report}', flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--setup', required=True, type=Path)
    p.add_argument('--resume', type=Path, help='resume a failed, committed Restore or Revert checkpoint without replaying completed operations')
    p.add_argument('--apply', action='store_true', help='authorize real Debug backup, restore, upgrades and revert; no concurrent user activity')
    p.add_argument('--allow-fresh-install', action='store_true', help='archive and replace an occupied Debug slot before testing; original data remains archived, not active')
    p.add_argument('--container-runtime', choices=('docker', 'podman'), default='docker')
    p.add_argument('--backup-directory', type=Path, default=Path.home() / 'MCBackups')
    a = p.parse_args(argv)
    if not a.apply:
        p.error('--apply is required to exercise the installed Debug environment')
    if os.name != 'nt':
        p.error('Windows Setup.exe is required')
    setup = a.setup.absolute()
    R.check_ancestry(setup)
    if not setup.is_file() or setup.suffix.lower() != '.exe':
        p.error('--setup must identify the actual built Setup.exe')
    root = R.managed_installs_root() / 'main_computer_test-test-debug'
    backup_base = a.backup_directory.absolute()
    R.check_ancestry(backup_base)
    # Require the same fixed lane and a separate destination. Production backup
    # also validates external state and instance roots before copying.
    if backup_base == root or root in backup_base.parents or backup_base in root.parents:
        p.error('backup directory must be outside the Debug installation')
    if a.resume and a.allow_fresh_install:
        p.error('--resume cannot authorize a fresh installation')
    try:
        if a.resume:
            campaign = Campaign.resume(setup, root, REPO / 'runtime/reports/setup-functional', a.resume, runtime=a.container_runtime)
            campaign.run_resume()
        else:
            campaign = Campaign(setup, root, REPO / 'runtime/reports/setup-functional', backup_base,
                                runtime=a.container_runtime, fresh=a.allow_fresh_install)
            campaign.run()
    except Exception as exc:
        print(f'MC DEBUG FUNCTIONAL ERROR {exc}', flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
