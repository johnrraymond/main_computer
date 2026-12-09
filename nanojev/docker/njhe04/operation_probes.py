"""Independent Torch operation probes. All operands derived from x are secret.
No encryption implementation or numerical approximations are supplied here.
"""
import torch
from torch import nn

PROBES = (
    'op_public_linear', 'op_secret_matmul', 'op_secret_multiply',
    'op_reduce_sum', 'op_dot_reduce', 'op_broadcast', 'op_weighted_sum',
    'op_slice_concat', 'op_transpose', 'op_rmsnorm', 'op_rope',
    'op_softmax', 'op_silu',
)

class OperationProbe(nn.Module):
    def __init__(self, name):
        super().__init__()
        if name not in PROBES:
            raise ValueError(name)
        self.name = name
        self.linear = nn.Linear(4, 4, bias=False)
        self.register_buffer('cos', torch.tensor([[.9, .8, .9, .8]]))
        self.register_buffer('sin', torch.tensor([[.1, .2, .1, .2]]))

    def forward(self, x):
        a, b = x[:1], x[1:2]
        if self.name == 'op_public_linear': return self.linear(x)
        if self.name == 'op_secret_matmul': return a[:, :2] @ x[:2]
        if self.name == 'op_secret_multiply': return x * (x + .25)
        if self.name == 'op_reduce_sum': return x.sum(dim=1, keepdim=True)
        if self.name == 'op_dot_reduce': return (a * b).sum(dim=1, keepdim=True)
        if self.name == 'op_broadcast': return a[:, :1] * b
        if self.name == 'op_weighted_sum':
            return a[:, :1] * x[2:3] + a[:, 1:2] * x[3:4]
        if self.name == 'op_slice_concat': return torch.cat((x[:, 2:], x[:, :2]), dim=1)
        if self.name == 'op_transpose': return x.transpose(0, 1)
        if self.name == 'op_rmsnorm': return x * torch.rsqrt(x.square().mean(-1, keepdim=True) + 1e-6)
        if self.name == 'op_rope': return x * self.cos + torch.cat((-x[:, 2:], x[:, :2]), dim=1) * self.sin
        if self.name == 'op_softmax': return torch.softmax(x, dim=-1)
        if self.name == 'op_silu': return torch.nn.functional.silu(x)
        raise AssertionError(self.name)
