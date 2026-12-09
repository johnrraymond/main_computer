"""Read-only GS01 campaign replay in the existing Space Captain laboratory UI."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

LAB = Path(__file__).resolve().parents[2] / 'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'
UI = Path(__file__).with_name('sc08b_replay.js')
RUN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*\Z')
SCHEMA = 'sc08.gs01.bakeoff.v1'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value):
    # Identical canonical encoding to the existing GS01 checkpoint authority.
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def envelope(path, binding=None):
    value = read(path)
    require(value['hash'] == digest(value['payload']), 'Payload hash mismatch: ' + path.name)
    require(binding is None or value['binding'] == binding, 'Binding mismatch: ' + path.name)
    return value


class ReplayStore:
    def __init__(self, root, lab=LAB):
        self.root = Path(root).resolve()
        self.lab = Path(lab).resolve()
        p = envelope(self.root / 'plan.json')
        self.plan = p['payload']
        require(self.plan['schema'] == SCHEMA and p['binding'] == digest(self.plan), 'Not a sealed GS01 plan')
        require(hashlib.sha256((self.lab / 'lab.js').read_bytes()).hexdigest() == self.plan['sources']['lab.js'], 'Recorded game-law source differs from current lab.js')

    def world(self, run):
        require(isinstance(run, str) and RUN.fullmatch(run), 'Invalid campaign ID')
        base = (self.root / 'worlds').resolve()
        path = (base / run).resolve()
        require(path.parent == base and path.is_dir(), 'Unknown campaign')
        return path

    def list(self):
        result = []
        for path in sorted((self.root / 'worlds').iterdir()):
            if not path.is_dir() or not RUN.fullmatch(path.name) or not (path / 'initial.json').is_file():
                continue
            n = len(list((path / 'checkpoints').glob('step-*.json')))
            report = read(path / 'report.json') if (path / 'report.json').is_file() else {}
            result.append({'run': path.name, 'steps': n, 'turns': n // 19, 'status': report.get('status', 'RUNNING'), 'policies': report.get('spec', {}).get('policies', {})})
        return result

    def spec(self, run, initial):
        # Reuse the saved specification when available. For a newly running
        # world, reconstruct only the test identifier/policies, never gameplay.
        candidates = []
        for scenario in self.plan['screenScenarios']:
            for policy in ('passive','exact','institutional','mobilization', *self.plan['arithmeticAblations'], *self.plan['methods'], 'random'):
                for seed in self.plan['randomSeeds'] if policy == 'random' else (None,):
                    ident = scenario + '-' + policy + (f'-{seed}' if seed is not None else '')
                    if ident == run:
                        candidates.append({'id':ident,'scenario':scenario,'seed':self.plan['mapSeed'],'turns':self.plan['screenTurns'],'policies':{'0':policy,'1':'institutional','2':'mobilization'},'randomSeed':seed})
        if run.startswith('heldout-'):
            for path in self.root.glob('competition-*-plan.json'):
                value = envelope(path)
                require(value['binding'] == digest([self.plan,value['payload']]), 'Competition plan binding mismatch')
                candidates.extend(s for s in value['payload'] if s['id'] == run)
        require(len(candidates) == 1, 'Campaign not declared by saved plan')
        spec = candidates[0]
        require(initial['binding'] == digest({'plan':digest(self.plan),'spec':spec,'initial':digest(initial['payload'])}), 'Initial campaign binding mismatch')
        return spec

    def load(self, run):
        path = self.world(run)
        initial = envelope(path / 'initial.json')
        spec = self.spec(run, initial)
        binding = initial['binding']
        state = initial['payload']['state']
        memory = {}
        require(state['t'] == 0 and len(state['actors']) == 18 and len(state['polities']) == 3 and len(state['systems']) == 12, 'Unsupported initial state')
        frames = [{'step':0, 'kind':'initial', 'state':state, 'memory':memory}]
        files = sorted((path / 'checkpoints').glob('step-*.json'))
        require(len(files) <= spec['turns']*19, 'Excess checkpoint count')
        for i, file in enumerate(files, 1):
            t,j = divmod(i-1,19)
            require(file.name == f'step-{i:08d}.json', 'Missing or out-of-order checkpoint')
            item = envelope(file, binding)['payload']
            require(item['step'] == i and item['previous'] == digest(state) and item['previousMemory'] == digest(memory) and item['stateDigest'] == digest(item['state']) and item['memoryDigest'] == digest(item['memory']), f'Broken state/commitment chain at {i}')
            state, memory = item['state'], item['memory']
            frame = {'step':i, 'kind':item['kind'], 'state':state, 'memory':memory}
            if j < 18:
                actor = (j+t)%18
                d = item['decision']
                r = d['receipt']
                require(item['kind']=='action' and state['t']==t and d['turn']==t+1 and d['actor']==actor and r['actor']==actor and d['policy']==spec['policies'][str(actor//6)] and r['invariants'] is True and r['authority']=='SC07AB' and d['selected']==r['key'], f'Invalid decision receipt at {i}')
                frame['decision'] = {k:d.get(k) for k in ('actor','turn','policy','source','scoreMeaning','modelCalls','numericCandidateEvaluations','decisionSeconds','goal','selectedPlan','planEvents','selected')}
                frame['decision']['receipt'] = r
                frame['decision']['legalCount'] = len(d['legalKeys'])
                text = self.plan['affixes'][str(actor//6)]['raw'] if d['policy'] in self.plan['methods'] else None
                require(d['conditioningHash']==(digest(text) if text is not None else None), f'Conditioning mismatch at {i}')
                require(d['source']=='inferred' or d['modelCalls']==0, f'Model call mismatch at {i}')
            else:
                require(item['kind']=='tick' and state['t']==t+1 and item['measurement']['summary']['turn']==t+1 and item['measurement']['summary']['invariants'] is True, f'Invalid tick receipt at {i}')
            require(state['metrics']['invalid']==0, f'Invalid game action recorded at {i}')
            frames.append(frame)
        # The checkpoint chain is authoritative. The summary may lag a live run.
        return {'run':run,'spec':spec,'binding':binding,'verifiedSteps':len(files),'complete':len(files)==spec['turns']*19,'frames':frames,'verification':'Sealed state/commitment chain and recorded receipts checked; no inference or transition re-execution.'}

    def html(self):
        html = (self.lab / 'index.html').read_text(encoding='utf-8')
        anchor = '</script></body></html>'
        require(html.count(anchor)==1 and 'function render()' in html and 'reference=false' in html, 'Unsupported laboratory presentation version')
        require(html.count('oninput=render;start();')==1, 'Unsupported laboratory startup version')
        html=html.replace('oninput=render;start();','oninput=render;')
        return html.replace(anchor, '</script><script src="/replay.js"></script></body></html>')


def handler(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def respond(self, status, body, content_type):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def json(self, status, value):
            self.respond(status, json.dumps(value, ensure_ascii=False, allow_nan=False).encode(), 'application/json; charset=utf-8')

        def do_GET(self):
            # No filesystem browsing or write endpoints. Restrict even Host to
            # loopback to prevent DNS-rebinding access from other websites.
            if self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
                self.json(403, {'error':'Loopback host required'}); return
            url = urlsplit(self.path)
            try:
                if url.path == '/':
                    self.respond(200, store.html().encode(), 'text/html; charset=utf-8')
                elif url.path == '/api/campaigns':
                    self.json(200, store.list())
                elif url.path == '/api/replay':
                    self.json(200, store.load(parse_qs(url.query).get('run',[''])[0]))
                elif url.path in ('/lab.js','/exams.js','/policy.js','/replay.js'):
                    file = UI if url.path == '/replay.js' else store.lab / url.path[1:]
                    self.respond(200, file.read_bytes(), 'text/javascript; charset=utf-8')
                else:
                    self.json(404, {'error':'Not found'})
            except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
                self.json(409, {'error':str(exc)})
    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args(argv)
    store = ReplayStore(args.root)
    with ThreadingHTTPServer(('127.0.0.1', args.port), handler(store)) as server:
        url = f'http://127.0.0.1:{server.server_port}/'
        print('GS01 REPLAY', url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('GS01 REPLAY CLOSED', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
