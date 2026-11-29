"""Regression checks for the executable project/heap/IO path.

These test translation and artifact handling, not native Bend correctness.
"""
import base64
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
from unittest.mock import patch
import unittest

from tools.python3_to_bend2 import translate, translate_project, TranslationError
from tools.python3_to_bend2.project import ProjectLinker
from tools.python3_to_bend2.build import build, unpack_native
from tools.python3_to_bend2.native_execution import Preflight
from tools.python3_to_bend2.unified import lift_io

FILE_JSON='''import json
def read(path:str)->str:
    with open(path) as stream:
        text=stream.read()
    return text
def main()->str:
    raw=read("sample.txt")
    first=json.loads(raw)
    second=json.loads(raw)
    return json.dumps(second, sort_keys=True)
'''
ENV_LOOP='''import os
def read_count()->int:
    return len(os.environ)
def main()->int:
    total=0
    for i in range(3):
        if i>0:
            total += read_count()
    return total
'''

class UnifiedTests(unittest.TestCase):
    def test_file_json_composition(self):
        code=translate(FILE_JSON,show_return=True)
        self.assertIn('File.open(text, "r")',code)
        self.assertIn('File.close(handle)',code)
        self.assertIn('def py3_read(+heap: PyHeap, +path: PyValue) -> IO(PyHeap & PyValue):',code)
        self.assertEqual(len(re.findall(r'<- PyHost.decode\(',code)),2)
        self.assertIn('<- PyHost.render(',code)
        self.assertIn('PyHost.require(PyJSON.decode(h, text))',code)
        self.assertIn('IO.die(PyHeap & PyValue, 1, message)',code)
        self.assertIn('result : PyHeap & PyValue <- py3_main(PyHeap.empty())',code)
        self.assertNotIn('Process.run(',code)
        self.assertEqual(code,translate(FILE_JSON,show_return=True))

    def test_branch_loop_continuations(self):
        code=translate(ENV_LOOP,show_return=True)
        self.assertIn('PyHost.environment_size(',code)
        self.assertRegex(code,r'def py5_\w+\([^\n]*\) -> IO\(PyHeap & PyValue\):')
        self.assertIn('IO.pure(PyHeap & PyValue,',code)
        self.assertIn('<- py3_read_count(',code)
        self.assertNotIn('Process.run(',code)

    def test_multiple_json_decodes_without_host_import(self):
        code=translate('import json\ndef main()->str:\n    a=json.loads("1")\n    b=json.loads("2")\n    return json.dumps(b)\n')
        self.assertEqual(len(re.findall(r'<- PyHost.decode\(',code)),2)
        self.assertIn('PyHost.require_value',code)

    def test_refusal_of_unsupported_host_semantics(self):
        for source in (
            FILE_JSON.replace('text=stream.read()', 'text=stream.read(5)'),
            FILE_JSON.replace('return text','return stream'),
            FILE_JSON.replace('raw=read("sample.txt")','raw=read("sample.txt")\n    print(raw)'),
            FILE_JSON.replace('first=json.loads(raw)','first=json.loads(raw, parse_int=str)'),
            FILE_JSON.replace('first=json.loads(raw)','try:\n        first=json.loads(raw)\n    except ValueError:\n        pass'),
            FILE_JSON.replace('import json','import json\nimport re as json'),
            FILE_JSON.replace('return json.dumps(second, sort_keys=True)','return json.dumps([second])'),
            FILE_JSON.replace('def read(path:str)->str:', 'def read(path:str, json:str)->str:'),
            ENV_LOOP.replace('return len(os.environ)','return len(os.environ)\n    os.environ["X"]="Y"'),
        ):
            with self.subTest(source=source), self.assertRaises(TranslationError):translate(source)

    def test_lifting_refuses_non_continuation_effect(self):
        code='''import Base\ndef py3_main(+heap: PyHeap) -> PyHeap & PyValue:\n  +h : PyHeap = PyHost.environment_size(heap)\n  (h, VNone{})\ndef main() -> IO(Unit):\n  PyHeap.finish_io(py3_main(PyHeap.empty()), False{})\n'''
        with self.assertRaises(ValueError):lift_io(code)

class ProjectTests(unittest.TestCase):
    def make_project(self,root):
        (root/'lib').mkdir();(root/'lib'/'__init__.py').write_text('"""inert"""\n')
        (root/'lib'/'cells.py').write_text('''import os
LIMIT=2
class Counter:
    value:int
    def __init__(self)->None:
        self.value=0
    def update(self)->None:
        self.value += len(os.environ)*LIMIT
''')
        (root/'entry.py').write_text('''from lib.cells import Counter
def main()->int:
    c=Counter()
    alias=c
    alias.update()
    return c.value
''')

    def test_link_class_and_host_io(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.make_project(root)
            linker=ProjectLinker(root,'entry.py');source=linker.flatten()
            self.assertIn('class pyproj_',source);self.assertIn('* 2',source)
            self.assertIn('import os as pyproj_host_os',source)
            self.assertEqual(len(linker.fingerprints()),3)
            code=translate_project('entry.py',root,show_return=True)
            self.assertIn('PyHost.environment_size(',code)
            self.assertIn('PyHeap.set_field(',code)
            self.assertIn('-> IO(PyHeap & PyValue):',code)
            linker.check_unchanged();(root/'lib'/'cells.py').write_text('')
            with self.assertRaises(TranslationError):linker.check_unchanged()

    def test_refuse_initializer_and_unbound_external(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.make_project(root)
            (root/'lib'/'__init__.py').write_text('print("side effect")')
            with self.assertRaisesRegex(TranslationError,'package initialization'):ProjectLinker(root,'entry.py').flatten()
            (root/'lib'/'__init__.py').write_text('')
            (root/'lib'/'cells.py').write_text('import missing_external')
            with self.assertRaisesRegex(TranslationError,'unbound local or foreign'):ProjectLinker(root,'entry.py').flatten()

    def test_distinct_module_symbols(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'a.py').write_text('N=4\ndef add(x:int)->int: return x+N\n')
            (root/'b.py').write_text('N=5\ndef add(x:int)->int: return x+N\n')
            (root/'entry.py').write_text('import a\nfrom b import add\ndef main()->int: return a.add(add(1))\n')
            code=translate_project('entry.py',root,show_return=True)
            self.assertIn('py3_pyproj_m61_add(',code);self.assertIn('py3_pyproj_m62_add(',code)

class NativeBuildTests(unittest.TestCase):
    def test_missing_compiler_does_not_create_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'entry.py';p.write_text('def main()->int: return 7\n')
            with patch('tools.python3_to_bend2.build.native.preflight',return_value=Preflight(False,'missing')):
                result=build(p,root/'report')
            self.assertEqual(result['status'],'NATIVE_UNAVAILABLE');self.assertFalse((root/'report'/'program.bin').exists())
            self.assertTrue((root/'report'/'program.bend').is_file())

    def test_artifact_binding_not_proof_claim(self):
        # Stub only tests integrity and output plumbing, not the compiler.
        binary=b'\x7fELFfixture';h=hashlib.sha256(binary).hexdigest()
        response=subprocess.CompletedProcess([],0,f'BUILD_COMPILER_SHA256={"1"*64}\nBUILD_BINARY_SHA256={h}\nBUILD_BINARY_BASE64={base64.b64encode(binary).decode()}\n','')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'entry.py';p.write_text('def main()->int: return 7\n')
            with patch('tools.python3_to_bend2.build.native.preflight',return_value=Preflight(True,'bend 2.0.40')), patch('tools.python3_to_bend2.build.compile_native',return_value=response):
                result=build(p,root/'report')
            self.assertEqual(result['status'],'NATIVE_BUILT');self.assertEqual(result['semantic_preservation'],'NOT_PROVED')
            self.assertEqual(result['native_execution'],'NOT_RUN');self.assertEqual((root/'report'/'program.bin').read_bytes(),binary)
            bad=subprocess.CompletedProcess([],0,response.stdout.replace(h,'0'*64),'')
            with self.assertRaises(TranslationError):unpack_native(bad)

if __name__=='__main__':unittest.main()
