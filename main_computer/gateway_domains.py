"""Canonical gateway domain layout; independent of release certification."""
from dataclasses import dataclass
from pathlib import Path
import json
import os


@dataclass(frozen=True)
class Domain:
    name: str
    gateway_port: int
    app_port: int
    docs_port: int
    docs_https_port: int
    docs_host: str
    project: str

    @property
    def docs_origin(self):
        return f'https://{self.docs_host}:{self.docs_https_port}'

    @property
    def container(self):
        return self.project + '-documentserver'

    @property
    def ports(self):
        return (self.app_port, self.app_port + 1, self.app_port + 2, self.gateway_port)

    def state(self, base: Path):
        return base if self.name == 'primary' else base.with_name(base.name + '-' + self.name)


DOMAINS = {
    'primary': Domain('primary', 8875, 8765, 18085, 18086, 'onlyoffice.main-computer.localhost', 'main-computer-onlyoffice'),
    'debug': Domain('debug', 28875, 28865, 28085, 28086, 'onlyoffice-debug.main-computer.localhost', 'main-computer-onlyoffice-debug'),
    'safe': Domain('safe', 38875, 38865, 38085, 38086, 'onlyoffice-safe.main-computer.localhost', 'main-computer-onlyoffice-safe'),
}


def domain(mode):
    if mode in ('dev', 'unleashed', 'primary'):
        return DOMAINS['primary']
    if mode not in ('debug', 'safe'):
        raise ValueError('UNKNOWN_GATEWAY_DOMAIN')
    return DOMAINS[mode]


def base_state():
    if os.name != 'nt' or not os.getenv('LOCALAPPDATA'):
        raise RuntimeError('WINDOWS_LOCALAPPDATA_REQUIRED')
    return Path(os.environ['LOCALAPPDATA']) / 'MainComputer' / 'AuthBootstrap'


def same_path(a, b):
    return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))


def read_record(path):
    with path.open(encoding='utf-8-sig') as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise RuntimeError('INVALID_INSTALLATION_RECORD')
    return value


def installed_mode(root):
    root = Path(root).resolve()
    launcher = root / 'runtime/start_stop/main-computer-launcher.json'
    install = root / 'runtime/main-computer-install.json'
    if not launcher.exists() and not install.exists():
        return None
    if not launcher.is_file() or not install.is_file():
        raise RuntimeError('INCOMPLETE_INSTALLATION_IDENTITY')
    a, b = read_record(launcher), read_record(install)
    if (a.get('schema_version') != 1 or a.get('tree_kind') != 'installed'
            or a.get('mode') not in ('unleashed', 'debug', 'safe')
            or a['mode'] != b.get('mode')
            or not all(same_path(x.get('install_root', ''), root) for x in (a,b))
            or not same_path(b.get('launcher_context', ''), launcher)):
        raise RuntimeError('INSTALLATION_IDENTITY_MISMATCH')
    return a['mode']


def state_for_root(base, root):
    mode = installed_mode(root)
    return domain(mode).state(base) if mode else base


def runtime_state(base):
    if os.getenv('MAIN_COMPUTER_HARDENED_CANDIDATE') == '1':
        return domain(os.getenv('MAIN_COMPUTER_PRIMARY_OWNER', 'dev')).state(base)
    return base


def gateway_port_for_host(host):
    for mode in ('dev','unleashed','debug','safe'):
        if host == mode + '.main-computer.localhost':
            return domain(mode).gateway_port
    raise ValueError('UNKNOWN_GATEWAY_HOST')
