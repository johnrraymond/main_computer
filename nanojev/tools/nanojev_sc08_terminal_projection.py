"""Retrospective prefix-only terminal projection; fixed affix-blind suffix controls."""
import argparse,hashlib,json,statistics,subprocess,zipfile
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def need(x,m):
    if not x:raise ValueError(m)
class Study:
    def __init__(self,p):
        self.p=p;self.z=zipfile.ZipFile(p) if p.is_file() else None
        if self.z:
            roots=[n[:-9] for n in self.z.namelist() if n.endswith('/plan.json') and n.count('/')==1];need(len(roots)==1,'ZIP_ROOT');self.prefix=roots[0]
    def read(self,n):return json.loads((self.z.read(self.prefix+n) if self.z else (self.p/n).read_bytes()).decode('utf-8-sig'))
def vector(s,seat):
    rows={r['id']:{**{k:v for k,v in r.items() if k!='id' and isinstance(v,(int,float))},**{'stock.'+k:v for k,v in r['stocks'].items()}} for r in s['totals']};mine=rows[seat]
    return {'territorialScore':1. if s['winner']==seat else .5 if s['winner'] is None and seat in s['leaders'] else 0.,**{'absolute.'+k:v for k,v in mine.items()},**{'relative.'+k:v-statistics.mean(r[k] for j,r in rows.items() if j!=seat) for k,v in mine.items()}}
def project(study,lab,task_id=None,cuts=(0,9,18,27,36),methods=('wait','expected-utility')):
    p=study.read('plan.json');m=study.read('manifest.json');identity=study.read('head-identity.json');need(digest(p)==m['planHash'],'PLAN_DRIFT')
    for k in ('lab.js','policy.js','planning.js','../../decision.js','bridge'):
        f=lab/('foundry/competitive_authority.js' if k=='bridge' else k);need(hashlib.sha256(f.read_bytes()).hexdigest()==m['sources'][k],'SOURCE_DRIFT '+k)
    need(p['config']['turns']==1 and p['config']['mode']=='raw','ONLY_ONE_ROUND_RAW_SUPPORTED');rows=[]
    for task in p['tasks']:
        if task_id is not None and task['id']!=task_id:continue
        root='transitions/'+task['id']+'/'
        try:receipt=study.read(root+'complete.json')
        except (KeyError,FileNotFoundError):continue
        payload=receipt['payload'];need(digest(payload)==receipt['hash'] and payload['taskHash']==digest(task) and payload['planHash']==digest(p) and payload['headIdentity']==identity,'RECEIPT_DRIFT')
        for cohort,seed in enumerate(task['design']['gameSeeds']):
            for variant in ('base','mutant'):
                tag=f'c{cohort}-raw-{variant}';folder=root+'campaigns/'+tag+'/'
                forecasts=[]
                for cut in cuts:
                    state=None
                    if cut:
                        ck=study.read(folder+f'step-{cut:08d}.json');need(ck['step']==cut and ck['kind']=='action' and digest(ck['state'])==ck['stateDigest'],'PREFIX_DRIFT');state=ck['state']
                        need([a['p'] for a in state['actors']]==[i//6 for i in range(36)],'UNSUPPORTED_ACTOR_ORDER')
                    req={'seed':seed,'fixture':p['config']['fixture'],'cut':cut,'state':state,'methods':methods}
                    result=subprocess.run(['node',str(Path(__file__).with_name('sc08_terminal_projection.js')),str(lab)],input=json.dumps(req),text=True,encoding='utf-8',capture_output=True,check=True,timeout=180)
                    q=json.loads(result.stdout);forecasts.extend(q['results'])
                done=study.read(folder+'complete.json');actual=done['row'];need(digest(actual)==done['rowHash'] and actual['initialHash']==q['initialHash'] and actual['seed']==seed and actual['variant']==variant and actual['cohort']==cohort and actual['seat']==cohort%6,'REFERENCE_DRIFT')
                prev=None;counts=[0];times=[0.]
                for i in range(1,38):
                    ck=study.read(folder+f'step-{i:08d}.json');need(ck['step']==i and ck['binding']==done['binding'] and digest(ck['state'])==ck['stateDigest'] and (prev is None or ck['previousHash']==prev),'CHECKPOINT_DRIFT');prev=ck['stateDigest']
                    if ck['kind']=='action':
                        d=ck['receipt']['decision'];counts.append(counts[-1]+len(d['keys']));times.append(times[-1]+d['evaluationSeconds'])
                need(ck['kind']=='tick' and ck['summary']==actual['final'] and len(counts)==37,'FINAL_DRIFT');seat=actual['seat'];truth=vector(actual['final'],seat)
                need(truth=={'territorialScore':actual['score'],**{scope+'.'+k:v for scope,metrics in actual['fitnessVector'].items() for k,v in metrics.items()}},'FITNESS_DRIFT')
                for f in forecasts:rows.append({**f,'task':task['id'],'trajectory':task['trajectory'],'mutation':task['design']['mutation'],'cohort':cohort,'seed':seed,'variant':variant,'device':identity['device'],'seat':seat,'initialHash':actual['initialHash'],'enemyConditioningHashes':actual['enemyConditioningHashes'],'predicted':vector(f['final'],seat),'actual':truth,'prefixModelCalls':counts[f['cut']],'fullModelCalls':counts[-1],'prefixEvaluationSeconds':times[f['cut']],'fullEvaluationSeconds':times[-1]})
                print('PROJECTED',study.p.name,task['id'],tag,flush=True)
    return rows

def aggregate(rows):
    groups=defaultdict(dict)
    for r in rows:
        key=(r['task'],r['cohort'],r['cut'],r['method']);need(r['variant'] not in groups[key],'DUPLICATE');groups[key][r['variant']]=r
    pairs=[]
    for (task,cohort,cut,method),v in groups.items():
        need(set(v)=={'base','mutant'},'INCOMPLETE_PAIR');a,b=v['base'],v['mutant'];need(all(a.get(k)==b.get(k) for k in ('seed','device','seat','initialHash','enemyConditioningHashes','mutation')),'PAIR_DRIFT')
        actual={k:b['actual'][k]-a['actual'][k] for k in a['actual']};pred={k:b['predicted'][k]-a['predicted'][k] for k in a['predicted']}
        pairs.append({'task':task,'trajectory':a['trajectory'],'mutation':a['mutation'],'cohort':cohort,'device':a['device'],'cut':cut,'method':method,'actualDelta':actual,'predictedDelta':pred})
    summary=[]
    for cut in sorted({r['cut'] for r in pairs}):
        for method in sorted({r['method'] for r in pairs if r['cut']==cut}):
            selected=[r for r in pairs if r['cut']==cut and r['method']==method];metrics={}
            for k in selected[0]['actualDelta']:
                truth=[r['actualDelta'][k] for r in selected];pred=[r['predictedDelta'][k] for r in selected];nz=[i for i,v in enumerate(truth) if abs(v)>1e-9];err=[abs(a-b) for a,b in zip(truth,pred)]
                metrics[k]={'mae':statistics.mean(err),'maxError':max(err),'exact':sum(e<=1e-9 for e in err),'nonzeroTruth':len(nz),'nonzeroSignCorrect':sum(truth[i]*pred[i]>1e-18 and abs(pred[i])>1e-9 for i in nz),'falseNonzero':sum(abs(a)<=1e-9 and abs(b)>1e-9 for a,b in zip(truth,pred)),'zeroPredictionMAE':statistics.mean(abs(v) for v in truth)}
            summary.append({'cut':cut,'method':method,'pairs':len(selected),'metrics':metrics})
    return pairs,summary

def exact(a,b):
    return set(a)==set(b) and all(abs(a[k]-b[k])<=1e-9 for k in a)

def operating_points(rows,pairs):
    result=[]
    for method in sorted({r['method'] for r in rows}):
        w=[r for r in rows if r['method']==method];p=[r for r in pairs if r['method']==method]
        for label,cut in [(str(n),lambda r,n=n:r['cut']==n) for n in sorted({r['cut'] for r in w})]+[('focal-end',lambda r:r['cut']==6*(r['cohort']%6+1))]:
            ww=[r for r in w if cut(r)];pp=[r for r in p if cut(r)]
            if len(ww)!=len({(r['task'],r['cohort'],r['variant']) for r in w}):continue
            result.append({'method':method,'cut':label,'worlds':len(ww),'pairs':len(pp),'exactDifferentials':sum(exact(r['actualDelta'],r['predictedDelta']) for r in pp),'exactAbsoluteAndRelativeVectors':sum(exact(r['actual'],r['predicted']) for r in ww),'prefixModelCalls':sum(r['prefixModelCalls'] for r in ww),'fullModelCalls':sum(r['fullModelCalls'] for r in ww),'prefixEvaluationSeconds':sum(r['prefixEvaluationSeconds'] for r in ww),'fullEvaluationSeconds':sum(r['fullEvaluationSeconds'] for r in ww),'suffixArithmeticSeconds':sum(r['elapsedSeconds'] for r in ww)})
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--study',type=Path,nargs='+',required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--lab',type=Path,default=Path(__file__).resolve().parents[2]/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory');p.add_argument('--cuts',type=int,nargs='+',default=[0,6,9,12,18,27,36]);p.add_argument('--methods',nargs='+',choices=['wait','expected-utility'],default=['wait','expected-utility']);a=p.parse_args();need(all(0<=c<=36 for c in a.cuts) and len(set(a.cuts))==len(a.cuts),'INVALID_CUTS');a.root.mkdir(parents=True,exist_ok=True);rows=[]
    jobs=[]
    for path in a.study:
        s=Study(path)
        try:
            for task in s.read('plan.json')['tasks']:
                try:s.read('transitions/'+task['id']+'/complete.json')
                except (KeyError,FileNotFoundError):continue
                jobs.append((path,task['id']))
        finally:
            if s.z:s.z.close()
    def run(job):
        s=Study(job[0])
        try:return project(s,a.lab.resolve(),job[1],a.cuts,a.methods)
        finally:
            if s.z:s.z.close()
    need(bool(jobs),'NO_COMPLETED_TRANSITIONS')
    with ThreadPoolExecutor(max_workers=min(4,len(jobs))) as pool:
        for result in pool.map(run,jobs):rows.extend(result)
    pairs,summary=aggregate(rows);report={'schema':'sc08b.terminal-projection.v1','status':'COMPLETE','qualification':'RETROSPECTIVE_AFFIX_BLIND_SUFFIX_CONTROLS_NOT_MODEL_EQUIVALENCE','completedTransitions':len({r['task'] for r in rows}),'worlds':len({(r['task'],r['cohort'],r['variant']) for r in rows}),'modelEvaluations':0,'predictions':rows,'pairs':pairs,'summary':summary,'operatingPoints':operating_points(rows,pairs)};(a.root/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8');print('COMPLETE',a.root/'report.json')
if __name__=='__main__':main()
