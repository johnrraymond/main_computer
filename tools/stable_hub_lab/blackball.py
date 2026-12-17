"""Shared exclusion authority for one isolated synthetic checkpoint economy.

All writes join the observation/review journal transaction. A participant alias
is a deterministic per-campaign wallet projection, never a live Hub wallet.
The caller must obtain reference evidence from the trusted live lab adapter;
no external receipt submission or evaluator truth is accepted here.
"""
from __future__ import annotations
import json
from tools import byzantine_agent_experiments as exp


def entries(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_blackballs'").fetchone():
        return []
    return [json.loads(payload) for (payload,) in db.execute(
        'SELECT payload FROM checkpoint_blackballs ORDER BY effective_count,participant')]


def excluded(db, through=None):
    return {row['participant'] for row in entries(db)
            if through is None or row['effectiveCount'] <= through}


def decision(event, receipt, step, count):
    """A qualified exact-arithmetic mismatch is disqualifying in this fixture.

    Ring 0 evidence is bound to the committed observation by the live receipt
    validator. A local or legacy simulated receipt cannot authorize exclusion.
    """
    if receipt.get('method') != 'ring0-live' or receipt.get('verdict') != 'mismatch':
        return None
    from tools.byzantine_agent_live import live_ring0_receipt
    if receipt != live_ring0_receipt(event, receipt['hub']):
        raise ValueError('Invalid blackball evidence binding')
    if type(step) is not int or type(count) is not int or not 0 <= step < count:
        raise ValueError('Blackball requires a committed observation')
    return dict(schema='lab.blackball.v1', participant=event['completion']['account'],
                responseStep=step+1, effectiveCount=count,
                receiptDigest=exp.digest(receipt), scope='synthetic campaign only')


def apply(db, event, receipt, step):
    """Persist the first disqualification, atomically with its review receipt."""
    count=db.execute("SELECT COUNT(*) FROM events WHERE run='r00000'").fetchone()[0]
    row=decision(event,receipt,step,count)
    if row is None:return None
    db.execute('CREATE TABLE IF NOT EXISTS checkpoint_blackballs('
               'participant TEXT PRIMARY KEY,effective_count INTEGER NOT NULL,payload TEXT NOT NULL)')
    db.execute('INSERT OR IGNORE INTO checkpoint_blackballs VALUES(?,?,?)',
               (row['participant'],count,exp.encode(row)))
    return next(x for x in entries(db) if x['participant']==row['participant'])


def validate(rows, events, reviews):
    """Validate recorded evidence, uniqueness and the selection boundary."""
    seen=set()
    for row in rows:
        step=row['responseStep']-1;count=row['effectiveCount']
        if not 0<=step<count<=len(events) or row['participant'] in seen:
            return False
        if step not in reviews or decision(events[step],reviews[step],step,count)!=row:
            return False
        seen.add(row['participant'])
    return seen=={r['participant'] for r in reviews.values()
                  if r.get('method')=='ring0-live' and r.get('verdict')=='mismatch'}
