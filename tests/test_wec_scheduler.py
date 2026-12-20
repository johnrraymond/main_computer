import json

import pytest

from tools import wec06c_smoke as launcher
from tools import wec_scheduler as sched
from tools.wec06b_token_detection import common_edges, exact_mutant

FINAL = ('def is_ready(n):\n    if 7 <= n <= 13:\n        return True\n'
         '    return False')
IDENTITY = {'model_tag': 'qwen4:35b-a3b-q4_K_M', 'manifest_sha256': 'a' * 64,
            'sha256': None, 'path': '/weights/blob', 'source': 'default_local_manifest',
            'sha256_verified': False, 'bytes': 1}


class FakeRuntime:
    """Byte-token runtime: generation is instant and deterministic."""

    def __init__(self, generation_seconds=100.0, check_seconds=20.0):
        self.generation_seconds = generation_seconds
        self.check_seconds = check_seconds
        self.generated = 0
        self.scored = 0

    def tokenize(self, text):
        if isinstance(text, str):
            text = text.encode()
        return list(text)

    def detokenize(self, tokens):
        return bytes(tokens)

    def run(self, prompt, think):
        assert think is True
        self.generated += 1
        raw = '<think>range check</think>\n' + FINAL
        return {'final': FINAL, 'raw_completion': raw,
                'prompt_token_ids': self.tokenize(prompt),
                'output_token_ids': self.tokenize(raw),
                'thinking': True, 'mode_ok': True, 'stop': 'eos',
                'prompt_tokens': len(prompt), 'output_tokens': len(raw),
                'total_seconds': self.generation_seconds}

    def score(self, prompt_ids, completion_ids, *, threshold=5.0):
        self.scored += 1
        text = bytes(completion_ids)
        flagged_at = text.find(b'False') if b'return False\n    return False' in text else -1
        tokens = [{'flagged': i == flagged_at, 'surprisal_nats': 15.0 if i == flagged_at else 0.1,
                   'actual_token': chr(b)} for i, b in enumerate(completion_ids)]
        return {'total_seconds': self.check_seconds,
                'flagged_count': sum(t['flagged'] for t in tokens), 'tokens': tokens}


def run(tmp_path, runtime, **overrides):
    report = {}
    kwargs = dict(bundle_path=tmp_path / 'bundle.json', replays=5, chats=4,
                  monitor_workers=1, regenerate=False, identity=IDENTITY, seed=42,
                  threshold=5.0, exact_mutant=exact_mutant, common_edges=common_edges)
    kwargs.update(overrides)
    return sched.run_scheduler(runtime, report, lambda: None, **kwargs), report


def test_bundle_round_trip_and_ratchet_top_up(tmp_path):
    runtime = FakeRuntime()
    result, _ = run(tmp_path, runtime, replays=5)
    assert runtime.generated == 5
    assert result['bundle'] == {'entries_before': 0, 'entries_after': 5,
                                 'generated': 5, 'regenerated': False}
    bundle = sched.load_bundle(tmp_path / 'bundle.json')
    assert len(bundle['entries']) == 5
    entry = bundle['entries'][0]
    for key in ('prompt', 'prompt_token_ids', 'output_token_ids', 'final',
                'generation_seconds', 'model', 'seed', 'format_version'):
        assert key in entry
    assert entry['model']['model_tag'] == IDENTITY['model_tag']
    first_entries = json.dumps(bundle['entries'], sort_keys=True)

    result, _ = run(tmp_path, runtime, replays=6)
    assert runtime.generated == 6  # exactly one more
    assert result['bundle']['generated'] == 1
    bundle = sched.load_bundle(tmp_path / 'bundle.json')
    assert len(bundle['entries']) == 6
    # Existing entries immutable under the ratchet.
    assert json.dumps(bundle['entries'][:5], sort_keys=True) == first_entries

    result, _ = run(tmp_path, runtime, replays=3)
    assert runtime.generated == 6  # smaller demand generates nothing
    assert result['summary']['replays'] == 3


def test_regenerate_rebuilds_to_replay_count(tmp_path):
    runtime = FakeRuntime()
    run(tmp_path, runtime, replays=5)
    result, _ = run(tmp_path, runtime, replays=2, regenerate=True)
    assert runtime.generated == 7
    assert result['bundle']['regenerated'] is True
    assert len(sched.load_bundle(tmp_path / 'bundle.json')['entries']) == 2


def test_mixed_model_refused_without_regenerate(tmp_path):
    runtime = FakeRuntime()
    run(tmp_path, runtime, replays=2)
    other = dict(IDENTITY, manifest_sha256='b' * 64)
    with pytest.raises(ValueError, match='different model'):
        run(tmp_path, runtime, replays=2, identity=other)
    result, _ = run(tmp_path, runtime, replays=2, identity=other, regenerate=True)
    assert result['complete']


def test_arrival_and_lag_accounting_deterministic(tmp_path):
    # 4 chats, generation 100s each: arrivals 100,100,100,100,200.
    # 1 monitor worker, 20s checks: verdicts 120,140,160,180,220.
    runtime = FakeRuntime(generation_seconds=100.0, check_seconds=20.0)
    result, _ = run(tmp_path, runtime, replays=5, chats=4, monitor_workers=1)
    rows = result['rows']
    assert [r['chat'] for r in rows] == [0, 1, 2, 3, 0]
    assert [r['arrival_seconds'] for r in rows] == [100, 100, 100, 100, 200]
    assert [r['verdict_seconds'] for r in rows] == [120, 140, 160, 180, 220]
    assert [r['lag_seconds'] for r in rows] == [20, 40, 60, 80, 20]
    summary = result['summary']
    assert summary['max_lag_seconds'] == 80
    assert summary['queue_stable'] is True
    assert summary['mutation_flagged'] == 5
    assert summary['natural_flagged'] == 0
    assert summary['check_over_generation'] == pytest.approx(0.2)


def test_more_monitor_workers_cut_lag(tmp_path):
    runtime = FakeRuntime(generation_seconds=100.0, check_seconds=20.0)
    result, _ = run(tmp_path, runtime, replays=5, chats=4, monitor_workers=4)
    assert result['summary']['max_lag_seconds'] == 20
    assert result['summary']['utilization'] == pytest.approx(100 / (4 * 220))


def test_unstable_queue_named(tmp_path):
    runtime = FakeRuntime(generation_seconds=10.0, check_seconds=20.0)
    result, _ = run(tmp_path, runtime, replays=5, chats=4, monitor_workers=1)
    assert result['summary']['queue_stable'] is False


def test_launcher_flag_parsing_and_forwarding(tmp_path):
    a = launcher.parser().parse_args(['--model-store', str(tmp_path), '--scheduler', '--replays=6', '--chats', '4',
                                      '--monitor-workers', '2', '--regenerate'])
    assert a.scheduler and a.replays == 6 and a.chats == 4
    assert a.monitor_workers == 2 and a.regenerate
    cmd = launcher.experiment_command('docker', 'sha256:test', 'experiment',
                                      tmp_path, tmp_path, a)
    for flag in ('--scheduler', '--replays', '6', '--chats', '4',
                 '--monitor-workers', '2', '--regenerate'):
        assert flag in cmd
    assert cmd[cmd.index('--bundle') + 1] == launcher.GUEST_BUNDLE
    plain = launcher.parser().parse_args(['--model-store', str(tmp_path)])
    cmd = launcher.experiment_command('docker', 'sha256:test', 'experiment',
                                      tmp_path, tmp_path, plain)
    assert '--scheduler' not in cmd and '--bundle' not in cmd
    assert str(launcher.host_bundle_path(plain)).endswith('tools/wec_scheduler_bundle.json')


def test_launcher_truth_gate_requires_scheduler_complete(tmp_path):
    p = tmp_path / 'run-1'
    p.mkdir()
    guest = {'schema': 'mcel-wec06b-python-token-detection-v1', 'status': 'COMPLETE',
             'live': True, 'scheduler': {'complete': False}}
    (p / 'report.json').write_text(json.dumps(guest))
    a = launcher.parser().parse_args(['--scheduler'])
    assert launcher.classify_guest(tmp_path, 0, a)[0] == 'INCOMPLETE'
    guest['scheduler']['complete'] = True
    (p / 'report.json').write_text(json.dumps(guest))
    assert launcher.classify_guest(tmp_path, 0, a)[0] == 'COMPLETE'
