import copy
import json
from collections import Counter
from game_projects.space_captain.tools import mcel_space_captain_calibrate as c


def view():
    return dict(polity={'id':0},captain={'fuel':4,'activity':None,'expedition':None},systems=[{'id':5,'owner':0,'kind':'capital','level':'surveyed','stock':{'food':3,'energy':2}}],contacts=[],legal=[{'kind':'travel','target':8,'fuel':1}])


def test_unknown_information_not_invented():
    v=view();v['systems'][0].pop('stock');f=c.actor_features(v)
    assert f['homeFood'] is None and f['homeEnergy'] is None


def test_gains_losses_operand_changes():
    v=view();w=copy.deepcopy(v);w['legal']=[{'kind':'travel','target':8,'fuel':2},{'kind':'survey','target':5}];w['systems'][0]['stock']['food']=0
    d=c.semantic_delta(v,w);assert d['gained']==['survey:5'] and d['lost']==[] and d['changedOperands']==['travel:8'];assert d['thresholds']==[dict(field='homeFood',before=3,after=0)]
    assert c.semantic_delta(w,v)['lost']==['survey:5']


def test_contact_and_discovery():
    v=view();w=copy.deepcopy(v);w['contacts']=[{'id':1}];w['systems'].append({'id':8,'level':'surveyed','kind':'reactor','owner':-1})
    d=c.semantic_delta(v,w);assert d['contactsGained']==['1'];assert any(x['field']=='kind' and x['after']=='reactor' for x in d['knowledgeChanges'])


def test_question_groups_preserve_unknown_and_choices():
    q=c.question_groups([{'kind':'travel','target':8},{'kind':'travel','target':9},{'kind':'unexpected','target':5}]);assert len(q[0]['alternatives'])==2;assert q[1]['family']=='unclassified:unexpected';assert all(x['interestingness'] is None for x in q)
    assert c.question_groups([c.WAIT],True)==[]


def test_information_support_and_conditioning():
    r=c.information({'captain':[(('a',),'travel'),(('a',),'travel'),(('b',),'survey'),(('b',),'survey')]})['captain'];assert r['entropyBits']==1 and r['conditionalEntropyBits']==0 and r['empiricalMutualInformationBits']==1 and r['episodes']==4
    assert c.entropy(Counter()) is None


def test_inventory_is_not_qualification(tmp_path):
    d=c.inventory(tmp_path);assert all(x['status']=='ANCHOR_ABSENT' for x in d.values());p=tmp_path/d['surface']['path'];p.parent.mkdir(parents=True);p.write_text('fixture');assert c.inventory(tmp_path)['surface']['status']=='PRESENT_UNQUALIFIED'


def test_capture_exact_native_protocol(tmp_path):
    s=dict(t=0,polities=[{'id':0}],actors=[],origins={'clock':0,'phase':'captains','captains':[]})
    e=copy.deepcopy(s);e['origins']['clock']=1
    v=view();w=copy.deepcopy(v);w['legal']=[];w['captain']['activity']={'kind':'travel'}
    receipt={'before':'a','after':'b','op':'origins-clock'};journal=[{'op':'origins-clock','args':{},'receipt':receipt}]
    class Native:
        def call(self,op,**kwargs):
            if op=='captain-legal':return {'stateHash':'a'}
            if op=='captain-view':return v if kwargs['state']==s else w
            return {'state':e,'stateHash':'b','receipt':receipt}
    data={'initial':s,'final':e,'journal':journal,'captain-decisions':[{'clock':0,'polity':0,'reason':'idle'}]}
    r=c.capture(Native(),data,[],tmp_path);assert r['frames']==2 and r['nativeReplayVerified']==1 and r['notableMoments']==2
    frames=[json.loads(x) for x in (tmp_path/'participant-frames.jsonl').read_text().splitlines()];assert frames[1]['delta']['lost']==['travel:8'];assert frames[0]['view']==v
