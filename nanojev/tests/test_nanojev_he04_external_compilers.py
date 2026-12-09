"""Local harness tests only. No HEIR/Cerium or cryptography assumed installed."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

SOURCE=Path(__file__).resolve().parents[1]/'docker'/'njhe04'
spec=importlib.util.spec_from_file_location('heir_smoke',SOURCE/'heir_smoke.py')
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class TestExternalCompilerHarness(unittest.TestCase):
    def test_generated_name_detection(self):
        src='package model\nfunc Forward() {}\nfunc Forward__configure() {}\nfunc Forward__encrypt__arg0() {}\nfunc Forward__decrypt__result0() {}\n'
        self.assertEqual(mod.go_names(src.splitlines()),('model','Forward'))
    def test_missing_decrypt_rejected(self):
        with self.assertRaises(ValueError): mod.go_names(['package model','func Forward__encrypt__arg0() {}'])
    def test_missing_entry_rejected(self):
        with self.assertRaises(ValueError): mod.go_names(['package model','func Other() {}'])
    def test_stage_failure_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); report={'stages':[]}
            self.assertFalse(mod.run_stage(root,report,'fixture',[sys.executable,'-c','import sys; print("fixture failure", file=sys.stderr); raise SystemExit(7)'],10))
            record=json.loads((root/'report.json').read_text())['stages'][0]
            self.assertEqual(record['exit_code'],7); self.assertEqual(record['status'],'FAIL'); self.assertIn('fixture failure',record['stderr_tail'])
    def test_stage_success_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); report={'stages':[]}
            self.assertTrue(mod.run_stage(root,report,'fixture',[sys.executable,'-c','print(123)'],10))
            self.assertEqual((root/'fixture.stdout.log').read_text().strip(),'123')
    def test_timeout_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); report={'stages':[]}
            self.assertFalse(mod.run_stage(root,report,'fixture',[sys.executable,'-c','import time; time.sleep(5)'],0.05))
            self.assertEqual(report['stages'][0]['status'],'TIME_LIMIT')

if __name__=='__main__': unittest.main()


def test_export_nonpersistent_buffer():
    import torch
    from torch import nn
    spec=importlib.util.spec_from_file_location('export_torch',SOURCE/'export_torch.py')
    exporter=importlib.util.module_from_spec(spec); spec.loader.exec_module(exporter)
    class Rotary(nn.Module):
        def __init__(self):
            super().__init__(); self.register_buffer('inv_freq',torch.arange(4.),persistent=False)
            self.register_buffer('unused',None,persistent=False)
        def forward(self,x): return x*self.inv_freq
    class Wrapped(nn.Module):
        def __init__(self): super().__init__(); self.original=nn.Module(); self.original.rotary_emb=Rotary()
        def forward(self,x): return self.original.rotary_emb(x)
    m=Wrapped().eval(); x=torch.randn(4); before=m(x).clone()
    assert 'original.rotary_emb.inv_freq' not in m.state_dict()
    assert exporter.persist_export_buffers(m)==['original.rotary_emb.inv_freq']
    assert torch.equal(m(x),before)
    exported=torch.export.export(m,(x,))
    assert 'original.rotary_emb.inv_freq' in exported.state_dict
    assert torch.equal(exported.module()(x),before)
    assert exporter.persist_export_buffers(m)==[]


def test_headwise_attention_native_and_export():
    import torch
    from torch import nn
    from torch.nn import functional as F
    spec=importlib.util.spec_from_file_location('qwen_layout',SOURCE/'qwen_layout.py')
    layout=importlib.util.module_from_spec(spec); spec.loader.exec_module(layout)
    torch.manual_seed(42)
    class Original(nn.Module):
        def __init__(self):
            super().__init__()
            self.q_proj=nn.Linear(12,16,bias=True)
            self.k_proj=nn.Linear(12,8,bias=True)
            self.v_proj=nn.Linear(12,8,bias=True)
            self.o_proj=nn.Linear(16,12,bias=True)
            self.q_norm=nn.RMSNorm(4,eps=1e-6)
            self.k_norm=nn.RMSNorm(4,eps=1e-6)
            self.scaling=.5
        def forward(self,x,cos,sin,mask):
            q=self.q_norm(self.q_proj(x).view(4,4,4)).transpose(0,1)
            k=self.k_norm(self.k_proj(x).view(4,2,4)).transpose(0,1)
            v=self.v_proj(x).view(4,2,4).transpose(0,1)
            def rope(a):
                return a*cos+torch.cat((-a[...,2:],a[...,:2]),dim=-1)*sin
            q,k=rope(q),rope(k).repeat_interleave(2,dim=0)
            v=v.repeat_interleave(2,dim=0)
            p=torch.softmax(q@k.transpose(-2,-1)*self.scaling+mask,dim=-1)
            return self.o_proj((p@v).transpose(0,1).reshape(4,16))
    a=Original().eval(); angle=torch.arange(4).unsqueeze(1)*torch.tensor([[.1,.2,.1,.2]])
    cos,sin=angle.cos(),angle.sin()
    mask=torch.triu(torch.full((4,4),torch.finfo(torch.float32).min),diagonal=1)
    m=layout.HeadwiseAttention(a,4,2,4,cos,sin,mask).eval()
    # Each original matrix coefficient must appear in the correct partition.
    for orig,parts,dim in [(a.q_proj,m.q,0),(a.k_proj,m.k,0),(a.v_proj,m.v,0),(a.o_proj,m.o,1)]:
        assert torch.equal(orig.weight,torch.cat([x.weight for x in parts],dim=dim))
    with torch.no_grad():
        for _ in range(4):
            x=torch.randn(4,12)
            torch.testing.assert_close(m(x),a(x,cos,sin,mask),rtol=1e-5,atol=1e-6)
        exported=torch.export.export(m,(x,))
        torch.testing.assert_close(exported.module()(x),a(x,cos,sin,mask),rtol=1e-5,atol=1e-6)
    for node in exported.graph.nodes:
        val=node.meta.get('val')
        if isinstance(val,torch.Tensor):
            assert val.ndim<=2, (node.name,val.shape)
        assert str(node.target) not in ('aten.matmul.default','aten.mm.default','aten.bmm.default'), node.target


def test_independent_operation_probes():
    import torch
    spec=importlib.util.spec_from_file_location('operation_probes',SOURCE/'operation_probes.py')
    probes=importlib.util.module_from_spec(spec); spec.loader.exec_module(probes)
    x=torch.arange(1,17,dtype=torch.float32).reshape(4,4)/32
    for name in probes.PROBES:
        model=probes.OperationProbe(name).eval()
        expected=model(x)
        assert expected.ndim == 2 and torch.isfinite(expected).all(), name
        exported=torch.export.export(model,(x,))
        torch.testing.assert_close(exported.module()(x),expected)
    torch.testing.assert_close(probes.OperationProbe('op_weighted_sum')(x),x[:1,:2]@x[2:4])
    torch.testing.assert_close(probes.OperationProbe('op_dot_reduce')(x),x[:1]@x[1:2].T)


def test_stdout_failure_recorded():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); report={'stages':[]}
        assert not mod.run_stage(root,report,'fixture',[sys.executable,'-c','print("Go test failure"); raise SystemExit(1)'],10)
        assert 'Go test failure' in report['stages'][0]['stdout_tail']


def test_generated_go_context_abis():
    """Exercise real Go invocation against mock ABI signatures, not FHE."""
    import shutil
    import subprocess
    import pytest
    go=shutil.which('go')
    if not go: pytest.skip('Go compiler not installed')
    template=(SOURCE/'runner.go.template').read_text().replace('PACKAGE_NAME','model').replace('ENTRY','Forward')
    common='''package model
    type Params struct{}
    type Encoder struct{}
    type Evaluator struct{}
    type Encryptor struct{}
    type Decryptor struct{}
    type Bootstrap struct{}
    type Cipher struct{ data []float64 }
    func Forward__encrypt__arg0(p Params,e *Encoder,v *Evaluator,k *Encryptor,x []float64) *Cipher {return &Cipher{x}}
    func Forward__decrypt__result0(p Params,e *Encoder,v *Evaluator,k *Decryptor,x *Cipher) []float64 {return x.data}
    '''
    fixtures=[
        ('func Forward__configure()(Params,*Encoder,*Evaluator,*Encryptor,*Decryptor){return Params{},&Encoder{},&Evaluator{},&Encryptor{},&Decryptor{}}\nfunc Forward(p Params,e *Encoder,v *Evaluator,x *Cipher)*Cipher{return x}', True),
        ('func Forward__configure()(*Bootstrap,*Decryptor,Params,*Encoder,*Evaluator,*Encryptor){return &Bootstrap{},&Decryptor{},Params{},&Encoder{},&Evaluator{},&Encryptor{}}\nfunc Forward(p Params,e *Encoder,v *Evaluator,b *Bootstrap,x *Cipher)*Cipher{if b==nil{panic("missing bootstrap")};return x}', True),
        ('func Forward__configure()(Params,*Encoder,*Evaluator,*Encryptor,*Decryptor,*Encoder){panic("must not configure ambiguous ABI")}\nfunc Forward(p Params,e *Encoder,v *Evaluator,x *Cipher)*Cipher{return x}', False),
    ]
    for source, valid in fixtures:
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'generated.go').write_text(common+source)
            (root/'generated_test.go').write_text(template)
            (root/'go.mod').write_text('module fixture\n\ngo 1.20\n')
            cases=[dict(shape=[2],input=[1.,2.],expected=[1.,2.],output_shape=[2]),dict(shape=[2],input=[3.,4.],expected=[3.,4.],output_shape=[2])]
            (root/'cases.json').write_text(json.dumps(cases))
            result=subprocess.run([go,'test','-v','.'],cwd=root,capture_output=True,text=True,timeout=120)
            assert (result.returncode==0)==valid, result.stdout+result.stderr
            if valid: assert result.stdout.count('NJHE04 ENCRYPTED CASE ')==2
            else: assert 'ambiguous context argument' in result.stdout and 'must not configure' not in result.stdout
