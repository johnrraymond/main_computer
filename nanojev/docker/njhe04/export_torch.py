"""Export native PyTorch model directly, without NJHE03 handwritten polynomial substitutions."""
import argparse
import json
import time
from pathlib import Path

REVISION = 'c1899de289a04d12100db370d81485cdf75e47ca'
MODEL = 'Qwen/Qwen3-0.6B'


def persist_export_buffers(model):
    """Make frozen export buffers visible in state_dict without changing values.

    Torch-MLIR's frozen FX importer looks up buffers in state_dict, whereas
    PyTorch export normally keeps nonpersistent buffers in constants. Only
    the ephemeral in-memory export instance is changed, never the checkpoint.
    """
    promoted = []
    for prefix, module in model.named_modules():
        for name in sorted(module._non_persistent_buffers_set):
            value = module._buffers.get(name)
            if value is None:
                continue
            module.register_buffer(name, value, persistent=True)
            promoted.append(f'{prefix}.{name}' if prefix else name)
    state = model.state_dict()
    if any(name not in state for name in promoted):
        raise RuntimeError('EXPORT_BUFFER_STATE_MAPPING')
    return promoted


def probe_frozen_buffer_import():
    """Build-time gate for the exact Torch-MLIR frozen-buffer import path."""
    import torch
    from torch import nn
    from torch_mlir.fx import OutputType, export_and_import
    class BufferProbe(nn.Module):
        def __init__(self):
            super().__init__()
            self.register_buffer('inv_freq', torch.arange(1., 5.), persistent=False)
        def forward(self, x):
            return x * self.inv_freq
    model = BufferProbe().eval()
    assert persist_export_buffers(model) == ['inv_freq']
    with torch.no_grad():
        module = export_and_import(model, torch.ones(4), output_type=OutputType.LINALG_ON_TENSORS, func_name='forward')
    assert 'func.func' in str(module)
    print('NJHE04 FROZEN BUFFER IMPORT PASS', flush=True)


def export(out, target, tokens):
    import torch
    import torch_mlir
    from torch_mlir.fx import OutputType
    from torch_mlir import ir
    from torch import nn
    out.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(4)
    torch.manual_seed(42)
    if target == 'control':
        # Tests genuine nonlinear torch graph, not a substitute for Qwen.
        model = nn.Sequential(nn.Linear(8, 8), nn.Sigmoid(), nn.Linear(8, 8)).eval()
        xs = [torch.rand(1, 8) - 0.5, torch.rand(1, 8) - 0.5]
        details = {'scope': 'synthetic control only', 'layers': 0, 'width': 8, 'tokens': 1}
    elif target.startswith('op_'):
        from operation_probes import OperationProbe
        model = OperationProbe(target).eval()
        xs = [torch.rand(4,4)*0.4+0.1, torch.rand(4,4)*0.4+0.1]
        details = {'scope': 'independent synthetic operation probe; secret input; not full backbone', 'operation': target, 'layers': 0, 'width': 4, 'tokens': 4}
    elif target == 'layout':
        from qwen_layout import HeadwiseAttention
        class QwenStyleRMSNorm(nn.Module):
            def __init__(self, width):
                super().__init__()
                self.weight = nn.Parameter(torch.ones(width))
            def forward(self, x):
                z = x.to(torch.float32)
                z = z * torch.rsqrt(z.pow(2).mean(-1, keepdim=True) + 1e-6)
                return self.weight * z.to(x.dtype)
        class AttentionFixture(nn.Module):
            def __init__(self):
                super().__init__()
                self.q_proj = nn.Linear(8,8,bias=False)
                self.k_proj = nn.Linear(8,4,bias=False)
                self.v_proj = nn.Linear(8,4,bias=False)
                self.o_proj = nn.Linear(8,8,bias=False)
                self.q_norm = QwenStyleRMSNorm(4)
                self.k_norm = QwenStyleRMSNorm(4)
                self.scaling = 0.5
        a = AttentionFixture().eval()
        angles = torch.arange(tokens).unsqueeze(1)*torch.tensor([[0.1, 0.2, 0.1, 0.2]])
        mask = torch.triu(torch.full((tokens,tokens),torch.finfo(torch.float32).min),diagonal=1)
        model = HeadwiseAttention(a,2,1,4,angles.cos(),angles.sin(),mask).eval()
        xs = [torch.rand(tokens,8)-0.5,torch.rand(tokens,8)-0.5]
        details = {'scope': 'synthetic rank-2 causal attention compiler coverage probe, not full backbone', 'layers': 0, 'width': 8, 'tokens': tokens, 'layout': 'headwise_rank2_explicit_secret_contractions'}
    else:
        from transformers import AutoModel, AutoTokenizer
        from huggingface_hub import snapshot_download
        snapshot = snapshot_download(MODEL, revision=REVISION, local_files_only=True)
        backbone = AutoModel.from_pretrained(snapshot, dtype=torch.float32, attn_implementation='eager', local_files_only=True).eval()
        cfg = backbone.config
        assert (cfg.num_hidden_layers, cfg.hidden_size, cfg.intermediate_size) == (28, 1024, 3072)
        tokenizer = AutoTokenizer.from_pretrained(snapshot, local_files_only=True)
        ids = [tokenizer(s, add_special_tokens=False, return_tensors='pt').input_ids[:, :tokens] for s in (
            'Mathematics reveals the structure of physical systems and complex phenomena.',
            'A quiet forest grows beside a flowing river in the mountains.')]
        assert all(i.shape == (1, tokens) for i in ids) and not torch.equal(ids[0], ids[1])
        # Only public checkpoint weight partitions and tensor layout are changed.
        # Native PyTorch activations, attention, and normalization remain intact.
        from qwen_layout import HeadwiseBackbone
        with torch.no_grad():
            embedded = [backbone.get_input_embeddings()(i).detach() for i in ids]
            reference = [backbone(input_ids=i, use_cache=False, return_dict=False)[0][0] for i in ids]
            model = HeadwiseBackbone(backbone, embedded[0]).eval()
            xs = [x[0].contiguous() for x in embedded]
            differential = []
            for x, expected in zip(xs, reference):
                actual = model(x)
                diff = (actual - expected).double()
                rel = (torch.linalg.vector_norm(diff, dim=-1) / torch.linalg.vector_norm(expected.double(), dim=-1).clamp_min(1e-12)).max().item()
                cosine = torch.nn.functional.cosine_similarity(actual.double(), expected.double(), dim=-1).min().item()
                differential.append({'max_abs': diff.abs().max().item(), 'worst_token_relative_l2': rel, 'min_token_cosine': cosine})
                if not (rel <= 1e-4 and cosine >= 0.999999):
                    raise RuntimeError('HEADWISE_NATIVE_DIFFERENTIAL: '+json.dumps(differential))
        details = {'scope': 'complete contextual decoder, rank-2 headwise layout, public position/mask, requester embedding lookup', 'model': MODEL, 'revision': REVISION, 'layers': 28, 'width': 1024, 'tokens': tokens, 'parameter_count': sum(p.numel() for p in backbone.parameters()), 'input_ids': [i.tolist() for i in ids], 'native_wrapper_differential': 'PASS', 'native_layout_differential': differential, 'layout': 'headwise_rank2_explicit_secret_contractions'}
        del backbone, embedded
    details['export_persistent_buffers'] = persist_export_buffers(model)
    for p in model.parameters():
        p.requires_grad_(False)
    with torch.no_grad():
        ys = [model(x).detach() for x in xs]
    if target == 'qwen':
        ys = reference  # FHE acceptance against the original unmodified model
    assert not torch.equal(ys[0], ys[1])
    cases = [{'shape': list(x.shape), 'input': x.flatten().tolist(), 'expected': y.flatten().tolist(), 'output_shape': list(y.shape)} for x,y in zip(xs,ys)]
    (out/'cases.json').write_text(json.dumps(cases))
    (out/'target.json').write_text(json.dumps(details, indent=2))
    print('NJHE04 TORCH EXPORT', json.dumps(details), flush=True)
    start = time.monotonic()
    module = torch_mlir.fx.export_and_import(model, xs[0], output_type=OutputType.LINALG_ON_TENSORS, func_name="forward")
    with module.context:
        functions = [op for op in module.body.operations if op.operation.name == 'func.func' and str(op.attributes['sym_name']) == '"forward"']
        if len(functions) != 1:
            raise RuntimeError('expected a single forward entrypoint')
        fn = functions[0]
        ft = ir.FunctionType(ir.TypeAttr(fn.attributes['function_type']).value)
        if len(ft.inputs) != 1:
            raise RuntimeError(f'expected one input, not lifted plaintext weights: {ft}')
        fn.attributes['arg_attrs'] = ir.ArrayAttr.get([ir.DictAttr.get({'secret.secret': ir.UnitAttr.get()})])
        # Do not elide weights or resource blobs. Write MLIR text including resource payloads.
        with (out/'torch.mlir').open('w') as f:
            module.operation.print(file=f)
    details['export_seconds'] = time.monotonic()-start
    details['mlir_bytes'] = (out/'torch.mlir').stat().st_size
    (out/'target.json').write_text(json.dumps(details, indent=2))
    print('NJHE04 TORCH EXPORT COMPLETE', json.dumps(details), flush=True)

if __name__ == '__main__':
    p=argparse.ArgumentParser(); p.add_argument('output',type=Path); p.add_argument('target', choices=['control','layout','qwen','op_public_linear','op_secret_matmul','op_secret_multiply','op_reduce_sum','op_dot_reduce','op_broadcast','op_weighted_sum','op_slice_concat','op_transpose','op_rmsnorm','op_rope','op_softmax','op_silu']); p.add_argument('--tokens', type=int, default=4, choices=range(2,9)); a=p.parse_args(); export(a.output,a.target,a.tokens)
