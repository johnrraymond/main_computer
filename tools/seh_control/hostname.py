"""Parse the registered application hostnames without DNS diagnostics."""
from __future__ import annotations
import re
from urllib.parse import urlsplit


def domain_hosts(application: dict) -> list[str]:
    """Parse Coolify's `domains` or `fqdn` forms, without exposing paths."""
    names: set[str] = set()
    for field in ('domains', 'fqdn'):
        value = application.get(field)
        if isinstance(value, str):
            raw = [value]
        elif isinstance(value, (tuple, list)):
            raw = [entry for entry in value if isinstance(entry, str)]
        else:
            continue
        for entry in raw:
            for token in re.split(r'[,;\s]+', entry):
                if not token:
                    continue
                parsed = urlsplit(token if '://' in token else '//' + token)
                if parsed.hostname and not parsed.username and not parsed.password:
                    names.add(parsed.hostname.lower().rstrip('.'))
    return sorted(names)
