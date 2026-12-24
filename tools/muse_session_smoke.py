"""MCA01 transport qualification smoke for Muse Canon conversation adoption.

Read-only discovery first. This tool never reconstructs a conversation and
never treats a model completion chain as adoption of a graphical thread.
Until a transport is qualified that resolves a muse.ai thread URL to a
controllable authenticated session, live continuation reports BLOCKED.
"""
from __future__ import annotations
import argparse, json, os, re, sys
from urllib.parse import urlparse

THREAD_RE = re.compile(r"^/thread/([0-9a-fA-F-]{36})/?$")

def parse_thread_url(url: str) -> dict:
    p = urlparse(url.strip())
    if p.scheme != "https" or p.netloc != "muse.ai":
        return {"valid": False, "error": "expected https://muse.ai/thread/<uuid>"}
    m = THREAD_RE.match(p.path)
    if not m:
        return {"valid": False, "error": "thread id is not a uuid in /thread/<uuid>"}
    return {"valid": True, "thread_id": m.group(1).lower(), "url": url.strip()}

def discover() -> dict:
    from main_computer.providers.muse_canon import api_key_status, DEFAULT_BASE_URL, DEFAULT_MODEL
    key = api_key_status()
    return {
        "phase": "MCA01", "mode": "discover",
        "interfaces": [
            {"name": "meta-model-api", "base_url": os.environ.get("MUSE_CANON_BASE_URL", DEFAULT_BASE_URL),
             "model": os.environ.get("MUSE_CANON_MODEL", DEFAULT_MODEL),
             "key_present": key["present"], "key_source": key["source"], "key_masked": key["masked"],
             "capability": "model completions only",
             "thread_adoption": "NOT_ESTABLISHED",
             "note": "A completion chain does not prove adoption of an existing graphical thread."},
            {"name": "muse-graphical-thread", "url_shape": "https://muse.ai/thread/<uuid>",
             "capability": "existing conversation identity",
             "thread_adoption": "UNRESOLVED",
             "note": "No documented external transport resolves this URL to a controllable authenticated session."},
        ],
        "verdict": "BLOCKED",
        "blocker": "No qualified transport from graphical thread URL to controllable authenticated session.",
        "next_gate": "Qualify a transport, or record MCA01 live adoption BLOCKED at the provider boundary.",
    }

def inspect(url: str) -> dict:
    parsed = parse_thread_url(url)
    if not parsed["valid"]:
        return {"phase": "MCA01", "mode": "inspect", "verdict": "FAIL", **parsed}
    return {"phase": "MCA01", "mode": "inspect", "verdict": "BLOCKED",
            **parsed, "identity_binding": "UNRESOLVED",
            "blocker": "URL parses and thread identity is extracted, but no qualified transport binds it to an authenticated controllable session.",
            "submitted_turn": False}

def submit_next(url: str, confirm: bool) -> dict:
    if not confirm:
        return {"phase": "MCA01", "mode": "next", "verdict": "BLOCKED",
                "blocker": "Live turn requires explicit --confirm authorization.", "submitted_turn": False}
    result = inspect(url)
    result["mode"] = "next"
    result["submitted_turn"] = False
    return result

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--list-sessions", action="store_true")
    ap.add_argument("--url")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--next", action="store_true", dest="next_turn")
    ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args(argv)
    if a.list_sessions:
        out = {"phase": "MCA01", "mode": "list-sessions", "verdict": "BLOCKED", "sessions": [],
               "blocker": "Session enumeration requires the same unqualified transport."}
    elif a.next_turn:
        out = submit_next(a.url or "", a.confirm)
    elif a.inspect or a.url:
        out = inspect(a.url or "")
    else:
        out = discover()
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0 if out["verdict"] in {"BLOCKED"} else 1

if __name__ == "__main__":
    sys.exit(main())
