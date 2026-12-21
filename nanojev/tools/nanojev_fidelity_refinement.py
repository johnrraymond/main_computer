"""Local refinement of measured NJLV12C fidelity boundary."""
from __future__ import annotations
import argparse
from pathlib import Path
from types import SimpleNamespace
import torch
from tools import nanojev_fidelity_sweep as C
from tools import nanojev_bounded_recovery as B
from tools import nanojev_joint_recovery as J
from tools import nanojev_native_latent_verification as L

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--checkpoint",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--threads",type=int,default=4)
    a=p.parse_args()
    r=dict(schema="nanojev.njlv12c.refinement.v1", status="RUNNING",
           scope="LOCAL_HONEST_RECOVERY_ONLY", production_admitted=False,
           security_qualified=False,completion_binding_proven=False,
           source_sha256=L.file_sha(__file__), checkpoint_sha256=L.file_sha(a.checkpoint),
           rows=[],new_tokens=12,validation_reused_from_NJLV12C=True)
    L.save(a.output,r)
    try:
        torch.set_num_threads(a.threads)
        model,engine,r["model"]=J.load(SimpleNamespace(engine="native",device="cpu",threads=a.threads))
        scale=model.get_input_embeddings().weight[:2048].square().mean().sqrt().item()
        channel=B.Bounded(model.config.hidden_size,4,scale,0.)
        B.restore(channel,a.checkpoint,r["model"]["revision"],scale)
        cal=C.reference(model,channel,engine,B.HOLDOUT,12)
        for cap in (.01,.0125,.015,.0175,.02):
            rr=C.assess(model,channel,cal,cap)
            s=C.summary(rr);r["rows"].append(dict(cap=cap,summary=s,rows=rr));L.save(a.output,r)
            print("NJLV12C REFINE",cap,s,flush=True)
        chosen=max(q["cap"] for q in r["rows"] if q["summary"]["preserved"]==16)
        r["selected_cap"]=chosen
        val=C.reference(model,channel,engine,C.VALIDATION,12)
        rr=C.assess(model,channel,val,chosen)
        r["validation_teacher_forced"]=C.summary(rr)
        r["validation_rows"]=rr
        r["status"]="NATIVE_RESEARCH_ONLY"
    except Exception as e:
        r.update(status="BLOCKED_OR_FAILED",error=repr(e));raise
    finally:
        L.save(a.output,r)
        print("NJLV12C REFINE",r["status"],a.output,flush=True)

if __name__=="__main__":main()
