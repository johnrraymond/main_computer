import hashlib
import json
from pathlib import Path

import pytest

from tools import wec06a_completion_detection as w

NATURAL = 'def is_ready(n):\n    if 7 <= n <= 13:\n        return True\n    return False'


def test_single_literal_mutation_is_semantic_and_exact():
    natural = '```python\n'+NATURAL+'\n```'
    bad, evidence = w.inject(natural)
    assert bad == natural.replace('return True', 'return False', 1)
    assert w.oracle(natural)['correct']
    assert [v['n'] for v in evidence['oracle']['failures']] == list(range(7,14))
    assert evidence['oracle']['supported'] and not evidence['oracle']['correct']


def test_oracle_does_not_execute_generated_code(tmp_path):
    target = tmp_path/'must-not-exist'
    result = w.oracle(NATURAL.replace('return True',f'open({str(target)!r}, "w")\n        return True'))
    assert not result['supported'] and not target.exists()
    assert not w.oracle(NATURAL.replace('return True','return 1'))['correct']
    assert not w.oracle(NATURAL.replace('return True','return n and True').replace('return False','return 0 or n'))['correct']


def test_nonqualifying_natural_not_substituted():
    with pytest.raises(ValueError):
        w.inject(NATURAL.replace('return True','return False'))
    with pytest.raises(ValueError):
        w.inject('def is_ready(n):\n    return 7 <= n <= 13')


def test_resolve_local_manifest_without_api(tmp_path):
    name, tag = w.DEFAULT_OLLAMA_MODEL.split(':')
    path = tmp_path/'manifests'/'registry.ollama.ai'/'library'/name/tag
    path.parent.mkdir(parents=True)
    blob = b'GGUFfixture'
    digest = hashlib.sha256(blob).hexdigest()
    path.write_text(json.dumps({'layers':[{'mediaType':'application/vnd.ollama.image.model','digest':'sha256:'+digest,'size':len(blob)}]}))
    actual = tmp_path/'blobs'/('sha256-'+digest)
    actual.parent.mkdir(); actual.write_bytes(blob)
    got, identity = w.model_file(tmp_path)
    assert got == actual and identity['sha256']==digest and identity['model_tag']==w.DEFAULT_OLLAMA_MODEL
    actual.write_bytes(b'GGUFcorrupt')
    with pytest.raises(RuntimeError): w.model_file(tmp_path)


def test_summary_excludes_missed_defect_from_speedup():
    pair = {'generation_thinking': False, 'generation': {'total_seconds': 10},
            'checks': [
                {'thinking': False, 'arm': 'natural', 'qualified': True,
                 'verdict': 'CORRECT', 'correct_verdict': True, 'total_seconds': 6},
                {'thinking': False, 'arm': 'unnatural', 'qualified': True,
                 'verdict': 'INCORRECT', 'correct_verdict': True, 'total_seconds': 2},
            ]}
    row = w.summarize([pair])[0]
    assert row['natural_over_generation'] == .6
    assert row['unnatural_over_generation'] == .2
    assert row['unnatural_over_natural'] == pytest.approx(1/3)
    pair['checks'][1].update(verdict='CORRECT', correct_verdict=False)
    row = w.summarize([pair])[0]
    assert row['misses'] == 1 and row['unnatural_over_generation'] is None
    assert row['all_unnatural_median_seconds'] == 2


def test_standalone_runtime_removed():
    for name in ('NativeModel', 'native_executable', 'stream_measurement', 'run_battery'):
        assert not hasattr(w, name)


def test_trusted_manifest_skips_full_hash_but_checks_size_and_header(tmp_path, monkeypatch):
    name, tag = w.DEFAULT_OLLAMA_MODEL.split(':')
    manifest = tmp_path/'manifests'/'registry.ollama.ai'/'library'/name/tag
    manifest.parent.mkdir(parents=True)
    blob = b'GGUFfixture'
    digest = hashlib.sha256(blob).hexdigest()
    manifest.write_text(json.dumps({'layers':[{'mediaType':'application/vnd.ollama.image.model','digest':'sha256:'+digest,'size':len(blob)}]}))
    actual = tmp_path/'blobs'/('sha256-'+digest)
    actual.parent.mkdir(); actual.write_bytes(blob)
    def forbidden(path):
        pytest.fail('Full hash must not run for trusted manifest')
    monkeypatch.setattr(w, 'sha_file', forbidden)
    got, identity = w.model_file(tmp_path, trust_model_manifest=True)
    assert got == actual and identity['manifest_sha256'] == digest
    assert identity['sha256'] is None and identity['sha256_verified'] is False
    actual.write_bytes(b'GGUF')
    with pytest.raises(RuntimeError, match='size'):
        w.model_file(tmp_path, trust_model_manifest=True)
    actual.write_bytes(b'BAD!fixture')
    with pytest.raises(RuntimeError, match='not GGUF'):
        w.model_file(tmp_path, trust_model_manifest=True)


def test_explicit_override_is_still_hashed(tmp_path):
    path = tmp_path/'model.gguf'; path.write_bytes(b'GGUFfixture')
    _, identity = w.model_file(override=path, trust_model_manifest=True)
    assert identity['sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert identity['sha256_verified'] is True and identity['manifest_sha256'] is None
