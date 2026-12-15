"""One benign local Worker subprocess smoke; no Hub, paid work, or default changes."""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import sys
import time

MODEL = 'qwen4:35b-a3b-q4_K_M'
PROMPT = 'Compute (17 times 19) plus 5. Return only the decimal integer.'
EXPECTED = '328'
EXPECTED_OPTIONS = {'num_predict': 8192, 'num_ctx': 16384}
TIMEOUT = 1800


def log_object(log: str, label: str, field: str) -> dict:
    """Read one unambiguous object from the Worker's human-readable log."""
    matches = []
    for block in re.split(r'(?m)^\[[^\n]+\] ', log):
        if block.split('\n', 1)[0] != label:
            continue
        match = re.search(r'^  ' + re.escape(field) + r':\n((?:    [^\n]*\n)+)', block, re.M)
        if match:
            try:
                value = json.loads(match.group(1))
            except ValueError:
                continue
            if isinstance(value, dict):
                matches.append(value)
    return matches[0] if len(matches) == 1 else {}


def assess(frames: list[dict], log: str, returncode: int, run_id: str) -> dict:
    terminal = [f for f in frames if f.get('type') == 'result' and f.get('run_id') == run_id]
    success = [f for f in terminal if f.get('ok') is True]
    response = success[0].get('payload', {}).get('response', {}) if success else {}
    metadata = response.get('metadata') or {}
    options = log_object(log, 'worker live-session provider overrides applied', 'provider_options')
    config = log_object(log, 'worker live-session chat completion child starting', 'config')
    checks = {
        'worker_exit': returncode == 0,
        'terminal_result': bool(success) and len(success) == len(terminal) and all(f.get('payload') == success[0].get('payload') for f in success),
        'model_selected': response.get('model') == MODEL and response.get('provider') == 'ollama',
        'output_budget': options.get('num_predict') == EXPECTED_OPTIONS['num_predict'],
        'context_window': options.get('num_ctx') == EXPECTED_OPTIONS['num_ctx'],
        'provider_timeout_configured': config.get('ollama_timeout_s') == TIMEOUT,
        'normal_completion': metadata.get('done_reason') == 'stop',
        'answer_correct': str(response.get('content') or '').strip() == EXPECTED,
    }
    return {'status': 'PASS' if all(checks.values()) else 'FAIL', 'checks': checks,
            'effective_worker_options': options, 'configured_provider_timeout': config.get('ollama_timeout_s'),
            'actual_model': response.get('model'), 'actual_provider': response.get('provider'),
            'final_content': response.get('content'), 'expected_content': EXPECTED,
            'done_reason': metadata.get('done_reason'), 'eval_count': metadata.get('eval_count'),
            'prompt_eval_count': metadata.get('prompt_eval_count'), 'duration_ms': metadata.get('duration_ms'),
            'first_output_ms': metadata.get('first_output_ms'),
            'terminal_errors': [f.get('error') for f in terminal if f.get('ok') is not True]}


def self_test() -> None:
    log = ('[now] worker live-session chat completion child starting\n  config:\n'
           '    {"ollama_timeout_s": 1800}\n\n'
           '[now] worker live-session provider overrides applied\n  provider_options:\n'
           '    {"num_ctx": 16384, "num_predict": 8192}\n\n')
    frame = {'type': 'result', 'ok': True, 'run_id': 'control', 'payload': {'response': {
        'provider': 'ollama', 'model': MODEL, 'content': '328', 'metadata': {'done_reason': 'stop'}}}}
    assert assess([frame, frame], log, 0, 'control')['status'] == 'PASS'
    assert assess([frame], log.replace('8192', '1024'), 0, 'control')['status'] == 'FAIL'
    assert assess([frame], log, 1, 'control')['status'] == 'FAIL'
    assert assess([frame], log, 0, 'other')['status'] == 'FAIL'
    assert assess([], log, 0, 'control')['status'] == 'FAIL'
    print('5 offline assessment controls PASS')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    root = Path(__file__).resolve().parents[1]
    run_id = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = root / 'runtime' / 'reports' / 'agents' / 'LRA03C1E' / run_id
    out.mkdir(parents=True, exist_ok=False)
    workspace = out / 'workspace'
    workspace.mkdir()
    log_file = out / 'worker.log'
    # Use existing Worker defaults: no explicit num_ctx, num_predict or provider timeout.
    command = {'mode': 'worker_live_session_chat_completion', 'run_id': run_id,
               'source': PROMPT, 'messages': [{'role': 'user', 'content': PROMPT}],
               'config': {'workspace': str(workspace), 'provider': 'ollama', 'model': MODEL,
                          'ollama_base_url': 'http://127.0.0.1:11434'}, 'think': True}
    report = {'schema': 'lra03c1e-local-worker-smoke-v1', 'scope': 'local_worker_subprocess_only',
              'requested_model': MODEL, 'prompt': PROMPT, 'status': 'STARTED',
              'hub_tested': False, 'production_default_changed': False}
    report_file = out / 'report.json'
    def save():
        report_file.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    save()
    print(f'REPORT {report_file}', flush=True)
    print(f'{MODEL} | local Worker | START', flush=True)
    start = time.monotonic()
    try:
        process = subprocess.run([sys.executable, '-u', '-m', 'main_computer.chat_ai_subprocess',
                                  '--worker', '--log-file', str(log_file)],
                                 input=(json.dumps(command) + '\n').encode(), capture_output=True,
                                 cwd=root, timeout=TIMEOUT + 30, check=False)
        (out / 'stdout.jsonl').write_bytes(process.stdout)
        (out / 'stderr.log').write_bytes(process.stderr)
        frames = []
        for line in process.stdout.decode('utf-8', errors='replace').splitlines():
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict):
                frames.append(value)
        log = log_file.read_text(encoding='utf-8', errors='replace') if log_file.exists() else ''
        report.update(assess(frames, log, process.returncode, run_id))
        report['returncode'] = process.returncode
    except subprocess.TimeoutExpired as exc:
        (out / 'stdout.jsonl').write_bytes(exc.stdout or b'')
        (out / 'stderr.log').write_bytes(exc.stderr or b'')
        report.update(status='FAIL', error='Local Worker subprocess exceeded smoke deadline')
    except KeyboardInterrupt:
        report.update(status='INTERRUPTED')
        raise
    except Exception as exc:
        report.update(status='FAIL', error=f'{type(exc).__name__}: {exc}')
    finally:
        report['wall_seconds'] = round(time.monotonic() - start, 3)
        save()
        print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
