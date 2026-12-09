"""MCEL v1 contract for navigable semantic destinations.

Identity, destination and presentation are distinct. A destination is a real,
shareable canonical URL, independent of whether the shell handles a primary
click in place. An address is not authorization to read or mutate the resource.
"""
from __future__ import annotations

import re
import math
from main_computer.editor_repository import repository_path
from urllib.parse import quote, unquote, urlsplit, parse_qsl

SCHEMA = "mcel.navigation-destination.v1"
OPEN_MODES = ("same-tab", "new-tab", "new-window")
_ID = re.compile(r"^[a-z][a-z0-9]*(?:[.-][a-z0-9]+)*$")
_FIELD = re.compile(r"\{([A-Za-z][A-Za-z0-9]*)\}")
_VALID_PATH = re.compile(r"^/applications(?:/[A-Za-z0-9._~!$&'()+,;=:@%{}-]+)*$")


class NavigationContractError(ValueError):
    """A destination cannot be presented as a canonical navigable place."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise NavigationContractError(reason)


def validate_workspace_query(path: str, query: str) -> bool:
    """Only enrolled address fields are portable; runtime tokens never are."""
    try:
        if re.search(r"%(?![0-9a-fA-F]{2})", query):
            return False
        pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=6 if path == "/applications/calculator" else 4)
        if len(dict(pairs)) != len(pairs):
            return False
        for key, value in pairs:
            if any(ord(c) < 32 or ord(c) == 127 for c in value):
                return False
            if path in ("/applications/task-manager", "/applications/task-manager/all-processes", "/applications/task-manager/server-processes", "/applications/task-manager/connections", "/applications/task-manager/hardware"):
                valid = (key == "query" and len(value) <= 512 or key == "limit" and bool(re.fullmatch(r"(?:[5-9]|[1-9][0-9]|100)", value)) or key == "includeConnections" and value in ("true", "false"))
            elif path == "/applications/revision-control" or path in {"/applications/revision-control/" + v for v in REVISION_CONTROL_VIEWS[1:]}:
                valid = (key == "project" and bool(re.fullmatch(r"[0-9a-f]{32}", value)) or
                         key == "site" and bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{1,62}[a-z0-9]", value)))
            elif path == "/applications/web-studio":
                valid = key == "site" and bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{1,62}[a-z0-9]", value))
            elif path == "/applications/calculator":
                valid = (key == "mode" and value in ("basic", "graphing", "symbolic", "help") or
                         key == "expression" and 0 < len(value) <= 512 and bool(value.strip()) or
                         key in ("xMin", "xMax", "yMin", "yMax") and
                         bool(re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value)) and math.isfinite(float(value)))
            elif path == "/applications/wallet":
                valid = (key == "view" and value in ("portfolio", "wallet-details", "transfer", "organization-slh", "history") or
                         key == "network" and value in ("mainnet", "testnet", "test", "dev") or
                         key == "historyNetwork" and value in ("all", "mainnet", "testnet", "test", "dev"))
            elif path == "/applications/worker":
                valid = key == "view" and value in ("hub-choice", "worker", "requester")
            elif path == "/applications/email":
                valid = (key == "account" and bool(re.fullmatch(r"(?:unified|account:[A-Za-z0-9][A-Za-z0-9._:-]{0,149})", value)) or
                         key == "folder" and value in ("inbox", "starred", "sent", "drafts", "all", "spam", "trash"))
            elif path == "/applications/onlyoffice":
                valid = key == "workbook" and 0 < len(value) <= 256 and not any(c in value for c in "\\:") and all(part and not part.startswith(".") for part in value.split("/")) and value.lower().endswith(".xlsx")
            elif path == "/applications/chat-console":
                valid = key == "thread" and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,255}", value))
            elif path == "/applications/document":
                valid = key == "document" and (value == "" or bool(re.fullmatch(r"new:[0-9a-f]{32}", value)) or (len(value) <= 512 and not any(c in value for c in "\\:") and all(part and part not in (".", "..") for part in value.split("/"))))
            elif path == "/applications/terminal":
                valid = key == "session" and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value))
            elif path == "/applications/code-editor":
                valid = (key == "repo" and repository_path(value) or key == "file" and (value == "" or repository_path(value, allow_root=False)))
            elif path == "/applications/file-explorer":
                valid = (key == "root" and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value)) or key in ("directory", "preview") and (key != "preview" or bool(value)) and len(value) <= 512 and not any(c in value for c in "\\:") and (not value or all(part and part not in (".", "..") for part in value.split("/"))) or key == "search" and 0 < len(value) <= 256 and bool(value.strip()))
            else:
                valid = False
            if not valid:
                return False
        if path.startswith("/applications/revision-control") and "site" in dict(pairs):
            return "project" in dict(pairs)
        if path == "/applications/email":
            params = dict(pairs)
            return (params.get("account") == "unified" and "folder" not in params or
                    params.get("account", "").startswith("account:") and "folder" in params)
        if path == "/applications/calculator":
            params = dict(pairs)
            mode = params.get("mode")
            expression = "expression" in params
            bounds = ("xMin", "xMax", "yMin", "yMax")
            if mode is None or expression and mode not in ("basic", "graphing"):
                return False
            if mode == "graphing" and expression:
                return (all(k in params for k in bounds) and
                        float(params["xMin"]) < float(params["xMax"]) and
                        float(params["yMin"]) < float(params["yMax"]))
            return not any(k in params for k in bounds)
        return bool(pairs) and (path != "/applications/file-explorer" or "root" in dict(pairs)) and (path != "/applications/code-editor" or "repo" in dict(pairs))
    except (ValueError, UnicodeError):
        return False


def validate_destination(destination: dict) -> dict:
    """Validate a declarative address, including an optional path template.

    A link is accessible through all browser-native opening modes.  For a
    template, `resolve_destination` must bind every segment before a link is
    made interactive. Query strings containing runtime/privilege state are not
    portable addresses; such state must stay in application/session storage.
    """
    _require(isinstance(destination, dict), "destination-not-object")
    _require(set(destination) == {"schema", "id", "href", "openModes", "access"},
             "destination-fields-invalid")
    _require(destination["schema"] == SCHEMA, "navigation-schema-invalid")
    _require(isinstance(destination["id"], str) and _ID.fullmatch(destination["id"]) is not None,
             "destination-id-invalid")
    _require(destination["access"] in ("public", "authenticated", "administrator"),
             "destination-access-invalid")
    _require(destination["openModes"] == list(OPEN_MODES), "destination-opening-modes-incomplete")
    href = destination["href"]
    _require(isinstance(href, str) and len(href) <= 2048 and not any(c.isspace() for c in href),
             "destination-href-invalid")
    parsed = urlsplit(href)
    _require(not parsed.scheme and not parsed.netloc and not parsed.fragment,
             "destination-not-local-canonical")
    if parsed.query:
        _require(validate_workspace_query(parsed.path, parsed.query), "destination-query-not-canonical")
    path = parsed.path
    _require(bool(_VALID_PATH.fullmatch(path)) and "//" not in path and "\\" not in path,
             "destination-path-invalid")
    _require(all(segment not in (".", "..") for segment in unquote(path).split("/")),
             "destination-traversal-forbidden")
    _require("%2f" not in path.lower() and "%5c" not in path.lower(),
             "destination-encoded-separator-forbidden")
    fields = _FIELD.findall(path)
    _require(len(fields) == len(set(fields)) and path.count("{") == len(fields) and
             path.count("}") == len(fields), "destination-template-invalid")
    _require(all(re.fullmatch(r"\{[A-Za-z][A-Za-z0-9]*\}", segment) is not None
                 for segment in path.split("/") if "{" in segment or "}" in segment),
             "destination-template-invalid")
    return destination


def resolve_destination(destination: dict, params: dict[str, str] | None = None) -> str:
    """Return a canonical, browser-openable path only when fully bound."""
    validate_destination(destination)
    params = {} if params is None else params
    _require(isinstance(params, dict), "destination-parameters-invalid")
    fields = set(_FIELD.findall(destination["href"]))
    _require(set(params) == fields, "destination-parameters-mismatch")
    href = destination["href"]
    for name in fields:
        value = params[name]
        _require(isinstance(value, str) and bool(value) and len(value) <= 256 and
                 value not in (".", "..") and not any(c in value for c in "/\\?#\x00"),
                 "destination-parameter-unsafe")
        href = href.replace("{" + name + "}", quote(value, safe="-._~"))
    _require("{" not in href and "}" not in href, "destination-unresolved")
    return href


def make_destination(identifier: str, href: str, *, access: str = "public") -> dict:
    value = {"schema": SCHEMA, "id": identifier, "href": href,
             "openModes": list(OPEN_MODES), "access": access}
    validate_destination(value)
    return value


# The first semantic navigation operation deliberately admits only declared
# addressable views of the currently mounted application. Resource activation,
# handoff transport and permission grants are separate, not implicit in it.
VIEW_REQUEST_SCHEMA = "mcel.navigation-view-request.v1"
VIEW_RECEIPT_SCHEMA = "mcel.navigation-view-receipt.v1"


def view_navigation_protocol() -> dict:
    return {"requestSchema": VIEW_REQUEST_SCHEMA, "receiptSchema": VIEW_RECEIPT_SCHEMA,
            "operation": "navigate-view"}


def validate_view_navigation_request(request: dict, view_routes: dict) -> dict:
    _require(isinstance(request, dict) and set(request) == {"schema", "operation", "appId", "path"},
             "view-request-fields-invalid")
    _require(request["schema"] == VIEW_REQUEST_SCHEMA and request["operation"] == "navigate-view",
             "view-request-schema-invalid")
    app_id, path = request["appId"], request["path"]
    _require(isinstance(app_id, str) and isinstance(path, str) and
             path in view_routes.get(app_id, {}).values(), "view-destination-not-declared")
    return dict(request)


# File associations shared by discovery and navigation resolution. The file
# explorer's existing category classifier retains its precedence and scope.
# A category is only a compatibility hint, not proof of resource access.
FILE_RESOURCE_HANDLERS = {
    "spreadsheet": "onlyoffice", "game": "game-editor", "asset": "game-editor",
    "text": "document", "code": "code-editor",
}
RESOURCE_NAVIGATION_SCHEMA = "mcel.resource-navigation.v1"


def file_resource_handler(category: str) -> str | None:
    return FILE_RESOURCE_HANDLERS.get(category)


def resource_navigation_protocol(apps: list[dict]) -> dict:
    routes = {app["id"]: app["route"] for app in apps}
    for app_id, route in routes.items():
        make_destination("applications." + app_id, route)
    _require(set(FILE_RESOURCE_HANDLERS.values()) | {"file-explorer", "chat-console"} <= routes.keys(),
             "resource-handler-not-registered")
    return {"schema": RESOURCE_NAVIGATION_SCHEMA,
            "routes": routes, "fileHandlers": dict(FILE_RESOURCE_HANDLERS),
            # Existing source-backed embedding relationship. Further slots
            # require an enrolled host and its own acceptance evidence.
            "slots": {"onlyoffice": {"workbook-chat": ["chat-console"]}, "code-editor": {"repository-terminal": ["terminal"]}}}


# Route suffix -> semantic view. All admission, dispatch, and browser route
# projections consume this declaration; no independently authored tab sets.
TASK_MANAGER_VIEW_TABS = {
    "server-processes": "server-processes",
    "all-processes": "all-processes",
    "connections": "connections",
    "hardware": "cpu-gpu",
    "operations": "operations",
}


def task_manager_navigation_routes() -> dict[str, str]:
    return {view: resolve_destination(make_destination(
        "applications.task-manager." + suffix,
        "/applications/task-manager/" + suffix))
        for suffix, view in TASK_MANAGER_VIEW_TABS.items()}


# Revision Control workspace addresses are shared by admission, shell and child.
REVISION_CONTROL_VIEWS = ('overview', 'changes', 'history', 'branches', 'integrate', 'change-sets', 'shelves', 'patches', 'archives', 'remote', 'groups', 'operations', 'repositories', 'exclusions', 'recovery', 'binaries')

def revision_control_navigation_routes() -> dict[str, str]:
    return {view: resolve_destination(make_destination(
        "applications.revision-control." + view,
        "/applications/revision-control" + ("/" + view if view != "overview" else "")))
        for view in REVISION_CONTROL_VIEWS}
