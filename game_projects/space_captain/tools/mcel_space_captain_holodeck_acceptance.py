"""SC29J7D2: real browser/HTTP/WebGL functional qualification, not art approval."""
from __future__ import annotations

import argparse
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import shutil
from threading import Thread
import traceback

from game_projects.space_captain.mcel_space_captain_host import generate, safe_json
from game_projects.space_captain.mcel_space_captain_play import Native, ROOT, load_surface, atomic_json
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Host, Session
from game_projects.space_captain.tools.mcel_space_captain_arrival_integration import AUTHORITY, act, state_identity, walk_to_choice

CONTEXTS = ('ordinary-default', 'ordinary-flight', 'alliance')
# Sample the actual framebuffer in the renderer's next animation frame, before
# the default non-preserved drawing buffer is discarded by the compositor.
FRAMEBUFFER = r'''canvas => new Promise((resolve, reject) => {
    const timer=setTimeout(()=>reject(Error('No animation frame')),5000);
    requestAnimationFrame(()=>{
        clearTimeout(timer);
        try {
            const gl=canvas.getContext('webgl');
            if (!(gl instanceof WebGLRenderingContext) || gl.isContextLost()) throw Error('No real WebGL context');
            const w=gl.drawingBufferWidth,h=gl.drawingBufferHeight;
            if(w<64 || h<64) throw Error('Framebuffer too small');
            const bytes=new Uint8Array(w*h*4);
            gl.readPixels(0,0,w,h,gl.RGBA,gl.UNSIGNED_BYTE,bytes);
            if(gl.getError()!==gl.NO_ERROR) throw Error('Framebuffer read failed');
            const colors=new Set();let hash=2166136261, nonClear=0, samples=0;
            for(let y=0;y<h;y+=Math.max(1,Math.floor(h/96))) {
              for(let x=0;x<w;x+=Math.max(1,Math.floor(w/128))) {
                const i=4*(y*w+x),r=bytes[i],g=bytes[i+1],b=bytes[i+2];
                colors.add((r<<16)|(g<<8)|b);
                if(Math.abs(r-5)+Math.abs(g-10)+Math.abs(b-18)>12) nonClear++;
                hash=Math.imul(hash^(r<<16|g<<8|b),16777619)>>>0;samples++;
              }
            }
            resolve({width:w,height:h,distinctColors:colors.size,nonClear,samples,hash,
                     renderer:gl.getParameter(gl.RENDERER),version:gl.getParameter(gl.VERSION)});
        } catch(e){reject(e);}
    });
})'''


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def terminal_path(scenario, result, repair="main"):
    """Exercise life support, bulkhead, survivors and evacuation; fail by waiting."""
    nodes = scenario['nodes']
    if scenario['kind'] == 'spatial-rescue' and result == 'complete':
        at, path = 0, []
        sequence = ('rescue-isolate', 'rescue-power') if repair == 'main' else ('rescue-bypass',)
        for action in ('rescue-scan', *sequence, 'rescue-bulkhead', 'rescue-stabilize', 'rescue-person-1', 'rescue-person-2', 'rescue-evacuate'):
            index = next(i for i, c in enumerate(nodes[at]['choices']) if c['action'] == action)
            path.append(index); at = nodes[at]['choices'][index]['next']
        require(nodes[at].get('end') == 'complete', 'Full rescue sequence did not complete')
        return path
    if scenario['kind'] == 'spatial-rescue' and result == 'failed':
        at, path = 0, []
        while not nodes[at].get('end'):
            index = next(i for i, c in enumerate(nodes[at]['choices']) if c['action'] == 'rescue-wait')
            path.append(index)
            at = nodes[at]['choices'][index]['next']
        require(nodes[at]['end'] == 'failed' and nodes[at]['rescue']['air'] == 0, 'Waiting did not cause oxygen failure')
        return path
    if scenario['kind'] == 'contested-alliance' and repair == 'trade':
        at, path = 0, []
        for action in ('encounter-trade','encounter-aid','encounter-alliance','encounter-refuel','encounter-refuel'):
            index = next(i for i,c in enumerate(nodes[at]['choices']) if c['action'] == action)
            path.append(index); at = nodes[at]['choices'][index]['next']
        require(nodes[at].get('end') == 'complete', 'Trade and treaty path failed')
        return path
    pending = deque([(0, [])]); seen = set()
    while pending:
        at, path = pending.popleft()
        if at in seen:
            continue
        seen.add(at)
        node = nodes[at]
        if node.get('end') == result:
            return path
        pending.extend((c['next'], path + [i]) for i, c in enumerate(node['choices']))
    raise AssertionError('No trajectory to ' + result)


def framebuffer(canvas):
    stats = canvas.evaluate(FRAMEBUFFER)
    require(stats['distinctColors'] >= 3 and stats['nonClear'] > stats['samples'] * .05,
            'Blank or uniform framebuffer: ' + str(stats))
    return stats


def response_for(op):
    return lambda r: r.url.endswith('/api/holodeck') and r.request.method == 'POST' and r.request.post_data_json.get('op') == op


def run_rehearsal(page, session, folder, context, end, regenerate=False, previous=None, watch_ms=0, repair="main", family=None, compound=False):
    before = state_identity(session); state = deepcopy(session.state)
    view = deepcopy(session.views[session.focal]); generation = session.holodeck_generation
    receipts = len(session.rehearsals); order_requests = []
    def watch(request):
        if request.method == 'POST' and request.url.endswith('/api/order'):
            order_requests.append(request.url)
    page.on('request', watch)
    try:
        panel = page.get_by_role('dialog', name='Holodeck')
        with page.expect_response(response_for('generate')) as response:
            if regenerate:
                panel.get_by_role('button', name='Generate another scenario', exact=True).click()
            else:
                page.get_by_role('button', name='Holodeck', exact=True).click()
        require(response.value.ok, 'Generation rejected: ' + response.value.text())
        plan = response.value.json()['plan']
        require(plan == session.holodeck_plan, 'Browser plan differs from host plan')
        facts = plan['facts']; scenario = next(s for s in plan['queue'] if s['id'] == plan['selected'])
        require(facts['generation'] == generation + 1, 'No fresh generation')
        require(bool(facts['sourceObservation']), 'Missing observation provenance')
        if previous:
            require(plan['id'] != previous['plan'] and scenario['id'] != previous['scenario'], 'Regenerate reused previous plan')
        if compound:
            require(len(scenario.get('components', [])) == 2 and bool(scenario.get('composition')), 'Not a generated compound encounter')
            family = scenario['family']
        expected = 'spatial-composed' if family else 'contested-alliance' if context == 'alliance' else 'spatial-rescue'
        if family: require(scenario.get('family') == family, 'Wrong generated composition')
        require(scenario['kind'] == expected, 'Wrong scenario kind: ' + scenario['kind'])
        if context == 'ordinary-flight':
            require((facts['origin'], facts['target'], facts['context']) == (5, 11, 'committed-arrival'), 'Wrong projected destination')
            require(facts['fuel'] == view['captain']['fuel'], 'Rehearsal used pre-departure fuel')
        elif context == 'ordinary-default':
            require(facts['context'] != 'committed-arrival', 'Stationary captain misidentified as traveling')
        else:
            require(facts['target'] == view['arrivalEncounter']['target'] and facts['context'] == 'committed-arrival', 'Wrong diplomatic destination')
        scene = panel.locator('[data-encounter3d="ready"]')
        scene.wait_for(timeout=15000)
        require(scene.get_attribute('data-scenario-id') == scenario['id'], 'Generated scenario not launched')
        require(int(scene.get_attribute('data-vertices')) > 0, 'No geometry')
        canvas = scene.locator('canvas'); canvas.focus()
        initial_pixels = framebuffer(canvas)
        page.screenshot(path=str(folder / f'{end}-start.png'))
        # An interact key at spawn must not advance the forecast or post a grade.
        require(not panel.locator('[data-move]').count(), 'Remote action available at spawn')
        initial_readout = panel.locator('.sc-encounter-readout').inner_text()
        canvas.press('e')
        require(panel.locator('.sc-encounter-readout').inner_text() == initial_readout and len(session.rehearsals) == receipts, 'Remote interaction changed state')
        # Prove genuine camera motion and rendered-frame variation, then restore
        # orientation for the shared physical walking helper.
        canvas.press('r'); turned = float(scene.get_attribute('data-camera-yaw'))
        require(turned != 0, 'Camera did not rotate')
        turned_pixels = framebuffer(canvas)
        require(turned_pixels['hash'] != initial_pixels['hash'], 'Camera turn did not change rendered image')
        canvas.press('q')
        require(abs(float(scene.get_attribute('data-camera-yaw'))) < 1e-10, 'Camera did not restore orientation')
        path = terminal_path(scenario, end, repair); at = 0; steps = 0; actions = []
        for i, choice in enumerate(path):
            node = scenario['nodes'][at]; actions.append(node['choices'][choice]['action'])
            if i == len(path) - 1:
                with page.expect_response(response_for('grade')) as graded:
                    steps += walk_to_choice(panel, node, choice, step_delay_ms=watch_ms, action_delay_ms=watch_ms*8)
                require(graded.value.ok, 'Grade rejected: ' + graded.value.text())
                receipt = graded.value.json()
            else:
                steps += walk_to_choice(panel, node, choice, step_delay_ms=watch_ms, action_delay_ms=watch_ms*8)
            at = node['choices'][choice]['next']
        require(steps > 0, 'No spatial traversal')
        panel.locator(f'[data-grade="{end}"]').wait_for()
        require(len(session.rehearsals) == receipts + 1 and receipt == session.rehearsals[-1], 'Missing or duplicate authoritative receipt')
        require(receipt['result'] == end and receipt['actions'] == path and receipt['scenario'] == scenario['id'] and receipt['plan'] == plan['id'], 'Grade identity or action mismatch')
        require(len(receipt['trajectory']) == len(path), 'Incomplete decision trajectory')
        field = {'spatial-rescue':'rescue','contested-alliance':'diplomacy','spatial-composed':'encounter'}[expected]
        terminal = scenario['nodes'][at]
        require(receipt['trajectory'][-1]['state'] == terminal[field], 'Terminal state differs from forecast')
        if field == 'rescue':
            require(receipt['finalRescue'] == terminal[field], 'Incorrect rescue receipt')
            if end == 'complete':
                require(terminal[field]['recovered'] == [1, 2], 'Successful rescue did not recover both crew')
                require({'rescue-scan', 'rescue-bulkhead', 'rescue-stabilize', 'rescue-evacuate'} <= set(actions), 'Missing physical rescue actions')
                require(terminal[field]['powerMode'] == repair, 'Wrong repair path')
            else:
                require(terminal[field]['air'] == 0 and not terminal[field]['recovered'], 'Oxygen failure did not lose unrecovered crew')
        elif field == 'encounter':
            require(receipt['finalEncounter'] == terminal[field] and receipt['family'] == family, 'Incorrect composition receipt')
            require(all(terminal[field][k]>=v for k,v in scenario['goal'].items()) and all(terminal[field][k]<=v for k,v in scenario['maximum'].items()), 'Objective not achieved')
        else:
            require(receipt['finalDiplomacy'] == terminal[field], 'Incorrect diplomatic receipt')
            require(terminal[field]['alignment'] == (0 if end == 'complete' else 1), 'Diplomatic branch did not produce expected treaty winner')
            if repair == 'trade':
                require(terminal['fuel'] == scenario['nodes'][0]['fuel'] + 3, 'Treaty and trade did not add fuel')
                require(terminal[field]['stock'] == scenario['nodes'][0][field]['stock'] - 3, 'Depot inventory did not reconcile')
        final_pixels = framebuffer(canvas)
        page.screenshot(path=str(folder / f'{end}-terminal.png'))
        require(not order_requests and state_identity(session) == before and session.state == state and session.views[session.focal] == view,
                'Rehearsal modified live state or submitted a live order')
        verified = session.verify()
        return dict(composition=scenario.get('composition'), plan=plan['id'], scenario=scenario['id'], facts=facts, kind=expected, family=family or expected, result=end,
                    walkSteps=steps, actions=actions, receipt=receipt, nativeReplayVerified=verified,
                    campaignUnchanged=True, realWebGL=True, initialFrame=initial_pixels, turnedFrame=turned_pixels, terminalFrame=final_pixels)
    finally:
        page.remove_listener('request', watch)


def run_context(browser, folder, context, seed, watch_ms=0):
    folder.mkdir(parents=True, exist_ok=True)
    native = Native(AUTHORITY) if context == 'alliance' else Native()
    host = thread = page = None; errors = []; results = []
    try:
        surface = load_surface()
        session = Session(native, folder, seed, 'focal-ai', 0, 16, surface.project, surface.changed, atomic_json)
        host = Host(session, generate, safe_json)
        thread = Thread(target=host.server.serve_forever, daemon=True); thread.start()
        page = browser.new_page(viewport={'width': 1440, 'height': 1000})
        page.set_default_timeout(15000)
        page.on('pageerror', lambda e: errors.append(str(e)))
        response = page.goto(host.url, wait_until='domcontentloaded')
        require(response is not None and response.ok, 'Hosted game did not load')
        page.evaluate('window.__scQuestionReady'); page.locator('[data-sc-revision]').wait_for()
        if context == 'ordinary-flight':
            # Reproduce the reported System 5 -> 11 route through the live UI.
            require(session.views[0]['captain']['systemId'] == 5, 'Reference seed no longer starts in System 5')
            act(session, 'travel', 11, page)
            require(session.views[0]['captain']['activity']['to'] == 11, 'Live travel did not commit')
        elif context == 'alliance':
            target = session.views[0]['arrivalEncounter']['target']
            act(session, 'travel', target, page)
        branches = [('complete','main'), ('complete','bypass'), ('failed','main')] if context != 'alliance' else [('complete','main'), ('failed','main'), ('complete','trade')]
        for end, repair in branches:
            print('SC29J7D3', context, end, repair, 'START', flush=True)
            case_folder=folder / f'{end}-{repair}'; case_folder.mkdir(exist_ok=True)
            result = run_rehearsal(page, session, case_folder, context, end, regenerate=bool(results), previous=results[-1] if results else None, watch_ms=watch_ms, repair=repair)
            results.append(result); atomic_json(folder / 'rehearsals-acceptance.json', results)
            print('SC29J7D3', context, end, repair, 'PASS', result['walkSteps'], 'walk steps', flush=True)
        panel = page.get_by_role('dialog', name='Holodeck')
        panel.get_by_role('button', name='Close', exact=True).click()
        require(not page.locator('.sc-encounter-3d').count(), 'Closing did not dispose encounter')
        require(not errors, 'Browser exceptions: ' + str(errors))
        return dict(context=context, status='PASS', rehearsals=results, browserErrors=errors)
    except Exception:
        error = traceback.format_exc()
        if page is not None:
            try: page.screenshot(path=str(folder / 'failure.png'), timeout=5000)
            except Exception: pass
        return dict(context=context, status='FAIL', rehearsals=results, browserErrors=errors, error=error)
    finally:
        try:
            if page is not None: page.close()
        finally:
            try:
                if thread is not None: host.server.shutdown(); host.server.server_close(); thread.join(timeout=3)
                elif host is not None: host.server.server_close()
            finally: native.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--context', choices=(*CONTEXTS, 'all'), default='all')
    p.add_argument('--headed', action='store_true')
    p.add_argument('--watch', action='store_true', help='Headed playback paced for human observation')
    p.add_argument('--watch-ms', type=int, default=100, help='Delay per walking step in watch mode')
    p.add_argument('--chromium', type=Path)
    p.add_argument('--channel', choices=('chrome', 'msedge'))
    args = p.parse_args(argv)
    if args.watch_ms < 0: p.error('--watch-ms must be nonnegative')
    if args.chromium and args.channel: p.error('Choose either --chromium or --channel')
    folder = ROOT / 'runtime/reports/space-captain/SC29J7D3-holodeck-acceptance' / datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ')
    folder.mkdir(parents=True)
    contexts = CONTEXTS if args.context == 'all' else (args.context,)
    report = dict(schema='sc29j7d3.holodeck-acceptance.v1', status='RUNNING', seed=62028417,
                  requestedContexts=list(contexts), cases=[], error=None, realWebGLQualified=False,
                  artReviewed=False, preparationBenefitMeasured=False, liveFirstPersonArrivalQualified=False)
    atomic_json(folder / 'report.json', report)
    print('SC29J7D3 REPORT', folder / 'report.json', flush=True)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            exe = args.chromium or (shutil.which('chromium') if not args.channel else None)
            options = {'executable_path': str(exe)} if exe else {'channel': args.channel} if args.channel else {}
            browser = p.chromium.launch(headless=not (args.headed or args.watch), **options)
            try:
                report['browserVersion'] = browser.version
                for context in contexts:
                    result = run_context(browser, folder / context, context, report['seed'], args.watch_ms if args.watch else 0)
                    report['cases'].append(result)
                    atomic_json(folder / 'report.json', report)
                    if result['status'] != 'PASS': print(result['error'], flush=True)
            finally: browser.close()
    except Exception:
        report['error'] = traceback.format_exc(); print(report['error'], flush=True)
    passed = not report['error'] and len(report['cases']) == len(contexts) and all(c['status'] == 'PASS' and len(c['rehearsals']) == 3 for c in report['cases'])
    report['status'] = 'PASS' if passed else 'FAIL'
    report['realWebGLQualified'] = bool(passed and set(contexts) == set(CONTEXTS))
    atomic_json(folder / 'report.json', report)
    print('SC29J7D3', report['status'], 'contexts', len(report['cases']), 'fullQualification', report['realWebGLQualified'], flush=True)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
