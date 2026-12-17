"""Shared textual address classification; no change to transport admission."""
import ipaddress
import random
from pathlib import Path
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store


def test_general_source_emission():
    source = '''import ipaddress
def check(host):
    try:
        ip = ipaddress.ip_address(host)
        return (ip.version, ip.is_private, ip.is_loopback, ip.is_link_local, str(ip))
    except ValueError:
        return None
'''
    code = Compiler(source, 'address_policy.py').compile(cases=[])
    assert 'Service.raw("ip_address",' in code


def test_native_classification(native_store):
    c = native_store
    addresses = set()
    for cls in (ipaddress._IPv4Constants, ipaddress._IPv6Constants):
        for net in cls._private_networks + cls._private_networks_exceptions:
            for n in (int(net.network_address)-1, int(net.network_address), int(net.broadcast_address), int(net.broadcast_address)+1):
                if 0 <= n < 1 << net.max_prefixlen:
                    addresses.add(str(net.network_address.__class__(n)))
    rng = random.Random(62028417)
    for cls, bits in ((ipaddress.IPv4Address, 32), (ipaddress.IPv6Address, 128)):
        addresses.update(str(cls(rng.getrandbits(bits))) for _ in range(32))
    addresses.update(('8.8.8.8', '2001:4860::1', 'fe80::1%eth0', '::ffff:127.0.0.1', '::ffff:169.254.1.2', '::ffff:8.8.8.8', '2001:0:0:1:0:0:1:1'))
    for literal in sorted(addresses):
        py = ipaddress.ip_address(literal)
        obj = c('ip_address', c('text', literal))
        def attr(name): return c('probe', c('attr:'+name,obj))
        assert attr('version') == f'OK:I{py.version};', literal
        for name in ('is_private', 'is_loopback', 'is_link_local'):
            assert attr(name) == f'OK:B{int(getattr(py,name))};', (literal,name)
        # Python 3.12 uses hexadecimal rendering even for mapped IPv6.
        canonical = py.compressed
        if py.version == 6 and py.ipv4_mapped is not None:
            n = int(py.ipv4_mapped)
            canonical = f'::ffff:{n>>16:x}:{n&65535:x}'
        expected = f'OK:S{len(canonical)}:{canonical}'
        assert attr('compressed') == expected, literal
        assert c('probe', c('str',obj)) == expected, literal
    for literal in ('example.invalid', '', '1.2.3.999', 'fe80::1%', 'fe80::1%x%y', '10.0.0.1/24'):
        assert c('probe', c('ip_address', c('text',literal))).startswith('ERR:ValueError:'),literal


def test_hub_transport_predicate_unchanged():
    path = Path(__file__).resolve().parents[1] / 'tools/python3_to_bend2/service_url.h'
    text = path.read_text()
    assert '||!so_private_v4(private_ip->text)||' in text
