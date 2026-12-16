"""Structural validation for generated MCEL application packages."""

from __future__ import annotations

import json
import re
import tempfile
from functools import lru_cache
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


PACKAGE_SCHEMA = "mcel.application-package.v1"
BLUEPRINT_SCHEMA = "mcel.application-blueprint.v1"
PACKAGE_ACCEPTANCE_BINDING_SCHEMA = "mcel.package-acceptance-bindings.v1"
REQUIRED_PACKAGE_FILES = (
    "mcel.app.json",
    "requirements.md",
    "blueprint.json",
    "contracts/domain.js",
    "contracts/intents.js",
    "contracts/adapter.js",
    "contracts/surface.js",
    "contracts/layout.js",
    "contracts/observation.js",
    "contracts/acceptance.js",
    "src/index.html",
    "src/app.js",
    "src/app.css",
    "tests/mcel_acceptance_bindings.json",
    "tests/test_acceptance.py",
    "tests/test_package.py",
    "tests/test_operations.py",
    "tests/test_surface.py",
    "tests/test_browser.py",
    "tests/test_truth.py",
)
SHADOW_PACKAGE_FILES = tuple(
    path for path in REQUIRED_PACKAGE_FILES
    if not path.startswith("src/")
) + ("application.js",)
REQUIRED_REQUIREMENTS_BLOCKS = {
    "mcel-app",
    "mcel-use-case",
    "mcel-region",
    "mcel-requirement",
    "mcel-intent",
    "mcel-acceptance",
    "mcel-finding",
}
FENCE_PATTERN = re.compile(r"```(mcel-[a-z-]+)\n(.*?)\n```", re.DOTALL)
ID_PATTERN = re.compile(r"^id:\s*(\S+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class PackageValidationIssue:
    code: str
    message: str
    path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "path": self.path}


@dataclass(frozen=True)
class PackageValidationResult:
    ok: bool
    errors: tuple[PackageValidationIssue, ...]
    warnings: tuple[PackageValidationIssue, ...]
    file_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "file_count": self.file_count,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
        }


def _safe_manifest_path(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw:
        return None
    normalized = raw.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or ".." in path.parts or "." in path.parts:
        return None
    return path.as_posix()


def _load_json(files: Mapping[str, str], path: str, errors: list[PackageValidationIssue]) -> Any:
    raw = files.get(path)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        errors.append(
            PackageValidationIssue(
                code="invalid-json",
                message=f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}",
                path=path,
            )
        )
        return None


def _manifest_references(manifest: Mapping[str, Any]) -> list[tuple[str, Any]]:
    references: list[tuple[str, Any]] = [
        ("requirements", manifest.get("requirements")),
        ("blueprint", manifest.get("blueprint")),
    ]
    for group_name in ("authoring", "contracts", "runtime"):
        group = manifest.get(group_name)
        if isinstance(group, dict):
            for key, value in sorted(group.items()):
                if group_name == "authoring" and key in {"schema", "status"}:
                    continue
                references.append((f"{group_name}.{key}", value))
    tests = manifest.get("tests")
    if isinstance(tests, dict):
        references.append(("tests.root", tests.get("root")))
        references.append(("tests.acceptanceBindings", tests.get("acceptanceBindings")))
    return references




def _selector_source_path(raw: Any) -> PurePosixPath | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    source = raw.strip().split("::", 1)[0].replace("\\", "/")
    path = PurePosixPath(source)
    if path.is_absolute() or not path.parts or "." in path.parts or ".." in path.parts or path.suffix != ".py":
        return None
    return path


def _requirements_acceptance_contracts(requirements: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for match in FENCE_PATTERN.finditer(requirements):
        if match.group(1) != "mcel-acceptance":
            continue
        body = match.group(2)
        identifier = ID_PATTERN.search(body)
        app_match = re.search(r"^app:\s*(\S+)\s*$", body, re.MULTILINE)
        if identifier:
            result[identifier.group(1)] = app_match.group(1) if app_match else ""
    return result


def _validate_acceptance_bindings(
    normalized: Mapping[str, str],
    manifest: Mapping[str, Any],
    requirements: str,
    errors: list[PackageValidationIssue],
) -> None:
    tests = manifest.get("tests")
    if not isinstance(tests, Mapping):
        errors.append(PackageValidationIssue("missing-tests-contract", "Manifest tests contract is missing.", "mcel.app.json"))
        return
    tests_root = _safe_manifest_path(tests.get("root"))
    bindings_path = _safe_manifest_path(tests.get("acceptanceBindings"))
    if tests_root is None:
        errors.append(PackageValidationIssue("unsafe-manifest-reference", "Manifest reference tests.root is invalid.", "mcel.app.json"))
        return
    if bindings_path is None:
        errors.append(PackageValidationIssue("unsafe-manifest-reference", "Manifest reference tests.acceptanceBindings is invalid.", "mcel.app.json"))
        return
    tests_root_path = PurePosixPath(tests_root)
    try:
        PurePosixPath(bindings_path).relative_to(tests_root_path)
    except ValueError:
        errors.append(PackageValidationIssue("package-acceptance-bindings-outside-tests-root", "Package acceptance binding file must remain beneath the declared tests root.", bindings_path))
    payload = _load_json(normalized, bindings_path, errors)
    if not isinstance(payload, Mapping):
        return
    if payload.get("schema") != PACKAGE_ACCEPTANCE_BINDING_SCHEMA:
        errors.append(PackageValidationIssue("unsupported-package-acceptance-binding-schema", "Package acceptance binding file uses an unsupported schema.", bindings_path))
    app_id = manifest.get("appId")
    if payload.get("appId") != app_id:
        errors.append(PackageValidationIssue("acceptance-binding-app-id-mismatch", "Package acceptance binding appId must equal manifest appId.", bindings_path))
    declared_contracts = _requirements_acceptance_contracts(requirements)
    binding_ids: set[str] = set()
    contract_ids: set[str] = set()
    bindings = payload.get("bindings")
    if not isinstance(bindings, list) or not bindings:
        errors.append(PackageValidationIssue("missing-package-acceptance-bindings", "Package acceptance binding file must contain a non-empty bindings list.", bindings_path))
        return
    for index, binding in enumerate(bindings):
        label = f"Package acceptance binding #{index + 1}"
        if not isinstance(binding, Mapping):
            errors.append(PackageValidationIssue("invalid-package-acceptance-binding", f"{label} must be an object.", bindings_path))
            continue
        binding_id = binding.get("id")
        contract_id = binding.get("acceptanceContractId")
        runner = binding.get("runner", "pytest")
        selectors = binding.get("selectors")
        if not isinstance(binding_id, str) or not binding_id:
            errors.append(PackageValidationIssue("missing-package-acceptance-binding-id", f"{label} requires id.", bindings_path))
        elif binding_id in binding_ids:
            errors.append(PackageValidationIssue("duplicate-package-acceptance-binding-id", f"Duplicate package acceptance binding id {binding_id!r}.", bindings_path))
        else:
            binding_ids.add(binding_id)
        if not isinstance(contract_id, str) or not contract_id:
            errors.append(PackageValidationIssue("missing-package-acceptance-contract-id", f"{label} requires acceptanceContractId.", bindings_path))
        elif contract_id in contract_ids:
            errors.append(PackageValidationIssue("duplicate-package-acceptance-contract-target", f"Multiple package bindings target {contract_id!r}.", bindings_path))
        else:
            contract_ids.add(contract_id)
            if contract_id not in declared_contracts:
                errors.append(PackageValidationIssue("unknown-package-acceptance-contract", f"Package binding targets unknown acceptance contract {contract_id!r}.", bindings_path))
            elif declared_contracts[contract_id] != app_id:
                errors.append(PackageValidationIssue("package-acceptance-contract-app-id-mismatch", f"Acceptance contract {contract_id!r} does not belong to manifest appId.", "requirements.md"))
        if runner != "pytest":
            errors.append(PackageValidationIssue("unsupported-package-acceptance-runner", f"{label} uses unsupported runner {runner!r}.", bindings_path))
        if not isinstance(selectors, list) or not selectors:
            errors.append(PackageValidationIssue("missing-package-acceptance-selectors", f"{label} requires pytest selectors.", bindings_path))
            continue
        for selector in selectors:
            source = _selector_source_path(selector)
            if source is None:
                errors.append(PackageValidationIssue("unsafe-package-acceptance-selector", f"Unsafe or unsupported package acceptance selector {selector!r}.", bindings_path))
                continue
            try:
                source.relative_to(tests_root_path)
            except ValueError:
                errors.append(PackageValidationIssue("package-acceptance-selector-outside-tests-root", f"Package acceptance selector {selector!r} escapes the declared tests root.", bindings_path))
                continue
            if source.as_posix() not in normalized:
                errors.append(PackageValidationIssue("missing-package-acceptance-selector", f"Package acceptance selector {selector!r} does not resolve.", source.as_posix()))

PAIRED_AUTHORING_FORMAT = "mcel.paired-html-js.v1"
PAIRED_TEMPLATE_VERSION = "2.0.0"
PAIRED_TEMPLATE_ID = "mcel.canonical-application-template"
PAIRED_REQUIRED_FILES = (
    "mcel.app.json", "application.html", "application.js", "requirements.md", "tests/test_source_contract.py"
)
PAIRED_UNPROVEN_BRIDGES = ("host-route-adoption", "browser-runtime-acceptance")


@lru_cache(maxsize=128)
def _paired_compiler_errors(
    html_source: str, js_source: str, app_id: str | None, title: str | None,
) -> tuple[tuple[str, str], ...]:
    """Use the existing paired DSL compiler as the authority, without modifying any host route."""
    from main_computer.mcel_dsl_compiler import compile_dsl_application

    with tempfile.TemporaryDirectory(prefix="mcel-paired-source-") as directory:
        root = Path(directory)
        (root / "application.html").write_text(html_source, encoding="utf-8")
        (root / "application.js").write_text(js_source, encoding="utf-8")
        try:
            report = compile_dsl_application(root / "application.js", write_candidate=False)
        except Exception as exc:
            return (("paired-source-compiler-error", f"Paired compiler raised {type(exc).__name__}: {exc}"),)
        if not report.valid:
            return tuple(
                (str(item.get("code", "paired-source-invalid")), str(item.get("message", "Paired compilation failed")))
                for item in report.diagnostics
            ) or (("paired-source-invalid", "Paired compilation failed without diagnostics"),)
        application = report.normalized_ir.get("application", {})
        if not isinstance(application, dict) or (app_id is not None and application.get("appId") != app_id):
            return (("paired-app-id-mismatch", "Compiled DSL appId must equal the package manifest appId"),)
        if title is not None and application.get("title") != title:
            return (("paired-app-title-mismatch", "Compiled DSL title must equal the package manifest title"),)
        frontend = report.normalized_ir.get("provenance", {}).get("frontend", {})
        source_files = frontend.get("sourceFiles", ())
        names = {Path(item.get("path", "")).name for item in source_files if isinstance(item, dict)}
        if names != {"application.html", "application.js"}:
            return (("paired-source-provenance-missing", "Compiled IR must cite both author-owned source files"),)
        return ()


def _validate_paired_package_files(
    normalized: Mapping[str, str],
    *,
    expected_app_id: str | None,
    expected_title: str | None,
    expected_template_id: str | None,
    expected_template_version: str | None,
) -> PackageValidationResult:
    """Strict, opt-in V2 package gate. Historical JS-only packages use the unchanged V1 validator."""
    errors: list[PackageValidationIssue] = []
    for path in PAIRED_REQUIRED_FILES:
        if path not in normalized:
            errors.append(PackageValidationIssue("missing-paired-file", "Paired template requires this file.", path))

    for path, source in normalized.items():
        if path.startswith(("contracts/", "src/")) or path in {"layout.js", "surface.js", "blueprint.json"}:
            errors.append(PackageValidationIssue(
                "second-presentation-authority", "A paired package must not include a second authored runtime or layout tree.", path
            ))
        if _safe_manifest_path(path) != path:
            errors.append(PackageValidationIssue("unsafe-package-path", "Invalid normalized package path.", path))
        if not isinstance(source, str):
            errors.append(PackageValidationIssue("non-text-template-output", "Package source must be UTF-8 text.", path))
        elif "\r" in source:
            errors.append(PackageValidationIssue("non-canonical-line-ending", "Package source must use LF line endings.", path))

    manifest = _load_json(normalized, "mcel.app.json", errors)
    if not isinstance(manifest, dict):
        errors.append(PackageValidationIssue("missing-paired-manifest", "The paired package requires a manifest object.", "mcel.app.json"))
    else:
        if manifest.get("schema") != PACKAGE_SCHEMA:
            errors.append(PackageValidationIssue("unsupported-package-schema", "Unsupported package schema.", "mcel.app.json"))
        if not isinstance(manifest.get("appId"), str) or not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*", manifest["appId"]):
            errors.append(PackageValidationIssue("invalid-paired-app-id", "A paired package requires a canonical appId.", "mcel.app.json"))
        if not isinstance(manifest.get("title"), str) or not manifest["title"].strip():
            errors.append(PackageValidationIssue("invalid-paired-title", "A paired package requires a title.", "mcel.app.json"))
        if expected_app_id is not None and manifest.get("appId") != expected_app_id:
            errors.append(PackageValidationIssue("app-id-mismatch", "Manifest appId does not match generation input.", "mcel.app.json"))
        if expected_title is not None and manifest.get("title") != expected_title:
            errors.append(PackageValidationIssue("title-mismatch", "Manifest title does not match generation input.", "mcel.app.json"))
        template = manifest.get("template")
        if not isinstance(template, dict) or template.get("id") != PAIRED_TEMPLATE_ID or template.get("version") != PAIRED_TEMPLATE_VERSION:
            errors.append(PackageValidationIssue("invalid-paired-template", "Paired package requires the canonical 2.0.0 template identity.", "mcel.app.json"))
        if expected_template_id is not None and (not isinstance(template, dict) or template.get("id") != expected_template_id):
            errors.append(PackageValidationIssue("template-id-mismatch", "Template identity does not match generation input.", "mcel.app.json"))
        if expected_template_version is not None and (not isinstance(template, dict) or template.get("version") != expected_template_version):
            errors.append(PackageValidationIssue("template-version-mismatch", "Template version does not match generation input.", "mcel.app.json"))
        if manifest.get("authoring") != {
            "format": PAIRED_AUTHORING_FORMAT, "html": "application.html", "script": "application.js"
        }:
            errors.append(PackageValidationIssue("invalid-paired-authoring", "Both source paths must be the canonical HTML+JS pair.", "mcel.app.json"))
        if manifest.get("requirements") != "requirements.md" or manifest.get("tests") != {"root": "tests"}:
            errors.append(PackageValidationIssue("invalid-paired-references", "Requirements and test root must use the canonical paths.", "mcel.app.json"))
        # An exact inactive candidate marker records absence of a live projection;
        # it does not introduce another presentation authority.
        projection = manifest.get("projection")
        promotion = manifest.get("promotion")
        inactive_candidate = (
            isinstance(projection, dict)
            and set(projection) == {"hostBoundRuntimeActive", "liveRuntimeChanged"}
            and all(value is False for value in projection.values())
            and isinstance(promotion, dict)
            and set(promotion) == {"promotionExecuted"}
            and promotion["promotionExecuted"] is False
        )
        if any(key in manifest for key in ("contracts", "runtime", "blueprint")) or (
            "projection" in manifest and not inactive_candidate
        ):
            errors.append(PackageValidationIssue("second-presentation-authority", "Paired packages cannot declare a second source/layout/runtime authority.", "mcel.app.json"))
        conformance = manifest.get("conformance")
        if conformance != {
            "currentMode": "paired-source-compiled",
            "targetMode": "semantic-runtime-proven",
            "missingBridges": list(PAIRED_UNPROVEN_BRIDGES),
        }:
            errors.append(PackageValidationIssue("invalid-paired-conformance", "Scaffold compilation does not prove host routing or browser acceptance.", "mcel.app.json"))

    html_source = normalized.get("application.html")
    js_source = normalized.get("application.js")
    if isinstance(html_source, str) and isinstance(js_source, str) and not any(
        error.code in {"non-text-template-output", "non-canonical-line-ending"} for error in errors
    ):
        manifest_id = manifest.get("appId") if isinstance(manifest, dict) and isinstance(manifest.get("appId"), str) else None
        manifest_title = manifest.get("title") if isinstance(manifest, dict) and isinstance(manifest.get("title"), str) else None
        for code, message in _paired_compiler_errors(html_source, js_source, manifest_id, manifest_title):
            errors.append(PackageValidationIssue(code, message, "application.html / application.js"))

    return PackageValidationResult(not errors, tuple(errors), (), len(normalized))


def validate_package_files(
    files: Mapping[str, str],
    *,
    expected_app_id: str | None = None,
    expected_title: str | None = None,
    expected_template_id: str | None = None,
    expected_template_version: str | None = None,
) -> PackageValidationResult:
    normalized = {str(path).replace("\\", "/"): text for path, text in files.items()}
    errors: list[PackageValidationIssue] = []
    warnings: list[PackageValidationIssue] = []

    manifest_probe: Mapping[str, Any] = {}
    try:
        raw_manifest_probe = json.loads(normalized.get("mcel.app.json", ""))
        if isinstance(raw_manifest_probe, Mapping):
            manifest_probe = raw_manifest_probe
    except json.JSONDecodeError:
        pass
    template_probe = manifest_probe.get("template")
    authoring_marker = manifest_probe.get("authoring")
    if (
        isinstance(template_probe, Mapping)
        and template_probe.get("id") == PAIRED_TEMPLATE_ID
        and template_probe.get("version") == PAIRED_TEMPLATE_VERSION
    ) or (
        isinstance(authoring_marker, Mapping)
        and authoring_marker.get("format") == PAIRED_AUTHORING_FORMAT
    ) or expected_template_version == PAIRED_TEMPLATE_VERSION:
        return _validate_paired_package_files(
            normalized,
            expected_app_id=expected_app_id,
            expected_title=expected_title,
            expected_template_id=expected_template_id,
            expected_template_version=expected_template_version,
        )

    authoring_probe = (
        manifest_probe.get("authoring")
        if isinstance(manifest_probe.get("authoring"), Mapping)
        else {}
    )
    projection_probe = (
        manifest_probe.get("projection")
        if isinstance(manifest_probe.get("projection"), Mapping)
        else {}
    )
    template_probe = (
        manifest_probe.get("template")
        if isinstance(manifest_probe.get("template"), Mapping)
        else {}
    )
    host_bound_package = (
        projection_probe.get("mountMode") == "host-bound"
        or str(template_probe.get("id") or "").startswith("mcel.host-bound-")
    )
    # Explicit source-only host-bound package version. Older templates retain
    # their existing required-file contract; no automatic exemption by app name.
    source_only_host = (
        template_probe.get("id") == "mcel.host-bound-authoritative-application"
        and template_probe.get("version") == "0.2.0"
    )
    if source_only_host:
        if (authoring_probe.get("status") != "runtime-hosted-semantic"
                or authoring_probe.get("source") != "application.js"
                or projection_probe.get("mountMode") != "host-bound"
                or projection_probe.get("hostBoundRuntimeActive") is not True
                or manifest_probe.get("contracts") != {}
                or manifest_probe.get("runtime") != {}):
            errors.append(PackageValidationIssue(
                "invalid-source-only-host-contract",
                "Source-only host-bound packages must declare their active semantic source and host projection, without scaffold contracts or runtime files.",
                "mcel.app.json",
            ))
        required_package_files = tuple(path for path in SHADOW_PACKAGE_FILES
                                       if not path.startswith("contracts/"))
    else:
        required_package_files = (
            SHADOW_PACKAGE_FILES
            if authoring_probe.get("status") == "dsl-shadow" or host_bound_package
            else REQUIRED_PACKAGE_FILES
        )

    for required_path in required_package_files:
        if required_path not in normalized:
            errors.append(
                PackageValidationIssue(
                    code="missing-required-file",
                    message="Generated package is missing a required file.",
                    path=required_path,
                )
            )

    for path, text in normalized.items():
        safe = _safe_manifest_path(path)
        if safe != path:
            errors.append(
                PackageValidationIssue(
                    code="unsafe-package-path",
                    message="Package file path is not a safe normalized relative path.",
                    path=path,
                )
            )
        if not isinstance(text, str):
            errors.append(
                PackageValidationIssue(
                    code="non-text-template-output",
                    message="Wave 2 template output must be UTF-8 text.",
                    path=path,
                )
            )
        elif "\r" in text:
            errors.append(
                PackageValidationIssue(
                    code="non-canonical-line-ending",
                    message="Generated text must use LF line endings.",
                    path=path,
                )
            )

    manifest = _load_json(normalized, "mcel.app.json", errors)
    if isinstance(manifest, dict):
        if manifest.get("schema") != PACKAGE_SCHEMA:
            errors.append(PackageValidationIssue("unsupported-package-schema", "Unsupported package schema.", "mcel.app.json"))
        if expected_app_id is not None and manifest.get("appId") != expected_app_id:
            errors.append(PackageValidationIssue("app-id-mismatch", "Manifest appId does not match generation input.", "mcel.app.json"))
        if expected_title is not None and manifest.get("title") != expected_title:
            errors.append(PackageValidationIssue("title-mismatch", "Manifest title does not match generation input.", "mcel.app.json"))

        template = manifest.get("template")
        if not isinstance(template, dict):
            errors.append(PackageValidationIssue("missing-template-identity", "Manifest template identity is missing.", "mcel.app.json"))
        else:
            if expected_template_id is not None and template.get("id") != expected_template_id:
                errors.append(PackageValidationIssue("template-id-mismatch", "Manifest template id does not match.", "mcel.app.json"))
            if expected_template_version is not None and template.get("version") != expected_template_version:
                errors.append(PackageValidationIssue("template-version-mismatch", "Manifest template version does not match.", "mcel.app.json"))

        for field, raw_path in _manifest_references(manifest):
            safe = _safe_manifest_path(raw_path)
            if safe is None:
                errors.append(PackageValidationIssue("unsafe-manifest-reference", f"Manifest reference {field} is invalid.", "mcel.app.json"))
                continue
            if field == "tests.root":
                prefix = safe.rstrip("/") + "/"
                if not any(path.startswith(prefix) for path in normalized):
                    errors.append(PackageValidationIssue("missing-manifest-reference", f"Manifest reference {field} does not resolve.", safe))
            elif safe not in normalized:
                errors.append(PackageValidationIssue("missing-manifest-reference", f"Manifest reference {field} does not resolve.", safe))

        conformance = manifest.get("conformance")
        if not isinstance(conformance, dict):
            errors.append(PackageValidationIssue("missing-conformance-contract", "Manifest conformance contract is missing.", "mcel.app.json"))
        else:
            current_mode = conformance.get("currentMode")
            if current_mode not in {"forward-specification", "structural-only", "semantic-runtime-proven"}:
                errors.append(PackageValidationIssue("invalid-current-mode", "Application package current mode must be forward-specification, structural-only, or semantic-runtime-proven.", "mcel.app.json"))
            if conformance.get("targetMode") != "semantic-runtime-proven":
                errors.append(PackageValidationIssue("invalid-target-mode", "Generated package target mode must be semantic-runtime-proven.", "mcel.app.json"))
            gaps = conformance.get("missingBridges")
            if not isinstance(gaps, list) or not all(isinstance(item, str) and item for item in gaps):
                errors.append(PackageValidationIssue("invalid-target-gaps", "Generated package missingBridges must be a string list.", "mcel.app.json"))
            elif current_mode in {"forward-specification", "structural-only"} and not gaps:
                errors.append(PackageValidationIssue("missing-target-gaps", f"A {current_mode} package must report unresolved target bridges.", "mcel.app.json"))
            elif current_mode == "semantic-runtime-proven" and gaps:
                errors.append(PackageValidationIssue("proven-package-with-open-gap", "A semantic-runtime-proven package must not report unresolved target bridges.", "mcel.app.json"))

    blueprint = _load_json(normalized, "blueprint.json", errors)
    if isinstance(blueprint, dict):
        if blueprint.get("schema") != BLUEPRINT_SCHEMA:
            errors.append(PackageValidationIssue("unsupported-blueprint-schema", "Unsupported blueprint schema.", "blueprint.json"))
        if expected_app_id is not None and blueprint.get("appId") != expected_app_id:
            errors.append(PackageValidationIssue("blueprint-app-id-mismatch", "Blueprint appId does not match.", "blueprint.json"))
        if not isinstance(blueprint.get("layoutZones"), list) or not blueprint.get("layoutZones"):
            errors.append(PackageValidationIssue("missing-layout-zones", "Blueprint must declare layout zones.", "blueprint.json"))
        if source_only_host:
            authority = blueprint.get("presentationAuthority")
            if (not isinstance(authority, Mapping)
                    or authority.get("kind") != "existing-host-html"
                    or not isinstance(authority.get("runtimeFacade"), str)
                    or not authority["runtimeFacade"].strip()
                    or not isinstance(blueprint.get("rootSelector"), str)
                    or not blueprint["rootSelector"].strip()
                    or blueprint.get("route") != f"/applications/{manifest_probe.get('appId')}"
                    or manifest_probe.get("nativeRoute") != blueprint.get("route")):
                errors.append(PackageValidationIssue(
                    "invalid-source-only-host-binding",
                    "Source-only host packages must bind the canonical native route and runtime facade.",
                    "blueprint.json",
                ))

    requirements = normalized.get("requirements.md", "")
    block_types: set[str] = set()
    block_ids: set[str] = set()
    for match in FENCE_PATTERN.finditer(requirements):
        block_types.add(match.group(1))
        id_match = ID_PATTERN.search(match.group(2))
        if id_match:
            block_id = id_match.group(1)
            if block_id in block_ids:
                errors.append(PackageValidationIssue("duplicate-requirements-id", f"Duplicate requirements id {block_id!r}.", "requirements.md"))
            block_ids.add(block_id)
    missing_blocks = sorted(REQUIRED_REQUIREMENTS_BLOCKS.difference(block_types))
    if missing_blocks:
        errors.append(
            PackageValidationIssue(
                "missing-requirements-family",
                f"Requirements file is missing block families: {', '.join(missing_blocks)}.",
                "requirements.md",
            )
        )

    if isinstance(manifest, dict):
        _validate_acceptance_bindings(normalized, manifest, requirements, errors)

    return PackageValidationResult(
        ok=not errors,
        errors=tuple(errors),
        warnings=tuple(warnings),
        file_count=len(normalized),
    )


def validate_package_path(
    root: Path,
    **expected: Any,
) -> PackageValidationResult:
    package_root = Path(root)
    files: dict[str, str] = {}
    if not package_root.is_dir():
        issue = PackageValidationIssue("missing-package-root", "Package root does not exist or is not a directory.", str(package_root))
        return PackageValidationResult(False, (issue,), (), 0)
    for path in sorted(package_root.rglob("*")):
        if path.is_file():
            relative_path = path.relative_to(package_root)
            if "__pycache__" in relative_path.parts or path.suffix in {".pyc", ".pyo"}:
                continue
            relative = relative_path.as_posix()
            try:
                files[relative] = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                issue = PackageValidationIssue("unreadable-package-file", f"Could not read package file: {exc}", relative)
                return PackageValidationResult(False, (issue,), (), len(files))
    return validate_package_files(files, **expected)
