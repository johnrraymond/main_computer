from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import pytest

from tools.python3_to_bend2 import translate_project
from tools.python3_to_bend2.build import build
from tools.python3_to_bend2.deployment import (SEH_ENTRY, SEH_FILES, SEH_GENERATED,
    SEH_DOCKERFILE, SEH_RECIPE, stage_seh, audit_namespace)
from tools.python3_to_bend2.project import ProjectLinker
from tools.python3_to_bend2.syntax import TranslationError

ROOT = Path(__file__).resolve().parents[1]

def put(root,rel,data):
    p=root/rel; p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)

@pytest.fixture
def repo(tmp_path):
    # Use the actual checked-in service recipe and source, not mocks of its syntax.
    for rel in (*SEH_FILES,SEH_DOCKERFILE,'main_computer/__init__.py','main_computer/slh/__init__.py'):
        put(tmp_path,rel,(ROOT/rel).read_bytes())
    return tmp_path


def test_stage_exact_namespace(repo):
    with stage_seh(repo) as (stage,manifest,check):
        assert set(manifest['namespace_sha256'])==set(SEH_FILES)|set(SEH_GENERATED)
        assert manifest['entry_module']=='main_computer.seh.relay'
        for rel in SEH_FILES:assert (stage/rel).read_bytes()==(repo/rel).read_bytes()
        for rel,data in SEH_GENERATED.items():assert (stage/rel).read_bytes()==data
        check()
    assert not stage.exists()


def test_recipe_changes_refused(repo):
    with (repo/SEH_DOCKERFILE).open('ab') as f:f.write(b'\nCOPY extra.py extra.py\n')
    with pytest.raises(TranslationError,match='recipe changed'):
        with stage_seh(repo):pass


def test_crlf_recipe_accepted(repo):
    p=repo/SEH_DOCKERFILE;p.write_bytes(p.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
    with stage_seh(repo) as (_,manifest,_):assert manifest['original_sha256'][SEH_DOCKERFILE]==hashlib.sha256(p.read_bytes()).hexdigest()


def test_changed_original_refused(repo):
    with pytest.raises(TranslationError,match='deployment source changed'):
        with stage_seh(repo):
            (repo/SEH_ENTRY).write_text('')


def test_audit_nested_imports_and_full_service(repo):
    with stage_seh(repo) as (stage,_,_):
        audit=audit_namespace(stage,stage/SEH_ENTRY)
        assert set(audit['modules'])==set(SEH_FILES)|set(SEH_GENERATED)
        assert 'argparse' not in audit['unbound_modules']
        assert any(x['module']=='argparse' and x['status']=='PARTIAL_HOST_BACKEND_MEMBER_SUPPORT_UNVERIFIED' for x in audit['imports'])
        assert 'collections' not in audit['unbound_modules']
        assert 'queue' not in audit['unbound_modules']
        assert any(x['module']=='collections' and x['status']=='PARTIAL_HOST_BACKEND_MEMBER_SUPPORT_UNVERIFIED' for x in audit['imports'])
        assert 'websockets.sync.server' in audit['unbound_modules']
        assert any(x['module']=='websockets.sync.server' and x['scope']=='nested' for x in audit['imports'])
        assert any(x['module']=='main_computer.seh.stream_writer' and x['status']=='LOCAL_DECLARATION_REQUIRES_LINKING' for x in audit['imports'])
        assert any(x['module']=='threading' and x['status']=='PARTIAL_HOST_BACKEND_MEMBER_SUPPORT_UNVERIFIED' for x in audit['imports'])
        assert audit['whole_program_semantics']=='NOT_ESTABLISHED'


def test_build_selects_namespace_and_keeps_all_blockers(repo):
    with patch('tools.python3_to_bend2.build.compile_native') as native:
        result=build(repo/SEH_ENTRY,repo/'reports',project_root=repo)
    assert result['status']=='FAILED'
    assert result['deployment']['service']=='seh'
    assert result['linker_error']['source']=='deployment:'+SEH_ENTRY
    assert 'unbound local or foreign module http' in result['error']
    assert any(x['module']=='argparse' and x['status']=='PARTIAL_HOST_BACKEND_MEMBER_SUPPORT_UNVERIFIED' for x in result['dependency_audit']['imports'])
    assert 'websockets.sync.server' in result['dependency_audit']['unbound_modules']
    assert not result['production_promotion']
    native.assert_not_called()
    assert not (repo/'reports'/'program.bin').exists()


def test_repo_mode_not_silently_replaced(repo):
    result=build(repo/SEH_ENTRY,repo/'reports',project_root=repo,deployment='repository')
    assert 'package initialization' in result['error']
    assert 'deployment' not in result


def test_explicit_service_wrong_entry(repo):
    result=build(repo/'main_computer/seh/__init__.py',repo/'reports',project_root=repo,deployment='seh')
    assert 'requires entry' in result['error']


def test_script_main_and_integer_constant(tmp_path):
    put(tmp_path,'entry.py',b'N=1024*1024\ndef main()->int:\n    return N\nif __name__ == "__main__":\n    main()\n')
    linked=ProjectLinker(tmp_path,'entry.py').flatten()
    assert '1048576' in linked and '__name__' not in linked
    from tools.python3_to_bend2 import translate
    assert translate_project('entry.py',tmp_path)==translate('def main()->int:\n    return 1048576\n')


def test_imported_main_guard_not_run(tmp_path):
    put(tmp_path,'dep.py',b'def main()->int: return 7\nif __name__ == "__main__":\n    main()\n')
    put(tmp_path,'entry.py',b'import dep\ndef main()->int: return dep.main()\n')
    assert '__name__' not in ProjectLinker(tmp_path,'entry.py').flatten()


@pytest.mark.parametrize('guard',[
    'if __name__ == "__main__":\n    main(7)',
    'if __name__ == "__main__":\n    main()\nelse:\n    print("import")',
    'if __name__ == "__main__":\n    main()\nN=3',
    '__name__="something"\nif __name__ == "__main__":\n    main()',
])
def test_noncanonical_guards_refused(tmp_path,guard):
    put(tmp_path,'entry.py',('def main()->int: return 7\n'+guard+'\n').encode())
    with pytest.raises(TranslationError):ProjectLinker(tmp_path,'entry.py').flatten()
