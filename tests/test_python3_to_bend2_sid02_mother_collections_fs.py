"""Native directory removal and restricted builtin default factories."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store


def test_source_lowering():
    source='''from collections import defaultdict
from shutil import rmtree
from pathlib import Path
def run(p):
    d=defaultdict(int)
    d['a']+=1
    rmtree(Path(p),ignore_errors=True)
    return d['a'],d.get('b',0),len(d)
'''
    emitted=Compiler(source,'fixture.py').compile(cases=[('run',['unused'])])
    for marker in ('defaultdict_new','shutil_rmtree','itemset','index'):
        assert marker in emitted
    for source in ('from collections import defaultdict\ndef run(): return defaultdict(lambda: 3)\n', 'import shutil\ndef run(): return shutil.rmtree("unused",onerror=None)\n'):
        with pytest.raises(TranslationError):Compiler(source,'fixture.py').compile(cases=[('run',[])])


def test_defaultdict_and_directory_removal(native_store,tmp_path):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    d=op('defaultdict_new',c('text','int')); key=c('text','a'); missing=c('text','b')
    assert probe('get',d,missing)=='OK:N;'
    assert probe('len',d)=='OK:I0;'
    assert probe('index',d,key)=='OK:I0;'
    assert probe('len',d)=='OK:I1;'
    op('itemset',d,key,c('integer','7'))
    assert probe('index',d,key)=='OK:I7;'
    assert probe('type_name',d)=='OK:S11:defaultdict'
    assert probe('isinstance:dict',d)=='OK:B1;'
    from collections import defaultdict
    expected=repr(defaultdict(int,{'a':7}))
    assert probe('repr',d)==f'OK:S{len(expected)}:{expected}'
    copied=op('deepcopy_builtin',d)
    assert probe('type_name',copied)=='OK:S11:defaultdict'
    assert probe('index',copied,missing)=='OK:I0;'
    assert probe('len',d)=='OK:I1;'
    no=op('defaultdict_new',c('text','none'))
    assert probe('index',no,key).startswith('ERR:KeyError:')
    lists=op('defaultdict_new',c('text','list')); a=op('index',lists,key); b=op('index',lists,missing)
    assert probe('is',a,b)=='OK:B0;'
    op('append',a,c('integer','3')); assert c('probe',a)=='OK:L[I3;]'; assert c('probe',b)=='OK:L[]'
    assert probe('is',a,op('index',lists,key))=='OK:B1;'
    outside=tmp_path/'outside';outside.mkdir();(outside/'keep').write_text('safe')
    root=tmp_path/'tree';root.mkdir();(root/'nested').mkdir();(root/'nested'/'file').write_bytes(b'data');(root/'link').symlink_to(outside,target_is_directory=True)
    yes=op('truth',c('integer','1'));false=op('truth',c('integer','0'))
    assert probe('shutil_rmtree',c('text',str(root)),false)=='OK:N;'
    assert not root.exists() and (outside/'keep').read_text()=='safe'
    assert probe('shutil_rmtree',c('text',str(root)),false).startswith('ERR:FileNotFoundError:')
    assert probe('shutil_rmtree',c('text',str(root)),yes)=='OK:N;'
    link=tmp_path/'root-link';link.symlink_to(outside,target_is_directory=True)
    assert probe('shutil_rmtree',c('text',str(link)),false).startswith('ERR:OSError:')
    assert link.is_symlink() and (outside/'keep').exists()
    assert probe('shutil_rmtree',c('text',str(outside/'keep')),false).startswith('ERR:NotADirectoryError:')
    assert probe('shutil_rmtree',c('text',str(outside)+ '/.'),false).startswith('ERR:ValueError:')
    assert (outside/'keep').exists()
