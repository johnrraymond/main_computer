"""Exact signed SIMD-style radix packing over the retained NJHE01 Paillier.
Public bounds preclude inter-lane carry. Lab protocol, not authenticated.
"""
from __future__ import annotations
import json, math, statistics, struct, subprocess, sys, time, threading, queue
from pathlib import Path
from tools.nanojev_he01_backbone_smoke import keypair,encrypt,decrypt

BYTES=512; MODULUS_BYTES=256; REQUEST_HEADER=struct.Struct('!H'); RESPONSE_HEADER=struct.Struct('!Hd')
def need(ok,msg):
    if not ok:raise ValueError(msg)

def validate(plan):
    s=plan['scale'];w=plan['weights'];b=plan['bias'];d=len(plan['terms'])
    need(plan['schema']=='nanojev.he09c.composition.v1' and s==4096 and 1<=d<=64 and len(w)==len(b) and len(w) in (1,2),'PLAN_SCHEMA')
    need(plan['feature_version']=='sc27m-structured-basis-v1' and len(plan['features'])==len(plan['bounds']) and all(math.isfinite(v) and v>0 for v in plan['bounds']) and all(isinstance(k,str) for k in plan['features']) and len(set(plan['features']))==len(plan['features']) and all(1<=len(t)<=3 and all(type(j) is int and 0<=j<len(plan['features']) for j in t) for t in plan['terms']),'FEATURE_PLAN')
    need(all(len(r)==d and all(type(x) is int and abs(x)<2**31 for x in r) for r in w) and all(type(x) is int and abs(x)<2**50 for x in b),'COEFFICIENT_RANGE')
    bound=max(abs(v)+s*sum(abs(x) for x in r) for v,r in zip(b,w));bits=max(2,(2*max(bound,s)+1).bit_length());lanes=2044//bits
    need(lanes>=1 and bound<2**(bits-1),'RADIX_BOUND');return dict(bits=bits,lanes=lanes,bound=bound,dimensions=d,outputs=len(w))

def pack_signed(values,bits):
    limit=1<<(bits-1);need(all(type(x) is int and -limit<x<limit for x in values),'SIGNED_DIGIT_RANGE')
    return sum(x<<(bits*i) for i,x in enumerate(values))

def unpack_signed(value,bits,lanes):
    base=1<<bits;out=[]
    for _ in range(lanes):
        digit=value%base;digit=digit-base if digit>=base//2 else digit;out.append(digit);value=(value-digit)//base
    need(value==0,'PACKED_CARRY');return out

def fixed(c):return int(c).to_bytes(BYTES,'big')
def wire_bytes(plan,lanes):
    layout=validate(plan);need(lanes>0,'EMPTY_REQUEST');chunks=(lanes+layout['lanes']-1)//layout['lanes']
    return chunks*(REQUEST_HEADER.size+RESPONSE_HEADER.size+BYTES*(layout['dimensions']+layout['outputs']))

def make_request(n,plan,rows):
    layout=validate(plan);k=len(rows);need(1<=k<=layout['lanes'] and all(len(r)==layout['dimensions'] and all(type(x) is int and abs(x)<=plan['scale'] for x in r) for r in rows),'REQUEST_RANGE')
    values=[pack_signed([r[j] for r in rows],layout['bits']) for j in range(layout['dimensions'])];need(all(abs(v)<n//3 for v in values),'PACKED_INPUT_MODULUS')
    return REQUEST_HEADER.pack(k)+b''.join(fixed(encrypt(n,v)) for v in values)

def worker_eval(n,plan,frame):
    layout=validate(plan);need(n.bit_length()==2048 and n%2==1,'KEY_SIZE');need(len(frame)==REQUEST_HEADER.size+layout['dimensions']*BYTES,'REQUEST_FRAME')
    k,=REQUEST_HEADER.unpack_from(frame);need(1<=k<=layout['lanes'],'LANE_COUNT');nn=n*n
    cs=[int.from_bytes(frame[REQUEST_HEADER.size+i*BYTES:REQUEST_HEADER.size+(i+1)*BYTES],'big') for i in range(layout['dimensions'])]
    need(all(0<c<nn and math.gcd(c,n)==1 for c in cs),'CIPHERTEXT_RANGE')
    # No private key or clear inputs. Bias encrypted freshly for every output;
    # this also rerandomizes the result even when all weights are zero.
    start=time.perf_counter();out=[]
    for weights,bias in zip(plan['weights'],plan['bias']):
        b=pack_signed([bias]*k,layout['bits']);need(abs(b)<n//3,'PACKED_BIAS_MODULUS');c=encrypt(n,b)
        for x,w in zip(cs,weights):
            if w:c=c*pow(x,w,nn)%nn
        out.append(c)
    return RESPONSE_HEADER.pack(k,time.perf_counter()-start)+b''.join(fixed(c) for c in out)

def decode_response(n,private,plan,frame,expected_lanes):
    layout=validate(plan);need(len(frame)==RESPONSE_HEADER.size+layout['outputs']*BYTES,'RESPONSE_FRAME');k,sec=RESPONSE_HEADER.unpack_from(frame);need(k==expected_lanes and math.isfinite(sec) and sec>=0,'RESPONSE_METADATA')
    ys=[]
    for j in range(layout['outputs']):
        c=int.from_bytes(frame[RESPONSE_HEADER.size+j*BYTES:RESPONSE_HEADER.size+(j+1)*BYTES],'big');need(0<c<n*n and math.gcd(c,n)==1,'OUTPUT_RANGE');v=unpack_signed(decrypt(n,private,c),layout['bits'],k);need(all(abs(x)<=layout['bound'] for x in v),'OUTPUT_DIGIT_BOUND');ys.append(v)
    return [list(v) for v in zip(*ys)],sec

def read_exact(stream,n,allow_eof=False):
    out=bytearray()
    while len(out)<n:
        s=stream.read(n-len(out))
        if not s:
            if allow_eof and not out:return None
            raise EOFError('TRUNCATED_FRAME')
        out.extend(s)
    return bytes(out)

def serve(plan_path):
    # This process loads only the pre-provisioned public affine plan and
    # receives a public modulus followed by fixed-size ciphertext frames.
    plan=json.loads(Path(plan_path).read_text(encoding='utf-8'));layout=validate(plan);inp=sys.stdin.buffer;out=sys.stdout.buffer;n=int.from_bytes(read_exact(inp,MODULUS_BYTES),'big')
    while True:
        header=read_exact(inp,REQUEST_HEADER.size,True)
        if header is None:return
        frame=header+read_exact(inp,layout['dimensions']*BYTES);out.write(worker_eval(n,plan,frame));out.flush()

class Session:
    def __init__(self,n,plan,path,timeout=60):
        self.n=n;self.plan=plan;self.timeout=timeout;self.size=RESPONSE_HEADER.size+BYTES*validate(plan)['outputs'];self.proc=None
        t=time.perf_counter();self.proc=subprocess.Popen([sys.executable,'-u','-m','docker.njhe09c.packed','--worker',str(path)],cwd=Path(__file__).resolve().parents[2],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=None)
        try:self.proc.stdin.write(n.to_bytes(MODULUS_BYTES,'big'));self.proc.stdin.flush()
        except BaseException:self.close();raise
        self.setup_seconds=time.perf_counter()-t
    def exchange(self,frame):
        q=queue.Queue(1)
        def work():
            try:self.proc.stdin.write(frame);self.proc.stdin.flush();q.put((True,read_exact(self.proc.stdout,self.size)))
            except BaseException as e:q.put((False,e))
        t=time.perf_counter();thread=threading.Thread(target=work,daemon=True);thread.start()
        try:ok,result=q.get(timeout=self.timeout)
        except queue.Empty:
            self.proc.kill();self.proc.wait(timeout=10);thread.join(timeout=2);self.close();raise TimeoutError('WORKER_FRAME_TIMEOUT')
        if not ok:raise result
        return result,time.perf_counter()-t
    def close(self):
        if self.proc is None:return
        p=self.proc
        try:
            if p.stdin:p.stdin.close()
            p.wait(timeout=2)
        except (OSError,subprocess.TimeoutExpired):p.kill();p.wait(timeout=10)
        finally:
            if p.stdout:p.stdout.close()
            self.proc=None
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()

def catalog(n,private,rows,repeats=3):
    """Measure actual primitive calls on packed game-derived fixed-point
    coordinates, no fake game prompts. Public constants are microbench controls.
    """
    vals=[int(v) for v in rows[:8]];bits=48;x=pack_signed(vals,bits);y=pack_signed(list(reversed(vals)),bits);nn=n*n;need(vals and abs(x)<n//3 and abs(y)<n//3,'CATALOG_INPUT')
    a,b=encrypt(n,x),encrypt(n,y);ops={
        'requester_encrypt':(lambda:encrypt(n,x),x,True),
        'worker_add':(lambda:a*b%nn,x+y,True),
        'worker_public_mul_8bit':(lambda:pow(a,127,nn),x*127,True),
        'worker_public_mul_16bit':(lambda:pow(a,32767,nn),x*32767,True),
        'worker_public_mul_31bit':(lambda:pow(a,2**31-1,nn),x*(2**31-1),True),
        'worker_negative_public_mul_31bit':(lambda:pow(a,-(2**31-1),nn),-x*(2**31-1),True),
        'worker_bias_encrypt':(lambda:encrypt(n,pack_signed([1]*len(vals),bits)),pack_signed([1]*len(vals),bits),True),
        'requester_decrypt':(lambda:decrypt(n,private,a),x,False)}
    out={}
    for name,(op,expected,enc) in ops.items():
        times=[]
        for _ in range(repeats):
            t=time.perf_counter();v=op();times.append(time.perf_counter()-t);need((decrypt(n,private,v) if enc else v)==expected,'PRIMITIVE_DIFFERENTIAL:'+name)
        out[name]=dict(median_seconds=statistics.median(times),samples_seconds=times,exact_integer=True,lanes=len(vals))
    return out

def estimate(plan,blocks,rows,ops):
    l=validate(plan);n=0;worst=0.;wire=plain=0;over=0
    for b in blocks:
        for idx in b['pairs'].values():
            chunks=(len(idx)+l['lanes']-1)//l['lanes'];n+=chunks;size=wire_bytes(plan,len(idx));base=sum(rows[i]['plain_bytes'] for i in idx);need(base>0,'WIRE_BASELINE');ratio=size/base;wire+=size;plain+=base;worst=max(worst,ratio);over+=ratio>10
    nonzero=sum(x!=0 for r in plan['weights'] for x in r)
    med=lambda k:ops[k]['median_seconds'];worker=n*(nonzero*(max(med('worker_public_mul_31bit'),med('worker_negative_public_mul_31bit'))+med('worker_add'))+l['outputs']*med('worker_bias_encrypt'))
    client=n*(l['dimensions']*med('requester_encrypt')+l['outputs']*med('requester_decrypt'))
    return dict(estimated_worker_seconds=worker,estimated_requester_crypto_seconds=client,estimated_total_seconds=worker+client,frames=n,request_and_response_bytes=wire,original_prompt_bytes=plain,max_wire_ratio=worst,over_budget_pairs=over,layout=l,bootstraps=0,worker_ct_ct_multiplications=0,worker_ciphertext_adds=nonzero*n,worker_public_scalar_multiplications=nonzero*n,requester_basis_multiplications_per_sample=sum(len(t)-1 for t in plan['terms']),security_audit='NOT_PERFORMED',scope='measured primitive medians × static packed operation count; not measured end-to-end')

if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1]!='--worker':raise SystemExit('worker requires public-plan path')
    serve(sys.argv[2])
