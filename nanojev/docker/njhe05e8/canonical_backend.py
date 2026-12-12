"""One compiled square reused by both reload and resident controls.

Only the fixed, source-pinned Coarse3 square0..3 loop is canonicalized.
No comparison of independently compiled binaries and no cross-key reuse.
"""
import shutil
from bench_common import require
from cache_contract import tree_digest
from resident_backend import ResidentBackend
from canonical_contract import GROUP, cache_key, require_square, require_reuse
from speed_math import policy

class CanonicalBackend(ResidentBackend):
    def signature(self,name,levels):
        require_square(name,self.inputs,levels,self.bootstrap_calls,policy('coarse3'))
        return super().signature(cache_key(name),levels)

    def stage_program(self,stage,name,signature):
        key=cache_key(name)
        if name in GROUP[1:]:
            require(self.artifacts.has(key),'CANONICAL_SQUARE_NOT_COMPILED')
        main_dir,hit=super().stage_program(stage,key,signature)
        if hit:
            # Cache bookkeeping uses canonical key, telemetry uses logical node.
            self.r['compiled_register_profiles'][-1]['node']=name
        return main_dir,hit

    def commit_stage(self,main_dir,name,signature,hit):
        key=cache_key(name)
        super().commit_stage(main_dir,key,signature,hit)
        if name in GROUP:
            cached=self.artifacts.lookup(key,signature)
            digest=tree_digest(main_dir)
            require(digest==self.artifacts.entries[key][2],'CANONICAL_ACTIVE_ARTIFACT_DRIFT')
            self.r['canonical']['events'].append(dict(node=name,cache_key=key,signature=signature,artifact=digest,compiled=not hit))

    def canonical_dir(self,signature,digest):
        # Keep the program's executable path stable for the entire session;
        # active-stage cleanup must not unlink files owned by a live program.
        cached=self.artifacts.lookup(GROUP[0],signature)
        require(self.artifacts.entries[GROUP[0]][2]==digest,'CANONICAL_CACHE_IDENTITY_DRIFT')
        folder=self.work/'canonical-compiled'
        main=folder/'main_1gpus'
        if not folder.exists():
            folder.mkdir()
            shutil.copytree(cached,main)
            boot=self.shared/'compiled'/'bootstrap_32Kslots_33levels_1gpus'
            require(boot.is_dir(),'CANONICAL_BOOTSTRAP_MISSING')
            (folder/boot.name).symlink_to(boot,target_is_directory=True)
        require(tree_digest(main)==digest,'CANONICAL_RESIDENT_ARTIFACT_DRIFT')
        return folder

    def load_resident(self,name,stage,main_dir,levels,wrapper):
        if name not in GROUP:
            return super().load_resident(name,stage,main_dir,levels,wrapper)
        self.artifacts.check_context(self.enc_context,self.context)
        state=self.r['residency']; event=self.r['canonical']['events'][-1]
        require(event['node']==name,'CANONICAL_EVENT_ORDER')
        sig=event['signature']; digest=event['artifact']
        folder=self.canonical_dir(sig,digest)
        old=self.resident
        if self.resident_enabled and name in GROUP[1:]:
            require_reuse(old,name,sig,digest)
            state['hits']+=1
            state['events'].append(dict(node=name,action='reuse',loaded_from=old['loaded_from'],artifact=digest,signature=sig))
            old['name']=name
            return old['program'],old['funcs']
        require(old is None,'CANONICAL_UNEXPECTED_LIVE_PROGRAM')
        program=self.rt.FusedKernelProgram(self.context,str(folder),'main_1gpus')
        funcs=program.make_program(1,{'default':{'use_cudagraph':'False'},'main_1gpus':{'use_cudagraph':'False'}},wrapper)
        state['loads']+=1
        state['events'].append(dict(node=name,action='load',artifact=digest,signature=sig))
        if self.resident_enabled:
            require(name==GROUP[0],'CANONICAL_RESIDENT_START')
            self.resident=dict(name=name,loaded_from=name,signature=sig,artifact=digest,program=program,funcs=funcs,wrapper=wrapper)
        return program,funcs
