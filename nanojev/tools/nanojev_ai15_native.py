"""Native frozen readout bridges for AI15. No fitting, checkpoint writes, or oracle inputs."""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import gc, math, os, random
from tools import nanojev_ai15 as A
from tools import nanojev_thinking_campaign as ai14

# When run with python -m, import A's public helpers only (no command execution).
def tok_ids(tok,text,*,special=False):return list(tok(text,add_special_tokens=special)['input_ids'])
def tok_signature(tok):
    return A.digest({'vocab':tok.get_vocab(),'special':sorted(tok.all_special_ids),'bos':tok.bos_token_id,'eos':tok.eos_token_id})
def check_tokenizer(tok,reference):A.need(tok_signature(tok)==reference,'AI15_TOKENIZER_IDENTITY_MISMATCH')
def release():
    gc.collect()
    import torch
    if torch.cuda.is_available():torch.cuda.empty_cache()
def torch_admit(a):
    import torch
    torch.set_num_threads(a.threads)
    if a.device=='cuda':
        A.need(torch.cuda.is_available(),'CUDA_UNAVAILABLE')
        free,total=torch.cuda.mem_get_info();A.need(free>=3*1024**3,'CUDA_FREE_MEMORY_BELOW_3_GIB_USE_CPU_OR_WAIT_FOR_OTHER_WORK')
    return torch

def reference_tokenizer():
    from transformers import AutoTokenizer
    tok=AutoTokenizer.from_pretrained(ai14.s.MODEL,revision=ai14.s.REVISION,local_files_only=True,trust_remote_code=False)
    A.need(ai14.s.digest(tok.chat_template)==ai14.b.TEMPLATE_SHA,'AI14_TEMPLATE_DRIFT')
    return tok

def finite(x):
    v=float(x);A.need(math.isfinite(v),'NONFINITE_NATIVE_OUTPUT');return v

def native_ids(tok,question,body,side,*,special=False,max_length=2048):
    ids=tok_ids(tok,question,special=special)
    full,_=A.augmented(ids,body,side,separator=tok_ids(tok,'\n\n'))
    A.need(0<len(full)<=max_length,'NATIVE_CONTEXT_LIMIT_NO_TRUNCATION');return full

def chat_bounds(tok,question):
    rendered=tok.apply_chat_template([{'role':'user','content':question}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
    start=rendered.rfind(question);A.need(start>=0,'CHAT_QUESTION_LOST')
    encoded=tok(rendered,add_special_tokens=False,return_offsets_mapping=True);ids=list(encoded['input_ids'])
    indexes=[i for i,(x,y) in enumerate(encoded['offset_mapping']) if y>x and x<start+len(question) and y>start]
    A.need(bool(indexes),'NO_QUESTION_TOKENS');A.need(ids==ai14.b.base_tokens(tok,question)[1],'CHAT_BASELINE_DRIFT')
    # Token boundaries may include adjacent whitespace; never retokenize the
    # question or remove any native token. Both intervention positions are fixed.
    return ids,(indexes[0],indexes[-1]+1)

class Vocabulary:
    heads=('vocabulary',)
    def __init__(self,a,torch,tok,model):
        self.a=a;self.tok=tok;self.model=model;self.torch=torch;self.generate,_,self.stops=ai14.b.hf_callbacks(torch,model,tok,a.device)
        self.identity={'model':ai14.s.MODEL,'revision':ai14.s.REVISION,'tokenizer':tok_signature(tok),'template':ai14.b.TEMPLATE_SHA,'device':a.device,'dtype':'float32','torch':torch.__version__,'target':'root or documented frontier result','native_readout':'empty-thinking chat generation; body inserted adjacent to user question'}
    def eligible(self,c):return c['population'] in ('math','game')
    def donor(self,group,s,forbidden=()):
        subject=group.replace(':',' ').replace('_',' ');rng=random.Random(s)
        styles=['Describe the reusable internal computation steps and error checks.','Analyze a general algorithm and its representation invariants.','Explain how to maintain the intermediate relationships and avoid mistakes.','Work through the abstract procedure in depth, without choosing specific operands.']
        failures=[]
        for attempt in range(6):
            q=f'For the research topic {subject}, {rng.choice(styles)} Consider {rng.choice(["ordering and decomposition","structural constraints","representation and precision","alternative intermediate encodings"])}. Use placeholders only, no concrete problem, numerical answer, or solved example. Reason in detail before concluding.'
            try:
                p=ai14.b.base_tokens(self.tok,q)[3];g=self.generate(p,384,151668);body,term=ai14.b.extract_candidate(self.tok,g,self.stops,384)
                A.need(len(body)>=128 and len(set(body[:32]))>1,'DONOR_INSUFFICIENT_LENGTH_OR_VARIATION');A.need(A.digest(body) not in forbidden,'DONOR_DUPLICATE');A.need(not set(body)&set(self.tok.all_special_ids),'DONOR_SPECIAL_TOKEN')
                return body,{'question':q,'seed':s,'attempt':attempt,'termination':term,'tokens':len(body),'sha256':A.digest(body),'model_revision':ai14.s.REVISION}
            except Exception as e:failures.append(str(e))
        raise ValueError('DONOR_CAPTURE_FAILED:'+str(failures))
    def predict(self,c,body,side):
        question=c['prompt']
        if c['population']=='game':question+='\nReturn only the requested numerical result (not a worked solution).'
        ids,bounds=chat_bounds(self.tok,question);full,_=A.augmented(ids,body,side,bounds,separator=tok_ids(self.tok,'\n\n'))
        A.need(len(full)+128<=int(self.model.config.max_position_embeddings),'VOCAB_CONTEXT_LIMIT')
        g=self.generate(full,128,None)
        if g and g[-1] in self.stops:g=g[:-1]
        # Do not silently extract a number from an invalid generated explanation.
        return {'vocabulary':self.tok.decode(g,skip_special_tokens=False,clean_up_tokenization_spaces=False).strip()}

@contextmanager
def open_vocab(a):
    torch=torch_admit(a);from transformers import AutoModelForCausalLM
    tok=reference_tokenizer();model=AutoModelForCausalLM.from_pretrained(ai14.s.MODEL,revision=ai14.s.REVISION,local_files_only=True,trust_remote_code=False,dtype=torch.float32).to(a.device).eval().requires_grad_(False)
    A.need(getattr(model.config,'_commit_hash',None)==ai14.s.REVISION,'AI14_BACKBONE_REVISION_DRIFT')
    try:yield Vocabulary(a,torch,tok,model)
    finally:del model;release()

class Dual:
    heads=('dual_direct','dual_complex')
    def __init__(self,a,torch,model,tok,net,cfg,identity):self.a=a;self.torch=torch;self.model=model;self.tok=tok;self.net=net;self.cfg=cfg;self.identity=identity
    def eligible(self,c):return c['population']=='math' and 'native_state' in c
    def predict(self,c,body,side):
        state=c['native_state'];ids=native_ids(self.tok,state,body,side,max_length=self.cfg['max_tokens']);x=self.torch.tensor([ids],device=self.a.device)
        with self.torch.inference_mode():
            h=self.model.backbone.get_decoder()(input_ids=x,attention_mask=self.torch.ones_like(x),use_cache=False,return_dict=True).last_hidden_state[:,-1,:].float();out=self.net(h,self.cfg['scale'])
        self.last_activation=h[0].detach().cpu().tolist()
        return {'dual_direct':finite(out['direct_number'][0]),'dual_complex':finite(out['complex_number'][0])}

def locate_dual(a):
    from tools import nanojev_qwen_numeric_dual_cutover as cut
    roots=[Path.home()/'NanoJev'/'runs',A.ROOT/'runtime/reports']
    def candidates(schema):
        result=[]
        for root in roots:
            if not root.is_dir():continue
            for cfg in root.rglob('run_config.json'):
                p=cfg.parent/'best.pt'
                if not p.is_file():continue
                try:r=A.read(cfg)
                except (ValueError,OSError):continue
                if r.get('schema')==schema:result.append(p.resolve())
        return sorted(set(result))
    paths=candidates(cut.SCHEMA) if not a.dual_checkpoint else [a.dual_checkpoint.resolve()]
    A.need(len(paths)==1,'DUAL_CHECKPOINT_SELECTION_REQUIRED:'+str(paths));p=paths[0];cfg=A.read(p.parent/'run_config.json')
    def parent(path,schema,sha):
        if path:return path.resolve()
        matches=[q for q in candidates(schema) if A.ai14.file_sha(q)==sha];A.need(len(matches)==1,'DUAL_PARENT_SELECTION_REQUIRED:'+str(matches));return matches[0]
    st=parent(a.stage1_checkpoint,cut.PARENT_SCHEMA,cfg['stage1_parent_sha256']);pc=A.read(st.parent/'run_config.json')
    from tools import nanojev_hybridlink_micro_reduction as micro
    text=parent(a.text_checkpoint,micro.SCHEMA,pc['text_parent_sha256']);return p,st,text,cfg

@contextmanager
def open_dual(a,plan):
    from tools import nanojev_qwen_numeric_dual_cutover as cut
    from tools import nanojev_qwen_zero_line_backbone as zero
    from tools import nanojev_numeric_complex_contract as nc
    torch=torch_admit(a);p,st,text,cfg=locate_dual(a);aa=SimpleNamespace(**vars(a));aa.checkpoint=str(p);aa.stage1_checkpoint=str(st);aa.text_checkpoint=str(text);aa.allow_model_download=False
    s=cut.stage1();parent,pc=cut.load_parent(aa);A.need(cfg['schema']==cut.SCHEMA and cfg['stage']=='train-dual-readouts' and cfg['stage1_parent_sha256']==cut.file_hash(st) and cfg['stage1_run_config_hash']==cut.base.digest(parent),'DUAL_PARENT_CONFIG_DRIFT')
    ck=torch.load(p,map_location='cpu',weights_only=True);A.need(ck['schema']==cut.SCHEMA and ck['config_hash']==cut.base.digest(cfg),'DUAL_CHECKPOINT_DRIFT')
    model,tok,probe,sources,frozen,dirs=cut._load_qwen(s,aa,parent,pc);A.need(sources==cfg['source_sha256'] and frozen==cfg['frozen_sha256'],'DUAL_BACKBONE_DRIFT')
    zero.restore_lora(model.backbone,ck['lora']);model.backbone.eval().requires_grad_(False);probe.load_state_dict(ck['probe'],strict=True);probe.eval().requires_grad_(False)
    net=nc._numeric_head(int(model.backbone.config.hidden_size),a.device);net.load_state_dict(ck['numeric'],strict=True);net.eval().requires_grad_(False);check_tokenizer(tok,tok_signature(reference_tokenizer()))
    identity={'checkpoint':str(p),'checkpoint_sha256':cut.file_hash(p),'stage1_sha256':cut.file_hash(st),'text_sha256':cut.file_hash(text),'config_sha256':cut.file_hash(p.parent/'run_config.json'),'frozen_sha256':frozen,'source_sha256':sources,'tokenizer':tok_signature(tok),'native_readout':'last decoder token; next reduction, not root answer','device':a.device,'torch':torch.__version__}
    adapter=Dual(a,torch,model,tok,net,cfg,identity)
    # Baseline activation/readout parity against the original implementation.
    for c in [x for x in plan['survey'] if adapter.eligible(x)][:2]:
        expected=cut.numeric_label(c['native_state']);A.need(expected==c['native_expected'],'DUAL_ORACLE_LABEL_DRIFT')
        with torch.inference_mode():h=s._encode(model.backbone,tok,[c['native_state']],a.device,1,cfg['max_tokens']);v=net(h,cfg['scale'])
        pred=adapter.predict(A.public(c),[],0)
        A.need(all(math.isclose(pred[k],finite(v[f'{branch}_number'][0]),rel_tol=1e-5,abs_tol=1e-5) for k,branch in [('dual_direct','direct'),('dual_complex','complex')]),'DUAL_NATIVE_BASELINE_PARITY')
    try:yield adapter
    finally:del adapter,model,net;release()

class Wide:
    heads=('wide',)
    def __init__(self,a,torch,tok,model,net,max_length,identity):self.a=a;self.torch=torch;self.tok=tok;self.model=model;self.net=net;self.max_length=max_length;self.identity=identity
    def eligible(self,c):return c['population']=='game'
    def predict(self,c,body,side):
        from tools import nanojev_qwen_c0_compressive_train as C
        ids=native_ids(self.tok,c['prompt'],body,side,special=True,max_length=self.max_length);x=self.torch.tensor([ids],device=self.a.device)
        with self.torch.inference_mode():
            out=self.model(input_ids=x,attention_mask=self.torch.ones_like(x),output_hidden_states=True,return_dict=True,use_cache=False);h=out.hidden_states[-1][:,-1,:].float().cpu().numpy()
        self.last_activation=h[0].tolist()
        y,_=C.eval_heads(self.torch,self.net,h,None,0.,1.,self.a.device,1);return {'wide':finite(y[0])}

def choose_gamer_run(a):
    if a.gamer_run:return a.gamer_run.resolve()
    root=A.ROOT/'runtime/reports/gamer-v1';runs=[]
    for w in root.rglob('wide.pt'):
        if w.parent.name!='to_numerical':continue
        p=w.parent.parent
        if all((p/x).is_file() for x in ('handoff_manifest.json','handoff.json','lora/report.json','to_numerical/report.json','certified_pairs.jsonl')):runs.append(p.resolve())
    A.need(bool(runs),'NO_FINALIZED_GAMER_WIDE_RUN')
    # No selection on accuracy: prefer largest documented registry, then latest
    # finalized report timestamp, then pathname for deterministic ties.
    def priority(p):
        m=A.read(p/'handoff_manifest.json');g=m.get('number_of_verified_games',m.get('games',m.get('game_count',0)));count=len(g) if isinstance(g,(list,dict)) else int(g or 0)
        return (count,(p/'to_numerical/report.json').stat().st_mtime_ns,str(p))
    return max(runs,key=priority)

@contextmanager
def open_wide(a,plan):
    from tools import nanojev_gamer_v1_handoff as H
    from tools import nanojev_qwen_c0_compressive_train as C
    torch=torch_admit(a);run=choose_gamer_run(a);manifest=A.read(run/'handoff_manifest.json');wp=run/'to_numerical/wide.pt';report=A.read(run/'to_numerical/report.json')
    state=torch.load(wp,weights_only=True,map_location='cpu');model_id=state['backbone_model'];aa=SimpleNamespace(output=str(run),model=model_id,allow_experimental=True)
    adapter,lr=H.load_frozen_adapter(aa,manifest);H.assert_switch(aa,manifest,lr)
    A.need(state['variant']=='wide' and state['hidden']==list(C.VARIANTS['wide']) and state['normalization']=='signed_log1p_exact_target' and state['dataset_sha256']==manifest['dataset_sha256'] and state['original_prompt_corpus_sha256']==manifest['original_prompt_corpus_sha256'] and state['frozen_adapter_sha256']==lr['best_adapter_sha256'] and report['best_step']==state['best_step'],'GAMER_WIDE_CONTRACT_DRIFT')
    A.need(A.ai14.file_sha(run/'certified_pairs.jsonl')==manifest['dataset_sha256'],'GAMER_DATASET_DRIFT')
    historical={A.textsha(__import__('json').loads(line)['prompt_08']) for line in (run/'certified_pairs.jsonl').read_text(encoding='utf-8-sig').splitlines() if line.strip()};A.need(not historical&{c['prompt_sha256'] for c in plan['survey']+plan['confirmation'] if c['population']=='game'},'GAMER_HISTORICAL_PROMPT_OVERLAP')
    # Original tokenizer and native Wide head, not a head attached to raw AI14 Qwen.
    _,tok,model=H.model_components(model_id,a.device,adapter_dir=adapter);model.eval().requires_grad_(False);check_tokenizer(tok,tok_signature(reference_tokenizer()))
    net=C.make_network(torch,state['input_width'],C.VARIANTS['wide']).to(a.device);net.load_state_dict(state['model'],strict=True);net.eval().requires_grad_(False)
    caps=set()
    import json, numpy as np
    for cache in (run/'to_numerical/feature_cache').glob('*.npz'):
        with np.load(cache,allow_pickle=False) as f:
            receipt=json.loads(f['identity'].item());A.need(receipt['adapter_sha256']==lr['best_adapter_sha256'],'WIDE_FEATURE_CACHE_IDENTITY_DRIFT');caps.add(int(receipt['max_length']))
    A.need(len(caps)<=1,'WIDE_NATIVE_CAP_DRIFT');max_length=next(iter(caps)) if caps else int(A.read(run/'handoff.json').get('max_length',lr.get('max_length',2048)))
    # Only use the model's context limit if no historical cap is recorded.
    max_length=min(max_length,int(model.config.max_position_embeddings))
    identity={'run':str(run),'checkpoint_sha256':A.ai14.file_sha(wp),'adapter_sha256':lr['best_adapter_sha256'],'dataset_sha256':manifest['dataset_sha256'],'model':model_id,'report_sha256':A.ai14.file_sha(run/'to_numerical/report.json'),'tokenizer':tok_signature(tok),'native_readout':'original prompt last hidden state, C0 Wide corrected signed log','max_length':max_length,'device':a.device,'torch':torch.__version__}
    obj=Wide(a,torch,tok,model,net,max_length,identity)
    for c in [v for v in plan['survey'] if obj.eligible(v)][:2]:
        h=H.capture_original_features(torch,model,tok,[{'prompt_08':c['prompt']}],a.device,batch_size=1,max_length=max_length);y,_=C.eval_heads(torch,net,h,None,0.,1.,a.device,1)
        A.need(math.isclose(obj.predict(A.public(c),[],0)['wide'],float(y[0]),rel_tol=1e-4,abs_tol=1e-4),'WIDE_NATIVE_BASELINE_PARITY')
    try:yield obj
    finally:
        A.need(A.ai14.file_sha(wp)==identity['checkpoint_sha256'] and H.file_tree_sha256(adapter)==identity['adapter_sha256'],'WIDE_SOURCE_CHANGED_DURING_SURVEY');del obj,model,net;release()

class Semantic:
    heads=('semantic',)
    def __init__(self,a,I,x,models,identity):self.a=a;self.I=I;self.x=x;self.models=models;self.identity=identity
    def eligible(self,c):return c['population']=='semantic'
    def predict(self,c,body,side):
        import torch
        I=self.I;comp,readers,nets,model,tok,S,ctrl=self.models;p=I.B.prepare_prompt(tok,c['prompt']);indices=[i for i,v in enumerate(p['eligible']) if bool(v)];ids=p['ids'][0].tolist()
        full,mapping=A.augmented(ids,body,side,(indices[0],indices[-1]+1),separator=tok_ids(tok,'\n\n'));A.need(len(full)<=2048,'SEMANTIC_CONTEXT_LIMIT')
        temp=dict(p,ids=torch.tensor([full],dtype=torch.long),attention=torch.ones((1,len(full)),dtype=torch.long));ori=I.m.capture(model,temp,None,self.a.device);ref=I.m.capture(model,temp,S,self.a.device)
        # Restore native token coordinates: donor tokens never enter the G1
        # candidate lattice or G2 endpoint inventory. Suffix is a causal control.
        states={f'original_{k}':v[mapping] for k,v in ori.items()};states.update({f'S_{k}':v[mapping] for k,v in ref.items() if k!=0})
        self.last_activation=states['original_28'][indices].float().mean(dim=0).tolist()
        views,union,errors=I.g1_extract(comp,readers,states,p,self.x[3][1],self.a.device);view=views['0115_selected'];q=I.g2_extract(states,p,view,nets,self.x[4],'normal')
        return {'semantic':{'objects':view['objects'],'edges':q['predictions']['new_integrated'],'decoder_errors':errors}}

@contextmanager
def open_semantic(a,plan):
    from safetensors.torch import load_file
    from tools import nanojev_gamer_v1_semantic_integrity_probe as I
    torch=torch_admit(a);root=a.semantic_root.resolve();aa=SimpleNamespace(root=str(root),device=a.device,cached=12,cache_only=False,command='predict');x=I.setup(aa)
    fresh=[{'case_id':c['id'],'base_id':c['id'],'family':c['family'],'mode':'AI15','cohort':'new_survey','prompt':c['prompt'],'prompt_sha256':c['prompt_sha256']} for c in plan['survey']+plan['confirmation'] if c['population']=='semantic']
    model,tok,comp,ctrl,S,sig,lin=I.T.load(str(root),{'ai15':fresh},a.device);A.need(sig==x[3][0][-1]['frozen_g1'],'SEMANTIC_G1_LINEAGE_DRIFT');check_tokenizer(tok,tok_signature(reference_tokenizer()))
    readers={};folder=x[3][0][0]
    for arm in I.f.ARMS:
        _,ls,kind=I.m.ARMS[arm];net=I.m.Reader(comp.head,ls,kind).to(a.device);net.load_state_dict(load_file(str(folder/arm/'selected.safetensors')),strict=True);readers[arm]=net.eval().requires_grad_(False)
    nets=I.lab.readers_for(aa,x[1],x[4]);A.need(all(set(x[4]['policies'][k]['arms'])<=set(nets) for k in I.G2_POLICIES),'SEMANTIC_POLICY_ARMS_MISSING')
    identity={'root':str(root),'prior':x[-1],'frozen_g1':sig,'reference_lineage':lin,'reader_sha256':{k:A.ai14.file_sha(folder/k/'selected.safetensors') for k in readers},'tokenizer':tok_signature(tok),'native_readout':'G1 0115 selected, G2 0116 new integrated, original coordinates','device':a.device,'torch':torch.__version__}
    obj=Semantic(a,I,x,(comp,readers,nets,model,tok,S,ctrl),identity)
    c=next(v for v in plan['survey'] if obj.eligible(v));p=I.B.prepare_prompt(tok,c['prompt']);ori=I.m.capture(model,p,None,a.device);ref=I.m.capture(model,p,S,a.device);states={f'original_{k}':v for k,v in ori.items()};states.update({f'S_{k}':v for k,v in ref.items() if k!=0});views,_,errors=I.g1_extract(comp,readers,states,p,x[3][1],a.device);q=I.g2_extract(states,p,views['0115_selected'],nets,x[4],'normal');expected={'objects':views['0115_selected']['objects'],'edges':q['predictions']['new_integrated'],'decoder_errors':errors};A.need(obj.predict(A.public(c),[],0)['semantic']==expected,'SEMANTIC_NATIVE_BASELINE_PARITY')
    try:yield obj
    finally:
        A.need(all(not p.requires_grad and p.grad is None for n in [model,comp.head,ctrl,*readers.values(),*nets.values()] for p in n.parameters()),'SEMANTIC_TRAINING_DETECTED');del obj,model,comp,readers,nets;release()
