"""Explicit initialization of the pinned installed GGML ABI (no compiler)."""
import ctypes as C
import os, time
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from .gguf import require
WIDTH=2048
D=128
KH=16
H=32
CHANNELS=8192
QKVZ=12288
HISTORY=3
STATE_SIZE=D*D*H

EXPORTS=['api', 'root', 'directory', 'base', 'registry', 'P', 'I', 'L', 'Z', 'B', 'F', 'g', 'commit', 'get_name', 'nbytes', 'get_data', 'op_name', 'type_name', 'tensor_get', 'tensor_set', 'buffer_name', 'TensorHeader', 'InitParams', 'init', 'free', 'new_tensor', 'new_graph', 'expand', 'mul_mat', 'mul', 'add', 'ssm_conv', 'unary', 'rms_norm', 'scale', 'view_3d', 'reshape_3d', 'cont', 'transpose', 'concat', 'gdn', 'set_output', 'backend_alloc', 'backend_compute', 'backend_sync', 'backend_free', 'buffer_free', 'supports_op', 'dev_count', 'dev_get', 'dev_name', 'dev_type', 'dev_init', 'header', 'shape', 'strides', 'name', 'operation', 'placement', 'raw_read', 'read', 'read_ints', 'put_raw', 'put', 'describe', 'cpu_device', 'cuda_device']

def bind(N):
    from tools.wec06b_python_model import load_binding
    api,_,_ = load_binding(True)

    root = (
        Path(os.environ["LOCALAPPDATA"])
        / "Programs/Ollama/lib/ollama"
    )

    directory = os.add_dll_directory(str(root))

    base = C.CDLL(str(root/"ggml-base.dll"))
    registry = C.CDLL(str(root/"ggml.dll"))

    P = C.c_void_p
    I = C.c_int
    L = C.c_int64
    Z = C.c_size_t
    B = C.c_bool
    F = C.c_float

    def g(name,args,result,registry_first=False):

        libs = [
            ("ggml-base.dll",base),
            ("ggml.dll",registry)
        ]

        if registry_first:
            libs.reverse()

        for label,lib in libs:

            try:
                fn = getattr(lib,name)
            except AttributeError:
                continue

            fn.argtypes = args
            fn.restype = result

            if os.environ.get("NJ_VERBOSE"):
                print("BOUND:",name,"FROM:",label)

            return fn

        raise RuntimeError(
            f"Missing native symbol: {name}"
        )

    commit = g(
        "ggml_commit",[],C.c_char_p
    )().decode()

    require(
        commit == "22089e2be",
        f"Unqualified commit: {commit}"
    )

    print("GGML COMMIT:",commit)

    get_name = g(
        "ggml_get_name",[P],C.c_char_p
    )

    nbytes = g("ggml_nbytes",[P],Z)
    get_data = g("ggml_get_data",[P],P)

    op_name = g(
        "ggml_op_name",[I],C.c_char_p
    )

    type_name = g(
        "ggml_type_name",[I],C.c_char_p
    )

    tensor_get = g(
        "ggml_backend_tensor_get",
        [P,P,Z,Z],None
    )

    tensor_set = g(
        "ggml_backend_tensor_set",
        [P,P,Z,Z],None
    )

    buffer_name = g(
        "ggml_backend_buffer_name",
        [P],C.c_char_p
    )

    class TensorHeader(C.Structure):

        _fields_ = [
            ("type",I),
            ("buffer",P),
            ("ne",L*4),
            ("nb",Z*4),
            ("op",I),
            ("op_params",I*16),
            ("flags",I),
            ("src",P*10),
            ("view_src",P),
            ("view_offs",Z)
        ]

    class InitParams(C.Structure):

        _fields_ = [
            ("mem_size",Z),
            ("mem_buffer",P),
            ("no_alloc",B)
        ]

    init = g("ggml_init",[InitParams],P)
    free = g("ggml_free",[P],None)

    new_tensor = g(
        "ggml_new_tensor_4d",
        [P,I,L,L,L,L],P
    )

    new_graph = g("ggml_new_graph",[P],P)

    expand = g(
        "ggml_build_forward_expand",
        [P,P],None
    )

    mul_mat = g("ggml_mul_mat",[P,P,P],P)
    mul = g("ggml_mul",[P,P,P],P)
    add = g("ggml_add",[P,P,P],P)

    ssm_conv = g("ggml_ssm_conv",[P,P,P],P)

    unary = g("ggml_unary",[P,P,I],P)

    rms_norm = g(
        "ggml_rms_norm",[P,P,F],P
    )

    scale = g("ggml_scale",[P,P,F],P)

    view_3d = g(
        "ggml_view_3d",
        [P,P,L,L,L,Z,Z,Z],P
    )

    reshape_3d = g(
        "ggml_reshape_3d",
        [P,P,L,L,L],P
    )

    cont = g("ggml_cont",[P,P],P)

    transpose = g(
        "ggml_transpose",[P,P],P
    )

    concat = g(
        "ggml_concat",[P,P,P,I],P
    )

    gdn = g(
        "ggml_gated_delta_net",
        [P,P,P,P,P,P,P,L],P
    )

    set_output = g(
        "ggml_set_output",[P],None
    )

    backend_alloc = g(
        "ggml_backend_alloc_ctx_tensors",
        [P,P],P
    )

    backend_compute = g(
        "ggml_backend_graph_compute",
        [P,P],I
    )

    backend_sync = g(
        "ggml_backend_synchronize",[P],None
    )

    backend_free = g(
        "ggml_backend_free",[P],None
    )

    buffer_free = g(
        "ggml_backend_buffer_free",[P],None
    )

    supports_op = g(
        "ggml_backend_supports_op",[P,P],B
    )

    dev_count = g(
        "ggml_backend_dev_count",[],Z,True
    )

    dev_get = g(
        "ggml_backend_dev_get",[Z],P,True
    )

    dev_name = g(
        "ggml_backend_dev_name",[P],C.c_char_p
    )

    dev_type = g(
        "ggml_backend_dev_type",[P],I
    )

    dev_init = g(
        "ggml_backend_dev_init",
        [P,C.c_char_p],P
    )

    def header(t):

        require(bool(t),"Null tensor")

        return C.cast(
            t,C.POINTER(TensorHeader)
        ).contents

    def shape(t):
        return tuple(int(x) for x in header(t).ne)

    def strides(t):
        return tuple(int(x) for x in header(t).nb)

    def name(t):
        return (get_name(t) or b"").decode(
            errors="replace"
        )

    def operation(t):
        return op_name(header(t).op).decode()

    def placement(t):

        buffer = header(t).buffer

        if not buffer:
            return "UNALLOCATED"

        return buffer_name(buffer).decode(
            errors="replace"
        )

    def raw_read(t):

        size = int(nbytes(t))

        require(
            0 < size <= (N*STATE_SIZE*4 + N*D*H*4 + 128*1024**2),
            f"Unexpected tensor size: {size}"
        )

        result = np.empty(size,dtype=np.uint8)

        tensor_get(
            t,P(result.ctypes.data),0,size
        )

        return result

    def read(t):

        h = header(t)

        require(
            h.type == 0,
            f"Expected F32: {name(t)}"
        )

        dims = shape(t)
        steps = strides(t)

        raw = raw_read(t)

        require(
            4+sum(
                (d-1)*s
                for d,s in zip(dims,steps)
            ) <= raw.nbytes,
            f"Invalid tensor extent: {name(t)}"
        )

        result = np.ndarray(
            shape=dims[::-1],
            dtype=np.float32,
            buffer=raw,
            strides=steps[::-1]
        ).copy(order="C").reshape(-1)

        require(
            np.isfinite(result).all(),
            f"Nonfinite tensor: {name(t)}"
        )

        return result

    def read_ints(t, cap=4096):
        # Bounded integer leaf read (NJ_PYGRAPH05L): index tensors only.
        h=header(t); require(int(h.type) in (24,25,26,27), f"Expected integer tensor: {name(t)} type {h.type}")
        dims=shape(t); steps=strides(t); size=1
        for d in dims: size*=int(d)
        require(size!=0, f"integer leaf empty: {name(t)}")
        require(size<=cap, f"integer leaf size {size} exceeds cap {cap}: {name(t)}")
        dt={24:np.int8,25:np.int16,26:np.int32,27:np.int64}[int(h.type)]
        raw=raw_read(t)
        return np.ndarray(shape=dims[::-1],dtype=dt,buffer=raw,strides=steps[::-1]).copy(order="C").reshape(-1).astype(np.int64)

    def put_raw(t,array):

        array = np.ascontiguousarray(array)

        require(
            array.nbytes == nbytes(t),
            f"Upload mismatch: {shape(t)} "
            f"{array.nbytes} != {nbytes(t)}"
        )

        tensor_set(
            t,P(array.ctypes.data),
            0,array.nbytes
        )

    def put(t,array):

        put_raw(
            t,np.ascontiguousarray(
                array,dtype=np.float32
            )
        )

    def describe(t):

        return {
            "name":name(t),
            "op":operation(t),
            "type":int(header(t).type),
            "shape":shape(t),
            "strides":strides(t),
            "params":tuple(
                int(x) for x in header(t).op_params
            ),
            "backend":placement(t),
            "view_offs":int(header(t).view_offs)
        }

    # Constructor and ABI qualification.

    ctx = init(InitParams(4*1024**2,None,True))

    require(bool(ctx),"ABI context failed")

    try:

        a = new_tensor(ctx,0,32,16,1,1)
        b = new_tensor(ctx,0,32,1,8,1)

        y = mul_mat(ctx,a,b)

        require(
            shape(y) == (16,1,8,1),
            "Axis2 matrix ABI mismatch"
        )

        require(
            header(y).src[0] == a
            and header(y).src[1] == b,
            "Matrix source ABI mismatch"
        )

        x = new_tensor(ctx,0,11,32,1,1)
        w = new_tensor(ctx,0,4,32,1,1)

        cv = ssm_conv(ctx,x,w)

        require(
            shape(cv) == (32,8,1,1),
            "Convolution ABI mismatch"
        )

        h = new_tensor(ctx,0,3,32,1,1)
        t = new_tensor(ctx,0,8,32,1,1)

        joined = concat(ctx,h,t,0)

        require(
            shape(joined) == (11,32,1,1),
            "Concat ABI mismatch"
        )

        q = new_tensor(ctx,0,D,KH,2,1)
        k = new_tensor(ctx,0,D,KH,2,1)
        v = new_tensor(ctx,0,D,H,2,1)

        gate = new_tensor(ctx,0,1,H,2,1)
        beta = new_tensor(ctx,0,1,H,2,1)

        state = new_tensor(ctx,0,D,D,H,1)

        result = gdn(
            ctx,q,k,v,gate,beta,state,2
        )

        require(
            int(np.prod(shape(result)))
            == 2*D*H+2*STATE_SIZE,
            "Recurrence ABI mismatch"
        )

    finally:
        free(ctx)

    print("NATIVE ABI CONTROL: PASS")

    cpu_device = None
    cuda_device = None

    for i in range(dev_count()):

        device = dev_get(i)
        label = dev_name(device).decode()
        kind = dev_type(device)

        print("DEVICE:",label,"TYPE:",kind)

        if kind == 0 and cpu_device is None:
            cpu_device = device

        if label == "CUDA0":
            cuda_device = device

    require(bool(cpu_device),"CPU device missing")
    require(bool(cuda_device),"CUDA0 device missing")
    values=locals()
    return SimpleNamespace(**{k:values[k] for k in EXPORTS})
