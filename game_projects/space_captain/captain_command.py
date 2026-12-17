"""SC29J8A. A single observation-limited controller for every slot of one polity."""
import json
import math
from pathlib import Path

DEFAULT = Path(__file__).with_name('captain_profiles.json')
POLICY = 'SC29J8A-captain-command'


def profiles(path=DEFAULT):
    cfg = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if set(cfg) != {'captains','cultures'} or len(cfg['captains']) != 3:
        raise ValueError('Expected three captain profiles and a culture table')
    def valid(x):
        return type(x) in (int,float) and math.isfinite(x) and abs(x) <= 100
    for p in cfg['captains']:
        if set(p) != {'name','culture','goals','memory','curiosity','caution'} or not p['name']:
            raise ValueError('Invalid captain fields')
        for key in ('memory','curiosity','caution'):
            if not valid(p[key]) or p[key] < 0:
                raise ValueError(key)
        for table in (p['goals'],cfg['cultures'][p['culture']]):
            if not isinstance(table,dict) or not all(map(valid,table.values())):
                raise ValueError('Invalid preference weights')
    return cfg


class Captain:
    def __init__(self, cfg, polity):
        self.polity = polity
        self.profile = cfg['captains'][polity]
        self.culture = cfg['cultures'][self.profile['culture']]
        self.offers = {}
        self.reciprocity = {}
        self.visits = {}
        self.recon = set()
        self.history = []

    def decide(self, slot, baseline, advice):
        view = slot['view']
        if slot['polity'] != self.polity or view['polity']['id'] != self.polity:
            raise ValueError('Wrong captain for this polity')
        if slot['actor'] is not None and not any(
            a['id']==slot['actor'] and a['p']==self.polity and a['role']==slot['role']
            for a in view['actors']):
            raise ValueError('Foreign institutional slot')
        p = self.profile
        details = advice['decision']
        ship = slot['role']=='captain'
        scores = []
        # Keep SC29I's mission safety decisions. Only rerank travel with
        # an observed return reserve. Policy preferences never add orders.
        reroute = ship and details.get('returnFuelReserved') and details.get('ranking')
        targets = {int(r['id']) for r in details['ranking']['rows']} if reroute else set()
        distances = {(e['a'],e['b']):e['fuel'] for e in view['navigation']}
        known = {n['id']:n for n in view['systems']}
        for a in slot['actions']:
            value, k, order = a['value'], a['kind'], a['order']
            terms = dict(base=2.0 if value==baseline else 0.0, observation=0., memory=0.,
                         goal=0., culture=0., personality=0.)
            reason = None
            if ship:
                if reroute and k=='travel' and order['target'] in targets:
                    dest = order['target']
                    depots = [n for n in known.values() if n.get('owner')==self.polity and n.get('capacity',0)>0 and
                              (n.get('kind')=='reactor' or (n.get('kind')=='capital' and n['stock']['energy']>=8))]
                    reserve = min(((0 if dest==n['id'] else distances.get((dest,n['id']),distances.get((n['id'],dest),999)))
                                   + (0 if n['kind']=='reactor' else 2) for n in depots),default=999)
                    if value!=baseline and order['fuel']+reserve>view['captain']['fuel']:
                        reason='return reserve'
                    frontier = dest not in known
                    terms.update(personality=p['curiosity']*(int(frontier)*2+1.2*int(dest in self.recon))-p['caution']*order['fuel']*.25,
                                 memory=-p['memory']*self.visits.get(dest,0),
                                 goal=p['goals'].get('discovery' if frontier else 'revisit',0),
                                 culture=self.culture.get('discovery' if frontier else 'revisit',0))
                    terms['goal']+=p['goals'].get('range',0)*order['ticks']
                elif value!=baseline:
                    reason='retain native mission recommendation'
            else:
                base = details['baseline']
                after = details['conditionalOutcomes'].get(value)
                if after and value!=baseline and (after['survival']<base['survival']-10 or after['security']<base['security']-15):
                    reason='forecast loss'
                stress = min(1,view['polity']['unrest']/30)
                terms.update(goal=p['goals'].get(k,0),culture=self.culture.get(k,0),
                             observation=stress*8 if k in ('relief','reform') else 0.,
                             personality=p['curiosity'] if k in ('research','recon') else
                             -p['caution']*2 if k in ('attack','raid','break') else 0.)
                if k=='recon':
                    terms['memory']=-3*p['memory']*int(order['i'] in self.recon)
                if k=='offer':
                    terms['memory']=p['memory']*self.reciprocity.get(order['j'],0)
                if k=='accept':
                    terms['memory']=p['memory']*self.offers.get(order['j'],0)
                if after:
                    terms['observation']+=max(-5,min(5,(after['survival']-base['survival'])*.25))
            scores.append(dict(value=value,terms=terms,score=round(sum(terms.values()),6),blocked=reason))
        # Retain a pass when no ship mission was recommended.
        if ship:
            scores.append(dict(value=None,score=0,terms={},blocked=None if baseline is None else 'active mission'))
        def best(ignore=None):
            return max((r for r in scores if not r['blocked']),
                       key=lambda r:(round(r['score']-r['terms'].get(ignore,0),6),r['value']==baseline))['value']
        chosen=best()
        evidence=dict(name=p['name'],culture=p['culture'],baseline=baseline,selected=chosen,
                      rationale=details.get('reason','SC29I institutional recommendation'),
                      without={k:best(k) for k in ('observation','memory','goal','culture','personality')},
                      options=scores)
        return chosen,dict(policy=POLICY,decision=evidence)

    def observe_partner(self, peer, established):
        # A now-legal break means a pact exists. A renewed offer opportunity
        # only tells us that our prior bid did not produce a lasting pact.
        old=self.reciprocity.get(peer,0)
        self.reciprocity[peer]=old*0.5+(2 if established else -2)

    def remember(self, slot, value):
        if slot['role']=='ruler':
            for a in slot['actions']:
                if a['kind'] in ('offer','break','accept'):
                    peer=a['order']['j']
                    if self.offers.pop(peer,None):
                        self.observe_partner(peer,a['kind']=='break')

        if value is None:
            return
        a=next(a for a in slot['actions'] if a['value']==value)
        k,o=a['kind'],a['order']
        if k=='offer':
            self.offers[o['j']]=self.offers.get(o['j'],0)+1
        elif k=='accept':
            self.offers.pop(o['j'],None)
        elif k=='recon':
            self.recon.add(o['i'])
        elif k=='travel':
            self.visits[o['target']]=self.visits.get(o['target'],0)+1
        self.history.append((slot['view']['clock'],slot['role'],k))
