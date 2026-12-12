"""Five fresh requests in one key context. No persistent or cross-key cache."""
import argparse,gc,hashlib,os,sys,time,traceback,subprocess
from pathlib import Path
sys.path[:0]=['/repair','/repo/docker/njhe05e9','/repo/docker/njhe05e8','/repo/docker/njhe05e7','/repo/docker/njhe05e6','/repo/docker/njhe05e4','/bench','/repo/docker/njhe05e3','/repo/docker/njhe05e2','/repo/docker/njhe05e1','/repo','/repo/docker/njhe05d','/repo/docker/njhe05c','/repo/docker/njhe05b','/repo/docker/njhe05a','/baseline']
from source_guard import verify
from speed_probe import *
from canonical_backend import CanonicalBackend
from fusion import names_for,run_fused,pack_pair,split_heads
from fusion_evidence import verify_e8,request_sequence
from throughput_evidence import accepted_request,verify_e9,PROFILES
from canonical_contract import verify_e7
from resident_contract import verify_e6
from cache_contract import tree_digest


def run_session(a):
    work=Path('/work'); folder=work/'telemetry'; folder.mkdir(); f=Path('/fixture'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    final=dict(status='RUNNING',schema='nanojev.he05e10.throughput_session.v1',case=a.case,variant=a.variant,batch_mode=a.batch_mode,bootstrap_vregs=a.bootstrap_vregs,trials=[],same_context_only=True,production_modified=False,security_audit='NOT_PERFORMED')
    start=time.perf_counter(); B=None; r=None; boot_digest=None; ciphertexts=set(); names=names_for(a.variant); distinct=len(names)-3
    try:
        verify_e9(Path('/repo/docker/njhe05e9')); identity=verify('/repo/docker'); verify_e6(Path('/repo/docker/njhe05e6')); verify_e7(Path('/repo/docker/njhe05e7')); verify_e8(Path('/repo/docker/njhe05e8')); require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        plan=load(f/'plan.json'); require(plan['revision']==REVISION and len(plan['nodes'])==365,'PLAN_SCOPE'); pd=ir.digest(plan); final.update(source_identity=identity,plan_sha256=pd)
        weights=e.Weights(f/'weights',plan); W={k:weights['layers.0.'+k].astype(np.float64) for k in ('q_norm','k_norm')}; del weights
        for rep,offsets in enumerate(request_sequence(a.batch_mode),1):
            offset=offsets[0]; variant='cold' if rep==1 else 'resident'; batch=len(offsets)
            mode='cold' if rep==1 else 'warm'; case=f'{a.case}_{variant}_{offset}_r{rep}'; report=folder/(case+'.json'); t0=time.perf_counter()
            r=e.new_trial(batch,offset,8.,len(names)); r.update(case=case,kind='packed',rounds=6,method='coarse3',main_vregs=2048,bootstrap_vregs=a.bootstrap_vregs,cache_refresh=True,terminal_checks_only=True,public_polynomials=policy('coarse3'),scope='encrypted post-head-normalization/RoPE Q,K and V to attention context',gpu_lifecycle=[],compiled_register_profiles=[],plan_sha256=pd,cache=dict(mode=mode,compile_hits=0,compile_misses=0,encoding_hits=0,referenced_main_bytes=0,retained_main_bytes=0),repeat=rep,fusion_variant=a.variant,offsets=list(offsets))
            r['canonical']=dict(events=[]); r['residency']=dict(variant=variant,hits=0,loads=0,events=[]); r['packing']=dict(slots=SLOTS,feature_width=WIDTH,physical_lanes=LANES,distinct_tokens=4*batch,replicated_tokens=batch==1,independent_requests=batch,attention_heads=HEADS,key_positions=4); save(report,r); emit('progress',progress(r))
            requests=[]; expected=[]; hashes=[]; domains_all=[]; errors=[]; maxima=[]; public_refs=[]
            with np.load(f/'fixtures.npz',allow_pickle=False) as z:
                for off in offsets:
                    raw={k:z[k][off] for k in ('q','k','v')}; native=z['attn'][off]
                    hashes.append(hashlib.sha256(b''.join(np.ascontiguousarray(raw[name]).tobytes() for name in ('q','k','v'))).hexdigest())
                    q,k,v=prepare_qkv(raw,W,plan['theta'],plan['eps']); scores,p,c=reference(q,k,v); pp,domains=approximate_speed(scores,'coarse3'); appr=float(np.max(np.abs(pp-p))); referr=accuracy(c.reshape(4,2048),native)
                    require(appr<=.001 and referr['worst_token_relative_l2']<=1e-4,'PUBLIC_REFERENCE_GATE')
                    requests.append((q,k,v)); expected.append((p,c,v,native.copy())); domains_all.append(domains); errors.append(appr); public_refs.append(referr); maxima.append(float(np.max(np.abs(scores))))
            r.update(input_sha256=hashes[0],input_sha256s=hashes,public_normalization_domains=domains_all,public_context_references=public_refs,public_max_score=max(maxima),public_probability_approximation_max_abs=max(errors))
            if B is None:
                bp=dict(plan,nodes=[dict(out=n) for n in names],polynomial_ranges=dict(plan['polynomial_ranges'])); B=CanonicalBackend(bp,work,report,r,a.threads,a.reserve_gib,8.); B.main_vregs=2048; B.bootstrap_vregs=a.bootstrap_vregs; B.enable_cache(identity)
            else:
                require(B.active is None and B.boot_ready,'SESSION_STATE'); B.artifacts.check_context(B.enc_context,B.context); B.r=r; B.report_path=report; B._last_telemetry=None
                require(boot_digest is not None,'BOOTSTRAP_MANIFEST_MISSING')
                r['shared_bootstrap_runtime_bytes']=final['trials'][0]['shared_bootstrap_runtime_bytes']; r['shared_bootstrap_breakdown']=final['trials'][0]['shared_bootstrap_breakdown']; r['compiled_register_profiles'].append(dict(node='shared_bootstrap',program='bootstrap_32Kslots_33levels_1gpus',vregs=a.bootstrap_vregs,cache_hit=True)); r['cache']['bootstrap_hit']=True
            B.release_resident(); B.resident_enabled=(variant=='resident')
            out,ctx,carried_v=run_fused(B,requests,a.variant,e.Ref,is_ciphertext=lambda x:isinstance(x,e.Ref) and x.ciphertext is not None,record=r); require(r['completed_nodes']==len(names) and r['intermediate_decryptions']==0,'PARTIAL_NO_DECRYPT'); B.checkpoint('requester_decrypt_final'); t=time.perf_counter()
            z=decode(B,out); y=decode(B,ctx); cv=decode(B,carried_v)
            vc=full_compare(cv,pack_pair([x[2] for x in expected],pack_heads),relative=.01); prob=full_compare(z,pack_pair([x[0] for x in expected],pack_probs),relative=.01); context=full_compare(y,pack_pair([x[1] for x in expected],pack_heads),relative=.01)
            per=[accuracy(split_heads(y.real,i).reshape(4,2048),x[3]) for i,x in enumerate(expected)]
            m=dict(worst_token_relative_l2=max(x['worst_token_relative_l2'] for x in per),min_token_cosine=min(x['min_token_cosine'] for x in per),max_abs=max(x['max_abs'] for x in per),per_request=per,v_identity_slot_checks=vc,probability_slot_checks=prob,context_slot_checks=context,max_masked_probability_abs=float(np.max(np.abs(z[causal_slots()==0]))))
            m['accepted']=bool(all(x['worst_token_relative_l2']<=.01 and x['min_token_cosine']>=.999 for x in per) and prob['accepted'] and context['accepted'] and vc['accepted']); r['timing']['decrypt_seconds']=time.perf_counter()-t
            B.release_resident(); del out,ctx,carried_v,z,y,cv; gc.collect()
            require(len(B.artifacts.entries)==distinct and 'square0' in B.artifacts.entries and not any(k in B.artifacts.entries for k in ('square1','square2','square3')),'CANONICAL_CACHE_ENTRY_COUNT'); r['canonical']['cache_entries']=len(B.artifacts.entries)
            ev=r['canonical']['events']; require(len(ev)==4 and len({x['artifact'] for x in ev})==1 and sum(x['compiled'] for x in ev)==(1 if mode=='cold' else 0),'CANONICAL_ARTIFACT_GATE')
            require(tree_digest(B.work/'canonical-compiled'/'main_1gpus')==ev[0]['artifact'],'CANONICAL_RESIDENT_ARTIFACT_MUTATION')
            bt=time.perf_counter(); bd=tree_digest(B.shared/'compiled'/'bootstrap_32Kslots_33levels_1gpus'); r['cache']['bootstrap_integrity_seconds']=time.perf_counter()-bt; require(boot_digest is None or bd==boot_digest,'BOOTSTRAP_ARTIFACT_MUTATION'); boot_digest=bd
            ch=r['request_ciphertext_sha256']; require(ch not in ciphertexts,'REQUEST_CIPHERTEXT_REUSED'); ciphertexts.add(ch)
            gpu=[x['gpu']['used_bytes'] for x in r['gpu_lifecycle'] if x.get('gpu')]; require(gpu,'GPU_TELEMETRY_MISSING'); r['peak_gpu_device_used_bytes']=max(gpu); r['accuracy']=m; r['phase']='complete'; r['status']='PASS_NODE' if m['accepted'] else 'FAIL_NODE_ACCURACY'; r['container_exit']=0 # provisional; host checks actual session exit
            r['trial_wall_seconds']=time.perf_counter()-t0; r['host_trial_seconds']=r['trial_wall_seconds']; r['cache']['bootstrap_manifest_sha256']=bd
            final['trials'].append(r); save(report,r); emit('progress',progress(r)); require(accepted_request(r,a.variant,rep==1,a.bootstrap_vregs),'FUSION_REQUEST_GATE')
        final['status']='PASS_WARM_SESSION'
    except Exception as exc:
        final.update(status='FRONTIER_WARM_SESSION',error=repr(exc)); traceback.print_exc()
        if r is not None and not any(x is r for x in final['trials']):
            r.update(status='FRONTIER_FUSION_REQUEST',error=repr(exc),trial_wall_seconds=time.perf_counter()-t0)
            final['trials'].append(r)
    finally:
        if B is not None: B.release_resident()
        final['trial_wall_seconds']=time.perf_counter()-start; finish_report(final,save,folder/'session.json')
    return 0 if final['status']=='PASS_WARM_SESSION' else 1

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--case',required=True); p.add_argument('--variant',choices=('control',),required=True); p.add_argument('--bootstrap-vregs',type=int,choices=PROFILES,required=True); p.add_argument('--batch-mode',action='store_true'); p.add_argument('--offset',type=int,choices=(0,1),required=True); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); raise SystemExit(run_session(p.parse_args()))
