"""NJLV01: isolated CPU research benchmark; no production changes or downloads.

The reference verifier recomputes the specified scorer, NOT a cheap proof of
execution. Timings cover actual in-process binary frames, not network packets.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import math
import os
import platform
import struct
import sys
import time
import uuid
import zlib
from collections import defaultdict
from pathlib import Path
from statistics import median

import numpy as np

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
RELEASE = REPO / "nanojev/docker/njhe10i"
REPORTS = REPO / "runtime/reports/nanojev-latent/NJLV01"
PIN = "c1899de289a04d12100db370d81485cdf75e47ca"
MODEL_SHA = "3ca420c6656989b56bb848e7306434c727a8722b31dd5f73016cc3eb64ab041e"
ORIGINAL_SHA = "0934d4fc6bedd0f58fee45555c385ecaaa10b9105154cd731894795ee7d3dd7d"
HIDDEN, FEATURES = 1024, 2048
MAX_TOKENS = 32768
MODES = ("token32", "dense_fp32", "dense_fp16", "projected_fp16", "token32_seed")
# Framing is a laboratory ABI, not an existing deployed protocol. Request carries
# mode, token count, two label IDs, request identifier, payload length. Only
# seeded mode transmits the challenge seed + float64 relative amplitude.
REQ = struct.Struct("<4sBIII16sQ")
RES = struct.Struct("<4s16sIIQ")  # id, score count, trace float count, byte count
SEED_META = struct.Struct("<32sd")
DTYPES = {"dense_fp32": "<f4", "dense_fp16": "<f2", "projected_fp16": "<f2"}
ROOT_SCHEMA = "nanojev.njlv01.latent-verification.v1"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with Path(path).open("rb") as f:
        h = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def timed(fn):
    start = time.perf_counter_ns()
    value = fn()
    return value, (time.perf_counter_ns() - start) / 1e6


def bitfield(shape, seed):
    need(len(seed) == 32, "SEED_LENGTH")
    count = math.prod(shape)
    packed = hashlib.shake_256(b"NJLV01/input/v1\0" + seed).digest((count + 7) // 8)
    return np.unpackbits(np.frombuffer(packed, np.uint8), count=count).astype(np.float32).reshape(shape) * 2 - 1


def perturb(x, seed, relative):
    need(x.ndim == 2 and x.shape[1] == HIDDEN and np.isfinite(x).all(), "EMBEDDING_SHAPE")
    need(math.isfinite(relative) and 0 <= relative <= 1, "AMPLITUDE")
    amplitude = np.float32(relative * np.sqrt(np.mean(x.astype(np.float64) ** 2)))
    return x.astype(np.float32, copy=False) + amplitude * bitfield(x.shape, seed)


def project_fixture(x, basis):
    # Mirrors the repository's 16-bin/128-rank encoder for the synthetic fixture.
    z = np.asarray(x, np.float32) @ basis
    return np.stack([c.mean(0) if len(c) else np.zeros(128, np.float32)
                     for c in np.array_split(z, 16)]).reshape(FEATURES)


class Fixture:
    name = "synthetic-affine"
    projected = True

    def __init__(self, seed=20261219):
        rng = np.random.default_rng(seed)
        self.emb = rng.normal(0, .025, (512, HIDDEN)).astype(np.float32)
        self.basis = rng.normal(0, 1 / np.sqrt(HIDDEN), (HIDDEN, 128)).astype(np.float32)
        self.w = rng.normal(0, 1 / np.sqrt(FEATURES), (3, FEATURES))
        self.bias = np.zeros(3)
        self.identity = {"kind": "synthetic", "seed": seed, "trained": False,
                         "embedding_sha256": sha(self.emb.tobytes()),
                         "basis_sha256": sha(self.basis.tobytes()), "weights_sha256": sha(self.w.tobytes())}

    def tokenize(self, prompt):
        ids = np.asarray(prompt, dtype="<u4")
        return ids, (1, 2)

    def lookup(self, ids):
        need(np.max(ids) < len(self.emb), "TOKEN_RANGE")
        return self.emb[ids]

    def project(self, x):
        return project_fixture(x, self.basis)

    def infer(self, features, labels, trace):
        scores = self.w @ features.astype(np.float64) + self.bias
        return scores, features.astype(np.float32, copy=False) if trace else np.empty(0, np.float32)

    def choices(self, scores):
        return np.sign(scores).astype(int).tolist()


def release_modules(folder):
    """Only import reviewed repository source, never execute downloaded Python."""
    folder = Path(folder)
    for name, expected in (("model.npz", MODEL_SHA), ("source-candidate.npz", ORIGINAL_SHA)):
        need((folder / name).is_file() and file_sha(folder / name) == expected, "PINNED_ARTIFACT:" + name)
    meta = json.loads((folder / "release.json").read_text(encoding="utf-8"))
    need(meta["tag"] == "njhe10j2-affine-20261215" and meta["repo_id"] == "johnrraymond/NanoJev-HE-Affine"
         and meta["base_model"]["revision"] == PIN and meta["base_model"]["model"] == "Qwen/Qwen3-0.6B"
         and meta["model_sha256"] == MODEL_SHA and meta["source_candidate_sha256"] == ORIGINAL_SHA, "RELEASE_IDENTITY")
    # The published source imports two top-level siblings. Refuse ambiguous
    # module origins and use only this repository's copy.
    old = list(sys.path)
    sys.path[:0] = [str(RELEASE / "release_assets"), str(RELEASE)]
    try:
        for key, location in (("rewrite", RELEASE / "rewrite.py"), ("directional", RELEASE / "directional.py"),
                              ("inference", RELEASE / "release_assets/inference.py")):
            module = importlib.import_module(key)
            need(Path(module.__file__).resolve() == location.resolve(), "MODULE_ORIGIN:" + key)
        inference = sys.modules["inference"]
        model = inference.Model(folder, local_files_only=True)
        return model, inference, sys.modules["rewrite"]
    finally:
        sys.path[:] = old


class LiveAffine:
    name = "pinned-affine"
    projected = True

    def __init__(self, folder):
        self.model, self.api, self.rewrite = release_modules(folder)
        self.model._load_embedding()  # pinned local files only, hash verified
        self.identity = {"kind": self.name, "release": self.model.meta["tag"],
                         "model_sha256": MODEL_SHA, "source_candidate_sha256": ORIGINAL_SHA,
                         "base_model": self.model.meta["base_model"]}

    def tokenize(self, prompt):
        ids, labels = self.api.encode_choice(self.model.tok, prompt)
        return np.asarray(ids, dtype="<u4"), tuple(labels)

    def lookup(self, ids):
        torch = importlib.import_module("torch")
        return self.model.weight[torch.tensor(ids.astype(np.int64), dtype=torch.long)].half().float().numpy()

    def project(self, x):
        return self.rewrite.encode_tokens(x, self.model.original["basis"], int(self.model.original["bins"])).reshape(-1)

    def infer(self, features, labels, trace):
        scores = np.array([self.model.score_features(features, arm) for arm in ("neutral", "plus", "minus")])
        return scores, features.astype(np.float32, copy=False) if trace else np.empty(0, np.float32)

    def choices(self, scores):
        return np.sign(scores).astype(int).tolist()


class LiveNative:
    """Opt-in, matched neutral literal-choice readout; no strategic qualification."""
    name = "pinned-native"
    projected = False

    def __init__(self, folder):
        release, self.api, _ = release_modules(folder)
        self.torch = importlib.import_module("torch")
        from huggingface_hub import hf_hub_download
        from transformers import AutoModelForCausalLM, AutoTokenizer
        src = release.meta["base_model"]
        files = {**src["checkpoint_files"], **src["tokenizer_files"]}
        local = {}
        for name, digest in files.items():
            need(name == Path(name).name, "BASE_FILE_NAME")
            path = Path(hf_hub_download(src["model"], name, revision=PIN, local_files_only=True))
            need(file_sha(path) == digest, "BASE_FILE_HASH:" + name)
            local[name] = path
        root = local["tokenizer.json"].parent
        # Model config must be loaded from the exact locally cached revision.
        config = Path(hf_hub_download(src["model"], "config.json", revision=PIN, local_files_only=True))
        need(config.parent == root and all(p.parent == root for p in local.values()), "BASE_SNAPSHOT_MIX")
        shards = {p.name for p in root.glob("*.safetensors")}
        need(bool(shards) and shards == {n for n in files if n.endswith(".safetensors")}, "BASE_SHARD_SET")
        self.tok = AutoTokenizer.from_pretrained(str(root), local_files_only=True, trust_remote_code=False)
        self.model = AutoModelForCausalLM.from_pretrained(str(root), local_files_only=True,
                    trust_remote_code=False, use_safetensors=True, torch_dtype=self.torch.float32).eval().cpu()
        need(self.model.get_input_embeddings().weight.shape[1] == HIDDEN, "EMBEDDING_SHAPE")
        self.identity = {"kind": self.name, "base_model": src, "config_sha256": file_sha(config),
                         "dtype": "float32", "device": "cpu"}

    def tokenize(self, prompt):
        ids, labels = self.api.encode_choice(self.tok, prompt)
        return np.asarray(ids, dtype="<u4"), tuple(labels)

    def lookup(self, ids):
        with self.torch.inference_mode():
            return self.model.get_input_embeddings()(self.torch.from_numpy(ids.astype(np.int64))).float().numpy()

    def infer(self, x, labels, trace):
        torch = self.torch
        with torch.inference_mode():
            out = self.model(inputs_embeds=torch.from_numpy(np.array(x, np.float32, copy=True))[None],
                             use_cache=False, output_hidden_states=trace, return_dict=True)
            scores = out.logits[0,-1,list(labels)].double().numpy().copy()
            evidence = (np.concatenate([s.float().numpy().reshape(-1) for s in out.hidden_states])
                        if trace else np.empty(0, np.float32))
        return scores, evidence

    def choices(self, scores):
        return [int(np.argmax(scores))]


def pack_request(mode, ids, labels, request_id, data, seed, relative):
    n = len(ids)
    need(0 < n <= MAX_TOKENS and len(request_id) == 16 and len(labels) == 2, "REQUEST_SHAPE")
    if mode in ("token32", "token32_seed"):
        body = np.asarray(ids, dtype="<u4").tobytes()
        if mode == "token32_seed":
            body = SEED_META.pack(seed, relative) + body
    else:
        body = np.asarray(data, dtype=DTYPES[mode]).tobytes()
    return REQ.pack(b"LV01", MODES.index(mode), n, *labels, request_id, len(body)) + body


def unpack_request(frame):
    need(len(frame) >= REQ.size, "REQUEST_TRUNCATED")
    magic, m, n, a, b, rid, size = REQ.unpack_from(frame)
    need(magic == b"LV01" and m < len(MODES) and 0 < n <= MAX_TOKENS and a != b
         and size == len(frame) - REQ.size, "REQUEST_HEADER")
    mode = MODES[m]
    payload = memoryview(frame)[REQ.size:]
    if mode in ("token32", "token32_seed"):
        offset = SEED_META.size if mode == "token32_seed" else 0
        need(size == n * 4 + offset, "REQUEST_TOKEN_LENGTH")
        seed, relative = SEED_META.unpack_from(payload) if offset else (None, 0.)
        need(math.isfinite(relative) and 0 <= relative <= 1, "AMPLITUDE")
        return mode, rid, (a,b), np.frombuffer(payload[offset:], "<u4").copy(), seed, relative
    shape = (FEATURES,) if mode == "projected_fp16" else (n,HIDDEN)
    dtype = np.dtype(DTYPES[mode])
    need(size == math.prod(shape) * dtype.itemsize, "REQUEST_TENSOR_LENGTH")
    arr = np.frombuffer(payload, dtype).reshape(shape).astype(np.float32, copy=True)
    need(np.isfinite(arr).all(), "REQUEST_NONFINITE")
    return mode, rid, (a,b), arr, None, 0.


def pack_response(rid, scores, trace):
    scores = np.asarray(scores, dtype="<f8").reshape(-1)
    trace = np.asarray(trace, dtype="<f4").reshape(-1)
    need(len(scores) <= 3 and len(scores) > 0 and np.isfinite(scores).all() and np.isfinite(trace).all(), "RESPONSE_VALUES")
    body = scores.tobytes() + trace.tobytes()
    return RES.pack(b"LVR1", rid, len(scores), len(trace), len(body)) + body


def unpack_response(frame, rid, score_count, trace_count):
    need(len(frame) >= RES.size, "RESPONSE_TRUNCATED")
    magic, ident, s, t, size = RES.unpack_from(frame)
    need(magic == b"LVR1" and ident == rid and s == score_count and t == trace_count
         and size == 8*s + 4*t == len(frame)-RES.size, "RESPONSE_HEADER")
    scores = np.frombuffer(frame, "<f8", s, RES.size).copy()
    trace = np.frombuffer(frame, "<f4", t, RES.size+8*s).copy()
    need(np.isfinite(scores).all() and np.isfinite(trace).all(), "RESPONSE_NONFINITE")
    return scores, trace


def requester_data(engine, mode, ids, seed, relative, costs):
    if mode.startswith("token32"):
        return None
    x, costs["requester_lookup_ms"] = timed(lambda: engine.lookup(ids))
    x, costs["requester_bitfield_ms"] = timed(lambda: perturb(x, seed, relative))
    if mode == "projected_fp16":
        x, costs["requester_projection_ms"] = timed(lambda: engine.project(x))
    return x


def worker_input(engine, mode, data, seed, relative, costs):
    if mode.startswith("token32"):
        data, costs["worker_lookup_ms"] = timed(lambda: engine.lookup(data))
        if mode == "token32_seed":
            data, costs["worker_bitfield_ms"] = timed(lambda: perturb(data, seed, relative))
    if engine.projected and mode != "projected_fp16":
        data, costs["worker_projection_ms"] = timed(lambda: engine.project(data))
    return data


def expected_input(engine, mode, ids, seed, relative):
    # Independent of the worker frame; reproduce the specified wire precision.
    x = engine.lookup(ids)
    if mode != "token32":
        x = perturb(x, seed, relative)
    if mode == "projected_fp16":
        return engine.project(x).astype("<f2").astype(np.float32)
    if mode == "dense_fp16":
        x = x.astype("<f2").astype(np.float32)
    return engine.project(x) if engine.projected else x


def check(actual, expected, atol, rtol):
    return all(a.shape == b.shape and np.allclose(a, b, atol=atol, rtol=rtol)
               for a,b in zip(actual,expected))


def one_trial(engine, mode, prompt, seed, relative, trace, atol=1e-8, rtol=1e-6, compression=False):
    costs = {}
    (ids, labels), costs["tokenize_ms"] = timed(lambda: engine.tokenize(prompt))
    need(0 < len(ids) <= MAX_TOKENS, "TOKEN_COUNT")
    rid = hashlib.sha256(b"NJLV01/request" + seed + struct.pack("<d",relative) + mode.encode() + ids.tobytes()).digest()[:16]
    data = requester_data(engine, mode, ids, seed, relative, costs)
    wire, costs["request_pack_ms"] = timed(lambda: pack_request(mode,ids,labels,rid,data,seed,relative))
    parsed, costs["worker_unpack_ms"] = timed(lambda: unpack_request(wire))
    m, returned_id, lab, received, s, amplitude = parsed
    x = worker_input(engine,m,received,s,amplitude,costs)
    out, costs["worker_inference_ms"] = timed(lambda: engine.infer(x,lab,trace))
    response, costs["response_pack_ms"] = timed(lambda: pack_response(returned_id,*out))
    actual, costs["requester_unpack_ms"] = timed(lambda: unpack_response(response,rid,len(out[0]),len(out[1])))
    # Full reference recomputation including input regeneration and scoring.
    def verify():
        expected = engine.infer(expected_input(engine,mode,ids,seed,relative),labels,trace)
        return expected, check(actual,expected,atol,rtol)
    (reference, honest), costs["requester_verify_full_ms"] = timed(verify)
    # Attack diagnostics are outside timing, and same request ID is forged so
    # identifier checking alone cannot reject the attack.
    cold_input = expected_input(engine,mode,ids,seed,0.)
    challenge_changed_fraction = float(np.mean(x != cold_input))
    cold = engine.infer(cold_input,labels,trace)
    other_seed = hashlib.sha256(b"wrong challenge"+seed).digest()
    other = engine.infer(expected_input(engine,mode,ids,other_seed,relative),labels,trace)
    tampered = (actual[0].copy(),actual[1])
    tampered[0][0] += max(1., abs(tampered[0][0])*.1)
    def accepts(result):
        forged = pack_response(rid,*result)
        return check(unpack_response(forged,rid,len(out[0]),len(out[1])),reference,atol,rtol)
    baseline = engine.infer(expected_input(engine,"token32",ids,seed,0.),labels,False)[0]
    normal_ms = sum(v for k,v in costs.items() if k != "requester_verify_full_ms")
    compressed = None
    if compression:
        req_zip, req_ms = timed(lambda: zlib.compress(wire,1))
        res_zip, res_ms = timed(lambda: zlib.compress(response,1))
        req_plain, req_dec = timed(lambda: zlib.decompress(req_zip))
        res_plain, res_dec = timed(lambda: zlib.decompress(res_zip))
        need(req_plain == wire and res_plain == response,"COMPRESSION_ROUNDTRIP")
        compressed = dict(request_bytes=len(req_zip),response_bytes=len(res_zip),total_bytes=len(req_zip)+len(res_zip),
            request_compress_ms=req_ms,response_compress_ms=res_ms,request_decompress_ms=req_dec,response_decompress_ms=res_dec)
    return dict(mode=mode,tokens=len(ids),request_bytes=len(wire),response_bytes=len(response),
                request_payload_bytes=len(wire)-REQ.size,response_payload_bytes=len(response)-RES.size,
                returned_trace_floats=len(out[1]),total_bytes=len(wire)+len(response),
                token32_payload_bytes=4*len(ids),token18_reference_bytes=math.ceil(len(ids)*18/8),
                prompt_utf8_bytes=len(prompt.encode("utf-8")) if isinstance(prompt,str) else None,
                timings_ms=costs,service_ms=normal_ms,verified_ms=normal_ms+costs["requester_verify_full_ms"],
                compression=compressed, challenge_changed_fraction_at_scorer=challenge_changed_fraction,
                answer_preserved=engine.choices(actual[0])==engine.choices(baseline),
                max_score_change=float(np.max(abs(actual[0]-baseline))),
                max_reference_error=float(np.max(abs(actual[0]-reference[0]))),
                honest_accept=honest,unmodified_accept=accepts(cold),wrong_challenge_accept=accepts(other),
                modified_score_accept=accepts(tampered))


def summarize(rows):
    grouped = defaultdict(list)
    for r in rows:
        grouped[(r["tokens"],r["relative"],r["mode"])].append(r)
    summaries = []
    controls={(r["prompt_id"],r["relative"],r["repeat"]):r for r in rows if r["mode"]=="token32"}
    for (n,relative,mode),rs in grouped.items():
        def med(key):
            return median(r[key] for r in rs)
        keys = set().union(*(r["timings_ms"] for r in rs))
        pairs=[(r,controls[(r["prompt_id"],r["relative"],r["repeat"])]) for r in rs]
        prompt_ratios = [r["total_bytes"]/r["prompt_utf8_bytes"] for r in rs if r["prompt_utf8_bytes"]]
        summaries.append(dict(tokens=n,relative=relative,mode=mode,trials=len(rs),
            request_bytes=med("request_bytes"),response_bytes=med("response_bytes"),
            total_bytes=med("total_bytes"),wire_ratio_vs_token_control=median(r["total_bytes"]/b["total_bytes"] for r,b in pairs),
            max_wire_ratio_vs_matched_utf8=max(prompt_ratios) if prompt_ratios else None,
            within_historical_10x_utf8=all(p<=10 for p in prompt_ratios) if prompt_ratios else None,
            service_ms=med("service_ms"),verified_ms=med("verified_ms"),
            incremental_verified_ms=median(r["verified_ms"]-b["service_ms"] for r,b in pairs),
            min_challenge_changed_fraction_at_scorer=min(r["challenge_changed_fraction_at_scorer"] for r in rs),
            compressed_median_bytes=median(r["compression"]["total_bytes"] for r in rs) if rs[0]["compression"] else None,
            stage_median_ms={k:median(r["timings_ms"].get(k,0.) for r in rs) for k in sorted(keys)},
            answer_preserved=sum(r["answer_preserved"] for r in rs),honest_accepted=sum(r["honest_accept"] for r in rs),
            unmodified_accepted=sum(r["unmodified_accept"] for r in rs),
            wrong_challenge_accepted=sum(r["wrong_challenge_accept"] for r in rs),
            modified_score_accepted=sum(r["modified_score_accept"] for r in rs),
            max_score_change=max(r["max_score_change"] for r in rs)))
    return summaries


def persist(path, report):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    os.replace(tmp,path)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("fixture","affine","native"),default="fixture")
    p.add_argument("--release-dir",type=Path)
    p.add_argument("--prompts-jsonl",type=Path,help='Live input rows: {"id":"case-a","prompt":"..."}')
    p.add_argument("--tokens",type=int,nargs="+",default=[128,512,2048],help="Fixture lengths only")
    p.add_argument("--relative",type=float,nargs="+",default=[0.,.001,.02])
    p.add_argument("--repeats",type=int,default=2)
    p.add_argument("--max-prompts",type=int,default=4)
    p.add_argument("--max-tokens",type=int,default=2048)
    p.add_argument("--compression",action="store_true",help="Measure optional lossless DEFLATE frames outside raw-path timing")
    p.add_argument("--evidence",choices=("selected","trace"),default="selected")
    p.add_argument("--atol",type=float,default=1e-8)
    p.add_argument("--rtol",type=float,default=1e-6)
    p.add_argument("--seed",type=int,default=20261219)
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    need(1<=a.repeats<=100 and 1<=a.max_prompts<=64 and 1<=a.max_tokens<=MAX_TOKENS,"RUN_BOUND")
    need(0<=a.seed<2**64 and 0<a.atol<1 and 0<=a.rtol<1 and len(set(a.relative))==len(a.relative)
         and 0 in a.relative and all(math.isfinite(x) and 0<=x<=1 for x in a.relative),"RUN_PARAMETERS")
    need(len(a.relative)<=16,"AMPLITUDE_COUNT")
    path=a.output or REPORTS/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"REPORT_EXISTS")
    report=dict(schema=ROOT_SCHEMA,status="RUNNING",production_admitted=False,engine=a.engine,
                evidence=a.evidence,compression=a.compression,thread_env={k:os.getenv(k) for k in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS")},verification="FULL_REFERENCE_RECOMPUTATION_NOT_PROOF",
                wire_scope="IN_PROCESS_APPLICATION_FRAMES_NO_NETWORK_TLS_OR_AUTHENTICATION",
                source_sha256=file_sha(HERE),seed=a.seed,relative=a.relative,repeats=a.repeats,
                atol=a.atol,rtol=a.rtol,python=sys.version,numpy=np.__version__,platform=platform.platform(),rows=[])
    persist(path,report)
    print("NJLV01 REPORT",path,flush=True)
    try:
        need(a.engine=="fixture" or (a.release_dir and a.prompts_jsonl),"LIVE_REQUIRES_RELEASE_AND_PROMPTS")
        if a.engine=="fixture":
            engine, setup = timed(lambda: Fixture(a.seed))
            need(0<len(a.tokens)<=a.max_prompts and len(set(a.tokens))==len(a.tokens)
                 and all(0<n<=a.max_tokens for n in a.tokens),"FIXTURE_LENGTHS")
            rng=np.random.default_rng(a.seed)
            prompts=[(f"synthetic-{n}",rng.integers(0,512,size=n,dtype=np.uint32)) for n in a.tokens]
        else:
            factory=LiveAffine if a.engine=="affine" else LiveNative
            engine, setup=timed(lambda: factory(a.release_dir))
            objs=[json.loads(l) for l in a.prompts_jsonl.read_text(encoding="utf-8-sig").splitlines() if l.strip()]
            need(0<len(objs)<=a.max_prompts and len({o["id"] for o in objs})==len(objs),"PROMPT_BOUND_OR_DUPLICATE")
            prompts=[(o["id"],o["prompt"]) for o in objs]
            need(all(isinstance(i,str) and isinstance(q,str) and q.strip() for i,q in prompts),"PROMPT_SCHEMA")
            report["prompt_file_sha256"]=file_sha(a.prompts_jsonl)
        report.update(model=engine.identity,setup_ms=setup,unsupported_modes=[] if engine.projected else
                      [{"mode":"projected_fp16","reason":"Native transformer requires per-token embeddings, not affine features"}])
        modes=MODES if engine.projected else tuple(m for m in MODES if m!="projected_fp16")
        # Preflight and one untimed warmup per selected transport. Setup is reported separately.
        for ident,prompt in prompts:
            ids,_=engine.tokenize(prompt)
            need(0<len(ids)<=a.max_tokens,"PROMPT_TOKEN_BOUND:"+ident)
        warm_start=time.perf_counter_ns()
        for mode in modes:
            one_trial(engine,mode,prompts[0][1],bytes(32),.001,a.evidence=="trace",a.atol,a.rtol,a.compression)
        report["warmup_ms"]=(time.perf_counter_ns()-warm_start)/1e6
        for ident,prompt in prompts:
            digest=sha(prompt.encode() if isinstance(prompt,str) else prompt.tobytes())
            for relative in a.relative:
                for repeat in range(a.repeats):
                    seed=hashlib.sha256(str((a.seed,ident,repeat)).encode()).digest()
                    for mode in modes:
                        row=one_trial(engine,mode,prompt,seed,relative,a.evidence=="trace",a.atol,a.rtol,a.compression)
                        row.update(prompt_id=ident,prompt_sha256=digest,relative=relative,repeat=repeat,challenge_sha256=sha(seed))
                        report["rows"].append(row)
                    persist(path,report)
                print("NJLV01 PROGRESS",ident,"relative",relative,"rows",len(report["rows"]),flush=True)
        report["summary"]=summarize(report["rows"])
        report["status"]="MEASURED_RESEARCH_ONLY"
        if not all(row["honest_accept"] for row in report["rows"]):
            report["status"]="HONEST_REFERENCE_MISMATCH"
    except Exception as exc:
        report.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    persist(path,report)
    for row in report.get("summary",[]):
        print(f'{row["tokens"]:5} {row["relative"]:6g} {row["mode"]:16} wire={row["total_bytes"]:10g}B '
              f'ratio={row["wire_ratio_vs_token_control"]:8.2f}x service={row["service_ms"]:.3f}ms '
              f'verified={row["verified_ms"]:.3f}ms preserve={row["answer_preserved"]}/{row["trials"]} '
              f'wrongAccepted={row["wrong_challenge_accepted"]}/{row["trials"]}',flush=True)
    print("NJLV01", report["status"], "REPORT", path, report.get("error",""),flush=True)
    return 0 if report["status"]=="MEASURED_RESEARCH_ONLY" else 2


if __name__=="__main__":
    raise SystemExit(main())
