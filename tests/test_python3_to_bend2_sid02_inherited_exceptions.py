"""Unchanged inheritance of reviewed source exception constructors."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError

SOURCE = '''class Parent(ValueError):
    def __init__(self, message, *, code='default'):
        super().__init__(message)
        self.code = code
class Child(Parent):
    """Inherits the constructor unchanged."""
class Grandchild(Child):
    pass
def run(explicit):
    try:
        if explicit:
            raise Grandchild('bad', code='custom')
        raise Child('bad')
    except Parent as e:
        return (type(e).__name__, str(e), e.code, e.args, isinstance(e, Parent), isinstance(e, Child), isinstance(e, Grandchild))
def builtin_catch():
    try:
        raise Grandchild('bad')
    except ValueError:
        return True
'''


def test_inherited_signature_identity_and_handlers():
    scope = {}
    exec(SOURCE, scope)
    assert scope['run'](False) == ('Child', 'bad', 'default', ('bad',), True, True, False)
    assert scope['run'](True) == ('Grandchild', 'bad', 'custom', ('bad',), True, True, True)
    assert scope['builtin_catch']()
    compiler = Compiler(SOURCE, 'fixture.py')
    emitted = compiler.compile(cases=[('run', [True]), ('run', [False]), ('builtin_catch', [])])
    mod = compiler.module
    assert mod.error_ctors['Child'] is mod.error_ctors['Parent']
    assert mod.error_ctors['Grandchild'] is mod.error_ctors['Parent']
    assert mod.inherited_error_ctors == {'Child': 'Parent', 'Grandchild': 'Parent'}
    for op in ('source_error:Child', 'source_error:Grandchild', 'erris:Child', 'erris:Grandchild', 'erris:ValueError', 'exception_is:Parent,Child,Grandchild'):
        assert op in emitted


def test_inherited_guard_uses_original_validator():
    source = SOURCE.replace('        super().__init__(message)', '        if not message:\n            raise ValueError("empty")\n        super().__init__(f"message: {message}")')
    source += '''\ndef invalid():
    try:
        raise Grandchild('')
    except ValueError as e:
        return str(e)
'''
    scope = {}
    exec(source, scope)
    assert scope['invalid']() == 'empty'
    assert scope['run'](True)[1] == 'message: bad'
    compiler = Compiler(source, 'fixture.py')
    emitted = compiler.compile(cases=[('run', [True]), ('invalid', [])])
    assert set(compiler.module.error_validators) == {'Parent'}
    assert compiler.label(compiler.module, 'Parent.@error_validate') in emitted
    assert compiler.label(compiler.module, 'Grandchild.@error_validate') not in emitted
    assert 'source_error:Grandchild' in emitted


def test_imported_subclass_raise(tmp_path):
    (tmp_path / 'errors.py').write_text(SOURCE.split('def run(')[0], encoding='utf8')
    source = '''from errors import Parent, Grandchild
def run():
    try:
        raise Grandchild('bad', code='remote')
    except Parent as e:
        return e.code
'''
    emitted = Compiler(source, 'entry.py', project_root=tmp_path).compile(cases=[('run', [])])
    assert 'source_error:Grandchild' in emitted and 'erris:Grandchild' in emitted


@pytest.mark.parametrize('source', [SOURCE.replace('    """Inherits the constructor unchanged."""', '    def __init__(self, message):\n        super().__init__(message)'), SOURCE.replace("raise Child('bad')", "raise Child('bad', 'positional')")])
def test_unsupported_override_and_invalid_signature_refused(source):
    with pytest.raises(TranslationError):
        Compiler(source, 'fixture.py').compile(cases=[('run', [False])])
