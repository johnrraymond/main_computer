"""AI18F: express only the frozen integrated G1 faculty on 32 fresh allocation cases.
No G2 prediction, other adapters, new training, conditioning, or game audit.
"""
from __future__ import annotations
import argparse
import collections
import contextlib
import os
import random
import statistics
from pathlib import Path
from types import SimpleNamespace

from tools import nanojev_ai18 as Q
from tools import nanojev_ai18_native as N

COUNT = 32
SEED = 1815026
SCHEMA = 'nanojev.ai18f.integrated-g1-expression.v1'
ROUTES = ('0114_full', '0115_selected', 'original_frozen')
SPEC = {'id': 'semantic', 'type': 'integrated-g1-object-only'}
FAMILY = 'semantic/object_reconstruction'
DEFAULT = Q.REPORTS / 'nanojev_ai18' / 'AI18F-integrated-G1'


def make_deck(excluded, allocation, words):
    """Same allocation author contract as AI15 object_reconstruction; no answers from a model."""
    seen = set(excluded)
    public, answers = [], []
    for i in range(COUNT * 100):
        high = len(public) % 2
        rng = random.Random(Q.seeded(SEED, 'object_reconstruction', i, high))
        names = [f'{w} {rng.randint(1000,9999)}' for w in rng.sample(list(words), 4 if high else 2)]
        row = allocation(rng, 'challenge', i, names_override=names)
        prompt = row['prompt']; h = Q.ph(prompt)
        if h in seen:
            continue
        objects = [[*n['span'], n['kind']] for n in row['graph']['nodes'] if 'span' in n]
        Q.need(objects and len({tuple(x) for x in objects}) == len(objects), 'G1_GOLD_DUPLICATE')
        Q.need(all(0 <= x[0] < x[1] <= len(prompt) for x in objects), 'G1_GOLD_COORDINATES')
        public.append(dict(id=h, prompt_sha256=h, prompt=prompt, population='semantic', family='object_reconstruction', complexity=high, group=h, split='screen'))
        answers.append(dict(id=h, objects=sorted(objects)))
        seen.add(h)
        if len(public) == COUNT:
            break
    Q.need(len(public) == COUNT, 'G1_DECK_EXHAUSTED')
    return public, answers


def collect_hashes(value, out):
    """Read historical prompt manifests only, not predictions or answer files."""
    if isinstance(value, dict):
        if isinstance(value.get('prompt'), str):
            out.add(Q.ph(value['prompt']))
        if isinstance(value.get('prompt_sha256'), str):
            out.add(value['prompt_sha256'])
        for v in value.values():
            if isinstance(v, (dict, list)):
                collect_hashes(v, out)
    elif isinstance(value, list):
        for v in value:
            collect_hashes(v, out)


def exclusion_set(root, reports, native_known):
    seen = set(native_known); sources = []
    paths = set(root.rglob('prompts.json')) | set(root.rglob('cohort-seal.json'))
    paths.update(p for p in (reports/'nanojev_ai18').glob('*/deck.json'))
    for folder in ('nanojev_ai15', 'nanojev_ai16'):
        paths.update((reports/folder).glob('*/plan.json'))
    # Public seals from the original G1 certification lineage.
    paths.update(p for p in (root/'g1-semantic-fuzz-0110').glob('*/seal.jsonl'))
    for p in sorted(paths):
        if p.suffix == '.jsonl':
            import json
            with p.open(encoding='utf-8-sig') as f:
                for line in f:
                    if line.strip(): collect_hashes(json.loads(line), seen)
        else:
            collect_hashes(Q.read(p), seen)
        sources.append(dict(path=str(p), sha256=Q.sha(p)))
    return seen, sources


def source_fingerprint():
    # Preserve original historical implementations. Bind the actual source tree
    # to a resume, including the existing native helper and author corpus.
    paths = [Path(__file__), Q.HERE/'tools'/'nanojev_ai18.py', Q.HERE/'tools'/'nanojev_ai18_native.py', Q.HERE/'tools'/'nanojev_ai15_native.py', Q.HERE/'tools'/'nanojev_ai15.py']
    paths += sorted((Q.HERE/'tools').glob('nanojev_gamer_v1_*.py'))
    return {p.name: Q.sha(p) for p in paths}


def prepare(root, device, semantic_root, known, sources):
    from tools import nanojev_gamer_v1_graph_corpus as C
    cfg = dict(schema=SCHEMA, device=device, semanticRoot=str(semantic_root), seed=SEED, count=COUNT, bindings=[SPEC], sources=source_fingerprint(), trainingSteps=0, productionAdmitted=False)
    if (root/'plan.json').exists():
        plan = Q.read(root/'plan.json'); public = Q.read(root/'prompts.json')
        Q.need(all(plan[k] == v for k,v in cfg.items()), 'G1_RESUME_SOURCE_DRIFT')
        Q.need(plan['promptsSHA256'] == Q.digest(public) and len(public) == COUNT, 'G1_PROMPT_DRIFT')
        return plan, public
    public, answers = make_deck(known, C.allocation, C.CHALLENGE_WORDS)
    plan = dict(cfg, promptsSHA256=Q.digest(public), answersSHA256=Q.digest(answers), excludedPromptCount=len(known), exclusionSources=sources, counts={'screen':COUNT,'confirm':0}, screenCellUpperBound=COUNT)
    Q.seal(root/'prompts.json', public); Q.seal(root/'answers.SECRET.json', answers); Q.seal(root/'plan.json', plan)
    return plan, public


@contextlib.contextmanager
def open_g1(a, I, x, public):
    """The G1 prefix of the original AI15 semantic loader, with its frozen provenance.
    No G2 networks are instantiated. I.setup still verifies historical lineage.
    """
    from safetensors.torch import load_file
    from tools import nanojev_ai15_native as A
    torch = A.torch_admit(a)
    fresh = [dict(case_id=c['id'],base_id=c['id'],family=c['family'],mode='AI18F',cohort='fresh_object_only',prompt=c['prompt'],prompt_sha256=c['prompt_sha256']) for c in public]
    model,tok,comp,ctrl,S,sig,lin = I.T.load(str(a.semantic_root), {'ai18f':fresh}, a.device)
    Q.need(sig == x[3][0][-1]['frozen_g1'], 'G1_FROZEN_LINEAGE_DRIFT')
    A.check_tokenizer(tok,A.tok_signature(A.reference_tokenizer()))
    readers = {}; folder = x[3][0][0]; pinned = x[3][0][-1]['parent_0114_identity']['checkpoints']
    for arm in I.f.ARMS:
        ck = folder/arm/'selected.safetensors'
        Q.need(Q.sha(ck) == pinned[arm], 'G1_CHECKPOINT_DRIFT '+arm)
        _,ls,kind = I.m.ARMS[arm]
        net = I.m.Reader(comp.head,ls,kind).to(a.device)
        net.load_state_dict(load_file(str(ck)),strict=True)
        readers[arm] = net.eval().requires_grad_(False)
    identity = dict(prior=x[-1],frozen_g1=sig,reference_lineage=lin,reader_sha256=pinned,tokenizer=A.tok_signature(tok),device=a.device,torch=torch.__version__,routes=list(ROUTES),native_readout='0114/0115 G1 only, original coordinates')
    def predict(c):
        Q.need(set(c)=={'prompt','id'}, 'G1_PUBLIC_INPUT_CONTRACT')
        p = I.B.prepare_prompt(tok,c['prompt'])
        ori=I.m.capture(model,p,None,a.device); ref=I.m.capture(model,p,S,a.device)
        states={f'original_{k}':v for k,v in ori.items()}; states.update({f'S_{k}':v for k,v in ref.items() if k!=0})
        return extract_g1(I,comp,readers,states,p,x[3][1],a.device,torch)
    try:
        yield identity,predict
    finally:
        Q.need(all(not p.requires_grad and p.grad is None for n in [model,comp.head,ctrl,*readers.values()] for p in n.parameters()), 'G1_TRAINING_DETECTED')


def extract_g1(I,comp,readers,states,p,policy,device,torch):
    # Same frozen reader capture and object policies as I.g1_extract and
    # lab.endpoint_views. Omit the token assignments needed only by G2.
    ev={}
    for arm,net in readers.items():
        src,ls,_=I.m.ARMS[arm]
        hs=[states[f'{src}_{k}'].to(device,dtype=torch.float32) for k in ls]
        ev[arm]=I.capture_probe_reader(comp,net,p,hs)
    original=I.f.objects([s['object'] for s in ev[I.f.BASE]['selected']])
    full,_=I.G.predict_objects(p['prompt'],ev,I.lab.BASE_SPEC)
    selected,_=I.G.predict_objects(p['prompt'],ev,policy)
    return dict(routes={k:I.f.sorted_objects(o) for k,o in [('0114_full',full),('0115_selected',selected),('original_frozen',original)]},decoderErrors={k:v['decode_error'] for k,v in ev.items() if v['decode_error']})


def run_predictions(root, plan, public, opener):
    cache=Q.Cache(root/'predictions.sqlite3',COUNT)
    try:
        with contextlib.ExitStack() as stack:
            with N.activity('AI18F','load-frozen-G1'):
                identity,predict=stack.enter_context(opener())
            Q.seal(root/'native-identity.json', identity)
            rows=[]
            for i,c in enumerate(public):
                def call(c=c,i=i):
                    with N.activity('AI18F',f'{i+1}/{COUNT}','G1-object-only'):
                        return predict(dict(prompt=c['prompt'],id=c['id']))
                r=cache.get([Q.digest(plan),'semantic',Q.digest(identity),c['id'],'neutral'],call)
                Q.need(set(r['result']['routes'])==set(ROUTES),'G1_ROUTE_COVERAGE')
                rows.append(dict(id=c['id'],result=r['result'],seconds=r['seconds']))
                Q.log('AI18F',i+1,COUNT,'newCells',cache.calls,'cacheHits',cache.hits)
        Q.seal(root/'predictions.json',dict(planSHA256=Q.digest(plan),identitySHA256=Q.digest(identity),rows=rows,rowsSHA256=Q.digest(rows)))
        return identity,rows
    finally:
        cache.close()


def object_set(values,prompt):
    Q.need(isinstance(values,list),'G1_OBJECT_LIST')
    out=set()
    for v in values:
        Q.need(isinstance(v,(list,tuple)) and len(v)==3,'G1_OBJECT_SHAPE')
        a,b,k=v
        Q.need(type(a) is int and type(b) is int and 0<=a<b<=len(prompt) and isinstance(k,str) and bool(k),'G1_OBJECT_SPAN')
        out.add((a,b,k))
    Q.need(len(out)==len(values),'G1_DUPLICATE_OBJECT')
    return out


def score_routes(public,answers,rows):
    Q.need(len(public)==len(answers)==len(rows)==COUNT,'G1_INCOMPLETE_COHORT')
    Q.need([c['id'] for c in public]==[c['id'] for c in answers]==[r['id'] for r in rows],'G1_CASE_ALIGNMENT')
    Q.need(len({c['id'] for c in public})==COUNT,'G1_DUPLICATE_CASE')
    result={}
    for route in ROUTES:
        tp=fp=fn=valid=correct=0; f1=[]; details=[]
        for c,a,r in zip(public,answers,rows):
            gold=object_set(a['objects'],c['prompt']); error=None
            try: pred=object_set(r['result']['routes'][route],c['prompt']); valid+=1
            except (ValueError,TypeError,KeyError) as exc: pred=set();error=str(exc)
            t=len(gold&pred); f=len(pred-gold); n=len(gold-pred); ok=error is None and pred==gold
            tp+=t;fp+=f;fn+=n;correct+=ok
            f1.append(2*t/(2*t+f+n) if 2*t+f+n else 1.)
            details.append(dict(id=c['id'],correct=ok,tp=t,fp=f,fn=n,invalid=error))
        macro=statistics.mean(f1);micro=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 1.
        # Retention threshold is the existing AI18E research threshold, not production certification.
        retain=valid==COUNT and macro>=.95
        result[route]=dict(n=COUNT,independentGroups=COUNT,valid=valid,correct=correct,accuracy=correct/COUNT,g1=macro,microF1=micro,precision=tp/(tp+fp) if tp+fp else 0.,recall=tp/(tp+fn) if tp+fn else 0.,tp=tp,fp=fp,fn=fn,expectedRows=COUNT,meanCellSeconds=statistics.mean(r['seconds'] for r in rows),passGate=False,pilotOnly=True,researchDisposition='RETAIN_RESEARCH_ONLY' if retain else 'BELOW_RESEARCH_RETENTION_THRESHOLD',cases=details)
    return result


def finish(root,plan,public,identity,rows):
    answers=Q.read(root/'answers.SECRET.json');Q.need(Q.digest(answers)==plan['answersSHA256'],'G1_ANSWER_DRIFT')
    scores=score_routes(public,answers,rows);metrics=[]
    for route in ROUTES[:2]:
        head='semantic/'+route+'/object-only'
        metrics.append(dict(family=FAMILY,method='semantic/'+head+'/neutral',head=head,condition='neutral',adapter='semantic',identitySHA256=Q.digest(identity),metrics=scores[route]))
    value=dict(adapter='semantic',split='screen',status='COMPLETE',identity=identity,metrics=metrics,sampledCases=COUNT,availableCases=COUNT)
    Q.seal(root/'screen'/'semantic.json',dict(key=Q.digest([Q.digest(plan),SPEC,'screen',None]),sha256=Q.digest(value),value=value))
    report=dict(schema=SCHEMA,status='OBJECT_EXPRESSION_COMPLETE',productionAdmitted=False,trainingSteps=0,planSHA256=Q.digest(plan),identitySHA256=Q.digest(identity),scoredCells=COUNT,metrics=scores,decoderErrorCells=sum(bool(r['result']['decoderErrors']) for r in rows),disposition='RETAIN_RESEARCH_ONLY' if any(scores[k]['researchDisposition']=='RETAIN_RESEARCH_ONLY' for k in ROUTES[:2]) else 'REVIEW_OBJECT_EVIDENCE',scope='32 generated allocation cases; not a human-authored independent corpus or production qualification')
    Q.seal(root/'registry-summary.json',report)
    for route,m in scores.items():print(f"{route}: {m['correct']}/{COUNT} exact | macro F1={m['g1']:.6f} | micro F1={m['microF1']:.6f} | precision={m['precision']:.6f} | recall={m['recall']:.6f} | {m['researchDisposition']}",flush=True)
    print(report['status'],report['disposition'],'REPORT:',root/'registry-summary.json',flush=True)
    return report


def execute(a):
    from tools import nanojev_gamer_v1_semantic_integrity_probe as I
    root=a.root
    if (root/'plan.json').exists():
        plan,public=prepare(root,a.device,a.semantic_root,set(),[])
        if (root/'predictions.json').exists():
            p=Q.read(root/'predictions.json');identity=Q.read(root/'native-identity.json');rows=p['rows']
            Q.need(p['planSHA256']==Q.digest(plan) and p['identitySHA256']==Q.digest(identity) and p['rowsSHA256']==Q.digest(rows),'G1_PREDICTION_DRIFT')
            return finish(root,plan,public,identity,rows)
    with N.activity('AI18F','historical-lineage'):
        x=I.setup(SimpleNamespace(root=str(a.semantic_root),device=a.device,cached=12,cache_only=False,command='predict'))
    if not (root/'plan.json').exists():
        known=I.G.A._known_prompts(x[3][0][3],str(a.semantic_root))
        known,sources=exclusion_set(a.semantic_root,Q.REPORTS,known)
        plan,public=prepare(root,a.device,a.semantic_root,known,sources)
    Q.log('AI18F','PLAN',COUNT,'object-only cells, two integrated routes, frozen original control')
    try:
        identity,rows=run_predictions(root,plan,public,lambda:open_g1(a,I,x,public))
    finally:
        N.release_phase_resources(a,'screen','integrated-g1-only')
    return finish(root,plan,public,identity,rows)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true',required=True);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--root',type=Path,default=DEFAULT);p.add_argument('--semantic-root',type=Path,default=Q.REPORTS/'gamer-v1');p.add_argument('--threads',type=int,default=2);a=p.parse_args(argv)
    a.root=a.root.resolve();a.semantic_root=a.semantic_root.resolve();Q.need(Q.REPORTS.resolve() in a.root.parents,'G1_OUTPUT_SCOPE');Q.need(a.threads>0,'G1_THREADS');a.root.mkdir(parents=True,exist_ok=True)
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_DATASETS_OFFLINE='1')
    # Check actual interpreter before any expensive provenance or model loading.
    import sys,torch,transformers,peft,safetensors
    Q.need(a.device!='cuda' or torch.cuda.is_available(),'CUDA_UNAVAILABLE');print('AI18F PREFLIGHT PASS',sys.executable,flush=True)
    with Q.exclusive(a.root):execute(a)


if __name__=='__main__':main()
