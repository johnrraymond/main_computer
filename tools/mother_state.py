#!/usr/bin/env python3
"""Bootstrap, validate, and safely inspect local Mother private state."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import getpass
import warnings
from urllib.parse import urlsplit
from pathlib import Path
import re
import sys
from typing import Any
import uuid

import yaml


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.mother.common.canonical import canonical_yaml
from tools.mother.common.errors import MotherError, exit_code_for
from tools.mother.common.models import OperationIdentity
from tools.mother.common.paths import MotherPaths
from tools.mother.common.private_state import (
    install_verified_private_state,
    prepare_private_state_bootstrap,
    prepare_private_state_successor,
    replace_verified_private_state,
    read_private_state,
    reseal_private_state_reference,
)


DEFAULT_SOURCE = Path("runtime/state/mother-bootstrap.private.yaml")
DEFAULT_RUNTIME_STATE_ROOT = Path("runtime/state")
_PRIVATE_KEY_RE = re.compile(r"^0x[0-9A-Fa-f]{64}$")
_BEARER_TOKEN_RE = re.compile(r"^[0-9]+\|[A-Za-z0-9._~-]{16,}$")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _operation(command: str, *, operation_id: str | None = None) -> OperationIdentity:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return OperationIdentity(
        operation_id=operation_id or f"mother-state-{command}-{timestamp}",
        request_id=f"mother-state-cli-{command}",
        network="local",
        operation_kind="MOTHER-OP-IDENTITY-ROTATION",
    )


def _load_source(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"could not read bootstrap source: {path}") from exc
    try:
        value = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ValueError("bootstrap source is malformed YAML") from exc
    if type(value) is not dict:
        raise ValueError("bootstrap source must contain a YAML mapping")
    return value


def _paths(runtime_state_root: Path):
    return MotherPaths(runtime_state_root=runtime_state_root).resolve_private_state_paths()


def _controller_ids(document: dict[str, Any]) -> tuple[str, ...]:
    found: list[str] = []
    networks = document.get("networks")
    if type(networks) is not dict:
        return ()
    for network, body in networks.items():
        if type(network) is not str or type(body) is not dict:
            continue
        coolify = body.get("coolify")
        controllers = coolify.get("controllers") if type(coolify) is dict else None
        if type(controllers) is not dict:
            continue
        found.extend(
            f"{network}/{controller}"
            for controller in controllers
            if type(controller) is str
        )
    return tuple(sorted(found))


def _mutation_authorities(document: dict[str, Any]) -> tuple[str, ...]:
    found: list[str] = []
    networks = document.get("networks")
    if type(networks) is not dict:
        return ()
    for network, body in networks.items():
        if type(network) is not str or type(body) is not dict:
            continue
        coolify = body.get("coolify")
        authority = coolify.get("mutation_authority") if type(coolify) is dict else None
        if authority is not None:
            found.append(f"{network}={authority}")
    return tuple(sorted(found))


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    return lowered in {
        "api_key",
        "api_token",
        "access_token",
        "refresh_token",
        "bearer_token",
        "client_secret",
        "credential",
        "credentials",
        "mnemonic",
        "passphrase",
        "password",
        "private_key",
        "secret",
        "token",
    } or lowered.endswith(("_api_key", "_api_token", "_access_token", "_private_key", "_secret", "_password"))


def _redact(value: Any, *, key: str = "") -> Any:
    if key and _is_sensitive_key(key):
        return "<redacted>"
    if type(value) is dict:
        return {item_key: _redact(item, key=item_key) for item_key, item in value.items()}
    if type(value) is list:
        return [_redact(item) for item in value]
    if type(value) is str and (_PRIVATE_KEY_RE.fullmatch(value) or _BEARER_TOKEN_RE.fullmatch(value)):
        return "<redacted>"
    return value


def _print_binding(prefix: str, binding: Any) -> None:
    print(f"{prefix} generation: {binding.generation}")
    print(f"{prefix} content_sha256: {binding.content_hash.digest}")
    print(f"{prefix} manifest_sha256: {binding.recovery_manifest_hash.digest}")


def _cmd_bootstrap(args: argparse.Namespace) -> int:
    source = Path(args.source)
    runtime_state_root = Path(args.runtime_state_root)
    document = _load_source(source)
    operation = _operation("bootstrap", operation_id=args.operation_id)
    paths = _paths(runtime_state_root)
    updated_at = args.updated_at or _utc_now()
    closure = prepare_private_state_bootstrap(
        paths,
        document,
        updated_at=updated_at,
        updated_by_action_id=operation.operation_id,
        operation=operation,
    )
    canonicalized = canonical_yaml(document) != source.read_bytes()

    if paths.recovery_manifest.exists():
        current = read_private_state(paths, operation=operation)
        if current.document_bytes != closure.document_bytes:
            raise ValueError("a different committed Mother private state already exists")
        print("source schema: valid")
        print(f"source canonicalization: {'required' if canonicalized else 'already-canonical'}")
        print("target: already-committed")
        _print_binding("private-state", current.binding)
        print("recovery objects: 0")
        print("controllers: " + (", ".join(_controller_ids(document)) or "none"))
        print("mutation authority: " + (", ".join(_mutation_authorities(document)) or "unspecified"))
        print("write performed: no")
        return 0

    partial_files = tuple(path for path in paths.root.rglob("*") if path.is_file()) if paths.root.exists() else ()
    if partial_files:
        raise ValueError("incomplete Mother private-state target already contains data")

    print("source schema: valid")
    print(f"source canonicalization: {'required' if canonicalized else 'already-canonical'}")
    print("target: absent")
    _print_binding("planned", closure.binding)
    print("recovery objects: 0")
    print("controllers: " + (", ".join(_controller_ids(document)) or "none"))
    print("mutation authority: " + (", ".join(_mutation_authorities(document)) or "unspecified"))
    print("would write:")
    print(f"  {paths.identity_file}")
    print(f"  {paths.metadata_file}")
    print(f"  {paths.recovery_manifest}")

    if not args.write:
        print("write performed: no (dry-run)")
        return 0

    result = install_verified_private_state(
        paths,
        closure,
        None,
        operation=operation,
    )
    verified = read_private_state(paths, operation=operation)
    if verified.binding != result.binding:
        raise RuntimeError("installed private-state binding did not verify")
    print("write performed: yes")
    print("stable read: passed")
    _print_binding("installed", result.binding)
    return 0


def _read(args: argparse.Namespace, command: str):
    operation = _operation(command, operation_id=getattr(args, "operation_id", None))
    return read_private_state(_paths(Path(args.runtime_state_root)), operation=operation)


BASE_IDENTITY_KIND = "main_computer.mother.base_identity.v1"
_BASE_SKELETON = ("actions", "evidence", "networks", "generations", "objects", "locks")


def _base_receipt_path(runtime_state_root: Path) -> Path:
    return runtime_state_root / "mother" / "base-identity-receipt.json"


def _ensure_base_skeleton(runtime_state_root: Path) -> None:
    for name in _BASE_SKELETON:
        (runtime_state_root / "mother" / name).mkdir(parents=True, exist_ok=True)


def generate_base_identity(runtime_state_root: Path, *, write: bool) -> dict[str, Any]:
    """Generate an empty-but-workable base Mother runtime/identity at creation.

    Installation/first-run provisioning: a fresh instance gets a valid
    generation-one private state with no networks, no controllers and no
    mutation authority, plus the Mother directory skeleton and a creation
    receipt binding the generated identity.  This is the installed
    instance's local base, never operator/deployment Mother state: it
    attests nothing about live topology.  Idempotent: an existing committed
    private state is validated and preserved, never overwritten; partial
    state is a conflict, not silently repaired.
    """
    runtime_state_root = Path(runtime_state_root)
    paths = _paths(runtime_state_root)
    operation = _operation("generate-base")
    receipt_path = _base_receipt_path(runtime_state_root)
    existing_receipt: dict[str, Any] = {}
    if receipt_path.is_file():
        try:
            loaded = json.loads(receipt_path.read_text(encoding="utf-8"))
            if type(loaded) is dict and loaded.get("kind") == BASE_IDENTITY_KIND:
                existing_receipt = loaded
        except (OSError, ValueError):
            existing_receipt = {}
    if paths.recovery_manifest.exists():
        current = read_private_state(paths, operation=operation)
        receipt = {
            "kind": BASE_IDENTITY_KIND,
            "identity_id": existing_receipt.get("identity_id") or str(uuid.uuid4()),
            "created_at": existing_receipt.get("created_at") or _utc_now(),
            "generation": current.binding.generation,
            "content_sha256": current.binding.content_hash.digest,
            "manifest_sha256": current.binding.recovery_manifest_hash.digest,
            "networks": [],
            "mutation_authority": None,
        }
        if write:
            _ensure_base_skeleton(runtime_state_root)
            if receipt != existing_receipt:
                receipt_path.parent.mkdir(parents=True, exist_ok=True)
                receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return {**receipt, "write_performed": False, "target": "already-committed"}
    partial_files = tuple(p for p in paths.root.rglob("*") if p.is_file()) if paths.root.exists() else ()
    # A lone prior receipt without committed state is partial creation.
    partial_files = tuple(p for p in partial_files if p != receipt_path)
    if partial_files:
        raise ValueError("incomplete Mother private-state target already contains data")
    document = {
        "kind": "main_computer.mother.private_state.v1",
        "networks": {},
        "schema_version": 1,
    }
    identity_id = existing_receipt.get("identity_id") or str(uuid.uuid4())
    closure = prepare_private_state_bootstrap(
        paths,
        document,
        updated_at=_utc_now(),
        updated_by_action_id=f"mother-base-identity-{identity_id}",
        operation=operation,
    )
    receipt = {
        "kind": BASE_IDENTITY_KIND,
        "identity_id": identity_id,
        "created_at": _utc_now(),
        "generation": closure.binding.generation,
        "content_sha256": closure.binding.content_hash.digest,
        "manifest_sha256": closure.binding.recovery_manifest_hash.digest,
        "networks": [],
        "mutation_authority": None,
    }
    if not write:
        return {**receipt, "write_performed": False, "target": "absent"}
    result = install_verified_private_state(paths, closure, None, operation=operation)
    verified = read_private_state(paths, operation=operation)
    if verified.binding != result.binding:
        raise RuntimeError("generated base private-state binding did not verify")
    _ensure_base_skeleton(runtime_state_root)
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {**receipt, "write_performed": True, "target": "generated"}


def _cmd_generate_base(args: argparse.Namespace) -> int:
    receipt = generate_base_identity(Path(args.runtime_state_root), write=args.write)
    print(f"base identity: {receipt['identity_id']}")
    print(f"target: {receipt['target']}")
    print(f"generation: {receipt['generation']}")
    print(f"content_sha256: {receipt['content_sha256']}")
    print(f"manifest_sha256: {receipt['manifest_sha256']}")
    print("networks: none")
    print("mutation authority: none")
    print(f"write performed: {'yes' if receipt['write_performed'] else 'no'}")
    print("secrets printed: 0")
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    result = _read(args, "validate")
    document = json.loads(result.canonical_object_bytes.decode("utf-8"))
    print("private-state schema: valid")
    print("stable read: passed")
    print("permissions/owner: verified")
    _print_binding("private-state", result.binding)
    print(f"recovery objects: {len(result.recovery_objects)}")
    print("controllers: " + (", ".join(_controller_ids(document)) or "none"))
    print("mutation authority: " + (", ".join(_mutation_authorities(document)) or "unspecified"))
    print("secrets printed: 0")
    return 0


def _cmd_reseal(args: argparse.Namespace) -> int:
    operation = _operation("reseal", operation_id=args.operation_id)
    result = reseal_private_state_reference(
        _paths(Path(args.runtime_state_root)),
        updated_at=args.updated_at or _utc_now(),
        updated_by_action_id=operation.operation_id,
        write=args.write,
        operation=operation,
    )
    print("recovery manifest/reference verification: passed")
    print(f"private-state reseal required: {'yes' if result.required else 'no'}")
    print(
        "identity canonicalization required: "
        + ("yes" if result.canonicalization_required else "no")
    )
    print(f"generation preserved: {result.binding.generation}")
    print(f"previous content_sha256: {result.previous_content_hash.digest}")
    print(f"current content_sha256: {result.content_hash.digest}")
    if result.written:
        print("write performed: yes")
        print("stable read: passed")
    elif result.required:
        print("write performed: no (dry-run)")
    else:
        print("write performed: no (already sealed)")
    print("secrets printed: 0")
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    if not args.redacted:
        raise ValueError("show requires --redacted; unredacted display is forbidden")
    result = _read(args, "show")
    document = json.loads(result.canonical_object_bytes.decode("utf-8"))
    sys.stdout.buffer.write(canonical_yaml(_redact(document)))
    return 0


def _cmd_register_coolify(args: argparse.Namespace) -> int:
    """Enroll only a Coolify controller, through the existing Mother writer."""
    from tools.mother.common.coolify_state import list_coolify_controllers, resolve_coolify_controller
    from tools.fdb_control.common.privates import _resolve_token

    if not re.fullmatch(r"coolify-[A-Za-z0-9_-]{1,119}", args.controller):
        raise ValueError("invalid Coolify controller identifier")
    paths = _paths(Path(args.runtime_state_root))
    operation = _operation("register-coolify", operation_id=args.operation_id)
    current = None
    if paths.recovery_manifest.exists():
        current = read_private_state(paths, operation=operation)
        # Reject a malformed existing controller registry before any write.
        list_coolify_controllers(current)
        document = json.loads(current.canonical_object_bytes)
    else:
        if paths.root.exists() and any(p.is_file() for p in paths.root.rglob("*")):
            raise ValueError("incomplete Mother private-state target already contains data")
        document = {"kind": "main_computer.mother.private_state.v1", "schema_version": 1, "networks": {}}

    placement = ("server_uuid", "project_uuid", "environment_uuid")
    entry = {}
    source_root = (Path(args.repo).expanduser() / DEFAULT_RUNTIME_STATE_ROOT
                   if args.repo is not None else args.from_runtime_state_root)
    if source_root is not None:
        source = _paths(Path(source_root))
        if source.root == paths.root:
            raise ValueError("source and destination Mother registries must differ")
        try:
            verified = read_private_state(source, operation=operation)
            controller = resolve_coolify_controller(verified, args.network, args.controller, require_token=False)
            raw = json.loads(verified.canonical_object_bytes)["networks"][args.network]["coolify"]["controllers"][args.controller]
            token, _ = _resolve_token(raw, "controller-enrollment", base_dir=source.identity_file.parent)
            url = controller.base_url
            entry.update({key: raw[key] for key in placement if raw.get(key)})
            for key in ("server_name", "project_name", "project_name_hint", "environment_name"):
                if isinstance(raw.get(key), str) and raw[key]:
                    entry[key] = raw[key]
        except Exception:
            raise ValueError("source controller could not be resolved from verified Mother state") from None
    else:
        url = args.url.strip()
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                token = getpass.getpass("Coolify API token (hidden): ")
        except (getpass.GetPassWarning, EOFError):
            raise ValueError("a terminal with hidden token input is required") from None

    # Use the same origin and bearer-token boundaries as website deployment.
    try:
        parsed = urlsplit(url)
        parsed.port
        valid = (parsed.scheme in ("http", "https") and parsed.hostname
                 and parsed.path in ("", "/") and not parsed.username and not parsed.password
                 and not parsed.query and not parsed.fragment
                 and not any(c.isspace() or ord(c) < 32 for c in url))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("invalid Coolify API origin")
    if not isinstance(token, str) or not 10 <= len(token) <= 4096 or any(c.isspace() or ord(c) < 32 for c in token):
        raise ValueError("invalid Coolify API token")
    entry.update(url=url.rstrip("/"), api_token=token, enabled=True, mutation_authority="observe-only")
    for key in placement:
        value = getattr(args, key) or entry.get(key)
        if value is not None:
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,80}", value):
                raise ValueError("invalid Coolify placement identifier: " + key)
            entry[key] = value

    network = document["networks"].setdefault(args.network, {})
    if not isinstance(network, dict):
        raise ValueError("existing Mother network is malformed")
    coolify = network.setdefault("coolify", {"mutation_authority": "observe-only", "controllers": {}})
    if not isinstance(coolify, dict) or coolify.get("mutation_authority") != "observe-only":
        raise ValueError("existing Coolify authority is not observe-only")
    controllers = coolify.get("controllers")
    if not isinstance(controllers, dict):
        raise ValueError("existing Coolify controller mapping is malformed")
    existing = controllers.get(args.controller)
    if args.controller in controllers:
        if not isinstance(existing, dict) or any(existing.get(k) != v for k, v in entry.items()):
            raise ValueError("different controller registration already exists; refusing replacement")
        print("controller already registered; write performed: no")
        return 0
    controllers[args.controller] = entry
    metadata = dict(updated_at=_utc_now(), updated_by_action_id=operation.operation_id, operation=operation)
    if current is None:
        closure = prepare_private_state_bootstrap(paths, document, **metadata)
    else:
        closure = prepare_private_state_successor(current, document, **metadata)
    print(f"controller: {args.network}/{args.controller}")
    print(f"planned generation: {closure.binding.generation}")
    print("network access performed: no; secrets printed: 0")
    if not args.write:
        print("write performed: no (dry-run)")
        return 0
    if current is None:
        install_verified_private_state(paths, closure, None, operation=operation)
    else:
        replace_verified_private_state(paths, closure, current.binding, operation=operation)
    verified = read_private_state(paths, operation=operation)
    if verified.binding != closure.binding:
        raise RuntimeError("installed controller state did not verify")
    resolve_coolify_controller(verified, args.network, args.controller)
    print("MOTHER_COOLIFY_REGISTERED; stable read: passed; write performed: yes")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    bootstrap = subparsers.add_parser("bootstrap", help="plan or install generation-one Mother private state")
    bootstrap.add_argument("--source", default=str(DEFAULT_SOURCE))
    bootstrap.add_argument("--runtime-state-root", default=str(DEFAULT_RUNTIME_STATE_ROOT))
    bootstrap.add_argument("--updated-at", help="explicit UTC timestamp for reproducible bootstrap material")
    bootstrap.add_argument("--operation-id")
    bootstrap.add_argument("--write", action="store_true", help="perform the manifest-last installation")
    bootstrap.set_defaults(handler=_cmd_bootstrap)

    register = subparsers.add_parser("register-coolify", help="enroll a controller without creating blockchain identities")
    register.add_argument("--runtime-state-root", default=str(DEFAULT_RUNTIME_STATE_ROOT))
    register.add_argument("--network", choices=("mainnet", "testnet", "test", "dev"), required=True)
    register.add_argument("--controller", required=True)
    origin = register.add_mutually_exclusive_group(required=True)
    origin.add_argument("--repo", help="source Main Computer checkout root; import the selected controller from runtime/state/mother")
    origin.add_argument("--from-runtime-state-root", help="explicitly import only the selected controller from verified Mother state")
    origin.add_argument("--url", help="Coolify origin; the token is prompted for without echo")
    for key in ("server", "project", "environment"):
        register.add_argument(f"--{key}-uuid")
    register.add_argument("--operation-id")
    register.add_argument("--write", action="store_true", help="commit through the Mother private-state writer")
    register.set_defaults(handler=_cmd_register_coolify)
    generate_base = subparsers.add_parser(
        "generate-base",
        help="generate an empty-but-workable base Mother runtime/identity at installation creation",
    )
    generate_base.add_argument("--runtime-state-root", default=str(DEFAULT_RUNTIME_STATE_ROOT))
    generate_base.add_argument("--write", action="store_true", help="perform generation (default is dry-run)")
    generate_base.set_defaults(handler=_cmd_generate_base)

    validate = subparsers.add_parser("validate", help="verify committed Mother private state through the production reader")
    validate.add_argument("--runtime-state-root", default=str(DEFAULT_RUNTIME_STATE_ROOT))
    validate.add_argument("--operation-id")
    validate.set_defaults(handler=_cmd_validate)

    reseal = subparsers.add_parser(
        "reseal",
        help="verify recovery material and reseal an explicitly edited local private identity",
    )
    reseal.add_argument("--runtime-state-root", default=str(DEFAULT_RUNTIME_STATE_ROOT))
    reseal.add_argument("--updated-at", help="explicit UTC timestamp for reproducible reseal metadata")
    reseal.add_argument("--operation-id")
    reseal.add_argument("--write", action="store_true", help="accept the edited identity and rebuild its content reference")
    reseal.set_defaults(handler=_cmd_reseal)

    show = subparsers.add_parser("show", help="display committed Mother private state with secrets removed")
    show.add_argument("--runtime-state-root", default=str(DEFAULT_RUNTIME_STATE_ROOT))
    show.add_argument("--operation-id")
    show.add_argument("--redacted", action="store_true")
    show.set_defaults(handler=_cmd_show)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except MotherError as exc:
        print(str(exc), file=sys.stderr)
        return exit_code_for(exc)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        print(f"mother-state error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
