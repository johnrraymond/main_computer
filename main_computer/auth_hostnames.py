"""Canonical, loopback-only Main Computer origin policy for the hardened candidate.

The authenticated host and ONLYOFFICE share one HTTPS listener.  The dev and
unleashed installation modes are mutually exclusive owners of the 8765 lane.
Browsers resolve the reserved .localhost suffix natively; no DNS or hosts-file changes are made.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit
from main_computer.gateway_domains import domain

HOSTS = {
    'dev': 'dev.main-computer.localhost',
    'unleashed': 'unleashed.main-computer.localhost',
    'debug': 'debug.main-computer.localhost',
    'safe': 'safe.main-computer.localhost',
    'onlyoffice': 'onlyoffice.main-computer.localhost',
}
APP_PORTS = {'dev': 8765, 'unleashed': 8765, 'debug': 28865, 'safe': 38865}
TLS_PORT = 8875


def canonical_host(mode: str) -> str:
    if mode not in HOSTS:
        raise ValueError('UNRECOGNIZED_MAIN_COMPUTER_MODE')
    return HOSTS[mode]


def auth_origin(mode: str, port: int | None = None) -> str:
    return f'https://{canonical_host(mode)}:{domain('primary' if mode == 'onlyoffice' else mode).gateway_port if port is None else port}'


def managed_browser_resolver_rules() -> str:
    maps = ', '.join(f'MAP {name} 127.0.0.1' for name in HOSTS.values())
    # Historical lab helper only. Normal browsers need no custom resolver.
    return maps + ', MAP *.main-computer.localhost ^NOTFOUND, EXCLUDE localhost'


def validate_origin(value: str, *, port: int | None = None) -> bool:
    try:
        parsed = urlsplit(value)
        expected = {host: domain('primary' if mode == 'onlyoffice' else mode).gateway_port for mode,host in HOSTS.items()}
        return (parsed.scheme == 'https' and parsed.hostname in HOSTS.values()
                and parsed.port == (expected.get(parsed.hostname) if port is None else port) and not parsed.username and not parsed.password
                and not parsed.path.rstrip('/') and not parsed.query and not parsed.fragment)
    except ValueError:
        return False


def active_auth_hosts(primary_owner: str) -> frozenset[str]:
    """Only one of Dev and Unleashed may own the primary backend lane."""
    if primary_owner in {'debug', 'safe'}:
        return frozenset((HOSTS[primary_owner],))
    if primary_owner not in {'dev', 'unleashed'}:
        raise ValueError('PRIMARY_LANE_OWNER_REQUIRED')
    return frozenset((HOSTS[primary_owner], HOSTS['debug'], HOSTS['safe']))
