"""Run NJHE10A-G; only measured phases receive PASS status."""
from __future__ import annotations
import argparse, hashlib, json, os, sys, time, uuid, subprocess
from pathlib import Path
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):os.environ.setdefault(key,'2')
import numpy as np
from survey import configs,fit,predict,schedule,emulated,pool,SCALES
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];ROOT=NANO.parent/'runtime/reports/nanojev-he/NJHE10'
sys.path.insert(0,str(HERE.parent/'njhe09e'))
from experiment import deck,metrics,save,digest,pareto
import importlib.util
spec=importlib.util.spec_from_file_location("njhe09e_host",HERE.parent/"njhe09e"/"host.py");prior=importlib.util.module_from_spec(spec);spec.loader.exec_module(prior);PreviousQwen=prior.Qwen

class Qwen(PreviousQwen):
    def basis(self):
        rows=[];t=self.t
        for layer in self.model.model.layers:
            for mod in (layer.self_attn.q_proj,layer.self_attn.k_proj,layer.self_attn.v_proj,layer.mlp.gate_proj,layer.mlp.up_proj):
                w=mod.weight;idx=t.linspace(0,w.shape[0]-1,16,device=w.device).long();rows.append(w[idx].detach().float().cpu().numpy())
        _,_,v=np.linalg.svd(np.concatenate(rows).astype('float64'),full_matrices=False);return {'spectral':v.T}
    def read(self,rows,hidden=False):
        t=self.t;m=self.model;tok=self.tok;xs=[];cs=[];ys=[];hs=[];elapsed=0.
        for i in range(0,len(rows),self.batch):
            chunk=rows[i:i+self.batch];texts=[tok.apply_chat_template([{'role':'user','content':r['prompt']}],tokenize=False,add_generation_prompt=True,enable_thinking=False)+'Choice:' for r in chunk];ids=[tok.encode(s,add_special_tokens=False) for s in texts]
            for text,base in zip(texts,ids):
                labels=[]
                for label in (' A',' B'):
                    full=tok.encode(text+label,add_special_tokens=False)
                    if full[:-1]!=base or len(full)!=len(base)+1 or tok.decode([full[-1]],clean_up_tokenization_spaces=False).strip()!=label.strip():raise ValueError('CHOICE_TOKEN_BOUNDARY')
                    labels.append(full[-1])
                if labels[0]==labels[1] or (self.labels is not None and labels!=self.labels):raise ValueError('CHOICE_LABEL_DRIFT')
                self.labels=labels
            lens=[len(z) for z in ids];pad=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id;data=t.tensor([z+[pad]*(max(lens)-len(z)) for z in ids],device=self.device);mask=t.arange(data.shape[1],device=self.device)[None,:]<t.tensor(lens,device=self.device)[:,None]
            with t.inference_mode():
                emb=m.model.embed_tokens(data).float()
                for j,n in enumerate(lens):
                    parts=np.array_split(np.arange(n),8);xs.append(t.stack([emb[j,int(p[0]):int(p[-1])+1].mean(0) if len(p) else t.zeros(self.h,device=self.device) for p in parts]).cpu().numpy());cs.append([len(p) for p in parts])
                if self.device=='cuda':t.cuda.synchronize()
                tick=time.perf_counter();o=m.model(input_ids=data,attention_mask=mask,use_cache=False,return_dict=True,output_hidden_states=hidden);idx=t.arange(len(chunk),device=self.device);ends=t.tensor(lens,device=self.device)-1;v=o.last_hidden_state[idx,ends];score=(v.float()@(m.lm_head.weight[self.labels[0]]-m.lm_head.weight[self.labels[1]]).float()).cpu().numpy();elapsed+=time.perf_counter()-tick;ys.extend(score.tolist())
                if hidden:
                    layers=np.linspace(1,len(o.hidden_states)-1,4,dtype=int);hs.append(np.stack([o.hidden_states[l][idx,ends].float().cpu().numpy() for l in layers]))
            print('NJHE10 TEACHER',i+len(chunk),'/',len(rows),flush=True)
        self.identity['label_token_ids']=self.labels
        return (np.array(xs,dtype=float),np.array(cs,dtype=float)),np.asarray(ys,float),np.concatenate(hs,axis=1) if hidden else None,elapsed

class Fixture:
    def __init__(self):self.h=16;self.identity={'synthetic':True,'not_pretrained':True};self.rng=np.random.default_rng(91);self.v=np.linalg.qr(self.rng.normal(size=(16,16)))[0]
    def basis(self):return {'spectral':self.v}
    def read(self,rows,hidden=False):
        a=np.stack([np.random.default_rng(int(hashlib.sha256(r['prompt'].encode()).hexdigest()[:16],16)).normal(size=(8,self.h)) for r in rows]);c=np.ones(a.shape[:2]);x=pool((a,c),2);h=x[:,:16]+.2*x[:,16:];y=h[:,0]-.5*h[:,2]+.3*h[:,5]**2;return (a,c),y,np.stack([h,h*.8,h*.6,h*.5]) if hidden else None,0.

def quality(y,t,rows):
    q=metrics(y,rows);q.update(teacher_sign_agreement=float(np.mean(np.sign(y)==np.sign(t))),teacher_mae=float(np.mean(np.abs(y-t))));return q

def select(records,n):
    eligible=[r for r in records if r['status']=='SCREENED' and r['config']['kind']!='control'];q=lambda r:r['screen']['teacher_sign_agreement'];cost=lambda r:r['schedule']['proxy_cost'];front=pareto(eligible,cost,q);best=sorted(eligible,key=lambda r:(-q(r),-r['screen']['pair_accuracy'],cost(r),r['id']));order=sorted(front,key=cost)+best[:2];
    for f in sorted({r['config']['family'] for r in eligible}):order+= [next(r for r in best if r['config']['family']==f)]
    return list(dict.fromkeys(r['id'] for r in order))[:n]

def run_screen(a,source,root,r,fixture):
    seeds=list(range(62028500,62028505));data=deck(seeds,a.fixture_cases if fixture else a.cases);cal=data[seeds[0]]+data[seeds[1]];scr=data[seeds[2]];final=data[seeds[3]]+data[seeds[4]];root.mkdir(exist_ok=True);path=root/'report.json';persist=lambda:save(path,r);r.update(seeds=dict(calibration=seeds[:2],screen=seeds[2:3],confirmation=seeds[3:]),candidates=[],source=source.identity);persist();bases=source.basis();xc,yc,h,_=source.read(cal,True);xs,ys,_,teacher_secs=source.read(scr);r['teacher_screen']=metrics(ys,scr);r['teacher_screen_seconds_per_readout']=teacher_secs/len(scr) if not fixture else None;r['teacher_calibration']=metrics(yc,cal);persist();cfgs=configs();cache={}
    def screen(c):
        rec=dict(id=c['id'],config=c,status='FAILED');r['candidates'].append(rec);start=time.perf_counter()
        try:
            p=fit(xc,yc,bases,c,h,[z['gold'] for z in cal]);y=predict(xs,p);s=schedule(p);rec.update(schedule=s,screen=quality(y,ys,scr));rec['budget_met']=s['coefficients']<=c['budget'];err=float(np.max(np.abs(emulated((xs[0][:2],xs[1][:2]),p)-y[:2])));rec['packed_clear_max_abs_error']=err
            if not np.allclose(emulated((xs[0][:2],xs[1][:2]),p),y[:2],rtol=1e-7,atol=1e-7):raise ValueError('PACKED_DIFFERENTIAL')
            file=root/(c['id']+'.npz');np.savez(file,**p);rec.update(status='SCREENED' if rec['budget_met'] else 'OVER_BUDGET',file=file.name,sha256=digest(file));cache[c['id']]=p
        except Exception as e:rec['error']=f'{type(e).__name__}: {e}'
        finally:rec['fit_and_screen_seconds']=time.perf_counter()-start;persist();print('NJHE10',rec['id'],rec['status'],rec.get('screen',{}).get('teacher_sign_agreement'),flush=True)
    for c in cfgs:screen(c)
    r['initial_configurations']=len(cfgs);r['initial_screened']=sum(z['status']=='SCREENED' for z in r['candidates']);r['phases']['B' if not fixture else 'A']='SCREEN_COMPLETE' if r['initial_screened'] else 'NO_VALID_CANDIDATES'
    # Adaptive neighbors selected on screen only; confirmation not consulted.
    for i,ident in enumerate(select(r['candidates'],a.adaptive)):
        base=next(z['config'] for z in r['candidates'] if z['id']==ident)
        for direction in (-1,1):
            c=dict(base,id=f'adaptive-{i}-{direction:+d}',parent=ident,kind='adaptive');c['rank']=max(2,min(source.h,base['rank']*(2 if direction==1 else .5)));c['rank']=int(c['rank']);c['terms']=max(1,base['terms']*(2 if direction==1 else 1)//(1 if direction==1 else 2)) if base['terms'] else 0;c['lam']=base['lam']*(.5 if direction==1 else 2);screen(c)
    r['phases']['C']='SCREEN_COMPLETE';ids=select(r['candidates'],a.shortlist);r['shortlist']=ids;save(root/'frozen-selection.json',ids);r['selection_sha256']=digest(root/'frozen-selection.json');persist()
    if not ids:raise ValueError('NO_SCREENED_CANDIDATES')
    xf,yf,_,_=source.read(final);r['teacher_confirmation']=metrics(yf,final);r['confirmation']={}
    for ident in ids:
        p=cache[ident];yp=predict(xf,p);r['confirmation'][ident]=dict(quality(yp,yf,final),per_seed={str(s):quality(yp[[z['seed']==s for z in final]],yf[[z['seed']==s for z in final]],[z for z in final if z['seed']==s]) for s in seeds[3:]});
    r['phases']['D']='PACKED_CLEAR_DIFFERENTIAL_COMPLETE';r['phases']['E']='NOT_RUN';r['phases']['F']='NOT_QUALIFIED_CLOSED_LOOP_GAME';persist()
    if not fixture and not a.clear_only:
        # Common confirmation pairs, balanced by family and seed, no selection on outcomes.
        ix=[i for i,z in enumerate(final) if int(z['pair'].rsplit(':',1)[1])<a.he_pairs];request=[]
        for ident in ids:
            p=cache[ident];file=root/(ident+'-he.npz');np.savez(file,x=pool((xf[0][ix],xf[1][ix]),int(p['pool'])),**p);request.append(dict(id=ident,file=file.name,sha256=digest(file)))
        save(root/'he-request.json',dict(candidates=request,repeats=a.repeats));cmd=['docker','run','--rm','--network','none','--mount',f'type=bind,source={HERE},target=/code,readonly','--mount',f'type=bind,source={root.resolve()},target=/out','-e','OMP_NUM_THREADS='+str(a.threads),'nanojev-njhe03-openfhe:1.5.1-ubuntu24.04','python','-u','/code/he.py','/out'];
        try:
            cp=subprocess.run(cmd,timeout=a.he_timeout,check=False);r['he_exit']=cp.returncode;r['he']=json.loads((root/'he-report.json').read_text());r['phases']['E']='MEASURED' if any(t['status']=='PASS' for t in r['he']['trials']) else 'FAILED';measured=[dict(t,quality=r['confirmation'][t['id']]['teacher_sign_agreement'],pair_accuracy=r['confirmation'][t['id']]['pair_accuracy']) for t in r['he']['trials'] if t['status']=='PASS'];r['measured_frontier']=[t['id'] for t in pareto(measured,lambda t:t['median_eval_seconds'],lambda t:t['quality'])];r['measured_threshold_frontiers']={str(q):[t['id'] for t in sorted(measured,key=lambda t:t['median_eval_seconds']) if t['quality']>=q][:1] for q in (.7,.8,.9,.95,.99)}
        except Exception as e:r['phases']['E']='BLOCKED';r['he_error']=repr(e)
        persist()
    if not fixture:
        try:
            from game_replay import replay
            r['game_replay']=replay(source,[z['config'] for z in r['candidates'] if z['id'] in ids],a.game_report);r['phases']['F']='HISTORICAL_REPLAY_ONLY'
        except Exception as e:r['game_replay']={'status':'BLOCKED','error':repr(e)}
        persist()
    r['coverage']={f:{str(b):{'attempted':sum(z['config']['family']==f and z['config']['budget']==b for z in r['candidates']),'screened':sum(z['config']['family']==f and z['config']['budget']==b and z['status']=='SCREENED' for z in r['candidates'])} for b in SCALES} for f in sorted({z['config']['family'] for z in r['candidates']})};r['screen_frontier']=[v['id'] for v in pareto([z for z in r['candidates'] if z['status']=='SCREENED' and z['config']['kind']!='control'],lambda z:z['schedule']['proxy_cost'],lambda z:z['screen']['teacher_sign_agreement'])];r['unexplored_cells']=[dict(family=f,budget=int(b)) for f,cells in r['coverage'].items() for b,cell in cells.items() if not cell['attempted']];r['phases']['G']='REPORT_WRITTEN';r['status']='FIXTURE_SURVEY_COMPLETE' if fixture else 'RESEARCH_SURVEY_COMPLETE_GAME_UNQUALIFIED';persist()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixture',action='store_true');p.add_argument('--clear-only',action='store_true');p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--batch',type=int,default=8);p.add_argument('--cases',type=int,default=32);p.add_argument('--fixture-cases',type=int,default=4);p.add_argument('--adaptive',type=int,default=6);p.add_argument('--shortlist',type=int,default=8);p.add_argument('--he-pairs',type=int,default=1);p.add_argument('--repeats',type=int,default=2);p.add_argument('--he-timeout',type=int,default=7200);p.add_argument('--game-report',type=Path);p.add_argument('--output-root',type=Path,default=ROOT);a=p.parse_args();
    if not (1<=a.cases<=512 and 1<=a.fixture_cases<=64 and 1<=a.shortlist<=32 and 0<=a.adaptive<=16 and 1<=a.he_pairs<=a.cases and 1<=a.repeats<=10):p.error('INVALID_BOUNDS')
    root=(a.output_root/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8])).resolve();root.mkdir(parents=True);r=dict(schema='nanojev.he10.survey.v1',status='RUNNING',phases={c:'NOT_RUN' for c in 'ABCDEFG'},production_admitted=False,precision='float64 surrogate coefficients, no quantization',input_boundary='public frozen embedding and fixed contiguous mean pooling at requester; no clear contextual backbone at inference',source_hashes={f.name:digest(f) for f in HERE.glob('*.py')});save(root/'report.json',r);print('NJHE10 REPORT',root/'report.json',flush=True)
    try:
        fixture=dict(phases={c:'NOT_RUN' for c in 'ABCDEFG'});run_screen(a,Fixture(),root/'fixture',fixture,True);r['phases']['A']='FIXTURE_SURVEY_COMPLETE';r['fixture_report']='fixture/report.json';save(root/'report.json',r)
        if a.fixture:r['status']='FIXTURE_ONLY';return 0
        run_screen(a,Qwen(a),root,r,False);return 0 if a.clear_only or r['phases']['E']=='MEASURED' else 1
    except BaseException as e:r.update(status='BLOCKED_OR_INTERRUPTED',error=f'{type(e).__name__}: {e}');raise
    finally:save(root/'report.json',r);print('NJHE10',r['status'],'REPORT',root/'report.json',flush=True)
if __name__=='__main__':raise SystemExit(main())
