"""Build browser-safe runtime projections for validated MCEL application packages.

Canonical packages remain under the repository-root ``mcel_apps`` authority.
Package-owned applications project their browser document, script, and style;
host-bound applications project only contracts plus a manifest that names the
existing route, root selector, and stable runtime facade. Every projection is
deterministic, fingerprinted, and excludes requirements, tests, and other
development-only package contents from the served web tree.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

from main_computer.mcel_application_packages import (
    ApplicationPackageCatalog,
    ApplicationPackageRecord,
    build_application_package_catalog,
    repository_root,
)


RUNTIME_PROJECTION_SCHEMA = "mcel.application-runtime-projection.v1"
RUNTIME_PROJECTION_RESULT_SCHEMA = "mcel.application-runtime-projection-result.v1"
RUNTIME_PROJECTION_FINGERPRINT_ALGORITHM = "sha256-mcel-runtime-projection-v1"
DEFAULT_RUNTIME_PROJECTION_ROOT = "runtime/build/mcel/web/applications/mcel-packages"
RUNTIME_MANIFEST_NAME = "mcel.runtime.json"

_BROWSER_CONTRACT_KEYS = ("domain", "intents", "adapter", "surface", "layout", "acceptance", "observation")
_BROWSER_RUNTIME_KEYS = ("document", "script", "style")
_SURFACE_BUNDLE_CONTRACT_KEY = "surfaceBundle"
_SURFACE_BUNDLE_PROJECTION_PATH = "contracts/surface-bundle.json"
HOST_BOUND_RUNTIME_MODE = "host-bound"
COPIED_RUNTIME_MODE = "package-document"
NATIVE_SEMANTIC_RUNTIME_MODE = "native-semantic-route"


class RuntimeProjectionError(RuntimeError):
    exit_code = 5
    result_code = "runtime_projection_failed"


class InvalidRuntimeProjectionSource(RuntimeProjectionError):
    exit_code = 3
    result_code = "invalid_runtime_projection_source"


class StaleRuntimeProjection(RuntimeProjectionError):
    exit_code = 4
    result_code = "stale_runtime_projection"


class RuntimeProjectionWriteError(RuntimeProjectionError):
    exit_code = 5
    result_code = "runtime_projection_write_failed"


@dataclass(frozen=True)
class ApplicationRuntimeProjection:
    app_id: str
    title: str
    source_package_root: str
    source_package_fingerprint: str
    catalog_fingerprint: str
    projection_root: str
    manifest_path: str
    manifest_url: str
    document_url: str | None
    script_url: str | None
    style_url: str | None
    mount_mode: str
    host_route: str | None
    root_selector: str
    runtime_facade: str | None
    surface_bundle_url: str | None
    surface_bundle: Mapping[str, Any] | None
    fingerprint: str
    fingerprint_algorithm: str
    files: Mapping[str, bytes]
    manifest: Mapping[str, Any]

    def browser_record(self) -> dict[str, Any]:
        return {
            "schema": RUNTIME_PROJECTION_SCHEMA,
            "root": self.projection_root,
            "manifest": self.manifest_path,
            "manifestUrl": self.manifest_url,
            "documentUrl": self.document_url,
            "scriptUrl": self.script_url,
            "styleUrl": self.style_url,
            "mountMode": self.mount_mode,
            "hostRoute": self.host_route,
            "rootSelector": self.root_selector,
            "runtimeFacade": self.runtime_facade,
            "surfaceBundleUrl": self.surface_bundle_url,
            "surfaceBundle": json.loads(json.dumps(self.surface_bundle, sort_keys=True)) if self.surface_bundle else None,
            "fingerprint": self.fingerprint,
            "fingerprintAlgorithm": self.fingerprint_algorithm,
            "fileCount": len(self.files),
        }


@dataclass(frozen=True)
class RuntimeProjectionSet:
    repository_root: str
    output_root: str
    catalog_fingerprint: str
    projections: tuple[ApplicationRuntimeProjection, ...]

    @property
    def package_count(self) -> int:
        return len(self.projections)


def default_runtime_projection_root(repo_root: Path | None = None) -> Path:
    root = Path(repo_root) if repo_root is not None else repository_root()
    return root / DEFAULT_RUNTIME_PROJECTION_ROOT


def _class_name(app_id: str) -> str:
    return "".join(part.capitalize() for part in app_id.split("-"))


def _hash_framed_items(marker: str, items: Iterable[tuple[str, bytes]]) -> str:
    digest = hashlib.sha256()
    digest.update(marker.encode("utf-8"))
    digest.update(b"\0")
    for name, content in items:
        encoded = name.encode("utf-8")
        digest.update(len(encoded).to_bytes(8, "big"))
        digest.update(encoded)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return "sha256:" + digest.hexdigest()


def _repository_path(repo_root: Path, reference: str | None, label: str) -> Path:
    if not reference:
        raise InvalidRuntimeProjectionSource(f"Package is missing browser runtime reference: {label}.")
    path = repo_root / PurePosixPath(reference)
    try:
        path.relative_to(repo_root)
    except ValueError as exc:
        raise InvalidRuntimeProjectionSource(f"Package reference escapes repository root: {reference}.") from exc
    if not path.is_file() or path.is_symlink():
        raise InvalidRuntimeProjectionSource(f"Package browser runtime source is missing or unsafe: {reference}.")
    return path


def _read_json(path: Path, label: str) -> Mapping[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidRuntimeProjectionSource(f"Could not read {label}: {exc}") from exc
    if not isinstance(value, dict):
        raise InvalidRuntimeProjectionSource(f"{label} must be a JSON object.")
    return value


def _host_binding(blueprint: Mapping[str, Any]) -> Mapping[str, str] | None:
    authority = blueprint.get("presentationAuthority")
    if not isinstance(authority, Mapping) or authority.get("kind") != "existing-host-html":
        return None
    route = blueprint.get("route")
    root_selector = blueprint.get("rootSelector")
    runtime_facade = authority.get("runtimeFacade")
    if not isinstance(route, str) or not route.startswith("/"):
        raise InvalidRuntimeProjectionSource("Host-bound application blueprint requires an absolute route.")
    if not isinstance(root_selector, str) or not root_selector.strip():
        raise InvalidRuntimeProjectionSource("Host-bound application blueprint requires rootSelector.")
    if not isinstance(runtime_facade, str) or not runtime_facade.strip():
        raise InvalidRuntimeProjectionSource("Host-bound application blueprint requires runtimeFacade.")
    return {
        "route": route.strip(),
        "rootSelector": root_selector.strip(),
        "runtimeFacade": runtime_facade.strip(),
    }


def _record_blueprint(repo_root: Path, record: ApplicationPackageRecord) -> Mapping[str, Any]:
    return _read_json(_repository_path(repo_root, record.blueprint, "blueprint"), "application blueprint")


def _native_semantic_route(repo_root: Path, record: ApplicationPackageRecord) -> str | None:
    # A paired-source package is projectable only when a host route has been
    # explicitly adopted. A newly scaffolded application has no such claim.
    if record.blueprint or record.runtime:
        return None
    manifest = _read_json(repo_root / record.manifest, "paired application manifest")
    authoring = manifest.get("authoring")
    if not isinstance(authoring, Mapping) or authoring.get("format") != "mcel.paired-html-js.v1":
        return None
    route = manifest.get("nativeRoute")
    if route is None:
        return None
    if not isinstance(route, str) or route != f"/applications/{record.app_id}":
        raise InvalidRuntimeProjectionSource("Paired native route must match the application identity.")
    return route


def is_runtime_projectable_record(repo_root: Path, record: ApplicationPackageRecord) -> bool:
    if all(record.runtime.get(key) for key in _BROWSER_RUNTIME_KEYS):
        return True
    if not record.blueprint:
        return _native_semantic_route(repo_root, record) is not None
    return _host_binding(_record_blueprint(repo_root, record)) is not None


def _package_relative(record: ApplicationPackageRecord, reference: str | None, label: str) -> str:
    if not reference:
        raise InvalidRuntimeProjectionSource(f"Package is missing browser runtime reference: {label}.")
    package_prefix = PurePosixPath(record.package_root)
    reference_path = PurePosixPath(reference)
    try:
        return reference_path.relative_to(package_prefix).as_posix()
    except ValueError as exc:
        raise InvalidRuntimeProjectionSource(f"Package reference is outside its package root: {reference}.") from exc


def _copy_sources(
    repo_root: Path,
    record: ApplicationPackageRecord,
    *,
    host_bound: bool,
) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for key in _BROWSER_CONTRACT_KEYS:
        relative = _package_relative(record, record.contracts.get(key), f"contracts.{key}")
        content = record.files.get(relative)
        if content is None:
            raise InvalidRuntimeProjectionSource(f"Virtual package contract is missing: {relative}.")
        files[f"contracts/{key}.js"] = content
    if record.contracts.get(_SURFACE_BUNDLE_CONTRACT_KEY):
        relative = _package_relative(
            record,
            record.contracts.get(_SURFACE_BUNDLE_CONTRACT_KEY),
            f"contracts.{_SURFACE_BUNDLE_CONTRACT_KEY}",
        )
        content = record.files.get(relative)
        if content is None:
            raise InvalidRuntimeProjectionSource(f"Virtual package surface bundle is missing: {relative}.")
        files[_SURFACE_BUNDLE_PROJECTION_PATH] = content
    if host_bound:
        return files
    for key in _BROWSER_RUNTIME_KEYS:
        relative = _package_relative(record, record.runtime.get(key), f"runtime.{key}")
        content = record.files.get(relative)
        if content is None:
            source = _repository_path(repo_root, record.runtime.get(key), f"runtime.{key}")
            content = source.read_bytes()
        extension = {"document": "html", "script": "js", "style": "css"}[key]
        files[f"src/{'index' if key == 'document' else 'app'}.{extension}"] = content
    return files


def _surface_bundle_from_files(app_id: str, files: Mapping[str, bytes]) -> Mapping[str, Any] | None:
    content = files.get(_SURFACE_BUNDLE_PROJECTION_PATH)
    if content is None:
        return None
    try:
        value = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidRuntimeProjectionSource(f"Application {app_id} surface bundle is not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise InvalidRuntimeProjectionSource(f"Application {app_id} surface bundle must be a JSON object.")
    if value.get("appId") != app_id:
        raise InvalidRuntimeProjectionSource(f"Application {app_id} surface bundle identity mismatch.")
    if not isinstance(value.get("semanticSurface"), Mapping):
        raise InvalidRuntimeProjectionSource(f"Application {app_id} surface bundle requires semanticSurface.")
    if not isinstance(value.get("layoutGrammar"), Mapping):
        raise InvalidRuntimeProjectionSource(f"Application {app_id} surface bundle requires layoutGrammar.")
    return value


def build_application_runtime_projection(
    repo_root: Path,
    catalog: ApplicationPackageCatalog,
    record: ApplicationPackageRecord,
) -> ApplicationRuntimeProjection:
    if not catalog.ok or catalog.invalid_count or not record.valid or not record.app_id or not record.fingerprint:
        raise InvalidRuntimeProjectionSource("Only valid repository application packages may be projected.")

    native_route = _native_semantic_route(repo_root, record)
    if native_route is not None:
        # Catalog entry only: the native host compiles the paired source and
        # executes its own governed runtime. Never copy executable source into
        # this virtual browser projection or fabricate a generic JS adapter.
        from main_computer.mcel_dsl_compiler import compile_dsl_application
        source = repo_root / record.package_root / "application.js"
        compiled = compile_dsl_application(source, write_candidate=False)
        if not compiled.valid or compiled.normalized_ir is None or compiled.app_id != record.app_id:
            raise InvalidRuntimeProjectionSource("Native paired-source compilation failed.")
        html_sources = compiled.normalized_ir.get("provenance",{}).get("frontend",{}).get("sourceFiles",[])
        if {Path(x.get("path","")).name for x in html_sources} != {"application.html","application.js"}:
            raise InvalidRuntimeProjectionSource("Native route requires authoritative HTML+JS source pairing.")
        projection_root = PurePosixPath(DEFAULT_RUNTIME_PROJECTION_ROOT, record.app_id).as_posix()
        browser_root = PurePosixPath("applications/mcel-packages", record.app_id).as_posix()
        fingerprint = _hash_framed_items(RUNTIME_PROJECTION_FINGERPRINT_ALGORITHM, (
            ("@package",record.fingerprint.encode("utf-8")),
            ("@catalog",catalog.fingerprint.encode("utf-8")),
            ("@route",native_route.encode("utf-8")),
            ("@semantic",str(compiled.semantic_fingerprint).encode("utf-8")),
        ))
        manifest = {
            "schema":RUNTIME_PROJECTION_SCHEMA,"appId":record.app_id,"title":record.title or record.app_id,
            "source":{"packageRoot":record.package_root,"packageFingerprint":record.fingerprint,
                      "packageFingerprintAlgorithm":record.fingerprint_algorithm,
                      "catalogFingerprint":catalog.fingerprint,
                      "catalogFingerprintAlgorithm":catalog.fingerprint_algorithm},
            "projection":{"fingerprint":fingerprint,
                          "fingerprintAlgorithm":RUNTIME_PROJECTION_FINGERPRINT_ALGORITHM,"fileCount":1},
            "surface":{"rootSelector":"#mcel-workbench"},"surfaceBundle":None,"modules":{},
            "runtime":{"mode":NATIVE_SEMANTIC_RUNTIME_MODE,"route":native_route,
                       "rootSelector":"#mcel-workbench","facade":None},
            "conformance":{"currentMode":record.conformance.get("currentMode","paired-source-compiled"),
                           "targetMode":record.conformance.get("targetMode","semantic-runtime-proven"),
                           "missingBridges":list(record.conformance.get("missingBridges",[]))},
        }
        files={RUNTIME_MANIFEST_NAME:(json.dumps(manifest,indent=2,sort_keys=True,ensure_ascii=False)+"\n").encode("utf-8")}
        return ApplicationRuntimeProjection(
            app_id=record.app_id,title=record.title or record.app_id,
            source_package_root=record.package_root,source_package_fingerprint=record.fingerprint,
            catalog_fingerprint=catalog.fingerprint,projection_root=projection_root,
            manifest_path=PurePosixPath(projection_root,RUNTIME_MANIFEST_NAME).as_posix(),
            manifest_url=PurePosixPath(browser_root,RUNTIME_MANIFEST_NAME).as_posix(),
            document_url=None,script_url=None,style_url=None,
            mount_mode=NATIVE_SEMANTIC_RUNTIME_MODE,host_route=native_route,
            root_selector="#mcel-workbench",runtime_facade=None,surface_bundle_url=None,
            surface_bundle=None,fingerprint=fingerprint,
            fingerprint_algorithm=RUNTIME_PROJECTION_FINGERPRINT_ALGORITHM,files=files,manifest=manifest)

    blueprint = _record_blueprint(repo_root, record)
    root_selector = blueprint.get("rootSelector")
    if not isinstance(root_selector, str) or not root_selector.strip():
        raise InvalidRuntimeProjectionSource(f"Application {record.app_id} blueprint requires rootSelector.")
    host_binding = _host_binding(blueprint)
    has_copied_runtime = all(record.runtime.get(key) for key in _BROWSER_RUNTIME_KEYS)
    if host_binding is None and not has_copied_runtime:
        raise InvalidRuntimeProjectionSource(
            f"Application {record.app_id} has neither package runtime files nor a valid host binding."
        )
    host_bound = host_binding is not None and not has_copied_runtime
    app_id = record.app_id
    class_name = _class_name(app_id)
    projection_root = PurePosixPath(DEFAULT_RUNTIME_PROJECTION_ROOT, app_id).as_posix()
    browser_root = PurePosixPath("applications/mcel-packages", app_id).as_posix()

    source_only_host = (record.template.get("id") == "mcel.host-bound-authoritative-application"
                        and record.template.get("version") == "0.2.0")
    if source_only_host and not host_bound:
        raise InvalidRuntimeProjectionSource("Source-only host package requires a valid native host binding.")
    copied = {} if source_only_host else _copy_sources(repo_root, record, host_bound=host_bound)
    surface_bundle = _surface_bundle_from_files(app_id=app_id, files=copied)
    surface_bundle_url = (
        PurePosixPath(browser_root, _SURFACE_BUNDLE_PROJECTION_PATH).as_posix()
        if surface_bundle is not None
        else None
    )
    fingerprint_inputs = dict(copied)
    fingerprint_inputs["@source-package-fingerprint"] = record.fingerprint.encode("utf-8")
    fingerprint_inputs["@catalog-fingerprint"] = catalog.fingerprint.encode("utf-8")
    projection_fingerprint = _hash_framed_items(
        RUNTIME_PROJECTION_FINGERPRINT_ALGORITHM,
        ((path, fingerprint_inputs[path]) for path in sorted(fingerprint_inputs)),
    )

    manifest: dict[str, Any] = {
        "schema": RUNTIME_PROJECTION_SCHEMA,
        "appId": app_id,
        "title": record.title or app_id,
        "source": {
            "packageRoot": record.package_root,
            "packageFingerprint": record.fingerprint,
            "packageFingerprintAlgorithm": record.fingerprint_algorithm,
            "catalogFingerprint": catalog.fingerprint,
            "catalogFingerprintAlgorithm": catalog.fingerprint_algorithm,
        },
        "projection": {
            "fingerprint": projection_fingerprint,
            "fingerprintAlgorithm": RUNTIME_PROJECTION_FINGERPRINT_ALGORITHM,
            "fileCount": len(copied) + 1,
        },
        "surface": {
            "rootSelector": root_selector.strip(),
        },
        "surfaceBundle": (
            {
                "path": _SURFACE_BUNDLE_PROJECTION_PATH,
                "url": surface_bundle_url,
                "schema": str(surface_bundle.get("schema") or ""),
                "surfaceId": str(surface_bundle.get("surfaceId") or ""),
                "contractId": str(surface_bundle.get("contractId") or ""),
            }
            if surface_bundle is not None
            else None
        ),
        "modules": {} if source_only_host else {
            "domain": {"path": "contracts/domain.js", "export": f"{class_name}Domain"},
            "intents": {"path": "contracts/intents.js", "export": f"{class_name}Intents"},
            "adapter": {"path": "contracts/adapter.js", "export": f"{class_name}Adapter"},
            "surface": {"path": "contracts/surface.js", "export": f"{class_name}Surface"},
            "layout": {"path": "contracts/layout.js", "export": f"{class_name}Layout"},
            "acceptance": {"path": "contracts/acceptance.js", "export": f"{class_name}Acceptance"},
            "observation": {"path": "contracts/observation.js", "export": f"{class_name}Observation"},
        },
        "runtime": (
            {
                "mode": HOST_BOUND_RUNTIME_MODE,
                "route": host_binding["route"],
                "rootSelector": host_binding["rootSelector"],
                "facade": host_binding["runtimeFacade"],
            }
            if host_bound and host_binding is not None
            else {
                "mode": COPIED_RUNTIME_MODE,
                "document": "src/index.html",
                "script": "src/app.js",
                "style": "src/app.css",
            }
        ),
        "conformance": {
            "currentMode": record.conformance.get("currentMode", "structural-only"),
            "targetMode": record.conformance.get("targetMode", "semantic-runtime-proven"),
            "missingBridges": list(record.conformance.get("missingBridges", [])),
        },
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    files = {RUNTIME_MANIFEST_NAME: manifest_bytes, **copied}

    return ApplicationRuntimeProjection(
        app_id=app_id,
        title=record.title or app_id,
        source_package_root=record.package_root,
        source_package_fingerprint=record.fingerprint,
        catalog_fingerprint=catalog.fingerprint,
        projection_root=projection_root,
        manifest_path=PurePosixPath(projection_root, RUNTIME_MANIFEST_NAME).as_posix(),
        manifest_url=PurePosixPath(browser_root, RUNTIME_MANIFEST_NAME).as_posix(),
        document_url=None if host_bound else PurePosixPath(browser_root, "src/index.html").as_posix(),
        script_url=None if host_bound else PurePosixPath(browser_root, "src/app.js").as_posix(),
        style_url=None if host_bound else PurePosixPath(browser_root, "src/app.css").as_posix(),
        mount_mode=HOST_BOUND_RUNTIME_MODE if host_bound else COPIED_RUNTIME_MODE,
        host_route=host_binding["route"] if host_bound and host_binding is not None else None,
        root_selector=root_selector.strip(),
        runtime_facade=host_binding["runtimeFacade"] if host_bound and host_binding is not None else None,
        surface_bundle_url=surface_bundle_url,
        surface_bundle=surface_bundle,
        fingerprint=projection_fingerprint,
        fingerprint_algorithm=RUNTIME_PROJECTION_FINGERPRINT_ALGORITHM,
        files=files,
        manifest=manifest,
    )


def build_runtime_projection_set(repo_root: Path | None = None) -> RuntimeProjectionSet:
    root = (Path(repo_root) if repo_root is not None else repository_root()).resolve()
    catalog = build_application_package_catalog(root)
    if not catalog.ok or catalog.invalid_count or catalog.errors:
        raise InvalidRuntimeProjectionSource("Repository application-package catalog must be valid before projection.")
    projections = tuple(
        build_application_runtime_projection(root, catalog, record)
        for record in sorted(catalog.packages, key=lambda item: item.app_id or item.package_root)
        if is_runtime_projectable_record(root, record)
    )
    return RuntimeProjectionSet(
        repository_root=root.as_posix(),
        output_root=default_runtime_projection_root(root).relative_to(root).as_posix(),
        catalog_fingerprint=catalog.fingerprint,
        projections=projections,
    )


def _expected_tree(projection_set: RuntimeProjectionSet) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for projection in projection_set.projections:
        for relative, content in projection.files.items():
            files[PurePosixPath(projection.app_id, relative).as_posix()] = content
    return files


def _actual_tree(root: Path) -> dict[str, bytes]:
    if not root.exists():
        return {}
    files: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            files[f"@symlink:{path.relative_to(root).as_posix()}"] = b""
        elif path.is_file():
            files[path.relative_to(root).as_posix()] = path.read_bytes()
    return files


def check_runtime_projections(
    repo_root: Path | None = None,
    *,
    output_root: Path | None = None,
) -> tuple[bool, Path, RuntimeProjectionSet]:
    root = (Path(repo_root) if repo_root is not None else repository_root()).resolve()
    destination = Path(output_root) if output_root is not None else default_runtime_projection_root(root)
    projection_set = build_runtime_projection_set(root)
    return _actual_tree(destination) == _expected_tree(projection_set), destination, projection_set


def _publish_tree(destination: Path, expected: Mapping[str, bytes]) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent))
    backup = destination.parent / f".{destination.name}.backup"
    try:
        for relative, content in expected.items():
            target = temporary / PurePosixPath(relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        if backup.exists():
            shutil.rmtree(backup)
        if destination.exists():
            destination.replace(backup)
        temporary.replace(destination)
        if backup.exists():
            shutil.rmtree(backup)
    except OSError as exc:
        if destination.exists() and backup.exists():
            shutil.rmtree(destination, ignore_errors=True)
            backup.replace(destination)
        elif not destination.exists() and backup.exists():
            backup.replace(destination)
        shutil.rmtree(temporary, ignore_errors=True)
        raise RuntimeProjectionWriteError(f"Could not publish MCEL runtime projections: {exc}") from exc


def write_runtime_projections(
    repo_root: Path | None = None,
    *,
    output_root: Path | None = None,
) -> tuple[Path, RuntimeProjectionSet, bool]:
    root = (Path(repo_root) if repo_root is not None else repository_root()).resolve()
    destination = Path(output_root) if output_root is not None else default_runtime_projection_root(root)
    projection_set = build_runtime_projection_set(root)
    expected = _expected_tree(projection_set)
    changed = _actual_tree(destination) != expected
    if changed:
        _publish_tree(destination, expected)
    return destination, projection_set, changed
