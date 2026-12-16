"""Receipt-bound Holodeck scene briefs and a bounded local Worker inference adapter.

The agent chooses a presentation emphasis, not game facts or executable graphics.
The client-side local generator consumes the resulting finite scene specification.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from threading import Lock
import uuid

# action: (scene family, meaning); these describe the order, not an invented outcome.
ACTIONS = {
    'travel': ('transit', 'Departure is not arrival.'), 'survey': ('scan', 'Survey starts; discoveries require a later observation.'),
    'refuel': ('supply', 'Fuel replenishment supports subsequent travel.'), 'load-expedition': ('supply', 'Settlers and supplies are embarked, not yet deployed.'),
    'claim': ('settlement', 'A territorial claim is not a colony.'), 'colonize': ('settlement', 'The expedition establishes a settlement.'),
    'ship': ('transit', 'Supplies are transferred between systems.'), 'route': ('transit', 'A recurring logistics route is established.'),
    'cancel-route': ('transit', 'The recurring connection is discontinued.'), 'move': ('transit', 'Fleet redeployment changes its operational position.'),
    'attack': ('combat', 'An attack order commits military action; its effects are recorded separately.'), 'raid': ('combat', 'A raid order commits military action; its effects are recorded separately.'),
    'escort': ('combat', 'An escort order provides protection.'), 'recruit': ('combat', 'Recruitment strengthens fleet capacity.'),
    'expand': ('industry', 'Expansion invests in productive capacity.'), 'repair': ('industry', 'Repairs address infrastructure damage.'), 'relief': ('supply', 'Relief directs resources toward population needs.'),
    'recon': ('scan', 'Reconnaissance seeks information, not ownership.'), 'decoy': ('scan', 'A decoy is an intelligence operation, not a confirmed enemy contact.'),
    'offer': ('diplomacy', 'A pact offer does not establish a pact.'), 'accept': ('diplomacy', 'Acceptance is distinct from a mere offer.'), 'break': ('diplomacy', 'An agreement is ended.'),
    'trade': ('diplomacy', 'A trade proposal is not a completed exchange.'), 'accept-trade': ('diplomacy', 'A trade acceptance is distinct from its proposal.'),
    'grant': ('government', 'Resources are assigned to an institution.'), 'mandate': ('government', 'An institutional objective is issued.'), 'honor': ('government', 'An institution honors a mandate.'), 'refuse': ('government', 'An institution refuses a mandate.'), 'reform': ('government', 'A government reform is undertaken.'), 'research': ('industry', 'Research invests in future capability.'),
    'arrival': ('transit', 'Travel completed at the recorded destination.'), 'survey-complete': ('scan', 'The recorded survey activity completed.'),
}
CAMERAS = ('wide', 'detail')
FOCUSES = ('action', 'location', 'meaning')


def briefs(frame, perspective=None):
    """Read-only projection. Fog-on deliberately excludes foreign actions and hidden state."""
    e = frame.get('event') or {}; s = frame['state']; kind = frame['kind']; records = []
    if kind == 'captain-command':
        a = e.get('action') or {}; k = a.get('kind'); records = [(k, e.get('polity'), e.get('fromSystem') if k == 'travel' else None, a.get('target'), a)]
    elif kind == 'action':
        a = e.get('order') or {}; k = a.get('k'); family = ACTIONS.get(k, ('', ''))[0]
        records = [(k, e.get('polity'), a.get('i') if family == 'transit' or k in ('attack','raid') else None, a.get('j') if family == 'transit' or k in ('attack','raid') else a.get('i') if family not in ('government','diplomacy') else None, a)]
    elif kind == 'origins-clock':
        records = [('arrival' if a['kind']=='travel' else 'survey-complete', a['polity'], None, a['systemId'], {}) for a in frame.get('completedActivities',[]) if a['kind'] in ('travel','survey')]
    result = []
    knowledge = next((k for k in frame.get('knowledge',[]) if k['polity']==perspective),{})
    def location(i):
        if not isinstance(i,int) or isinstance(i,bool) or i<0:return None
        if perspective is not None:
            observed=next((n for n in knowledge.get('systems',[]) if n['id']==i),{})
            return observed.get('name') or f'System {i}'
        return next((n.get('name') or f'System {i}' for n in s['systems'] if n['id']==i),None)
    for i,(k,p,source,target,a) in enumerate(records):
        if k not in ACTIONS or (perspective is not None and p!=perspective):continue
        family,meaning=ACTIONS[k]
        facts={'action':k,'actor':next((v['name'] for v in s['polities'] if v['id']==p),'Unknown civilization'), 'source':location(source),'target':location(target),'clock':s.get('origins',{}).get('clock'),'round':s.get('t')}
        for field in ('amount','ticks','fuel','g'):
            v=a.get(field)
            if type(v) is int or (field=='g' and isinstance(v,str) and v in ('ore','food','energy','parts','equipment')):facts[field]=v
        if family=='diplomacy' and k in ('offer','accept','break'):
            partner=a.get('j'); contacts=knowledge.get('contacts',[]) if perspective is not None else s['polities']
            facts['partner']=next((v.get('name') or 'Known contact' for v in contacts if v['id']==partner),'Other civilization')
        # Show actual scalar deltas only, not inferred causal outcomes. In fog mode
        # only the captain's own committed order parameters are projected; native
        # global diff paths are intentionally not inspected for hidden quantities.
        effects=[]
        if perspective is None and kind in ('action','captain-command'):
            for change in frame.get('changes',[]):
                path=change.get('path',[]);before=change.get('before');after=change.get('after')
                if len(path)<3 or type(before) not in (int,float) or type(after) not in (int,float):continue
                if path[0]=='systems' and path[1] in (source,target):
                    entity=location(path[1])
                elif path[:2]==['origins','captains'] and len(path)>=4 and path[2]==p:
                    entity=facts['actor']+' captain'
                elif path[0]=='polities' and path[1]==p:
                    entity=facts['actor']
                else:continue
                field=' / '.join(str(x) for x in (path[3:] if path[:2]==['origins','captains'] else path[2:]))
                effects.append({'entity':entity,'field':field,'before':before,'after':after})
                if len(effects)==8:break
        b={'effects':effects,'step':frame['step'],'event':i,'perspective':perspective,'family':family,'facts':facts,'meaning':meaning,'receipt':e.get('receipt',{}).get('after')}
        b['id']=hashlib.sha256(json.dumps(b,sort_keys=True,ensure_ascii=True).encode()).hexdigest();result.append(b)
    return result


def scene(brief, refinement=None):
    return {'brief':brief,'camera':(refinement or {}).get('camera','wide'),'focus':(refinement or {}).get('focus','action'), 'source':'agent-refined' if refinement else 'native-local', 'model':(refinement or {}).get('model')}


def validate_choice(raw):
    if not isinstance(raw,str) or len(raw)>2048:raise ValueError('Invalid agent result size')
    text=raw.strip()
    if text.startswith('```json\n') and text.endswith('```'):text=text[8:-3].strip()
    def unique(pairs):
        out={}
        for key,value in pairs:
            if key in out:raise ValueError('Duplicate agent key')
            out[key]=value
        return out
    val=json.loads(text,object_pairs_hook=unique)
    if not isinstance(val,dict) or set(val)!= {'camera','focus'} or val['camera'] not in CAMERAS or val['focus'] not in FOCUSES:raise ValueError('Agent returned an unsupported scene choice')
    return val


class LocalHolodeckAgent:
    """One isolated local Worker call per requested brief; no tools or paid dispatch."""
    def __init__(self, root:Path, folder:Path, infer=None):
        self.root=root;self.folder=folder;self.infer=infer or self.worker;self.lock=Lock();self.cache={}
    def refine(self,brief):
        if not self.lock.acquire(blocking=False):raise RuntimeError('Holodeck agent is already refining a scene')
        try:
            if brief['id'] in self.cache:return self.cache[brief['id']]
            prompt=('You are the Space Captain Holodeck presentation agent. Select the clearest view for this committed native event. '
                    'The local generator owns the graphics. Choose wide for spatial relationships, detail for local operations; choose action, location, or meaning for the most important emphasis. '
                    'Return exactly JSON {"camera":"wide|detail","focus":"action|location|meaning"} with one allowed value per key. '
                    'Do not add facts, objects, commands, or outcomes. Native brief: '+json.dumps(brief,ensure_ascii=True))
            raw,model=self.infer(prompt);choice=validate_choice(raw);choice['model']=model
            result=scene(brief,choice)
            self.folder.mkdir(parents=True,exist_ok=True)
            (self.folder/(brief['id']+'.json')).write_text(json.dumps({'prompt':prompt,'result':result},indent=2),encoding='utf-8')
            self.cache[brief['id']]=result
            return result
        finally:self.lock.release()
    def worker(self,prompt):
        from main_computer.config import MainComputerConfig
        cfg=MainComputerConfig.from_env();run=uuid.uuid4().hex;self.folder.mkdir(parents=True,exist_ok=True)
        workspace=self.folder/'workspace';workspace.mkdir(exist_ok=True)
        command={'mode':'worker_live_session_chat_completion','run_id':run,'source':prompt,'messages':[{'role':'user','content':prompt}], 'config':{'workspace':str(workspace),'provider':'ollama','model':cfg.model,'ollama_base_url':'http://127.0.0.1:11434','ollama_timeout_s':120},'think':False,'max_output_tokens':256}
        proc=subprocess.run([sys.executable,'-u','-m','main_computer.chat_ai_subprocess','--worker','--log-file',str(self.folder/(run+'.log'))],input=(json.dumps(command)+'\n').encode(),capture_output=True,cwd=self.root,timeout=150,check=False)
        (self.folder/(run+'.stdout.jsonl')).write_bytes(proc.stdout);(self.folder/(run+'.stderr.log')).write_bytes(proc.stderr)
        frames=[]
        for line in proc.stdout.decode('utf-8',errors='replace').splitlines():
            try:v=json.loads(line)
            except ValueError:continue
            if isinstance(v,dict) and v.get('type')=='result' and v.get('run_id')==run:frames.append(v)
        if proc.returncode or not frames or any(f.get('ok') is not True or f.get('payload')!=frames[0].get('payload') for f in frames):raise RuntimeError('Local Worker did not return an unambiguous successful result')
        r=frames[0]['payload']['response']
        if r.get('model')!=cfg.model or r.get('provider')!='ollama' or r.get('metadata',{}).get('done_reason')!='stop':raise RuntimeError('Local Worker model or completion mismatch')
        return r.get('content'),r['model']
