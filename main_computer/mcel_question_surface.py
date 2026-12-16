"""Experimental MCEL question arbitration. No game-specific operations or authority.
A question provider owns legality, consequences and semantic group membership.
The arbiter recommends a workspace and orders simultaneously visible question cards;
it does not select or execute an action.
"""
from collections import Counter, defaultdict
import json
import math

POLICIES = ('stable','novelty','agency','persistence','observed-change','forecast-survival','rank-fusion')


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)


class QuestionSurface:
    def __init__(self):
        self.active = {}; self.openings = defaultdict(Counter); self.prior = {}; self.epochs = {}

    def observe(self, participant, clock, questions, channel=None):
        """One observation per decision checkpoint, not per repaint or GET."""
        identity=(participant,channel); prev = self.active.get(identity, {}); counts = self.openings[participant]
        rows = []; current = {}; total = sum(counts.values()); support = len(counts)+1
        for q in questions:
            k = q['id']; fingerprint = canon(q['alternatives']); old = prev.get(k)
            if k in current: raise ValueError('Duplicate question identity')
            changed = old is None or fingerprint != old['fingerprint']
            start = clock if old is None else old['startClock']
            current[k] = dict(fingerprint=fingerprint,startClock=start)
            rows.append(dict(q, opened=old is None, changed=changed, startClock=start,
                features=dict(noveltyBits=-math.log2((counts[k]+1)/(total+support)) if total else 0,
                              agencyLogAlternatives=math.log2(1+len(q['alternatives'])),
                              persistenceClocks=clock-start, observedChange=int(changed),
                              forecastSurvivalGain=q.get('forecastSurvivalGain'))))
        for q in rows:
            if q['opened']: counts[q['id']]+=1
        self.active[identity]=current
        return rows

    def compete(self, participant, clock, rows, policy, dwell=1):
        if policy not in POLICIES or dwell not in (0,1,2): raise ValueError('Unknown calibration policy')
        axes={'novelty':'noveltyBits','agency':'agencyLogAlternatives','persistence':'persistenceClocks',
              'observed-change':'observedChange','forecast-survival':'forecastSurvivalGain'}
        if policy=='stable': scores=[0]*len(rows)
        elif policy in axes: scores=[q['features'][axes[policy]] for q in rows]
        else:
            ranks=[]
            for axis in ('noveltyBits','agencyLogAlternatives','persistenceClocks','observedChange'):
                values=[q['features'][axis] for q in rows]; unique=sorted(set(values))
                ranks.append([unique.index(v)/max(1,len(unique)-1) for v in values])
            scores=[sum(r[i] for r in ranks)/len(ranks) for i in range(len(rows))]
        grouped=defaultdict(list)
        for q, score in zip(rows,scores): grouped[q['workspace']].append(score)
        strengths={k:max((v for v in vs if v is not None),default=None) for k,vs in grouped.items()}
        identity=(participant,policy,dwell); old=self.prior.get(identity,{})
        prior=old.get('winner'); known=[v for v in strengths.values() if v is not None]
        reason='maximum-candidate-strength'; winner=None
        if not strengths: reason='no-actionable-question'
        elif not known: winner=prior if prior in strengths else sorted(strengths)[0]; reason='unknown-scores-stable-fallback'
        else:
            ties=sorted(k for k,v in strengths.items() if v==max(known)); winner=prior if prior in ties else ties[0]
            if prior in strengths and winner!=prior and clock-old['since']<dwell:
                winner=prior;reason='retention'
        since=old.get('since',clock) if prior==winner else clock
        self.prior[identity]=dict(winner=winner,since=since)
        # Card order is an authority output, not a browser-side scoring policy.
        # Respect the retained workspace for the first card only. All other
        # questions compete individually; unknown scores sort after known scores.
        ranked = sorted(zip(rows, scores), key=lambda item: (
            item[1] is None, -(item[1] if item[1] is not None else 0), item[0]['id']))
        first = next((item for item in ranked if item[0]['workspace'] == winner), None)
        if first is not None:
            ranked.remove(first)
            ranked.insert(0, first)
        card_order = [q['id'] for q, _ in ranked]
        # A recommendation may change within a clock; the player remains in control.
        return dict(policy=policy,dwell=dwell,winner=winner,strengths=strengths,reason=reason,
                    scores=[dict(id=q['id'],score=v) for q,v in zip(rows,scores)],
                    cardOrder=card_order,recommendedQuestion=card_order[0] if card_order else None)
