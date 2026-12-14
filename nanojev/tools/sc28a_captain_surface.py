"""Experimental captain port and observation journal; native game law is unchanged."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess


def project(initial):
    p=subprocess.run(['node',str(Path(__file__).with_name('sc28a_astrometric_adapter.js'))],input=json.dumps(initial),text=True,encoding='utf-8',capture_output=True,check=True)
    return json.loads(p.stdout)


class Abstain:
    """The future captain AI implements this interface. No inference or fallback."""
    def review(self,context):
        return None


class Fixture:
    """Deliberately artificial, exercises authority; NOT captain intelligence."""
    def review(self,context):
        return next((k for k in context['allowedKeys'] if k!=context['proposedKey']),None)


def changed(before,after,path=()):
    if before==after:return []
    if isinstance(before,dict) and isinstance(after,dict):
        return [v for k in sorted(before.keys()|after.keys()) for v in changed(before.get(k),after.get(k),path+(k,))]
    if isinstance(before,list) and isinstance(after,list) and len(before)==len(after):
        return [v for i,(a,b) in enumerate(zip(before,after)) for v in changed(a,b,path+(i,))]
    return [dict(path=list(path),before=before,after=after)]


class Surface:
    def __init__(self,folder,map_data,*,provider=None,employ=False,publish=None):
        self.folder=folder;self.map=map_data;self.provider=provider if provider is not None else Abstain();self.employ=employ;self.publish=publish
        self.captains={};self.frames=[];self.vetoes=[];self.pending=None;self.previous=None

    def start(self,state,*,captain_metadata=None):
        self.previous=deepcopy(state)
        if self.employ:
            for polity in state['polities']:
                p=polity['id'];home=next(n['id'] for n in state['systems'] if n['owner']==p and n['kind']=='capital')
                self.captains[p]=dict(id=f'captain-{p}',polity=p,systemId=home,lastVetoTurn=None,
                    activity=dict(kind='fixture-duty',status='occupied',startedTurn=state['t'],untilTurn=state['t']+2,systemId=home,simulated=True) if isinstance(self.provider,Fixture) else dict(kind='none',status='idle',systemId=home,simulated=True))
        for p,metadata in (captain_metadata or {}).items():
            if p not in self.captains:raise ValueError('Unknown captain metadata polity')
            if set(metadata)-{'controller','preferenceId','preferences'}:raise ValueError('Captain metadata cannot change authority')
            self.captains[p].update(deepcopy(metadata))
        self._emit(dict(kind='initial',state=deepcopy(state),captains=deepcopy(list(self.captains.values())),changes=[]))

    def review(self,state,actor,view,proposed,allowed,observe):
        p=state['actors'][actor]['p'];c=self.captains.get(p);turn=state['t'];self.pending=None
        if c is None or c['lastVetoTurn']==turn:return proposed
        allowed=list(allowed)
        if proposed not in allowed:raise ValueError('SC28A_PROPOSAL_NOT_ELIGIBLE')
        # No omniscient state or planner scores enter the captain provider.
        context=dict(schema='sc28a.captain-review.v1',turn=turn,captain=deepcopy(c),actor=actor,
                     proposedKey=proposed,allowedKeys=allowed.copy(),observation=deepcopy(observe()))
        substitute=self.provider.review(context)
        if substitute is None or substitute==proposed:return proposed
        if not isinstance(substitute,str) or substitute not in allowed or substitute not in view['keys']:
            raise ValueError('SC28A_CAPTAIN_ILLEGAL_SUBSTITUTION')
        self.pending=dict(kind='captain-veto',captainId=c['id'],polity=p,turn=turn,actor=actor,proposedKey=proposed,substituteKey=substitute)
        return substitute

    def committed(self,record,state,*,view=None,proposed=None):
        event=deepcopy(record);extra=[]
        if record['kind']=='action':
            event['polity']=state['actors'][record['actor']]['p'];event['proposedKey']=proposed
            event['order']=deepcopy(view['orders'][view['keys'].index(record['key'])])
            if self.pending is not None:
                v=self.pending;assert v['actor']==record['actor'] and v['substituteKey']==record['key']
                self.captains[v['polity']]['lastVetoTurn']=v['turn'];self.vetoes.append(v);extra.append(v);self.pending=None
        else:
            for c in self.captains.values():
                a=c['activity']
                if a['status']=='occupied' and state['t']>=a['untilTurn']:
                    a['status']='completed';extra.append(dict(kind='captain-activity-complete',captainId=c['id'],systemId=c['systemId'],turn=state['t'],simulated=True))
        self._emit(dict(kind=record['kind'],event=event,captainEvents=deepcopy(extra),state=deepcopy(state),captains=deepcopy(list(self.captains.values())),changes=changed(self.previous,state)))
        self.previous=deepcopy(state)

    def _emit(self,frame):
        frame['step']=len(self.frames);self.frames.append(frame)
        with (self.folder/'surface.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(frame,allow_nan=False,separators=(',',':'))+'\n')
        if self.publish:self.publish(frame)

    def finish(self):
        assert len({(v['polity'],v['turn']) for v in self.vetoes})==len(self.vetoes),'SC28A_VETO_QUOTA'
        (self.folder/'captain-registry.json').write_text(json.dumps(list(self.captains.values()),indent=2,allow_nan=False)+'\n',encoding='utf-8')
        (self.folder/'vetoes.json').write_text(json.dumps(self.vetoes,indent=2,allow_nan=False)+'\n',encoding='utf-8')
        return dict(provider=type(self.provider).__name__,captains=len(self.captains),vetoes=len(self.vetoes),frames=len(self.frames),activitySimulationOnly=True,realTimeCaptainAI=False)
