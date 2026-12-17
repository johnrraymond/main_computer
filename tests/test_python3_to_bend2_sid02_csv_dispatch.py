"""CSV immediate materialization must precede generic generator consumers."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError

PREFIX = '''import csv
from csv import reader as read_rows

def values():
    yield 1
    yield 2

def materialize():
    return list(values())
'''

@pytest.mark.parametrize('expression', [
    'list(csv.reader(lines))', 'list(read_rows(lines))',
    'list(csv.reader(lines.splitlines()))',
])
def test_csv_adapter_with_generator_runtime(expression):
    compiler = Compiler(PREFIX + '\ndef parse(lines):\n    return '+expression+'\n', 'csv_fixture.py')
    code = compiler.compile(cases=[])
    assert compiler.generator_runtime
    assert 'common_csv' in code
    assert 'SOGenerator.materialize' in code

@pytest.mark.parametrize('expression', [
    'csv.reader(lines)', 'list(csv.reader(lines, delimiter=";"))',
    'list(csv.reader(*lines))', 'list(csv.reader())',
])
def test_unsupported_csv_with_generator_runtime(expression):
    with pytest.raises(TranslationError):
        Compiler(PREFIX + '\ndef parse(lines):\n    return '+expression+'\n', 'csv_fixture.py').compile(cases=[])
