"""Opt-in *real* Testnet acceptance for the native MCEL Worker.

Plan is read-only and does not provision wallets, start containers or mutate a
Hub. Execute uses a previously provisioned *disposable* official MetaMask test
profile, the real native Worker route, and the existing marketplace signer.
Each gate has its own report; a partial gate never certifies the cutover.

Plan:
 python -m tools.mcel_worker_full_functional_acceptance --mode live --action plan

First create a disposable MetaMask profile using the established wallet tool:
 python -m tools.worker_browser_acceptance cache-wallet

Then, after inspecting Testnet state and authorizing each real effect:
 python -m tools.mcel_worker_full_functional_acceptance --mode live \
   --action run --gate wallet-msk --authorize-wallet-signing
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import signal
import tempfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from tools import worker_browser_acceptance as legacy
from tools.worker_live_failure_bundle import build_failure_bundle
from tools.fa12_supervisor import Attempt, supervised

ROOT = Path(__file__).resolve().parents[1]
from tools.mcel_functional_auth import ORIGIN, secure_target, authenticated_request
DEFAULT_URL = ORIGIN + '/applications/worker'
# Recovery receipts describe shared settings, not the page that initiated them.
LEGACY_POLICY_RECEIPT_TARGET = 'http://127.0.0.1:8765/applications/mcel-semantic-worker'
DEFAULT_REPORT = Path('runtime/reports/mcel-worker-live-functional/report.json')
GATES = ('wallet-msk', 'offer-registration', 'work-cycle', 'requester-enforcement')
SCHEMA = 'mcel.worker.live-functional.v1'
MAX_CREDIT_CEILING = 2
# The campaign exercises the existing real browser work-cycle once. These
# isolated witnesses complement the live withdrawal and authorization probes;
# they cannot stand in for the actual browser/Hub work or its cleanup.
CAMPAIGN_TESTS = (
    'tests/test_worker_multisession_selected_chain.py::test_rejects_wrong_network_without_signing_or_switching',
    'tests/test_worker_multisession_selected_chain.py::test_network_change_during_signature_discards_authorization',
    'tests/test_worker_offer_authenticated_p54h.py::test_wrong_posted_network_is_rejected_before_authentication',
    'tests/test_worker_offer_authenticated_p54h.py::test_explicit_wrong_msk_id_does_not_fallback_to_another_cached_key',
    'tests/test_worker_offer_authenticated_p54h.py::test_wrong_chain_private_msk_does_not_authorize_offer',
    'tests/test_stable_hub_worker_live_session.py::test_graceful_worker_close_ack_waits_for_durable_cleanup',
    'tests/test_stable_hub_worker_market.py::test_market_directory_excludes_closed_over_budget_missing_capability_and_full_workers',
)
CAMPAIGN_MARKS = ('freshMskIssued', 'testnetMskValidated', 'wrongChainMskRefused',
                  'hubMskRevoked', 'revokedMskRefused', 'workerWithdrawn',
                  'workOverrideCleared', 'sellerPolicyRestored', 'destinationRestored',
                  'withdrawalSustained')


def valid_campaign_tests(row):
    from tools.fa04_seh_acceptance import tests_valid
    return tests_valid(row, CAMPAIGN_TESTS, {t.split('::')[1] for t in CAMPAIGN_TESTS})


def verify_marketplace_campaign(row, *, historical=False):
    if not verify_evidence(row, 'work-cycle', require_canonical=True, historical=historical)[0]:
        return False
    if (row.get('marketplaceCampaign') != 'FA05-v1' or row.get('campaignCleanup') != 'VERIFIED'
            or row.get('campaignSpendAttempted') is not True
            or row.get('campaignPaidSubmissionAttempted') is not True
            or not isinstance(row.get('captainFundingPreflight'), dict)
            or row['captainFundingPreflight'].get('verified') is not True
            or not valid_campaign_tests(row.get('campaignGuardTests'))):
        return False
    marks = row.get('proofs', {})
    return all(marks.get(k) is True for k in (*CAMPAIGN_MARKS, 'walletConnected'))


def valid_native_url(value: str) -> str:
    if secure_target(value) != DEFAULT_URL:
        raise ValueError('Live Worker target must be exactly ' + DEFAULT_URL)
    return DEFAULT_URL


def fingerprint() -> str:
    digest = hashlib.sha256()
    for rel in ('tools/mcel_worker_full_functional_acceptance.py',
                'tools/mcel_functional_auth.py',
                'tools/worker_browser_acceptance/secure_functional_auth.mjs',
                'main_computer/mcel_worker_application.py',
                'main_computer/mcel_wallet_application.py',
                'mcel_apps/wallet/application.js',
                'main_computer/web/applications/scripts/mcel-semantic-wallet-ports.js',
                'tools/mcel_worker_live_functional_acceptance.py',
                'tools/worker_browser_acceptance/mcel_live_acceptance.mjs',
                'tools/worker_browser_acceptance/canonical_worker_surface.mjs',
                'main_computer/mcel_applications_shell_host.py',
                'main_computer/web/applications/scripts/mcel-applications-shell.js',
                'tools/worker_browser_acceptance/mcel_wallet_connect_evidence.mjs',
                'tools/worker_browser_acceptance/mcel_live_msk_inspection.mjs',
                'tools/worker_browser_acceptance/metamask_sidepanel_cdp.mjs',
                'tools/worker_browser_acceptance/create_wallet.mjs',
                'tools/worker_browser_acceptance/metamask_onboarding.mjs',
                'tools/worker_browser_acceptance/metamask_cached_unlock.mjs',
                'tools/worker_browser_acceptance/fa12_observer.mjs',
                'tools/worker_browser_acceptance/fa12_funding.mjs',
                'tools/worker_browser_acceptance/fa12_funding_worker.mjs',
                'tools/fa12_supervisor.py',
                'tools/fa12_harness_preflight.py',
                'tools/worker_browser_acceptance/fa12_fixture.mjs',
                'tools/worker_browser_acceptance/native_acceptance.mjs',
                'tools/worker_browser_acceptance/worker_work_cycle.mjs',
                'tools/worker_captain_funding_preflight.py',
                'tools/worker_captain_reserve_siphon.py',
                'tools/worker_browser_acceptance/worker_wallet_approvals.mjs',
                'main_computer/web/applications/scripts/mcel-wallet-msk-signing.js',
                'main_computer/web/applications/scripts/mcel-marketplace-worker.js',
                'main_computer/web/applications/scripts/mcel-semantic-worker-ports.js',
                'main_computer/requester_spend_guard.py',
                'main_computer/mcel_worker_enrollment.py',
                'main_computer/remote_overflow.py',
                'main_computer/viewport_routes_chat_console.py',
                'main_computer/viewport_routes_energy.py',
                'main_computer/viewport_route_dispatch.py',
                'main_computer/web/applications/scripts/chat-console.js',
                'mcel_apps/worker/application.js',
                'tools/fa04_seh_acceptance.py',
                *(t.split('::')[0] for t in CAMPAIGN_TESTS)):
        digest.update(rel.encode() + b'\0')
        item = ROOT / rel
        digest.update(hashlib.sha256(item.read_bytes()).digest() if item.exists() else b'MISSING')
    return digest.hexdigest()


def new_report(url: str, action: str, gate: str | None) -> dict:
    return {'schema': SCHEMA, 'generatedAt': datetime.now(timezone.utc).isoformat(),
            'source_fingerprint': fingerprint(), 'target': url,
            'surface': 'native-mcel', 'network': 'testnet',
            'action': action, 'requestedGate': gate, 'status': 'NOT_CERTIFIED',
            'gates': {name: {'status': 'NOT_TESTED'} for name in GATES},
            'cutover': {'status': 'BLOCKED', 'canonicalWorkerRouteChanged': False},
            'evidence': {'realWallet': 'NOT_PROVEN', 'realHub': 'NOT_PROVEN',
                         'realWork': 'NOT_PROVEN', 'realRequesterEnforcement': 'NOT_PROVEN'},
            'safety': {'maxTestnetCredits': MAX_CREDIT_CEILING,
                       'productionMutationPermitted': False,
                       'disposableWalletOnly': True, 'unmockedProviderRequired': True}}


def save(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(path.suffix + '.partial').write_text(
        json.dumps(report, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    path.with_suffix(path.suffix + '.partial').replace(path)


def safe_stage(row: dict | None) -> str:
    """Return a fixed-format stage token; never print raw browser errors."""
    value = row.get('stage') if isinstance(row, dict) else None
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value) else 'NOT_AVAILABLE'


def verify_evidence(row: dict, gate: str, *, require_canonical: bool = False, historical: bool = False) -> tuple[bool, str]:
    if not isinstance(row, dict) or row.get('schema') != 'mcel.worker.native-live-evidence.v1':
        return False, 'wrong-evidence-schema'
    if row.get('gate') != gate or row.get('surface') != 'native-mcel' or row.get('network') != 'testnet':
        return False, 'wrong-surface-or-gate'
    if row.get('ok') is not True:
        return False, 'live-operation-failed'
    if row.get('cleanupOk') is not True:
        return False, 'browser-cleanup-unverified'
    # Live evidence has a bounded validity window; an old PASS cannot support
    # today's cutover decision after the Hub/account may have changed.
    try:
        when = datetime.fromisoformat(str(row['verifiedAt']).replace('Z', '+00:00'))
        age = datetime.now(timezone.utc) - when
        if when.tzinfo is None or age < timedelta(seconds=-120) or (not historical and age > timedelta(minutes=60)):
            return False, 'stale-or-future-live-evidence'
    except (KeyError, TypeError, ValueError):
        return False, 'missing-live-verification-time'
    marks = row.get('proofs')
    required = {
        'wallet-msk': ('realExtension', 'testnetChain', 'walletConnected', 'hubMskVerified', 'hubMskRevoked'),
        'offer-registration': ('realExtension', 'testnetChain', 'hubMskVerified', 'hubOfferAccepted'),
        'work-cycle': ('realExtension', 'testnetChain', 'hubMskVerified', 'hubOfferAccepted',
                       'hubSessionLive', 'captainCompleted', 'workerDelivered'),
        'requester-enforcement': ('requesterPolicyRead', 'backendDeniedUnauthorizedSpend',
                                  'noPaidSubmission'),
    }[gate]
    if not isinstance(marks, dict) or any(marks.get(name) is not True for name in required):
        return False, 'missing-required-live-postcondition'
    # Requester limits must be enforced, not just displayed. A refused remote
    # overflow under disabled policy alone does not establish daily-budget
    # enforcement. Explicitly require both independent denial checks.
    if gate == 'requester-enforcement' and marks.get('budgetLimitDenied') is not True:
        return False, 'requester-budget-not-proven'
    if gate == 'requester-enforcement':
        extra = ('localBusyPolicyDenied', 'restartRetainedReservation',
                 'duplicateDenied', 'consentReplayDenied', 'concurrentBudgetDenied')
        if any(marks.get(name) is not True for name in extra):
            return False, 'requester-adversarial-proof-missing'
    if require_canonical and (row.get('canonicalRoute') != {
            'url': DEFAULT_URL, 'childUrl': DEFAULT_URL + '?mcel-shell-child=1',
            'phase': 'promoted', 'mounted': True}):
        return False, 'canonical-worker-browser-not-proven'
    if require_canonical and (row.get('gatewayAuthenticated') is not True or row.get('gatewaySessionRevoked') is not True):
        return False, 'gateway-session-not-verified'
    return True, 'verified'


def wallet_preparation_category(output: str) -> str:
    # Fixed classifications only; Node errors may contain sensitive form data.
    for marker, category in (
        ('Real MetaMask extension service worker did not start', 'extension-worker-unavailable'),
        ('MetaMask onboarding incomplete', 'onboarding-incomplete'),
        ('MetaMask SRP import refused', 'recovery-phrase-import-refused'),
        ('MetaMask import refused', 'wallet-import-refused'),
        ('MetaMask wallet-home verification refused', 'wallet-identity-unverified'),
        ('MetaMask terms dialog refused', 'terms-dialog-refused'),
        ('MetaMask Windows Hello deferral refused', 'windows-hello-deferral-refused'),
        ('MetaMask data-sharing opt-out refused', 'data-sharing-opt-out-refused'),
        ('MetaMask page selection refused', 'extension-page-selection-refused'),
        ('MetaMask onboarding refused', 'onboarding-refused'),
        ('Test wallet is invalid', 'wallet-file-invalid'),
        ('Executable doesn\'t exist', 'browser-executable-missing'),
        ('Target page, context or browser has been closed', 'browser-closed'),
        ('TimeoutError', 'browser-timeout'),
        ('Timeout ', 'browser-timeout'),
    ):
        if marker in output:
            return category
    return classify_node_startup_failure(output)


class WalletPreparationFailed(ValueError):
    """Contains only a fixed, non-secret stage and failure classification."""


def provision_fresh_live_wallet(*, node: str, node_dir: Path, extension_dir: Path, observation_dir: Path | None = None) -> tuple[Path, Path, Path]:
    """Onboard a new test-only account without overwriting any existing wallet.

    Preserve the isolated state if signing or remote revocation later fails:
    that account may still own an active Hub credential requiring recovery.
    The Node wallet factory remains the only generator of the secret.
    """
    root = legacy.WALLET_STATE / 'isolated-live-msk'
    if root.is_symlink():
        raise ValueError('Refusing symlinked isolated live wallet directory')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder = Path(tempfile.mkdtemp(prefix='wallet-msk-', dir=root))
    # The authoritative Node factory accepts only a wallet.json destination.
    # Isolation is supplied by the unique parent, not a different basename.
    wallet_file = folder / legacy.WALLET_FILE.name
    profile_dir = folder / 'chromium-profile'
    marker_file = folder / 'profile-wallet-address.txt'
    base_env = {**os.environ,
                'MC_WORKER_TEST_WALLET_FILE': str(wallet_file),
                'MC_WORKER_TEST_PROFILE_DIR': str(profile_dir),
                'MC_WORKER_TEST_PROFILE_MARKER': str(marker_file),
                'MC_WORKER_TEST_EXTENSION_DIR': str(extension_dir),
                'MC_WORKER_TEST_ACTION': 'cache-wallet',
                'MC_WORKER_TEST_URL': DEFAULT_URL,
                'PYTHONDONTWRITEBYTECODE': '1'}
    # Do not leak seed material in console output or crash diagnostics.
    for command, limit, stage in (([node, str(node_dir / 'create_wallet.mjs')], 45, 'generation'),
                                  ([node, str(node_dir / 'native_acceptance.mjs')], 300, 'onboarding')):
        if observation_dir is not None:
            code, category, _ = supervised(command, cwd=node_dir, env=base_env,
                folder=observation_dir, phase=stage, timeout=limit,
                required=('metamask',) if stage=='onboarding' else (),
                heartbeat=stage=='onboarding', classify=wallet_preparation_category)
            if code != 0:
                raise WalletPreparationFailed('fresh-disposable-wallet-' + stage + '-failed-' + category)
            continue
        try:
            outcome = subprocess.run(command, cwd=node_dir, env=base_env,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     check=False, timeout=limit)
        except subprocess.TimeoutExpired:
            raise WalletPreparationFailed('fresh-disposable-wallet-' + stage + '-failed-process-timeout') from None
        if outcome.returncode:
            raw = b'\n'.join(x for x in (outcome.stdout, outcome.stderr) if isinstance(x, bytes))
            category = wallet_preparation_category(raw.decode('utf-8', errors='replace'))
            raise WalletPreparationFailed('fresh-disposable-wallet-' + stage + '-failed-' + category)
    try:
        public = json.loads(wallet_file.read_text(encoding='utf-8'))['address']
        marker = marker_file.read_text(encoding='utf-8').strip()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError('Fresh disposable wallet verification failed') from exc
    if (not isinstance(public, str) or
            re.fullmatch(r'0x[0-9a-fA-F]{40}', public) is None or
            marker.lower() != public.lower() or not profile_dir.is_dir()):
        raise ValueError('Fresh disposable profile has mismatched identity')
    return wallet_file, profile_dir, marker_file


def classify_node_startup_failure(stderr: str) -> str:
    """Bounded, allowlisted cause; never persist or print raw Node stderr.

    Node may fail while loading ES modules, before the JS evidence writer runs.
    The raw stack trace can contain application paths or wallet data, so only
    emit an approved failure category into the acceptance report.
    """
    if 'ERR_MODULE_NOT_FOUND' in stderr or 'Cannot find module' in stderr:
        return 'node-module-not-found'
    if 'ERR_PACKAGE_PATH_NOT_EXPORTED' in stderr or 'ERR_PACKAGE_IMPORT_NOT_DEFINED' in stderr:
        return 'node-package-export-failed'
    if 'does not provide an export named' in stderr:
        return 'node-module-export-mismatch'
    if 'SyntaxError:' in stderr:
        return 'node-syntax-error'
    if 'ReferenceError:' in stderr:
        return 'node-reference-error'
    if 'ERR_UNKNOWN_FILE_EXTENSION' in stderr:
        return 'node-file-extension-error'
    if 'EACCES' in stderr or 'EPERM' in stderr:
        return 'node-permission-denied'
    return 'node-exited-without-evidence'


# Resolve only repository-local ES-module imports. Run this before provisioning
# a fresh wallet: a missing helper must not create an orphaned test identity.
_NODE_LOCAL_IMPORT = re.compile(
    r"(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)[\"'](\.[^\"']+)[\"']"
)


def missing_node_local_import(node_dir: Path, entry: str = 'mcel_live_acceptance.mjs') -> tuple[str, str] | None:
    """Return only safe filenames (missing file, importing file), never source text.

    Traverse transitive relative imports, since a top-level import can exist
    while one of its dependencies is absent. Do not execute imported modules.
    """
    boundary = node_dir.resolve()
    pending = [node_dir / entry]
    visited: set[Path] = set()
    while pending:
        file = pending.pop()
        resolved = file.resolve()
        if not resolved.is_relative_to(boundary):
            return 'outside-worker-browser-root', 'import-graph'
        if resolved in visited:
            continue
        visited.add(resolved)
        if not file.is_file():
            return file.name, entry if file.name == entry else 'transitive-import'
        try:
            content = file.read_text(encoding='utf-8')
        except OSError:
            return file.name, 'unreadable-import'
        for spec in _NODE_LOCAL_IMPORT.findall(content):
            candidate = file.parent / spec
            if not candidate.is_file():
                return candidate.name, file.name
            pending.append(candidate)
    return None


def safe_node_missing_module(stderr: str) -> str:
    """Extract only a known module basename, never an absolute path or secret."""
    match = re.search(r"Cannot find (?:module|package) ['\"]([^'\"\r\n]{1,260})['\"]", stderr)
    if not match:
        return 'unidentified'
    spec = match.group(1).replace('\\', '/')
    if spec in ('@playwright/test', 'ethers', '@synthetixio/synpress'):
        return spec
    if '/worker_browser_acceptance/' not in spec and not spec.startswith('./'):
        return 'unidentified'
    name = spec.rsplit('/', 1)[-1]
    return name if re.fullmatch(r'[A-Za-z0-9_.-]{1,100}\.(?:mjs|js|json)', name) else 'unidentified'


def _invoke_node(gate: str, report_path: Path, timeout: int, url: str,
                *, authorize_signing: bool, authorize_offer: bool,
                authorize_spend: bool, authorize_settings: bool,
                fresh_disposable_wallet: bool = False,
                marketplace_campaign: bool = False, attempt: Attempt) -> tuple[int | None, str]:
    executable = legacy.shutil.which('node')
    if not executable:
        return None, 'Node.js missing'
    node_dir = ROOT / 'tools/worker_browser_acceptance'
    if not (node_dir / 'node_modules').is_dir():
        return None, 'Official MetaMask acceptance dependencies unavailable (run tools.worker_browser_acceptance install)'
    missing = missing_node_local_import(node_dir)
    if missing is not None:
        name, importer = missing
        # The source paths are checked locally and only safe basenames reach
        # the terminal; no browser or wallet state is accessed by this check.
        print('WORKER_LIVE_NODE_IMPORT_PREFLIGHT', 'status=missing',
              'module=' + name if re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', name) else 'module=unclassified',
              'imported-by=' + importer if re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', importer) else 'imported-by=unclassified',
              flush=True)
        return None, 'node-local-module-missing'
    # A node_modules directory alone does not prove the Playwright package
    # can be resolved from the actual harness directory.
    try:
        playwright = subprocess.run(
            [executable, '-e', "require.resolve('@playwright/test')"],
            cwd=node_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=False, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None, 'node-package-preflight-unavailable'
    if playwright.returncode != 0:
        print('WORKER_LIVE_NODE_IMPORT_PREFLIGHT', 'status=missing',
              'module=@playwright/test', flush=True)
        return None, 'node-package-module-missing'
    wallet_file, profile_dir, marker_file = legacy.WALLET_FILE, legacy.PROFILE_DIR, legacy.PROFILE_MARKER
    if gate != 'requester-enforcement':
        if not legacy.METAMASK_DIR.is_dir():
            return None, 'MetaMask test extension not installed; run tools.worker_browser_acceptance install first'
        try:
            extension_dir = legacy.ensure_metamask_extension()
        except legacy.AcceptanceError:
            return None, 'official-metamask-verification-refused'
        if fresh_disposable_wallet:
            # Use the established isolated wallet factory for every live gate
            # that signs with an MSK. A cached disposable key can be locally
            # marked active even after its seven-day Hub lifetime expires.
            # Never retry registration with that stale bearer credential, and
            # never silently revoke or overwrite another wallet's key.
            if gate not in ('wallet-msk', 'offer-registration', 'work-cycle'):
                return None, 'fresh-wallet-unsupported-gate'
            try:
                from tools.fa12_harness_preflight import take_prepared_wallet
                prepared=take_prepared_wallet(ROOT,attempt)
                if prepared is None:
                    prepared=provision_fresh_live_wallet(node=executable,node_dir=node_dir,
                        extension_dir=extension_dir,observation_dir=attempt.folder)
                wallet_file, profile_dir, marker_file=prepared
            except WalletPreparationFailed as exc:
                return None, str(exc)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                reason = str(exc)
                if reason not in ('fresh-disposable-wallet-generation-failed',
                                  'fresh-disposable-wallet-onboarding-failed',
                                  'fresh-disposable-wallet-identity-mismatch'):
                    reason = 'fresh-disposable-wallet-preparation-failed'
                return None, reason
        else:
            if not all(item.is_file() for item in (wallet_file, marker_file)) or not profile_dir.is_dir():
                return None, 'Disposable MetaMask profile not provisioned (run tools.worker_browser_acceptance cache-wallet)'
            # Verify cached identity without accessing or logging the secret.
            try:
                public_address = legacy.wallet_address()
                marker = marker_file.read_text(encoding='utf-8').strip().lower()
            except (legacy.AcceptanceError, OSError):
                return None, 'cached-disposable-wallet-unverified'
            if marker != public_address:
                return None, 'Cached browser profile and disposable wallet do not match'
    else:
        extension_dir = ''
    # Only public profile markers are used to distinguish an older disposable
    # acceptance wallet from a user's real wallet. Never log addresses or keys.
    disposable = []
    if marketplace_campaign:
        for marker in (legacy.PROFILE_MARKER, *(legacy.WALLET_STATE / 'isolated-live-msk').glob('*/profile-wallet-address.txt')):
            try:
                address = marker.read_text(encoding='utf-8').strip().lower()
                if re.fullmatch(r'0x[0-9a-f]{40}', address):
                    disposable.append(address)
            except OSError:
                pass
    env = {**os.environ,
           'MC_WORKER_LIVE_CAMPAIGN': 'yes' if marketplace_campaign else 'no',
           'MC_WORKER_TEST_DISPOSABLE_ADDRESSES': json.dumps(disposable),
           'MC_WORKER_TEST_URL': url, 'MC_WORKER_TEST_WALLET_FILE': str(wallet_file),
           'MC_WORKER_TEST_PROFILE_DIR': str(profile_dir) if gate != 'requester-enforcement' else '',
           'MC_WORKER_TEST_PROFILE_MARKER': str(marker_file),
           'MC_WORKER_TEST_EXTENSION_DIR': str(extension_dir),
           'MC_WORKER_LIVE_EVIDENCE': str(report_path),
           'MC_WORKER_LIVE_GATE': gate,
           'MC_WORKER_LIVE_AUTHORIZE_WALLET': 'yes' if authorize_signing else 'no',
           'MC_WORKER_LIVE_AUTHORIZE_OFFER': 'yes' if authorize_offer else 'no',
           'MC_WORKER_LIVE_AUTHORIZE_SPEND': 'yes' if authorize_spend else 'no',
           'MC_WORKER_LIVE_AUTHORIZE_SETTINGS': 'yes' if authorize_settings else 'no',
           # The original policy was observed as totally_idle before a failed
           # acceptance run leaked ai_idle. This is a test-only restoration
           # target, never a claim about the current machine's idle state.
           # Set only when the caller explicitly authorized settings changes.
           'MC_WORKER_TEST_SELLER_ORIGINAL_MODE': 'totally_idle' if
               authorize_settings and not marketplace_campaign and gate in ('offer-registration','work-cycle') else '',
           'MC_WORKER_TEST_PYTHON': sys.executable,
           'MC_WORKER_TEST_ROOT': str(ROOT),
           'PYTHONDONTWRITEBYTECODE': '1'}
    script = node_dir / 'mcel_live_acceptance.mjs'
    # The attempt intent is durable before starting any live application session.
    # A failed Node process is not permission to run another paid transaction.
    attempt.arm()
    code, reason, summary = supervised([executable, str(script)], cwd=node_dir, env=env,
        folder=attempt.folder, phase='live', timeout=timeout,
        required=('worker','wallet','metamask') if gate!='requester-enforcement' else ('worker','wallet'),
        classify=classify_node_startup_failure)
    if code == 0:
        try:
            evidence=json.loads(report_path.read_text(encoding='utf-8'))
            if not verify_evidence(evidence,gate,require_canonical=True)[0]:
                return None,'live-postconditions-unverified'
            if marketplace_campaign and (evidence.get('campaignCleanup')!='VERIFIED' or
                not all(evidence.get('proofs',{}).get(k) is True for k in CAMPAIGN_MARKS)):
                return None,'live-campaign-cleanup-unverified'
        except (OSError,ValueError,TypeError):return None,'live-evidence-unreadable'
    return code,reason


def invoke_node(gate: str, report_path: Path, timeout: int, url: str, *, _attempt=None, **kwargs):
    # Isolated preflight attests the exact observer/supervisor/browser harness.
    from tools.fa12_harness_preflight import preflight_valid
    # Check local imports first, retaining established diagnostic behavior.
    node_dir=ROOT/'tools/worker_browser_acceptance'
    if missing_node_local_import(node_dir) is not None:
        name, importer=missing_node_local_import(node_dir)
        print('WORKER_LIVE_NODE_IMPORT_PREFLIGHT status=missing module='+name+' imported-by='+importer,flush=True)
        return None,'node-local-module-missing'
    if not preflight_valid(ROOT):
        return None,'FA12-observer-preflight-required'
    base=ROOT/'runtime/reports/mcel-worker-live-functional/fa12'
    try:attempt=_attempt if _attempt is not None else Attempt(base,gate)
    except FileExistsError:
        print('FA12 REFUSED unresolved attempt; inspect '+str(base/'active'/'attempt.json'),flush=True)
        return None,'FA12-unresolved-attempt'
    code=None;reason='supervisor-interrupted'
    try:
        code,reason=_invoke_node(gate,report_path,timeout,url,attempt=attempt,**kwargs)
        return code,reason
    finally:
        # Read-only onboarding failure may be repeated. Any live failure after
        # arm remains locked, even if a child died before writing its evidence.
        # No implicit unlock on a PID check, missing report, or timeout.
        if _attempt is None:attempt.finish(safe=not attempt.armed or code==0,reason=reason)
        try:
            from tools.fa12_supervisor import save as journal_save
            journal_save(report_path.parent/('live-'+gate+'-observation.json'),
                {'run_id':attempt.id,'folder':str(attempt.folder),'safe_to_rerun':not attempt.armed or code==0})
        except OSError:pass


def seed_interrupted_seller_policy_recovery(detail_path: Path) -> bool:
    """Preserve the previous run's baseline before replacing its evidence.

    This migrates an already-stranded ai_idle edit from older harness versions.
    New executions write a durable receipt *before* changing policy; a failed
    run cannot silently redefine its own temporary mode as the next baseline.
    Only allowlisted policy fields are persisted, never wallet or Hub data.
    """
    receipt_path = detail_path.parent / 'live-worker-offer-policy-recovery.json'
    if receipt_path.exists():
        return False  # Pending original receipt takes precedence.
    try:
        prior = json.loads(detail_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    if (not isinstance(prior, dict) or
            prior.get('schema') != 'mcel.worker.native-live-evidence.v1' or
            prior.get('surface') != 'native-mcel' or
            prior.get('network') != 'testnet' or
            prior.get('gate') not in ('offer-registration', 'work-cycle')):
        return False
    policy = prior.get('offerRegistration')
    if (not isinstance(policy, dict) or
            policy.get('settingsChanged') is not True or
            policy.get('availabilityRestored') is True or
            policy.get('availabilityModeBefore') not in ('totally_idle', 'ai_idle') or
            type(policy.get('sellerEnabledBefore')) is not bool):
        return False
    receipt = {
        'schema': 'mcel.worker.offer-policy-recovery.v1',
        'target': LEGACY_POLICY_RECEIPT_TARGET,
        'network': 'testnet',
        'sellerEnabled': policy['sellerEnabledBefore'],
        'sellerAvailabilityMode': policy['availabilityModeBefore'],
    }
    try:
        with receipt_path.open('x', encoding='utf-8') as output:
            json.dump(receipt, output, sort_keys=True)
            output.write('\n')
    except FileExistsError:
        return False
    return True


def prior_verified_gates(target: Path, current: dict) -> dict:
    """Revalidate prior gates only for the same code and native route.

    A later command cannot silently inherit a stale or unproven PASS.
    """
    try:
        previous = json.loads(target.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if (previous.get('schema') != SCHEMA or
            previous.get('source_fingerprint') != current['source_fingerprint'] or
            previous.get('target') != current['target']):
        return {}
    retained = {}
    for gate in GATES:
        prior = previous.get('gates', {}).get(gate, {})
        if prior.get('status') != 'PASS':
            continue
        path = target.parent / ('live-' + gate + '-evidence.json')
        try:
            evidence = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if (verify_evidence(evidence, gate, require_canonical=True)[0]
                and (evidence.get('marketplaceCampaign') != 'FA05-v1' or verify_marketplace_campaign(evidence))):
            retained[gate] = prior
    return retained


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('live',), default='live')
    parser.add_argument('--action', choices=('plan', 'run'), default='plan')
    parser.add_argument('--gate', choices=GATES,
                        help='One gate per run; no implicit credit-bearing work chain')
    parser.add_argument('--marketplace-campaign', action='store_true',
                        help='FA05: one work-cycle with fresh MSK, refusal and withdrawal proofs')
    parser.add_argument('--url', default=DEFAULT_URL)
    parser.add_argument('--timeout', type=int, default=1200)
    parser.add_argument('--authorize-wallet-signing', action='store_true')
    parser.add_argument('--fresh-disposable-wallet', action='store_true',
                        help='Compatibility option: live wallet/MSK gates already use isolated wallets by default')
    parser.add_argument('--authorize-worker-offer', action='store_true')
    parser.add_argument('--authorize-captain-spend', action='store_true',
                        help='Authorize one Testnet work cycle and bounded reserve replenishment if needed')
    parser.add_argument('--authorize-settings-change', action='store_true')
    parser.add_argument('--max-testnet-credits', type=int, default=2)
    parser.add_argument('--report', type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)
    try:
        args.url = valid_native_url(args.url)
    except (ValueError, TypeError) as exc:
        parser.error(str(exc))
    if args.marketplace_campaign and (args.action != 'run' or args.gate != 'work-cycle'):
        parser.error('--marketplace-campaign requires --action run --gate work-cycle')
    if args.fresh_disposable_wallet and (args.action != 'run' or args.gate not in
                                         ('wallet-msk', 'offer-registration', 'work-cycle')):
        parser.error('--fresh-disposable-wallet applies only to live wallet/MSK gates')
    if args.timeout < 60 or args.timeout > 1800 or args.max_testnet_credits != MAX_CREDIT_CEILING:
        parser.error('Live profile requires timeout=60..1800 and exact 2-credit ceiling')
    if args.action == 'run' and (os.environ.get('MC_WORKER_TEST_MNEMONIC') or
                                 os.environ.get('MC_WORKER_TEST_PASSWORD')):
        parser.error('Do not supply wallet secrets via environment variables')
    if args.action == 'run' and not args.gate:
        parser.error('--gate is mandatory to execute real Testnet operations')
    required = {
        'wallet-msk': (args.authorize_wallet_signing,),
        'offer-registration': (args.authorize_wallet_signing, args.authorize_worker_offer),
        'work-cycle': (args.authorize_wallet_signing, args.authorize_worker_offer,
                       args.authorize_captain_spend, args.authorize_settings_change),
        'requester-enforcement': (args.authorize_settings_change,),
    }
    if args.action == 'run' and not all(required[args.gate]):
        parser.error('Selected gate lacks its explicit operation-specific authorization')
    target = args.report if args.report.is_absolute() else ROOT / args.report
    report = new_report(args.url, args.action, args.gate)
    if args.action == 'plan':
        save(report, target)
        print('WORKER_LIVE_PLAN', 'target=' + args.url,
              'gates=' + ','.join(GATES), 'max-testnet-credits=2',
              'no-mutations=TRUE', flush=True)
        return 0
    from tools.fa12_harness_preflight import preflight_valid
    if not preflight_valid(ROOT):
        print('FA12 REFUSED run python -m tools.fa12_harness_preflight first',flush=True)
        return 2
    try:attempt=Attempt(ROOT/'runtime/reports/mcel-worker-live-functional/fa12',args.gate)
    except FileExistsError:
        print('FA12 REFUSED prior unresolved or running attempt; inspect active/attempt.json',flush=True)
        return 2
    outcome=None
    try:
        # Reload prior receipts only after acquiring the cross-process lock.
        report=new_report(args.url,args.action,args.gate)
        report['gates'].update(prior_verified_gates(target,report))
        outcome=_run_locked(args,target,report,attempt)
        return outcome
    finally:
        attempt.finish(safe=not attempt.armed or outcome==0,
                       reason='verified' if outcome==0 else 'run-incomplete')


def _run_locked(args,target,report,attempt):
    # No production operation is attempted without the exact route and a
    # positive real HTTP response from the running canonical native Worker.
    try:
        with authenticated_request(ORIGIN) as client:
            response = client.get(args.url, max_redirects=0, timeout=10000, headers={'Accept': 'text/html'})
            markup = response.body()[:3000000].decode('utf-8', errors='replace')
            if response.status != 200 or 'data-mcel-shell-canonical-promoted="true"' not in markup:
                raise ValueError('canonical MCEL shell marker absent')
    except Exception:
        report['gates'][args.gate] = {'status': 'REFUSED', 'reason': 'local-native-route-not-verified'}
        save(report, target)
        print('WORKER_LIVE_REFUSED local-native-route-not-verified', flush=True)
        return 2
    campaign_tests = None
    if args.marketplace_campaign:
        # An interrupted paid campaign is evidence to reconcile, never a
        # reason to automatically buy a second result. Preserve the receipt.
        prior_path = target.parent / 'live-work-cycle-evidence.json'
        if prior_path.is_file():
            try:
                prior = json.loads(prior_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                print('FA05 REFUSED previous work-cycle evidence unreadable', flush=True)
                return 2
            if (isinstance(prior, dict) and prior.get('marketplaceCampaign') == 'FA05-v1'
                    and prior.get('campaignSpendAttempted') is True
                    and (prior.get('ok') is not True or prior.get('cleanupOk') is not True
                         or prior.get('campaignCleanup') != 'VERIFIED')):
                print('FA05 REFUSED prior funding/work outcome or cleanup requires reconciliation', flush=True)
                return 2
        # Refuse before provisioning or spending if the existing guard tests
        # are incomplete. Reuse FA04's exact JUnit witness reader.
        from tools.fa04_seh_acceptance import run_tests
        try:
            campaign_tests = run_tests(CAMPAIGN_TESTS)
        except Exception as exc:
            campaign_tests = {'errorClass': type(exc).__name__}
        report['campaignGuardTests'] = campaign_tests
        if not valid_campaign_tests(campaign_tests):
            report['gates'][args.gate] = {'status': 'REFUSED', 'reason': 'campaign-guard-tests-unverified'}
            save(report, target)
            print('FA05 GUARDS FAIL; no browser or paid work started', flush=True)
            return 2
        print('FA05 GUARDS PASS', flush=True)
    detail_path = target.parent / ('live-' + args.gate + '-evidence.json')
    # Migrate evidence of a leaked policy from the previous version before
    # unlinking that evidence. Require explicit settings authorization; the
    # browser gate verifies and restores this receipt before wallet operations.
    if args.gate in ('offer-registration', 'work-cycle') and args.authorize_settings_change:
        seed_interrupted_seller_policy_recovery(detail_path)
    detail_path.unlink(missing_ok=True)  # never reuse a prior PASS
    (detail_path.parent/('live-'+args.gate+'-observation.json')).unlink(missing_ok=True)
    report['gates'][args.gate] = {'status': 'IN_PROGRESS'}
    save(report, target)
    code, explanation = invoke_node(args.gate, detail_path, args.timeout, args.url,
                    _attempt=attempt,
                    authorize_signing=args.authorize_wallet_signing,
                    authorize_offer=args.authorize_worker_offer,
                    authorize_spend=args.authorize_captain_spend,
                    authorize_settings=args.authorize_settings_change,
                    fresh_disposable_wallet=(args.gate in ('wallet-msk', 'offer-registration', 'work-cycle')),
                    **({'marketplace_campaign': True} if args.marketplace_campaign else {}))
    try:
        evidence = json.loads(detail_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        evidence = None
    if args.marketplace_campaign and isinstance(evidence, dict):
        evidence['campaignGuardTests'] = campaign_tests
        save(evidence, detail_path)
    accepted, reason = verify_evidence(evidence, args.gate, require_canonical=True)
    if args.marketplace_campaign and accepted and not verify_marketplace_campaign(evidence):
        accepted, reason = False, 'campaign-postconditions-unverified'
    if code != 0 and accepted:
        accepted, reason = False, explanation
    status = 'PASS' if code == 0 and accepted else 'UNVERIFIED'
    if evidence is None:
        # Never report a browser-state/schema failure when Node did not write
        # evidence at all. Preserve a non-secret startup/preflight category.
        reason = explanation if explanation.startswith('node-') or explanation not in ('exited-0','exited-1') \
            else 'live-evidence-not-written'
        if not re.fullmatch(r'[A-Za-z0-9_ -]{1,150}', reason):
            reason = 'live-evidence-not-written'
    report['gates'][args.gate] = {'status': status,
                                 'lastVerifiedStage': safe_stage(evidence),
                                 'reason': reason if not accepted else 'verified-live-postconditions',
                                 'evidence': detail_path.name if evidence else None}
    complete = all(report['gates'][name]['status'] == 'PASS' for name in GATES)
    report['status'] = ('PASS_LIVE_FUNCTIONAL' if complete else
                        'PASS_LIVE_GATE' if status == 'PASS' else 'INCOMPLETE')
    # Four distinct real outcomes are required. Even a fully green live
    # profile only makes promotion eligible for review; it never cuts over.
    report['cutover']['status'] = 'ELIGIBLE_FOR_REVIEW' if complete else 'BLOCKED'
    report['cutover']['reason'] = ('all-four-live-gates-verified; manual-promotion-required'
                                   if complete else 'live-gates-incomplete')
    save(report, target)
    # Archive only evidence belonging to THIS invocation. Node captures the
    # browser and MetaMask before teardown; Python packages those images and
    # their structured receipts after the test, without changing its verdict.
    # A bundle failure never turns an UNVERIFIED operation into PASS.
    failure_bundle = None
    bundle_error = False
    if status != 'PASS':
        try:
            failure_bundle = build_failure_bundle(
                gate=args.gate, evidence_path=detail_path, report_path=target,
                evidence=evidence, reason=reason, process=explanation)
        except Exception:
            # Never echo path-bearing or browser-controlled exception text.
            bundle_error = True
    print('WORKER_LIVE_GATE', args.gate, status,
          'reason=' + (reason if not accepted else 'verified'),
          'stage=' + safe_stage(evidence),
          'error-class=' + (evidence.get('errorClass')
              if evidence and evidence.get('errorClass') in ('Error','TimeoutError','AssertionError','TypeError','UnknownError')
              else 'NOT_AVAILABLE'),
          'process=' + explanation, flush=True)
    if isinstance(evidence, dict):
        diagnostic = evidence.get('gatewayAuthentication')
        if isinstance(diagnostic, dict) and diagnostic.get('version') == 'gateway-auth-v1':
            checkpoint = diagnostic.get('checkpoint')
            if checkpoint not in ('disposable-context','authentication-page','trusted-https',
                    'anonymous-denied','challenge','proof-signature','authenticate',
                    'secure-cookie','authenticated-session'):
                checkpoint = 'unclassified'
            result = diagnostic.get('result')
            if result not in ('verified','context-not-disposable','trusted-https-failed',
                    'anonymous-denied-failed','challenge-failed','invalid-challenge',
                    'invalid-proof-size','invalid-proof','invalid-proof-length','authenticate-failed',
                    'secure-cookie-failed','authenticated-session-failed','timeout','invalid-json',
                    'ENOENT','EACCES','EPERM','ERR_CERT_AUTHORITY_INVALID',
                    'ERR_CERT_COMMON_NAME_INVALID','ERR_CERT_DATE_INVALID','ERR_CONNECTION_REFUSED',
                    'ERR_CONNECTION_RESET','ERR_NAME_NOT_RESOLVED','ERR_SSL_PROTOCOL_ERROR',
                    'ERR_ABORTED','ERR_TIMED_OUT'):
                result = 'unclassified'
            http = diagnostic.get('httpStatus')
            if type(http) is not int or not 100 <= http <= 599:
                http = 'none'
            print('WORKER_LIVE_GATEWAY_AUTH', 'checkpoint=' + checkpoint,
                  'result=' + result, 'http=' + str(http), flush=True)
    if args.gate == 'requester-enforcement' and isinstance(evidence, dict):
        for kind, evidence_field, version, allowed_results in (
            ('POLICY_READ', 'requesterPolicyReadDiagnostic', 'requester-policy-read-v1',
             ('saved-policy', 'unsaved-defaults', 'partial-defaults',
              'http-rejected', 'transport-failed', 'backend-refused',
              'invalid-settings-object', 'invalid-enabled-type', 'invalid-budget-type')),
            ('GUARD_VERIFY', 'requesterGuardDiagnostic', 'requester-guard-read-v1',
             ('verified', 'backend-refused', 'proof-incomplete', 'http-rejected', 'transport-failed')),
        ):
            diagnostic = evidence.get(evidence_field)
            if not isinstance(diagnostic, dict) or diagnostic.get('version') != version:
                continue
            http_status = diagnostic.get('httpStatus')
            if isinstance(http_status, bool) or not isinstance(http_status, int) or not 0 <= http_status <= 599:
                http_status = 0
            result = diagnostic.get('result')
            if result not in allowed_results:
                result = 'unclassified'
            print('WORKER_LIVE_REQUESTER_' + kind,
                  'http=' + str(http_status), 'result=' + result, flush=True)
    if failure_bundle:
        print('WORKER_LIVE_FAILURE_BUNDLE',
              'status=saved',
              'path=' + failure_bundle['path'],
              'files=' + str(failure_bundle['files']),
              'screenshots=' + str(failure_bundle['screenshots']),
              'missing=' + str(failure_bundle['missing']), flush=True)
    elif bundle_error:
        print('WORKER_LIVE_FAILURE_BUNDLE status=unavailable reason=packaging-error', flush=True)
    if evidence is None:
        print('WORKER_LIVE_NODE_EVIDENCE', 'status=not-written',
              'cause=' + reason, 'file=' + detail_path.name, flush=True)
    # Report the actual failure screenshots before the user has to inspect a
    # JSON receipt. Only fixed, local image names are accepted; never print a
    # path supplied by a browser page or an untrusted error message.
    if isinstance(evidence, dict) and evidence.get('ok') is not True:
        images = evidence.get('failureScreenshots')
        if not isinstance(images, dict) or images.get('version') != 'failure-screens-v1':
            print('WORKER_LIVE_FAILURE_SCREENSHOTS status=absent-or-outdated', flush=True)
        else:
            captures = images.get('captures')
            if not isinstance(captures, list):
                captures = []
            image_pattern = re.compile(
                r'live-(?:wallet-msk|offer-registration|work-cycle|requester-enforcement)-failure-[A-Za-z0-9_-]{6,}/'
                r'(?:desktop|worker|metamask-(?:home|notification|popup|sidepanel)-[1-6])\.png')
            for row in captures[:10]:
                if not isinstance(row, dict):
                    continue
                surface = row.get('surface')
                if surface not in ('desktop','worker','metamask','metamask-home',
                                   'metamask-notification','metamask-popup','metamask-sidepanel','storage'):
                    continue
                filename = row.get('file')
                saved = (row.get('status') == 'saved' and isinstance(filename, str)
                         and image_pattern.fullmatch(filename) is not None)
                path = detail_path.parent / filename if saved else None
                if path is not None and path.is_file():
                    print('WORKER_LIVE_FAILURE_SCREENSHOT', 'surface=' + surface,
                          'status=saved', 'path=' + str(path.resolve()), flush=True)
                else:
                    print('WORKER_LIVE_FAILURE_SCREENSHOT', 'surface=' + surface,
                          'status=unavailable', flush=True)
    # Event-time images are distinct from catch-handler images. In particular,
    # request-start and approval-target are captured WHILE signing is underway,
    # before the Worker has reset its UI following request.failed.
    if isinstance(evidence, dict) and safe_stage(evidence).startswith('MSK_') and evidence.get('ok') is not True:
        moments = evidence.get('mskMoments')
        if not isinstance(moments, list):
            print('WORKER_LIVE_MSK_MOMENT_SCREENSHOTS status=absent-or-outdated', flush=True)
        else:
            moment_pattern = re.compile(
                r'live-(?:wallet-msk|offer-registration|work-cycle)-moment-'
                r'(?:request-start|approval-target|request-failed|revoke-start|revoke-approval-target|revoke-failed)-[A-Za-z0-9_-]{6,}/'
                r'(?:desktop|worker|metamask-(?:home|notification|popup|sidepanel)-[1-4]|metamask-cdp-(?:home|notification|popup|sidepanel)-[1-5])\.png')
            for snapshot in moments[:6]:
                if not isinstance(snapshot, dict) or snapshot.get('version') != 'msk-moment-screens-v1':
                    continue
                phase = snapshot.get('phase')
                if phase not in ('request-start','approval-target','request-failed','revoke-start','revoke-approval-target','revoke-failed'):
                    continue
                for row in snapshot.get('captures', [])[:8] if isinstance(snapshot.get('captures'), list) else []:
                    if not isinstance(row, dict):
                        continue
                    surface = row.get('surface')
                    if surface not in ('desktop','worker','storage','metamask-home',
                                       'metamask-notification','metamask-popup','metamask-sidepanel','metamask-cdp-home',
                                       'metamask-cdp-notification','metamask-cdp-popup',
                                       'metamask-cdp-sidepanel'):
                        continue
                    filename = row.get('file')
                    saved = (row.get('status') == 'saved' and isinstance(filename, str)
                             and moment_pattern.fullmatch(filename) is not None)
                    path = detail_path.parent / filename if saved else None
                    if path is not None and path.is_file():
                        print('WORKER_LIVE_MSK_MOMENT_SCREENSHOT', 'phase=' + phase,
                              'surface=' + surface, 'status=saved',
                              'path=' + str(path.resolve()), flush=True)
                    else:
                        print('WORKER_LIVE_MSK_MOMENT_SCREENSHOT', 'phase=' + phase,
                              'surface=' + surface, 'status=unavailable', flush=True)
    # Verify and print both the selected extension URL AND the Worker URL.
    # All extension URLs have been reduced by Node to a tiny allowlist of
    # canonical home/unlock routes. Never print untrusted fragments/queries.
    if isinstance(evidence, dict):
        extension_url_pattern = re.compile(
            r'chrome-extension://[a-p]{32}/home\.html(?:#/|#/unlock|#/onboarding/unlock)')
        def safe_extension_url(value):
            return value if isinstance(value, str) and extension_url_pattern.fullmatch(value) else 'unverified'
        for checkpoint, key in (('before-unlock', 'metaMaskPreconnectUrl'),
                                ('after-unlock', 'metaMaskPreconnectAfterUnlock'),
                                ('on-failure', 'metaMaskPreconnectFailure')):
            snapshot = evidence.get(key)
            if not isinstance(snapshot, dict):
                continue
            count = snapshot.get('tabCount')
            count = str(min(max(count, 0), 99)) if type(count) is int else 'unknown'
            print('WORKER_LIVE_METAMASK_ACTIVE_URL',
                  'checkpoint=' + checkpoint,
                  'expected=' + ('home-or-unlock' if checkpoint == 'before-unlock'
                                 else safe_extension_url(snapshot.get('expectedUrl'))),
                  'actual=' + safe_extension_url(snapshot.get('actualUrl')),
                  'route=' + (snapshot.get('selectedRoute') if snapshot.get('selectedRoute') in
                     ('home-root','unlock','other-extension-route','none') else 'unverified'),
                  'visible=' + ('yes' if snapshot.get('visibility') == 'visible' else 'no'),
                  'focused=' + ('yes' if snapshot.get('focused') is True else 'no'),
                  'wallet-match=' + ('yes' if snapshot.get('walletIdentityMatched') is True else 'no'),
                  'tab-count=' + count,
                  flush=True)
            others = snapshot.get('otherHomeTabs')
            if isinstance(others, list):
                for tab in others[:4]:
                    if isinstance(tab, dict):
                        print('WORKER_LIVE_OTHER_EXTENSION_HOME_URL',
                              'checkpoint=' + checkpoint,
                              'actual=' + safe_extension_url(tab.get('url')),
                              'visible=' + ('yes' if tab.get('visible') is True else 'no'),
                              flush=True)
        state = evidence.get('workerActiveUrl')
        if isinstance(state, dict):
            print('WORKER_LIVE_WORKER_ACTIVE_URL',
                  'expected=' + DEFAULT_URL,
                  'actual=' + (DEFAULT_URL if state.get('actualUrl') == DEFAULT_URL else 'unverified'),
                  'route-match=' + ('yes' if state.get('routeMatched') is True else 'no'),
                  'visible=' + ('yes' if state.get('visible') is True else 'no'),
                  flush=True)
        reason = evidence.get('metaMaskPreconnectFailureReason')
        if reason in ('METAMASK_ACTIVE_URL_UNVERIFIED','METAMASK_HOME_IDENTITY_UNVERIFIED',
                      'METAMASK_HOME_ACCOUNT_MISMATCH','WORKER_ACTIVE_URL_UNVERIFIED',
                      'METAMASK_FOREGROUND_UNVERIFIED','METAMASK_UNLOCK_INCOMPLETE',
                      'METAMASK_UNLOCK_BUTTON_DISABLED','METAMASK_UNLOCK_PASSWORD_REJECTED',
                      'METAMASK_UNLOCK_OR_IDENTITY_UNVERIFIED'):
            print('WORKER_LIVE_METAMASK_PRECONNECT_FAILURE', 'reason='+reason,flush=True)
        progress = evidence.get('metaMaskUnlockProgress')
        if isinstance(progress, list):
            for item in progress[-4:]:
                if item in ('unlock-submitted','identity-verified'):
                    print('WORKER_LIVE_METAMASK_UNLOCK_PROGRESS', 'phase='+item,flush=True)
        state = evidence.get('metaMaskUnlockLastState')
        if state in ('no-extension-home','wallet-home-not-verified',
                     'unlock-field-transitioning','unlock-page-transitioning',
                     'unlock-submit-transitioning','unlock-submitted-awaiting-verified-home'):
            print('WORKER_LIVE_METAMASK_UNLOCK_STATE', 'state='+state,flush=True)
    if isinstance(evidence, dict) and safe_stage(evidence).startswith('MSK_') and evidence.get('ok') is not True:
        if evidence.get('mskSigningDiagnosticVersion') != 'msk-signing-v1':
            print('WORKER_LIVE_MSK_DIAGNOSTIC_VERSION_MISMATCH',
                  'expected=msk-signing-v1', 'actual=absent-or-outdated', flush=True)
        else:
            print('WORKER_LIVE_MSK_DIAGNOSTIC_VERSION', 'version=msk-signing-v1', flush=True)
    # Shared safe formatter: successful work cycles skip offer failure
    # diagnostics, but still report the Captain funding preflight below.
    def yn(value):
        return 'yes' if value is True else 'no' if value is False else 'unknown'

    # Offer and work-cycle registration share the same existing Worker bridge.
    # Report exact stage, seller-policy precondition, local POST and Hub result
    # without printing arbitrary backend/provider text or wallet identifiers.
    if args.gate in ('offer-registration','work-cycle') and status != 'PASS':
        offer = evidence.get('offerRegistration') if isinstance(evidence, dict) else None
        if evidence is None:
            print('WORKER_LIVE_OFFER_DIAGNOSTIC status=not-produced reason=no-node-evidence',
                  flush=True)
        elif offer is None and safe_stage(evidence) in ('BROWSER_LAUNCH','GATEWAY_AUTHENTICATION','NATIVE_ROUTE_LOAD','NATIVE_MCEL_MOUNTED','FA05_IDLE_BASELINE','EXTENSION_DISCOVERY'):
            print('WORKER_LIVE_OFFER_DIAGNOSTIC status=not-produced reason=offer-stage-not-reached', flush=True)
        elif not isinstance(offer, dict) or offer.get('version') != 'offer-registration-v3':
            print('WORKER_LIVE_OFFER_DIAGNOSTIC_VERSION_MISMATCH',
                  'expected=offer-registration-v3',
                  'actual=' + (offer.get('version') if isinstance(offer, dict) and
                    offer.get('version') in ('offer-registration-v1','offer-registration-v2')
                    else 'absent-or-outdated'), flush=True)
        else:
            allowed_causes = ('seller-disabled-settings-authorization-required',
                'register-button-not-ready','hub-registration-failed',
                'hub-acceptance-unverified','confirmation-missing-or-duplicate',
                'unexpected-confirmation','seller-not-enabled','marketplace-session-mismatch',
                'legacy-registration-bridge-missing','marketplace-operation-busy',
                'registration-not-acknowledged','wallet-hub-session-mismatch',
                'local-worker-post-rejected','offer-deferred-by-local-policy',
                'offer-sync-not-accepted','offer-sync-http-rejected',
                'offer-sync-transport-failed','offer-sync-request-not-observed',
                'offer-sync-response-not-observed',
                'offer-operation-unclassified','none')
            cause = offer.get('failure')
            if cause not in allowed_causes: cause = 'unclassified'
            allowed_statuses = ('not_submitted','submitting','accepted','failed','stale','unknown')
            registration = offer.get('hubRegistrationStatus')
            if registration not in allowed_statuses: registration = 'unknown'
            allowed_rejections = ('none','msk-authorization','hub-network-context',
                'ring-mismatch','wallet-auth','seller-policy','hub-connection',
                'pricing-or-credit','invalid-registration-payload',
                'hub-route-not-found','other-rejection')
            rejection = offer.get('apiRejection')
            if rejection not in allowed_rejections: rejection = 'unknown'
            allowed_details = ('not-msk-specific','browser-key-id-missing',
                'specified-key-not-active','private-cache-no-active-key',
                'key-chain-mismatch','other-msk-rejection',
                'hub-key-not-active','hub-key-expired','hub-key-lifetime-invalid',
                'hub-key-authorization-missing','hub-key-id-missing',
                'hub-unsupported-chain','hub-record-chain-mismatch',
                'hub-authorization-chain-mismatch','hub-key-wallet-mismatch',
                'hub-key-record-invalid','hub-wallet-invalid',
                'hub-auth-rejected-unclassified')
            detail = offer.get('apiRejectionDetail')
            if detail not in allowed_details: detail = 'unknown'
            http = offer.get('httpStatus')
            http = str(http) if type(http) is int and 100 <= http <= 599 else 'none'
            btn = offer.get('button') if isinstance(offer.get('button'),dict) else {}
            print('WORKER_LIVE_OFFER_REGISTRATION',
                  'stage=' + safe_stage(evidence), 'cause=' + cause,
                  'seller-enabled-before=' + yn(offer.get('sellerEnabledBefore')),
                  'seller-enabled-at-registration=' + yn(offer.get('sellerEnabledAtRegistration')),
                  'settings-authorized=' + yn(offer.get('settingsAuthorized')),
                  'settings-changed=' + yn(offer.get('settingsChanged')),
                  'availability-before=' + str(offer.get('availabilityModeBefore')) if offer.get('availabilityModeBefore') in ('totally_idle','ai_idle') else 'availability-before=unknown',
                  'availability-during=' + str(offer.get('availabilityModeAtRegistration')) if offer.get('availabilityModeAtRegistration') in ('totally_idle','ai_idle') else 'availability-during=unknown',
                  'availability-baseline=' + str(offer.get('availabilityModeBaseline')) if offer.get('availabilityModeBaseline') in ('totally_idle','ai_idle') else 'availability-baseline=unknown',
                  'availability-restored=' + yn(offer.get('availabilityRestored')),
                  'button-enabled=' + yn(btn.get('enabled')),
                  'confirmation-completed=' + yn(offer.get('confirmationCompleted')),
                  'request-seen=' + yn(offer.get('requestSeen')),
                  'response-seen=' + yn(offer.get('responseSeen')),
                  'prior-hub-status=' + (offer.get('priorHubStatus') if offer.get('priorHubStatus') in
                    ('unknown','not_submitted','submitting','accepted','failed','stale') else 'unknown'),
                  'ui-outcome=' + (offer.get('uiOutcome') if offer.get('uiOutcome') in
                    ('unknown','worker-registration-failed','worker-offer-pending',
                     'worker-offer-registered','not-observed','inspection-unavailable') else 'unknown'),
                  'offer-http=' + http,
                  'transport-failed=' + yn(offer.get('transportFailed')),
                  'hub-registration=' + registration,
                  'offer-sync-status=' + str(offer.get('syncStatus')) if offer.get('syncStatus') in ('accepted','deferred','failed','pending','unchanged','unknown') else 'offer-sync-status=unknown',
                  'deferred-reason=' + str(offer.get('deferredReason')) if offer.get('deferredReason') in ('none','unspecified','windows-not-idle','local-ai-not-idle','active-worker-job','availability-changed','other-policy') else 'deferred-reason=unknown',
                  'hub-receipt-verified=' + yn(offer.get('hubReceiptVerified')),
                  'signed-hub-registered=' + yn(offer.get('backendHubRegistered')),
                  'worker-identity-match=' + yn(offer.get('workerIdentityMatched')),
                  'hub-url-match=' + yn(offer.get('hubUrlMatched')),
                  'assigned-ring-match=' + yn(offer.get('assignedRingMatched')),
                  'worker-id-present=' + yn(offer.get('workerIdPresent')),
                  'api-rejection=' + rejection, 'api-detail=' + detail, flush=True)
            price = offer.get('priceTransition')
            if isinstance(price, dict) and price.get('version') == 'offer-price-transition-v1':
                def safe_rate(v):
                    return v if isinstance(v, str) and len(v) <= 32 and (
                        v in ('unknown','invalid','unavailable') or
                        re.fullmatch(r'\d+(?:\.\d{1,18})?',v)) else 'unknown'
                err = price.get('errorKind')
                if err not in ('none','form-value-reset','persistent-form-refresh','stale-confirmation',
                               'backend-postcondition-timeout','ui-timeout','other-save-error'):
                    err = 'unknown'
                observed_http = price.get('responseHttp')
                observed_http = (str(observed_http) if type(observed_http) is int and
                                 100 <= observed_http <= 599 else 'none')
                print('WORKER_LIVE_OFFER_PRICE_TRANSITION',
                      'expected=' + safe_rate(price.get('expectedRate')),
                      'input=' + safe_rate(price.get('formRate')),
                      'confirmation-price-match=' + yn(price.get('confirmationRateMatched')),
                      'confirmation-tokens-match=' + yn(price.get('confirmationTokensMatched')),
                      'request-seen=' + yn(price.get('requestSeen')),
                      'request-rate=' + safe_rate(price.get('requestRate')),
                      'http=' + observed_http,
                      'backend-rate=' + safe_rate(price.get('backendRate')),
                      'result=' + (price.get('operationResult') if price.get('operationResult') in
                                    ('verified','completed','refused','applying','unknown') else 'unknown'),
                      'edit-attempts=' + str(price.get('editAttempts')) if type(price.get('editAttempts')) is int and 0 <= price.get('editAttempts') <= 8 else 'edit-attempts=unknown',
                      'input-resets=' + str(price.get('inputResets')) if type(price.get('inputResets')) is int and 0 <= price.get('inputResets') <= 8 else 'input-resets=unknown',
                      'stale-confirmations=' + str(price.get('staleConfirmations')) if type(price.get('staleConfirmations')) is int and 0 <= price.get('staleConfirmations') <= 8 else 'stale-confirmations=unknown',
                      'error=' + err, flush=True)
                # Report only bounded scalar settings fields; never raw payloads.
                trace = price.get('writeTrace')
                if isinstance(trace, list):
                    for row in trace[:48]:
                        if not isinstance(row, dict):
                            continue
                        fields = row.get('fields')
                        allowed = {'sellerCreditsPerToken', 'sellerTargetTokens',
                                   'sellerEnabled', 'rentalEnabled',
                                   'sellerAvailabilityMode', 'full-replacement'}
                        fields = ','.join(f for f in fields if f in allowed) if isinstance(fields, list) else 'unknown'
                        http = row.get('http')
                        http = str(http) if type(http) is int and 100 <= http <= 599 else 'none'
                        print('WORKER_LIVE_OFFER_SETTINGS_WRITE',
                              'id=' + str(row.get('id')) if type(row.get('id')) is int and 0 < row['id'] <= 100 else 'id=unknown',
                              'ms=' + str(row.get('ms')) if type(row.get('ms')) is int and 0 <= row['ms'] < 1800000 else 'ms=unknown',
                              'fields=' + fields,
                              'request-rate=' + safe_rate(row.get('requestRate')),
                              'response-rate=' + safe_rate(row.get('responseRate')),
                              'http=' + http,
                              'response-ok=' + yn(row.get('responseOk')),
                              flush=True)
            transition = offer.get('policyTransition')
            if isinstance(transition, dict) and transition.get('version') == 'offer-policy-transition-v1':
                action = transition.get('lastAction')
                if action not in ('inspection','enable-seller','select-ai-idle','apply-policy','verified'):
                    action = 'unknown'
                failure = transition.get('errorKind')
                if failure not in ('none','duplicate-control','save-postcondition-timeout',
                                   'ui-timeout','ui-not-ready','backend-write-refused','other-policy-error'):
                    failure = 'unknown'
                controls = transition.get('controlsAtFailure')
                controls = controls if isinstance(controls, dict) else transition.get('controls')
                controls = controls if isinstance(controls, dict) else {}
                print('WORKER_LIVE_OFFER_POLICY_TRANSITION',
                      'last-action=' + action, 'error=' + failure,
                      'mode-control-present=' + yn(controls.get('modeControlPresent')),
                      'mode-disabled=' + yn(controls.get('modeDisabled')),
                      'apply-disabled=' + yn(controls.get('applyDisabled')),
                      'backend-mode=' + (transition.get('backendAfter', {}).get('availabilityMode')
                          if isinstance(transition.get('backendAfter'), dict) and
                             transition['backendAfter'].get('availabilityMode') in ('totally_idle','ai_idle')
                          else 'unknown'), flush=True)
            restoration = offer.get('restoration') if isinstance(offer.get('restoration'), dict) else {}
            if restoration:
                step = restoration.get('failedAt')
                if step not in ('none','policy','offer'): step = 'unknown'
                print('WORKER_LIVE_OFFER_RESTORATION',
                      'policy-attempted=' + yn(restoration.get('policyAttempted')),
                      'policy-verified=' + yn(restoration.get('policyVerified')),
                      'offer-attempted=' + yn(restoration.get('offerAttempted')),
                      'offer-verified=' + yn(restoration.get('offerVerified')),
                      'failure-step=' + step, flush=True)
    recovery = evidence.get('offerPolicyRecovery') if isinstance(evidence, dict) else None
    if args.gate in ('offer-registration', 'work-cycle') and isinstance(recovery, dict):
        expected_mode = recovery.get('expectedMode')
        observed_mode = recovery.get('observedMode')
        print('WORKER_LIVE_OFFER_POLICY_RECOVERY',
              'expected=' + (expected_mode if expected_mode in ('totally_idle','ai_idle') else 'unknown'),
              'observed=' + (observed_mode if observed_mode in ('totally_idle','ai_idle') else 'unknown'),
              'restored=' + ('yes' if recovery.get('restored') is True else 'no'),flush=True)
    # The Captain preflight emits a validated, redacted receipt even on
    # failure. Never print subprocess stdout/stderr, wallet identifiers or
    # unvalidated JSON fields from the browser evidence.
    if args.gate == 'work-cycle' and isinstance(evidence,dict):
        funding = evidence.get('captainFundingPreflight')
        if isinstance(funding,dict) and funding.get('version') == 'captain-funding-preflight-v1':
            allowed_reasons = ('none','invalid_price_ceiling','invalid_worker_price',
                'invalid_hub_credit_evidence','insufficient_credit_under_cumulative_cap',
                'testnet_identity_mismatch','testnet_ledger_unavailable',
                'captain_wallet_signing_not_authorized','testnet_hub_identity_unavailable',
                'testnet_hub_identity_mismatch','captain_msk_authorization_unavailable',
                'captain_configuration_unavailable','subprocess-timeout',
                'subprocess-error','subprocess-terminated','invalid-json','reserve-postfunding-unverified',
                'invalid-probe-contract','nonzero-exit','not-fundable')
            allowed_verdicts = ('existing_credits_sufficient','bounded_top_up_possible',
                'insufficient_credit_under_cumulative_cap','unknown')
            allowed_stderr = ('empty','operator-error','python-traceback',
                'argument-usage','other-text')
            def funding_amount(name):
                value = funding.get(name)
                return value if isinstance(value,str) and re.fullmatch(r'(?:0|[1-9][0-9]{0,39})',value) else 'unknown'
            exit_code = funding.get('processExit')
            print('WORKER_LIVE_CAPTAIN_FUNDING',
                  'verified=' + yn(funding.get('verified')),
                  'reason=' + (funding['reason'] if funding.get('reason') in allowed_reasons else 'unknown'),
                  'verdict=' + (funding['verdict'] if funding.get('verdict') in allowed_verdicts else 'unknown'),
                  'process-exit=' + (str(exit_code) if type(exit_code) is int and 0 <= exit_code <= 255 else 'unknown'),
                  'required-wei=' + funding_amount('requiredCreditWei'),
                  'available-wei=' + funding_amount('availableCreditWei'),
                  'completed-bridge-wei=' + funding_amount('bridgeCompletedCreditWei'),
                  'possible-top-up-wei=' + funding_amount('possibleTopUpCreditWei'),
                  'bridge-needed=' + yn(funding.get('bridgeFundingRequired')),
                  'stderr-shape=' + (funding['stderrKind'] if funding.get('stderrKind') in allowed_stderr else 'unknown'),
                  flush=True)
        elif safe_stage(evidence)=='CAPTAIN_FUNDING_PREFLIGHT':
            print('WORKER_LIVE_CAPTAIN_FUNDING status=missing-or-outdated-evidence',flush=True)
        reserve = evidence.get('captainReserveReplenishment')
        if isinstance(reserve, dict):
            status_value = reserve.get('status')
            print('WORKER_LIVE_CAPTAIN_RESERVE',
                  'status=' + (status_value if status_value in ('not-needed','not-attempted','attempted',
                      'funded','already_funded','unverified') else 'unknown'),
                  flush=True)
    if args.gate in ('offer-registration','work-cycle') and status != 'PASS':
        moments = evidence.get('offerMoments') if isinstance(evidence,dict) else None
        if isinstance(moments,list):
            pattern = re.compile(
                r'live-(?:offer-registration|work-cycle)-moment-'
                r'(?:offer-confirmed|offer-http-failed|offer-hub-failed|policy-before|policy-failed|offer-price-failed)-[A-Za-z0-9_-]{6,}/'
                r'(?:desktop|worker|metamask-(?:home|notification|popup|sidepanel)-[1-4]|'
                r'metamask-cdp-(?:home|notification|popup|sidepanel)-[1-5])\.png')
            for moment in moments[:10]:
                if not isinstance(moment,dict) or moment.get('version') != 'offer-moment-screens-v1':
                    continue
                phase=moment.get('phase')
                if phase not in ('offer-confirmed','offer-http-failed','offer-hub-failed','policy-before','policy-failed','offer-price-failed'):
                    continue
                captures=moment.get('captures')
                for shot in (captures[:10] if isinstance(captures,list) else []):
                    if not isinstance(shot,dict): continue
                    surface=shot.get('surface')
                    if surface not in ('desktop','worker','metamask-home','metamask-notification',
                                      'metamask-popup','metamask-sidepanel','metamask-cdp-home',
                                      'metamask-cdp-notification','metamask-cdp-popup',
                                      'metamask-cdp-sidepanel'): continue
                    path=shot.get('file')
                    if shot.get('status')!='saved' or not isinstance(path,str) or not pattern.fullmatch(path):
                        continue
                    absolute=detail_path.parent/path
                    if absolute.is_file():
                        print('WORKER_LIVE_OFFER_MOMENT_SCREENSHOT', 'phase='+phase,
                              'surface='+surface,'path='+str(absolute.resolve()),flush=True)
    # Report MSK signing failures by the operation that actually failed.
    # All text is categorical; do not echo raw MetaMask, request or console data.
    if isinstance(evidence, dict) and isinstance(evidence.get('mskSigning'), dict):
        signing = evidence['mskSigning']
        stage = safe_stage(evidence)
        if stage.startswith('MSK_') and evidence.get('ok') is not True:
            code = evidence.get('mskFailureCode')
            if not isinstance(code, str) or not re.fullmatch(r'[a-z-]{3,84}', code):
                code = 'unclassified'
            status = evidence.get('mskUiState')
            status = status if isinstance(status, dict) else {}
            category = status.get('status') if status.get('status') in (
                'awaiting-signature','hub-request-pending','request-failed','issued',
                'signer-missing','active-key-blocked','wallet-not-connected',
                'inspection-unavailable','other') else 'unknown'
            api = signing.get('apiStatus')
            http = str(api) if type(api) is int and 100 <= api <= 599 else 'none'
            print('WORKER_LIVE_MSK_SIGNING',
                  'stage=' + stage,
                  'cause=' + code,
                  'click=' + ('yes' if signing.get('clicked') is True else 'no'),
                  'approved=' + ('yes' if signing.get('approved') is True else 'no'),
                  'hub-verified=' + ('yes' if signing.get('hubVerified') is True else 'no'),
                  'ui=' + category,
                  'api-http=' + http,
                  'api-transport-failed=' + ('yes' if signing.get('apiRequestFailed') is True else 'no'),
                  flush=True)
            button = signing.get('buttonBefore')
            if isinstance(button, dict):
                count = button.get('count')
                count = str(min(max(count, 0), 99)) if type(count) is int else 'unknown'
                print('WORKER_LIVE_MSK_BUTTON', 'count=' + count,
                      'enabled=' + ('yes' if button.get('enabled') is True else 'no'),
                      'visible=' + ('yes' if button.get('visible') is True else 'no'),
                      flush=True)
            for event in signing.get('events', [])[-16:] if isinstance(signing.get('events'), list) else []:
                if event in ('request.start','request.blocked','request.ignored',
                             'signature.created','hub.response','request.failed'):
                    print('WORKER_LIVE_MSK_EVENT','type='+event,flush=True)
            for event in signing.get('approvalProgress', [])[-16:] if isinstance(signing.get('approvalProgress'), list) else []:
                if isinstance(event, str) and (
                        re.fullmatch(r'msk\.(?:target\.(?:home|approval|none)|inspect\.[a-z-]{1,60}|cdp\.(?:unavailable|target-unavailable))',event)
                        or event in ('metamask.msk-signature','metamask.msk-revocation-signature')):
                    print('WORKER_LIVE_MSK_APPROVAL','phase='+event,flush=True)
    # Revocation is a distinct signed Hub operation. Report its own HTTP and
    # state evidence; the issuance HTTP status must not masquerade as proof.
    if safe_stage(evidence).startswith('MSK_REVOCATION') and not (
            isinstance(evidence, dict) and
            isinstance(evidence.get('mskRevocation'), dict)):
        print('WORKER_LIVE_MSK_REVOCATION_VERSION_MISMATCH',
              'expected=msk-revocation-v1', 'actual=absent-or-outdated', flush=True)
    if isinstance(evidence, dict) and isinstance(evidence.get('mskRevocation'), dict):
        rev = evidence['mskRevocation']
        if rev.get('version') != 'msk-revocation-v1':
            print('WORKER_LIVE_MSK_REVOCATION_VERSION_MISMATCH', flush=True)
        else:
            http = rev.get('httpStatus')
            http = str(http) if type(http) is int and 100 <= http <= 599 else 'none'
            allowed = ('context-unverified','response-missing','http-rejected','hub-unverified',
                       'ui-still-active','approval-failed','click-failed','unclassified')
            failure = rev.get('failure') if rev.get('failure') in allowed else 'none'
            reason = rev.get('rejectionCategory')
            allowed_reasons = ('hub-cluster-mismatch','signed-intent-mismatch',
                               'wallet-owner-mismatch','key-not-active',
                               'hub-unverified','signed-intent-expired',
                               'signature-rejected','hub-unreachable',
                               'hub-http-5xx','hub-http-4xx','local-api-rejected',
                               'unclassified')
            reason = reason if reason in allowed_reasons else 'none'
            print('WORKER_LIVE_MSK_REVOCATION',
                  'stage=' + safe_stage(evidence),
                  'cause=' + failure,
                  'click=' + ('yes' if rev.get('click') is True else 'no'),
                  'approved=' + ('yes' if rev.get('approval') is True else 'no'),
                  'request-seen=' + ('yes' if rev.get('requestSeen') is True else 'no'),
                  'http=' + http,
                  'transport-failed=' + ('yes' if rev.get('requestTransportFailed') is True else 'no'),
                  'local-ok=' + ('yes' if rev.get('localOk') is True else 'no' if rev.get('localOk') is False else 'unknown'),
                  'hub-ok=' + ('yes' if rev.get('hubOk') is True else 'no' if rev.get('hubOk') is False else 'unknown'),
                  'revoked=' + ('yes' if rev.get('revoked') is True else 'no' if rev.get('revoked') is False else 'unknown'),
                  'ui-verified=' + ('yes' if rev.get('uiVerified') is True else 'no'),
                  'api-rejection=' + reason,
                  flush=True)
            # This is already reduced by safeMskApiRejection in the browser;
            # redact again at the reporting boundary. Never print raw HTTP
            # response bodies or signing material in acceptance output.
            detail = rev.get('rejectionDetail')
            if isinstance(detail, str) and detail:
                detail = re.sub(r'0x[0-9a-fA-F]{12,}', '[hex-redacted]', detail)
                detail = re.sub(r'https?://[^\s\"\']+', '[url-redacted]', detail)
                detail = re.sub(r'\b[A-Fa-f0-9]{64,}\b', '[hex-redacted]', detail)
                if re.search(r'(?i)mnemonic|seed[ _-]?phrase|recovery[ _-]?phrase|private[ _-]?key|password|authorization|bearer|access[ _-]?token|signature\s*[:=]|signed_request\s*[:=]', detail):
                    detail = 'sensitive-error-detail-redacted'
                detail = re.sub(r'[\x00-\x1f\x7f]', ' ', detail).strip()[:300]
                print('WORKER_LIVE_MSK_REVOCATION_ERROR',
                      'detail=' + json.dumps(detail, ensure_ascii=True), flush=True)
            ui = rev.get('uiState')
            if isinstance(ui, dict):
                outcome = ui.get('workerOutcome')
                if outcome not in ('worker-revoke-failed','worker-revoked','wallet-state','other','inspection-unavailable'):
                    outcome = 'unverified'
                print('WORKER_LIVE_MSK_REVOCATION_UI',
                      'key-active=' + ('yes' if ui.get('keyActive') is True else 'no'),
                      'key-inactive=' + ('yes' if ui.get('keyInactive') is True else 'no'),
                      'worker-outcome=' + outcome,flush=True)
    if isinstance(evidence, dict) and isinstance(evidence.get('mskSigning'), dict):
        events = evidence['mskSigning'].get('events')
        if isinstance(events, list):
            for event in events[-18:]:
                if event in ('revoke.start','revoke.signature.created',
                             'revoke.local.response','revoke.hub.verified','revoke.failed'):
                    print('WORKER_LIVE_MSK_REVOCATION_EVENT','type='+event,flush=True)
    # Print a fixed, versioned diagnostics marker. An old JavaScript harness
    # paired with this Python reporter must be detected instead of silently
    # repeating the same three-line failure after an allegedly applied patch.
    if safe_stage(evidence) in ('WALLET_CONTEXT_REFRESH','WALLET_PANEL_READY','WALLET_CONNECT'):
        version = evidence.get('diagnosticVersion') if isinstance(evidence, dict) else None
        if version != 'wallet-connect-v3':
            print('WORKER_LIVE_DIAGNOSTIC_VERSION_MISMATCH',
                  'expected=wallet-connect-v3', 'actual=absent-or-outdated', flush=True)
        else:
            missing = [name for name in ('walletConnectState','walletConnectTimeline',
                       'walletBackendSession','walletConnectProgress','walletEarlyEvents')
                       if not isinstance(evidence.get(name), (dict, list))]
            print('WORKER_LIVE_DIAGNOSTIC_VERSION', 'version=wallet-connect-v3',
                  'evidence=' + ('complete' if not missing else 'incomplete'),
                  'missing-fields=' + (','.join(missing) if missing else 'none'),flush=True)
    # A bounded diagnosis makes the failed wallet stage actionable without
    # exposing raw extension text, wallet state, or browser exception payloads.
    failure = evidence.get('walletConnectFailure') if isinstance(evidence, dict) else None
    if isinstance(failure, str) and re.fullmatch(r'[A-Z_]{3,72}', failure):
        state = evidence.get('walletConnectState')
        safe = state if isinstance(state, dict) else {}
        events = evidence.get('walletConnectEvents')
        last_event = events[-1] if isinstance(events, list) and events else ''
        if not isinstance(last_event, str) or not re.fullmatch(r'connect\.[A-Za-z0-9_.-]{1,96}', last_event):
            last_event = 'none'
        print('WORKER_LIVE_WALLET_CONNECT_DIAGNOSTIC',
              'reason=' + failure,
              'last-event=' + last_event,
              'panel=' + ('visible' if safe.get('panelVisible') is True else 'not-visible'),
              'button=' + ('present' if safe.get('buttonPresent') is True else 'missing'),
              'handler=' + ('bound' if safe.get('handlerBound') is True else 'unbound'),
              'disabled=' + ('yes' if safe.get('disabled') is True else 'no'),
              'hub-choice=' + (safe.get('hubChoice') if safe.get('hubChoice') in
                  ('none', 'mainnet', 'testnet', 'test', 'dev', 'slh') else 'unverified'),
              flush=True)
        # Print a bounded categorical trace of *when* the control was disabled
        # and which real Worker/MetaMask transition was observed. A post-failure
        # disabled button alone is not evidence of a pre-click disabled state.
        progress = evidence.get('walletConnectProgress')
        if isinstance(progress, list):
            for item in progress[-32:]:
                if isinstance(item, str) and re.fullmatch(
                        r'(?:worker\.(?:status\.|connect\.)?[A-Za-z0-9_.-]{1,96}|metamask\.(?:network-add|network-switch|account-connect|account-select))', item):
                    print('WORKER_LIVE_WALLET_PROGRESS', 'phase=' + item, flush=True)
        early = evidence.get('walletEarlyEvents')
        if isinstance(early, list):
            for item in early[-24:]:
                if isinstance(item, str) and re.fullmatch(
                        r'(?:connect|provider\.(?:hydrate|refresh|accountsChanged|chainChanged))\.[A-Za-z0-9_.-]{1,96}', item):
                    print('WORKER_LIVE_WALLET_EVENT', 'type=' + item, flush=True)
        timeline = evidence.get('walletConnectTimeline')
        if isinstance(timeline, list):
            for row in timeline[-35:]:
                if not isinstance(row, dict) or row.get('kind') not in ('start','mutation','end'):
                    continue
                state = row.get('state')
                if not isinstance(state, dict):
                    continue
                ms = row.get('elapsedMs')
                ms = ms if isinstance(ms, int) and 0 <= ms <= 600000 else 0
                def enum(value, allowed):
                    return value if value in allowed else 'unverified'
                print('WORKER_LIVE_WALLET_STATE',
                      't-ms=' + str(ms),
                      'when=' + row['kind'],
                      'button=' + enum(state.get('button'), ('idle','hydrating','requesting','finalizing','connected','other')),
                      'disabled=' + ('yes' if state.get('disabled') is True else 'no'),
                      'busy=' + ('yes' if state.get('busy') is True else 'no'),
                      'bound=' + ('yes' if state.get('handlerBound') is True else 'no'),
                      'context-verified=' + ('yes' if state.get('contextVerified') is True else 'no'),
                      'status=' + enum(state.get('status'),
                                      ('none','network-preflight','network-update-requested','rpc-ready',
                                       'rpc-backoff','network-switch-requested','account-requested',
                                       'account-approved','finalizing','connected','connect-failed','other')),
                      flush=True)
        faults = evidence.get('walletBrowserFaults')
        if isinstance(faults, list):
            for value in faults[-20:]:
                if value in ('TypeError','ReferenceError','SyntaxError','RangeError','Error','OtherError'):
                    print('WORKER_LIVE_BROWSER_FAULT', 'class=' + value, flush=True)
        network = evidence.get('walletBrowserNetworkFailures')
        if isinstance(network, list):
            for value in network[-20:]:
                if value in ('worker-api:transport','worker-api:4xx','worker-api:5xx',
                             'worker-app:transport','worker-app:4xx','worker-app:5xx'):
                    print('WORKER_LIVE_BROWSER_REQUEST_FAILURE', 'kind=' + value, flush=True)
        backend = evidence.get('walletBackendSession')
        if isinstance(backend, dict):
            print('WORKER_LIVE_WALLET_BACKEND',
                  'http-ok=' + ('yes' if backend.get('httpOk') is True else 'no'),
                  'selected=' + (backend.get('selectedNetwork') if backend.get('selectedNetwork') in
                                  ('none','mainnet','testnet','test','dev','slh') else 'unverified'),
                  'status=' + (backend.get('status') if backend.get('status') in
                                ('connected','disconnected','connecting','failed') else 'unverified'),
                  'ring=' + (backend.get('ring') if backend.get('ring') in ('1','2','3') else 'unverified'),
                  flush=True)
        extension = evidence.get('walletExtension')
        if isinstance(extension, dict):
            pages = extension.get('pageStates') if isinstance(extension.get('pageStates'), list) else []
            targets = extension.get('targets') if isinstance(extension.get('targets'), list) else []
            print('WORKER_LIVE_METAMASK_TARGETS',
                  'pages=' + str(min(len(pages),12)), 'cdp-targets=' + str(min(len(targets),12)), flush=True)
            for index, item in enumerate(pages[:12]):
                if not isinstance(item, dict):
                    continue
                kind = item.get('kind') if item.get('kind') in (
                    'notification','sidepanel','popup','home','other-extension') else 'other-extension'
                print('WORKER_LIVE_METAMASK_PAGE', 'index=' + str(index), 'kind=' + kind,
                      'network-add=' + ('yes' if item.get('networkAdd') is True else 'no'),
                      'network-switch=' + ('yes' if item.get('networkSwitch') is True else 'no'),
                      'account-connect=' + ('yes' if item.get('accountConnect') is True else 'no'),
                      'origin-matched=' + ('yes' if item.get('originMatched') is True else 'no'),
                      'rpc-matched=' + ('yes' if item.get('rpcMatched') is True else 'no'), flush=True)
            for index, item in enumerate(targets[:12]):
                if not isinstance(item, dict):
                    continue
                kind = item.get('kind') if item.get('kind') in (
                    'notification','sidepanel','popup','home','other-extension') else 'other-extension'
                typ = item.get('type') if item.get('type') in (
                    'page','other','background_page','service_worker') else 'other'
                print('WORKER_LIVE_METAMASK_TARGET', 'index=' + str(index),
                      'kind=' + kind, 'type=' + typ, flush=True)
    print('WORKER_LIVE_FUNCTIONAL', report['status'], 'target=canonical-worker', flush=True)
    return 0 if status == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
