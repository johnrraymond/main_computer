from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import baseline as b
import numpy as np
import pytest


def kv(key,kind,value):
    raw=b.textbytes(value) if kind==8 else b.pack(b.SCALARS[kind],value)
    return b.KV(key,kind,b.textbytes(key)+b.pack('I',kind)+raw,value)


def fixture(path):
    vals=[('general.architecture',8,'qwen4exp'),('general.name',8,'fixture'),('general.alignment',4,32),('qwen4exp.expert_count',4,8),('qwen4exp.expert_used_count',4,2),('qwen4exp.block_count',4,2),('qwen4exp.ple.ngram_size',4,3),('qwen4exp.embedding_length_per_layer_input',4,4)]
    meta={k:kv(k,t,v) for k,t,v in vals};key='tokenizer.ggml.tokens';meta[key]=b.KV(key,9,b.textbytes(key)+b.pack('I',9)+b.pack('I',8)+b.pack('Q',2)+b.textbytes('a')+b.textbytes('b'))
    ts=[];payloads={};offset=0
    rng=np.random.default_rng(42)
    for name,shape in [('token_embd.weight',(4,6)),('output.weight',(4,6)),('per_layer_token_embd.weight',(4,2048))]+[(f'blk.{i}.ffn_{kind}_exps.weight',(4,4,8)) for i in range(2) for kind in ('gate','up','down')]+[(f'blk.{i}.ffn_gate_inp.weight',(4,8)) for i in range(2)]+[('blk.1.ple_key.weight',(4,4)),('blk.0.attn_q.weight',(4,4))]:
        t=b.Tensor(name,shape,0,b.align(offset,32));ts.append(t);offset=t.offset+t.size
        payloads[name]=rng.normal(size=np.prod(shape)).astype('<f4').tobytes()
    head=b.serialize(meta,ts,32)
    with path.open('wb') as f:
        f.write(head)
        for t in ts:
            f.write(bytes(len(head)+t.offset-f.tell()));f.write(payloads[t.name])
    return meta,ts,payloads


def test_real_export_and_slices(tmp_path):
    src=tmp_path/'source.gguf';dst=tmp_path/'out.gguf';meta,ts,raw=fixture(src);h=b.read_header(src)
    cap=b.layout(h,4)[2];before=b.sha(src)
    report=b.export(src,dst,cap)
    assert report['retained_experts_per_layer']==4
    assert dst.stat().st_size==cap and report['actual_file_sha256']==b.sha(dst)
    assert before==b.sha(src)
    new=b.read_header(dst)
    assert new.kv['tokenizer.ggml.tokens'].raw==meta['tokenizer.ggml.tokens'].raw
    assert not any('ple.' in key or key.endswith('embedding_length_per_layer_input') for key in new.kv)
    assert b.scalar(new.kv,'qwen4exp.expert_count')==4
    for t in new.tensors:
        with dst.open('rb') as f:
            f.seek(new.data_start+t.offset);actual=f.read(t.size)
        m=b.EXPERT.fullmatch(t.name) or b.ROUTER.fullmatch(t.name)
        if m:
            stride=len(raw[t.name])//8;ids=report['retained_expert_ids'][m[1]]
            assert actual==b''.join(raw[t.name][e*stride:(e+1)*stride] for e in ids)
        else:assert actual==raw[t.name]
    assert 'per_layer_token_embd.weight' not in {t.name for t in new.tensors}


def test_tight_budget(tmp_path):
    path=tmp_path/'source.gguf';fixture(path);h=b.read_header(path)
    with pytest.raises(ValueError,match='Budget'):b.choose_count(h,b.layout(h,2)[2]-1)
    k,result=b.choose_count(h,b.layout(h,6)[2]-1);assert k==4 and result[2]<b.layout(h,6)[2]


def test_no_overwrite(tmp_path):
    path=tmp_path/'source.gguf';fixture(path);dest=tmp_path/'out.gguf';dest.write_bytes(b'keep')
    with pytest.raises(FileExistsError):b.export(path,dest,1000000)
    assert dest.read_bytes()==b'keep'


def test_truncated_file(tmp_path):
    path=tmp_path/'source.gguf';fixture(path)
    with path.open('r+b') as f:f.truncate(path.stat().st_size-1)
    with pytest.raises(ValueError,match='bounds'):b.read_header(path)


def test_native_quant_layout():
    assert b.Tensor('q4',(2048,512,256),12,0).size==150994944
    assert b.Tensor('q6',(512,2048,256),14,0).size==220200960
    assert b.Tensor('ple',(128,160003584),6,0).size==14080315392
    with pytest.raises(ValueError):_=b.Tensor('bad',(127,2),6,0).size


def test_router_selection():
    x=np.array([[1,0],[.9,.1],[-1,0],[0,1]],dtype=np.float32)
    assert b.select_router_rows(x,2)==[0,2]


def test_quantized_expert_bytes_are_not_requantized(tmp_path):
    src=tmp_path/'native.gguf';dst=tmp_path/'out.gguf';meta,_,_=fixture(tmp_path/'fixture.gguf')
    meta['qwen4exp.block_count']=kv('qwen4exp.block_count',4,1)
    shapes=[('token_embd.weight',(256,2),0),('output.weight',(256,2),0),('per_layer_token_embd.weight',(128,8),6),('blk.0.ffn_gate_exps.weight',(256,256,8),12),('blk.0.ffn_up_exps.weight',(256,256,8),12),('blk.0.ffn_down_exps.weight',(256,256,8),14),('blk.0.ffn_gate_inp.weight',(256,8),0)]
    ts=[];offset=0;raw={};rng=np.random.default_rng(123)
    for n,shape,typ in shapes:
        t=b.Tensor(n,shape,typ,b.align(offset,32));ts.append(t);offset=t.offset+t.size
        raw[n]=rng.normal(size=np.prod(shape)).astype('<f4').tobytes() if typ==0 else rng.integers(0,256,t.size,dtype=np.uint8).tobytes()
    header=b.serialize(meta,ts,32)
    with src.open('wb') as f:
        f.write(header)
        for t in ts:f.write(bytes(len(header)+t.offset-f.tell()));f.write(raw[t.name])
    h=b.read_header(src);r=b.export(src,dst,b.layout(h,4)[2]);new=b.read_header(dst)
    for t in new.tensors:
        if not b.EXPERT.fullmatch(t.name):continue
        stride=len(raw[t.name])//8
        with dst.open('rb') as f:
            f.seek(new.data_start+t.offset);assert f.read(t.size)==b''.join(raw[t.name][e*stride:(e+1)*stride] for e in r['retained_expert_ids']['0'])
