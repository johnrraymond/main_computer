"""Non-mutating wrapper over the existing Cerium runtime API.
Host boundary timings are not CUDA kernel event durations.
"""
import time
import os
import ctypes
import ctypes.util
from pathlib import Path
from collections import defaultdict

class CaptureRange:
    """Only active in a separate Nsight trace run; never alters baseline timing."""
    def __init__(self):
        self.lib=None;self.active=False
        if os.environ.get('NJHE07A_KERNEL_TRACE')=='1':
            candidates=[ctypes.util.find_library('cudart') or 'libcudart.so',*map(str,Path('/usr/local/cuda/lib64').glob('libcudart.so*'))]
            for candidate in candidates:
                try:self.lib=ctypes.CDLL(candidate);break
                except OSError:continue
            if self.lib is None:raise RuntimeError('CUDA_PROFILER_LIBRARY_UNAVAILABLE')
    def call(self,name):
        if getattr(self.lib,name)()!=0:raise RuntimeError('CUDA_PROFILER_API:'+name)
    def start(self):
        if self.lib is not None:
            self.call('cudaDeviceSynchronize');self.call('cudaProfilerStart');self.active=True
    def stop(self):
        if self.active:
            self.call('cudaDeviceSynchronize');self.call('cudaProfilerStop');self.active=False

class TimedEntry:
    def __init__(self, entry, measure, capture): self.entry=entry; self.measure=measure;self.capture=capture
    def __getattr__(self, name): return getattr(self.entry,name)
    def copy_ciphertext_inputs_to_gpu(self,*a,**kw):
        self.capture.start();return self.measure('input_copy_call',self.entry.copy_ciphertext_inputs_to_gpu,*a,**kw)
    def get_program_outputs(self,*a,**kw):
        try:return self.measure('output_collection_call',self.entry.get_program_outputs,*a,**kw)
        finally:self.capture.stop()

class TimedProgram:
    def __init__(self,program,measure): self.program=program; self.measure=measure; self.capture=CaptureRange()
    def __getattr__(self,name): return getattr(self.program,name)
    def make_program(self,*a,**kw):
        funcs=self.measure('make_program',self.program.make_program,*a,**kw)
        return {k:TimedEntry(v,self.measure,self.capture) if k=='main_1gpus' else v for k,v in funcs.items()}
    def run(self,*a,**kw): return self.measure('program_run_call',self.program.run,*a,**kw)

class Runtime:
    def __init__(self,rt,record,node): self.rt=rt; self.record=record; self.node=node
    def __getattr__(self,name): return getattr(self.rt,name)
    def measure(self,name,fn,*a,**kw):
        t=time.perf_counter()
        try: return fn(*a,**kw)
        finally: self.record.append(dict(node=self.node(),operation=name,seconds=time.perf_counter()-t))
    def FusedKernelProgram(self,*a,**kw): return TimedProgram(self.measure('program_construct',self.rt.FusedKernelProgram,*a,**kw),self.measure)

def aggregate(events):
    out=defaultdict(float)
    for e in events:out[e['operation']]+=e['seconds']
    return dict(out)
