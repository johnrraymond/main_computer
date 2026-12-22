"""NJLV20. Two logical roles sharing one pinned model for the local benchmark."""
from pathlib import Path
from types import SimpleNamespace
import statistics, uuid
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from tools import nanojev_signed_completion as C
from tools import nanojev_qwen_batched_verification as V
from tools import nanojev_joint_recovery as J
from tools.nanojev_bucket_bakeoff import TEST
L=V.L

def identity(e):
    i=e.identity
    L.need(i['local_file_sha256']==V.N.PINNED_FILES and i['revision']==L.PIN
           and i['dtype']=='float32' and e.vocab==C.VOCAB and set(e.eos)==set(C.EOS),'MODEL')
    return bytes.fromhex(L.digest([i[k] for k in ('model','revision','tokenizer','template','local_file_sha256','dtype')]))

def generate(e,req,key):
    L.need(req.model==identity(e),'MODEL')
    req.wire()
    g=V.native_greedy_control(e,req.prompt,req.budget)
    ids=tuple(g['tokens'])
    return ids,key.sign(b'G'+req.message(ids)),g['wall_ms']

def monitor(e,req,ids,g_sig,g_pub,m_key):
    L.need(req.model==identity(e),'MODEL')
    msg=req.message(ids)
    g_pub.verify(g_sig,b'G'+msg)
    result=V.native_teacher_forced(e,req.prompt,ids,req.budget)
    if not result['exact_greedy_match']:
        return None,result['wall_ms']
    return m_key.sign(b'M'+msg),result['wall_ms']

def main():
    path=L.ROOT/'runtime/reports/nanojev-latent/NJLV20'/uuid.uuid4().hex/'report.json'
    print('REPORT',path,flush=True)
    r=dict(status='RUNNING',scope='IN_PROCESS_SHARED_MODEL_TWO_LOGICAL_ROLES',
           production_admitted=False,security_qualified=False,physical_execution_proof=False,
           assumption='At least one independently pinned signer honest. No collusion tolerance.',
           wire='application bytes, direct G to M forwarding, no transport framing',
           sources={Path(p).name:L.file_sha(p) for p in (__file__,C.__file__,V.__file__,J.__file__,L.__file__)},
           rows=[])
    L.save(path,r)
    try:
        _,e,r['model']=J.load(SimpleNamespace(engine='native',device='cpu',threads=4))
        model=identity(e)
        g,m=[Ed25519PrivateKey.generate() for _ in range(2)]
        gp,mp=g.public_key(),m.public_key()
        jobs=[]
        for txt in TEST[:4]:
            req=C.issue(model,e.tokenize(txt).tolist(),64)
            ids,sig,ms=generate(e,req,g)
            jobs.append((txt,req,ids,sig,ms))
            print('generated',len(jobs),ms,flush=True)
        for j,(txt,req,ids,sig,ms) in enumerate(jobs):
            auth,check=monitor(e,req,ids,sig,gp,m)
            row=dict(prompt=txt,generation_ms=ms,ordinary_batched_check_ms=check,
                     tokens=list(ids),honest_monitor=auth is not None,negative=[])
            r['rows'].append(row)
            if auth is None:
                L.save(path,r)
                continue
            body=C.pack_ids(ids,64)
            packet=body+sig+auth
            pending=C.Pending(req,gp,mp)
            row['honest']=pending.accept(packet)==ids
            row['replay_rejected']=pending.accept(packet) is None
            # Repeated timing on freshly instantiated state, no network or rendering.
            def once():
                return C.Pending(req,gp,mp).accept(packet)
            times=[]
            for _ in range(101):
                out,elapsed=L.timed(once)
                L.need(out==ids,'RECEIPT')
                times.append(elapsed)
            row.update(requester_median_ms=statistics.median(times),request_bytes=len(req.wire()),
                       response_bytes=len(packet),generator_to_monitor_bytes=len(req.wire())+len(body)+64)
            alt=jobs[(j+1)%len(jobs)][2]
            cases={'alternate':alt}
            for pos in (0,len(ids)//2,len(ids)-1):
                cases['edit_'+str(pos)]=ids[:pos]+((ids[pos]+1)%150000,)+ids[pos+1:]
            for name,bad in cases.items():
                L.need(bad!=ids,'UNCHANGED')
                msg=req.message(bad)
                gs=g.sign(b'G'+msg)
                msig=m.sign(b'M'+msg) # deliberately dishonest monitor control
                test_sig,elapsed=monitor(e,req,bad,gs,gp,m)
                def accepted(a,b):
                    return C.Pending(req,gp,mp).accept(C.pack_ids(bad,64)+a+b) is not None
                row['negative'].append(dict(case=name,monitor_ms=elapsed,
                    honest_monitor_signed=test_sig is not None,
                    generator_only_accepted=accepted(gs,test_sig or auth),
                    monitor_only_accepted=accepted(sig,msig),
                    collusion_accepted=accepted(gs,msig)))
            L.save(path,r)
            print('checked',j+1,check,row['requester_median_ms'],flush=True)
        r['status']='MEASURED_RESEARCH_ONLY'
    except Exception as ex:
        r.update(status='FAILED',error=repr(ex))
        raise
    finally:
        L.save(path,r)
        print(r['status'],path,flush=True)
if __name__=='__main__':main()
