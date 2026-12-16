"""Read-only projection of committed SC26A campaign receipts for live review."""
from __future__ import annotations
import json
from pathlib import Path

ROLES=('ruler','industry','military','civic','intelligence','commerce')

def read_json(path,default):
    try:return json.loads(path.read_text(encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError):return default

def records(path):
    try:raw=path.read_bytes()
    except FileNotFoundError:return []
    # The campaign flushes a complete newline-delimited receipt after apply.
    # Ignore a trailing write fragment, never pretend it was committed.
    return [json.loads(line) for line in raw.split(b'\n')[:-1] if line.strip()]

def review(folder,step=None):
    if folder is None:return dict(events=[],rounds=[],mathRounds=[],detail=None,precheck=None,calibration=None)
    folder=Path(folder); report=read_json(folder/'report.json',{})
    rs=records(folder/'play/game/records.jsonl');events=[];rounds=[];round_no=1
    for i,r in enumerate(rs,1):
        if r['kind']=='tick':
            rounds.append(r['summary']);events.append(dict(step=i,round=round_no,kind='tick',capitalHeld=r['capitalHeld']));round_no+=1
        else:
            actor=r['actor'];d=r.get('detail') or {};e=d.get('experimental') or {}
            events.append(dict(step=i,round=round_no,kind='action',actor=actor,polity=actor//6,role=ROLES[actor%6],key=r['key'],mathKey=d.get('mathWinner'),recommendation=e.get('neuralRecommendedKey'),source=e.get('orderSource'),expression=e.get('expressionCategory'),capitalHeld=r['capitalHeld']))
    # The control runs ahead of play; do not expose its future rounds in live view.
    math_rounds=(report.get('math') or {}).get('ticks',[])[:len(rounds)]
    detail=None
    if step is not None and 1<=step<=len(rs):
        r=rs[step-1];event=events[step-1];extra=(r.get('detail') or {}).get('experimental') or {};decision=None
        if r['kind']=='action' and r['actor']//6==0:
            # decisions.json is written before apply. Join only to the committed
            # transition and match the executed order, actor and round.
            for candidate in read_json(folder/'play/decisions.json',[]):
                if candidate.get('round')==event['round'] and candidate.get('actor')==r['actor'] and candidate.get('selectedKey')==r['key']:
                    if candidate.get('appliedWinner')==extra.get('appliedWinner'):
                        decision=candidate;break
        detail=dict(event=event,native=r,decision=decision)
    # Expose calibration receipts separately from the gameplay HUD.
    return dict(events=events,rounds=rounds,mathRounds=math_rounds,detail=detail,
        precheck=report.get('precheck'),calibration=report.get('calibration'),configuredRow=report.get('configuredRow'),status=report.get('status'),modelCalls=report.get('modelCalls'),error=report.get('error') or report.get('replayError'))
