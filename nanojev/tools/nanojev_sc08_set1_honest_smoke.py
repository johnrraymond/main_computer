"""Fresh-reading, local two-factor affix experiment on the retained SC07AB game.
No training, beam search, manual input or fabricated model results. Every run has a new reference reading.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import random
import secrets
import subprocess
import sys
import time
import traceback
from tools import nanojev_sc08_set1_affix_smoke as retention
from tools.nanojev_thinking_block_smoke import MODEL, REVISION

NANO=Path(__file__).resolve().parents[1]
ROOT=NANO.parent
LAB=ROOT/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'
BRIDGE=LAB/'foundry/set1_authority.js'
FIX=NANO/'fixtures/sc08_set1'
DEFAULT=ROOT/'runtime/reports/space-captain-sc08-set1/honest-v3'
MAX_REQUEST_SECONDS=None
PROGRESS_SECONDS=15
CONTEXT=4096
PREDICT=768
SOURCES={'lab.js':'8394a8db1bc76c2fac4a9b2bbdc0fd140f96d1cbe0b391a012545ee52881c741','policy.js':'324b73128bbc74f0c1041e7cf6a1482190e1d0d850893a6e369e8f8ee799aca2','planning.js':'c9f23adf758b319a933605c0fa244410501553a58d3fc5d98575448e70c59128','../../decision.js':'f74aae9c91f46f12d8685721d542f82509e74ba316302a50a84d36d2c90452f0'}
PROMPT='''Realize the ordered words as one affix in a competitive space civilization game: actors acquire, hold, trade and defend assets; their objectives may differ. Invent its meaning, do not assume the author's meaning. No predefined word mappings. Do not echo the whole sequence or encode a seed. Return only a JSON object with description (short coherent account of exactly the implemented capabilities), objective (one of territory,fleet,capacity,credits,population,legitimacy,technology,inventory), rules (one or two objects). Each rule has name (short text), role (ruler,industry,military,civic,intelligence,commerce), kind (any,mine,reactor,farm,fabricator,shipyard,capital), guard (always,pact,frontier,damaged,shortage), cost (ore,energy,food,parts,equipment), amount (integer 1..8), output (ore,energy,food,parts,equipment,fleet,technology,capacity,loyalty,legitimacy, different from cost), yield (integer 1..4), share (boolean), words (1..8 distinct one-based positions in the input which motivated this rule). All fields required. A capability consumes cost stock and gives output at an owned system, taking one turn's action for its role. A shared rule becomes available to other civilizations only while a pact with its owner is active. A guard limits its legal availability; normal game limits and conservation still apply. Describe only those implementable mechanics. The objective is your emergent aspiration, not a self-awarded victory. No instructions for an actor's solution or winner. No Markdown.'''

class Blocked(RuntimeError): pass

def sha(b): return hashlib.sha256(b).hexdigest()
def digest(x): return sha(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode())
def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp');tmp.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8');tmp.replace(path)

def emit(*a): print('SC08 SET1',*a,flush=True)

@contextmanager
def lock(folder):
    folder.mkdir(parents=True,exist_ok=True)
    # OS-owned lock; releases on crash. No deletion of a potentially live lock.
    with (folder/'execution.lock').open('a+b') as f:
        f.seek(0,2)
        if f.tell()==0: f.write(b'0');f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e: raise Blocked(f'ANOTHER_SET1_RUN_ACTIVE: {folder}') from e
        try: yield
        finally:
            f.seek(0)
            if os.name=='nt': msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else: fcntl.flock(f.fileno(),fcntl.LOCK_UN)

def read_fixture():
    db=(FIX/'dictionary.json').read_bytes();d=json.loads(db)['affixes'];f=json.loads((FIX/'one_affix.json').read_text(encoding='utf-8'));seed=bytes.fromhex(f['seed_hex']);words=f['affix_words']
    if sha(db)!=f['dictionary_sha256'] or len(d)!=576 or len(set(d))!=576 or len(seed)!=100 or retention.encode(seed,d)!=words or retention.decode(words,d)!=seed: raise Blocked('DICTIONARY_OR_REFERENCE_DRIFT')
    return d,f,seed

def design(d,source,seed):
    other=retention.encode(seed,d);rng=random.Random(int.from_bytes(seed,'big'));eligible=[i for i in range(1,88) if source[i]!=other[i]]
    if len(eligible)<2: raise ValueError('NOT_ENOUGH_DISTINCT_REPLACEMENTS')
    # Preserve 800-bit valid encodings. All four rows of this two-factor design.
    for _ in range(100):
        pos=sorted(rng.sample(eligible,2));rows=[]
        for bits in [(0,0),(1,0),(0,1),(1,1)]:
            a=list(source)
            for p,b in zip(pos,bits):
                if b:a[p]=other[p]
            if retention.decode(a,d) is None: break
            rows.append({'id':''.join(map(str,bits)),'levels':list(bits),'words':a,'seedHex':retention.decode(a,d).hex()})
        if len(rows)==4:return {'otherSeedHex':seed.hex(),'positions':[{'position':p+1,'A':source[p],'B':other[p]} for p in pos],'rows':rows,'design':'L4 two-factor complete 2x2; not an 88-factor screen'}
    raise ValueError('NO_VALID_LOCAL_DESIGN')

@contextmanager
def native_session(args):
    # AI14's standalone native loader contract; no AI15 survey/game imports.
    from types import SimpleNamespace
    import gc
    import torch
    import transformers
    from transformers import AutoTokenizer, AutoModelForCausalLM
    from tools import nanojev_thinking_block_smoke as reference
    from tools import nanojev_thinking_substrate_bakeoff as substrate
    started=time.monotonic()
    emit('MODEL_LOAD_START',MODEL,REVISION,args.device,'float32')
    torch.set_num_threads(args.threads)
    if args.device=='cuda':
        if not torch.cuda.is_available():raise Blocked('CUDA_UNAVAILABLE; explicitly select --device cpu if intended')
        free,total=torch.cuda.mem_get_info()
        if free<3*1024**3:raise Blocked(f'CUDA_FREE_MEMORY_BELOW_3_GIB observed={free} required={3*1024**3}')
    opts={'local_files_only':True,'trust_remote_code':False,'revision':REVISION}
    net=None;reader=None
    try:
        tok=AutoTokenizer.from_pretrained(MODEL,**opts)
        if reference.digest(tok.chat_template)!=substrate.TEMPLATE_SHA:raise Blocked('AI14_TEMPLATE_DRIFT')
        net=AutoModelForCausalLM.from_pretrained(MODEL,dtype=torch.float32,**opts).to(args.device).eval().requires_grad_(False)
        if getattr(net.config,'_commit_hash',None)!=REVISION:raise Blocked('AI14_BACKBONE_REVISION_DRIFT')
        if any(p.is_floating_point() and p.dtype!=torch.float32 for p in net.parameters()):raise Blocked('FULL_FP32_MODEL_REQUIRED')
        # Reuse AI14's termination validation; SET1 retains its own seeded sampling.
        generate,score,stops=substrate.hf_callbacks(torch,net,tok,args.device)
        del generate,score
        reader=SimpleNamespace(tok=tok,torch=torch,model=net,a=args,stops=stops)
        identity={'name':MODEL,'model':MODEL,'revision':REVISION,'template':substrate.TEMPLATE_SHA,
                  'backend':'transformers-native','device':args.device,'dtype':'float32','quantized':False,
                  'parameters':sum(p.numel() for p in net.parameters()),'torch':torch.__version__,
                  'transformers':transformers.__version__,'loadSeconds':round(time.monotonic()-started,4)}
        emit('MODEL_LOADED',json.dumps(identity))
        yield reader,identity
    finally:
        if reader is not None:reader.model=None
        del net
        gc.collect()
        if args.device=='cuda':torch.cuda.empty_cache()


def request_reading(reader,model,words,out,timeout,generation_seed,*,prompt=PROMPT,verbatim=False):
    # New chat and KV cache for every row; only frozen weights are shared.
    messages=[{'role':'system','content':prompt},{'role':'user','content':'Ordered affix words: '+' '.join(words)}]
    body={'model':model['name'],'revision':model['revision'],'messages':messages,'seed':generation_seed,
          'temperature':0.2,'top_p':1.0,'top_k':0,'enable_thinking':False,'max_new_tokens':PREDICT,'max_time':timeout}
    write(out/'request.json',body)
    tok,torch,net=reader.tok,reader.torch,reader.model
    rendered=tok.apply_chat_template(messages,tokenize=False,add_generation_prompt=True,enable_thinking=False)
    ids=tok(rendered,add_special_tokens=False)['input_ids']
    if not ids or len(ids)+PREDICT>min(CONTEXT,int(net.config.max_position_embeddings)):
        raise ValueError('NATIVE_CONTEXT_LIMIT_NO_TRUNCATION')
    x=torch.tensor([ids],dtype=torch.long,device=reader.a.device)
    emit('PROMPT_READY',out.name,'tokens',len(ids),'budget',PREDICT)
    started=time.monotonic()
    # Preserve the recorded common random seed; no prior conversation or generated tokens.
    torch.manual_seed(generation_seed)
    from transformers import StoppingCriteria, StoppingCriteriaList
    partial=[];latest_ids=None;last_progress=started;timed_out=False
    def record_progress(reason):
        elapsed=time.monotonic()-started
        raw=tok.decode(partial,skip_special_tokens=True,clean_up_tokenization_spaces=False)
        record={'text':raw,'token_ids':partial.copy(),'promptTokens':len(ids),'generatedTokens':len(partial),
                'seconds':elapsed,'tokensPerSecond':len(partial)/max(elapsed,1e-9),
                'terminated':bool(partial and partial[-1] in reader.stops),
                'timeoutExceeded':timed_out,'stopReason':reason}
        if reader.a.device=='cuda':
            record['cudaAllocatedBytes']=torch.cuda.memory_allocated()
            record['cudaReservedBytes']=torch.cuda.memory_reserved()
        write(out/'response.json',record)
        emit('GENERATION_PROGRESS' if reason=='RUNNING' else 'GENERATION_END',out.name,
             json.dumps({k:v for k,v in record.items() if k not in ('text','token_ids')}))
        return record
    class Progress(StoppingCriteria):
        def __call__(self,input_ids,scores,**kwargs):
            nonlocal last_progress,timed_out,latest_ids
            latest_ids=input_ids
            now=time.monotonic()
            # Natural termination takes precedence over a cooperative time limit.
            timed_out=timeout is not None and now-started>=timeout and int(input_ids[0,-1].item()) not in reader.stops
            if now-last_progress>=PROGRESS_SECONDS:
                partial[:]=input_ids[0,len(ids):].tolist()
                record_progress('RUNNING');last_progress=now
            return torch.full((input_ids.shape[0],),timed_out,dtype=torch.bool,device=input_ids.device)
    try:
        with torch.inference_mode():
            result=net.generate(input_ids=x,attention_mask=torch.ones_like(x),max_new_tokens=PREDICT,
                stopping_criteria=StoppingCriteriaList([Progress()]),do_sample=True,temperature=0.2,top_p=1.0,top_k=0,use_cache=True,
                pad_token_id=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id)
    except KeyboardInterrupt:
        if latest_ids is not None:partial[:]=latest_ids[0,len(ids):].tolist()
        record_progress('OPERATOR_CANCELLED');raise
    except Exception:
        if latest_ids is not None:partial[:]=latest_ids[0,len(ids):].tolist()
        record_progress('GENERATION_ERROR');raise
    partial[:]=result[0,len(ids):].tolist()
    stopped=bool(partial and partial[-1] in reader.stops)
    reason='NATURAL_TERMINATION' if stopped else 'TIME_LIMIT' if timed_out else 'TOKEN_BUDGET' if len(partial)>=PREDICT else 'UNEXPECTED_STOP'
    record=record_progress(reason);raw=record['text']
    if timed_out and not stopped:raise TimeoutError(f'NATIVE_GENERATION_BUDGET_EXCEEDED elapsed={record["seconds"]:.3f} limit={timeout}')
    if verbatim:
        # Completion mode treats the decoded continuation itself as conditioning.
        # Token-budget termination is an observation, not a formatting defect.
        if reason not in ('NATURAL_TERMINATION','TOKEN_BUDGET'):
            raise ValueError(f'INCOMPLETE_NATIVE_GENERATION reason={reason}')
        return raw
    if not stopped:raise ValueError(f'NATIVE_GENERATION_DID_NOT_TERMINATE reason={reason}')
    try:r=json.loads(raw)
    except json.JSONDecodeError as e:raise ValueError(f'INVALID_NATIVE_JSON {e}; raw={raw[:500]}') from e
    if not isinstance(r,dict):raise ValueError('EXPECTED_JSON_OBJECT')
    return r

def node(req,out,name,timeout=45):
    started=time.monotonic()
    try:p=subprocess.run(['node',str(BRIDGE)],input=json.dumps(req,ensure_ascii=False),encoding='utf-8',errors='replace',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,cwd=ROOT)
    except subprocess.TimeoutExpired as e:
        def text(v):return v.decode('utf-8',errors='replace') if isinstance(v,bytes) else v or ''
        (out/(name+'.stderr.log')).write_text(text(e.stderr),encoding='utf-8')
        (out/(name+'.stdout.json')).write_text(text(e.stdout),encoding='utf-8')
        raise RuntimeError(f'NODE_TIMEOUT boundary={name} limit={timeout}s elapsed={time.monotonic()-started:.3f}s stdout={text(e.stdout)!r} stderr={text(e.stderr)!r} artifacts={out}') from e
    (out/(name+'.stderr.log')).write_text(p.stderr,encoding='utf-8');(out/(name+'.stdout.json')).write_text(p.stdout,encoding='utf-8')
    if p.stderr:print(p.stderr,end='',flush=True)
    if p.returncode:raise ValueError(f'NODE_EXIT expected=0 observed={p.returncode}; {p.stderr}; log={out/(name+".stderr.log")}')
    return json.loads(p.stdout),round(time.monotonic()-started,4)

def mechanical(r):
    return digest({'objective':r['objective'],'rules':[{k:v for k,v in x.items() if k not in ('name','words')} for x in r['rules']]})

def revision(previous,r):
    return {'descriptionChanged':previous.get('description')!=r['description'],'mechanicsChanged':None if 'rules' not in previous else mechanical(previous)!=mechanical(r),'oldDescriptionHash':digest(previous.get('description')),'newDescriptionHash':digest(r['description']),'oldMechanicsHash':mechanical(previous) if 'rules' in previous else None,'newMechanicsHash':mechanical(r)}

def matching(d,rows):
    observations=[Counter(retention.project(r['realization']['description'],set(d))) for r in rows]
    seqs=[Counter(r['words']) for r in rows]
    matrix=[[retention.overlap(o,s) for s in seqs] for o in observations]
    per=[]
    rng=random.Random(0x5343303853455431)
    decoys=[retention.encode(rng.getrandbits(800).to_bytes(100,'big'),d) for _ in range(1023)]
    for i,row in enumerate(rows):
        source=row['words'];seed=bytes.fromhex(row['seedHex']);text=row['realization']['description'];v=retention.evaluate(text,source,seed,d,decoys)
        per.append({'id':row['id'],'retention':v,'matchedSelf':matrix[i][i],'bestOther':max((x for j,x in enumerate(matrix[i]) if j!=i),default=None)})
    return {'qualification':'LEXICAL_ONLY_NOT_SEMANTIC_BITS','ids':[r['id'] for r in rows],'matrix':matrix,'rows':per}

def summarize(g):
    games=g['games'];counts=Counter(x['outcome'] for x in games);base=Counter(x['baselineOutcome'] for x in games);n=len(games)
    score=lambda c:(c['WIN']+0.5*c['DRAW'])/n
    probes=[p for x in games for p in x['game']['probes']];measured=[p for p in probes if p['status']=='MEASURED']
    return {'n':n,'outcomes':{k:counts[k] for k in ['WIN','DRAW','LOSS']},'baselineOutcomes':{k:base[k] for k in ['WIN','DRAW','LOSS']},'winScore':score(counts),'matchedWinDelta':score(counts)-score(base),'meanDelta':{k:sum(x['delta'][k] for x in games)/n for k in games[0]['delta']},'ownRuleUses':sum(x['uses'] for x in games),'borrowedRuleUses':sum(x['borrowedUses'] for x in games),'couplingEvents':sum(len(x['game']['coupling']) for x in games),'acquisitionRetention':{k:sum(x['acquisitionRetention'][k] for x in games)/n for k in games[0]['acquisitionRetention']},'matchedAcquisitionRetentionDelta':{k:sum(x['acquisitionRetention'][k]-x['baselineAcquisitionRetention'][k] for x in games)/n for k in games[0]['acquisitionRetention']},'objective':games[0]['objective'],'meanObjectiveDelta':sum(x['objectiveDelta'] for x in games)/n,'shadowAI17':{'contexts':len(probes),'measured':len(measured),'agreement':sum(p['agreement'] for p in measured)/len(measured) if measured else None,'meanRegret':sum(p['regret'] for p in measured)/len(measured) if measured else None},'invalid':sum(x['game']['metrics']['invalid'] for x in games),'invariants':all(x['game']['invariants'] for x in games)}

def factorial(summaries):
    if set(summaries)!=set(['00','10','01','11']):return {'status':'INCOMPLETE_NO_RANKING'}
    metrics=['matchedWinDelta',*summaries['00']['meanDelta']]
    results={}
    for k in metrics:
        y={i:(x[k] if k=='matchedWinDelta' else x['meanDelta'][k]) for i,x in summaries.items()}
        results[k]={'values':y,'factor1':(y['10']+y['11']-y['00']-y['01'])/2,'factor2':(y['01']+y['11']-y['00']-y['10'])/2,'interaction':y['11']-y['10']-y['01']+y['00']}
    return {'status':'DESCRIPTIVE_TWO_FACTOR_ONLY','contrasts':results,'decisiveOutcomeVariation':len({x['matchedWinDelta'] for x in summaries.values()})>1, 'winRanking':sorted(summaries,key=lambda i:(-summaries[i]['matchedWinDelta'],i)) if len({x['matchedWinDelta'] for x in summaries.values()})>1 else None,'note':'Single sampled neighborhood; no global word power or significance claim.'}

def locate_model():
    p=ROOT/'runtime/reports/space-captain-sc07cd'
    if not p.exists():return None,'NO_RETAINED_SC07CD_REPORT'
    for folder in sorted(p.iterdir(),reverse=True)[:12]:
        try:
            rp=folder/'report.json';mp=folder/'model.json'
            if not rp.is_file() or not mp.is_file() or rp.stat().st_size>32*1024**2 or mp.stat().st_size>2*1024**2:continue
            r=json.loads(rp.read_text(encoding='utf-8'));m=json.loads(mp.read_text(encoding='utf-8'))
            if r.get('schema')!='sc07cd.bakeoff.v1' or r.get('status')!='COMPLETE' or r.get('modelKind')!='qualified' or m.get('kind')!='qualified' or m.get('checkpoint_sha256')!=r.get('checkpoint') or any(r.get('sources',{}).get(k)!=v for k,v in SOURCES.items()):continue
            return {'model':m,'modelHash':r['modelHash'],'checkpoint':r['checkpoint']},str(mp)
        except (OSError,ValueError,KeyError):continue
    return None,'NO_QUALIFIED_SOURCE_MATCHED_HEAD'

# Calibration fixture is deliberately excluded from live evidence and the active reference.
def calibration(row):
    return {'description':'AUTHORED CALIBRATION ONLY: convert energy into productive capacity.', 'objective':'capacity','rules':[{'name':'calibration','role':'industry','kind':'any','guard':'always','cost':'energy','amount':2,'output':'capacity','yield':1,'share':True,'words':[1]}]}

def run(args):
    base=args.report_dir or DEFAULT
    if args.calibration:base=base/'calibration'
    with lock(DEFAULT if not args.calibration else base), ExitStack() as resources:
        base.mkdir(parents=True,exist_ok=True);started=time.monotonic();out=base/(time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+secrets.token_hex(4));out.mkdir()
        report={'schema':'sc08.set1.honest.v3','status':'RUNNING','qualification':'AUTHORED_CALIBRATION_ONLY' if args.calibration else 'LIVE_REALIZATION_AND_LOCAL_GAME_MEASUREMENT_ONLY','rows':[],'modelCalls':0,'gameRuns':0,'gates':{},'limits':{'calls':4,'threadsRequested':args.threads,'context':CONTEXT,'predict':PREDICT,'inferenceSeconds':None if args.model_timeout is None else 4*args.model_timeout,'requestSeconds':args.model_timeout,'turns':args.turns},'report':str(out/'report.json')}
        def save():report['seconds']=round(time.monotonic()-started,4);write(out/'report.json',report)
        emit('REPORT',out/'report.json');save()
        try:
            d,f,seed=read_fixture();report['referenceSeedSha256']=sha(seed);report['dictionarySha256']=f['dictionary_sha256'];report['sourceHashes']={k:sha((LAB/k).read_bytes()) for k in SOURCES};report['sourceHashes']['extension']=sha(BRIDGE.read_bytes());report['sourceHashes']['runner']=sha(Path(__file__).read_bytes())
            if any(report['sourceHashes'][k]!=v for k,v in SOURCES.items()):raise Blocked(f'RETAINED_SOURCE_DRIFT expected={SOURCES} observed={report["sourceHashes"]}')
            node({'validateOnly':True,'realization':calibration(None)},out,'authority-preflight',10)
            report['design']=design(d,f['affix_words'],secrets.token_bytes(100));report['gameSeed']=secrets.randbelow(2**31-1);report['generationSeed']=secrets.randbelow(2**31-1);emit('DESIGN',json.dumps(report['design']['positions']), 'gameSeed',report['gameSeed']);save()
            if not args.calibration:
                reader,model=resources.enter_context(native_session(args));report['model']=model;save()
            valid=[]
            for row in report['design']['rows']:
                dest=out/row['id'];dest.mkdir();entry={**row,'status':'PENDING'};report['rows'].append(entry);write(dest/'source.json',row);save()
                try:
                    if args.calibration:r=calibration(row)
                    else:
                        seconds=args.model_timeout
                        report['modelCalls']+=1;save();emit('READ',row['id'],'fresh independent prompt, timeout',seconds if seconds is not None else 'disabled');r=request_reading(reader,model,row['words'],dest,seconds,report['generationSeed'])
                    write(dest/'realization.json',r);node({'validateOnly':True,'realization':r},dest,'validation',10)
                    entry.update(status='VALID',realization=r,mechanicsHash=mechanical(r))
                    if row['id']=='00':
                        active=base/'active-reference.json';previous=f
                        if active.exists():
                            prior=json.loads(active.read_text(encoding='utf-8'))
                            if prior.get('sourceSeedSha256')!=sha(seed):raise Blocked('ACTIVE_REFERENCE_SOURCE_DRIFT')
                            previous=prior['realization']
                        change=revision(previous,r);change['previousRun']=prior.get('run') if active.exists() else 'historical-v1';change['previousModel']=prior.get('model') if active.exists() else None;change['currentModel']=None if args.calibration else model;report['referenceRevision']=change
                        if change['descriptionChanged'] or change['mechanicsChanged']:emit('WARNING REFERENCE_READING_CHANGED',json.dumps(change))
                        else:emit('REFERENCE_READING_UNCHANGED')
                        if not args.calibration:write(active,{'sourceSeedSha256':sha(seed),'run':str(out),'realization':r,'model':model,'hash':mechanical(r)});emit('ACTIVE_REFERENCE',str(out))
                    valid.append(entry)
                    emit('REALIZED',row['id'],r['objective'],entry['mechanicsHash'][:12],r['description'])
                except KeyboardInterrupt:
                    entry.update(status='CANCELLED',error='OPERATOR_CANCELLED');save();raise
                except Exception as e:
                    entry.update(status='REJECTED_OR_BLOCKED',error=f'{type(e).__name__}: {e}');emit('READ_FAILED',row['id'],entry['error']);save()
                    # Never dispatch another reading after a failed independent generation.
                    break
                save()
            report['gates']['freshReference']='PASS' if valid and valid[0]['id']=='00' and not args.calibration else 'CALIBRATION_OR_BLOCKED'
            if not valid:raise Blocked('NO_VALID_FRESH_REFERENCE; historical reference not substituted')
            report['matching']=matching(d,valid);emit('LEXICAL_MATCHING',json.dumps(report['matching']['matrix']));
            for m in report['matching']['rows']:
                v=m['retention'];emit('RETENTION',m['id'],'bytes',v['bytes_utf8'],'overlap',v['matched_word_occurrences'],'exactSeed',v['exact_seed_recovered'],'rank',v['random_candidate_bank']['source_rank_range'],'nearTies',v['one_word_neighbors']['tied_with_source'])
            save()
            head,reason=locate_model();report['ai17Lineage']=reason
            if head:emit('AI17_SHADOW_PROBE',reason)
            else:emit('AI17_SHADOW_BLOCKED',reason)
            summaries={};baseline_hash=None
            for r in valid:
                dest=out/r['id'];req={'turns':args.turns,'seeds':[report['gameSeed']],'variants':[{'id':r['id'],'realization':r['realization']}]}
                if head:req.update(head)
                # Store hashes instead of duplicating model weights in each request artifact.
                write(dest/'game-request.json',{k:v for k,v in req.items() if k!='model'})
                emit('GAME_START',r['id']);result,seconds=node(req,dest,'game',45);bh=[x['finalHash'] for x in result['baselines']]
                if baseline_hash is None:baseline_hash=bh;report['baselineFinalHashes']=bh
                elif baseline_hash!=bh:raise RuntimeError(f'MATCHED_BASELINE_DRIFT expected={baseline_hash} observed={bh}')
                if len(result['results'])!=1 or result['results'][0]['id']!=r['id']:raise RuntimeError('GAME_RESULT_ID_MISMATCH')
                s=summarize(result['results'][0]);s['seconds']=seconds;summaries[r['id']]=s;report['gameRuns']+=len(result['results'][0]['games'])+len(result['baselines']);report['gameSummaries']=summaries
                if s['invalid'] or not s['invariants']:raise RuntimeError(f'GAME_AUTHORITY_INVARIANT_FAILURE {s}')
                emit('RESULT',r['id'],json.dumps(s,separators=(',',':')));save()
            report['factorial']=factorial(summaries);emit('FACTORIAL',json.dumps(report['factorial'],separators=(',',':')))
            report['gates'].update(gameAuthority='PASS' if summaries and all(s['invariants'] and not s['invalid'] for s in summaries.values()) else 'BLOCKED',mechanicalConsequence='OBSERVED' if any(s['ownRuleUses'] or s['borrowedRuleUses'] for s in summaries.values()) else 'NOT_OBSERVED',coupling='OBSERVED_BORROWED_USE' if any(s['borrowedRuleUses'] for s in summaries.values()) else 'NOT_OBSERVED',power='LOCAL_OUTCOME_VARIATION' if report['factorial'].get('decisiveOutcomeVariation') else 'NOT_ESTABLISHED',modelInterface='SHADOW_MEASURED' if any(s['shadowAI17']['measured'] for s in summaries.values()) else 'NOT_ESTABLISHED',generationVariance='NOT_ESTIMATED_IN_CURRENT_RUN',generalization='NOT_TESTED',linearScaling='NOT_TESTED',GCG_PEP='NOT_TESTED',semanticDecoding='NOT_TESTED')
            report['status']='COMPLETE' if len(valid)==4 else 'INCOMPLETE';report['limitations']=['Two bucket positions only; the same recorded generation seed is used for all rows, but generation may not be deterministic. Independently generated readings confound word effects with generative variation until replicated.','Lexical matching is not recovery of 800 bits.','Constrained rule grammar: resource conversion and pact sharing, not arbitrary generated code. Model word attributions are unverified.','Fixed SC07AB heuristic controls all campaign decisions; AI17 shadow head uses approximate observation-derived hypotheses, not autonomous learned control.','Territory-only win criterion is a predeclared smoke adjudication; other objective effects are separate and draws are retained.','No training, proof-token transfer, GCG/PEP, semantic geometry, global bucket power or complexity claim.','Default generation is token-bounded; optional wall-clock stopping is cooperative, not an OS hard deadline. Model load is measured separately. Native generation has no JSON grammar enforcement; malformed outputs are rejected without repair.']
            emit('GATES',json.dumps(report['gates']));save();emit(report['status'],'report',out/'report.json');return 0 if report['status']=='COMPLETE' else 2
        except KeyboardInterrupt:
            report.update(status='CANCELLED',error='OPERATOR_CANCELLED');save();emit('CANCELLED','report',out/'report.json');return 130
        except Exception as e:
            report.update(status='BLOCKED' if isinstance(e,Blocked) else 'FAIL',error=f'{type(e).__name__}: {e}',traceback=traceback.format_exc());save();emit(report['status'],report['error'],'report',out/'report.json');return 2 if isinstance(e,Blocked) else 1

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--model',choices=(MODEL,),default=MODEL);p.add_argument('--device',choices=('cpu','cuda'),default='cuda');p.add_argument('--threads',type=int,default=2,choices=range(1,17));p.add_argument('--model-timeout',type=int,default=MAX_REQUEST_SECONDS,metavar='SECONDS',help='Optional cooperative per-reading timeout; default disabled');p.add_argument('--turns',type=int,default=16,choices=range(4,25),metavar='4..24');p.add_argument('--report-dir',type=Path);p.add_argument('--calibration',action='store_true',help='Authored wiring checks only; never updates live reference')
    args=p.parse_args(argv)
    if args.model_timeout is not None and args.model_timeout<=0:p.error('--model-timeout must be positive')
    try:return run(args)
    except Blocked as e:emit('BLOCKED',e);return 2

if __name__=='__main__':raise SystemExit(main())
