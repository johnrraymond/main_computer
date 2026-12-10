"""WS10: exact legacy application bookmark migration and retired API boundary."""
from urllib.parse import urlsplit, urlencode
import re

_SITE = re.compile(r"[a-z0-9][a-z0-9-]{1,62}[a-z0-9]")
_APP = re.compile(r"/(?:applications|apps|app)/website-builder(?:/([^/]+))?/?")
_API_PREFIXES = ("/api/applications/website-builder", "/api/applications/websites")


def replacement(path):
    """Only old application routes are migrated; query/host cannot select another destination."""
    match = _APP.fullmatch(urlsplit(path).path)
    if match is None:
        return None
    site = match.group(1)
    if site is not None and not _SITE.fullmatch(site):
        return None
    return "/applications/web-studio" + ("?" + urlencode({"site": site}) if site else "")


def retired_api(path):
    path = urlsplit(path).path
    return any(path == prefix or path.startswith(prefix + "/") for prefix in _API_PREFIXES)


def handle_retired_website_builder(handler, *, method):
    if retired_api(handler.path):
        handler._send_json({"ok": False, "code": "WEBSITE_BUILDER_RETIRED",
                            "message": "Use Web Studio. Legacy website application operations are retired.",
                            "replacement": "/applications/web-studio"}, status=410)
        return True
    location = replacement(handler.path) if method == "GET" else None
    if location is None:
        return False
    handler.send_response(302)
    handler.send_header("Location", location)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", "0")
    handler.end_headers()
    return True
