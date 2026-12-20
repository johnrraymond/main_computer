"""NJLV03: committed sparse full-LLM watermark audit (research only).

No affine path. Worker commits before requester chooses audit indices. Merkle
openings bind sampled logits; independent batched teacher-forced reference
checks sampled values and greedy tokens. Not proof of unsampled execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import secrets
import struct
import time
import uuid
from pathlib import Path

import numpy as np

from tools import nanojev_native_latent_verification as L

ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV03"
BASE_SHA="3c1dc13c2be52d912fcd9f3fb4eb37bb7fd61d83b6f7a003bbf025c1bf85ed70"
COMMIT=struct.Struct("<4s16s32sIII32s") # request id/digest, steps, vocab, block width, root
CHALLENGE=struct.Struct("<4s32s32sII") # commitment digest, fresh nonce, step and block count
OPEN=struct.Struct("<4s32s32sIQ") # commitment digest, challenge digest, count, payload bytes
ENTRY=struct.Struct("<IIH") # leaf index, actual floats, proof depth
MODES=("token32_seed","dense_fp32","dense_fp16")
MAX_BLOCK=1024
MAX_AUDIT_BLOCKS=32


def need(ok,why):
    if not ok: raise ValueError(why)


def h(data): return hashlib.sha256(data).digest()


def leaf(index,data):
    return h(b"NJLV03/leaf\0"+struct.pack("<II",index,len(data))+data)


def pad(index):
    return h(b"NJLV03/padding\0"+struct.pack("<I",index))


def node(a,b): return h(b"NJLV03/node\0"+a+b)


def block_count(vocab,block): return (vocab+block-1)//block


def tree_depth(count): return (count-1).bit_length()


class Tree:
    def __init__(self,logits,block):
        self.logits=np.array(logits,dtype="<f4",copy=True,order="C")
        need(self.logits.ndim==2 and 0<self.logits.shape[0]<=L.MAX_NEW
             and 0<self.logits.shape[1]<=L.MAX_VOCAB and np.isfinite(self.logits).all()
             and 1<=block<=MAX_BLOCK,"TREE_SHAPE")
        self.steps,self.vocab=self.logits.shape;self.block=block;self.blocks=block_count(self.vocab,block)
        self.count=self.steps*self.blocks
        leaves=[leaf(i,self.data(i)) for i in range(self.count)]
        leaves.extend(pad(i) for i in range(self.count,1<<tree_depth(self.count)))
        self.levels=[leaves]
        while len(self.levels[-1])>1:
            a=self.levels[-1]
            self.levels.append([node(a[i],a[i+1]) for i in range(0,len(a),2)])
        self.root=self.levels[-1][0]

    def data(self,index):
        need(0<=index<self.count,"LEAF_INDEX")
        t,b=divmod(index,self.blocks)
        return self.logits[t,b*self.block:min((b+1)*self.block,self.vocab)].tobytes()

    def proof(self,index):
        need(0<=index<self.count,"LEAF_INDEX")
        out=[]
        for level in self.levels[:-1]:
            out.append(level[index^1]);index//=2
        return out


def verify_proof(index,data,proof,root,count):
    if not(0<=index<count and len(proof)==tree_depth(count)):return False
    v=leaf(index,data)
    for sibling in proof:
        if len(sibling)!=32:return False
        v=node(sibling,v) if index&1 else node(v,sibling)
        index//=2
    return secrets.compare_digest(v,root)


def commit_frame(rid,request,ids,tree):
    need(len(rid)==16 and np.asarray(ids).shape==(tree.steps,) and np.issubdtype(np.asarray(ids).dtype,np.integer)
         and np.all(np.asarray(ids)>=0) and np.all(np.asarray(ids)<tree.vocab),"COMMIT_SHAPE")
    return COMMIT.pack(b"LVC3",rid,h(request),tree.steps,tree.vocab,tree.block,tree.root)+np.asarray(ids,dtype="<u4").tobytes()


def parse_commit(frame,rid,request,vocab,budget,block):
    need(len(frame)>=COMMIT.size,"COMMIT_SHORT")
    magic,ident,req,n,v,b,root=COMMIT.unpack_from(frame)
    need(magic==b"LVC3" and ident==rid and req==h(request) and 0<n<=budget<=L.MAX_NEW
         and v==vocab and b==block and 1<=b<=MAX_BLOCK and len(frame)==COMMIT.size+4*n,"COMMIT_HEADER")
    ids=np.frombuffer(frame,"<u4",n,COMMIT.size).copy()
    need(np.all(ids<vocab),"COMMIT_TOKEN_RANGE")
    return ids,root


def make_challenge(commit,nonce,k,b):
    need(len(nonce)==32 and 0<k<=L.MAX_NEW and 0<b<=MAX_AUDIT_BLOCKS,"CHALLENGE_PARAMS")
    return CHALLENGE.pack(b"LVQ3",h(commit),nonce,k,b)


def schedule(commit,challenge,steps,blocks):
    need(len(challenge)==CHALLENGE.size,"CHALLENGE_LENGTH")
    magic,c,nonce,k,b=CHALLENGE.unpack(challenge)
    need(magic==b"LVQ3" and c==h(commit) and 0<k<=steps and 0<b<=blocks
         and k<=L.MAX_NEW and b<=MAX_AUDIT_BLOCKS,"CHALLENGE_HEADER")
    # A fresh cryptographically random nonce is drawn only after commitment.
    # The hash fixes a deterministic, without-replacement sample. Omitting the
    # root from the draw permits paired diagnostic variants committed before
    # the same fresh nonce; the challenge itself still binds each commitment.
    rng=random.Random(int.from_bytes(h(b"NJLV03/select\0"+nonce),"big"))
    chosen=sorted(rng.sample(range(steps),k))
    return {t:sorted(rng.sample(range(blocks),b)) for t in chosen}


def open_frame(commit,challenge,tree):
    selected=schedule(commit,challenge,tree.steps,tree.blocks)
    body=bytearray()
    for t,bs in selected.items():
        for b in bs:
            i=t*tree.blocks+b;data=tree.data(i);proof=tree.proof(i)
            body+=ENTRY.pack(i,len(data)//4,len(proof))+data+b"".join(proof)
    return OPEN.pack(b"LVO3",h(commit),h(challenge),sum(map(len,selected.values())),len(body))+body


def parse_openings(commit,challenge,frame,root,steps,vocab,block):
    blocks=block_count(vocab,block); count=steps*blocks
    selected=schedule(commit,challenge,steps,blocks)
    indexes=[t*blocks+b for t,bs in selected.items() for b in bs]
    need(len(frame)>=OPEN.size,"OPEN_SHORT")
    magic,c,q,n,size=OPEN.unpack_from(frame)
    need(magic==b"LVO3" and c==h(commit) and q==h(challenge) and n==len(indexes)
         and size==len(frame)-OPEN.size,"OPEN_HEADER")
    pos=OPEN.size; result={}
    for expected in indexes:
        need(pos+ENTRY.size<=len(frame),"ENTRY_SHORT")
        i,nf,depth=ENTRY.unpack_from(frame,pos);pos+=ENTRY.size
        t,b=divmod(expected,blocks);floats=min(block,vocab-b*block)
        need(i==expected and nf==floats and depth==tree_depth(count),"ENTRY_SHAPE")
        end=pos+4*nf+32*depth;need(end<=len(frame),"ENTRY_TRUNCATED")
        data=bytes(frame[pos:pos+4*nf]);pos+=4*nf
        proof=[bytes(frame[pos+32*j:pos+32*(j+1)]) for j in range(depth)];pos=end
        need(verify_proof(i,data,proof,root,count),"BAD_MERKLE_OPENING")
        a=np.frombuffer(data,"<f4").copy()
        need(np.isfinite(a).all(),"OPEN_NONFINITE")
        result[(t,b)]=a
    need(pos==len(frame),"OPEN_TRAILING")
    return selected,result


def teacher_selected(engine,x,ids,steps):
    """Batched teacher-forcing of exact trajectory; compute full head only at
    requested positions. Native model, no reduced head or speculative tokens."""
    need(bool(steps) and list(steps)==sorted(set(steps)) and 0<=steps[0]<=steps[-1]<len(ids),"STEP_SELECTION")
    if isinstance(engine,L.Fixture):
        return engine.run(x,steps[-1]+1,ids[:steps[-1]+1])[1][steps]
    t=engine.torch
    # At prediction step j the input is prompt + the first j emitted tokens.
    # Causal attention makes later positions irrelevant to earlier readouts.
    suffix=np.asarray(ids[:steps[-1]],dtype=np.int64)
    with t.inference_mode():
        prompt=t.tensor(x[None],dtype=t.float32,device=engine.device)
        if len(suffix):
            continuation=engine.model.get_input_embeddings()(t.tensor(suffix[None],dtype=t.long,device=engine.device))
            prompt=t.cat((prompt,continuation),dim=1)
        mask=t.ones((1,prompt.shape[1]),dtype=t.long,device=engine.device)
        out=engine.model.model(inputs_embeds=prompt,attention_mask=mask,use_cache=False,return_dict=True)
        positions=t.tensor([len(x)-1+j for j in steps],dtype=t.long,device=engine.device)
        features=out.last_hidden_state[0,positions]
        logits=engine.model.get_output_embeddings()(features).float().cpu().numpy().copy()
    engine.sync()
    need(logits.shape==(len(steps),engine.vocab) and np.isfinite(logits).all(),"BATCH_FULL_HEAD_SHAPE")
    return logits


def check_values(selected,openings,emitted,marked,clean,block,key,atol,rtol,probes):
    """Extract independent sparse differential signatures; compare opened logits
    and sampled greedy token directly, not merely the compressed signature."""
    need(marked.shape==clean.shape and marked.shape[0]==len(selected),"REFERENCE_SHAPE")
    details=[]
    for j,(step,bs) in enumerate(selected.items()):
        got=np.concatenate([openings[(step,b)] for b in bs]).astype(np.float64)
        coords=np.concatenate([np.arange(b*block,min((b+1)*block,marked.shape[1])) for b in bs])
        expected=marked[j,coords].astype(np.float64)
        base=clean[j,coords].astype(np.float64)
        proj=L.projection(len(coords),probes,h(b"NJLV03/extract\0"+key+struct.pack("<I",step)))
        fingerprint=(got-base)@proj; expected_fp=(expected-base)@proj
        # Compare raw opened values to marked reference plus greedy token from
        # the full head. Sketch match is diagnostic, not substitute for them.
        value_ok=bool(np.allclose(got,expected,atol=atol,rtol=rtol))
        signature_ok=bool(np.allclose(fingerprint,expected_fp,atol=atol,rtol=rtol))
        details.append(dict(step=step,blocks=bs,opened_coordinates=len(coords),
                 value_match=value_ok,greedy_match=int(np.argmax(marked[j]))==int(emitted[step]),
                 signature_match=signature_ok,signature=fingerprint.tolist(),expected_signature=expected_fp.tolist(),
                 null_signature_match=bool(np.allclose(np.zeros_like(expected_fp),expected_fp,atol=atol,rtol=rtol)),
                 max_opened_logit_error=float(np.max(abs(got-expected))),
                 signature_l2=float(np.linalg.norm(fingerprint)),
                 opened_logit_rms_delta=float(np.sqrt(np.mean((got-base)**2)))))
    return {"accept":all(d["value_match"] and d["greedy_match"] for d in details),
            "signature_all_match":all(d["signature_match"] for d in details),"steps":details}


def termination_ok(ids,eos,budget):
    return bool(0<len(ids)<=budget and not any(int(i) in eos for i in ids[:-1])
                and (len(ids)==budget or int(ids[-1]) in eos))


def attack_commit(name,logits,ids,request,rid,block):
    tree=Tree(logits,block)
    return name,tree,commit_frame(rid,request,ids,tree)


def trial(engine,mode,prompt,key,relative,budget,block,audit_steps,audit_blocks,probes,atol,rtol,attacks,compare_full,include_text):
    timings={}
    ids,timings["tokenize_ms"]=L.timed(lambda:engine.tokenize(prompt))
    rid=h(b"NJLV03/request\0"+key+mode.encode()+struct.pack("<d",relative)+ids.tobytes())[:16]
    x=None
    if mode!="token32_seed":
        x,timings["requester_encode_ms"]=L.timed(lambda:L.perturb(engine.lookup(ids),key,relative))
    req,timings["request_pack_ms"]=L.timed(lambda:L.pack_request(mode,ids,engine.width,rid,x,key,relative))
    parsed,timings["worker_unpack_ms"]=L.timed(lambda:L.unpack_request(req,engine.width,engine.vocab))
    worker_x,timings["worker_prepare_ms"]=L.timed(lambda:L.worker_input(engine,parsed))
    (emitted,logits,gen),timings["worker_generate_ms"]=L.timed(lambda:engine.run(worker_x,budget))
    tree,timings["worker_merkle_ms"]=L.timed(lambda:Tree(logits,block))
    commit,timings["worker_commit_pack_ms"]=L.timed(lambda:commit_frame(rid,req,emitted,tree))
    (received,root),timings["requester_commit_parse_ms"]=L.timed(lambda:parse_commit(commit,rid,req,engine.vocab,budget,block))
    need(termination_ok(received,engine.eos,budget),"HONEST_TERMINATION")
    ref_x,timings["requester_marked_input_ms"]=L.timed(lambda:L.expected_input(engine,mode,ids,key,relative))
    clean_x,timings["requester_clean_input_ms"]=L.timed(lambda:L.expected_input(engine,mode,ids,key,0.))
    base_ids,_,_=engine.run(engine.lookup(ids),budget) # free completion control, untimed
    variants=[]
    if attacks:
        # Build complete alternative commitments before any nonce is disclosed.
        # Teacher-forced on the observed continuation to isolate input tampering.
        all_steps=list(range(len(emitted)))
        unmodified=teacher_selected(engine,clean_x,emitted,all_steps)
        wrong_x=L.expected_input(engine,mode,ids,h(b"NJLV03/wrong"+key),relative)
        wrong=teacher_selected(engine,wrong_x,emitted,all_steps)
        bad=logits.copy();bad[0,0]+=1.
        bad_ids=emitted.copy();bad_ids[0]=(int(bad_ids[0])+1)%engine.vocab
        variants=[attack_commit("unmodified",unmodified,emitted,req,rid,block),
                  attack_commit("wrong_challenge",wrong,emitted,req,rid,block),
                  attack_commit("single_logit",bad,emitted,req,rid,block),
                  attack_commit("changed_token",logits,bad_ids,req,rid,block)]
    full=None
    if compare_full:
        (_,fm,_),ft=L.timed(lambda:engine.run(ref_x,len(emitted),emitted))
        (_,fc,_),ct=L.timed(lambda:engine.run(clean_x,len(emitted),emitted))
        full={"marked_sequential_ms":ft,"clean_sequential_ms":ct,"total_sequential_model_ms":ft+ct,
              "honest_full_logits_match":bool(np.allclose(logits,fm,atol=atol,rtol=rtol))}
    full_wire=len(req)+len(L.pack_response(rid,emitted,logits))
    normal_wire=len(L.pack_request("token32",ids,engine.width,rid))+len(L.pack_response(rid,base_ids))
    audits=[]
    for requested in audit_steps:
        k=min(requested,len(emitted)); b=min(audit_blocks,tree.blocks)
        nonce=secrets.token_bytes(32) # after honest and diagnostic commitments
        challenge,challenge_ms=L.timed(lambda:make_challenge(commit,nonce,k,b))
        opened,open_ms=L.timed(lambda:open_frame(commit,challenge,tree))
        (selected,openings),proof_ms=L.timed(lambda:parse_openings(commit,challenge,opened,root,len(emitted),engine.vocab,block))
        marked,marked_ms=L.timed(lambda:teacher_selected(engine,ref_x,emitted,list(selected)))
        clean,clean_ms=L.timed(lambda:teacher_selected(engine,clean_x,emitted,list(selected)))
        probe_key=secrets.token_bytes(32) # requester-only during the audit
        result,extract_ms=L.timed(lambda:check_values(selected,openings,emitted,marked,clean,block,probe_key,atol,rtol,probes))
        # Conditional benchmark: one corrupt block at one step, uniform sample.
        detection_probability=k/len(emitted)*b/tree.blocks
        bad_frame=bytearray(opened);bad_frame[OPEN.size+ENTRY.size]^=1
        try:
            parse_openings(commit,challenge,bad_frame,root,len(emitted),engine.vocab,block)
            postcommit_rejected=False
        except ValueError: postcommit_rejected=True
        attack_results=[]
        for name,alt_tree,alt_commit in variants:
            alt_challenge=make_challenge(alt_commit,nonce,k,b)
            alt_ids,alt_root=parse_commit(alt_commit,rid,req,engine.vocab,budget,block)
            alt_opened=open_frame(alt_commit,alt_challenge,alt_tree)
            alt_selected,alt_values=parse_openings(alt_commit,alt_challenge,alt_opened,alt_root,len(emitted),engine.vocab,block)
            need(alt_selected==selected,"PAIRED_SCHEDULE_DRIFT")
            # Changed token affects subsequent history. Independently replay
            # that claimed history for its selected steps, not the honest one.
            if np.array_equal(alt_ids,emitted):
                am,ac=marked,clean
            else:
                am=teacher_selected(engine,ref_x,alt_ids,list(selected))
                ac=teacher_selected(engine,clean_x,alt_ids,list(selected))
            ar=check_values(alt_selected,alt_values,alt_ids,am,ac,block,probe_key,atol,rtol,probes)
            accepted=ar["accept"] and termination_ok(alt_ids,engine.eos,budget)
            attack_results.append({"attack":name,"accepted":accepted,
                "signature_all_match":ar["signature_all_match"],"modified_block_sampled":bool(0 in selected and 0 in selected[0]) if name=="single_logit" else None,
                "changed_token_sampled":bool(0 in selected) if name=="changed_token" else None})
        measured=len(req)+len(commit)+len(challenge)+len(opened)
        verify_model=marked_ms+clean_ms
        verify_total=(timings["requester_commit_parse_ms"]+challenge_ms+proof_ms+verify_model+extract_ms
                      +timings["requester_marked_input_ms"]+timings["requester_clean_input_ms"])
        worker_total=sum(v for name,v in timings.items() if name.startswith("worker_"))+open_ms
        encode_total=timings["tokenize_ms"]+timings.get("requester_encode_ms",0.)+timings["request_pack_ms"]
        audit={"requested_steps":requested,"actual_steps":k,"sampled_blocks_per_step":b,
               "selection":{str(s):bs for s,bs in selected.items()},"nonce_hex":nonce.hex(),
               "extractor_key_hex":probe_key.hex(), # disclosed in local diagnostic report, not on wire
               "commit_sha256":h(commit).hex(),"challenge_sha256":h(challenge).hex(),"opening_sha256":h(opened).hex(),
               "request_bytes":len(req),"commit_bytes":len(commit),"challenge_bytes":len(challenge),"opening_bytes":len(opened),
               "total_wire_bytes":measured,"ordinary_token_wire_bytes":normal_wire,"full_logit_wire_bytes_same_request":full_wire,
               "wire_ratio_vs_token_only":measured/normal_wire,"wire_reduction_vs_full_logits":full_wire/measured,
               "worker_open_ms":open_ms,"requester_challenge_ms":challenge_ms,"requester_merkle_verify_ms":proof_ms,
               "requester_batched_marked_ms":marked_ms,"requester_batched_clean_ms":clean_ms,
               "requester_extract_compare_ms":extract_ms,"requester_verifier_model_ms":verify_model,
               "requester_verifier_total_ms":verify_total,"requester_encode_total_ms":encode_total,
               "worker_total_ms":worker_total,"end_to_end_compute_ms":encode_total+worker_total+verify_total,
               "sequential_vs_batched_model_ratio":full["total_sequential_model_ms"]/verify_model if full and verify_model else None,
               "conditional_single_corrupt_block_detection_probability":detection_probability,
               "postcommit_opening_mutation_rejected":postcommit_rejected,"honest":result,"attacks":attack_results}
        audits.append(audit)
    out=dict(mode=mode,relative=relative,prompt_tokens=len(ids),generated_steps=len(emitted),vocab=engine.vocab,block=block,
             blocks_per_step=tree.blocks,merkle_depth=tree_depth(tree.count),completion_exact_token_match=bool(np.array_equal(base_ids,emitted)),
             emitted_token_ids=emitted.tolist(),baseline_token_ids=base_ids.tolist(),timings_ms=timings,prefill_decode_ms=gen,
             full_sequential_control=full,audits=audits)
    if include_text:out.update(completion=engine.text(emitted),baseline_completion=engine.text(base_ids))
    return out


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("fixture","native"),default="fixture")
    p.add_argument("--device",choices=("cpu","cuda"),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--modes",choices=MODES,nargs="+",default=["token32_seed"])
    p.add_argument("--relative",type=float,nargs="+",default=[0.,.001])
    p.add_argument("--max-prompts",type=int,default=2)
    p.add_argument("--max-prompt-tokens",type=int,default=256)
    p.add_argument("--max-new-tokens",type=int,default=12)
    p.add_argument("--repeats",type=int,default=1)
    p.add_argument("--audit-steps",type=int,nargs="+",default=[1,3])
    p.add_argument("--audit-blocks",type=int,default=2)
    p.add_argument("--block",type=int,default=64)
    p.add_argument("--projections",type=int,default=16)
    p.add_argument("--atol",type=float,default=1e-5);p.add_argument("--rtol",type=float,default=1e-5)
    p.add_argument("--seed",type=int,default=20261219)
    p.add_argument("--attacks",action="store_true");p.add_argument("--compare-full",action="store_true")
    p.add_argument("--include-text",action="store_true");p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    need(1<=a.max_prompts<=16 and 1<=a.max_prompt_tokens<=L.MAX_CONTEXT and 1<=a.max_new_tokens<=L.MAX_NEW
         and 1<=a.threads<=64 and 1<=a.repeats<=16 and 1<=a.block<=MAX_BLOCK and 1<=a.audit_blocks<=MAX_AUDIT_BLOCKS
         and 1<=a.projections<=64 and 0<a.atol<1 and 0<=a.rtol<1,"BOUNDS")
    need(0. in a.relative and len(set(a.relative))==len(a.relative)<=8 and all(math.isfinite(v) and 0<=v<=1 for v in a.relative)
         and len(set(a.modes))==len(a.modes) and len(set(a.audit_steps))==len(a.audit_steps)<=8
         and all(1<=k<=a.max_new_tokens for k in a.audit_steps),"ARMS")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"REPORT_EXISTS")
    report={"schema":"nanojev.njlv03.sparse-latent-audit.v1","status":"RUNNING","production_admitted":False,
            "source_sha256":L.file_sha(__file__),"base_source_sha256":L.file_sha(L.__file__),
            "verification":"MERKLE_BOUND_SPARSE_OUTPUT_AUDIT_NOT_FULL_PROOF",
            "wire_scope":"ACTUAL_IN_PROCESS_FOUR_FRAMES_NO_NETWORK_AUTHENTICATION",
            "engine":a.engine,"device":a.device,"threads":a.threads,"projections":a.projections,
            "reference_method":"FIXTURE_SEQUENTIAL_CONTROL" if a.engine=="fixture" else "NATIVE_CAUSAL_BATCHED_TEACHER_FORCING_FULL_HEAD",
            "timing_scope":"SUM_OF_IN_PROCESS_STAGES_EXCLUDES_BASELINE_ATTACKS_NETWORK_AND_MODEL_LOAD",
            "modes":a.modes,"relative":a.relative,"seed":a.seed,"block":a.block,
            "audit_steps":a.audit_steps,"audit_blocks":a.audit_blocks,"atol":a.atol,"rtol":a.rtol,
            "max_new_tokens":a.max_new_tokens,"rows":[]}
    L.save(path,report);print("NJLV03 REPORT",path,flush=True)
    try:
        need(report["base_source_sha256"]==BASE_SHA,"NJLV02A_SOURCE_DRIFT")
        need(a.engine=="fixture" or a.prompts_jsonl,"NATIVE_REQUIRES_PROMPTS")
        need(a.engine!="fixture" or a.device=="cpu","FIXTURE_CPU_ONLY")
        engine,setup=L.timed(lambda:L.Fixture(a.seed) if a.engine=="fixture" else L.Native(a.device,a.threads))
        report.update(model=engine.identity,setup_ms=setup)
        if a.prompts_jsonl:
            prompts=[json.loads(s) for s in a.prompts_jsonl.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
            report["prompt_file_sha256"]=L.file_sha(a.prompts_jsonl)
        else:prompts=[{"id":"fixture-a","prompt":"The small blue bird."},{"id":"fixture-b","prompt":"A green tree grows."}]
        prompts=prompts[:a.max_prompts]
        need(0<len(prompts)<=a.max_prompts and len({q["id"] for q in prompts})==len(prompts),"PROMPT_COUNT")
        for q in prompts:
            need(isinstance(q["id"],str) and isinstance(q["prompt"],str) and 0<len(engine.tokenize(q["prompt"]))<=a.max_prompt_tokens,"PROMPT_BOUND")
        # Interleave amplitudes/modes per repeat in deterministic shuffled order
        # to reduce benchmark-order confounding, without fixing audit nonces.
        for q in prompts:
            for repeat in range(a.repeats):
                key=h(f"NJLV03/challenge:{a.seed}:{q['id']}:{repeat}".encode())
                arms=[(rel,mode) for rel in a.relative for mode in a.modes]
                random.Random(int.from_bytes(key,"big")).shuffle(arms)
                for rel,mode in arms:
                    print("NJLV03 START",q["id"],repeat,rel,mode,flush=True)
                    row=trial(engine,mode,q["prompt"],key,rel,a.max_new_tokens,a.block,a.audit_steps,a.audit_blocks,a.projections,a.atol,a.rtol,a.attacks,a.compare_full,a.include_text)
                    row.update(prompt_id=q["id"],prompt_sha256=L.sha(q["prompt"].encode()),repeat=repeat)
                    report["rows"].append(row);L.save(path,report)
                    for audit in row["audits"]:
                        print("NJLV03 AUDIT",mode,rel,"steps",audit["actual_steps"],"wire",audit["total_wire_bytes"],
                              "verify_ms",round(audit["requester_verifier_total_ms"],3),"accept",audit["honest"]["accept"],
                              "sketchMatch",audit["honest"]["signature_all_match"],"attacks",[(x["attack"],x["accepted"]) for x in audit["attacks"]],flush=True)
        flat=[(r,x) for r in report["rows"] for x in r["audits"]]
        report["summary"]={
            "audit_count":len(flat),
            "honest_accepted":sum(x["honest"]["accept"] for _,x in flat),
            "honest_signature_matches":sum(x["honest"]["signature_all_match"] for _,x in flat),
            "nonzero_null_signature_matches":sum(d["null_signature_match"] for r,x in flat if r["relative"]>0 for d in x["honest"]["steps"]),
            "nonzero_sampled_signatures":sum(len(x["honest"]["steps"]) for r,x in flat if r["relative"]>0),
            "postcommit_mutation_rejected":sum(x["postcommit_opening_mutation_rejected"] for _,x in flat),
            "completion_exact_matches":sum(r["completion_exact_token_match"] for r in report["rows"]),
            "trial_count":len(report["rows"]),
            "attack_counts":[dict(relative=rel,attack=name,
                accepted=sum(v["accepted"] for r,x in flat if r["relative"]==rel for v in x["attacks"] if v["attack"]==name),
                trials=sum(1 for r,x in flat if r["relative"]==rel for v in x["attacks"] if v["attack"]==name))
                for rel in a.relative for name in ("unmodified","wrong_challenge","single_logit","changed_token")] if a.attacks else [],
            "full_control_matches":sum(r["full_sequential_control"]["honest_full_logits_match"] for r in report["rows"]) if a.compare_full else None}
        report["status"]="MEASURED_RESEARCH_ONLY" if all(x["honest"]["accept"] and x["postcommit_opening_mutation_rejected"] for _,x in flat) else "HONEST_REFERENCE_MISMATCH"
    except Exception as exc:report.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    L.save(path,report);print("NJLV03",report["status"],"REPORT",path,report.get("error",""),flush=True)
    return 0 if report["status"]=="MEASURED_RESEARCH_ONLY" else 2


if __name__=="__main__":raise SystemExit(main())
