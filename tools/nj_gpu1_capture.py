"""Diagnostic installed-GPU1 prefill capture. Temporary context, production
worker configuration unchanged: gpu_layers=1, threads=6, batch=ubatch=8,
flash_attn on, identical prompt token IDs. First chunk only."""
import ctypes, hashlib, json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path.home() / "main_computer"))
from tools.wec06b_python_model import load_binding

PROMPT_IDS = [7734,264,11346,15673,314,1204,264,6165]
MODEL = Path.home() / ".ollama/models/blobs/sha256-daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5"
OUT = Path(os.environ["NJ_INSTALLED_CAPTURE"])

api, np, info = load_binding(True)
print("binding", info, flush=True)
base = ctypes.CDLL(str(Path(os.environ["LLAMA_CPP_LIB_PATH"]) / "ggml-base.dll"))
for name, restype, argtypes in [
    ("ggml_get_name", ctypes.c_char_p, [ctypes.c_void_p]),
    ("ggml_nelements", ctypes.c_int64, [ctypes.c_void_p]),
    ("ggml_nbytes", ctypes.c_size_t, [ctypes.c_void_p]),
    ("ggml_backend_tensor_get", None, [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]),
    ("ggml_op_name", ctypes.c_char_p, [ctypes.c_int]),
]:
    fn = getattr(base, name); fn.restype = restype; fn.argtypes = argtypes

rows = []
def capture(t):
    nbytes = base.ggml_nbytes(t)
    buf = ctypes.create_string_buffer(nbytes)
    base.ggml_backend_tensor_get(t, buf, 0, nbytes)
    ne = [ctypes.c_int64.from_address(t + 16 + 8 * i).value for i in range(4)]
    src0 = ctypes.c_void_p.from_address(t + 152).value
    if base.ggml_get_name(t).decode() == "node_77" and src0:
        nb = base.ggml_nbytes(src0)
        b2 = ctypes.create_string_buffer(nb)
        base.ggml_backend_tensor_get(src0, b2, 0, nb)
        Path(os.environ["NJ_INSTALLED_CAPTURE"] + ".node77-src0.bin").write_bytes(b2.raw)
        print("node77 src0", base.ggml_get_name(src0).decode(), nb,
              hashlib.sha256(b2.raw).hexdigest(), flush=True)
    rows.append({
        "name": base.ggml_get_name(t).decode(),
        "op": "unknown",
        "ne": ne, "nbytes": nbytes,
        "sha256": hashlib.sha256(buf.raw).hexdigest(),
        "src0_name": base.ggml_get_name(src0).decode() if src0 else None,
        "src0_sha256": None,
    })

CB = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_bool, ctypes.c_void_p)
def cb(t, ask, _ud):
    if ask:
        return True
    capture(t)
    return True
callback = CB(cb)

mp = api.llama_model_default_params()
mp.n_gpu_layers = 1
model = api.llama_model_load_from_file(str(MODEL).encode(), mp)
assert model, "model load failed"
cp = api.llama_context_default_params()
cp.n_ctx = 1024; cp.n_batch = 8; cp.n_ubatch = 8
cp.n_threads = 6; cp.n_threads_batch = 6
cp.flash_attn_type = 1
cp.cb_eval = callback
ctx = api.llama_init_from_model(model, cp)
assert ctx, "context creation failed"
batch = api.llama_batch_init(8, 0, 1)
for i, tok in enumerate(PROMPT_IDS):
    batch.token[i] = tok; batch.pos[i] = i
    batch.n_seq_id[i] = 1; batch.seq_id[i][0] = 0
    batch.logits[i] = 1 if i == 7 else 0
batch.n_tokens = 8
rc = api.llama_decode(ctx, batch)
print("decode rc", rc, "captured", len(rows), flush=True)
OUT.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
print("wrote", OUT)
