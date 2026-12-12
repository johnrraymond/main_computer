"""Disposable, same-key stage artifact cache. No ciphertexts or GPU handles cached."""
import gc, shutil, time, hashlib, json, os
from pathlib import Path
import numpy as np
from encrypted import Ref, bytes_under
from bench_common import require
from speed_probe import Backend, gpu_snapshot
from cache_contract import tree_digest, stage_signature, SessionCache

class CachedBackend(Backend):
    def enable_cache(self, identity):
        self.artifacts=SessionCache(self.work/'stage-cache',identity,self.enc_context,self.context)
    def signature(self,name,levels):
        return stage_signature(name,[(k,v.level) for k,v in self.inputs.items()],levels,self.constants,self.bootstrap_calls,self.S,self.main_vregs,self.bootstrap_vregs)
    def stage_program(self,stage,name,signature):
        self.artifacts.check_context(self.enc_context,self.context)
        main_dir=stage/'compiled'/'main_1gpus'
        if self.artifacts.has(name):
            t=time.perf_counter(); cached=self.artifacts.lookup(name,signature)
            main_dir.parent.mkdir(exist_ok=True)
            shutil.copytree(cached,main_dir)
            self.r['cache']['lookup_and_copy_seconds']=self.r['cache'].get('lookup_and_copy_seconds',0.)+time.perf_counter()-t
            self.r['cache']['compile_hits']+=1
            self.r['compiled_register_profiles'].append(dict(node=name,program='main_1gpus',vregs=self.main_vregs,cache_hit=True))
            return main_dir,True
        require(self.r['cache']['mode']=='cold','UNEXPECTED_WARM_CACHE_MISS')
        self.r['cache']['compile_misses']+=1
        return self.compile_one(self.main,stage,'main_1gpus',4096),False
    def commit_stage(self,main_dir,name,signature,hit):
        if not hit:
            t=time.perf_counter(); self.artifacts.commit(name,signature,main_dir)
            self.r['cache']['snapshot_seconds']=self.r['cache'].get('snapshot_seconds',0.)+time.perf_counter()-t
        self.r['cache']['retained_main_bytes']=self.artifacts.bytes

    def finish(self,name,out):
        require(name==self.active and len(out)>0,'STAGE_OUTPUT_SHAPE')
        ys=[self.sym(v) for v in out]
        for i,v in enumerate(ys):
            require(v.scale()==56 and v.level()>=3,'STAGE_OUTPUT_LEVEL_OR_SCALE')
            self.d.Output(f'y{i}',v)
        levels=[v.level() for v in ys]; self.stack.close()
        self.r['timing']['lowering_seconds']+=time.perf_counter()-self.t0
        stage=self.work/'active'; stage.mkdir()
        try:
            self.checkpoint('compile'); t=time.perf_counter()
            if self.bootstrap_calls and not self.boot_ready:
                boot_dir=self.compile_one(self.boot_fn,self.shared,'bootstrap_32Kslots_33levels_1gpus',4096)
            else: boot_dir=self.shared/'compiled'/'bootstrap_32Kslots_33levels_1gpus'
            signature=self.signature(name,levels)
            main_dir,hit=self.stage_program(stage,name,signature)
            if self.bootstrap_calls:
                (stage/'compiled'/boot_dir.name).symlink_to(boot_dir,target_is_directory=True)
            self.r['timing']['compile_seconds']+=time.perf_counter()-t
            self.checkpoint('encode_public_weights_and_keys')
            t=time.perf_counter()
            public=dict(self.constants)
            if self.bootstrap_calls: public.update(self.boot_inputs)
            wrapper=self.rt.RawInputsWrapper(public)
            if self.bootstrap_calls and not self.boot_ready:
                self.io.generate_and_serialize_evalkeys(str(boot_dir/'evalkeys'),str(boot_dir/'program_inputs'),self.enc_context)
                self.io.generate_and_serialize_plaintexts(str(boot_dir/'plaintexts'),str(boot_dir/'program_inputs'),wrapper)
                self.boot_ready=True
                self.r['shared_bootstrap_runtime_bytes']=bytes_under(boot_dir)
                self.r['shared_bootstrap_breakdown']=self.breakdown(boot_dir)
            if not hit:
                self.io.generate_and_serialize_evalkeys(str(main_dir/'evalkeys'),str(main_dir/'program_inputs'),self.enc_context)
                self.io.generate_and_serialize_plaintexts(str(main_dir/'plaintexts'),str(main_dir/'program_inputs'),wrapper)
            else:
                self.r['cache']['encoding_hits']+=1
            self.commit_stage(main_dir,name,signature,hit) # before any request ciphertext enters
            self.r['timing']['public_encoding_and_evalkeys_seconds']+=time.perf_counter()-t
            runtime_bytes=bytes_under(main_dir)
            breakdown=self.breakdown(main_dir)
            for k,v in breakdown.items(): self.r['runtime_breakdown'][k]+=v
            self.r['sum_generated_runtime_bytes']+=0 if hit else runtime_bytes
            self.r['cache']['referenced_main_bytes']+=runtime_bytes
            self.r['peak_stage_runtime_bytes']=max(self.r['peak_stage_runtime_bytes'],runtime_bytes+self.r.get('shared_bootstrap_runtime_bytes',0))
            self.checkpoint('ciphertext_input')
            fresh={k:(v.initial,self.S) for k,v in self.inputs.items() if v.ciphertext is None}
            if fresh:
                require(len(fresh)==len(self.inputs) and self.r['completed_nodes']==0,'UNEXPECTED_PLAINTEXT_AT_STAGE_BOUNDARY')
                t=time.perf_counter(); wrap=self.rt.RawInputsWrapper(fresh)
                cpath=stage/'request_ciphertexts'
                self.io.generate_and_serialize_ciphertexts(str(cpath),str(main_dir/'program_inputs'),wrap,self.enc_context)
                self.r['request_ciphertext_sha256']=tree_digest(cpath)
                self.r['request_ciphertext_bytes']=bytes_under(cpath) if cpath.is_dir() else cpath.stat().st_size
                self.r['timing']['encrypt_seconds']+=time.perf_counter()-t
                t=time.perf_counter(); initial=self.io.deserialize_ciphertexts(self.context,str(cpath))
                for k,v in self.inputs.items(): v.ciphertext=initial[k]; v.initial=None
                self.r['timing']['worker_seconds']+=time.perf_counter()-t
                del wrap,initial,fresh
            encrypted={k:v.ciphertext for k,v in self.inputs.items()}
            require(all(v is not None for v in encrypted.values()),'MISSING_CIPHERTEXT')
            self.checkpoint('worker_load'); t=time.perf_counter()
            program=self.rt.FusedKernelProgram(self.context,str(stage/'compiled'),'main_1gpus')
            funcs=program.make_program(1,{'default':{'use_cudagraph':'False'},'main_1gpus':{'use_cudagraph':'False'}},wrapper)
            self.r['timing']['worker_load_seconds']+=time.perf_counter()-t
            self.checkpoint('worker_evaluate'); t=time.perf_counter()
            entry=funcs['main_1gpus']
            entry.copy_ciphertext_inputs_to_gpu(str(main_dir/'inputs'),1,encrypted)
            program.run()
            result=entry.get_program_outputs()
            carry=[Ref(levels[i],ciphertext=result[f'y{i}']) for i in range(len(out))]
            self.r['timing']['worker_seconds']+=time.perf_counter()-t
            # The IR interpreter stores the same list; replace its symbolic
            # values with ciphertext handles before any subsequent node.
            out[:]=carry
            self.r['completed_nodes']+=1; self.r['bootstrap_calls']+=self.bootstrap_calls
            self.r['nodes'].append(dict(node=name,output_levels=levels,bootstrap_calls=self.bootstrap_calls,runtime_bytes=runtime_bytes,runtime_breakdown=breakdown,worker_seconds_total=self.r['timing']['worker_seconds'],timing={k:self.r['timing'][k]-self.timing_start[k] for k in self.r['timing']}))
            self.checkpoint('stage_complete')
            del result,entry,funcs,program,wrapper,public,encrypted
            print('NJHE05 NODE',self.r['completed_nodes'],name,'PASS_ENCRYPTED_EXECUTION',flush=True)
        finally:
            # Only this run's active-stage workspace, never the qualified checkout.
            self.inputs.clear(); self.symbols.clear(); self.constants.clear(); self.ptcache.clear(); self.diagcache.clear()
            self.active=None; self.main=None; self.program=None; self.boot_fn=None
            self.refresh_cache.clear()
            gc.collect(); shutil.rmtree(stage,ignore_errors=True)
