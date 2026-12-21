"""NJLV13: local marked-state diagnostic on frozen Qwen, no security qualification."""
from __future__ import annotations
import argparse
import statistics
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import torch
from tools import nanojev_bounded_recovery as B
from tools import nanojev_joint_recovery as J
from tools import nanojev_native_latent_verification as L

TRAIN = [
    "Define a polygon in one sentence.", "What gas is commonly used in party balloons?",
    "Why is exercise useful to the human body?", "Name a fruit that grows on a vine.",
    "What is the capital of Japan?", "Explain why leaves fall in autumn.",
    "What is the opposite of evaporation?", "Name a musical instrument with strings.",
    "Calculate eight multiplied by nine.", "Describe what a microscope is used for.",
    "How many days are in a leap year?", "Give a common example of a liquid.",
    "What is the main role of the lungs?", "What type of animal is a dolphin?",
    "Explain why we see shadows.", "What is the purpose of a dictionary?",
    "Which planet is closest to the Sun?", "Name a common material used to make paper.",
    "How many sides does a hexagon have?", "What is the usual unit for measuring distance?",
    "Describe the difference between an ocean and a lake.", "Name a source of renewable energy.",
    "What does a bee collect from flowers?", "What is the square root of sixty-four?",
]
TEST = [
    "What is the main function of the kidneys?", "Calculate thirteen plus twenty-nine.",
    "Why do we use seat belts?", "What is a peninsula?",
    "Name the largest land animal.", "What does a barometer measure?",
    "How many degrees are in a right angle?", "What is a common use of copper?",
    "Describe what happens when ice melts.", "What is the capital of Italy?",
    "Why are roots important for plants?", "Name an instrument played by striking keys.",
]

def fit(x,y,penalty=.1):
    x=np.asarray(x,dtype=np.float64);y=np.asarray(y,dtype=np.float64)
    mx=x.mean(0);my=y.mean(0);xc=x-mx
    gram=xc@xc.T
    lam=max(float(np.trace(gram)/len(x))*penalty,1e-12)
    w=xc.T@np.linalg.solve(gram+lam*np.eye(len(x)), y-my)
    return mx,my,w

def predict(m,x):
    mx,my,w=m
    return (np.asarray(x,dtype=np.float64)-mx)@w+my

def accuracy(pred,y):
    return int(np.sum(pred.argmax(-1)==y))

@torch.inference_mode()
def condition(model,ids,completions):
    emb=model.get_input_embeddings()
    e=emb(ids)[0]
    c=emb(ids.new_tensor(completions))
    # Cheap known token features. No reference hidden state, no transformer.
    return torch.cat((e.mean(0),e[-1],c.mean(0))).cpu().numpy()

@torch.inference_mode()
def collect(model,engine,channel,texts,budget,progress):
    data=[]
    head=model.get_output_embeddings()
    for i,txt in enumerate(texts):
        ids=torch.tensor([engine.tokenize(txt).tolist()])
        ct,ch,_,_=J.generate(model,channel,ids,None,"clean",budget,engine.eos)
        x=model.get_input_embeddings()(ids)
        mark=channel(x.expand(4,-1,-1),ids.new_tensor([0,1,2,3]))
        L.need(float(B.relative(x.expand_as(mark),mark).max())<=channel.cap+1e-7,"CAP")
        suffix=model.get_input_embeddings()(ids.new_tensor([ct[:-1]])).expand(5,-1,-1)
        inp=torch.cat((torch.cat((x,mark),0),suffix),1)
        start=time.perf_counter()
        out=model.model(inputs_embeds=inp,use_cache=False,output_hidden_states=True,return_dict=True)
        logits=head(out.last_hidden_state[:,-len(ct):])
        pred=logits.argmax(-1)
        direct_ms=(time.perf_counter()-start)*1000
        target=ids.new_tensor(ct)
        L.need(bool((pred[0]==target).all()),"CLEAN_NUMERICAL_DRIFT")
        h=torch.stack([v[:,-len(ct):].mean(1) for v in out.hidden_states]).cpu().numpy()
        # [layer, clean + four classes, width]. Full final layer for fidelity.
        L.need(len(h)==model.config.num_hidden_layers+1,"LAYER_COUNT")
        f=condition(model,ids,ct)
        data.append(dict(h=h,cond=f,preserved=(pred[1:]==target).all(-1).cpu().numpy(),
                         count=len(ct),prompt_tokens=int(ids.numel()),direct_batch_ms=direct_ms))
        progress(i+1,len(texts))
    return data

def analyze(train,test):
    th=np.stack([r["h"] for r in train]);vh=np.stack([r["h"] for r in test])
    tx=np.stack([r["cond"] for r in train]);vx=np.stack([r["cond"] for r in test])
    ty=np.tile(np.arange(4),len(train));vy=np.tile(np.arange(4),len(test))
    y=np.eye(4)[ty]
    res=[];final=None
    for layer in range(th.shape[1]):
        tc=th[:,layer,0];vc=vh[:,layer,0]
        tm=th[:,layer,1:];vm=vh[:,layer,1:]
        delta=vm-vc[:,None,:]
        # Class-specific variation separates challenge dependence from shared encoder distortion.
        inter=vm-vm.mean(1,keepdims=True)
        signal=float(np.sqrt(np.mean(inter.astype(np.float64)**2)))
        nuisance=float(np.sqrt(np.mean((vc-vc.mean(0)).astype(np.float64)**2)))
        baseline=fit(tx,tc)
        # Estimate clean hidden state from prompt plus reference token IDs learned on training prompts.
        tr_res=tm-predict(baseline,tx)[:,None]
        vr_res=vm-predict(baseline,vx)[:,None]
        width=tm.shape[-1]
        plain=fit(tm.reshape(-1,width),y)
        conditioned=fit(tr_res.reshape(-1,width),y)
        oracle=fit((tm-tc[:,None]).reshape(-1,width),y)
        clean_scores=predict(conditioned,vc-predict(baseline,vx))
        marked_scores=predict(conditioned,vr_res.reshape(-1,width))
        pres=np.concatenate([r["preserved"] for r in test])
        joint=int(np.sum((marked_scores.argmax(-1)==vy)&pres))
        res.append(dict(layer=layer,paired_delta_rms=float(np.sqrt(np.mean(delta.astype(np.float64)**2))),
                   class_signal_rms=signal,clean_prompt_variation_rms=nuisance,
                   signal_to_variation=signal/max(nuisance,1e-30),
                   plain_hits=accuracy(predict(plain,vm.reshape(-1,width)),vy),
                   conditioned_hits=accuracy(marked_scores,vy),oracle_hits=accuracy(predict(oracle,delta.reshape(-1,width)),vy),
                   clean_control_hits=accuracy(np.repeat(clean_scores,4,axis=0),vy),conditioned_joint=joint,
                   trials=len(vy)))
        if layer==th.shape[1]-1:final=(baseline,conditioned,plain)
    return res,final

@torch.inference_mode()
def actual(model,engine,channel,texts,budget,decoders):
    baseline,conditioned,plain=decoders
    rows=[]
    for idx,txt in enumerate(texts):
        ids=torch.tensor([engine.tokenize(txt).tolist()])
        ct,_,_,_=J.generate(model,channel,ids,None,"clean",budget,engine.eos)
        for k in range(4):
            tt,h,enc,sent=J.generate(model,channel,ids,ids.new_tensor([k]),"prompt",budget,engine.eos)
            start=time.perf_counter()
            reconstructed=model.get_output_embeddings()(h).argmax(-1).tolist()
            head_ms=1000*(time.perf_counter()-start)
            start=time.perf_counter()
            f=condition(model,ids,reconstructed)
            z=h.mean(0).cpu().numpy()
            pred=int(predict(conditioned,z-predict(baseline,f)).argmax())
            ext=1000*(time.perf_counter()-start)
            rows.append(dict(prompt=idx,label=k,pooled=pred==k,preserved=tt==ct,
                             joint=pred==k and tt==ct,head_match=reconstructed==tt,
                             requester_ms=enc+head_ms+ext,extract_ms=ext,
                             payload_bytes=sent+h.numel()*h.element_size()))
        print("NJLV13 ACTUAL",idx+1,len(texts),flush=True)
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--cap",type=float,default=.015)
    p.add_argument("--new-tokens",type=int,default=8)
    p.add_argument("--threads",type=int,default=4)
    a=p.parse_args()
    path=a.output or L.ROOT/"runtime/reports/nanojev-latent/NJLV13"/uuid.uuid4().hex/"report.json"
    r=dict(schema="nanojev.njlv13.signal.v1",status="RUNNING",scope="LOCAL_HONEST_DIAGNOSTIC_ONLY",
           security_qualified=False,production_admitted=False,completion_binding_proven=False,
           privacy_backend_used=False,cap=a.cap,new_tokens=a.new_tokens,
           source_sha256=L.file_sha(__file__),checkpoint_sha256=L.file_sha(a.checkpoint),
           train_prompts=TRAIN,test_prompts=TEST)
    print("NJLV13 REPORT",path,flush=True);L.save(path,r)
    try:
        L.need(0<=a.cap<=.015 and 1<=a.new_tokens<=32 and 1<=a.threads<=64,"ARGS")
        L.need(len(set(TRAIN+TEST))==len(TRAIN+TEST),"SPLIT_OVERLAP")
        torch.set_num_threads(a.threads)
        model,engine,r["model"]=J.load(SimpleNamespace(engine="native",device="cpu",threads=a.threads))
        model.eval().requires_grad_(False)
        scale=model.get_input_embeddings().weight[:2048].square().mean().sqrt().item()
        channel=B.Bounded(model.config.hidden_size,4,scale,a.cap)
        B.restore(channel,a.checkpoint,r["model"]["revision"],scale)
        train=collect(model,engine,channel,TRAIN,a.new_tokens,lambda i,n:print("NJLV13 TRAIN_DATA",i,n,flush=True))
        test=collect(model,engine,channel,TEST,a.new_tokens,lambda i,n:print("NJLV13 TEST_DATA",i,n,flush=True))
        r["layers"],decoders=analyze(train,test)
        r["teacher_forced_preserved"]=int(sum(np.sum(q["preserved"]) for q in test))
        r["teacher_forced_trials"]=4*len(test)
        L.save(path,r)
        print("NJLV13 FINAL_LAYER",r["layers"][-1],flush=True)
        r["actual_rows"]=actual(model,engine,channel,TEST[:4],a.new_tokens,decoders)
        rr=r["actual_rows"]
        r["actual_summary"]=dict(samples=len(rr),**{k:sum(q[k] for q in rr) for k in ("pooled","preserved","joint","head_match")},
            median_requester_ms=statistics.median(q["requester_ms"] for q in rr),
            median_extract_ms=statistics.median(q["extract_ms"] for q in rr),
            median_payload_bytes=statistics.median(q["payload_bytes"] for q in rr))
        r["status"]="NATIVE_RESEARCH_ONLY"
    except Exception as exc:
        r.update(status="BLOCKED_OR_FAILED",error=repr(exc));raise
    finally:
        L.save(path,r);print("NJLV13",r["status"],path,flush=True)

if __name__=="__main__":main()
