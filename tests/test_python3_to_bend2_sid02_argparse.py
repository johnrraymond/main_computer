"""Fixed positional arguments, choices, and linked native converters."""
import struct
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import argparse
from pathlib import Path

def main(argv=None):
    p = argparse.ArgumentParser(description='SLH')
    p.add_argument('command', choices=['run'])
    p.add_argument('--state-dir', type=Path, default=Path('/tmp/slh'))
    p.add_argument('--parent-pid', type=int, required=True)
    p.add_argument('--parent-created', type=float, required=True)
    args = p.parse_args(argv)
    return (args.command, args.state_dir, args.parent_pid, args.parent_created)
'''


def test_slh_argument_schema():
    code = Compiler(SOURCE, 'entry.py').compile(service_entry=True)
    for marker in ('Service.raw("argadd",', 'Service.raw("argparse",', 'parent_created', 'state_dir'):
        assert marker in code


def test_linked_path_alias():
    code = Compiler(SOURCE.replace('from pathlib import Path', 'import pathlib as paths').replace('type=Path', 'type=paths.Path').replace('default=Path(', 'default=paths.Path('), 'entry.py').compile(service_entry=True)
    assert 'Service.raw("argadd",' in code


@pytest.mark.parametrize('declaration', [
    "p.add_argument('command', required=True)",
    "p.add_argument('command', action='store_true')",
    "p.add_argument('command', nargs='*')",
    "p.add_argument('command', type=bool)",
    "p.add_argument('-c')",
    "p.add_argument('--flag', action='store_true', choices=[True])",
])
def test_reject_unsupported_schema(declaration):
    with pytest.raises(TranslationError):
        Compiler(SOURCE.replace("p.add_argument('command', choices=['run'])", declaration), 'entry.py').compile(service_entry=True)


def test_native_argument_schema(native_store):
    c = native_store
    def op(cmd, *refs): return c(cmd, ','.join(refs))
    def txt(s): return c('text', s)
    def probe(cmd, *refs): return c('probe', op(cmd, *refs))
    none, yes, no = c('none'), c('true'), c('false')
    def parser(): return op('argparser', txt('SLH'), yes, yes)
    def add(p, name, kind='str', default=none, required=no, action='store', choices=none):
        assert probe('argadd', p, txt(name), txt(kind), default, required, txt(action), none, choices) == 'OK:N;'
    def parse(p, *args): return op('argparse', p, op('list', *map(txt, args)))
    def field(obj, name): return op('attr:'+name, obj)
    def number(obj, name, n):
        assert c('probe', field(obj, name)) == 'OK:F'+struct.pack('>d', n).hex()+';'
    p = parser(); path = op('path', txt('/tmp/slh'))
    add(p, 'command', choices=op('list', txt('run')))
    add(p, '--state-dir', 'Path', path)
    add(p, '--parent-pid', 'int', required=yes)
    add(p, '--parent-created', 'float', required=yes)
    a = parse(p, '--parent-pid', '42', 'run', '--parent-created', '1797446137.125')
    assert c('probe', field(a, 'command')) == 'OK:S3:run'
    assert field(a, 'state_dir') == path
    assert c('probe', field(a, 'parent_pid')) == 'OK:I42;'
    number(a, 'parent_created', 1797446137.125)
    a = parse(p, 'run', '--state-dir=/tmp//other/./', '--parent-pid=7', '--parent-created', '-0.125')
    assert c('probe', field(a, 'state_dir')) == 'OK:P10:/tmp/other'
    number(a, 'parent_created', -.125)
    for invalid in [
        ('stop','--parent-pid=7','--parent-created=1.5'),
        ('--parent-pid=7','--parent-created=1.5'),
        ('run','extra','--parent-pid=7','--parent-created=1.5'),
        ('run','--parent-pid=7'),
        ('run','--parent-pid=7','--parent-created=bad'),
        ('run','--parent-pid=7','--parent-created=inf'),
        ('run','--parent-pid=7','--parent-created=0x1p2'),
        ('run','--parent-pid=7','--parent-created=bad','--parent-created=1.5'),
        ('run','--parent-pid=7','--parent-created=1.5','--unknown'),
        ('run','--parent-pid=7','--parent-created','--state-dir=/tmp'),
    ]:
        with pytest.raises(AssertionError): parse(p,*invalid)
    # Multiple positional slots, conversion before choices, defaults and
    # interspersed flags. A repeated invalid choice must not be hidden.
    q = parser()
    add(q,'name');add(q,'count','int',choices=op('tuple',c('integer','2'),c('integer','3')))
    add(q,'--mode',choices=op('tuple',txt('a'),txt('b')),default=txt('a'))
    add(q,'--scale','float',txt('2.5'))
    add(q,'--directory','Path',txt('/tmp//fallback'))
    add(q,'--verbose',default=no,action='store_true')
    a=parse(q,'test','--verbose','--mode=b','2')
    assert c('probe',field(a,'count'))=='OK:I2;'
    assert c('probe',field(a,'mode'))=='OK:S1:b'
    assert c('probe',field(a,'verbose'))=='OK:B1;'
    assert c('probe',field(a,'directory'))=='OK:P13:/tmp/fallback'
    number(a,'scale',2.5)
    a=parse(q,'--','--literal','3')
    assert c('probe',field(a,'name'))=='OK:S9:--literal'
    for invalid in [('test','4'),('test','2','--mode=c','--mode=b'),('test','2','--verbose=true')]:
        with pytest.raises(AssertionError):parse(q,*invalid)
