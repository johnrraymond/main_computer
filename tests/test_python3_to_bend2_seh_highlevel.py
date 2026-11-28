"""Host acceptance for the application-owned SEH proof specification."""
import ast
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from tools.python3_to_bend2.proof_gate import bundle_content, main, digest
from tools.python3_to_bend2.proof_seh_highlevel import SPEC, REQUIRED_LAWS, link, inventory, extract_relay_policy
from tools.python3_to_bend2.proof_stateful import SOURCE_FILES, SOURCE_SHA
from tools.python3_to_bend2.proof_system import ProofError
from tools.python3_to_bend2.native_execution import Preflight

ROOT = Path(__file__).resolve().parents[1]


def test_source_linked_policy_and_mutations():
    work, provenance = inventory(ROOT)
    assert provenance['scope'] == 'SOURCE_LINKED_BOOLEAN_POLICY_ONLY'
    assert provenance['specification_sha256'] == digest((ROOT / SPEC).read_bytes())
    assert provenance['law_inventory'] == list(REQUIRED_LAWS)
    assert provenance['deployed_binary_correspondence'] == 'NOT_ESTABLISHED'
    assert provenance['python_source_sha256'] == dict(zip(SOURCE_FILES, SOURCE_SHA))
    assert len(provenance['relay_decisions']) == 8
    for name, source, expected in work:
        book, samples, laws, files = bundle_content(source)
        assert len(book.functions) == 12 and len(samples) == 100
        assert len(laws) == 21
        assert all(row['nonvacuity_observed'] for row in laws)
        assert any(row['counterexamples'] for row in laws) == (expected == 'false')
        assert files['PROOF.bend'].count('\nlaw ') == 21
        assert files['execution.bend'].startswith(files['PROOF.bend'])
        assert '@unsafe' not in files['PROOF.bend']
        assert 'foreign' not in files['PROOF.bend']
        assert files['PROOF.bend'].count('import ') == 1


@pytest.mark.parametrize('old,new', [
    ("result.get('type') != 'seh.auth.proof' or not verify_object(", "result.get('type') != 'seh.auth.proof' and not verify_object("),
    ('self._lab_clients.get((lab_id, sid)) if lab_id else self._clients.get(sid)', 'self._clients.get(sid)'),
    ('return self._slh is not None', 'return True'),
])
def test_extraction_refuses_changed_policy(old, new):
    source = (ROOT / SOURCE_FILES[0]).read_text(encoding='utf-8')
    assert old in source
    with pytest.raises(ProofError):
        extract_relay_policy(source.replace(old, new, 1))


def fixture_root(tmp_path):
    for relative in [*SOURCE_FILES, SPEC]:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / relative).read_bytes())
    return tmp_path


def test_spec_cannot_replace_implementation(tmp_path):
    root = fixture_root(tmp_path)
    path = root / SPEC
    path.write_text(path.read_text() + '\n\ndef auth_refusal(a: bool, b: bool) -> bool:\n    return False\n')
    with pytest.raises(ProofError, match='only the proof API import and theorem declarations'):
        link(root)


def test_missing_law_refused(tmp_path):
    root = fixture_root(tmp_path)
    path = root / SPEC
    path.write_text(path.read_text().replace('def wrong_proof_type_refused(', 'def another_law('))
    with pytest.raises(ProofError, match='inventory incomplete'):
        link(root)


def test_relay_runtime_and_deployment_do_not_import_proof():
    for name in (*SOURCE_FILES, 'main_computer/seh/__init__.py'):
        text = (ROOT / name).read_text(encoding='utf-8')
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                assert 'proof_system' not in ast.unparse(n)
                assert 'seh.proof' not in ast.unparse(n)
    assert 'proof.py' not in (ROOT / 'deploy/seh/Dockerfile').read_text(encoding='utf-8')


@pytest.mark.parametrize('direct', [False, True])
def test_cli_requires_kernel_and_rejects_mutations(tmp_path, monkeypatch, direct):
    root = fixture_root(tmp_path)
    monkeypatch.chdir(root)
    args = ['check', '--source', str(SPEC)] if direct else ['seh']
    with patch('tools.python3_to_bend2.proof_gate.native.preflight', return_value=Preflight(False, 'NO_BEND')):
        assert main(args) == 2
    report = json.loads(next(root.rglob('report.json')).read_text())
    assert report['seh_high_level_proof_gate'] == 'NOT_VERIFIED'
    assert report['seh_high_level_verified_laws'] == 0
    assert report['seh_high_level_source_integrity'] == 'PASS'
    assert len(report['cases']) == 4


def test_gate_positive_and_negative_controls(tmp_path, monkeypatch):
    root = fixture_root(tmp_path)
    monkeypatch.chdir(root)
    source, _ = link(root)
    _, samples, _, _ = bundle_content(source)
    expected_output = '\n'.join(str(row[2]) for row in samples) + '\n'
    good = subprocess.CompletedProcess([], 0, 'ALL PROOFS CHECK\n', '')
    bad = subprocess.CompletedProcess([], 1, '', 'SOME PROOFS FAIL\nExpected: False; Observed: True')
    executed = subprocess.CompletedProcess([], 0, expected_output, '')
    # Simulates checker responses solely to exercise gate policy. This test
    # is not evidence of native proof checking.
    with patch('tools.python3_to_bend2.proof_gate.native.preflight', return_value=Preflight(True, 'bend 2.0.40')), \
         patch('tools.python3_to_bend2.proof_gate._run_verdict', side_effect=[good, bad, bad, bad]), \
         patch('tools.python3_to_bend2.proof_gate._run_native', return_value=(executed, 'a'*64)):
        assert main(['seh']) == 0
    report = json.loads(next(root.rglob('report.json')).read_text())
    assert report['seh_high_level_proof_gate'] == 'VERIFIED_SOURCE_GUARDS'
    assert report['seh_high_level_verified_laws'] == 21
    assert report['seh_high_level_negative_controls_verified'] == 3
    assert report['whole_service_proof'] == 'NOT_ESTABLISHED'
    assert all(v == 'UNVERIFIED' for v in report['seh_proof_obligations'].values())
