"""Squeeze campaign: frozen weight transformation, gold screen, real CKKS bake-off."""
from __future__ import annotations
import argparse,hashlib,json,subprocess,sys,time,uuid,os
from pathlib import Path
import numpy as np
from experiment import MODEL,REVISION,SEEDS,FAMILIES,deck,metrics,basis_from_rows,candidates,fit,predict,operations,shortlist,pareto,digest,save,packed_clear
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];ROOT=NANO.parent/'runtime/reports/nanojev-he/NJHE09E';IMAGE='nanojev-njhe03-openfhe:1.5.1-ubuntu24.04'

class Qwen:
    def __init__(self,a):
        import torch
        from transformers import AutoModelForCausalLM,AutoTokenizer
        from huggingface_hub import snapshot_download
        self.t=torch;self.device=a.device;torch.set_num_threads(a.threads)
        snapshot=Path(snapshot_download(MODEL,revision=REVISION,local_files_only=True));assert snapshot.name==REVISION,'PINNED_SNAPSHOT_IDENTITY'
        self.tok=AutoTokenizer.from_pretrained(str(snapshot),local_files_only=True,trust_remote_code=False)
        self.model=AutoModelForCausalLM.from_pretrained(str(snapshot),local_files_only=True,trust_remote_code=False,torch_dtype=torch.float16 if a.device=='cuda' else torch.float32).to(a.device).eval().requires_grad_(False)
        self.identity=dict(model=MODEL,revision=REVISION,device=a.device,checkpoint_files={p.name:digest(p) for p in sorted(snapshot.glob('*.safetensors'))},tokenizer_files={p.name:digest(p) for p in sorted(snapshot.glob('*.json'))})
        if not self.identity['checkpoint_files']:raise ValueError('MISSING_CHECKPOINT_SHARDS')
        self.h=self.model.config.hidden_size;assert self.h==1024
        self.batch=a.batch;self.labels=None
    def basis(self):
        # Deterministic stratified input-side weight sample spanning all layers.
        rows=[];t=self.t
        for layer in self.model.model.layers:
            for mod in (layer.self_attn.q_proj,layer.self_attn.k_proj,layer.self_attn.v_proj,layer.mlp.gate_proj,layer.mlp.up_proj):
                w=mod.weight;idx=t.linspace(0,w.shape[0]-1,16,device=w.device).long();rows.append(w[idx].detach().float().cpu().numpy())
        w=np.concatenate(rows);print('NJHE09E SPECTRAL SOURCE',w.shape,flush=True)
        return basis_from_rows(w,32)
    def read(self,rows):
        t=self.t;xs=[];ys=[];m=self.model;tok=self.tok
        for i in range(0,len(rows),self.batch):
            chunk=rows[i:i+self.batch];texts=[tok.apply_chat_template([{'role':'user','content':r['prompt']}],tokenize=False,add_generation_prompt=True,enable_thinking=False)+'Choice:' for r in chunk]
            ids=[tok.encode(s,add_special_tokens=False) for s in texts]
            for text,base in zip(texts,ids):
                labels=[]
                for label in (' A',' B'):
                    full=tok.encode(text+label,add_special_tokens=False)
                    if full[:-1]!=base or len(full)!=len(base)+1:raise ValueError('CHOICE_TOKEN_BOUNDARY_NOT_SINGLE_TOKEN')
                    token=full[-1]
                    if token in tok.all_special_ids or tok.decode([token],clean_up_tokenization_spaces=False).strip()!=label.strip():raise ValueError('INVALID_CHOICE_TOKEN')
                    labels.append(token)
                if labels[0]==labels[1] or (self.labels is not None and labels!=self.labels):raise ValueError('CHOICE_LABEL_DRIFT')
                self.labels=labels
            self.identity['label_token_ids']=self.labels
            lengths=[len(z) for z in ids];pad=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
            data=t.tensor([z+[pad]*(max(lengths)-len(z)) for z in ids],device=self.device);mask=t.arange(data.shape[1],device=self.device)[None,:]<t.tensor(lengths,device=self.device)[:,None]
            with t.inference_mode():
                emb=m.model.embed_tokens(data).float()
                for k,n in enumerate(lengths):
                    mid=n//2;xs.append(t.cat((emb[k,:mid].mean(0),emb[k,mid:n].mean(0))).cpu().numpy())
                v=m.model(input_ids=data,attention_mask=mask,use_cache=False,return_dict=True).last_hidden_state[t.arange(len(chunk),device=self.device),t.tensor(lengths,device=self.device)-1]
                score=(v.float()@(m.lm_head.weight[self.labels[0]]-m.lm_head.weight[self.labels[1]]).float()).cpu().numpy();ys.extend(score.tolist())
            if i%max(self.batch,64)==0:print('NJHE09E TEACHER',i+len(chunk),'/',len(rows),flush=True)
        x=np.asarray(xs,dtype=np.float64);y=np.asarray(ys,dtype=np.float64);assert np.isfinite(x).all() and np.isfinite(y).all();return x,y

class Fixture:
    """Deliberately untrained synthetic source; validates campaign, not intelligence."""
    def __init__(self,a):self.h=16;self.identity={'fixture':True,'not_qwen':True};self.w=np.random.default_rng(57).normal(size=(64,self.h))
    def basis(self):return basis_from_rows(self.w,self.h)
    def read(self,rows):
        x=np.stack([np.random.default_rng(int(hashlib.sha256(r['prompt'].encode()).hexdigest()[:16],16)).normal(size=self.h*2) for r in rows]);y=x[:,0]-.5*x[:,2]+.3*x[:,5]**2;return x,y

def load_model(p):
    with np.load(p,allow_pickle=False) as z:return {k:z[k] for k in z.files}

def he_request(root,phase,rows,x,selected,per_family,repeats):
    # Select complete mirrored pairs, evenly across seed and task family.
    groups={}
    for i,r in enumerate(rows):groups.setdefault((r['seed'],r['family']),{}).setdefault(r['pair'],[]).append(i)
    idx=[i for v in groups.values() for pair in list(v.values())[:per_family] for i in pair]
    inp=root/f'{phase}-he-inputs.npz';np.savez(inp,x=x[idx]);req=dict(inputs=inp.name,input_sha256=digest(inp),repeats=repeats,indices=idx,candidates=selected);save(root/f'{phase}-request.json',req);return req

def docker_trial(a,root,phase):
    name='nanojev-njhe09e-'+uuid.uuid4().hex[:12];cmd=['docker','run','--rm','--init','--name',name,'--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--memory',a.memory,'--memory-swap',a.memory,'--mount',f'type=bind,source={NANO},target=/repo/nanojev,readonly','--mount',f'type=bind,source={root},target=/out','-e',f'OMP_NUM_THREADS={a.threads}','-e',f'OPENBLAS_NUM_THREADS={a.threads}',IMAGE,'python','-u','/repo/nanojev/docker/njhe09e/he.py','--root','/out','--phase',phase]
    try:code=subprocess.run(cmd,timeout=a.he_timeout,check=False).returncode
    except subprocess.TimeoutExpired:
        subprocess.run(['docker','rm','-f',name],timeout=30,check=False);raise RuntimeError('HE_TIME_BUDGET:'+phase)
    path=root/f'{phase}-he.json'
    if not path.is_file():raise RuntimeError(f'HE_REPORT_MISSING:{phase}:{code}')
    result=json.loads(path.read_text());assert result['request_sha256']==digest(root/f'{phase}-request.json'),'HE_REQUEST_DRIFT';return result,code

def attach_he_gold(he,req,rows):
    subset=[rows[i] for i in req['indices']]
    for trial in he['trials']:
        if 'terminal_margins' in trial:
            trial['encrypted_task_metrics']=metrics(trial['terminal_margins'],subset)

def choose(screen,he,slack):
    by={r['id']:r for r in screen};rows=[dict(t,quality=by[t['id']]['screen']['pair_accuracy'],accuracy=by[t['id']]['screen']['accuracy']) for t in he['trials'] if t['status']=='PASS_ENCRYPTED_DIFFERENTIAL']
    if not rows:return [],None
    frontier=pareto(rows,lambda r:r['median_eval_seconds'],lambda r:r['quality']);best=max(r['quality'] for r in rows)
    winner=min((r for r in rows if r['quality']>=best-slack),key=lambda r:(r['median_eval_seconds'],-r['quality'],-r['accuracy'],r['id'],r['lanes']))
    return frontier,winner

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixture',action='store_true');p.add_argument('--clear-only',action='store_true');p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--batch',type=int,default=16);p.add_argument('--cases-per-family',type=int,default=16);p.add_argument('--seeds',type=int,nargs=5,default=list(SEEDS));p.add_argument('--shortlist',type=int,default=5);p.add_argument('--he-pairs-per-family',type=int,default=1);p.add_argument('--he-repeats',type=int,default=2);p.add_argument('--he-timeout',type=int,default=7200);p.add_argument('--memory',default='12g');p.add_argument('--accuracy-slack',type=float,default=.05);p.add_argument('--min-pair-accuracy',type=float);p.add_argument('--output-root',type=Path,default=ROOT);a=p.parse_args(argv)
    if not (1<=a.cases_per_family<=256 and 1<=a.batch<=64 and 1<=a.threads<=16 and 1<=a.shortlist<=14 and 1<=a.he_pairs_per_family<=a.cases_per_family and 1<=a.he_repeats<=10 and a.he_timeout>=60 and 0<=a.accuracy_slack<=1 and (a.min_pair_accuracy is None or 0<=a.min_pair_accuracy<=1) and len(set(a.seeds))==5):p.error('INVALID_BOUNDS')
    root=a.output_root/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]);root.mkdir(parents=True);path=root/'report.json';r=dict(schema='nanojev.he09e.squeeze.v1',status='RUNNING',fixture=a.fixture,production_modified=False,current_game_qualified=False,security_audit='NOT_PERFORMED',scope='synthetic resource reasoning tasks with objective gold, not live game authority',input_boundary='requester tokenization, frozen embedding lookup and fixed two-half pooling (or equal mean of the halves); no contextual inference at requester; encrypted surrogate only',seeds=dict(calibration=a.seeds[:2],screen=a.seeds[2:3],confirmation=a.seeds[3:]),accuracy_slack=a.accuracy_slack,min_pair_accuracy=a.min_pair_accuracy,sources={f.name:digest(f) for f in HERE.glob('*.py')},candidates=[],timing={});persist=lambda:save(path,r);persist();print('NJHE09E REPORT',path,flush=True)
    try:
        if not a.clear_only:
            subprocess.run(['docker','image','inspect',IMAGE],stdout=subprocess.DEVNULL,check=True,timeout=30)
        cases=deck(a.seeds,a.cases_per_family);cal=[v for s in a.seeds[:2] for v in cases[s]];scr=cases[a.seeds[2]];final=[v for s in a.seeds[3:] for v in cases[s]]
        save(root/'deck.json',dict(calibration=cal,screen=scr,confirmation=final));r['deck_sha256']=digest(root/'deck.json');persist()
        source=Fixture(a) if a.fixture else Qwen(a);r['source_model']=source.identity;start=time.perf_counter();basis=source.basis();np.save(root/'basis.npy',basis);r['basis_sha256']=digest(root/'basis.npy');r['timing']['basis_seconds']=time.perf_counter()-start;persist()
        start=time.perf_counter();xc,yc=source.read(cal);xs,ys=source.read(scr);r['timing']['teacher_calibration_screen_seconds']=time.perf_counter()-start;r['teacher_screen']=metrics(ys,scr);r['teacher_calibration']=metrics(yc,cal);persist()
        for cfg in candidates(basis.shape[1]):
            pp=fit(xc,yc,basis,cfg);y=predict(xs,pp);row=dict(cfg,screen=metrics(y,scr),teacher_margin_mae=float(np.mean(np.abs(y-ys))),teacher_sign_agreement=float(np.mean(np.sign(y)==np.sign(ys))),operations=operations(pp));file=root/(cfg['id']+'.npz');np.savez(file,**pp);row.update(file=file.name,sha256=digest(file));r['candidates'].append(row);persist();print('NJHE09E SCREEN',cfg['id'],row['screen']['pair_accuracy'],row['operations']['quadratic_terms'],flush=True)
            for lanes in (1,4):
                if not np.allclose(packed_clear(xs[0],pp,lanes),y[0],rtol=1e-9,atol=1e-9):raise ValueError('PACKED_CLEAR_DIFFERENTIAL')
        ids=shortlist(r['candidates'],a.shortlist);r['shortlist']=ids;selected=[dict(id=t['id'],file=t['file'],sha256=t['sha256'],lanes=[1,4] if t['operations']['quadratic_terms'] else [1]) for t in r['candidates'] if t['id'] in ids];persist()
        if a.clear_only:
            # No proxy timing can choose a baked-in model. Freeze clear shortlist only.
            r['status']='FIXTURE_CLEAR_SCREEN' if a.fixture else 'CLEAR_SCREEN_ONLY';r['he_status']='NOT_RUN';r['winner']=None;persist();return 0
        request=he_request(root,'screen',scr,xs,selected,a.he_pairs_per_family,a.he_repeats);he,code=docker_trial(a,root,'screen');attach_he_gold(he,request,scr);r['screen_he']=he;r['screen_he_exit']=code;front,winner=choose(r['candidates'],he,a.accuracy_slack);r['measured_screen_frontier']=front;r['winner']=winner;persist()
        if not winner or code!=0:r['status']='FRONTIER_NO_MEASURED_CANDIDATE';return 1
        # The decision is frozen before the two confirmation seeds are read.
        chosen=next(t for t in selected if t['id']==winner['id']);chosen=dict(chosen,lanes=[winner['lanes']]);save(root/'frozen-selection.json',chosen);r['selection_sha256']=digest(root/'frozen-selection.json');persist()
        xf,yf=source.read(final);r['teacher_confirmation']=metrics(yf,final);pp=load_model(root/chosen['file']);assert digest(root/chosen['file'])==chosen['sha256'];yp=predict(xf,pp);r['confirmation']=metrics(yp,final);r['confirmation']['per_seed']={str(s):metrics(yp[[v['seed']==s for v in final]],[v for v in final if v['seed']==s]) for s in a.seeds[3:]};persist()
        request=he_request(root,'confirm',final,xf,[chosen],a.he_pairs_per_family,a.he_repeats);he,code=docker_trial(a,root,'confirm');attach_he_gold(he,request,final);r['confirmation_he']=he;r['confirmation_he_exit']=code
        passed=code==0 and len(he['trials'])==1 and he['trials'][0]['status']=='PASS_ENCRYPTED_DIFFERENTIAL';threshold=a.min_pair_accuracy
        if not passed:r['status']='FRONTIER_HE_CONFIRMATION_FAILED'
        elif a.fixture:r['status']='FIXTURE_HE_COMPLETE'
        elif threshold is None:r['status']='MEASURED_FRONTIER_NO_INTELLIGENCE_GATE'
        elif any(v['pair_accuracy']<threshold for v in r['confirmation']['per_seed'].values()):r['status']='FRONTIER_INTELLIGENCE_BELOW_GATE'
        else:r['status']='RESEARCH_BAKE_IN_CANDIDATE';r['bake_in_artifact']=chosen
        return int(not passed or r['status']=='FRONTIER_INTELLIGENCE_BELOW_GATE')
    except Exception as e:r.update(status='BLOCKED',error=f'{type(e).__name__}: {e}');return 1
    finally:persist();print('NJHE09E',r['status'],'REPORT',path,r.get('error',''),flush=True)
if __name__=='__main__':raise SystemExit(main())
