"""Static rank-2 Qwen3 attention layout; no FHE-specific math or approximations."""
import torch
from torch import nn


def split_projection(linear, heads, dim, *, output=False):
    """Partition the public checkpoint matrix without changing any coefficient."""
    w = linear.weight.detach()
    if output:
        assert w.shape[1] == heads * dim
        chunks = [w[:, h*dim:(h+1)*dim].contiguous() for h in range(heads)]
        # Bias belongs to the sum, not each partial projection.
        biases = [None] * heads
    else:
        assert w.shape[0] == heads * dim
        chunks = [w[h*dim:(h+1)*dim, :].contiguous() for h in range(heads)]
        biases = [None if linear.bias is None else linear.bias.detach()[h*dim:(h+1)*dim].contiguous() for h in range(heads)]
    result = nn.ModuleList()
    for weight, bias in zip(chunks, biases):
        # Avoid random initialization and additional copies of large matrices.
        block = nn.Linear(weight.shape[1], weight.shape[0], bias=bias is not None, device='meta')
        block.weight = nn.Parameter(weight, requires_grad=False)
        if bias is not None:
            block.bias = nn.Parameter(bias, requires_grad=False)
        result.append(block)
    return result


class HeadwiseAttention(nn.Module):
    def __init__(self, original, nq, nk, dim, cos, sin, mask):
        super().__init__()
        assert nq % nk == 0 and dim % 2 == 0
        self.nq, self.nk, self.groups = nq, nk, nq // nk
        self.scaling = float(original.scaling)
        self.q = split_projection(original.q_proj, nq, dim)
        self.k = split_projection(original.k_proj, nk, dim)
        self.v = split_projection(original.v_proj, nk, dim)
        self.o = split_projection(original.o_proj, nq, dim, output=True)
        self.register_buffer('out_bias', None if original.o_proj.bias is None else original.o_proj.bias.detach())
        self.q_norm, self.k_norm = original.q_norm, original.k_norm
        # Public fixed positions, exact signed half rotation with rank-2 slices.
        self.half = dim // 2
        self.register_buffer('cos', cos.detach())
        self.register_buffer('sin', sin.detach())
        assert mask.shape == (cos.shape[0], cos.shape[0])
        self.tokens = cos.shape[0]

    def rope(self, x):
        return x*self.cos + torch.cat((-x[:, self.half:], x[:, :self.half]), dim=1)*self.sin

    def forward(self, x):
        keys = [self.rope(self.k_norm(k(x))) for k in self.k]
        values = [v(x) for v in self.v]
        result = None
        for h, (q, out) in enumerate(zip(self.q, self.o)):
            query = self.rope(self.q_norm(q(x)))
            key, value = keys[h//self.groups], values[h//self.groups]
            # Both Q and K, and both probabilities and V, are secret-derived.
            # HEIR's vecmat path requires a public matrix. Express the exact
            # same contractions as multiply/reduce and broadcast/add instead.
            rows = [value[:1]]
            for t in range(1, self.tokens):
                qrow = query[t:t+1]
                scores = torch.cat([(qrow * key[j:j+1]).sum(dim=1, keepdim=True)
                                    for j in range(t+1)], dim=1) * self.scaling
                probabilities = torch.softmax(scores, dim=-1, dtype=torch.float32).to(query.dtype)
                weighted = probabilities[:, :1] * value[:1]
                for j in range(1, t+1):
                    weighted = weighted + probabilities[:, j:j+1] * value[j:j+1]
                rows.append(weighted)
            contribution = out(torch.cat(rows, dim=0))
            result = contribution if result is None else result + contribution
        return result if self.out_bias is None else result + self.out_bias


class HeadwiseLayer(nn.Module):
    def __init__(self, layer, nq, nk, dim, cos, sin, mask):
        super().__init__()
        self.input_norm = layer.input_layernorm
        self.attention = HeadwiseAttention(layer.self_attn, nq, nk, dim, cos, sin, mask)
        self.post_norm = layer.post_attention_layernorm
        self.mlp = layer.mlp

    def forward(self, x):
        x = x + self.attention(self.input_norm(x))
        return x + self.mlp(self.post_norm(x))


class HeadwiseBackbone(nn.Module):
    def __init__(self, backbone, example):
        super().__init__()
        c = backbone.config
        assert example.ndim == 3 and example.shape[0] == 1
        positions = torch.arange(example.shape[1], device=example.device).unsqueeze(0)
        with torch.no_grad():
            cos, sin = backbone.rotary_emb(example, positions)
        mask = torch.triu(torch.full((example.shape[1], example.shape[1]), torch.finfo(example.dtype).min, dtype=example.dtype, device=example.device), diagonal=1)
        self.layers = nn.ModuleList(HeadwiseLayer(layer, c.num_attention_heads, c.num_key_value_heads, c.head_dim, cos[0], sin[0], mask) for layer in backbone.layers)
        self.norm = backbone.norm
        assert len(self.layers) == c.num_hidden_layers

    def forward(self, x):
        for layer in self.layers:
            x = layer(x)
        return self.norm(x)
