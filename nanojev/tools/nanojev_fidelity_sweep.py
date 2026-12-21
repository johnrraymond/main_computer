"""NJLV12C: controlled local Qwen fidelity / recovery sweep, research only."""
from __future__ import annotations
import argparse
import json
import statistics
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import torch
from tools import nanojev_bounded_recovery as B
from tools import nanojev_joint_recovery as J
from tools import nanojev_native_latent_verification as L

CAPS = (0., .01, .02, .03, .05, .075, .10, .15, .20, .30, .40)
VALIDATION = [
    "What is the freezing point of water in Celsius at normal pressure?",
    "Name the organ responsible for pumping blood through the body.",
    "Give the result of adding seven and eleven.",
    "What is the name of the process in which plants make sugar from light?",
    "In one short sentence, describe what a telescope does.",
    "Which continent is Brazil in?",
    "Name the three primary colors of light.",
    "What does a compass indicate?",
]

@torch.inference_mode()
def reference(model, channel, engine, texts, budget):
    out=[]
    for text in texts:
        ids=torch.tensor([engine.tokenize(text).tolist()])
        ct,ch,_,_=J.generate(model,channel,ids,None,"clean",budget,engine.eos)
        out.append((ids,ct,ch))
    return out

@torch.inference_mode()
def assess(model, channel, refs, cap):
    """Fixed clean-prefix test. A matching greedy argmax at each step implies
    the same deterministic sequence, subject to numerical execution differences."""
    channel.cap=cap
    rows=[]
    head=model.get_output_embeddings()
    for i,(ids,ct,ch) in enumerate(refs):
        x=model.get_input_embeddings()(ids).expand(4,-1,-1)
        labels=ids.new_tensor([0,1,2,3])
        mark=channel(x,labels)
        ratio=B.relative(x,mark)
        L.need(float(ratio.max()) <= cap+1e-7,"CAP_VIOLATION")
        suffix=model.get_input_embeddings()(ids.new_tensor([ct[:-1]])).expand(4,-1,-1)
        h=model.model(inputs_embeds=torch.cat((mark,suffix),1),use_cache=False,
                      return_dict=True).last_hidden_state[:,-len(ct):]
        logits=head(h)
        actual=logits.argmax(-1)
        pooled=channel.predict(h).mean(1).argmax(-1)
        ref=ids.new_tensor(ct)
        # Top-1 margin on the clean trajectory, plus changed distributions.
        clean_lp=head(ch).log_softmax(-1)
        kl=(clean_lp.exp()[None]*(clean_lp[None]-logits.log_softmax(-1))).sum(-1).mean(-1)
        for k in range(4):
            same=bool((actual[k]==ref).all())
            rows.append(dict(prompt=i,label=k,cap=cap,
                max_relative=float(ratio[k].max()),
                preserved=same,pooled=bool(pooled[k]==k),joint=same and bool(pooled[k]==k),
                token_matches=int((actual[k]==ref).sum()),tokens=len(ct),
                mean_kl=float(kl[k])))
    return rows

def summary(rows):
    return dict(samples=len(rows), preserved=sum(r["preserved"] for r in rows),
                pooled=sum(r["pooled"] for r in rows),joint=sum(r["joint"] for r in rows),
                token_matches=sum(r["token_matches"] for r in rows),tokens=sum(r["tokens"] for r in rows),
                max_relative=max(r["max_relative"] for r in rows),
                median_kl=statistics.median(r["mean_kl"] for r in rows))

@torch.inference_mode()
def actual(model,channel,engine,refs,budget,cap):
    channel.cap=cap
    rows=[]
    for i,(ids,ct,ch) in enumerate(refs):
        for k in range(4):
            key=ids.new_tensor([k])
            tt,h,enc,sent=J.generate(model,channel,ids,key,"prompt",budget,engine.eos)
            start=time.perf_counter()
            pred=channel.predict(h).mean(0).argmax().item()
            ext=(time.perf_counter()-start)*1000
            start=time.perf_counter()
            reconstructed=model.get_output_embeddings()(h).argmax(-1).tolist()
            head_ms=(time.perf_counter()-start)*1000
            rows.append(dict(prompt=i,label=k,pooled=pred==k,preserved=tt==ct,
                             joint=pred==k and tt==ct,head_match=reconstructed==tt,
                             requester_compute_ms=enc+ext+head_ms,payload_bytes=sent+h.numel()*h.element_size()))
        print("NJLV12C ACTUAL",i+1,len(refs),flush=True)
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--new-tokens",type=int,default=12)
    p.add_argument("--steps",type=int,default=32)
    p.add_argument("--threads",type=int,default=4)
    a=p.parse_args()
    path=a.output or L.ROOT/"runtime/reports/nanojev-latent/NJLV12C"/uuid.uuid4().hex/"report.json"
    report=dict(schema="nanojev.njlv12c.fidelity_sweep.v1",status="RUNNING",production_admitted=False,
                security_qualified=False,completion_binding_proven=False,privacy_backend_used=False,
                scope="LOCAL_HONEST_RECOVERY_ONLY",source_sha256=L.file_sha(__file__),
                checkpoint_sha256=L.file_sha(a.checkpoint),new_tokens=a.new_tokens,steps=a.steps,
                calibration_prompts=B.HOLDOUT,validation_prompts=VALIDATION,screen=[],training=[])
    print("NJLV12C REPORT",path,flush=True);L.save(path,report)
    try:
        L.need(1<=a.new_tokens<=64 and 0<=a.steps<=1000 and 1<=a.threads<=64,"ARGS")
        torch.set_num_threads(a.threads);torch.manual_seed(12023)
        model,engine,report["model"]=J.load(SimpleNamespace(engine="native",device="cpu",threads=a.threads))
        model.eval().requires_grad_(False)
        scale=model.get_input_embeddings().weight[:2048].square().mean().sqrt().item()
        channel=B.Bounded(model.config.hidden_size,4,scale,0.)
        B.restore(channel,a.checkpoint,report["model"]["revision"],scale)
        cal=reference(model,channel,engine,B.HOLDOUT,a.new_tokens)
        for cap in CAPS:
            rows=assess(model,channel,cal,cap)
            s=summary(rows);report["screen"].append(dict(cap=cap,summary=s,rows=rows))
            L.save(path,report);print("NJLV12C SWEEP",cap,s,flush=True)
        L.need(report["screen"][0]["summary"]["preserved"]==16,"ZERO_TEACHER_FORCE_DRIFT")
        good=[r for r in report["screen"] if r["summary"]["preserved"]==16]
        chosen=max(r["cap"] for r in good)
        report["selected_cap"]=chosen
        # Warm-start only within the selected calibration limit. Keep the old
        # channel if the new one harms fidelity or fails to increase recovery.
        old={k:v.detach().clone() for k,v in channel.state_dict().items()}
        before=summary(assess(model,channel,cal,chosen))
        report["selected_before_train"]=before
        if chosen>0 and a.steps:
            channel.cap=chosen
            tokens,_=J.data(SimpleNamespace(corpus=None,offset=0,prompts=1,length=12,device="cpu"),engine)
            def progress(row):
                report["training"].append(row);L.save(path,report);print("NJLV12C TRAIN",row,flush=True)
            B.train(model,channel,tokens,a.steps,progress)
            after=summary(assess(model,channel,cal,chosen))
            report["selected_after_train"]=after
            retain=after["preserved"]==16 and after["pooled"]>before["pooled"]
            if not retain:channel.load_state_dict(old)
            report["retained_trained_channel"]=retain
        # Lock the candidate before touching the validation prompts.
        L.save(path,report)
        val=reference(model,channel,engine,VALIDATION,a.new_tokens)
        report["validation_teacher_forced"]=summary(assess(model,channel,val,chosen))
        report["validation_zero_control"]=summary(assess(model,channel,val,0.))
        report["validation_rows"]=actual(model,channel,engine,val,a.new_tokens,chosen)
        rr=report["validation_rows"]
        report["validation_actual"]=dict(samples=len(rr),**{k:sum(r[k] for r in rr) for k in ("pooled","preserved","joint","head_match")},
              median_requester_compute_ms=statistics.median(r["requester_compute_ms"] for r in rr),
              median_payload_bytes=statistics.median(r["payload_bytes"] for r in rr))
        report["status"]="NATIVE_RESEARCH_ONLY"
    except Exception as exc:
        report.update(status="BLOCKED_OR_FAILED",error=repr(exc));raise
    finally:
        L.save(path,report);print("NJLV12C",report["status"],"REPORT",path,flush=True)

if __name__=="__main__": main()
