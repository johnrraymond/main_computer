import json
from game_projects.space_captain.tools import mcel_space_captain_semantic_mine as m


def fixture(folder):
    folder.mkdir()
    q={'kind':'travel','family':'exploration','question':'Where next?','alternatives':[{'kind':'travel','target':1}]}
    def frame(f,clock,qs,delta,decision=None):
        return dict(frame=f,clock=clock,polity=0,stateHash=str(f),questions=qs,delta=delta,features={'fuel':4,'homeFood':None,'homeEnergy':2},decision=decision,selectedExactViewMatch=True)
    frames=[frame(0,0,[q],None),frame(1,0,[dict(q,alternatives=[{'kind':'travel','target':2}])],{'changedOperands':['travel:1']}),frame(2,1,[],{'lost':['travel:1']}),frame(3,2,[q],{'gained':['travel:1']},{'selected':q['alternatives'][0]})]
    inst=[dict(frame=2,clock=1,polity=0,stateHash='2',actor=1,role='industry',nativeLegal={'keys':[m.WAIT,'expand:0:-1::']},recordedDecision={'selected':m.WAIT,'ranking':{'selected':m.WAIT},'conditionalOutcomes':{m.WAIT:{}}},questions=[dict(kind='expand',family='unclassified:expand',question='Expand?',alternatives=['expand:0:-1::'])],candidates=[dict(key='expand:0:-1::',ranked=False,rankFeasible=None,forecastPresent=False)],flags=['NO_RANKED_NONWAIT'])]
    for name,rows in [('participant-frames',frames),('institution-opportunities',inst)]: (folder/(name+'.jsonl')).write_text(''.join(json.dumps(r)+'\n' for r in rows))
    for name,rows in [('captain-decision-episodes',[{'clock':2,'polity':0,'selected':q['alternatives'][0]}]),('notable-moments',[{'elapsedClocks':None},{'elapsedClocks':1}]),('capability-windows',[]),('unresolved-questions',[dict(clock=1,frame=2,polity=0,actor=1,kind='institution-feasibility',question='Why no rank?',flags=['NO_RANKED_NONWAIT'])])]: m.save(folder/(name+'.json'),rows)
    return dict(seed=7,frames=4,participantFrames=4,institutionOpportunities=1,notableMoments=2,capabilityWindows=0,unresolvedQuestionRecords=1,committedCaptainEpisodes=1,idleCaptainEpisodes=0)


def test_episode_consolidates_repeated_frames(tmp_path):
    f=tmp_path/'campaign'; meta=fixture(f); g=m.Graph(); r=m.mine(f,meta,g); e=r['questionEpisodes']; assert len(e)==2 and e[0]['exposures']==2 and e[0]['elapsedClocks']==1 and len(e[0]['operandChanges'])==1; assert e[1]['rightCensored'] and e[1]['selectedFrames']==[3]


def test_native_rank_and_unknown_information(tmp_path):
    f=tmp_path/'campaign'; meta=fixture(f); g=m.Graph(); r=m.mine(f,meta,g); assert r['candidateCoverage']==[dict(role='industry',kind='expand',ranking='not_ranked',forecast=False,count=1)]; nodes=g.output()['nodes']; assert any(n['id']=='workspace-candidate:unclassified:expand' for n in nodes); assert not any(n['id']=='information-field:homeFood' for n in nodes)


def test_no_observer_truth_or_causal_claim(tmp_path):
    f=tmp_path/'campaign'; meta=fixture(f); g=m.Graph(); r=m.mine(f,meta,g); assert r['unresolvedSeries'][0]['resolution']=='unobserved'; assert all(e['evidenceClass']!='causal' for e in g.output()['edges']); req=m.requirements(g.output(),[r],[]); assert all(x['qualification'] is None for x in req['requirements'])


def test_information_support():
    a=m.association([('a','1'),('a','1'),('b','2'),('b','2')]); assert a['mutualInformationBits']==1 and a['n']==4 and a['singletonCells']==0; assert m.association([])['mutualInformationBits'] is None; assert m.association([('a','1')])['degenerate']


def test_invalid_counts_fail(tmp_path):
    import pytest
    f=tmp_path/'campaign'; meta=fixture(f); meta['participantFrames']=5
    with pytest.raises(ValueError,match='count mismatch'): m.mine(f,meta,m.Graph())


def test_cli_end_to_end(tmp_path):
    root=tmp_path/'input'; root.mkdir(); meta=fixture(root/'campaign'); meta.update(folder='campaign',journalDigest='fixture'); m.save(root/'report.json',dict(schema='sc29j2.semantic-calibration.v1',status='CALIBRATION_CAPTURE_COMPLETE',runs=[meta])); m.save(root/'repository-anchors.json',{}); out=tmp_path/'out'; m.main(['--source',str(root),'--output',str(out)]); r=m.read(out/'report.json'); assert r['status']=='SEMANTIC_MINING_COMPLETE' and r['distinctSeeds']==[7] and not r['humanUsabilityQualified']; assert (out/'scope-comparison.json').exists()
