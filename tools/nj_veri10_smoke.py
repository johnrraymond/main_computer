"""NJ_VERI10B: local greedy verification, direct native checkpoints, parallel replay.

No model network access, worker connections, or changes to model weights.
The full arithmetic-preserving batched graph is a separate unqualified gate.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
import uuid

CLOCK = time.perf_counter
MODEL_HASH = "daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5"
PROMPT = ("Write a detailed explanation of how a computer processes information, "
          "including memory, arithmetic, instructions, and storage. Write at least 600 words.")
MIB = 1024 * 1024


class ControlFailure(RuntimeError):
    pass


def control(condition, message):
    if not condition:
        raise ControlFailure(message)


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def exact(np, a, b):
    a, b = np.asarray(a), np.asarray(b)
    return (a.dtype == b.dtype == np.float32 and a.shape == b.shape
            and bool(np.array_equal(a.view(np.uint32), b.view(np.uint32))))


def metrics(np, actual, expected):
    a, b = np.asarray(actual), np.asarray(expected)
    need(a.shape == b.shape and a.dtype == b.dtype == np.float32,
         "logits shape/dtype mismatch")
    need(bool(np.isfinite(a).all() and np.isfinite(b).all()), "nonfinite logits")
    delta = a.astype(np.float64) - b.astype(np.float64)
    return dict(exact=exact(np, a, b),
                different_words=int(np.count_nonzero(a.view(np.uint32) != b.view(np.uint32))),
                elements=int(a.size),
                relative_error=float(np.linalg.norm(delta) /
                                     max(float(np.linalg.norm(b.astype(np.float64))), 1e-30)),
                max_absolute_error=float(np.abs(delta).max()))


def verdict(np, rows, claim):
    rows = np.asarray(rows)
    need(rows.ndim == 2 and rows.shape[0] == len(claim) + 1, "incomplete token coverage")
    need(bool(np.isfinite(rows).all()), "nonfinite verdict")
    bad = np.flatnonzero(rows[:-1].argmax(axis=1) != np.asarray(claim)).tolist()
    return dict(accepted=not bad, matches=len(claim)-len(bad), total=len(claim), mismatches=bad)


def alternative(np, row, current):
    masked = row.copy()
    masked[current] = -np.inf
    result = int(masked.argmax())
    need(result != current and bool(np.isfinite(masked[result])), "no alternate token")
    return result


def prefill(rt, prompt):
    rt.reset()
    return rt.prefill(prompt).copy()


def serial(rt, prompt, claim):
    t = CLOCK()
    rows = [prefill(rt, prompt)]
    for token in claim:
        rows.append(rt.decode([token])[-1].copy())
    return rt.np.stack(rows), CLOCK()-t


def generate(rt, prompt, count, packets):
    t = CLOCK()
    row = prefill(rt, prompt)
    prefill_s = CLOCK()-t
    rows, tokens, elapsed = [row], [], {}
    for i in range(count):
        token = int(row.argmax())
        need(not rt.api.llama_vocab_is_eog(rt.vocab, token), f"early EOS at {i}")
        tokens.append(token)
        row = rt.decode([token])[-1].copy()
        rows.append(row)
        if i+1 in packets:
            elapsed[i+1] = CLOCK()-t
    return tuple(tokens), rt.np.stack(rows), elapsed, prefill_s


class NativeCheckpoint:
    """Keep a ctypes buffer alive; no list conversion, no extra full-state copy."""
    def __init__(self, rt, limit):
        api = rt.api
        for name in ("llama_state_seq_get_size", "llama_state_seq_get_data",
                     "llama_state_seq_set_data", "llama_synchronize"):
            need(callable(getattr(api, name, None)), f"native API absent: {name}")
        api.llama_synchronize(rt.ctx)
        self.position = rt.position
        self.capacity = int(api.llama_state_seq_get_size(rt.ctx, 0))
        need(0 < self.capacity <= limit, f"checkpoint size outside budget: {self.capacity}")
        self.buffer = (C.c_ubyte * self.capacity)()
        written = int(api.llama_state_seq_get_data(rt.ctx, self.buffer, self.capacity, 0))
        need(0 < written <= self.capacity, f"invalid state write: {written}/{self.capacity}")
        self.size = written

    def restore(self, rt):
        rt.reset()
        read = int(rt.api.llama_state_seq_set_data(rt.ctx, self.buffer, self.size, 0))
        need(read == self.size, f"short state read: {read}/{self.size}")
        rt.position = self.position


class NativeHead:
    """Independent context borrowing the resident model; never owns its weights."""
    def __init__(self, rt):
        from tools.wec06b_python_model import PythonModel
        self.api, self.np = rt.api, rt.np
        self.context, self.n_vocab = rt.context, rt.n_vocab
        self.batch_size, self.position = 1, 0
        self.ctx = self.batch = None
        api = self.api
        factory = getattr(api, "llama_init_from_model", None)
        if not callable(factory):
            factory = getattr(api, "llama_new_context_with_model", None)
        params = getattr(rt.owner, "context_params", None)
        model = getattr(rt.owner, "model", None)
        if model is None:
            model = rt.owner._model.model
        need(callable(factory) and callable(getattr(api, "llama_free", None)),
             "binding does not expose context allocation/free")
        need(isinstance(params, api.llama_context_params),
             "binding does not expose the resident context parameter structure")
        try:
            self.ctx = factory(model, params)
            need(bool(self.ctx), "native head context allocation failed")
            self.memory = api.llama_get_memory(self.ctx)
            need(bool(self.memory), "native head memory unavailable")
            # Allocate with resident capacity and microbatch configuration; the
            # actual decode call still receives exactly one token at a time.
            self.batch = api.llama_batch_init(1, 0, 1)
            self._reset = PythonModel.reset.__get__(self)
            self._decode = PythonModel.decode.__get__(self)
        except BaseException:
            self.close()
            raise

    def reset(self):
        self._reset()

    def decode(self, tokens):
        return self._decode(tokens)

    def close(self):
        try:
            if self.batch is not None:
                self.api.llama_batch_free(self.batch)
                self.batch = None
        finally:
            if self.ctx:
                self.api.llama_free(self.ctx)
                self.ctx = None


def replay_chunk(head, checkpoint, claim):
    # One context is exclusively owned by a single future for this wave.
    began = CLOCK()
    checkpoint.restore(head)
    restored = CLOCK()
    rows = [head.decode([token])[-1].copy() for token in claim]
    end = CLOCK()
    return rows, dict(start=began, restored=restored, end=end,
                      restore_seconds=restored-began, decode_seconds=end-restored)


def parallel_verify(rt, heads, prompt, claim, chunk, budget, capture=NativeCheckpoint):
    """All positions verified: serial known-prefix preparation, concurrent exact replay.

    This deliberately does NOT claim batched graph preparation. Every preparation
    token is counted. Waves retain at most len(heads) checkpoints. No sequential
    reference tensors enter the candidate.
    """
    np = rt.np
    started = CLOCK()
    row = prefill(rt, prompt)
    rows = [row]
    prepare_seconds = CLOCK()-started
    capture_seconds = replay_seconds = peak = overlap = 0
    jobs = 0
    boundary_exact = True
    with ThreadPoolExecutor(max_workers=len(heads)) as pool:
        starts = list(range(0, len(claim), chunk))
        for wave in range(0, len(starts), len(heads)):
            tasks = []
            wave_bytes = 0
            for index, start in enumerate(starts[wave:wave+len(heads)]):
                sub = tuple(claim[start:start+chunk])
                t = CLOCK()
                cp = capture(rt, budget-wave_bytes)
                capture_seconds += CLOCK()-t
                wave_bytes += cp.capacity
                need(wave_bytes <= budget, "checkpoint wave exceeded budget")
                # Trusted local preparation, not worker or reference tensors.
                initial = row.copy()
                t = CLOCK()
                for token in sub:
                    row = rt.decode([token])[-1].copy()
                prepare_seconds += CLOCK()-t
                tasks.append((heads[index], cp, sub, initial))
            peak = max(peak, wave_bytes)
            t = CLOCK()
            futures = [pool.submit(replay_chunk, head, cp, sub)
                       for head, cp, sub, _ in tasks]
            wave_results = [f.result() for f in futures]
            replay_seconds += CLOCK()-t
            for (out, _), (_, _, _, initial) in zip(wave_results, tasks):
                boundary_exact &= exact(np, rows[-1], initial)
                rows.extend(out)
            # Measure overlapping host decode intervals, not GPU overlap.
            windows = [timing for _, timing in wave_results]
            for i, a in enumerate(windows):
                for b in windows[i+1:]:
                    overlap += max(0.0, min(a["end"], b["end"]) -
                                   max(a["restored"], b["restored"]))
            jobs += len(tasks)
            del futures, wave_results, tasks, cp
    boundary_exact &= exact(np, rows[-1], row)
    return np.stack(rows), dict(total_seconds=CLOCK()-started,
        prepare_seconds=prepare_seconds, capture_seconds=capture_seconds,
        replay_seconds=replay_seconds, peak_retained_checkpoint_bytes=peak,
        jobs=jobs, heads=len(heads), chunk=chunk,
        overlapping_host_decode_pair_seconds=overlap,
        prepared_boundary_agreement=bool(boundary_exact))


def checkpoint_controls(rt, head, prompt, tokens, budget):
    np = rt.np
    results = []
    for k in sorted(set((0, len(tokens)//4, len(tokens)//2, len(tokens)-1))):
        row = prefill(rt, prompt)
        for token in tokens[:k]:
            row = rt.decode([token])[-1]
        t = CLOCK()
        cp = NativeCheckpoint(rt, budget)
        capture_s = CLOCK()-t
        # Check both original and counterfactual continuation. Each restore
        # begins with empty memory; reference branch is freshly calculated.
        branches = []
        for token in (tokens[k], alternative(np, row, tokens[k])):
            row0 = prefill(rt, prompt)
            for prefix_token in tokens[:k]:
                row0 = rt.decode([prefix_token])[-1]
            expected = rt.decode([token])[-1].copy()
            t = CLOCK()
            cp.restore(head)
            restore_s = CLOCK()-t
            t = CLOCK()
            actual = head.decode([token])[-1]
            branches.append(dict(token=token, restore_seconds=restore_s,
                                 predict_seconds=CLOCK()-t,
                                 numerical=metrics(np, actual, expected)))
        results.append(dict(boundary=k, state_bytes=cp.size,
                            capture_seconds=capture_s, branches=branches))
        del cp
    return results



def native_rollback_controls(rt, prompt, tokens):
    """Test the exposed native memory rollback, not a guessed rs_replay ABI.

    Compare a full batched preparation rolled back to an interior prefix with
    both fresh batched-prefix and exact sequential-prefix references. Only
    fresh same-shape reference parity is insufficient for the greedy contract.
    """
    api, np = rt.api, rt.np
    remove = getattr(api, "llama_memory_seq_rm", None)
    pos_max = getattr(api, "llama_memory_seq_pos_max", None)
    params = getattr(rt.owner, "context_params", None)
    fields = [name for name, *_ in getattr(type(params), "_fields_", ())]
    result = dict(api_available=callable(remove), replay_fields=[
        name for name in fields if "replay" in name.lower()], boundaries=[])
    if not callable(remove):
        return dict(result, status="UNAVAILABLE")
    for k in sorted(set((len(tokens)//4, len(tokens)//2, len(tokens)-1))):
        if k <= 0:
            continue
        row = prefill(rt, prompt)
        for token in tokens[:k]:
            row = rt.decode([token])[-1]
        branch = alternative(np, row, tokens[k])
        sequential = rt.decode([branch])[-1].copy()
        prefill(rt, prompt)
        rt.decode(tokens[:k])
        batch_prefix = rt.decode([branch])[-1].copy()
        t = CLOCK()
        prefill(rt, prompt)
        rt.decode(tokens)
        prepare_s = CLOCK()-t
        api.llama_synchronize(rt.ctx)
        stop = len(prompt)+k
        t = CLOCK()
        try:
            removed = bool(remove(rt.memory, 0, stop, -1))
        except (TypeError, C.ArgumentError) as exc:
            result["boundaries"].append(dict(boundary=k, status="ABI_REJECTED",
                                             error=str(exc)))
            break
        rollback_s = CLOCK()-t
        entry = dict(boundary=k, accepted=removed, preparation_seconds=prepare_s,
                     rollback_seconds=rollback_s)
        if removed:
            observed = int(pos_max(rt.memory, 0)) if callable(pos_max) else None
            entry["observed_last_position"] = observed
            if observed is not None and observed != stop-1:
                entry["status"] = "POSITION_MISMATCH"
            else:
                rt.position = stop
                actual = rt.decode([branch])[-1].copy()
                entry.update(status="COMPARED", sequential=metrics(np, actual, sequential),
                             batched_prefix=metrics(np, actual, batch_prefix))
        else:
            entry["status"] = "REJECTED"
        result["boundaries"].append(entry)
    rt.reset()
    entries = result["boundaries"]
    result["status"] = ("EXACT" if entries and all(
        e.get("sequential", {}).get("exact", False) for e in entries)
        else "UNQUALIFIED")
    return result


def host_peak_bytes():
    if sys.platform == "win32":
        class Counters(C.Structure):
            _fields_ = [("cb", C.c_ulong), ("PageFaultCount", C.c_ulong)] + [
                (name, C.c_size_t) for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        handle = C.windll.kernel32.GetCurrentProcess
        handle.restype = C.c_void_p
        get = C.windll.psapi.GetProcessMemoryInfo
        get.argtypes = [C.c_void_p, C.POINTER(Counters), C.c_ulong]
        get.restype = C.c_int
        counters = Counters()
        counters.cb = C.sizeof(counters)
        return int(counters.PeakWorkingSetSize) if get(
            handle(), C.byref(counters), C.sizeof(counters)) else None
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value*1024)
    except (ImportError, OSError):
        return None


def atomic(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    tmp.replace(path)


def log(step, **values):
    print(f"NJ_VERI10B {time.strftime('%H:%M:%S')} {step} where=tools/nj_veri10_smoke.py "
          + json.dumps(values, allow_nan=False), file=sys.stderr, flush=True)


def run_live(args, report, save):
    from tools.wec06b_python_model import PythonModel
    model = args.gguf or (Path(os.getenv("OLLAMA_MODELS") or
        Path.home()/".ollama/models")/"blobs"/("sha256-"+MODEL_HASH))
    with model.open("rb") as f:
        need(f.read(4) == b"GGUF", "not GGUF")
        f.seek(0)
        digest = hashlib.sha256()
        for data in iter(lambda: f.read(8*MIB), b""):
            digest.update(data)
    need(digest.hexdigest() == MODEL_HASH, "model identity differs from NJ_VERI10 fixture")
    report["model"] = dict(path=str(model), sha256=digest.hexdigest())
    save()
    packets = tuple(n for n in (8, 16, 64, 128) if n <= args.tokens)
    budget = args.checkpoint_mib*MIB
    heads = []
    with PythonModel(model, context=512, gpu_layers=args.gpu_layers,
                     batch=128, ubatch=128, max_tokens=args.tokens,
                     seed=42, flash_attn=True) as rt:
        np = rt.np
        report.update(live=True, runtime=rt.runtime_info, architecture=rt.architecture,
                      load_seconds=rt.load_seconds)
        need(rt.architecture == "qwen4exp", "unexpected architecture")
        prompt = tuple(rt.tokenize(rt.render(PROMPT, False)))
        need(len(prompt)+args.tokens+1 <= 512, "context budget exceeded")
        # Explicit warm-up; cold generation is separately visible.
        tokens, reference, elapsed, prefill_s = generate(rt, prompt, args.tokens, packets)
        report.update(prompt_tokens=len(prompt), greedy_tokens=list(tokens),
                      first_generation_seconds=elapsed, first_prefill_seconds=prefill_s,
                      reference_shape=list(reference.shape))
        log("REFERENCE", tokens=len(tokens), seconds=elapsed[args.tokens])
        report["warm_generation"] = []
        for _ in range(args.repeats):
            warm_tokens, warm_rows, warm_times, warm_prefill = generate(rt, prompt, args.tokens, packets)
            control(warm_tokens == tokens and exact(np, warm_rows, reference),
                    "warm greedy generation mismatch")
            report["warm_generation"].append(dict(seconds=warm_times, prefill_seconds=warm_prefill))
        del warm_rows
        report["baseline"] = {}
        for n in packets:
            times = []
            for _ in range(args.repeats):
                rows, sec = serial(rt, prompt, tokens[:n])
                control(exact(np, rows, reference[:n+1]), "sequential oracle mismatch")
                times.append(sec)
            report["baseline"][str(n)] = dict(warm_seconds=times,
                warm_median_seconds=statistics.median(times))
        report["ordinary_batch"] = []
        for n in packets:
            t = CLOCK()
            first = prefill(rt, prompt)
            rows = np.stack([first, *rt.decode(tokens[:n], all_logits=True)])
            report["ordinary_batch"].append(dict(packet=n, seconds=CLOCK()-t,
                numerical=metrics(np, rows, reference[:n+1]),
                verdict=verdict(np, rows, tokens[:n])))
        log("BASELINES", results=report["ordinary_batch"])
        save()
        # Direct buffer control on the resident runtime before any extra context.
        row = prefill(rt, prompt)
        t = CLOCK()
        old = rt.save_state_ram()
        legacy_s = CLOCK()-t
        t = CLOCK()
        cp = NativeCheckpoint(rt, budget)
        direct_s = CLOCK()-t
        same = C.string_at(cp.buffer, cp.size) == old
        expected = rt.decode([tokens[0]])[-1].copy()
        cp.restore(rt)
        direct_exact = exact(np, rt.decode([tokens[0]])[-1], expected)
        report["direct_capture"] = dict(legacy_seconds=legacy_s, direct_seconds=direct_s,
            state_bytes=cp.size, serialized_bytes_equal=same, resumed_logits_exact=direct_exact)
        del old, cp
        control(direct_exact, "direct native checkpoint failed")
        log("DIRECT_CAPTURE", **report["direct_capture"])
        save()
        try:
            t = CLOCK()
            for _ in range(args.heads):
                heads.append(NativeHead(rt))
            report["head_allocation_seconds"] = CLOCK()-t
            report["checkpoint_branches"] = checkpoint_controls(rt, heads[0], prompt, tokens, budget)
            branches_ok = all(b["numerical"]["exact"] for c in report["checkpoint_branches"]
                              for b in c["branches"])
            control(branches_ok, "cross-context checkpoint branch mismatch")
            log("CHECKPOINT_BRANCHES", exact=branches_ok)
            save()
            report["single_head"] = []
            for _ in range(args.repeats):
                rows, timing = parallel_verify(rt, heads[:1], prompt, tokens, args.chunk, budget)
                result = dict(**timing, numerical=metrics(np, rows, reference),
                              verdict=verdict(np, rows, tokens))
                report["single_head"].append(result)
                log("SINGLE_HEAD", **result)
                save()
            report["parallel"] = []
            for n in packets:
                for repeat in range(args.repeats):
                    rows, timing = parallel_verify(rt, heads, prompt, tokens[:n], args.chunk, budget)
                    result = dict(packet=n, repeat=repeat, **timing,
                        numerical=metrics(np, rows, reference[:n+1]),
                        verdict=verdict(np, rows, tokens[:n]))
                    report["parallel"].append(result)
                    log("PARALLEL", **result)
                    save()
            # Each altered claim is independently replayed from that claim.
            # Compare every row to a separate oracle for the altered prefix.
            report["mutations"] = []
            for k in sorted(set((0, len(tokens)//2, len(tokens)-1))):
                claim = list(tokens)
                claim[k] = alternative(np, reference[k], claim[k])
                expected, _ = serial(rt, prompt, claim)
                rows, timing = parallel_verify(rt, heads, prompt, claim, args.chunk, budget)
                v = verdict(np, rows, claim)
                result = dict(position=k, **timing, numerical=metrics(np, rows, expected),
                              verdict=v, detected=k in v["mismatches"])
                report["mutations"].append(result)
                log("MUTATION", **result)
                save()
        finally:
            for head in reversed(heads):
                head.close()
        report["native_rollback"] = native_rollback_controls(rt, prompt, tokens)
        log("NATIVE_INTERMEDIATE_ROLLBACK", **report["native_rollback"])
        save()
        full = [r for r in report["parallel"] if r["packet"] == args.tokens]
        warm = statistics.median(r["seconds"][args.tokens] for r in report["warm_generation"])
        forced_warm = report["baseline"][str(args.tokens)]["warm_median_seconds"]
        single_median = statistics.median(r["total_seconds"] for r in report["single_head"])
        median = statistics.median(r["total_seconds"] for r in full)
        gates = dict(reference=True, direct_checkpoint=direct_exact, independent_branches=branches_ok,
            full_replay_exact=all(r["numerical"]["exact"] and r["prepared_boundary_agreement"]
                                  and r["verdict"]["accepted"] for r in
                                  report["parallel"]+report["single_head"]),
            mutations=all(r["detected"] and r["numerical"]["exact"] and
                          r["prepared_boundary_agreement"] for r in report["mutations"]),
            concurrent_host_decode=all(r["overlapping_host_decode_pair_seconds"] > 0 for r in full),
            warm_economics=median < warm,
            optimized_native_graph=False)
        report.update(gates=gates, warm_full_cost_ratio=median/warm,
                      forced_serial_cost_ratio=median/forced_warm,
                      head_speedup=single_median/median,
                      peak_host_process_bytes=host_peak_bytes(), gpu_peak_bytes=None,
                      full_graph_status="UNQUALIFIED: arithmetic-preserving batched preparation absent",
                      status="FAIL" if not all(gates[k] for k in gates if k not in
                          ("optimized_native_graph", "warm_economics", "concurrent_host_decode"))
                          else "BLOCKED")
        save()


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true", help="explicitly run resident local GGUF")
    p.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--gguf", type=Path)
    p.add_argument("--gpu-layers", type=int, default=1)
    p.add_argument("--tokens", type=int, choices=(8,16,64,128), default=128)
    p.add_argument("--heads", type=int, choices=(2,4), default=2)
    p.add_argument("--chunk", type=int, default=8)
    p.add_argument("--repeats", type=int, choices=(2,3), default=2)
    p.add_argument("--checkpoint-mib", type=int, default=256)
    p.add_argument("--timeout", type=int, default=1800)
    p.add_argument("--report-root", type=Path,
                   default=Path("runtime/reports/ring3-verification/NJ_VERI10B"))
    p.add_argument("--report", type=Path, help=argparse.SUPPRESS)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if not args.live:
        print("NJ_VERI10B BLOCKED: --live is required for real model inference")
        return 2
    if not (1 <= args.chunk <= args.tokens and 64 <= args.checkpoint_mib <= 1024
            and 1 <= args.timeout <= 7200 and 0 <= args.gpu_layers <= 99):
        parser().error("invalid resource limits")
    if not args.child:
        path = args.report_root / ("run-"+uuid.uuid4().hex[:12]) / "report.json"
        path.parent.mkdir(parents=True, exist_ok=False)
        cmd = [sys.executable, "-u", "-X", "faulthandler", "-m", "tools.nj_veri10_smoke",
               "--live", "--child", "--report", str(path), "--gpu-layers", str(args.gpu_layers),
               "--tokens", str(args.tokens), "--heads", str(args.heads), "--chunk", str(args.chunk),
               "--repeats", str(args.repeats), "--checkpoint-mib", str(args.checkpoint_mib)]
        if args.gguf:
            cmd += ["--gguf", str(args.gguf)]
        atomic(path, dict(schema="nj-veri10b-v1", status="RUNNING", live=False))
        try:
            proc = subprocess.run(cmd, timeout=args.timeout)
            if proc.returncode not in (0,1,2):
                report = json.loads(path.read_text(encoding="utf-8"))
                report.update(status="BLOCKED", error=f"native child exit {proc.returncode}")
                atomic(path, report)
                rc = 2
            else:
                report = json.loads(path.read_text(encoding="utf-8"))
                if report.get("status") not in ("BLOCKED", "FAIL"):
                    report.update(status="BLOCKED", error="child did not publish a terminal report")
                    atomic(path, report)
                    rc = 2
                else:
                    rc = 1 if report["status"] == "FAIL" else 2
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            report = json.loads(path.read_text(encoding="utf-8"))
            report.update(status="BLOCKED", error=type(exc).__name__)
            atomic(path, report)
            rc = 2
        print("NJ_VERI10B REPORT", path, flush=True)
        return rc
    need(args.report is not None, "child report path missing")
    report = dict(schema="nj-veri10b-v1", status="RUNNING", live=False,
                  settings={k:v for k,v in vars(args).items() if k in
                            ("gpu_layers","tokens","heads","chunk","repeats","checkpoint_mib")})
    def save():
        atomic(args.report, report)
    save()
    try:
        run_live(args, report, save)
    except ControlFailure as exc:
        report.update(status="FAIL", error=f"{type(exc).__name__}: {exc}")
        save()
    except Exception as exc:
        report.update(status="BLOCKED", error=f"{type(exc).__name__}: {exc}")
        save()
    print(json.dumps({"status":report["status"], "gates":report.get("gates"),
                      "error":report.get("error"), "report":str(args.report)}), flush=True)
    return 1 if report["status"] == "FAIL" else 2


if __name__ == "__main__":
    raise SystemExit(main())
