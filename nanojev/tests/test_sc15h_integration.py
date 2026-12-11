import copy,json,os,subprocess,zipfile
from pathlib import Path
import pytest
from tools import nanojev_sc15h_acceptance as H
from tools import sc15b_executor as E

HERE=Path(__file__).resolve().parent
WAIT='wait:-1:-1::';A='route:0:1:energy:';B='route:1:2:ore:';C='route:0:2:energy:';CANCEL='cancel-route:0:1:energy:';O={'polity':0,'target':2}

def state():return {'t':0,'actors':[{'id':0,'p':0,'role':'commerce'}],'systems':[{'id':i,'owner':0} for i in range(3)],'routes':[],'acted':[],'metrics':{'invalid':0}}
def receipt(k):return {'key':k,'actor':0,'authority':'SC07AB','invariants':True,'before':'before','after':'after'}
def after(s,k):
    x=copy.deepcopy(s);x['acted']=[0];kind,i,j,g,_=k.split(':');i,j=int(i),int(j)
    if kind=='route':x['routes'].append({'actor':0,'i':i,'j':j,'g':g})
    if kind=='cancel-route':x['routes']=[r for r in x['routes'] if (r['i'],r['j'],r['g'])!=(i,j,g)]
    return x

def view(*keys):return {'keys':list(keys),'stateHash':'before'}
def chosen(s,mem,name,keys):
    r=receipt(keys[0]);v=view(*keys);x=after(s,keys[0]);d={'integrationMode':'strategic','bundleReview':{'objective':O,'review':None},'bundleChoice':{'name':name,'keys':keys}}
    return x,H.action_memory(mem,s,x,v,d,r,'guard')
def next_turn(s):return dict(s,t=s['t']+1,acted=[])

def test_authorize_continue_interrupt_redirect_cancel():
    s=state();s,m=chosen(s,H.empty_memory(),'undertake',[A,B]);record=m['undertakings']['0'];e=H.execution(record);assert e.cursor==1 and H.active_view(record)['pending']==[B]
    # Atomic choice interrupts, does not remove installed infrastructure.
    s=next_turn(s);x=after(s,WAIT);r=receipt(WAIT);d={'integrationMode':'strategic','bundleReview':{'objective':O,'review':None},'bundleChoice':None}
    m=H.action_memory(m,s,x,view(WAIT,B),d,r,'changed');old=H.execution(m['undertakings']['0']);assert old.status=='interrupted' and old.cursor==1 and E.route_present(x,0,0,1,'energy')
    s=next_turn(x);x,m=chosen(s,m,'redirect',[C]);e=H.execution(m['undertakings']['0']);assert e.cursor==2 and e.evidence[0]==old.evidence[0] and e.revision>old.revision
    s=next_turn(x);x,m=chosen(s,m,'reverse',[CANCEL]);e=H.execution(m['undertakings']['0']);assert e.status=='abandoned' and e.cursor==3 and not E.route_present(x,0,0,1,'energy') and E.route_present(x,0,0,2,'energy')

def test_deterministic_stage_requires_same_guard_and_receipt():
    s,m=chosen(state(),H.empty_memory(),'undertake',[A,B]);s=next_turn(s);x=after(s,B);d={'integrationMode':'continuation','bundleReview':{'guard':'guard','key':B,'review':None}}
    m2=H.action_memory(m,s,x,view(WAIT,B),d,receipt(B),'after-guard');assert H.execution(m2['undertakings']['0']).cursor==2
    assert H.execution(m['undertakings']['0']).cursor==1
    d['bundleReview']['guard']='bad'
    with pytest.raises(ValueError,match='CONTINUATION_NOT_AUTHORIZED'):H.action_memory(m,s,x,view(WAIT,B),d,receipt(B),'after-guard')

def test_defer_resume_and_abandon_preserves_installed_work():
    s,m=chosen(state(),H.empty_memory(),'undertake',[A,B]);s=next_turn(s);s,m=chosen(s,m,'defer',[WAIT,B]);e=H.execution(m['undertakings']['0']);assert e.status=='deferred' and e.cursor==1
    s=next_turn(s);s,m=chosen(s,m,'continue',[B]);e=H.execution(m['undertakings']['0']);assert e.status=='active' and e.cursor==2
    s=next_turn(s);s,m=chosen(s,m,'abandon',[WAIT]*4);e=H.execution(m['undertakings']['0']);assert e.status=='abandoned' and e.cursor==2 and len(s['routes'])==2

def test_atomic_wait_does_not_interrupt_completed_installation():
    s,m=chosen(state(),H.empty_memory(),'undertake',[A]);s=next_turn(s);x=after(s,WAIT);d={'integrationMode':'strategic','bundleReview':{'objective':O,'review':None},'bundleChoice':None};m=H.action_memory(m,s,x,view(WAIT),d,receipt(WAIT),'guard');assert H.execution(m['undertakings']['0']).status=='active'

def test_virtual_projection_never_enters_legal_vocabulary():
    d={'scores':[.1,.2,.3],'legalKeys':[WAIT,A,'undertaking:undertake:2'],'mapping':{'2':{'name':'undertake','keys':[A,B]}}};key,scores,choice=H.project(d,[WAIT,A]);assert key==A and scores==[.1,.3] and choice['keys']==[A,B]
    d['mapping']['2']['keys']=[C]
    with pytest.raises(ValueError,match='VIRTUAL_ORDER_LEAK'):H.project(d,[WAIT,A])

def test_cancellation_requires_actual_removal():
    s,m=chosen(state(),H.empty_memory(),'undertake',[A]);s=next_turn(s);record=m['undertakings']['0'];e=H.authorize(s,O,[CANCEL],record)
    with pytest.raises(ValueError,match='CANCELLATION_NOT_VERIFIED'):H.accept(e,s,view(CANCEL),dict(s,acted=[0]),receipt(CANCEL))

def test_archived_math_uses_original_score_and_rejects_inadequate_bundle():
    p=Path(os.environ.get('SC15H_SC15C_ARCHIVE',''))
    if not p.is_file():pytest.skip('set SC15H_SC15C_ARCHIVE')
    with zipfile.ZipFile(p) as z:d=json.loads(z.read('initial-valuation.json'))
    plan=d['atomicPlan'];f=d['bundle'][0];f=dict(f,keys=[f['first'],f['second']],name='undertake');spec={'mathOnly':True,'composition':'75-25','compositionControl':False,'neuralInfluence':0.,'neuralScoring':'wait-relative','width':5}
    score=H.score_plan(plan,[f],[17],spec,None);key,legal_scores,choice=H.project(score,plan['keys']);assert key=='route:13:12:energy:' and choice is None;assert H.values(score)['undertake']==pytest.approx(.6545817389404274)
    receipt={'integrationMode':'strategic','strategic':score,'bundleReview':{'forecasts':[f]},'scores':legal_scores,'bundleChoice':choice};H.verify_score(receipt,plan['keys'],[17],spec)
    receipt['scores'][0]+=1
    with pytest.raises(ValueError,match='PROJECTION_DRIFT'):H.verify_score(receipt,plan['keys'],[17],spec)

def test_native_archive_cache_and_preview_nomination(tmp_path):
    g=Path(os.environ.get('SC15H_SC15G_ARCHIVE',''));f=Path(os.environ.get('SC15H_SC15F_ARCHIVE',''))
    if not g.is_file() or not f.is_file():pytest.skip('set SC15H_SC15G_ARCHIVE and SC15H_SC15F_ARCHIVE')
    with zipfile.ZipFile(f) as z:(tmp_path/'native-lab.js').write_bytes(z.read('native-lab.js'))
    with zipfile.ZipFile(g) as z:
        for n in z.namelist():
            x=n.replace('\\','/');parts=x.split('/')
            if len(parts)==3 and parts[0] in ('pre-expansion','post-expansion') and parts[1]=='execution' and parts[2].startswith('step-') and parts[2].endswith('.json'):
                dest=tmp_path.joinpath(*parts);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(z.read(n))
    r=subprocess.run(['node',str(HERE/'sc15h_backend_fixture.js'),str(tmp_path/'native-lab.js'),str(tmp_path)],capture_output=True,text=True,timeout=90);assert r.returncode==0,r.stderr
    out=json.loads(r.stdout);assert out['parity']==16 and out['hits']>0 and out['previewNominations']==4
    print('SC15H OFFLINE',json.dumps(out))

def test_native_forecast_instrumentation_is_bounded_and_compiles():
    script="""const H=require('./tools/sc15h_integration.js'),fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');const src=fs.readFileSync('./tools/sc14b_network_trade.js','utf8');new vm.Script(H.instrument(src));assert.throws(()=>H.instrument(src.replace('function trace(h,id,key,variant,k,ids){','function trace(other){')));const keys=['wait','a','b'];const N={h:{L:{actions:()=>keys,key:k=>k}},trace(h,id,key,v,k,ids,seq,r){for(const wanted of seq)r.push({wanted,legal:!h.refuse||wanted!=='b',creditBefore:10,creditAfter:8});return {score:k?0.4:0.6};}};const a=H.forecast(N,[{},{}],0,keys,[],[{name:'continue',keys:['a','b']}])[0];assert(a.valid);assert.equal(a.score,0.45);assert.equal(a.receipts[0].length,2);assert(!H.forecast(N,[{},{refuse:true}],0,keys,[],[{name:'continue',keys:['a','b']}])[0].valid);assert.throws(()=>H.forecast(N,[{},{}],0,keys,[],[{name:'continue',keys:Array(5).fill('a')}]));"""
    p=subprocess.run(['node','-e',script],cwd=HERE.parent,capture_output=True,text=True,timeout=20);assert p.returncode==0,p.stderr

def test_atomic_control_delegates_unchanged(monkeypatch,tmp_path):
    calls=[];monkeypatch.setattr(H.A,'main',lambda args:calls.append(args) or 0)
    assert H.main(['--root',str(tmp_path),'--bundles','off','--neural-influence','5','--turns','3'])==0
    assert calls[0][calls[0].index('--neural-influence')+1]=='5.0' and calls[0][calls[0].index('--turns')+1]=='3'


def test_frontier_reuses_single_atomic_and_nominates_multiple_realizations():
    script=r"""const H=require('./tools/sc15h_integration.js'),assert=require('node:assert/strict');
const keys=['wait','a','b','c','d'],calls=[];const N={h:{L:{actions:()=>keys,key:k=>k}},trace(h,id,key,v,k,ids,seq,r){calls.push(seq);for(const wanted of seq)r.push({wanted,legal:true});return {score:0.5};}};
const plan={deep:[{index:0},{index:1}]},cs=[{name:'undertake',keys:['a']},{name:'undertake',keys:['b']},{name:'undertake',keys:['b']},{name:'undertake',keys:['c','d']},{name:'undertake',keys:['d']}];
const out=H.extendFrontier(N,[{},{}],0,keys,[],plan,cs,3);assert.deepEqual(out.baseIndices,[0,1]);assert.equal(out.reusedAtomic.length,1);assert.equal(out.reusedAtomic[0].atomicIndex,1);assert.equal(out.forecasts.length,3);assert.equal(out.forecasts[0].atomicIndex,2);assert(!('atomicIndex' in out.forecasts[1]));assert.equal(out.forecasts[2].atomicIndex,4);assert.equal(calls.length,6);assert.deepEqual(plan.deep,[{index:0},{index:1}]);
const capped=H.extendFrontier(N,[{},{}],0,keys,[],plan,cs,1);assert.equal(capped.forecasts.length,1);assert.equal(capped.reusedAtomic.length,1);"""
    p=subprocess.run(['node','-e',script],cwd=HERE.parent,capture_output=True,text=True,timeout=20);assert p.returncode==0,p.stderr


def test_recorded_atomic_promotion_preserves_frontier_and_scoring():
    p=Path(os.environ.get('SC15H_SMOKE_ARCHIVE',''))
    if not p.is_file():pytest.skip('set SC15H_SMOKE_ARCHIVE')
    with zipfile.ZipFile(p) as z:r=json.loads(z.read('pre-expansion.json'))['payload']
    a=r['atomic'];d=r['integrated'];f=copy.deepcopy(d['bundleReview']['forecasts'][0]);keys=a['legalKeys'];idx=keys.index(f['keys'][0]);assert len(f['keys'])==1 and idx not in a['nomination']['indices'];f['atomicIndex']=idx
    plan={'keys':keys,'short':a['shortScores'],'unassisted':a['unassistedTrajectories'],'rootFaculties':a['rootFaculties'],'rootLocalRunway':a['rootLocalRunway'],'localRunwayKeys':a['localRunwayKeys'],'tradeScreen':a['tradeScreen'],'selection':a['nomination'],'deep':a['finalists'],'observationHash':a['observationHash']}
    spec={'mathOnly':True,'composition':'75-25','compositionControl':False,'neuralInfluence':0.,'neuralScoring':'wait-relative','width':4}
    x=H.score_plan(plan,[f],[17],spec,None);assert x['legalKeys']==keys and not x['mapping'];assert x['atomicPromotions']==[idx] and x['finalists'][:-1]==a['finalists'];assert x['finalists'][-1]['index']==idx
    for i in a['eligibleFinalists']:assert x['scores'][i]==pytest.approx(a['scores'][i],abs=1e-12)
    key,scores,choice=H.project(x,keys);assert choice is None
    receipt={'integrationMode':'strategic','strategic':x,'bundleReview':{'forecasts':[f]},'scores':scores,'bundleChoice':choice};H.verify_score(receipt,keys,[17],spec)
    with pytest.raises(ValueError,match='DUPLICATE_ATOMIC_PROMOTION'):H.score_plan(plan,[f,f],[17],spec,None)
