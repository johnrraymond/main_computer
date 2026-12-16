#!/usr/bin/env python3
"""Repository-wide MCEL app-truth audit and CI gate.

The browser-side ``McelAppTruthGate`` remains the authority for app truth.
This CLI loads the same registries and truth gate under Node, supplies optional
runtime and acceptance evidence, writes deterministic JSON/Markdown reports,
and optionally enforces only declared policy violations.

Typical usage from the repository root::

    python main_computer/mcel_truth_audit.py

    python main_computer/mcel_truth_audit.py \
      --runtime-evidence runtime/reports/flog/mcel-runtime/mcel-runtime-flog-report.json \
      --check

    python main_computer/mcel_truth_audit.py --release-gate

``--check`` fails on truth-gate findings explicitly marked blocking. Missing or
stale proof remains visible but non-blocking unless opt-in evidence policies
are enabled. ``--release-gate`` requires fresh canonical functional acceptance
bound to the exact repository source fingerprint. FLOG is excluded from that
decision. Standalone portable promotion is separately qualified. App/scenario-scoped reports remain diagnostic inputs and cannot
silently replace repository-wide proof.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import select
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

try:
    from .mcel_evidence_provenance import (
        build_repository_provenance,
        compare_repository_provenance,
        extract_repository_provenance,
    )
except ImportError:  # Direct script execution from the repository root.
    root = str(Path(__file__).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)
    from main_computer.mcel_evidence_provenance import (
        build_repository_provenance,
        compare_repository_provenance,
        extract_repository_provenance,
    )


REPORT_SCHEMA = "mcel-repository-truth-audit-v1"
REPORT_VERSION = "mcel-repository-truth-audit-v1"
APPLICATION_REPORT_SCHEMA = "mcel-application-truth-audit-v1"
DEFAULT_MAX_EVIDENCE_AGE_HOURS = 7 * 24
DEFAULT_PORTABLE_CERTIFICATE = Path("runtime/reports/mcel-portable/mcel-portable-certification.json")
DEFAULT_OUTPUT_DIR = Path("runtime/reports/mcel-truth-audit")
DEFAULT_RUNTIME_EVIDENCE = Path(
    "runtime/reports/flog/mcel-runtime/mcel-runtime-flog-report.json"
)
DEFAULT_ACCEPTANCE_EVIDENCE = Path(
    "runtime/reports/mcel-acceptance/mcel-acceptance-report.json"
)
PACKAGE_PROOF_ROOT = Path("runtime/reports/mcel-app-proof/apps")
PACKAGE_APPS = ("calculator", "code-editor")
HOST_BOUND_SEMANTIC_ROOT = Path("runtime/reports/mcel-host-bound-semantic/apps")
HOST_BOUND_SEMANTIC_SCHEMA = "mcel.host-bound-semantic-execution-witness.v1"
BINDING_APPS = ("file-explorer", "git-tools", "mcel-lab", "website-builder")
RUNTIME_EVIDENCE_SEARCH_ROOT = Path("runtime/reports/flog")
ACCEPTANCE_EVIDENCE_SEARCH_ROOT = Path("runtime/reports/mcel-acceptance")
RUNTIME_EVIDENCE_SCHEMAS = frozenset({"mcel-runtime-flog-report-v2"})
ACCEPTANCE_EVIDENCE_SCHEMAS = frozenset({"mcel-acceptance-evidence-report-v1"})

CORE_SCRIPT_NAMES = (
    "mcel-requirements-registry.js",
    "mcel-domain-adapter-registry.js",
    "mcel-app-surface-registry.js",
    "mcel-epistemic-status.js",
    "mcel-observation-bundle.js",
    "mcel-app-truth-gate.js",
    "mcel-semantic-adapter-toolkit.js",
)

DECLARED_LEVELS = ("legacy", "runtime-baseline", "semantic-runtime")


class McelTruthAuditError(RuntimeError):
    """Raised when the repository truth audit cannot produce trustworthy output."""


@dataclass(frozen=True)
class EvidenceInput:
    """Loaded evidence plus report-safe source metadata."""

    value: Any
    metadata: dict[str, Any]


NODE_TRUTH_BRIDGE = r"""
const fs = require("fs");
const vm = require("vm");

function readInput() {
  const text = fs.readFileSync(0, "utf8");
  return text.trim() ? JSON.parse(text) : {};
}

function safeMessage(error) {
  return String(error && error.message ? error.message : error || "unknown error");
}

const input = readInput();
const sandbox = {
  setTimeout,
  clearTimeout,
  URL,
  URLSearchParams,
  TextEncoder,
  TextDecoder
};
sandbox.console = {
  log() {},
  info() {},
  warn() {},
  error(...args) {
    process.stderr.write(args.map(String).join(" ") + "\n");
  }
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
sandbox.location = {
  href: "http://127.0.0.1/",
  origin: "http://127.0.0.1/"
};
sandbox.localStorage = {
  getItem() { return null; },
  setItem() {},
  removeItem() {}
};
sandbox.fetch = async function unavailableFetch() {
  throw new Error("Network access is unavailable during the repository truth audit.");
};

vm.createContext(sandbox);

function loadRequired(path) {
  vm.runInContext(fs.readFileSync(path, "utf8"), sandbox, {filename: path});
}

const diagnostics = [];
for (const path of input.coreScripts || []) {
  loadRequired(path);
  diagnostics.push({kind: "core-authority", path, status: "loaded"});
}

for (const path of input.adapterScripts || []) {
  try {
    loadRequired(path);
    diagnostics.push({kind: "domain-adapter", path, status: "loaded"});
  } catch (error) {
    diagnostics.push({
      kind: "domain-adapter",
      path,
      status: "failed",
      error: {
        name: String(error && error.name ? error.name : "Error"),
        message: safeMessage(error)
      }
    });
  }
}

const authorities = {
  requirementsRegistry: Boolean(sandbox.McelRequirementsRegistry),
  domainAdapterRegistry: Boolean(sandbox.McelDomainAdapterRegistry),
  appSurfaceRegistry: Boolean(sandbox.McelAppSurfaceRegistry),
  appTruthGate: Boolean(sandbox.McelAppTruthGate)
};
if (Object.values(authorities).some((present) => !present)) {
  throw new Error("One or more required MCEL truth authorities failed to load.");
}

// Do not promote package proof or browser binding evidence unless Python's
// source and artifact checks admitted it. The real truth gate still decides.
const originalRegistry = sandbox.McelDomainAdapterRegistry;
const admittedPackage = input.packageProofs || {};
const admittedHostBound = input.hostBoundSemanticProofs || {};
const admittedBindings = input.browserBindings || {};
const admittedNative = input.nativeOperationalProofs || {};
const adapterRegistry = {
  REGISTRY_VERSION: originalRegistry.REGISTRY_VERSION,
  AUTHORITY: originalRegistry.AUTHORITY,
  listAdapters() {
    return [...originalRegistry.listAdapters(), ...Object.keys(admittedPackage).map(appId => ({
      appId, adapterId: admittedPackage[appId].adapterId
    })), ...Object.keys(admittedHostBound).map(appId => ({
      appId, adapterId: admittedHostBound[appId].adapterId
    })), ...Object.keys(admittedNative).filter(appId => admittedNative[appId].readiness).map(appId => ({
      appId, adapterId: admittedNative[appId].readiness.adapterId
    }))];
  },
  evaluateAdapterReadiness(appId) {
    const base = originalRegistry.evaluateAdapterReadiness(appId);
    const pkg = admittedPackage[appId];
    const host = admittedHostBound[appId];
    const native = admittedNative[appId];
    // Native proof is admitted only by the repository audit, never by a
    // mounted DOM or an adapter's own readiness assertion. Do not resurrect a
    // retired adapter; the readiness object is an audit-only evidence view.
    if (native?.schema === "mcel.native-operational-admission.v1" && native.appId === appId &&
        native.nativeEffectsVerified === true && native.readiness &&
        ["admitted", "requirements-reconciliation-required"].includes(native.status)) {
      return {...native.readiness, appId,
        authority: input.appId ? "admitted-application-native-operational-evidence" :
          "admitted-canonical-native-operational-evidence"};
    }
    // Host-bound generated adapters are not retired DOM domain adapters.
    // Only Python's independently admitted, source-bound effect witness can
    // supply readiness to the unchanged canonical JavaScript truth gate.
    if (host && !base.registryAdapterPresent && host.appId === appId &&
        host.verifiedOperationalIntents === true && host.proofScope === "complete-host-bound-intent-and-effect-evidence") {
      return {...host.readiness, registryAdapterPresent: true, appId,
        authority: "admitted-host-bound-generated-adapter-operational-evidence"};
    }
    if (pkg && !base.registryAdapterPresent && pkg.appId === appId &&
        pkg.truthStatus === "semantic-runtime-proven" && pkg.semanticRuntimeProven === true) {
      return {...pkg.readiness, registryAdapterPresent: true, appId,
        authority: "independently-admitted-mcel-package-proof"};
    }
    const witness = admittedBindings[appId];
    if (!witness || !base.registryAdapterPresent || !base.fullApplicationSemanticReady ||
        base.adapterId !== witness.adapterId || base.adapterVersion !== witness.adapterVersion ||
        !base.intentCoverageReady || !base.intentCoverageAuditReady ||
        base.executableIntentCount !== witness.executableIntentCount) return base;
    const expected = (base.intentCoverage?.entries || []).filter(x => x.status === "executable")
      .map(x => x.intentId).sort();
    const coverage = witness.runtimeBindingCoverage || {};
    const required = Array.isArray(coverage.requiredIntentIds) ? [...coverage.requiredIntentIds].sort() : [];
    const entries = Array.isArray(coverage.entries) ? coverage.entries : [];
    const reported = entries.map(x => x.intentId).sort();
    if (JSON.stringify(expected) !== JSON.stringify(required) ||
        JSON.stringify(expected) !== JSON.stringify(reported) ||
        !expected.length || coverage.verificationMode !== "derived-runtime-binding-audit" ||
        coverage.verification?.passed !== true || coverage.runtimeBindingReady !== true ||
        !entries.every(x => x.runtimeBound === true &&
          ["runtime-bound", "adapter-local"].includes(x.status) &&
          typeof x.bindingSource === "string" && x.bindingSource.trim())) return base;
    return {...base, runtimeBindingCoverageAvailable: true, runtimeBindingAuditReady: true,
      runtimeBindingReady: true, operationalSemanticRuntimeReady: true,
      runtimeBoundIntentCount: expected.length, adapterLocalIntentCount: entries.filter(x => x.status === "adapter-local").length,
      unboundIntentCount: 0, unboundIntentIds: [], runtimeBindingCoverage: coverage,
      runtimeBindingCoverageValidation: witness.runtimeBindingCoverageValidation};
  }
};
const options = {
  requirementsRegistry: sandbox.McelRequirementsRegistry,
  domainAdapterRegistry: adapterRegistry,
  appSurfaceRegistry: sandbox.McelAppSurfaceRegistry,
  runtimeEvidence: input.runtimeEvidence || null,
  acceptanceEvidence: input.acceptanceEvidence || null,
  now: input.now,
  maxEvidenceAgeMs: input.maxEvidenceAgeMs
};
const gate = sandbox.McelAppTruthGate;
let truthSnapshot;
if (input.appId) {
  const app = gate.evaluateAppTruth(input.appId, options);
  const findingCounts = {};
  for (const code of app.findingCodes) findingCounts[code] = (findingCounts[code] || 0) + 1;
  truthSnapshot = {schema: gate.SNAPSHOT_SCHEMA, contractVersion: gate.CONTRACT_VERSION,
    generatedAt: app.generatedAt, appCount: 1, appIds: [app.appId],
    statusCounts: {[app.overallStatus]: 1}, findingCounts, apps: [app]};
} else {
  truthSnapshot = gate.buildTruthSnapshot(options);
}

process.stdout.write(JSON.stringify({
  truthSnapshot,
  loaderDiagnostics: diagnostics,
  authorities
}));
"""


def repo_root_from_script() -> Path:
    return Path(__file__).resolve().parents[1]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _safe_string(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _safe_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _safe_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_path(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _repo_display_path(path: Path, repo: Path) -> str:
    try:
        return path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def _resolve_repo_path(path: Path, repo: Path) -> Path:
    return path if path.is_absolute() else repo / path


def _parse_timestamp(value: Any) -> float:
    text = _safe_string(value)
    if not text:
        return 0.0
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return datetime.fromisoformat(normalized).timestamp()
    except ValueError:
        return 0.0


def _matches_evidence_schema(value: Any, *, label: str) -> bool:
    if not isinstance(value, Mapping):
        return False
    schema = _safe_string(value.get("schema") or value.get("reportSchema")).lower()
    if label == "runtime":
        return schema in RUNTIME_EVIDENCE_SCHEMAS
    return schema in ACCEPTANCE_EVIDENCE_SCHEMAS


def _declared_evidence_scope(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        return {}
    scope = value.get("evidenceScope")
    return dict(scope) if isinstance(scope, Mapping) else {}


def evidence_scope_metadata(
    *,
    value: Any,
    resolved_path: Path,
    repo: Path,
    label: str,
) -> dict[str, Any]:
    declared = _declared_evidence_scope(value)
    canonical_path = (
        DEFAULT_RUNTIME_EVIDENCE if label == "runtime" else DEFAULT_ACCEPTANCE_EVIDENCE
    )
    at_canonical_path = resolved_path.resolve() == _resolve_repo_path(canonical_path, repo).resolve()
    if declared:
        canonical = declared.get("canonical") is True
        return {
            **declared,
            "status": "canonical" if canonical else "partial",
            "canonical": canonical,
            "atCanonicalPath": at_canonical_path,
            "declared": True,
        }
    return {
        "schema": "",
        "kind": "legacy-unspecified",
        "status": "legacy-canonical" if at_canonical_path else "unspecified",
        "canonical": at_canonical_path,
        "selectedApps": [],
        "selectedScenarioIds": [],
        "coveredApps": [],
        "coveredScenarioIds": [],
        "atCanonicalPath": at_canonical_path,
        "declared": False,
    }


def evidence_freshness(
    metadata: Mapping[str, Any],
    *,
    now: str,
    max_age_hours: float,
) -> dict[str, Any]:
    if metadata.get("present") is not True:
        return {"status": "absent", "fresh": False, "ageHours": None}
    generated_at = _safe_string(metadata.get("generatedAt"))
    generated = _parse_timestamp(generated_at)
    current = _parse_timestamp(now)
    if not generated or not current:
        return {
            "status": "unknown",
            "fresh": False,
            "ageHours": None,
            "generatedAt": generated_at,
        }
    age_hours = max(0.0, (current - generated) / 3600.0)
    fresh = age_hours <= float(max_age_hours)
    return {
        "status": "fresh" if fresh else "stale",
        "fresh": fresh,
        "ageHours": round(age_hours, 3),
        "generatedAt": generated_at,
    }


def _scope_covers_app(scope: Mapping[str, Any], app_id: str) -> bool:
    """Declared coverage is necessary, but not sufficient for admission."""
    return (scope.get("schema") == "mcel-evidence-scope-v1"
            and scope.get("kind") in {"canonical", "app-scoped", "scenario-scoped"}
            and scope.get("canonical") is (scope.get("kind") == "canonical")
            and app_id in _safe_list(scope.get("coveredApps")))


def discover_latest_evidence_path(
    *,
    repo: Path,
    search_root: Path,
    label: str,
    app_id: str | None = None,
) -> Path | None:
    """Return the newest schema-matching evidence report under *search_root*."""

    root = _resolve_repo_path(search_root, repo)
    if not root.exists():
        return None

    candidates: list[tuple[float, float, str, Path]] = []
    for path in root.rglob("*.json"):
        if not path.is_file():
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not _matches_evidence_schema(value, label=label):
            continue
        declared_scope = _declared_evidence_scope(value)
        if app_id:
            if not (app_id in _safe_list(declared_scope.get("coveredApps"))
                    or app_id in _safe_list(declared_scope.get("selectedApps"))
                    or any(isinstance(scenario, str) and scenario.startswith(app_id + ".")
                           for scenario in _safe_list(declared_scope.get("selectedScenarioIds")))):
                continue
        elif declared_scope and declared_scope.get("canonical") is False:
            continue
        top = value if isinstance(value, Mapping) else {}
        generated = _parse_timestamp(
            top.get("generatedAt") or top.get("finishedAt") or top.get("timestamp")
        )
        try:
            modified = path.stat().st_mtime
        except OSError:
            modified = 0.0
        candidates.append((generated, modified, path.as_posix(), path))

    if not candidates:
        return None
    return max(candidates, key=lambda item: (item[0], item[1], item[2]))[3]


def select_evidence_path(
    *,
    repo: Path,
    requested_path: Path | None,
    use_latest: bool,
    default_path: Path,
    search_root: Path,
    label: str,
    app_id: str | None = None,
) -> tuple[Path | None, str, bool]:
    """Resolve explicit, latest-discovered, or conventional evidence selection."""

    if requested_path is not None and use_latest:
        raise McelTruthAuditError(
            f"--{label}-evidence cannot be combined with --latest-{label}-evidence."
        )
    if requested_path is not None:
        return requested_path, "explicit", True
    if use_latest or app_id:
        return (
            discover_latest_evidence_path(repo=repo, search_root=search_root, label=label, app_id=app_id),
            "latest",
            False,
        )
    return default_path, "default", False


def load_evidence(
    *,
    selected_path: Path | None,
    selection: str,
    explicit: bool,
    fallback_display_path: Path,
    repo: Path,
    label: str,
) -> EvidenceInput:
    """Load optional evidence selected explicitly, by discovery, or by convention."""

    if selected_path is None:
        return EvidenceInput(
            value=None,
            metadata={
                "label": label,
                "path": _repo_display_path(_resolve_repo_path(fallback_display_path, repo), repo),
                "selection": selection,
                "present": False,
                "sha256": "",
                "schema": "",
                "generatedAt": "",
                "evidenceScope": {
                    "status": "missing",
                    "canonical": False,
                    "declared": False,
                },
            },
        )

    resolved = _resolve_repo_path(selected_path, repo)
    if not resolved.exists():
        if explicit:
            raise McelTruthAuditError(
                f"{label} evidence file does not exist: {_repo_display_path(resolved, repo)}"
            )
        return EvidenceInput(
            value=None,
            metadata={
                "label": label,
                "path": _repo_display_path(resolved, repo),
                "selection": selection,
                "present": False,
                "sha256": "",
                "schema": "",
                "generatedAt": "",
                "evidenceScope": {
                    "status": "missing",
                    "canonical": False,
                    "declared": False,
                },
            },
        )

    try:
        data = resolved.read_bytes()
        value = json.loads(data.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise McelTruthAuditError(
            f"{label} evidence is not UTF-8 JSON: {_repo_display_path(resolved, repo)}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise McelTruthAuditError(
            f"{label} evidence is malformed JSON at line {exc.lineno}, column {exc.colno}: "
            f"{_repo_display_path(resolved, repo)}"
        ) from exc

    if not isinstance(value, (dict, list, bool)):
        raise McelTruthAuditError(
            f"{label} evidence must be a JSON object, array, or boolean."
        )

    top = value if isinstance(value, dict) else {}
    provenance = extract_repository_provenance(value)
    return EvidenceInput(
        value=value,
        metadata={
            "label": label,
            "path": _repo_display_path(resolved, repo),
            "selection": selection,
            "present": True,
            "sha256": _sha256_bytes(data),
            "schema": _safe_string(top.get("schema") or top.get("reportSchema")),
            "generatedAt": _safe_string(
                top.get("generatedAt") or top.get("timestamp") or top.get("finishedAt")
            ),
            "evidenceScope": evidence_scope_metadata(
                value=value,
                resolved_path=resolved,
                repo=repo,
                label=label,
            ),
            "repositoryProvenance": dict(provenance or {}),
        },
    )


def evidence_binding(
    evidence: EvidenceInput,
    current_provenance: Mapping[str, Any],
) -> dict[str, Any]:
    if evidence.metadata.get("present") is not True:
        return {
            "status": "absent",
            "exact": False,
            "currentFingerprint": _safe_string(current_provenance.get("fingerprint")),
            "evidenceFingerprint": "",
            "reason": "No evidence report was selected.",
        }
    return compare_repository_provenance(
        extract_repository_provenance(evidence.value),
        current_provenance,
    )


def truth_eligible_evidence(evidence: EvidenceInput, binding: Mapping[str, Any], *,
                            app_id: str | None = None) -> Any:
    """Never allow explicitly mismatched or unsupported evidence to prove truth."""

    if app_id:
        return evidence.value if (binding.get("status") == "exact"
                                  and _evidence_input_ready(evidence.metadata, app_id=app_id)) else None
    if binding.get("status") in {"mismatch", "unsupported"}:
        return None
    scope = _safe_dict(evidence.metadata.get("evidenceScope"))
    if scope.get("status") == "partial":
        return None
    return evidence.value


def discover_adapter_scripts(repo: Path) -> list[Path]:
    """Find static scripts that register with the domain-adapter authority."""

    scripts_dir = repo / "main_computer" / "web" / "applications" / "scripts"
    discovered: list[Path] = []
    for path in sorted(scripts_dir.glob("*.js"), key=lambda item: item.name):
        if path.name == "mcel-domain-adapter-registry.js":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if (
            "McelDomainAdapterRegistry" in text
            and "registerAdapter" in text
        ):
            discovered.append(path)
    return discovered


def source_inventory(repo: Path, core_scripts: Sequence[Path], adapter_scripts: Sequence[Path]) -> dict[str, Any]:
    def entry(path: Path) -> dict[str, str]:
        return {
            "path": _repo_display_path(path, repo),
            "sha256": _sha256_path(path),
        }

    return {
        "coreAuthorities": [entry(path) for path in core_scripts],
        "domainAdapters": [entry(path) for path in adapter_scripts],
    }


def _is_usable_node_file(path: Path) -> bool:
    """Return whether *path* can be invoked as a Node executable."""

    return path.is_file() and (os.name == "nt" or os.access(path, os.X_OK))


def _resolve_node_candidate(value: str) -> str | None:
    """Resolve a command name or filesystem path to an executable."""

    expanded = os.path.expandvars(os.path.expanduser(value.strip()))
    if not expanded:
        return None

    discovered = shutil.which(expanded)
    if discovered:
        return str(Path(discovered).resolve())

    path = Path(expanded)
    if _is_usable_node_file(path):
        return str(path.resolve())
    return None


def playwright_bundled_node_candidates() -> tuple[Path, ...]:
    """Return likely Playwright-bundled Node paths without importing Playwright."""

    try:
        spec = importlib.util.find_spec("playwright")
    except (ImportError, AttributeError, ValueError):
        return ()

    if spec is None or not spec.origin:
        return ()

    driver_dir = Path(spec.origin).resolve().parent / "driver"
    names = ("node.exe", "node") if os.name == "nt" else ("node", "node.exe")
    return tuple(driver_dir / name for name in names)


def resolve_node_executable(node_executable: str | None = None) -> str | None:
    """Resolve Node from an explicit override, PATH, or Playwright's driver."""

    explicit = _safe_string(node_executable)
    if explicit:
        resolved = _resolve_node_candidate(explicit)
        if resolved:
            return resolved
        raise McelTruthAuditError(
            f"Explicit Node.js executable was not found or is not runnable: {explicit}"
        )

    system_node = shutil.which("node")
    if system_node:
        return str(Path(system_node).resolve())

    for candidate in playwright_bundled_node_candidates():
        if _is_usable_node_file(candidate):
            return str(candidate.resolve())
    return None


def _admitted_package_proofs(
    repo: Path, *, repository_provenance: Mapping[str, Any], now: str,
    max_age_hours: float,
) -> dict[str, Any]:
    """Admit only fresh package evidence bound to real app proof artifacts."""
    if not any((repo / PACKAGE_PROOF_ROOT / app_id / "mcel-app-proof-report.json").is_file()
               for app_id in PACKAGE_APPS):
        return {}
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    from main_computer.mcel_application_packages import build_application_package_catalog
    catalog = build_application_package_catalog(repo)
    records = {record.app_id: record for record in catalog.packages if record.valid}
    admitted: dict[str, Any] = {}
    evaluation_time = _parse_timestamp(now)
    for app_id in PACKAGE_APPS:
        path = repo / PACKAGE_PROOF_ROOT / app_id / "mcel-app-proof-report.json"
        if not path.is_file():
            continue
        try:
            proof = json.loads(path.read_text(encoding="utf-8"))
            package = _safe_dict(proof.get("package"))
            truth = _safe_dict(proof.get("truthSnapshot"))
            readiness = _safe_dict(truth.get("adapter"))
            record = records.get(app_id)
            timestamp = _parse_timestamp(_safe_string(proof.get("generatedAt")))
            within_age = bool(timestamp and evaluation_time is not None and
                0 <= evaluation_time - timestamp <= max_age_hours * 3600)
            if not all((
                record is not None,
                proof.get("schema") == "mcel.application-proof-report.v1",
                proof.get("status") == "pass", proof.get("ok") is True,
                proof.get("evidenceScope") == "app-scoped",
                proof.get("appId") == app_id,
                proof.get("truthStatus") == "semantic-runtime-proven",
                truth.get("appId") == app_id,
                truth.get("overallStatus") == "semantic-runtime-proven",
                _safe_dict(truth.get("claims")).get("semanticRuntimeProven") is True,
                readiness.get("operationalSemanticRuntimeReady") is True,
                readiness.get("fullApplicationSemanticReady") is True,
                package.get("fingerprint") == record.fingerprint,
                _safe_dict(proof.get("repositoryProvenance")).get("fingerprint") == repository_provenance.get("fingerprint"),
                within_age,
            )):
                continue
            # Evidence references are checked against their exact bytes. The
            # package proof producer already reconciles semantic/operation receipts.
            evidence = _safe_dict(proof.get("evidence"))
            if not all(_artifact_reference_matches(repo, evidence.get(key))
                       for key in ("acceptance", "browserObservation", "intentCompleteProof")
                       if key in evidence) or not all(key in evidence for key in ("acceptance", "browserObservation")):
                continue
            admitted[app_id] = {
                "appId": app_id, "adapterId": _safe_string(readiness.get("adapterId")),
                "truthStatus": proof["truthStatus"], "semanticRuntimeProven": True,
                "readiness": readiness,
            }
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return admitted


def _admitted_host_bound_semantic_proofs(
    repo: Path, *, repository_provenance: Mapping[str, Any], now: str,
    max_age_hours: float,
) -> dict[str, Any]:
    """Independently verify fresh host-bound DSL, browser and effect receipts.

    This never changes the Phase One truth label, manufactures an application
    adapter, or trusts a bare `passed` flag. The unmodified truth gate decides
    the final semantic-runtime verdict after canonical FLOG and acceptance.
    """
    if not any((repo / HOST_BOUND_SEMANTIC_ROOT / app / "mcel-semantic-witness.json").is_file()
               for app in PACKAGE_APPS):
        return {}
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    from main_computer.mcel_application_packages import build_application_package_catalog
    from main_computer.mcel_application_runtime_projection import build_runtime_projection_set
    from main_computer.mcel_dsl_compiler import compile_dsl_application

    catalog = build_application_package_catalog(repo)
    projections = build_runtime_projection_set(repo)
    records = {p.app_id: p for p in catalog.packages if p.valid}
    projected = {p.app_id: p for p in projections.projections if p.mount_mode == "host-bound"}
    now_stamp = _parse_timestamp(now)
    admitted: dict[str, Any] = {}
    for app_id in PACKAGE_APPS:
        directory = HOST_BOUND_SEMANTIC_ROOT / app_id
        try:
            path = repo / directory / "mcel-semantic-witness.json"
            witness = json.loads(path.read_text(encoding="utf-8"))
            native_ref = _safe_dict(witness.get("nativeProofArtifact"))
            # A substituted artifact path is not an independent current proof.
            if (native_ref.get("path") != (directory / "mcel-ir-native-proof.json").as_posix()
                    or not _artifact_reference_matches(repo, native_ref)):
                continue
            native = json.loads((repo / native_ref["path"]).read_text(encoding="utf-8"))
            record = records.get(app_id)
            projection = projected.get(app_id)
            when = _parse_timestamp(_safe_string(witness.get("generatedAt")))
            if record is None or projection is None or not when or not now_stamp:
                continue
            manifest = json.loads((repo / record.manifest).read_text(encoding="utf-8"))
            source = (record.authoring or {}).get("source")
            if not isinstance(source, str) or not source or (manifest.get("authoring") or {}).get("status") != "dsl-authoritative":
                continue
            compiled = compile_dsl_application(repo / source, write_candidate=False)
            if not compiled.valid or not compiled.normalized_ir:
                continue
            declared_names = sorted(str(intent.get("sourceName")) for intent in compiled.normalized_ir.get("intents", []))
            intents = _safe_dict(native.get("intents"))
            scenarios = _safe_dict(native.get("scenarios"))
            checks = _safe_dict(native.get("crossCuttingChecks"))
            browser = _safe_dict(_safe_dict(native.get("parityEvidence")).get("browserObservation"))
            if not all((
                0 <= now_stamp - when <= max_age_hours * 3600,
                witness.get("schema") == HOST_BOUND_SEMANTIC_SCHEMA,
                witness.get("appId") == app_id,
                witness.get("status") == "pass", witness.get("passed") is True,
                witness.get("truthStatus") == "host-bound-operational-semantics-witnessed",
                witness.get("canonicalTruthGateDecides") is True,
                witness.get("phaseOneTruthStatus") == "host-bound-ir-native-authoritative",
                witness.get("packageFingerprint") == record.fingerprint,
                witness.get("runtimeProjectionFingerprint") == projection.fingerprint,
                witness.get("semanticFingerprint") == compiled.semantic_fingerprint,
                witness.get("repositoryFingerprint") == repository_provenance.get("fingerprint"),
                witness.get("intentNames") == declared_names,
                witness.get("declaredIntentCount") == len(declared_names) > 0,
                witness.get("observedIntentCount") == len(declared_names),
                native.get("appId") == app_id,
                native.get("schema") == "mcel.app-ir-native-intent-complete-proof.v1",
                native.get("passed") is True, native.get("status") == "ir-native-authoritative",
                native.get("semanticFingerprint") == compiled.semantic_fingerprint,
                native.get("declaredIntentCount") == len(declared_names),
                native.get("coveredIntentCount") == len(declared_names),
                native.get("declaredScenarioCount") == native.get("observedScenarioCount"),
                isinstance(native.get("declaredScenarioCount"), int),
                native.get("declaredScenarioCount") >= len(declared_names),
                len(scenarios) == native.get("declaredScenarioCount"),
                all(_safe_dict(item).get("passed") is True for item in scenarios.values()),
                native.get("sourceBindingFingerprint") == compiled.source_binding_fingerprint,
                not native.get("failedIntentIds"), not native.get("failedScenarioIds"),
                sorted(intents) == declared_names,
                all(_safe_dict(item).get("passed") is True for item in intents.values()),
                bool(checks) and all(value is True for value in checks.values()),
                _safe_dict(native.get("effectAccounting")).get("status") == "closed",
                _safe_dict(native.get("parityEvidence")).get("freshChromiumObservation") is True,
                browser.get("status") == "pass",
                _safe_dict(browser.get("checks")).get("sourceTreeUnchanged") is True,
            )):
                continue
            if app_id == "calculator":
                semantic_checks = _safe_dict(browser.get("intentSemanticChecks"))
                if (len(declared_names) != 11 or
                        witness.get("effectEvidenceScope") != "real-host-dom-and-receipts; provider-transport-mocked" or
                        sorted(semantic_checks) != declared_names or
                        any(value is not True for value in semantic_checks.values())):
                    continue
            elif app_id == "code-editor":
                expected_checks = ("independentBytesAfterSave", "staleSourceRefused", "previewNonMutating",
                                   "unapprovedPatchRefused", "reviewedApplyWritesVerified")
                effects = _safe_dict(native.get("browserEffectEvidence"))
                browser_checks = _safe_dict(browser.get("checks"))
                expected_hashes = {
                    "saveAfterSha256": hashlib.sha256(b"after();\n").hexdigest(),
                    "reviewedApplyAfterSha256": hashlib.sha256(b"reviewed();\n").hexdigest(),
                    "afterReadOnlyPreviewSha256": hashlib.sha256(b"concurrent();\n").hexdigest(),
                }
                required_routes = ("/api/applications/editor/files", "/api/applications/editor/read",
                                   "/api/applications/editor/project/file/save",
                                   "/api/applications/editor/project/transaction/prepare",
                                   "/api/applications/editor/project/transaction/apply")
                if (len(declared_names) != 8 or
                        witness.get("effectEvidenceScope") != "real-disposable-workspace-byte-effects-and-refusals" or
                        any(checks.get(key) is not True for key in expected_checks) or
                        any(effects.get(key) != value for key, value in expected_hashes.items()) or
                        not set(required_routes).issubset(effects.get("serverRequestPaths") or []) or
                        browser_checks.get("realFilesystemEffects") is not True or
                        browser_checks.get("unapprovedEffectRefused") is not True):
                    continue
            admitted[app_id] = {
                "appId": app_id,
                "adapterId": f"{app_id}-independently-proven-host-bound-runtime",
                "verifiedOperationalIntents": True,
                "proofScope": "complete-host-bound-intent-and-effect-evidence",
                "readiness": {
                    "registryAdapterPresent": True,
                    "adapterId": f"{app_id}-independently-proven-host-bound-runtime",
                    "adapterKind": "source-bound-host-bound-generated-adapter-proof",
                    "adapterVersion": HOST_BOUND_SEMANTIC_SCHEMA,
                    "runtimeCoreReady": True, "intentCoverageReady": True,
                    "intentCoverageAuditReady": True, "fullApplicationSemanticReady": True,
                    "semanticRuntimeReady": True, "operationalSemanticRuntimeReady": True,
                    "runtimeBindingCoverageAvailable": True,
                    "runtimeBindingAuditReady": True, "runtimeBindingReady": True,
                    "runtimeBoundIntentCount": len(declared_names),
                    "adapterLocalIntentCount": 0,
                    "unboundIntentCount": 0, "unboundIntentIds": [],
                    "semanticRuntimeScope": "host-bound-complete-dsl-and-observed-effects",
                    "executableIntentCount": len(declared_names),
                    "preflightOnlyIntentCount": 0, "declaredOnlyIntentCount": 0,
                    "prohibitedIntentCount": 0, "blockedIntentCount": 0,
                    "totalIntentCount": len(declared_names),
                    "recoveryReady": True, "recoveryCoverageReady": True,
                    "missingSemantics": [], "missingApplicationSemantics": [],
                },
            }
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return admitted


def _artifact_reference_matches(repo: Path, reference: Any) -> bool:
    data = _safe_dict(reference)
    relative = Path(_safe_string(data.get("path")))
    if not data.get("sha256") or relative.is_absolute() or ".." in relative.parts:
        return False
    target = (repo / relative).resolve()
    if not target.is_relative_to(repo.resolve()) or not target.is_file():
        return False
    return hashlib.sha256(target.read_bytes()).hexdigest() == data["sha256"]


def _admitted_browser_bindings(runtime_evidence: Any) -> dict[str, Any]:
    """Select exact live-browser binding witnesses from admitted FLOG input."""
    if not isinstance(runtime_evidence, Mapping):
        return {}
    result: dict[str, Any] = {}
    for trial in _safe_list(runtime_evidence.get("trials")):
        if not isinstance(trial, Mapping):
            continue
        app_id = _safe_string(trial.get("app"))
        witness = _safe_dict(trial.get("semanticBinding"))
        coverage = _safe_dict(witness.get("runtimeBindingCoverage"))
        source = _safe_dict(trial.get("semanticBindingSource"))
        if (source.get("status") == "exact" and app_id in BINDING_APPS and _safe_string(witness.get("appId")) == app_id
                and _safe_dict(trial.get("classification")).get("status") == "pass"
                and witness.get("operationalSemanticRuntimeReady") is True
                and witness.get("runtimeBindingAuditReady") is True
                and coverage.get("verificationMode") == "derived-runtime-binding-audit"
                and coverage.get("runtimeBindingReady") is True):
            result[app_id] = witness
    return result



NATIVE_OPERATIONAL_SCHEMA = "mcel.native-operational-admission.v1"


def _evidence_input_ready(meta: Mapping[str, Any], *, app_id: str | None = None) -> bool:
    if not (_safe_dict(meta.get("repositoryBinding")).get("status") == "exact"
            and _safe_dict(meta.get("freshness")).get("status") == "fresh"):
        return False
    if app_id:
        admission = _safe_dict(meta.get("applicationAdmission"))
        return (_scope_covers_app(_safe_dict(meta.get("evidenceScope")), app_id)
                and admission.get("appId") == app_id and admission.get("admitted") is True)
    return _safe_dict(meta.get("evidenceScope")).get("status") == "canonical"


def _native_evidence_inputs_ready(runtime: Mapping[str, Any], acceptance: Mapping[str, Any], *,
                                  app_id: str | None = None) -> bool:
    return all(_evidence_input_ready(meta, app_id=app_id) for meta in (runtime, acceptance))


def _native_effect_contracts_pass(repo: Path, registry: Any, app_id: str,
                                  acceptance: Mapping[str, Any], oracle_selector: str | None = None, *,
                                  bindings: Mapping[str, Any] | None = None) -> bool:
    """Independently check the existing runner's exact contract execution records.

    A generic app-level pass is not an effect witness. Every currently due
    contract must be present exactly once, use its current selectors, have a
    complete successful execution, and include the reviewed effect oracle when one is required.
    Filtered, skipped, xfailed or merely declared tests cannot qualify.
    """
    from main_computer import mcel_acceptance_runner as runner
    if bindings is None:
        _, bindings, _ = runner.discover_acceptance_sources(repo, registry)
    blocks = [b for b in runner.acceptance_contracts(registry) if b.app == app_id]
    due = {b.block_id: b for b in blocks if b.status in runner.ENFORCEABLE_STATUSES}
    apps = [a for a in _safe_list(acceptance.get("results")) if _safe_dict(a).get("appId") == app_id]
    if not due or len(apps) != 1 or apps[0].get("status") != "pass" or apps[0].get("passed") is not True:
        return False
    records = _safe_list(apps[0].get("contracts"))
    ids = [_safe_dict(r).get("contractId") for r in records]
    if len(ids) != len(set(ids)) or set(ids) != {b.block_id for b in blocks}:
        return False
    oracle_executed = False
    for record in records:
        contract_id = record["contractId"]
        if contract_id not in due:
            if record.get("enforceable") is not False or record.get("status") != "not-due":
                return False
            continue
        binding = bindings.get(contract_id)
        if binding is None or binding.app_id != app_id:
            return False
        selectors = list(binding.selectors)
        command = _safe_list(record.get("command"))
        summary = runner.parse_pytest_summary(_safe_string(record.get("stdout")))
        passed = summary.get("passed", 0)
        if not all((record.get("appId") == app_id, record.get("bindingId") == binding.binding_id,
                    record.get("bindingSourcePath") == binding.source_path,
                    record.get("bindingSource") == binding.source_kind,
                    record.get("declaredSelectors") == list(binding.declared_selectors),
                    record.get("declarationStatus") == due[contract_id].status,
                    record.get("enforceable") is True, record.get("executed") is True,
                    record.get("status") == "pass", record.get("passed") is True,
                    type(record.get("returnCode")) is int and record["returnCode"] == 0,
                    record.get("selectors") == selectors,
                    command[1:] == ["-m", "pytest", *selectors, "-q", "--color=no"],
                    passed > 0, record.get("testCount") == passed,
                    record.get("summary") == summary,
                    not any(summary.get(key, 0) for key in
                            ("failed", "errors", "skipped", "xfailed", "xpassed", "deselected")))):
            return False
        oracle_executed |= oracle_selector in selectors
    return oracle_selector is None or oracle_executed


def _application_evidence_admission(repo: Path, evidence: EvidenceInput, metadata: Mapping[str, Any],
                                    app_id: str, scenarios: Sequence[Any]) -> dict[str, Any]:
    """Check actual selected-app coverage against the existing producer authorities."""
    label = metadata.get("label")
    value = evidence.value
    reason = "admitted"
    if metadata.get("present") is not True:
        reason = "missing"
    elif not _matches_evidence_schema(value, label=label):
        reason = "unsupported-schema"
    elif _safe_dict(metadata.get("repositoryBinding")).get("status") != "exact":
        reason = "repository-not-exact"
    elif _safe_dict(metadata.get("freshness")).get("status") != "fresh":
        reason = "freshness-required"
    elif not _scope_covers_app(_safe_dict(metadata.get("evidenceScope")), app_id):
        reason = "application-not-covered"
    elif label == "runtime":
        expected = {scenario.id: scenario.route for scenario in scenarios}
        scope = _safe_dict(metadata.get("evidenceScope"))
        if not expected or not set(expected).issubset(_safe_list(scope.get("coveredScenarioIds"))):
            reason = "incomplete-scenario-scope"
        else:
            for key in ("results", "trials"):
                rows = [row for row in _safe_list(value.get(key))
                        if isinstance(row, Mapping) and row.get("app") == app_id]
                if (len(rows) != len(expected) or {row.get("scenarioId") for row in rows} != set(expected)
                        or any(row.get("route") != expected.get(row.get("scenarioId"))
                               or (row.get("status") if key == "results" else
                                   _safe_dict(row.get("classification")).get("status")) != "pass"
                               or row.get("mountSelfTestsOnly") is not False for row in rows)):
                    reason = "incomplete-or-failed-runtime-scenarios"
                    break
    else:
        from main_computer import mcel_acceptance_runner as runner
        try:
            registry = runner.load_requirements_registry(repo)
            if not _native_effect_contracts_pass(repo, registry, app_id, value):
                reason = "incomplete-or-failed-acceptance-contracts"
        except Exception:
            reason = "acceptance-contract-validation-error"
    return {"appId": app_id, "admitted": reason == "admitted", "reason": reason}


def _native_operational_proofs(repo: Path, runtime: Any, acceptance: Any, *,
                               runtime_metadata: Mapping[str, Any], acceptance_metadata: Mapping[str, Any],
                               qualification_app: str | None = None) -> dict[str, Any]:
    """Join current native mount/IR, actual served bytes and independent effects.

    The first reviewed effect coverage is Calculator. Other apps require their
    own existing effect witnesses to be reviewed before admission. No runtime
    or acceptance result is synthesized here, and no production code is changed.
    """
    app_id = "calculator"
    if qualification_app and qualification_app != app_id:
        return {}
    report: dict[str, Any] = {"schema": NATIVE_OPERATIONAL_SCHEMA, "appId": app_id,
                              "status": "blocked", "nativeEffectsVerified": False}
    result = {app_id: report}
    if not _native_evidence_inputs_ready(runtime_metadata, acceptance_metadata, app_id=qualification_app):
        report["reason"] = ("exact-fresh-application-runtime-and-acceptance-required" if qualification_app
                            else "exact-fresh-canonical-runtime-and-acceptance-required")
        return result
    if not isinstance(runtime, Mapping) or not isinstance(acceptance, Mapping):
        report["reason"] = "runtime-or-acceptance-report-unavailable"
        return result
    try:
        from main_computer import flog_mcel_runtime_smoke as flog
        from main_computer import mcel_acceptance_runner as runner
        from main_computer.mcel_calculator_expanded_host import compile_expanded, render_expanded_page
        from tools.mcel_calculator_functional_parity_frob import NATIVE_EFFECT_CASES
        from tools.mcel_functional_auth import ORIGIN
        from urllib.parse import urlsplit, parse_qs
        ir = compile_expanded(repo)
        intent_ids = sorted(i["id"] for i in ir["intents"])
        if intent_ids != sorted(NATIVE_EFFECT_CASES):
            report["reason"] = "native-intent-inventory-not-covered-by-effect-oracle"
            return result
        trials = [t for t in _safe_list(runtime.get("trials")) if _safe_dict(t).get("app") == app_id]
        if len(trials) != 1:
            report["reason"] = "unique-native-runtime-trial-required"
            return result
        trial = trials[0]
        nav = _safe_dict(trial.get("childNavigation"))
        source = _safe_dict(nav.get("documentSource"))
        owner = _safe_dict(trial.get("nativeMount"))
        diagnosis = _safe_dict(trial.get("diagnosis"))
        native = _safe_dict(_safe_dict(diagnosis.get("measurements")).get("nativeSurface"))
        html = render_expanded_page(repo, promoted=True).encode("utf-8")
        expected_hash = _sha256_bytes(html)
        report["documentSha256"] = {"expected": expected_hash, "observed": source.get("sha256")}
        url = urlsplit(_safe_string(nav.get("url")))
        origin = urlsplit(ORIGIN)
        if not all((trial.get("scenarioId") == "calculator.default-load",
                    trial.get("route") == "/applications/calculator",
                    nav.get("scope") == "canonical-shell-child", nav.get("httpStatus") == 200,
                    (url.scheme, url.netloc, url.path) == (origin.scheme, origin.netloc, "/applications/calculator"),
                    parse_qs(url.query).get("mcel-shell-child") == ["1"],
                    source.get("status") == "observed", source.get("sha256") == expected_hash,
                    source.get("bytes") == len(html),
                    owner.get("schema") == "mcel.operational-mount.v1", owner.get("appId") == app_id,
                    owner.get("status") == "mounted", owner.get("rootCount") == 1,
                    type(owner.get("generation")) is int and owner["generation"] > 0,
                    isinstance(nav.get("documentTimeOrigin"), (int, float)) and nav["documentTimeOrigin"] > 0,
                    owner.get("documentTimeOrigin") == nav.get("documentTimeOrigin"),
                    native.get("schema") == "mcel.native-surface-evidence.v1", native.get("appId") == app_id,
                    native.get("sourceIrHash") == ir["fingerprints"]["semantic"],
                    native.get("surfaceId") == ir["surfaces"][0]["id"],
                    native.get("composition") == owner.get("composition"),
                    native.get("semanticErrors") == [], native.get("layoutErrors") == [],
                    native.get("primaryCount") == 1,
                    native.get("declaredNodeCount") == native.get("observedNodeCount") == len(ir["surfaces"][0]["nodes"]),
                    native.get("declaredRegionCount") == native.get("observedRegionCount") > 0,
                    trial.get("mountSelfTestsOnly") is False,
                    _safe_dict(trial.get("classification")).get("status") == "pass",
                    flog.classify_diagnosis(diagnosis, conformance_required=True,
                                            required_layer_ids=flog.BASELINE_LAYER_IDS)["status"] == "pass")):
            report["reason"] = "native-source-mount-or-diagnostic-proof-mismatch"
            return result
        registry = runner.load_requirements_registry(repo)
        if not _native_effect_contracts_pass(repo, registry, app_id, acceptance,
                                            "tests/test_mcel_calculator_functional_parity_frob.py"):
            report["reason"] = "current-unfiltered-native-effect-acceptance-required"
            return result
        # Preserve the requirements authority: the obsolete eleven-intent
        # declaration is not equivalent to seven native operations. Surface
        # and native binding proof are recorded; full semantic readiness is
        # withheld until the structured requirements have been reconciled.
        declarations = sorted("intent:" + b.block_id.split(".intent.", 1)[1]
                              for b in registry.blocks if b.app == app_id and b.block_type == "mcel-intent"
                              and ".intent." in b.block_id)
        contract_blocks = [b for b in runner.acceptance_contracts(registry) if b.app == app_id]
        requirements_match = (declarations == intent_ids and not any(
            "host-bound" in _safe_string(b.fields.get("target")) for b in contract_blocks))
        count = len(intent_ids)
        missing = sorted(set(declarations) - set(intent_ids))
        report.update(status="admitted" if requirements_match else "requirements-reconciliation-required",
                      reason="native-intent-and-effect-evidence-verified" if requirements_match else "structured-intent-authority-still-describes-retired-architecture",
                      nativeEffectsVerified=True, intentIds=intent_ids, requiredIntentIds=declarations,
                      missingRequirementIntentIds=missing, effectOracle="tests/test_mcel_calculator_functional_parity_frob.py::test_complete_canonical_browser_oracle",
                      effectScope="isolated-native-dispatch-and-embedded-chat; provider-transport-mocked",
                      readiness={"registryAdapterPresent": True,
                                 "adapterId": app_id + "-native-operational-evidence",
                                 "adapterKind": "source-bound-native-operational-proof",
                                 "adapterVersion": NATIVE_OPERATIONAL_SCHEMA,
                                 "runtimeCoreReady": True, "runtimeBindingCoverageAvailable": True,
                                 "runtimeBindingAuditReady": True, "runtimeBindingReady": True,
                                 "runtimeBoundIntentCount": count, "adapterLocalIntentCount": 0,
                                 "unboundIntentCount": 0, "unboundIntentIds": [],
                                 "executableIntentCount": count, "totalIntentCount": count,
                                 "intentCoverageReady": requirements_match, "intentCoverageAuditReady": requirements_match,
                                 "fullApplicationSemanticReady": requirements_match,
                                 "semanticRuntimeReady": requirements_match,
                                 "operationalSemanticRuntimeReady": requirements_match,
                                 "semanticRuntimeScope": "native-intent-and-isolated-effect-evidence",
                                 "missingApplicationSemantics": missing})
    except Exception as exc:
        # Report absence or mismatch; never promote from an incomplete audit.
        report.update(status="blocked", nativeEffectsVerified=False,
                      reason="native-operational-evidence-validation-error", errorClass=type(exc).__name__)
        report.pop("readiness", None)
    return result


def run_truth_gate(
    *,
    repo: Path,
    runtime_evidence: Any,
    acceptance_evidence: Any,
    now: str,
    max_evidence_age_ms: int,
    node_executable: str | None = None,
    package_proofs: Mapping[str, Any] | None = None,
    browser_bindings: Mapping[str, Any] | None = None,
    host_bound_semantic_proofs: Mapping[str, Any] | None = None,
    native_operational_proofs: Mapping[str, Any] | None = None,
    app_id: str | None = None,
) -> dict[str, Any]:
    """Execute the browser truth authority under a small Node VM bridge."""

    scripts_dir = repo / "main_computer" / "web" / "applications" / "scripts"
    core_scripts = [scripts_dir / name for name in CORE_SCRIPT_NAMES]
    missing = [path for path in core_scripts if not path.exists()]
    if missing:
        raise McelTruthAuditError(
            "Required MCEL truth authority file(s) are missing: "
            + ", ".join(_repo_display_path(path, repo) for path in missing)
        )

    adapter_scripts = discover_adapter_scripts(repo)
    node = resolve_node_executable(node_executable)
    if not node:
        raise McelTruthAuditError(
            "Node.js is required to execute the canonical MCEL JavaScript truth authority. "
            "Install Node.js, pass --node, or install Playwright so its bundled Node runtime "
            "can be discovered automatically."
        )

    def scoped(proofs: Mapping[str, Any] | None) -> dict[str, Any]:
        return {key: value for key, value in (proofs or {}).items() if not app_id or key == app_id}

    payload = {
        "appId": app_id,
        "coreScripts": [str(path.resolve()) for path in core_scripts],
        "adapterScripts": [str(path.resolve()) for path in adapter_scripts],
        "runtimeEvidence": runtime_evidence,
        "acceptanceEvidence": acceptance_evidence,
        "packageProofs": scoped(package_proofs),
        "hostBoundSemanticProofs": scoped(host_bound_semantic_proofs),
        "browserBindings": scoped(browser_bindings),
        "nativeOperationalProofs": scoped(native_operational_proofs),
        "now": now,
        "maxEvidenceAgeMs": max(0, int(max_evidence_age_ms)),
    }
    completed = subprocess.run(
        [node, "-e", NODE_TRUTH_BRIDGE],
        cwd=repo,
        input=json.dumps(payload, sort_keys=True),
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "unknown Node failure"
        raise McelTruthAuditError(f"MCEL truth authority execution failed: {detail}")

    try:
        result = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise McelTruthAuditError(
            "MCEL truth authority returned malformed JSON."
        ) from exc

    snapshot = _safe_dict(result.get("truthSnapshot"))
    if snapshot.get("schema") != "mcel-app-truth-snapshot-v1":
        raise McelTruthAuditError(
            "MCEL truth authority returned an unsupported snapshot schema: "
            f"{snapshot.get('schema')!r}"
        )

    normalized_diagnostics: list[dict[str, Any]] = []
    for item in _safe_list(result.get("loaderDiagnostics")):
        if not isinstance(item, Mapping):
            continue
        normalized = dict(item)
        raw_path = _safe_string(normalized.get("path"))
        if raw_path:
            normalized["path"] = _repo_display_path(Path(raw_path), repo)
        normalized_diagnostics.append(normalized)
    result["loaderDiagnostics"] = normalized_diagnostics
    result["sourceInventory"] = source_inventory(repo, core_scripts, adapter_scripts)
    return result


def declared_level(truth: Mapping[str, Any]) -> str:
    surface = _safe_dict(truth.get("surface"))
    maturity = _safe_string(surface.get("maturity")).lower()
    if maturity == "semantic-runtime":
        return "semantic-runtime"
    if maturity in {"runtime-baseline", "host-workbench"}:
        return "runtime-baseline"
    return "legacy"


def _blocking_truth_findings(truth: Mapping[str, Any]) -> list[dict[str, Any]]:
    return sorted(
        [
            dict(item)
            for item in _safe_list(truth.get("findings"))
            if isinstance(item, Mapping) and item.get("blocking") is True
        ],
        key=lambda item: (
            _safe_string(item.get("code")),
            _safe_string(item.get("message")),
        ),
    )


def _audit_reason(
    code: str,
    message: str,
    *,
    category: str,
    source: str,
    detail: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "code": code,
        "category": category,
        "source": source,
        "message": message,
        "detail": dict(detail or {}),
    }


def app_enforcement(
    truth: Mapping[str, Any],
    *,
    require_fresh_runtime: bool,
    require_acceptance: bool,
    qualification: bool = False,
) -> dict[str, Any]:
    """Translate authoritative truth into CI reasons without rewriting findings."""

    reasons: list[dict[str, Any]] = []
    app_id = _safe_string(truth.get("appId"))
    surface = _safe_dict(truth.get("surface"))
    requirements = _safe_dict(truth.get("requirements"))
    claims = _safe_dict(truth.get("claims"))
    runtime = _safe_dict(_safe_dict(truth.get("evidence")).get("runtime"))
    acceptance = _safe_dict(_safe_dict(truth.get("evidence")).get("acceptance"))

    for item in _blocking_truth_findings(truth):
        reasons.append(
            _audit_reason(
                _safe_string(item.get("code")),
                _safe_string(item.get("message")),
                category="declared-policy-violation",
                source="mcel-app-truth-gate",
                detail=_safe_dict(item.get("detail")),
            )
        )

    if (
        require_fresh_runtime
        and surface.get("conformanceRequired") is True
        and claims.get("runtimeSurfaceProven") is not True
    ):
        reasons.append(
            _audit_reason(
                "audit-required-runtime-proof-missing",
                "The audit policy requires fresh passing runtime proof for every conformance-required app.",
                category="required-evidence-gap",
                source="mcel-truth-audit-policy",
                detail={
                    "appId": app_id,
                    "present": runtime.get("present") is True,
                    "freshness": _safe_string(runtime.get("freshness")),
                    "diagnosisCompleted": runtime.get("diagnosisCompleted") is True,
                    "policyPassed": runtime.get("policyPassed") is True,
                },
            )
        )

    if (
        require_acceptance
        and int(requirements.get("acceptanceContractCount") or 0) > 0
        and claims.get("acceptanceProven") is not True
        and acceptance.get("present") is not True
    ):
        reasons.append(
            _audit_reason(
                "audit-required-acceptance-proof-missing",
                "The audit policy requires repository-bound acceptance evidence for every declared acceptance contract.",
                category="required-evidence-gap",
                source="mcel-truth-audit-policy",
                detail={
                    "appId": app_id,
                    "present": False,
                    "status": _safe_string(acceptance.get("status")),
                },
            )
        )

    if qualification and claims.get("semanticRuntimeProven") is not True:
        reasons.append(_audit_reason(
            "audit-application-semantic-runtime-not-proven",
            "Application qualification requires complete semantic runtime and effects proof.",
            category="required-evidence-gap", source="mcel-truth-audit-policy",
            detail={"appId": app_id},
        ))
    reasons.sort(key=lambda item: (item["code"], item["message"]))
    return {
        "status": "fail" if reasons else "pass",
        "blocking": bool(reasons),
        "reasonCount": len(reasons),
        "reasons": reasons,
        "reasonCodes": [item["code"] for item in reasons],
    }


def promotion_readiness(truth: Mapping[str, Any]) -> dict[str, Any]:
    """Describe the next explicit maturity promotion without changing registry state."""

    level = declared_level(truth)
    requirements = _safe_dict(truth.get("requirements"))
    adapter = _safe_dict(truth.get("adapter"))
    surface = _safe_dict(truth.get("surface"))
    claims = _safe_dict(truth.get("claims"))
    runtime = _safe_dict(_safe_dict(truth.get("evidence")).get("runtime"))
    blocking = bool(_blocking_truth_findings(truth))

    if level == "semantic-runtime":
        missing: list[str] = []
        if claims.get("semanticRuntimeProven") is not True:
            missing.append("semantic-runtime-proof")
        return {
            "currentLevel": level,
            "registryMaturity": _safe_string(surface.get("maturity")),
            "nextLevel": None,
            "eligible": None,
            "currentLevelHealthy": claims.get("semanticRuntimeProven") is True,
            "missing": missing,
            "ruleId": "mcel-promotion.semantic-runtime.current-v1",
        }

    if level == "runtime-baseline":
        checks = {
            "requirements-specified": claims.get("specified") is True,
            "full-application-semantic-adapter-ready": adapter.get("fullApplicationSemanticReady") is True,
            "runtime-surface-proven": claims.get("runtimeSurfaceProven") is True,
            "acceptance-proven": claims.get("acceptanceProven") is True,
            "no-blocking-findings": not blocking,
        }
        next_level = "semantic-runtime"
        rule_id = "mcel-promotion.runtime-baseline-to-semantic-runtime-v1"
    else:
        runtime_status = _safe_string(runtime.get("status")).lower()
        checks = {
            "requirements-specified": claims.get("specified") is True,
            "runtime-core-ready": adapter.get("runtimeCoreReady") is True,
            "runtime-evidence-fresh": runtime.get("fresh") is True,
            "runtime-diagnosis-complete": runtime.get("diagnosisCompleted") is True,
            "runtime-scenario-pass": runtime_status == "pass",
            "surface-policy-registered": surface.get("registered") is True,
            "no-blocking-findings": not blocking,
        }
        next_level = "runtime-baseline"
        rule_id = "mcel-promotion.legacy-to-runtime-baseline-v1"

    missing = sorted(key for key, passed in checks.items() if not passed)
    return {
        "currentLevel": level,
        "registryMaturity": _safe_string(surface.get("maturity")),
        "nextLevel": next_level,
        "eligible": not missing,
        "currentLevelHealthy": True,
        "missing": missing,
        "checks": checks,
        "ruleId": rule_id,
    }


def _count_values(values: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        key = _safe_string(value) or "unknown"
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


def evidence_input_status(label: str, metadata: Mapping[str, Any]) -> str:
    if metadata.get("selection") == "release-excluded":
        return "not-required-for-release"
    admission = _safe_dict(metadata.get("applicationAdmission"))
    if admission:
        return "application-exact" if admission.get("admitted") is True else "application-" + _safe_string(admission.get("reason"))
    binding = _safe_dict(metadata.get("repositoryBinding"))
    binding_status = _safe_string(binding.get("status")) or "absent"
    if binding_status == "mismatch":
        return "fingerprint-mismatch"
    if binding_status == "unsupported":
        return "provenance-unsupported"
    if metadata.get("present") is not True:
        return "missing-canonical"
    scope = _safe_dict(metadata.get("evidenceScope"))
    if scope.get("status") == "partial":
        return "partial"
    if label == "runtime":
        freshness = _safe_dict(metadata.get("freshness"))
        if freshness.get("status") == "stale":
            return "stale"
        if freshness.get("status") == "unknown":
            return "freshness-unknown"
    if binding_status == "exact":
        return "canonical-exact"
    return f"canonical-{binding_status}"


def build_audit_report(
    *,
    truth_snapshot: Mapping[str, Any],
    loader_diagnostics: Sequence[Mapping[str, Any]],
    authorities: Mapping[str, Any],
    source_inventory_data: Mapping[str, Any],
    runtime_metadata: Mapping[str, Any],
    acceptance_metadata: Mapping[str, Any],
    repository_provenance: Mapping[str, Any],
    check: bool,
    require_fresh_runtime: bool,
    require_acceptance: bool,
    require_repo_match: bool,
    max_evidence_age_hours: float,
    app_id: str | None = None,
) -> dict[str, Any]:
    """Build the repository audit envelope around the canonical truth snapshot."""

    truth_apps = sorted(
        [dict(item) for item in _safe_list(truth_snapshot.get("apps")) if isinstance(item, Mapping)],
        key=lambda item: _safe_string(item.get("appId")),
    )
    if app_id and [truth.get("appId") for truth in truth_apps] != [app_id]:
        raise McelTruthAuditError("Application qualification requires exactly the selected truth record.")
    audit_apps: list[dict[str, Any]] = []
    for truth in truth_apps:
        enforcement = app_enforcement(
            truth,
            require_fresh_runtime=require_fresh_runtime,
            require_acceptance=require_acceptance,
            qualification=bool(app_id),
        )
        findings = [item for item in _safe_list(truth.get("findings")) if isinstance(item, Mapping)]
        audit_apps.append(
            {
                "appId": _safe_string(truth.get("appId")),
                "declaredLevel": declared_level(truth),
                "registryMaturity": _safe_string(_safe_dict(truth.get("surface")).get("maturity")),
                "overallStatus": _safe_string(truth.get("overallStatus")),
                "claims": dict(_safe_dict(truth.get("claims"))),
                "findingCodes": sorted(_safe_string(item.get("code")) for item in findings),
                "blockingFindingCodes": sorted(
                    _safe_string(item.get("code"))
                    for item in findings
                    if item.get("blocking") is True
                ),
                "enforcement": enforcement,
                "promotion": promotion_readiness(truth),
            }
        )

    evidence_audit_reasons: list[dict[str, Any]] = []
    for label, metadata in (
        ("runtime", runtime_metadata),
        ("acceptance", acceptance_metadata),
    ):
        binding = _safe_dict(metadata.get("repositoryBinding"))
        binding_status = _safe_string(binding.get("status")) or "absent"
        scope = _safe_dict(metadata.get("evidenceScope"))
        scope_status = _safe_string(scope.get("status")) or "missing"
        required = require_fresh_runtime if label == "runtime" else require_acceptance

        if app_id:
            if not _evidence_input_ready(metadata, app_id=app_id):
                evidence_audit_reasons.append(_audit_reason(
                    f"audit-application-{label}-evidence-not-admitted",
                    f"Selected application {label} evidence did not meet qualification requirements.",
                    category="required-evidence-gap", source="mcel-truth-audit-policy",
                    detail={"appId": app_id, **_safe_dict(metadata.get("applicationAdmission"))},
                ))
            continue
        if binding_status == "mismatch":
            evidence_audit_reasons.append(
                _audit_reason(
                    "audit-evidence-repository-mismatch",
                    f"{label.title()} evidence was produced from a different repository source state.",
                    category="evidence-integrity-failure",
                    source="mcel-evidence-provenance",
                    detail={
                        "label": label,
                        "path": _safe_string(metadata.get("path")),
                        "currentFingerprint": _safe_string(binding.get("currentFingerprint")),
                        "evidenceFingerprint": _safe_string(binding.get("evidenceFingerprint")),
                    },
                )
            )
        elif binding_status == "unsupported":
            evidence_audit_reasons.append(
                _audit_reason(
                    "audit-evidence-provenance-unsupported",
                    f"{label.title()} evidence declares unsupported repository provenance.",
                    category="evidence-integrity-failure",
                    source="mcel-evidence-provenance",
                    detail={
                        "label": label,
                        "path": _safe_string(metadata.get("path")),
                        "reason": _safe_string(binding.get("reason")),
                    },
                )
            )
        elif required and metadata.get("present") is not True:
            evidence_audit_reasons.append(
                _audit_reason(
                    f"audit-canonical-{label}-evidence-missing",
                    f"The canonical {label} evidence report is missing.",
                    category="required-evidence-gap",
                    source="mcel-truth-audit-policy",
                    detail={
                        "label": label,
                        "path": _safe_string(metadata.get("path")),
                        "selection": _safe_string(metadata.get("selection")),
                    },
                )
            )
        elif required and scope_status == "partial":
            evidence_audit_reasons.append(
                _audit_reason(
                    f"audit-{label}-evidence-partial-scope",
                    f"The selected {label} evidence is app/scenario scoped and cannot satisfy the repository release gate.",
                    category="required-evidence-gap",
                    source="mcel-truth-audit-policy",
                    detail={
                        "label": label,
                        "path": _safe_string(metadata.get("path")),
                        "kind": _safe_string(scope.get("kind")),
                        "selectedApps": _safe_list(scope.get("selectedApps")),
                        "selectedScenarioIds": _safe_list(scope.get("selectedScenarioIds")),
                    },
                )
            )
        elif (
            required
            and label == "runtime"
            and _safe_dict(metadata.get("freshness")).get("status") == "stale"
        ):
            freshness = _safe_dict(metadata.get("freshness"))
            evidence_audit_reasons.append(
                _audit_reason(
                    "audit-runtime-evidence-stale",
                    "The canonical runtime evidence is older than the configured freshness window.",
                    category="required-evidence-gap",
                    source="mcel-truth-audit-policy",
                    detail={
                        "label": label,
                        "path": _safe_string(metadata.get("path")),
                        "ageHours": freshness.get("ageHours"),
                        "maxEvidenceAgeHours": float(max_evidence_age_hours),
                    },
                )
            )
        elif (
            require_repo_match
            and metadata.get("present") is True
            and binding_status != "exact"
        ):
            evidence_audit_reasons.append(
                _audit_reason(
                    "audit-evidence-repository-unbound",
                    f"{label.title()} evidence is not bound to the current repository source state.",
                    category="required-evidence-gap",
                    source="mcel-truth-audit-policy",
                    detail={
                        "label": label,
                        "path": _safe_string(metadata.get("path")),
                        "bindingStatus": binding_status,
                    },
                )
            )

    loader_failures = sorted(
        [
            dict(item)
            for item in loader_diagnostics
            if isinstance(item, Mapping) and item.get("status") == "failed"
        ],
        key=lambda item: _safe_string(item.get("path")),
    )
    audit_level_reasons = evidence_audit_reasons + [
        _audit_reason(
            "audit-authority-load-failed",
            "A statically discovered MCEL domain adapter failed to load during the repository audit.",
            category="audit-integrity-failure",
            source="mcel-truth-audit-loader",
            detail={
                "path": _safe_string(item.get("path")),
                "error": _safe_dict(item.get("error")),
            },
        )
        for item in loader_failures
    ]

    blocking_apps = [app for app in audit_apps if app["enforcement"]["blocking"]]
    app_reason_count = sum(app["enforcement"]["reasonCount"] for app in audit_apps)
    check_failed = bool(audit_level_reasons or blocking_apps)

    promotion_ready = [
        app
        for app in audit_apps
        if app["promotion"].get("eligible") is True
    ]
    nonblocking_finding_count = 0
    blocking_finding_count = 0
    for truth in truth_apps:
        for item in _safe_list(truth.get("findings")):
            if not isinstance(item, Mapping):
                continue
            if item.get("blocking") is True:
                blocking_finding_count += 1
            else:
                nonblocking_finding_count += 1

    summary = {
        "status": "fail" if check_failed else "pass",
        "mode": "application-qualification" if app_id else ("check" if check else "report-only"),
        "appCount": len(audit_apps),
        "blockingAppCount": len(blocking_apps),
        "blockingReasonCount": app_reason_count + len(audit_level_reasons),
        "blockingFindingCount": blocking_finding_count,
        "nonBlockingFindingCount": nonblocking_finding_count,
        "truthStatusCounts": _count_values(app["overallStatus"] for app in audit_apps),
        "declaredLevelCounts": _count_values(app["declaredLevel"] for app in audit_apps),
        "runtimeSurfaceProvenCount": sum(
            app["claims"].get("runtimeSurfaceProven") is True for app in audit_apps
        ),
        "semanticRuntimeProvenCount": sum(
            app["claims"].get("semanticRuntimeProven") is True for app in audit_apps
        ),
        "promotionReadyCount": len(promotion_ready),
        "promotionReadyAppIds": [app["appId"] for app in promotion_ready],
        "evidenceBindingStatuses": {
            "runtime": _safe_string(
                _safe_dict(runtime_metadata.get("repositoryBinding")).get("status")
            ) or "absent",
            "acceptance": _safe_string(
                _safe_dict(acceptance_metadata.get("repositoryBinding")).get("status")
            ) or "absent",
        },
        "evidenceInputStatuses": {
            "runtime": evidence_input_status("runtime", runtime_metadata),
            "acceptance": evidence_input_status("acceptance", acceptance_metadata),
        },
    }

    return {
        "schema": APPLICATION_REPORT_SCHEMA if app_id else REPORT_SCHEMA,
        "version": APPLICATION_REPORT_SCHEMA if app_id else REPORT_VERSION,
        "generatedAt": _safe_string(truth_snapshot.get("generatedAt")),
        "configuration": {
            "check": bool(check),
            **({"qualificationAppId": app_id, "releaseCertificationEligible": False} if app_id else {}),
            "maxEvidenceAgeHours": float(max_evidence_age_hours),
            "requireFreshRuntime": bool(require_fresh_runtime),
            "requireAcceptance": bool(require_acceptance),
            "requireRepositoryMatch": bool(require_repo_match),
            "enforcementAuthority": "McelAppTruthGate findings with blocking=true",
            "legacyAppsBlockingByDefault": False,
        },
        "repositoryProvenance": dict(repository_provenance),
        "evidenceInputs": {
            "runtime": dict(runtime_metadata),
            "acceptance": dict(acceptance_metadata),
        },
        "authorities": dict(authorities),
        "sourceInventory": dict(source_inventory_data),
        "loaderDiagnostics": [dict(item) for item in loader_diagnostics],
        "auditLevelReasons": audit_level_reasons,
        "summary": summary,
        "apps": audit_apps,
        "truthSnapshot": dict(truth_snapshot),
    }


def _markdown_bool(value: Any) -> str:
    return "yes" if value is True else "no"


def render_markdown(report: Mapping[str, Any]) -> str:
    summary = _safe_dict(report.get("summary"))
    configuration = _safe_dict(report.get("configuration"))
    evidence = _safe_dict(report.get("evidenceInputs"))
    apps = [item for item in _safe_list(report.get("apps")) if isinstance(item, Mapping)]

    lines = [
        ("# MCEL application truth qualification — " + configuration["qualificationAppId"]
         if configuration.get("qualificationAppId") else "# MCEL repository truth audit"),
        "",
        f"- Schema: `{_safe_string(report.get('schema'))}`",
        f"- Generated: `{_safe_string(report.get('generatedAt'))}`",
        f"- Mode: `{_safe_string(summary.get('mode'))}`",
        f"- Audit status: **{_safe_string(summary.get('status')).upper()}**",
        f"- Repository fingerprint: `{_safe_string(_safe_dict(report.get('repositoryProvenance')).get('fingerprint'))}`",
        f"- Repository fingerprint scope: `{_safe_string(_safe_dict(report.get('repositoryProvenance')).get('scope'))}`",
        f"- Repository selection method: `{_safe_string(_safe_dict(report.get('repositoryProvenance')).get('selectionMethod'))}`",
        f"- Freshness window: `{configuration.get('maxEvidenceAgeHours')} hours`",
        "",
        "## Evidence inputs",
        "",
    ]

    for key in ("runtime", "acceptance"):
        item = _safe_dict(evidence.get(key))
        binding = _safe_dict(item.get("repositoryBinding"))
        scope = _safe_dict(item.get("evidenceScope"))
        freshness = _safe_dict(item.get("freshness"))
        lines.append(
            f"- {key.title()}: "
            + (
                f"`{_safe_string(item.get('path'))}` "
                f"(selection `{_safe_string(item.get('selection'))}`, "
                f"scope `{_safe_string(scope.get('status')) or 'unknown'}`, "
                f"schema `{_safe_string(item.get('schema')) or 'unknown'}`, "
                f"freshness `{_safe_string(freshness.get('status')) or 'unknown'}`, "
                f"repository binding `{_safe_string(binding.get('status')) or 'unknown'}`, "
                f"sha256 `{_safe_string(item.get('sha256'))}`)"
                if item.get("present") is True
                else f"not supplied; selection `{_safe_string(item.get('selection'))}`, "
                f"checked `{_safe_string(item.get('path'))}`"
            )
        )

        if configuration.get("qualificationAppId"):
            admission = _safe_dict(item.get("applicationAdmission"))
            lines.append(f"  - Qualification admission: `{_safe_string(admission.get('reason'))}`")

    native_proofs = _safe_dict(report.get("nativeOperationalProofs"))
    if native_proofs:
        lines.extend(["", "## Native operational evidence", ""])
        for app_id, proof in sorted(native_proofs.items()):
            lines.append(f"- {app_id}: `{proof.get('status')}` — `{proof.get('reason')}`")
            missing = _safe_list(proof.get("missingRequirementIntentIds"))
            if missing:
                lines.append("  - Unreconciled requirements: " + ", ".join(f"`{item}`" for item in missing))

    lines.extend(
        [
            "",
            "## Summary",
            "",
            f"- Apps evaluated: `{summary.get('appCount', 0)}`",
            f"- Blocking apps: `{summary.get('blockingAppCount', 0)}`",
            f"- Blocking reasons: `{summary.get('blockingReasonCount', 0)}`",
            f"- Runtime surfaces proven: `{summary.get('runtimeSurfaceProvenCount', 0)}`",
            f"- Semantic runtimes proven: `{summary.get('semanticRuntimeProvenCount', 0)}`",
            f"- Promotion-ready apps: `{summary.get('promotionReadyCount', 0)}`",
            f"- Portable package certification: `{summary.get('portableCertificationStatus', 'not-evaluated')}`",
            f"- Portable promotion eligible: `{', '.join(summary.get('portablePromotionEligibleAppIds', [])) or 'none'}`",
            f"- Active portable releases: `{', '.join(summary.get('portableActivePromotionAppIds', [])) or 'none'}`",
            f"- Active release status: `{summary.get('portableActivePromotionStatus', 'not-evaluated')}`",
            "",
            "## App truth",
            "",
            "| App | Declared level | Truth status | Surface proof | Semantic proof | CI | Next promotion |",
            "|---|---|---|---:|---:|---|---|",
        ]
    )

    for app in apps:
        claims = _safe_dict(app.get("claims"))
        enforcement = _safe_dict(app.get("enforcement"))
        promotion = _safe_dict(app.get("promotion"))
        next_level = _safe_string(promotion.get("nextLevel")) or "—"
        if promotion.get("eligible") is True:
            next_label = f"{next_level} (ready)"
        elif promotion.get("eligible") is False:
            next_label = f"{next_level} ({len(_safe_list(promotion.get('missing')))} gap(s))"
        else:
            next_label = next_level
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{_safe_string(app.get('appId'))}`",
                    _safe_string(app.get("declaredLevel")),
                    _safe_string(app.get("overallStatus")),
                    _markdown_bool(claims.get("runtimeSurfaceProven")),
                    _markdown_bool(claims.get("semanticRuntimeProven")),
                    _safe_string(enforcement.get("status")),
                    next_label,
                ]
            )
            + " |"
        )

    blocking_apps = [
        app for app in apps if _safe_dict(app.get("enforcement")).get("blocking") is True
    ]
    lines.extend(["", "## Blocking reasons", ""])
    if not blocking_apps and not _safe_list(report.get("auditLevelReasons")):
        lines.append("None.")
    else:
        for reason in _safe_list(report.get("auditLevelReasons")):
            if isinstance(reason, Mapping):
                lines.append(
                    f"- **repository** `{_safe_string(reason.get('code'))}` — "
                    f"{_safe_string(reason.get('message'))}"
                )
        for app in blocking_apps:
            for reason in _safe_list(_safe_dict(app.get("enforcement")).get("reasons")):
                if isinstance(reason, Mapping):
                    lines.append(
                        f"- **{_safe_string(app.get('appId'))}** "
                        f"`{_safe_string(reason.get('code'))}` — "
                        f"{_safe_string(reason.get('message'))}"
                    )

    lines.extend(["", "## Promotion readiness", ""])
    for app in apps:
        promotion = _safe_dict(app.get("promotion"))
        next_level = promotion.get("nextLevel")
        if not next_level:
            health = "healthy" if promotion.get("currentLevelHealthy") is True else "proof incomplete"
            lines.append(
                f"- `{_safe_string(app.get('appId'))}` is already declared "
                f"`semantic-runtime` ({health})."
            )
            continue
        missing = _safe_list(promotion.get("missing"))
        if promotion.get("eligible") is True:
            lines.append(
                f"- `{_safe_string(app.get('appId'))}` is ready for review toward "
                f"`{_safe_string(next_level)}`."
            )
        else:
            lines.append(
                f"- `{_safe_string(app.get('appId'))}` → `{_safe_string(next_level)}`: "
                + ", ".join(f"`{_safe_string(item)}`" for item in missing)
            )

    lines.extend(
        [
            "",
            "## Enforcement semantics",
            "",
            "- The `McelAppTruthGate` remains the authority for requirements, adapter, surface, runtime, and acceptance findings.",
            "- Default `--check` fails only on truth-gate findings marked `blocking=true` or audit-loader integrity failures.",
            "- Legacy and unenrolled apps are non-blocking merely because they are incomplete.",
            "- Missing or stale runtime evidence is reported separately. Use `--require-fresh-runtime` to make it an explicit CI requirement.",
            "- Missing acceptance proof is reported separately. Use `--require-acceptance` to make it an explicit CI requirement.",
            "- Evidence carrying a different repository fingerprint is rejected and cannot prove app truth.",
            "- Use `--require-repo-match` to reject otherwise unbound legacy evidence.",
            "- `--release-gate` requires fresh exact-source canonical functional acceptance, not FLOG or composite semantic-runtime maturity. Run FLOG diagnostics and explicit runtime qualification separately.",
            "- Standalone Calculator and Code Editor portable proof is a separate opt-in certification; it does not gate host release.",
            "- Portable-package certification is a separate bounded-fixture claim; it never changes app authoring or production authority.",
            "- Promotion readiness is advisory and never mutates the app-surface registry.",
            "",
        ]
    )
    if configuration.get("qualificationAppId"):
        lines.extend([
            "## Application qualification boundary", "",
            "- Application qualification always enforces exact-source, fresh runtime and acceptance evidence,",
            "  complete scenario and contract coverage, and proven semantic runtime for the selected app.",
            "- This report cannot satisfy repository-wide release or portable promotion certification.", "",
        ])
    return "\n".join(lines)


def write_report_files(report: Mapping[str, Any], output_dir: Path) -> dict[str, str]:
    app_id = _safe_dict(report.get("configuration")).get("qualificationAppId")
    if app_id:
        output_dir = output_dir / "apps" / app_id
    stem = "mcel-application-truth-audit" if app_id else "mcel-repository-truth-audit"
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / (stem + ".json")
    markdown_path = output_dir / (stem + ".md")
    if app_id and any(path.is_symlink() or (path.exists() and path.stat().st_nlink > 1)
                      for path in (json_path, markdown_path)):
        raise McelTruthAuditError("Application qualification cannot write linked report files.")
    json_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    markdown_path.write_text(render_markdown(report) + "\n", encoding="utf-8")
    return {
        "json": str(json_path),
        "markdown": str(markdown_path),
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate and optionally enforce the repository-wide MCEL app truth audit."
    )
    parser.add_argument("--app", help="Qualify one active canonical application; never certify a release.")
    parser.add_argument(
        "--runtime-evidence",
        type=Path,
        help=(
            "FLOG/runtime evidence JSON. When omitted, the audit uses "
            f"{DEFAULT_RUNTIME_EVIDENCE} if present."
        ),
    )
    parser.add_argument(
        "--acceptance-evidence",
        type=Path,
        help=(
            "Acceptance evidence JSON. When omitted, the audit uses "
            f"{DEFAULT_ACCEPTANCE_EVIDENCE} if present."
        ),
    )
    parser.add_argument(
        "--latest-runtime-evidence",
        action="store_true",
        help=(
            "Select the newest schema-valid canonical FLOG report under "
            f"{RUNTIME_EVIDENCE_SEARCH_ROOT}; declared partial reports are ignored."
        ),
    )
    parser.add_argument(
        "--latest-acceptance-evidence",
        action="store_true",
        help=(
            "Select the newest canonical acceptance report under "
            f"{ACCEPTANCE_EVIDENCE_SEARCH_ROOT}; declared partial reports are ignored."
        ),
    )
    parser.add_argument(
        "--max-evidence-age-hours",
        type=float,
        default=float(DEFAULT_MAX_EVIDENCE_AGE_HOURS),
        help="Freshness window for runtime evidence (default: 168 hours / 7 days).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Report directory (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Return exit code 1 when declared MCEL policy violations are blocking.",
    )
    parser.add_argument(
        "--require-fresh-runtime",
        action="store_true",
        help="In addition to declared violations, require fresh passing runtime proof for enrolled apps.",
    )
    parser.add_argument(
        "--require-acceptance",
        action="store_true",
        help="In addition to declared violations, require passing evidence for declared acceptance contracts.",
    )
    parser.add_argument(
        "--require-repo-match",
        action="store_true",
        help="Require selected evidence to declare the exact current repository fingerprint.",
    )
    parser.add_argument(
        "--release-gate",
        action="store_true",
        help=(
            "Release-grade functional gate: require fresh canonical acceptance and exact "
            "repository matching. FLOG and standalone portable promotion are excluded."
        ),
    )
    parser.add_argument(
        "--portable-certificate", type=Path,
        help=f"Canonical source-bound 19-intent portable certificate (default: {DEFAULT_PORTABLE_CERTIFICATE}).",
    )
    parser.add_argument(
        "--require-portable-certification", action="store_true",
        help="Block Calculator/Code Editor portable promotion without a current, independently verified certificate.",
    )
    parser.add_argument(
        "--require-portable-promotion", action="store_true",
        help="Require active, source-bound portable release slots for Calculator and Code Editor; does not imply host-route promotion.",
    )
    parser.add_argument(
        "--no-write",
        action="store_true",
        help="Do not write JSON/Markdown artifacts.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the complete JSON audit to stdout.",
    )
    parser.add_argument(
        "--now",
        default="",
        help="ISO-8601 evaluation time for reproducible audits; defaults to current UTC.",
    )
    parser.add_argument(
        "--node",
        default="",
        help=(
            "Explicit Node.js executable path. When omitted, the audit searches PATH "
            "and then Playwright's bundled Node runtime."
        ),
    )
    return parser.parse_args(argv)


def apply_portable_certification(
    report: dict[str, Any], *, repo: Path, certificate_path: Path,
    required: bool, now: str, max_evidence_age_hours: float,
) -> dict[str, Any]:
    """Independent proof gate, separate from browser truth's maturity authority.

    This marks portable-package *promotion eligibility*, never mutates package
    manifests, registry maturity, or the browser truth snapshot.
    """
    if str(repo) not in sys.path:
        sys.path.insert(0,str(repo))
    from main_computer.mcel_portable_certification import verify_certificate

    if not certificate_path.is_absolute():
        certificate_path=repo/certificate_path
    if not certificate_path.is_file():
        verdict={"status":"missing","passed":False,"reasons":["portable-certificate-missing"],"eligibleAppIds":[]}
    else:
        try:
            certificate=json.loads(certificate_path.read_text(encoding="utf-8"))
            evaluation_time=_parse_timestamp(now)
            from datetime import datetime, timezone
            moment=datetime.fromtimestamp(evaluation_time,timezone.utc) if evaluation_time else None
            verdict=verify_certificate(certificate,repo,now=moment,max_age_hours=max_evidence_age_hours)
        except (OSError,ValueError,TypeError,KeyError,OverflowError) as exc:
            verdict={"status":"refused","passed":False,"reasons":["portable-certificate-unreadable",str(exc)],"eligibleAppIds":[]}

    eligible=[]
    for app in report.get("apps",[]):
        if app.get("appId") not in ("calculator","code-editor"):
            continue
        truth_ok=not bool(_safe_dict(app.get("enforcement")).get("blocking"))
        promoted=(verdict.get("passed") is True and app["appId"] in verdict.get("eligibleAppIds",[]) and truth_ok)
        app["portablePromotion"]={
            "eligible": promoted, "status":"eligible" if promoted else "refused",
            "scope":"independent-package-bounded-semantic-fixtures",
            "sourceAuthorityModified":False,
            "reasons":[] if promoted else (["app-truth-policy-blocking"] if not truth_ok else list(verdict.get("reasons",[]))),
        }
        if promoted:eligible.append(app["appId"])

    report["portableCertification"]={
        "schema":"mcel.portable-audit-verdict.v1",
        "path":_repo_display_path(certificate_path,repo),
        "required":required,
        "status":verdict.get("status","refused"),
        "passed":verdict.get("passed") is True,
        "reasons":list(verdict.get("reasons",[])),
        "eligibleAppIds":sorted(eligible),
        "repositoryFingerprint":verdict.get("repositoryFingerprint"),
        "packageFingerprints":verdict.get("packageFingerprints"),
    }
    summary=report["summary"]
    summary["portablePromotionEligibleAppIds"]=sorted(eligible)
    summary["portableCertificationStatus"]=verdict.get("status","refused")
    report["configuration"]["requirePortableCertification"]=required
    if required and sorted(eligible)!=["calculator","code-editor"]:
        report["auditLevelReasons"].append(_audit_reason(
            "audit-portable-certification-not-proven",
            "Independent Calculator and Code Editor 19-intent source-bound proof is missing or refused.",
            category="required-evidence-gap",source="mcel-portable-certification",
            detail={"status":verdict.get("status"),"reasons":verdict.get("reasons",[]),
                    "eligibleAppIds":sorted(eligible)},
        ))
        summary["status"]="fail"
        summary["blockingReasonCount"]+=1
    return report


def apply_active_portable_promotion(report: dict[str, Any], *, repo: Path,
                                    required: bool) -> dict[str, Any]:
    """Verify actual portable release activation separately from semantic maturity."""
    from main_computer.mcel_portable_promotion import validate_active
    active=[]
    outcomes={}
    summary=report.get("summary") or {}
    bindings=summary.get("evidenceBindingStatuses") or {}
    prerequisites_exact=(bindings.get("runtime")=="exact" and
        bindings.get("acceptance")=="exact" and
        (report.get("portableCertification") or {}).get("passed") is True and
        summary.get("status")=="pass")
    for app_id in ("calculator", "code-editor"):
        result=validate_active(repo,app_id)
        if result.get("valid") is True and not prerequisites_exact:
            result={"status":"refused","valid":False,"appId":app_id,
                    "reasons":["canonical-evidence-or-certificate-not-exact"]}
        outcomes[app_id]=result
        if result.get("valid") is True:
            active.append(app_id)
    for app in report.get("apps",[]):
        if app.get("appId") in outcomes:
            item=outcomes[app["appId"]]
            app["portableRelease"]={"status":item.get("status"),"active":item.get("valid") is True,
                                    "transactionId":item.get("transactionId"),
                                    "reasons":item.get("reasons",[]),
                                    "productionHostRouteChanged":False}
    report["activePortableReleases"]={"schema":"mcel.portable-package-promotion-audit.v1",
        "status":"pass" if len(active)==2 else "incomplete", "required":required,
        "activeAppIds":sorted(active),"applications":outcomes,
        "productionHostRouteChanged":False}
    report["summary"]["portableActivePromotionAppIds"]=sorted(active)
    report["summary"]["portableActivePromotionStatus"]="pass" if len(active)==2 else "incomplete"
    report["configuration"]["requirePortablePromotion"]=required
    if required and len(active)!=2:
        report["auditLevelReasons"].append(_audit_reason(
            "audit-portable-active-promotion-incomplete",
            "Calculator and Code Editor do not both have current validated portable package releases.",
            category="required-evidence-gap",source="mcel-portable-promotion",
            detail={"activeAppIds":active,"applications":outcomes},
        ))
        report["summary"]["status"]="fail"
        report["summary"]["blockingReasonCount"]+=1
    return report

def release_truth_snapshot(snapshot: Mapping[str, Any], retired: frozenset[str]) -> dict[str, Any]:
    """Exclude production-retired identities before deriving release enforcement.

    Preserve every remaining truth row and recompute snapshot counts. The
    diagnostic snapshot and all source/evidence admission rules are unchanged.
    """
    apps = [app for app in snapshot["apps"] if app["appId"] not in retired]
    return {**snapshot, "apps": apps, "appIds": [app["appId"] for app in apps],
            "appCount": len(apps),
            "statusCounts": _count_values(app["overallStatus"] for app in apps),
            "findingCounts": _count_values(code for app in apps for code in app["findingCodes"])}


def run_audit(args: argparse.Namespace, *, repo: Path | None = None) -> dict[str, Any]:
    repo = (repo or repo_root_from_script()).resolve()
    if args.max_evidence_age_hours < 0:
        raise McelTruthAuditError("--max-evidence-age-hours must be non-negative.")

    release_gate = bool(getattr(args, "release_gate", False))
    app_id = getattr(args, "app", None)
    scenarios = []
    if app_id is not None:
        if (release_gate or getattr(args, "require_portable_certification", False)
                or getattr(args, "require_portable_promotion", False) or getattr(args, "portable_certificate", None)):
            raise McelTruthAuditError("--app cannot be combined with release or portable certification options.")
        from main_computer.flog_mcel_runtime_smoke import build_scenarios
        if not app_id:
            raise McelTruthAuditError("--app requires an active canonical application ID.")
        try:
            scenarios = build_scenarios(repo, apps=[app_id])
        except ValueError as exc:
            raise McelTruthAuditError(str(exc)) from exc
    check = bool(args.check or release_gate or app_id)
    if release_gate and (args.require_fresh_runtime or getattr(args, "require_portable_promotion", False)
                         or getattr(args, "require_portable_certification", False)
                         or getattr(args, "portable_certificate", None)):
        raise McelTruthAuditError("Run explicit runtime qualification or portable certification/promotion separately from --release-gate; neither is host release evidence.")
    require_fresh_runtime = bool(args.require_fresh_runtime or app_id)
    require_acceptance = bool(args.require_acceptance or release_gate or app_id)
    require_repo_match = bool(getattr(args, "require_repo_match", False) or release_gate or app_id)
    latest_runtime = bool(getattr(args, "latest_runtime_evidence", False))
    latest_acceptance = bool(getattr(args, "latest_acceptance_evidence", False))

    # Do not discover or parse FLOG in release mode. Diagnostic evidence
    # cannot influence release decisions, even if corrupt or explicitly selected.
    if release_gate:
        runtime_path, runtime_selection, runtime_explicit = None, "release-excluded", False
    else:
        runtime_path, runtime_selection, runtime_explicit = select_evidence_path(
            repo=repo,
            requested_path=args.runtime_evidence,
            use_latest=latest_runtime,
            default_path=DEFAULT_RUNTIME_EVIDENCE,
            search_root=RUNTIME_EVIDENCE_SEARCH_ROOT,
            label="runtime",
            app_id=app_id,
        )
    acceptance_path, acceptance_selection, acceptance_explicit = select_evidence_path(
        repo=repo,
        requested_path=args.acceptance_evidence,
        use_latest=latest_acceptance,
        default_path=DEFAULT_ACCEPTANCE_EVIDENCE,
        search_root=ACCEPTANCE_EVIDENCE_SEARCH_ROOT,
        label="acceptance",
        app_id=app_id,
    )

    runtime = load_evidence(
        selected_path=runtime_path,
        selection=runtime_selection,
        explicit=runtime_explicit,
        fallback_display_path=RUNTIME_EVIDENCE_SEARCH_ROOT,
        repo=repo,
        label="runtime",
    )
    acceptance = load_evidence(
        selected_path=acceptance_path,
        selection=acceptance_selection,
        explicit=acceptance_explicit,
        fallback_display_path=ACCEPTANCE_EVIDENCE_SEARCH_ROOT,
        repo=repo,
        label="acceptance",
    )

    repository_provenance = build_repository_provenance(repo)
    runtime_binding = evidence_binding(runtime, repository_provenance)
    acceptance_binding = evidence_binding(acceptance, repository_provenance)
    now = _safe_string(args.now) or _utc_now_iso()
    runtime_metadata = dict(runtime.metadata)
    runtime_metadata["repositoryBinding"] = runtime_binding
    runtime_metadata["freshness"] = evidence_freshness(
        runtime_metadata,
        now=now,
        max_age_hours=float(args.max_evidence_age_hours),
    )
    acceptance_metadata = dict(acceptance.metadata)
    acceptance_metadata["repositoryBinding"] = acceptance_binding
    acceptance_metadata["freshness"] = evidence_freshness(
        acceptance_metadata,
        now=now,
        max_age_hours=float(args.max_evidence_age_hours),
    )

    if app_id:
        for evidence, metadata in ((runtime, runtime_metadata), (acceptance, acceptance_metadata)):
            metadata["applicationAdmission"] = _application_evidence_admission(repo, evidence, metadata, app_id, scenarios)
    eligible_runtime = truth_eligible_evidence(EvidenceInput(runtime.value, runtime_metadata), runtime_binding, app_id=app_id)
    eligible_acceptance = truth_eligible_evidence(EvidenceInput(acceptance.value, acceptance_metadata), acceptance_binding, app_id=app_id)
    native_proofs = ({} if release_gate else _native_operational_proofs(
        repo, eligible_runtime, eligible_acceptance, runtime_metadata=runtime_metadata,
        acceptance_metadata=acceptance_metadata, qualification_app=app_id))
    bridge = run_truth_gate(
        repo=repo,
        runtime_evidence=eligible_runtime,
        acceptance_evidence=eligible_acceptance,
        native_operational_proofs=native_proofs,
        package_proofs=_admitted_package_proofs(
            repo, repository_provenance=repository_provenance,
            now=now, max_age_hours=float(args.max_evidence_age_hours),
        ),
        host_bound_semantic_proofs=(
            _admitted_host_bound_semantic_proofs(
                repo, repository_provenance=repository_provenance,
                now=now, max_age_hours=float(args.max_evidence_age_hours),
            )
            if _native_evidence_inputs_ready(runtime_metadata, acceptance_metadata, app_id=app_id)
            else {}
        ),
        browser_bindings=(
            _admitted_browser_bindings(eligible_runtime)
            if _evidence_input_ready(runtime_metadata, app_id=app_id)
            else {}
        ),
        now=now,
        max_evidence_age_ms=round(args.max_evidence_age_hours * 60 * 60 * 1000),
        node_executable=_safe_string(args.node) or None,
        app_id=app_id,
    )
    snapshot = _safe_dict(bridge.get("truthSnapshot"))
    if release_gate:
        from main_computer.mcel_application_authority import retired_application_ids
        retired = retired_application_ids()
        snapshot = release_truth_snapshot(snapshot, retired)
    report = build_audit_report(
        truth_snapshot=snapshot,
        loader_diagnostics=[
            item
            for item in _safe_list(bridge.get("loaderDiagnostics"))
            if isinstance(item, Mapping)
        ],
        authorities=_safe_dict(bridge.get("authorities")),
        source_inventory_data=_safe_dict(bridge.get("sourceInventory")),
        runtime_metadata=runtime_metadata,
        acceptance_metadata=acceptance_metadata,
        repository_provenance=repository_provenance,
        check=check,
        require_fresh_runtime=require_fresh_runtime,
        require_acceptance=require_acceptance,
        require_repo_match=require_repo_match,
        max_evidence_age_hours=float(args.max_evidence_age_hours),
        app_id=app_id,
    )
    report["nativeOperationalProofs"] = native_proofs
    report["configuration"]["releaseGate"] = release_gate
    if release_gate:
        report["retiredApplications"] = sorted(retired)
        report["configuration"]["releaseRuntimePolicy"] = "flog-excluded"
        # Reuse the selected-app contract validator, not a new proof format.
        from main_computer import mcel_acceptance_runner as runner
        registry = runner.load_requirements_registry(repo)
        contracts = runner.acceptance_contracts(registry)
        enrolled = {block.app for block in contracts}
        expected_scope = runner.build_evidence_scope(
            selected_apps=(), covered_apps=enrolled, all_apps=enrolled)
        value = acceptance.value
        if (not _evidence_input_ready(acceptance_metadata)
                or not _matches_evidence_schema(value, label="acceptance")
                or not isinstance(value, Mapping)
                or value.get("evidenceScope") != expected_scope):
            report["auditLevelReasons"].append(_audit_reason(
                "audit-release-acceptance-not-admitted",
                "Release requires fresh, exact-source, complete canonical acceptance evidence.",
                category="required-evidence-gap", source="mcel-truth-audit-policy",
            ))
        else:
            _, bindings, _ = runner.discover_acceptance_sources(repo, registry)
            due_apps = sorted({block.app for block in contracts
                               if block.status in runner.ENFORCEABLE_STATUSES} - retired)
            unhealthy = [app for app in due_apps if not _native_effect_contracts_pass(
                repo, registry, app, value, bindings=bindings)]
            if unhealthy:
                report["auditLevelReasons"].append(_audit_reason(
                    "audit-release-acceptance-contracts-not-proven",
                    "Enrolled functional acceptance contracts lack complete passing executions.",
                    category="required-evidence-gap", source="mcel-truth-audit-policy",
                    detail={"appIds": unhealthy},
                ))
        report["summary"]["blockingReasonCount"] = (
            sum(app["enforcement"]["reasonCount"] for app in report["apps"])
            + len(report["auditLevelReasons"]))
        if report["auditLevelReasons"]:
            report["summary"]["status"] = "fail"
    if app_id:
        return report
    if release_gate:
        # Standalone portable products have a separate proof/promotion policy.
        # Do not even load or verify their receipts in host certification.
        report["configuration"]["requirePortableCertification"] = False
        report["configuration"]["requirePortablePromotion"] = False
        report["summary"]["portableCertificationStatus"] = "not-required-for-release"
        report["summary"]["portableActivePromotionStatus"] = "not-required-for-release"
        report["summary"]["portablePromotionEligibleAppIds"] = []
        report["summary"]["portableActivePromotionAppIds"] = []
        return report
    portable_path=getattr(args,"portable_certificate",None) or DEFAULT_PORTABLE_CERTIFICATE
    report=apply_portable_certification(
        report,repo=repo,certificate_path=portable_path,
        required=bool(getattr(args,"require_portable_certification",False)),
        now=now,max_evidence_age_hours=float(args.max_evidence_age_hours),
    )
    report=apply_active_portable_promotion(report,repo=repo,
        required=bool(getattr(args,"require_portable_promotion",False)))
    return report


def _print_summary(report: Mapping[str, Any], paths: Mapping[str, str] | None) -> None:
    summary = _safe_dict(report.get("summary"))
    print(report.get("version", REPORT_VERSION))
    if _safe_dict(report.get("configuration")).get("qualificationAppId"):
        print(f"application: {report['configuration']['qualificationAppId']}")
    print(f"status: {summary.get('status', 'unknown')}")
    print(f"mode: {summary.get('mode', 'unknown')}")
    print(f"apps: {summary.get('appCount', 0)}")
    print(f"blocking_apps: {summary.get('blockingAppCount', 0)}")
    print(f"blocking_reasons: {summary.get('blockingReasonCount', 0)}")
    print(f"truth_status_counts: {summary.get('truthStatusCounts', {})}")
    print(f"declared_level_counts: {summary.get('declaredLevelCounts', {})}")
    print(f"runtime_surface_proven: {summary.get('runtimeSurfaceProvenCount', 0)}")
    print(f"semantic_runtime_proven: {summary.get('semanticRuntimeProvenCount', 0)}")
    for app_id, proof in sorted(_safe_dict(report.get("nativeOperationalProofs")).items()):
        print(f"native_operational_evidence: {app_id} {proof.get('status')} {proof.get('reason')}")
    print(f"promotion_ready: {summary.get('promotionReadyAppIds', [])}")
    print(f"portable_certification: {summary.get('portableCertificationStatus', 'not-evaluated')}")
    print(f"portable_active_releases: {summary.get('portableActivePromotionAppIds', [])}")
    print(f"evidence_bindings: {summary.get('evidenceBindingStatuses', {})}")
    print(f"evidence_statuses: {summary.get('evidenceInputStatuses', {})}")
    if paths:
        print(f"json: {paths.get('json', '')}")
        print(f"markdown: {paths.get('markdown', '')}")


def _write_stdout(text: str) -> None:
    """Write potentially large JSON safely even when stdout is non-blocking."""

    data = text.encode(getattr(sys.stdout, "encoding", None) or "utf-8", errors="replace")
    try:
        fd = sys.stdout.fileno()
    except (AttributeError, OSError):
        sys.stdout.write(text)
        sys.stdout.flush()
        return

    offset = 0
    while offset < len(data):
        try:
            written = os.write(fd, data[offset : offset + 65536])
            if written <= 0:
                raise McelTruthAuditError("stdout closed while writing the audit report.")
            offset += written
        except BlockingIOError:
            select.select([], [fd], [], 1.0)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run_audit(args)
        paths: dict[str, str] | None = None
        if not args.no_write:
            output_dir = _resolve_repo_path(args.output_dir, repo_root_from_script())
            paths = write_report_files(report, output_dir)
            report["artifacts"] = paths

        if args.json:
            _write_stdout(json.dumps(report, indent=2, sort_keys=True) + "\n")
        else:
            _print_summary(report, paths)

        if (
            _safe_dict(report.get("configuration")).get("check") is True
            and _safe_dict(report.get("summary")).get("status") == "fail"
        ):
            return 1
        return 0
    except McelTruthAuditError as exc:
        print(f"mcel truth audit error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
