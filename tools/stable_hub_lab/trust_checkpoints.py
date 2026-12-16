"""WEC05BD: isolated, deterministic arithmetic-fixture trust checkpoints.

No live Hub, wallet keys, network, settlement, or production store access.
Evaluator truth is separate from the observable checkpoint and restored copy.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import hashlib
import itertools
import json
import math
from pathlib import Path
import random
import re
import shutil
import tempfile
import uuid

from main_computer.stable_hub_wallet_trust import CREDIT_WEI, WalletFacts, estimate_three

ROOT = Path('runtime/reports/stable-hub-lab/trust-checkpoints')
SCHEMA = 'wec05bd.observable.v1'
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,47}\Z')
CHECKPOINT_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,47}--[0-9a-f]{24}\Z')


@dataclass(frozen=True)
class Config:
    name: str = 'trust-fixture'
    workers: int = 20
    history: int = 1000
    hostile: int = 20  # fraction of fixture wallets with higher error rates
    verified: int = 5
    correlation: int = 50  # shared-draw mixture weight, not measured correlation
    balance: str = 'varied'
    behaviors: str = 'mixed'
    days: int = 90
    seed: int = 62028421


LIMITS = {'workers': (1, 1000), 'history': (0, 100000), 'hostile': (0, 100),
          'verified': (0, 100), 'correlation': (0, 100), 'days': (1, 3650),
          'seed': (0, 2**32 - 1)}
ENUMS = {'balance': ('uniform', 'varied', 'concentrated'),
         'behaviors': ('mixed', 'steady', 'changing')}


def parse_spec(spec: str) -> list[Config]:
    """Strict semicolon fields, comma-separated levels, bounded Cartesian grid."""
    if not spec.strip() or len(spec) > 8192:
        raise ValueError('initialization specification must be nonempty and <=8192 characters')
    fields = {}
    for item in spec.split(';'):
        key, sep, value = item.strip().partition('=')
        if not sep or key not in asdict(Config()) or key in fields:
            raise ValueError(f'invalid or duplicate initialization option: {key!r}')
        values = [v.strip() for v in value.split(',')]
        if not all(values) or len(set(values)) != len(values):
            raise ValueError(f'empty or duplicate levels: {key}')
        if key == 'name':
            if len(values) != 1 or not NAME.fullmatch(values[0]):
                raise ValueError('name must be a single safe label (1..48 ASCII letters/digits/_/-)')
        elif key in LIMITS:
            lo, hi = LIMITS[key]
            if any(not re.fullmatch(r'[0-9]{1,10}', v) for v in values):
                raise ValueError(f'{key} must contain integer levels')
            values = [int(v) for v in values]
            if any(not lo <= v <= hi for v in values) or len(set(values)) != len(values):
                raise ValueError(f'{key} levels must be unique and in {lo}..{hi}')
        elif any(v not in ENUMS[key] for v in values):
            raise ValueError(f'{key} must be one of {ENUMS[key]}')
        fields[key] = values
    if math.prod(map(len, fields.values())) > 64:
        raise ValueError('at most 64 checkpoint configurations per invocation')
    keys = sorted(fields)
    configs = [replace(Config(), **dict(zip(keys, row)))
               for row in itertools.product(*(fields[k] for k in keys))]
    if sum(c.history + c.workers for c in configs) > 500000:
        raise ValueError('campaign limit: 500000 total historical cases plus wallet records')
    return configs


def encoded(data: dict) -> bytes:
    return (json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _id(config: Config) -> str:
    return config.name + '--' + digest(encoded({'schema': SCHEMA, 'config': asdict(config)}))[:24]


def generate(config: Config) -> tuple[dict, dict]:
    """Only synthetic addition tasks. No live execution or adversarial tools."""
    rng = random.Random(config.seed)
    cid = _id(config)
    cluster = 'offline-trust-fixture-' + cid.rsplit('--', 1)[1]
    # Exact nearest-integer population fraction; fixture wallets are not real keys.
    n = (config.workers * config.hostile + 50) // 100
    elevated_error = set(rng.sample(range(config.workers), n))
    wallets = [f'0x{i+1:040x}' for i in range(config.workers)]
    profiles = []
    for i in range(config.workers):
        if i not in elevated_error:
            profiles.append('reliable' if i % 2 == 0 else 'occasional')
        elif config.behaviors == 'changing' or (config.behaviors == 'mixed' and i % 2):
            profiles.append('changing')
        else:
            profiles.append('unreliable')
    counters = [dict(succeeded=0, failed=0, verified_match=0, verified_mismatch=0,
                     outstanding=0) for _ in wallets]
    records, truth = [], []
    order = list(range(config.workers))
    rng.shuffle(order)
    # Sample historical inspections independently of correctness. Exact count of
    # selected attempts; failed attempts cannot have a response inspected.
    selected = set(rng.sample(range(config.history), (config.history * config.verified + 50) // 100))
    shared = 0.0
    for j in range(config.history):
        i = order[j % len(order)]
        if j % config.workers == 0:
            shared = rng.random()
        p = profiles[i]
        rate = {'reliable': .01, 'occasional': .08, 'unreliable': .45,
                'changing': .01 if j < config.history // 2 else .45}[p]
        u = shared if rng.randrange(100) < config.correlation else rng.random()
        a, b = rng.randrange(100), rng.randrange(100)
        case = f'case-{j+1:07d}'
        completed = rng.randrange(100) >= 2
        defective = completed and u < rate
        inspected = completed and j in selected
        response = str(a + b + int(defective)) if completed else None
        observed = ('match' if not defective else 'mismatch') if inspected else ('outstanding' if completed else 'no_response')
        c = counters[i]
        c['succeeded' if completed else 'failed'] += 1
        if observed == 'outstanding':
            c['outstanding'] += 1
        elif inspected:
            c['verified_' + observed] += 1
        records.append({'id': case, 'wallet': wallets[i], 'ring': 3,
                        'historical_day': 1 + j * config.days // max(1, config.history),
                        'query': {'operation': 'add', 'operands': [a, b]},
                        'response': response, 'status': 'succeeded' if completed else 'failed',
                        'verification': observed, 'credit_wei': str(CREDIT_WEI if completed else 0),
                        'temperature': 0})
        truth.append({'id': case, 'expected_response': str(a + b),
                      'fixture_defect': defective, 'previously_undetected': defective and not inspected})
    observations = []
    for i, wallet in enumerate(wallets):
        c = counters[i]
        # Synthetic credit facts only. Historical work earns one fixture credit;
        # balances are independent scenario observations, not actual settlements.
        base = (100 if config.balance == 'uniform' else
                rng.choice((0, 10, 100, 1000)) if config.balance == 'varied' else
                (10000 if i % 10 == 0 else 10))
        earned = c['succeeded'] * CREDIT_WEI
        facts = WalletFacts(cluster, wallet, base * CREDIT_WEI + earned, 0, 0, earned, 0,
                            0, 0, c['succeeded'], c['failed'], 0, 0)
        # WEC05BC deliberately cannot ingest independent verification evidence.
        # Preserve observed fixture evidence separately for later policies.
        observations.append({'facts': asdict(facts), 'fixture_observed_history': c,
                             'estimates': [asdict(e) for e in estimate_three(facts)]})
    observable = {'schema': SCHEMA, 'checkpoint_id': cid, 'name': config.name,
                  'cluster_id': cluster, 'scope': 'offline_synthetic_arithmetic_only',
                  'production_admitted': False, 'workers': observations, 'history': records,
                  'summary': {'workers': len(wallets), 'historical_requests': len(records),
                              'completed': sum(c['succeeded'] for c in counters),
                              'failed': sum(c['failed'] for c in counters),
                              'verified_match': sum(c['verified_match'] for c in counters),
                              'verified_mismatch': sum(c['verified_mismatch'] for c in counters),
                              'outstanding': sum(c['outstanding'] for c in counters)}}
    private = {'schema': 'wec05bd.evaluator.v1', 'checkpoint_id': cid,
               'observable_sha256': digest(encoded(observable)), 'config': asdict(config),
               'profiles': dict(zip(wallets, profiles)), 'cases': truth}
    return observable, private


def initial_eligible_population(data: dict) -> tuple[list[dict], list[dict]]:
    """Lab initialization boundary: use only already-observed fixture outcomes.

    Historical reference mismatches are disqualifying in this arithmetic
    fixture. Do not read evaluator labels or calculate outstanding answers.
    The original capture is immutable and may contain excluded participants.
    """
    workers = {}
    for worker in data['workers']:
        wallet = worker['facts']['wallet']
        count = worker['fixture_observed_history']['verified_mismatch']
        if wallet in workers or type(count) is not int or count < 0:
            raise ValueError('Invalid fixture participant history')
        workers[wallet] = count
    observed = dict.fromkeys(workers, 0)
    for row in data['history']:
        wallet = row['wallet']
        if wallet not in observed:
            raise ValueError('Unknown fixture participant')
        if row['verification'] == 'mismatch':
            observed[wallet] += 1
    if observed != workers:
        raise ValueError('Inconsistent historical verification counts')
    eligible = {wallet for wallet, count in observed.items() if count == 0}
    return ([w for w in data['workers'] if w['facts']['wallet'] in eligible],
            [r for r in data['history'] if r['wallet'] in eligible and r['verification'] == 'outstanding'])


def _read(root: Path, cid: str) -> dict:
    if not CHECKPOINT_ID.fullmatch(cid):
        raise ValueError('invalid checkpoint identifier; use --trust-list')
    directory = root / 'captures' / cid
    raw = (directory / 'observable.json').read_bytes()
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    data = json.loads(raw)
    if (manifest.get('schema') != 'wec05bd.manifest.v1' or manifest.get('checkpoint_id') != cid
            or manifest.get('observable_sha256') != digest(raw)
            or data.get('schema') != SCHEMA or data.get('checkpoint_id') != cid
            or data.get('production_admitted') is not False
            or data.get('scope') != 'offline_synthetic_arithmetic_only'):
        raise ValueError('checkpoint integrity or scope mismatch')
    return data


def _resolve(root: Path, identifier: str) -> str:
    if CHECKPOINT_ID.fullmatch(identifier):
        return identifier
    if not NAME.fullmatch(identifier):
        raise ValueError('invalid checkpoint name')
    matches = [p.name for p in (root / 'captures').glob(identifier + '--*')
               if p.is_dir() and CHECKPOINT_ID.fullmatch(p.name)]
    if len(matches) != 1:
        raise ValueError('checkpoint name is missing or ambiguous; use exact ID from --trust-list')
    return matches[0]


def capture(root: Path, config: Config) -> dict:
    observable, private = generate(config)
    cid = observable['checkpoint_id']
    captures = root / 'captures'
    evaluator = root / 'evaluator-only'
    captures.mkdir(parents=True, exist_ok=True)
    evaluator.mkdir(parents=True, exist_ok=True)
    dest = captures / cid
    truth_path = evaluator / (cid + '.json')
    raw, private_raw = encoded(observable), encoded(private)
    if dest.exists():
        if encoded(_read(root, cid)) != raw or truth_path.read_bytes() != private_raw:
            raise ValueError('existing checkpoint differs; refusing overwrite')
    else:
        # Immutable by application contract; publish observable manifest last.
        # The evaluator is a separate file, never part of the restore directory.
        if truth_path.exists() and truth_path.read_bytes() != private_raw:
            raise ValueError('existing evaluator fixture differs; refusing overwrite')
        if not truth_path.exists():
            with truth_path.open('xb') as stream:
                stream.write(private_raw)
        temp = Path(tempfile.mkdtemp(prefix='.capture-', dir=captures))
        try:
            (temp / 'observable.json').write_bytes(raw)
            (temp / 'manifest.json').write_bytes(encoded({'schema': 'wec05bd.manifest.v1',
                'checkpoint_id': cid, 'observable_sha256': digest(raw)}))
            temp.rename(dest)
        finally:
            if temp.exists():
                shutil.rmtree(temp)
    return {'checkpoint_id': cid, 'name': config.name, **observable['summary'],
            'observable_sha256': digest(raw), 'scope': observable['scope']}


def inspect(root: Path, identifier: str) -> dict:
    data = _read(root, _resolve(root, identifier))
    return {'checkpoint_id': data['checkpoint_id'], 'name': data['name'],
            'summary': data['summary'], 'workers': data['workers'], 'scope': data['scope']}


def list_checkpoints(root: Path) -> list[dict]:
    result = []
    for p in sorted((root / 'captures').glob('*')):
        if p.is_dir() and CHECKPOINT_ID.fullmatch(p.name):
            data = _read(root, p.name)
            result.append({'checkpoint_id': p.name, 'name': data['name'], **data['summary']})
    return result


def restore(root: Path, identifier: str) -> dict:
    cid = _resolve(root, identifier)
    raw = encoded(_read(root, cid))
    run_id = 'restore-' + uuid.uuid4().hex
    path = root / 'restored' / run_id
    path.mkdir(parents=True, exist_ok=False)
    (path / 'observable.json').write_bytes(raw)
    record = {'schema': 'wec05bd.restore.v1', 'run_id': run_id, 'checkpoint_id': cid,
              'initial_observable_sha256': digest(raw), 'scope': 'offline_fixture_copy_only',
              'production_admitted': False}
    (path / 'restore.json').write_bytes(encoded(record))
    return {**record, 'path': str(path)}


def run_command(args, root: Path = ROOT) -> dict:
    if args.trust_initialize is not None:
        configs = parse_spec(args.trust_initialize)
        return {'status': 'CAPTURED_SYNTHETIC_CHECKPOINTS',
                'checkpoints': [capture(root, c) for c in configs]}
    if args.trust_list:
        return {'status': 'LISTED', 'checkpoints': list_checkpoints(root)}
    if args.trust_inspect is not None:
        return {'status': 'INSPECTED', **inspect(root, args.trust_inspect)}
    if args.trust_restore is not None:
        return {'status': 'RESTORED_OFFLINE_FIXTURE', **restore(root, args.trust_restore)}
    raise ValueError('no trust checkpoint operation')
