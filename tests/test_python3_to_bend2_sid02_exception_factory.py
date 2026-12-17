"""Raise reviewed exception values without bypassing constructor validation."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store
from test_python3_to_bend2_sid02_exception_records import SOURCE as RECORD_SOURCE

SOURCE = RECORD_SOURCE + '''
def factory(code): return Failure(code, 'message')
def run_factory(code):
    try: raise factory(code)
    except Failure as e: return e.code
def chained_factory():
    try: raise ValueError('original')
    except ValueError as reason:
        try: raise factory('next') from reason
        except Failure as e: return e.__cause__ is reason
def local_value(value):
    try: raise value
    except TypeError: return True
def reraised():
    try: raise ValueError('first')
    except ValueError as original:
        try: raise original from None
        except ValueError as e: return e is original
def stored():
    box = {'error': factory('stored')}
    try: raise box['error']
    except Failure as e: return e.code
'''

def test_factory_source():
    code = Compiler(SOURCE, 'fixture.py').compile(cases=[])
    for token in ('raise_exception_value', 'record_exception_init', 'erris:Failure', 'erris:TypeError'):
        assert token in code


def test_native_exception_factory_values(native_store):
    c = native_store
    def op(cmd,*args): return c(cmd, ','.join(args))
    def probe(cmd,*args): return c('probe', op(cmd,*args))
    text = lambda s: c('text',s)
    none = op('none')
    record = op('record_exception_slots:fixture.Failure', text('code'), text('denied'))
    assert probe('raise_exception_value', record).startswith('ERR:TypeError:')
    assert probe('record_exception_init', record, text('denied')) == 'OK:N;'
    cause = op('catch', op('error:ValueError', text('original')))
    raised = op('raise_exception_value', record, cause)
    assert probe('erris:Failure', raised) == 'OK:B1;'
    assert op('catch', raised) == record
    assert op('attr:__cause__', record) == cause
    assert probe('attr:code', record) == 'OK:S6:denied'
    assert op('catch', op('raise_exception_value', record, none)) == record
    assert probe('attr:__cause__', record) == 'OK:N;'
    assert probe('raise_exception_value', record, text('not an exception')).startswith('ERR:TypeError:')
    for value in (none, text('not an exception'), op('list'), op('object:fixture.Other')):
        assert probe('raise_exception_value', value).startswith('ERR:TypeError:')
    reraised = op('raise_exception_value', cause, none)
    assert probe('erris:ValueError', reraised) == 'OK:B1;'
    assert op('catch', reraised) == cause
    assert probe('attr:__cause__', cause) == 'OK:N;'
