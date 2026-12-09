"""Small playable SC08 laboratory, autonomous simulation and GS02 replay on one checkpoint history."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import threading
import time
import traceback
import webbrowser
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from tools import nanojev_sc08b_replay as RP

SCHEMA = 'sc08.smoke.small-world.v1'
RUN = 'small-world'
STRIDE = 13
POLICY = 'AB+math+Wide-geometric'
BRIDGE = Path(__file__).with_name('sc08b_smoke_game.js')
BASE = Path(__file__).resolve().parents[2] / 'runtime/reports/space-captain-sc08b'
SOURCE_NAMES = ('GS03P5-survival-coordination-01', 'GS03P4-coordination-01',
                'GS03P3-complementary-01', 'GS03P2-prompt-bakeoff-01',
                'GS03P-prompt-modes-01', 'GS03A-screen-01', 'GS03A-recovery-01',
                'GS03-baseline-01', 'GS04-playability-01',
                'GS04B3D1-representation-repair-01', 'GS04B3D2-geometric-composition-01')
require, digest = RP.require, RP.digest


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, data):
    """Publish only complete records; readers never see a partially written frame."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def sealed(path, binding, payload):
    record = {'binding': binding, 'hash': digest(payload), 'payload': payload}
    if path.exists():
        require(RP.read(path) == record, 'Immutable recording conflict: ' + path.name)
    else:
        write(path, record)


def game(op, **kwargs):
    proc = subprocess.run(['node', str(BRIDGE)], input=json.dumps(dict(op=op, **kwargs), allow_nan=False),
                          capture_output=True, encoding='utf-8', timeout=300)
    require(proc.returncode == 0, 'Game authority refused: ' + proc.stderr[-4000:])
    return json.loads(proc.stdout)


def law_hashes(lab=RP.LAB):
    return {k: sha(lab / k) for k in ('lab.js', 'planning.js', 'policy.js', 'foundry/competitive_authority.js', '../../decision.js')}


def plan_for(seed, turns, mode, source_base):
    # Freeze the parent report identities before creating a simulation recording.
    parent = None
    if mode == 'sim':
        parent = {n: sha(source_base / n / ('full-report.json' if i == 0 else 'plan.json'))
                  for i, n in enumerate(SOURCE_NAMES)}
    return {'schema': SCHEMA, 'law': law_hashes(), 'bridge': sha(BRIDGE),
            'runner': sha(__file__), 'parent': parent,
            'runtimeSources': {n: sha(BRIDGE.with_name(n)) for n in ('nanojev_sc08b_gs04b4.py','sc08b_gs04b3c.js','sc08b_gs04b3a.js','strategic_composition.py','nanojev_sc08b_gs04.py','nanojev_sc08b_gs04b3d1.py')} if mode == 'sim' else {},
            'spec': {'id': RUN, 'seed': seed, 'turns': turns, 'mode': mode,
                     'policies': {str(p): POLICY if mode == 'sim' else 'player/delegated' for p in range(2)}}}


class SmokeStore(RP.ReplayStore):
    """Extend the GS02 sealed-state reader, not the renderer or simulation laws."""
    def __init__(self, root, lab=RP.LAB, mode='replay'):
        self.root, self.lab, self.mode = Path(root).resolve(), Path(lab).resolve(), mode
        p = RP.envelope(self.root / 'plan.json')
        self.plan = p['payload']
        require(self.plan['schema'] == SCHEMA and p['binding'] == digest(self.plan), 'Not a sealed small-world plan')
        require(self.plan['law'] == law_hashes(self.lab), 'Recorded game-law source differs')

    def spec(self, run, initial):
        spec = self.plan['spec']
        require(run == spec['id'] == RUN, 'Campaign not declared')
        require(initial['binding'] == digest({'plan': digest(self.plan), 'spec': spec,
                                              'initial': digest(initial['payload'])}), 'Initial campaign binding mismatch')
        return spec

    def list(self):
        rows = super().list()
        for row in rows:
            row['turns'] = row['steps'] // STRIDE
            row['policies'] = self.plan['spec']['policies']
            if row['turns'] == self.plan['spec']['turns']:
                row['status'] = 'COMPLETE'
        return rows

    def verify_action(self, item, state, spec, t, actor, i):
        d, r = item['decision'], item['decision']['receipt']
        require(item['kind'] == 'action' and state['t'] == t and d['turn'] == t + 1 and
                d['actor'] == r['actor'] == actor and r['authority'] == 'SC07AB' and r['invariants'] is True and
                d['selected'] == r['key'] and d['policy'] == spec['policies'][str(actor // 6)] and
                state['acted'] == [(j+t) % 12 for j in range((i-1) % STRIDE + 1)], f'Invalid decision receipt at {i}')
        keys, scores = d['legalKeys'], d['scores']
        require(keys and len(keys) == len(set(keys)) == len(scores) and all(math.isfinite(x) for x in scores) and
                keys[max(range(len(scores)), key=scores.__getitem__)] == d['selected'], f'Invalid selection at {i}')
        require(isinstance(d['modelCalls'], int) and d['modelCalls'] >= 0 and
                (d['source'] == 'inferred' or d['modelCalls'] == 0), f'Invalid call receipt at {i}')
        if spec['mode'] == 'sim':
            require(d['source'] in ('inferred', 'forced') and d['appliedPolicy'] in ('AB', POLICY, 'AB+geometry'),
                    'Unexpected simulation policy')
        else:
            require(d['source'] in ('player', 'delegated') and d['modelCalls'] == 0, 'Unexpected player policy')

    def load(self, run):
        # GS02 envelope/initial binding and state-memory hash chain; this
        # schema adapter is necessary because the archived GS01 reader is
        # hardcoded for 18 actors. Keep that historical module byte-identical:
        # GS03 through D2 bind its source hash in their sealed plans.
        path = self.world(run)
        initial = RP.envelope(path / 'initial.json')
        spec = self.spec(run, initial)
        binding, state = initial['binding'], initial['payload']['state']
        require(state['t'] == 0 and state['acted'] == [] and
                (len(state['actors']), len(state['polities']), len(state['systems'])) == (12,2,8), 'Unsupported initial state')
        frames = [{'step':0, 'kind':'initial', 'state':state, 'memory':{}}]
        files = sorted((path/'checkpoints').glob('step-*.json'))
        require(len(files) <= spec['turns']*STRIDE, 'Excess checkpoint count')
        for i, file in enumerate(files, 1):
            t,j = divmod(i-1,STRIDE)
            require(file.name == f'step-{i:08d}.json', 'Missing or out-of-order checkpoint')
            item = RP.envelope(file, binding)['payload']
            require(item['step'] == i and item['previous'] == digest(state) and item['stateDigest'] == digest(item['state']) and
                    item['previousMemory'] == item['memoryDigest'] == digest({}) and item['memory'] == {}, f'Broken state/commitment chain at {i}')
            state = item['state']
            frame = {'step':i, 'kind':item['kind'], 'state':state, 'memory':{}}
            if j < 12:
                self.verify_action(item,state,spec,t,(j+t)%12,i)
                d = item['decision']
                frame['decision'] = {k:d.get(k) for k in ('actor','turn','policy','appliedPolicy','source','modelCalls','numericCandidateEvaluations','decisionSeconds','selected','receipt')}
                frame['decision']['legalCount'] = len(d['legalKeys'])
                if 'composition' in d:
                    frame['decision']['composition'] = {'gate':d['composition']['gate']}
            else:
                summary = item['measurement']['summary']
                require(item['kind']=='tick' and state['t']==summary['turn']==t+1 and not state['acted'] and summary['invariants'] is True, f'Invalid tick receipt at {i}')
            require(state['metrics']['invalid']==0 and (len(state['actors']),len(state['polities']),len(state['systems']))==(12,2,8), f'Invalid recorded state at {i}')
            frames.append(frame)
        return {'run':run,'spec':spec,'binding':binding,'verifiedSteps':len(files),'stepsPerTurn':STRIDE,
                'complete':len(files)==spec['turns']*STRIDE,'frames':frames,
                'verification':'GS02 sealed state chain and recorded receipts checked; no inference or transition re-execution.'}

    def html(self):
        html = super().html()
        return html.replace('<script src="/replay.js">', '<script>window.SC08Smoke=' +
                            json.dumps({'mode': self.mode}) + ';</script><script src="/replay.js">')


class World:
    def __init__(self, root, plan):
        self.root, self.plan, self.spec = Path(root), plan, plan['spec']
        self.folder = self.root / 'worlds' / RUN / 'checkpoints'
        sealed(self.root / 'plan.json', digest(plan), plan)
        self.folder.mkdir(parents=True, exist_ok=True)
        initial = game('start', seed=self.spec['seed'])
        self.binding = digest({'plan': digest(plan), 'spec': self.spec, 'initial': digest(initial)})
        sealed(self.folder.parent / 'initial.json', self.binding, initial)
        data = SmokeStore(root).load(RUN)
        self.step, self.state = data['verifiedSteps'], data['frames'][-1]['state']
        self.initial_capitals = {p: [n['id'] for n in initial['state']['systems']
                                    if n['owner'] == p and n['kind'] == 'capital'] for p in range(2)}
        self.calls = sum(f.get('decision', {}).get('modelCalls', 0) for f in data['frames'])

    @property
    def complete(self):
        return self.step == self.spec['turns'] * STRIDE

    @property
    def actor(self):
        t, j = divmod(self.step, STRIDE)
        return None if j == 12 or self.complete else (j+t) % 12

    def commit(self, item, state):
        require(not self.complete, 'Campaign already complete')
        index = self.step + 1
        payload = dict(item, step=index, previous=digest(self.state), stateDigest=digest(state),
                       state=state, previousMemory=digest({}), memory={}, memoryDigest=digest({}))
        sealed(self.folder / f'step-{index:08d}.json', self.binding, payload)
        self.state, self.step = state, index
        self.calls += item.get('decision', {}).get('modelCalls', 0)
        write(self.folder.parent / 'report.json', {'status': 'COMPLETE' if self.complete else 'RUNNING',
              'spec': self.spec, 'steps': self.step, 'turnsComplete': self.state['t'], 'modelCalls': self.calls})

    def tick(self):
        require(self.actor is None and not self.complete, 'Tick not ready')
        r = game('tick', state=self.state)
        self.commit({'kind': 'tick', 'measurement': {'summary': r['summary']}}, r['state'])

    def action(self, view, decision, source, started):
        actor = self.actor
        keys = view['keys']
        scores = [float(x) for x in decision['scores']]
        require(actor is not None and len(scores) == len(keys) and keys and all(math.isfinite(x) for x in scores), 'Invalid complete score vector')
        selected = keys[max(range(len(scores)), key=scores.__getitem__)]
        r = game('apply', state=self.state, actor=actor, key=selected, keys=keys, scores=scores, stateHash=view['stateHash'])
        d = dict(decision, scores=scores, actor=actor, turn=self.state['t']+1,
                 policy=self.spec['policies'][str(actor//6)], source=source, selected=selected,
                 legalKeys=keys, receipt=r['receipt'], numericCandidateEvaluations=len(keys),
                 decisionSeconds=time.monotonic()-started)
        self.commit({'kind': 'action', 'decision': d}, r['state'])

    def manual(self, key=None):
        require(self.actor is not None and self.spec['mode'] == 'player', 'Player order not available')
        started = time.monotonic()
        view = game('legal' if key is not None else 'control', state=self.state, actor=self.actor)
        chosen = key if key is not None else view['selected']
        require(chosen in view['keys'], 'Order not in current legal set')
        self.action(view, {'scores': [int(k == chosen) for k in view['keys']], 'modelCalls': 0,
                           'appliedPolicy': 'player' if key is not None else 'institutional'},
                    'player' if key is not None else 'delegated', started)
        if self.actor is None and not self.complete:
            self.tick()

    def advance(self):
        target = self.state['t'] + 1
        while not self.complete and self.state['t'] < target:
            if self.actor is None:
                self.tick()
            else:
                self.manual()


@contextmanager
def frozen_model(base):
    """Same frozen source/identity checks and readouts used by B4; no training."""
    from tools import nanojev_sc08b_gs04a as H
    from tools import nanojev_sc08b_gs04b4 as B4
    G, A = H.G, H.G.A
    src = [base / n for n in SOURCE_NAMES]
    with ExitStack() as stack:
        for path in src:
            require(path.is_dir(), 'Missing source: ' + str(path))
            stack.enter_context(G.H.lock(path))
        pp, deck, sr, gp, _, old_report = G.X.validate(*src[:8])
        identity = A.read(src[0] / 'capture-identity.json')
        gs = A.read(src[8] / 'plan.json')
        require(gs['captureIdentity'] == identity and gs['priorPlan'] == A.digest(pp) and
                gs['priorReportSHA'] == A.sha(src[0]/'full-report.json') and gs['sources']['GS04'] == A.sha(G.__file__) and
                gs['sources']['GS04-js'] == A.sha(G.JS), 'GS04_SOURCE_DRIFT')
        B4.verify_parent(G, src[9], src[10], identity)
        import torch
        require(str(pp['device']).lower().startswith('cuda') and torch.cuda.is_available(), 'CUDA_REQUIRED')
        features, native = G.T.read_cache(src[0], pp, deck)
        feature, fits = G.fit_frozen(pp, deck, features['lora'], native, sr, old_report)
        del features, native
        os.environ['HF_HUB_OFFLINE'] = os.environ['TRANSFORMERS_OFFLINE'] = '1'
        ctx, _ = G.B.native_head(SimpleNamespace(device=pp['device'], threads=pp['threads'], ai16_plan=Path(gp['payload']['ai16Plan'])))
        with ctx as head:
            require(G.D.U.configure(head, pp['context'], 1) == gp['payload']['execution'], 'EXECUTION_DRIFT')
            yield G, H, B4, G.Capture(head, identity, pp['context'], feature, fits)


def infer(world, model):
    import numpy as np
    G, H, B4, cap = model
    actor = world.actor
    role = world.state['actors'][actor]['role']
    ids = world.initial_capitals[actor//6]
    view = game('inspect', state=world.state, actor=actor, capitalIDs=ids, composition=role == 'commerce')
    keys = [c['key'] for c in view['candidates']]
    if len(keys) == 1:
        return dict(view, keys=keys), {'scores':[0.], 'modelCalls':0, 'appliedPolicy':'AB', 'prompts':[], 'tokenHashes':[], 'anchor':None}
    # Pairwise reference selection must not depend on unobserved stocks or the
    # hidden-state hash. The prompt families and frozen AB readouts are unchanged.
    rows, anchor = G.prompt_set(view, 'AB', G.A.digest([view['observationHash'], actor]))
    gate, wr, x, u = None, [], None, None
    if role == 'commerce':
        x = np.asarray([[B4.D.faculties(h, ids) for h in c] for c in view['composition']])
        u = np.asarray([[h['trace'][-1]['utility'] for h in c] for c in view['composition']])
        require(x.shape == (len(keys), 2, 4, 7), 'FORECAST_TENSOR_DRIFT')
        ref = B4.D.H1.anchor_index({'keys': keys, 'anchor': anchor, 'rows': rows})
        require(ref is not None, 'REFERENCE_DRIFT')
        gate = B4.E.discrimination(B4.S.panels(x)['geometric'].mean((1,2)), ref)
        if gate['pass']: wr = B4.wide_rows(keys, x)
    for p in sorted({p for _,_,p in rows+wr}):
        cap.N.native_ids(cap.h.tok, p, [], 0, special=True, max_length=cap.context)
    start = cap.calls
    scores, detail, _, hashes = cap.score(view, 'AB', rows, anchor)
    ab = B4.W.finite(scores, len(keys))
    require(np.allclose(ab, B4.R.blend(B4.W.finite(detail['wide'],len(keys)), B4.W.finite(detail['B'],len(keys))),atol=B4.R.EPS,rtol=0),'LIVE_AB_PARITY_DRIFT')
    d = {'scores':ab.tolist(),'modelCalls':cap.calls-start,'appliedPolicy':'AB','components':detail,
         'prompts':[list(r) for r in rows],'tokenHashes':hashes,'anchor':anchor,'observationHash':view['observationHash']}
    if role == 'commerce':
        wide, wh = None, []
        if gate['pass']:
            _, detail, _, wh = cap.score(view, 'A', wr, None)
            wide = B4.W.finite(detail['wide'], len(keys)).tolist()
            d['appliedPolicy'] = POLICY
        else:
            d['appliedPolicy'] = 'AB+geometry'
        d['scores'] = B4.W.finite(B4.R.stable(B4.compose(d['appliedPolicy'], x, u, ab, wide)), len(keys)).tolist()
        d['composition'] = {'requestedPolicy': POLICY, 'gate': gate, 'wideScores': wide, 'ABScores': ab.tolist(),
                            'widePrompts': wr, 'wideTokenHashes': wh, 'faculties': x.tolist(), 'utilityHypotheses': u.tolist()}
    d['modelCalls'] = cap.calls-start
    return dict(view, keys=keys), d


class Session:
    def __init__(self, world, mode, base, model_factory=frozen_model, scorer=infer):
        self.world, self.mode, self.base = world, mode, base
        self.model_factory, self.scorer = model_factory, scorer
        self.condition = threading.Condition()
        self.paused, self.permits, self.stop, self.busy, self.error = False, 0, False, False, None
        self.status = 'READY'

    def info(self):
        with self.condition:
            return {'mode': self.mode, 'paused': self.paused, 'busy': self.busy,
                    'status': 'COMPLETE' if self.world.complete else self.status, 'error': self.error,
                    'step': self.world.step, 'actor': self.world.actor, 'turn': self.world.state['t']}

    def command(self, req):
        with self.condition:
            cmd = req.get('command')
            if self.mode == 'sim':
                require(cmd in ('pause', 'resume', 'step'), 'Simulation command refused')
                require(not self.error and not self.world.complete, 'Simulation not running')
                if cmd == 'pause': self.paused, self.permits = True, 0
                elif cmd == 'resume': self.paused, self.permits = False, 0
                else:
                    require(self.paused and not self.busy and self.permits == 0, 'Pause at a committed boundary first')
                    self.permits = 1
                self.condition.notify_all()
            else:
                require(self.mode == 'player' and not self.world.complete, 'Read-only recording')
                require(req.get('step') == self.world.step, 'Stale player view; follow current game')
                if cmd == 'advance': self.world.advance()
                elif cmd == 'issue':
                    require(req.get('actor') == self.world.actor and isinstance(req.get('key'), str), 'Not current institution')
                    self.world.manual(req['key'])
                elif cmd == 'delegate':
                    require(req.get('actor') == self.world.actor, 'Not current institution')
                    self.world.manual()
                else: raise ValueError('Unknown player command')
            return self.info()

    def worker(self):
        if self.world.complete: return
        try:
            self.status = 'LOADING_FROZEN_MODEL'
            with self.model_factory(self.base) as model:
                while not self.world.complete:
                    with self.condition:
                        self.status = 'PAUSED' if self.paused else 'RUNNING'
                        self.condition.wait_for(lambda: self.stop or not self.paused or self.permits > 0)
                        if self.stop: return
                        if self.paused: self.permits -= 1
                        self.busy = True
                        self.status = 'RUNNING'
                    require(shutil.disk_usage(self.world.root).free > 4*1024**3, 'DISK_RESERVE')
                    start = time.monotonic()
                    if self.world.actor is None:
                        with self.condition: self.world.tick()
                        # Bound inference-cache residency to a turn, keep frozen model resident.
                        if isinstance(model, tuple): model[-1].cache.clear()
                    else:
                        view, d = self.scorer(self.world, model)
                        with self.condition:
                            if self.stop: return
                            self.world.action(view, d, 'forced' if len(view['keys']) == 1 else 'inferred', start)
                    with self.condition:
                        self.busy = False
                        self.status = 'PAUSED' if self.paused else 'RUNNING'
                    print('SC08 SMOKE', self.world.step, 'turn', self.world.state['t'], 'modelCalls', self.world.calls, flush=True)
        except Exception as e:
            self.error, self.status = str(e), 'FAILED'
            write(self.world.root/'failure.json', {'step':self.world.step,'error':str(e),'traceback':traceback.format_exc()})
            print('SC08 SMOKE FAILED', str(e), flush=True)
        finally:
            with self.condition:
                self.busy = False
                if self.stop and not self.world.complete and not self.error: self.status = 'INTERRUPTED'

    def shutdown(self):
        with self.condition:
            self.stop = True
            self.condition.notify_all()


def handler(store, session=None):
    Base = RP.handler(store)
    class Handler(Base):
        def local(self):
            return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'

        def do_GET(self):
            if urlsplit(self.path).path == '/api/session':
                if not self.local(): return self.json(403, {'error':'Loopback host required'})
                return self.json(200, session.info() if session else {'mode':'replay'})
            super().do_GET()

        def do_POST(self):
            if not self.local() or self.headers.get('Origin') != f'http://127.0.0.1:{self.server.server_port}':
                return self.json(403, {'error':'Same-origin loopback required'})
            if self.path != '/api/command' or session is None:
                return self.json(405, {'error':'Read-only recording'})
            try:
                n = int(self.headers.get('Content-Length', '0'))
                require(0 < n <= 16384 and self.headers.get('Content-Type') == 'application/json', 'Invalid command body')
                req = json.loads(self.rfile.read(n)); require(isinstance(req, dict), 'Invalid command')
                return self.json(200, session.command(req))
            except (ValueError, OSError, TypeError, KeyError, RuntimeError) as e:
                return self.json(409, {'error':str(e)})
    return Handler


def serve(store, session, port, no_browser):
    with RP.ThreadingHTTPServer(('127.0.0.1', port), handler(store, session)) as server:
        url = f'http://127.0.0.1:{server.server_port}/'
        print('SC08 SMOKE', store.root, url, flush=True)
        worker = None
        if session and session.mode == 'sim':
            worker = threading.Thread(target=session.worker, name='SC08 simulation')
            worker.start()
        try:
            if not no_browser: webbrowser.open(url)
            server.serve_forever()
        except KeyboardInterrupt:
            print('SC08 SMOKE stopping at committed boundary', flush=True)
        finally:
            if session: session.shutdown()
            if worker: worker.join()
    return 1 if session and session.error else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument('--sim', '-sim', action='store_true')
    modes.add_argument('--replay', '-replay', action='store_true')
    p.add_argument('--root', type=Path)
    p.add_argument('--base', type=Path, default=BASE)
    p.add_argument('--seed', type=int, default=62027015)
    p.add_argument('--turns', type=int, default=6)
    p.add_argument('--port', type=int, default=0)
    p.add_argument('--no-browser', action='store_true')
    a = p.parse_args(argv)
    mode = 'replay' if a.replay else 'sim' if a.sim else 'player'
    root = (a.root or a.base / ('SC08-smoke-player-01' if mode == 'player' else 'SC08-smoke-sim-01')).resolve()
    if mode == 'replay':
        schema = RP.envelope(root/'plan.json')['payload']['schema']
        require(schema in (SCHEMA, RP.SCHEMA), 'Replay accepts a small-world recording or a sealed GS01 recording')
        store = SmokeStore(root) if schema == SCHEMA else RP.ReplayStore(root)
        return serve(store, None, a.port, a.no_browser)
    require(1 <= a.turns <= 30 and -(2**31) <= a.seed < 2**31, 'Invalid seed or turn ceiling')
    from tools.nanojev_sc08_set1_honest_smoke import lock
    base = a.base.resolve()
    for name in SOURCE_NAMES:
        src = (base/name).resolve()
        require(root != src and root not in src.parents and src not in root.parents, 'Output must be separate from sources')
    with lock(root):
        plan = plan_for(a.seed, a.turns, mode, base)
        world = World(root, plan)
        return serve(SmokeStore(root, mode=mode), Session(world, mode, base), a.port, a.no_browser)


if __name__ == '__main__':
    raise SystemExit(main())
