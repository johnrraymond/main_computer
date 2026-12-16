"""Full-battery selected head: resident program per exact public row set.
Independent terminal head calls only, no claim of encrypted prefix caching.
"""
import argparse, hashlib, os, shutil, sys, time, traceback, subprocess, gc
from pathlib import Path
sys.path[:0]=['/repo/docker/njhe06','/repo/docker/njhe07a']
from probe_head import Backend,e,require,save,load,CERIUM_COMMIT,MODEL,REVISION,emit,progress,finish_report,pack,terminal,digest_file,LANES,LEVEL,np
from runtime_profile import Runtime,aggregate

def run(a):
    work=Path('/work'); report=work/'telemetry'/'trial.json';report.parent.mkdir(); f=Path('/fixture'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    r=e.new_trial(1,0,8.,15);r.update(case=a.case,stage=a.stage,repeat=a.repeat,scope='SC26A full paired selected-logit battery on native backbone activations',groups=[],runtime_calls=[],programs=[],cache_refresh=False)
    start=time.perf_counter();emit('progress',progress(r))
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        m=load(f/'manifest.json');r['manifest_sha256']=digest_file(f/'manifest.json');require(m['identity']['model']==MODEL and m['identity']['revision']==REVISION,'MODEL_IDENTITY')
        rows=[x for x in m['rows'] if x['stage']==a.stage];require(len(rows)==15,'BATTERY_COVERAGE');groups={}
        for row in rows:
            p=f/row['fixture'];require(digest_file(p)==row['sha256'],'FIXTURE_DIGEST')
            with np.load(p,allow_pickle=False) as z:x,w,ref=(z[k].copy() for k in ('hidden','weight','logits'))
            key=hashlib.sha256(np.ascontiguousarray(w).tobytes()).hexdigest(); groups.setdefault(key,[]).append((row,x,w,ref))
        B=Backend(dict(nodes=[dict(out='head')]),work,report,r,a.threads,a.reserve_gib,8.); B.rt=Runtime(B.rt,r['runtime_calls'],lambda:r.get('current_node')); B.main_vregs=2048
        for ix,(key,items) in enumerate(groups.items()):
            stage=work/f'program-{ix}';stage.mkdir();r['current_node']=f'program-{ix}';B.begin('head');s=B.sym(e.Ref(LEVEL,initial=pack(items[0][1])));out=[]
            for j in range(2):
                p=B.lane_product(s,pack(items[0][2][:,j]));
                for k in range(10):p=p+B.raw_rotate(p,LANES*(1<<k))
                out.append(B.unlift(p))
            require(B.bootstrap_calls==0 and all(v.level()==LEVEL-1 for v in out),'HEAD_LEVEL_CONTRACT')
            for j,y in enumerate(out):B.d.Output(f'y{j}',y)
            B.stack.close();B.checkpoint('compile');t=time.perf_counter();main=B.compile_one(B.main,stage,'main_1gpus',2048);compile_s=time.perf_counter()-t
            B.checkpoint('encode_public_weights_and_keys');t=time.perf_counter();wrapper=B.rt.RawInputsWrapper(dict(B.constants));B.io.generate_and_serialize_evalkeys(str(main/'evalkeys'),str(main/'program_inputs'),B.enc_context);B.io.generate_and_serialize_plaintexts(str(main/'plaintexts'),str(main/'program_inputs'),wrapper);encode_s=time.perf_counter()-t
            B.checkpoint('worker_load');t=time.perf_counter();program=B.rt.FusedKernelProgram(B.context,str(stage/'compiled'),'main_1gpus');funcs=program.make_program(1,{'default':{'use_cudagraph':'False'},'main_1gpus':{'use_cudagraph':'False'}},wrapper);entry=funcs['main_1gpus'];load_s=time.perf_counter()-t
            r['timing']['compile_seconds']+=compile_s;r['timing']['public_encoding_and_evalkeys_seconds']+=encode_s;r['timing']['worker_load_seconds']+=load_s
            r['programs'].append(dict(weight_sha256=key,groups=len(items),compile_seconds=compile_s,encode_seconds=encode_s,load_seconds=load_s,runtime_bytes=e.bytes_under(main)))
            name=next(iter(B.inputs)); require(len(B.inputs)==1,'HEAD_INPUT_ABI')
            for row,x,w,ref in items:
                require(np.array_equal(w,items[0][2]),'WEIGHT_CACHE_COLLISION'); r['current_node']=row['fixture'];B.checkpoint('ciphertext_input');t=time.perf_counter();cpath=stage/'request_ciphertexts';wrap=B.rt.RawInputsWrapper({name:(pack(x),B.S)});B.io.generate_and_serialize_ciphertexts(str(cpath),str(main/'program_inputs'),wrap,B.enc_context);encrypted=B.io.deserialize_ciphertexts(B.context,str(cpath));enc_s=time.perf_counter()-t
                paths=sorted(cpath.rglob('*')) if cpath.is_dir() else [cpath];cipher_hash=hashlib.sha256()
                for cp in paths:
                    if cp.is_file():cipher_hash.update(digest_file(cp).encode())
                ciphertext_sha=cipher_hash.hexdigest();require(not any(g['ciphertext_sha256']==ciphertext_sha for g in r['groups']),'REPEATED_CIPHERTEXT_ARTIFACT')
                # Fresh ciphertext, same public program, no output handle reuse.
                B.checkpoint('worker_evaluate');t=time.perf_counter();entry.copy_ciphertext_inputs_to_gpu(str(main/'inputs'),1,encrypted);program.run();result=entry.get_program_outputs();worker_s=time.perf_counter()-t
                B.checkpoint('requester_decrypt_final');t=time.perf_counter();decoded=np.stack([np.asarray(B.encryptor.decrypt_and_decode(result[f'y{j}'],B.S)) for j in range(2)]);dec_s=time.perf_counter()-t;acc=terminal(decoded,ref)
                r['groups'].append(dict(fixture=row['fixture'],fixture_sha256=row['sha256'],accuracy=acc,ciphertext_sha256=ciphertext_sha,encrypt_and_deserialize_seconds=enc_s,worker_seconds=worker_s,decrypt_seconds=dec_s,weight_sha256=key));r['timing']['worker_seconds']+=worker_s;r['timing']['decrypt_seconds']+=dec_s;r['completed_nodes']+=1;B.checkpoint('stage_complete');require(acc['accepted'],'HEAD_ACCURACY');del result,encrypted,wrap
                if cpath.is_dir():shutil.rmtree(cpath)
                else:cpath.unlink(missing_ok=True)
            del entry,funcs,program,wrapper;B.inputs.clear();B.symbols.clear();B.constants.clear();B.ptcache.clear();B.diagcache.clear();B.active=None;B.main=None;B.program=None;B.boot_fn=None;gc.collect();shutil.rmtree(stage)
        r['encrypt_and_deserialize_seconds']=sum(g['encrypt_and_deserialize_seconds'] for g in r['groups']);r['timing']['encrypt_seconds']=None;r['timing_note']='separate combined requester encryption/deserialize metric; per-group worker time excludes it; no full-model timing';r['runtime_call_seconds']=aggregate(r['runtime_calls']);r['accuracy']={'accepted':len(r['groups'])==15 and all(x['accuracy']['accepted'] for x in r['groups'])};r['status']='PASS_BATTERY_HEAD' if r['accuracy']['accepted'] else 'FAIL_BATTERY_HEAD';r['phase']='complete'
    except Exception as exc:r.update(status='FRONTIER_BATTERY_HEAD',error=repr(exc));traceback.print_exc()
    finally:r['trial_wall_seconds']=time.perf_counter()-start;finish_report(r,save,report)
    return int(r['status']!='PASS_BATTERY_HEAD')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',required=True);p.add_argument('--stage',choices=('strategic','execution'),required=True);p.add_argument('--repeat',type=int,required=True);p.add_argument('--threads',type=int,default=2);p.add_argument('--reserve-gib',type=int,default=12);raise SystemExit(run(p.parse_args()))
