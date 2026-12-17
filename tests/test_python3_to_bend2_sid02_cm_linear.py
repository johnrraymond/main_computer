"""Regression for affine pattern bindings in generator context managers."""
import re

from tools.python3_to_bend2.service_objects import Compiler


SOURCE = '''from contextlib import contextmanager
@contextmanager
def manager():
    try:
        yield 1
    finally:
        pass

def main():
    with manager():
        raise StopIteration('body')
'''


def test_contextmanager_error_pattern_uses_once():
    code = Compiler(SOURCE, 'fixture.py').compile(service_entry=True)
    # The two operations must still happen, but never directly on the
    # affine binding produced by matching SFError. The helper's explicit
    # +err parameter is duplicable, as in other service continuations.
    for command in ('put:__so_cm_error', 'erris:StopIteration'):
        helpers = re.findall(r'^def (\S+)\([^\n]*\+err: String[^\n]*\) -> IO\(ServiceFlow\):\n((?: +[^\n]*\n)+)', code, re.M)
        names = [name for name, body in helpers if f'Service.raw("{command}"' in body]
        assert names, command
        assert any(re.search(r'case SFError\{err\}:\n\s+' + re.escape(name) + r'\(frame,err\)', code) for name in names), command
    lines = code.splitlines()
    for i, line in enumerate(lines):
        if line.strip() != 'case SFError{err}:':
            continue
        indent = len(line) - len(line.lstrip())
        end = i + 1
        while end < len(lines) and lines[end].strip() and len(lines[end]) - len(lines[end].lstrip()) > indent:
            end += 1
        assert len(re.findall(r'\berr\b', '\n'.join(lines[i+1:end]))) <= 1
