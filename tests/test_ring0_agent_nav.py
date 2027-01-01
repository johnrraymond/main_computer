import json
from pathlib import Path
from urllib.request import Request, urlopen
ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT/'tools/stable_hub_lab/rag_observer_ui.html').read_text(encoding='utf-8')
JS = (ROOT/'tools/stable_hub_lab/rag_observer_ui.js').read_text(encoding='utf-8')

def test_ring0_nav_live_pane_not_static_spec():
    assert 'id="ba-ring0-agent-open"' in HTML and '>Ring0 Agent<' in HTML
    assert 'id="ba-ring0-agent-page" hidden' in HTML
    for el in ['ba-ring0-sections', 'ba-ring0-chat', 'ba-ring0-composer', 'ba-ring0-prompt', 'ba-ring0-refresh']:
        assert el in HTML, el
    for phrase in ['protected and wise', 'Only exact serial confirmation can condemn',
                   'What Ring0 is doing for you', 'presentation switch only']:
        assert phrase not in HTML, phrase
    assert "fetch('/api/ring0'" in JS and 'renderRing0' in JS
    assert JS.count("ba-ring0-agent-page').hidden=true") >= 5

def test_ring0_live_snapshot_and_ask(tmp_path):
    from tools.ring0_agent_live import Ring0HubSession
    s = Ring0HubSession(ROOT)
    try:
        snap = s.snapshot()
        assert snap['sections']['protection']['status'] == 'PASS', snap
        assert snap['sections']['discovery']['status'] == 'NOT_TESTED'
        assert snap['sections']['confidence']['status'] == 'NOT_TESTED'
        assert 'dev-hub1' in snap['sections']['protection']['summary']
        ans = s.ask('What will protection cost?')
        assert ans['based_on'] == ['cost', 'exposure'] and ans['answer']
        assert 'discovery' in s.ask('Can I trust the workers?')['based_on']
    finally:
        s.close()

def test_host_serves_ring0_and_api(tmp_path):
    from tools.byzantine_agent_smoke import Host
    host = Host(tmp_path/'host')
    try:
        with urlopen(host.url, timeout=5) as res:
            page = res.read()
        assert b'id="ba-ring0-agent-open"' in page and b'ba-ring0-composer' in page
        for payload, key in [({'action': 'status'}, 'sections'),
                             ({'action': 'ask', 'question': 'Am I protected?'}, 'answer')]:
            req = Request(host.url + 'api/ring0', data=json.dumps(payload).encode(),
                          headers={'Content-Type': 'application/json', 'X-BA-Token': host.token,
                                   'Origin': host.url.rstrip('/')}, method='POST')
            with urlopen(req, timeout=15) as res:
                body = json.loads(res.read())
            assert body[key], body
    finally:
        host.close()

def test_ledger_refs_machine_readable():
    from tools.ring0_agent_live import LEDGER
    assert all(v["ledger_id"] and v["claim"] and v["next_code_step"] for v in LEDGER.values())
    assert "ledgerId" in JS and "ledger-ref" in JS

def test_smoke_language_dispositions():
    from tools.ring0_agent_live import SMOKE_DISPOSITIONS
    assert set(SMOKE_DISPOSITIONS) == {"PASS","FAIL","BLOCKED","NOT_TESTED"}

def test_ledger_graph_consistent():
    from tools.ring0_agent_live import LEDGER
    for name,rec in LEDGER.items():
        for dep in rec["depends_on"]:
            assert name in LEDGER[dep]["feeds"], (name,dep)
        for fed in rec["feeds"]:
            assert name in LEDGER[fed]["depends_on"], (name,fed)
