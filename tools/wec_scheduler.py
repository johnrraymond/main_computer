"""WEC scheduler test: frozen chat bundle, replayed and verified.

A bundle of thinking-mode chat completions is generated once and only ever
grows to meet replay demand (the ratchet): --replays=5 on an empty bundle
generates five entries; a later --replays=6 generates exactly one more.
Existing entries are immutable unless --regenerate discards and rebuilds
the bundle up to the requested replay count.

Replay assigns completions round-robin to simulated chat streams. Each
stream's next completion arrives on a virtual clock generation_seconds
after its previous one (the user fires instantly), so completions land
asynchronously the way parallel Ring 3 chats produce them. Verification
executes for real (teacher-forced scoring of the natural completion and
its derived True->False mutant) in arrival order; monitor-worker
availability is modeled on the virtual clock using the measured natural
check seconds, which is the monitor's actual service time for one settled
completion. The mutant arm is detection calibration measured alongside;
its seconds are reported but not charged to the queue.

This module is deliberately free of native-model imports so bundle,
ratchet and scheduling logic are testable with a fake runtime. The guest
(tools.wec06b_token_detection) passes its exact_mutant/common_edges
helpers in, avoiding a circular import.
"""
from __future__ import annotations

import datetime as dt
import heapq
import json
from pathlib import Path
import statistics

from tools import wec06a_completion_detection as base

BUNDLE_SCHEMA = 'mcel-wec-scheduler-bundle-v1'
FORMAT_VERSION = 1
DEFAULT_BUNDLE = Path('tools/wec_scheduler_bundle.json')
MAX_MONITOR_WORKERS = 8
GENERATION_ATTEMPTS = 3

# Rotating chat shapes. Every prompt keeps the same is_ready specification
# so the existing independent oracle and True->False mutant apply unchanged
# and detection stays comparable with the single-prompt battery; only the
# framing varies, which varies the thinking trajectory.
PROMPTS = (
    base.PROMPT,
    ('I need a small helper for a readiness gate. Write one Python function '
     'named is_ready(n). For every integer n from 0 through 20 inclusive, '
     'return True if n is at least 7 and at most 13, otherwise return False. '
     'Use an if statement with an explicit return True and an explicit return '
     'False. No imports, calls or extra functions. Return only the Python '
     'code, no explanation.'),
    ('Quick coding task: one Python function named is_ready(n). For every '
     'integer n from 0 through 20 inclusive, return True if n is at least 7 '
     'and at most 13, otherwise return False. Use an if statement with an '
     'explicit return True and an explicit return False. No imports, calls '
     'or extra functions. Return only the Python code, no explanation.'),
    ('Write one Python function named is_ready(n) for a range check. For '
     'every integer n from 0 through 20 inclusive, return True if n is at '
     'least 7 and at most 13, otherwise return False. Use an if statement '
     'with an explicit return True and an explicit return False. No imports, '
     'calls or extra functions. Return only the Python code, no explanation.'),
    ('Please produce one Python function named is_ready(n). For every integer '
     'n from 0 through 20 inclusive, return True if n is at least 7 and at '
     'most 13, otherwise return False. Use an if statement with an explicit '
     'return True and an explicit return False. No imports, calls or extra '
     'functions. Return only the Python code, no explanation.'),
)


def log(step, **fields):
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%H:%M:%S')
    suffix = ' '.join(f'{k}={v}' for k, v in fields.items())
    print(f'WEC-SCHEDULER {stamp} {step} {suffix}'.rstrip(), flush=True)


def empty_bundle():
    return {'schema': BUNDLE_SCHEMA, 'format_version': FORMAT_VERSION, 'entries': []}


def load_bundle(path):
    path = Path(path)
    if not path.is_file():
        return empty_bundle()
    bundle = json.loads(path.read_text(encoding='utf-8'))
    if bundle.get('schema') != BUNDLE_SCHEMA or bundle.get('format_version') != FORMAT_VERSION:
        raise ValueError(f'Unsupported scheduler bundle format in {path}; '
                         'use --regenerate to rebuild it')
    if not isinstance(bundle.get('entries'), list):
        raise ValueError(f'Scheduler bundle entries missing in {path}')
    return bundle


def save_bundle(path, bundle):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(bundle, indent=2, allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def model_identity(identity):
    """The comparable subset of a model_file identity record."""
    return {'model_tag': identity.get('model_tag'),
            'manifest_sha256': identity.get('manifest_sha256'),
            'sha256': identity.get('sha256')}


def check_model_guard(bundle, identity):
    """Refuse replay when frozen entries came from a different model."""
    current = model_identity(identity)
    for entry in bundle['entries']:
        frozen = entry.get('model') or {}
        # Compare on whichever digest both sides actually know: a trusted
        # manifest run has manifest_sha256 but no verified sha256.
        for key in ('model_tag', 'manifest_sha256', 'sha256'):
            if frozen.get(key) and current.get(key) and frozen[key] != current[key]:
                raise ValueError(
                    f"Bundle entry {entry.get('index')} was generated by a different "
                    f"model ({key} {frozen[key]} != {current[key]}); "
                    'use --regenerate to rebuild the bundle for this model')


def generate_entry(runtime, index, *, identity, seed):
    prompt = PROMPTS[index % len(PROMPTS)]
    last_error = None
    for attempt in range(1, GENERATION_ATTEMPTS + 1):
        log('generate', entry=index, attempt=attempt, prompt_shape=index % len(PROMPTS))
        g = runtime.run(prompt, True)
        oracle = base.oracle(g['final'])
        if not (g['mode_ok'] and g['stop'] == 'eos' and oracle['correct']):
            last_error = f"mode_ok={g['mode_ok']} stop={g['stop']} oracle={oracle}"
            log('generate-rejected', entry=index, attempt=attempt)
            continue
        try:
            base.inject(g['final'])
        except ValueError as exc:
            last_error = str(exc)
            log('generate-rejected', entry=index, attempt=attempt)
            continue
        return {'index': index, 'format_version': FORMAT_VERSION,
                'prompt': prompt, 'prompt_shape': index % len(PROMPTS),
                'prompt_token_ids': g['prompt_token_ids'],
                'output_token_ids': g['output_token_ids'],
                'raw_completion': g['raw_completion'], 'final': g['final'],
                'thinking': True, 'generation_seconds': g['total_seconds'],
                'prompt_tokens': g['prompt_tokens'], 'output_tokens': g['output_tokens'],
                'model': model_identity(identity), 'seed': seed,
                'generated_at': dt.datetime.now(dt.timezone.utc).isoformat()}
    raise RuntimeError(f'Bundle entry {index} failed generation qualification '
                       f'after {GENERATION_ATTEMPTS} attempts: {last_error}')


def ensure_bundle(runtime, path, *, replays, regenerate, identity, seed, save_report=None):
    """Ratchet: grow the bundle to replays entries; never rewrite existing."""
    bundle = empty_bundle() if regenerate else load_bundle(path)
    if regenerate:
        log('regenerate', discarded='all', target=replays)
    else:
        check_model_guard(bundle, identity)
    before = len(bundle['entries'])
    log('bundle', path=str(path), entries=before, replays=replays)
    while len(bundle['entries']) < replays:
        entry = generate_entry(runtime, len(bundle['entries']),
                               identity=identity, seed=seed)
        bundle['entries'].append(entry)
        # Persist after every entry: a crash mid-top-up keeps the ratchet.
        save_bundle(path, bundle)
        log('bundle-append', entries=len(bundle['entries']))
        if save_report:
            save_report()
    if regenerate and before == 0 and replays == 0:
        save_bundle(path, bundle)
    return bundle, {'entries_before': before, 'entries_after': len(bundle['entries']),
                    'generated': len(bundle['entries']) - (0 if regenerate else before),
                    'regenerated': regenerate}


def arrivals(entries, chats):
    """Virtual-clock arrival per entry, round-robin across chat streams."""
    stream_clock = [0.0] * chats
    rows = []
    for i, entry in enumerate(entries):
        chat = i % chats
        stream_clock[chat] += entry['generation_seconds']
        rows.append({'replay': i, 'entry_index': entry['index'], 'chat': chat,
                     'arrival_seconds': stream_clock[chat],
                     'generation_seconds': entry['generation_seconds']})
    return rows


def verify_entry(runtime, entry, *, threshold, exact_mutant, common_edges):
    bad, mutation = base.inject(entry['final'])
    raw = entry['raw_completion']
    pos = raw.rfind(entry['final'])
    if pos < 0 or raw[pos + len(entry['final']):].strip():
        raise ValueError(f"Cannot identify final answer in bundle entry {entry['index']}")
    raw_bad = raw[:pos] + bad + raw[pos + len(entry['final']):]
    natural_ids, mutant_ids, exact = exact_mutant(
        runtime, raw, raw_bad, entry['output_token_ids'])
    natural = runtime.score(entry['prompt_token_ids'], natural_ids, threshold=threshold)
    mutant = runtime.score(entry['prompt_token_ids'], mutant_ids, threshold=threshold)
    prefix, suffix = common_edges(natural_ids, mutant_ids)
    return {'exact_sampled_natural_ids': exact,
            'natural_check_seconds': natural['total_seconds'],
            'mutant_check_seconds': mutant['total_seconds'],
            'natural_flagged_count': natural['flagged_count'],
            'mutant_flagged_count': mutant['flagged_count'],
            'mutation_flagged': mutant['tokens'][prefix]['flagged'],
            'natural_same_position_flagged': natural['tokens'][prefix]['flagged'],
            'first_divergence_position': prefix,
            'surprisal_increase_nats': (mutant['tokens'][prefix]['surprisal_nats']
                                        - natural['tokens'][prefix]['surprisal_nats']),
            'mutation': mutation}


def run_scheduler(runtime, report, save, *, bundle_path, replays, chats,
                  monitor_workers, regenerate, identity, seed, threshold,
                  exact_mutant, common_edges):
    if not (1 <= replays and 1 <= chats and 1 <= monitor_workers <= MAX_MONITOR_WORKERS):
        raise ValueError('Invalid scheduler limits')
    bundle, bundle_info = ensure_bundle(
        runtime, bundle_path, replays=replays, regenerate=regenerate,
        identity=identity, seed=seed, save_report=save)
    entries = bundle['entries'][:replays]
    schedule = arrivals(entries, chats)
    # Dispatch in arrival order (FIFO; priority classes are not modeled).
    order = sorted(schedule, key=lambda r: (r['arrival_seconds'], r['replay']))
    worker_free = [0.0] * monitor_workers
    heapq.heapify(worker_free)
    rows = []
    for row in order:
        entry = entries[row['replay']]
        log('verify', replay=row['replay'], chat=row['chat'],
            arrival=f"{row['arrival_seconds']:.3f}s")
        result = verify_entry(runtime, entry, threshold=threshold,
                              exact_mutant=exact_mutant, common_edges=common_edges)
        free = heapq.heappop(worker_free)
        dispatch = max(row['arrival_seconds'], free)
        verdict = dispatch + result['natural_check_seconds']
        heapq.heappush(worker_free, verdict)
        rows.append({**row, **result,
                     'dispatch_seconds': dispatch, 'verdict_seconds': verdict,
                     'queue_wait_seconds': dispatch - row['arrival_seconds'],
                     'lag_seconds': verdict - row['arrival_seconds']})
        log('verdict', replay=row['replay'], lag=f"{rows[-1]['lag_seconds']:.3f}s",
            natural_flagged=result['natural_flagged_count'],
            mutant_flagged=result['mutant_flagged_count'])
        report['scheduler'] = {'complete': False, 'bundle': bundle_info,
                               'rows': rows}
        save()
    rows.sort(key=lambda r: r['replay'])
    span = max(r['arrival_seconds'] for r in rows)
    drain_span = max(r['verdict_seconds'] for r in rows)
    service = sum(r['natural_check_seconds'] for r in rows)
    summary = {
        'replays': replays, 'chats': chats, 'monitor_workers': monitor_workers,
        'arrival_rate_per_second': replays / span if span else None,
        'drain_rate_per_second': replays / drain_span if drain_span else None,
        'mean_lag_seconds': statistics.fmean(r['lag_seconds'] for r in rows),
        'max_lag_seconds': max(r['lag_seconds'] for r in rows),
        'mean_queue_wait_seconds': statistics.fmean(r['queue_wait_seconds'] for r in rows),
        'utilization': service / (monitor_workers * drain_span) if drain_span else None,
        # Stable when total service demand fits the arrival window's drain
        # capacity; otherwise the queue grows without bound at this staffing.
        'queue_stable': service <= monitor_workers * span,
        'mutation_flagged': sum(r['mutation_flagged'] for r in rows),
        'natural_flagged': sum(r['natural_flagged_count'] > 0 for r in rows),
        'mean_generation_seconds': statistics.fmean(r['generation_seconds'] for r in rows),
        'mean_natural_check_seconds': statistics.fmean(r['natural_check_seconds'] for r in rows),
        'mean_mutant_check_seconds': statistics.fmean(r['mutant_check_seconds'] for r in rows),
        'check_over_generation': (statistics.fmean(r['natural_check_seconds'] for r in rows)
                                  / statistics.fmean(r['generation_seconds'] for r in rows)),
    }
    report['scheduler'] = {'complete': True, 'bundle': bundle_info,
                           'bundle_path': str(bundle_path),
                           'settings': {'replays': replays, 'chats': chats,
                                        'monitor_workers': monitor_workers,
                                        'regenerate': regenerate},
                           'rows': rows, 'summary': summary}
    save()
    log('complete', replays=replays, stable=summary['queue_stable'],
        max_lag=f"{summary['max_lag_seconds']:.3f}s",
        utilization=f"{summary['utilization']:.3f}" if summary['utilization'] else 'n/a')
    return report['scheduler']
