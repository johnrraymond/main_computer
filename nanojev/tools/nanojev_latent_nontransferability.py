"""NJLV07: conditional completion integrity, independent of watermark visibility.

Defense-only audit. Worker returns the NJLV06 committed raw full-head logits.
Private signs are sampled only after evidence is opened; keys, reference and
sketches never leave requester. No forgery construction or adaptive search.
Requires a full independent reference; NOT a standalone watermark proof.
"""
from __future__ import annotations

import argparse
import itertools
import math
import secrets
import time
import uuid
from pathlib import Path

import numpy as np
from tools import nanojev_keyed_latent_bakeoff as K

L, F, P = K.L, K.F, K.P
ROOT = L.ROOT / "runtime/reports/nanojev-latent/NJLV07"
K_SHA = "ccc3aabe5034ea1dce3957cc390a70225ec27127ca6f5a693e5242f8b0ad76aa"
SCOPE = "CONDITIONAL_GREEDY_SOUNDNESS_RELATIVE_TO_INDEPENDENT_REFERENCE"
ASSUMPTIONS = [
    "Evidence fixed before each private challenge; no verifier feedback or challenge reuse.",
    "Independent unbiased signs; OS CSPRNG modeled as independent.",
    "Exact pinned full-head reference on the committed causal prefix.",
    "IEEE binary64 signed bucket sums with conservative rounding allowance.",
    "Claimed unique greedy token and canonical stopping rule verified on bound evidence.",
    "Bound is per fixed invalid transcript, not a posterior probability, secrecy bound or execution proof.",
]


def need(ok, why):
    if not ok:
        raise ValueError(why)


def claimed_margins(raw, ids):
    """Lower bound FP32 logit winner gap, or None if non-greedy/tied."""
    x = np.asarray(raw)
    ids = np.asarray(ids)
    need(x.dtype == np.float32 and x.ndim == 2 and x.shape[1] >= 2
         and len(x) == len(ids) and len(x) > 0 and np.isfinite(x).all()
         and ids.ndim == 1 and ids.dtype.kind in "iu"
         and np.all((ids >= 0) & (ids < x.shape[1])), "MARGIN_INPUT")
    if not np.array_equal(np.argmax(x, axis=1), ids):
        return None
    vals = np.partition(x, -2, axis=1)[:, -2:].astype(np.float64)
    gap = np.nextafter(vals[:, 1] - vals[:, 0], -np.inf)
    if np.any(gap <= 0):
        return None
    return gap


def independent_signs(n):
    # One independent OS-random bit per coordinate. No shared/derived seed.
    return np.where(np.frombuffer(secrets.token_bytes(n), dtype=np.uint8) & 1,
                    1., -1.)


def signed_sum(x, bucket_ids, signs, width):
    return np.stack([np.bincount(bucket_ids, weights=row.astype(np.float64)*signs,
                                 minlength=width) for row in x])


def rounding_allowance(raw, reference, width):
    """Conservative per-step bound under normal IEEE binary64 arithmetic.

    At most ceil(vocab/width) signed FP32 inputs per deterministic bucket.
    Their conversion and sign flips are exact in binary64. Each bucket sum
    and the subtraction of the two sums incur rounding. The loose factor
    below dominates sequential gamma bounds for the supported dimensions.
    """
    count = math.ceil(raw.shape[1] / width)
    eps = np.finfo(np.float64).eps
    need((count+2)*eps < .01, "ROUNDING_RANGE")
    size = np.maximum(np.max(np.abs(raw.astype(np.float64)), axis=1),
                      np.max(np.abs(reference.astype(np.float64)), axis=1))
    return np.nextafter(8*eps*(count+2)*count*size, np.inf)


def certificate(raw, reference, ids, width, checkpoints):
    """Independent signed residual checks; one bit bound per bank.

    Proof: a wrong unique greedy token requires some residual coordinate
    >= half the claimed positive gap in absolute value. Condition on all
    other signs in its bucket. At least one of the two equally likely signs
    on that coordinate makes the absolute bucket residual >= its magnitude.
    The acceptance threshold is one quarter of the claimed gap (including
    a rounding allowance). Thus each independent bank passes with probability
    at most 1/2 for a fixed wrong transcript. No Gaussian assumption.
    """
    raw = np.asarray(raw)
    reference = np.asarray(reference)
    need(reference.shape == raw.shape and reference.dtype == np.float32
         and np.isfinite(reference).all() and 1 <= width <= 4096
         and list(checkpoints) == sorted(set(checkpoints)) and checkpoints
         and 1 <= checkpoints[0] <= checkpoints[-1] <= 128, "CERT_INPUT")
    started = time.perf_counter_ns()
    gap = claimed_margins(raw, ids)
    vocab = raw.shape[1]
    if gap is None:
        return [{"banks": b, "accepted": False, "reason": "NONUNIQUE_OR_NONGREEDY",
                 "conditional_soundness_bits": None,
                 "projection_ms": (time.perf_counter_ns()-started)/1e6}
                for b in checkpoints]
    threshold = gap / 4
    allowance = rounding_allowance(raw, reference, width)
    bucket_ids = np.arange(vocab, dtype=np.int64) % width
    results = []
    maximum = 0.
    accepted = True
    for bank in range(1, checkpoints[-1]+1):
        signs = independent_signs(vocab)
        observed = signed_sum(raw, bucket_ids, signs, width) - signed_sum(
            reference, bucket_ids, signs, width)
        upper = np.nextafter(np.max(np.abs(observed), axis=1) + allowance, np.inf)
        maximum = max(maximum, float(np.max(upper/threshold)))
        accepted = bool(accepted and np.all(upper <= threshold))
        if bank in checkpoints:
            results.append({"banks": bank, "accepted": accepted,
                "reason": "PASS_CONDITIONAL" if accepted else "RESIDUAL_OR_NUMERIC_MARGIN",
                "conditional_soundness_bits": bank if accepted else None,
                "worst_residual_to_threshold": maximum,
                "min_claimed_gap": float(np.min(gap)),
                "max_rounding_allowance": float(np.max(allowance)),
                "projection_ms": (time.perf_counter_ns()-started)/1e6})
    return results


def evaluate(engine, row, rel, ratio, args, limits):
    c, e, ids, raw, marked, noise, timing = K.acquire(
        engine, row["prompt"], rel, ratio, args.max_new_tokens)
    # acquire opens and verifies commitment before any independent challenge.
    # The independently evaluated marked head is the correctness reference.
    # The baseline nuisance is used only in the NJLV06 watermark comparator.
    gap = claimed_margins(raw, ids)
    delta = float(np.max(np.abs(raw.astype(np.float64) - marked.astype(np.float64))))
    reference_greedy = bool(np.array_equal(np.argmax(marked, axis=1), ids))
    exact_margin = bool(gap is not None and np.all(
        np.max(np.abs(raw.astype(np.float64)-marked.astype(np.float64)), axis=1) < gap/2))
    clean_ids, _, _ = engine.run(c.private.clean, args.max_new_tokens)
    data = {"id": row["id"], "condition": K.condition(rel, ratio),
            "prompt_sha256": L.sha(row["prompt"].encode()),
            "steps": len(ids), "vocab": int(raw.shape[1]),
            "reference_greedy": reference_greedy,
            "preserved_completion": bool(np.array_equal(clean_ids, ids)),
            "full_reference_max_residual": delta,
            "full_reference_margin_certificate": exact_margin,
            "worker_ms": sum(e.timings.values()),
            "wire_bytes": len(c.private.request)+len(e.commit)+len(e.response),
            "requester_base_ms": sum(c.private.timings.values())+sum(timing.values()),
            "requester_reference_ms": timing["marked_reference_ms"],
            "requester_nuisance_reference_ms": timing["nuisance_reference_ms"],
            "private_keys_transmitted": 0, "widths": []}
    for width in args.widths:
        t = time.perf_counter_ns()
        g = F.Geometry(engine.vocab, width, secrets.token_bytes(32))
        base = g.project(noise)
        actual, expected = g.project(raw)-base, g.project(marked)-base
        water = F.score(actual, expected, limits["sketch"][str(width)])
        background = F.score(np.zeros_like(expected), expected, limits["sketch"][str(width)])
        comparison_ms = (time.perf_counter_ns()-t)/1e6
        checks = certificate(raw, marked, ids, width, args.banks)
        for check in checks:
            check["requester_total_ms"] = data["requester_base_ms"]+comparison_ms+check["projection_ms"]
            # A valid mathematical bound is conditional on the independent
            # reference and private post-commitment randomness, not the mark.
            check["joint_acceptance"] = bool(check["accepted"] and water["accepted"])
        data["widths"].append({"buckets_per_bank": width,
            "njlv06_watermark": water,
            "background_only_rejected": not background["accepted"],
            "watermark_only_soundness_bits": None,
            "certificate": checks,
            "watermark_comparison_ms": comparison_ms})
    if args.include_text and not isinstance(engine, L.Fixture):
        data["completion"] = engine.text(ids)
    return data


def summarize(rows):
    result = {}
    for row in rows:
        for w in row["widths"]:
            for b in w["certificate"]:
                k = f'{row["condition"]}/{w["buckets_per_bank"]}/{b["banks"]}'
                s = result.setdefault(k, {"holdouts": 0, "watermark_accepted": 0,
                    "background_rejected": 0, "reference_greedy": 0,
                    "joint_accepted": 0, "conditional_certificates": 0,
                    "completion_preserved": 0, "min_conditional_bits": None,
                    "requester_ms": [], "worker_ms": []})
                s["holdouts"] += 1
                s["watermark_accepted"] += int(w["njlv06_watermark"]["accepted"])
                s["background_rejected"] += int(w["background_only_rejected"])
                s["reference_greedy"] += int(row["reference_greedy"])
                s["joint_accepted"] += int(b["joint_acceptance"])
                s["completion_preserved"] += int(row["preserved_completion"])
                s["conditional_certificates"] += int(b["accepted"])
                if b["accepted"]:
                    bits = b["conditional_soundness_bits"]
                    s["min_conditional_bits"] = bits if s["min_conditional_bits"] is None else min(bits,s["min_conditional_bits"])
                s["requester_ms"].append(b["requester_total_ms"])
                s["worker_ms"].append(row["worker_ms"])
    for s in result.values():
        for key in ("requester_ms", "worker_ms"):
            s[key+"_median"] = float(np.median(s.pop(key)))
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine", choices=("native", "fixture"), default="native")
    p.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--calibration-jsonl", type=Path)
    p.add_argument("--prompts-jsonl", type=Path)
    p.add_argument("--max-calibration", type=int, default=2)
    p.add_argument("--max-prompts", type=int, default=2)
    p.add_argument("--max-new-tokens", type=int, default=12)
    p.add_argument("--relative", type=float, nargs="+", default=[.005])
    p.add_argument("--noise-ratios", type=float, nargs="+", default=[64.])
    p.add_argument("--widths", type=int, nargs="+", default=[256, 1024, 4096])
    p.add_argument("--banks", type=int, nargs="+", default=[16, 32, 64])
    p.add_argument("--margin", type=float, default=2.)
    p.add_argument("--floor", type=float, default=1e-7)
    p.add_argument("--seed", type=int, default=20261219)
    p.add_argument("--include-text", action="store_true")
    p.add_argument("--output", type=Path)
    a = p.parse_args(argv)
    need(2 <= a.max_calibration <= 16 and 1 <= a.max_prompts <= 16
         and 1 <= a.max_new_tokens <= L.MAX_NEW and 1 <= a.threads <= 64
         and 1 <= len(a.relative) <= 4 and all(0 < v <= .1 for v in a.relative)
         and 1 <= len(a.noise_ratios) <= 4 and all(0 <= v <= 256 for v in a.noise_ratios)
         and 1 <= len(a.widths) <= 8 and all(1 <= w <= 4096 for w in a.widths)
         and len(set(a.widths)) == len(a.widths)
         and a.banks == sorted(set(a.banks)) and 1 <= a.banks[0] <= a.banks[-1] <= 128
         and 1 <= a.margin <= 10 and 0 < a.floor <= 1e-3
         and not (a.engine == "fixture" and a.device != "cpu"), "BOUNDS")
    conditions = list(itertools.product(a.relative, a.noise_ratios))
    need(len({K.condition(*c) for c in conditions}) == len(conditions), "CONDITION_COLLISION")
    path = a.output or ROOT / f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}" / "report.json"
    need(not path.exists(), "REPORT_EXISTS")
    report = {"schema": "nanojev.njlv07.nontransferability.v1", "status": "RUNNING",
        "scope": SCOPE, "production_admitted": False, "security_qualified": False,
        "standalone_watermark_proof": False, "execution_proof": False,
        "independent_full_reference_required": True, "assumptions": ASSUMPTIONS,
        "source_sha256": L.file_sha(__file__), "njlv06_sha256": L.file_sha(K.__file__),
        "engine": a.engine, "device": a.device, "widths": a.widths, "banks": a.banks,
        "calibration": [], "rows": [], "summary": {}}
    L.save(path, report)
    print("NJLV07 REPORT", path, flush=True)
    try:
        need(report["njlv06_sha256"] == K_SHA
             and L.file_sha(P.__file__) == K.P_SHA and L.file_sha(F.__file__) == P.F_SHA
             and L.file_sha(K.A.__file__) == F.BASE_SHA and L.file_sha(L.__file__) == K.A.BASE_SHA,
             "BASE_SOURCE_DRIFT")
        cal = F.prompts(a.calibration_jsonl, F.CALIBRATION, a.max_calibration)
        hold = F.prompts(a.prompts_jsonl, F.HOLDOUT, a.max_prompts)
        if a.calibration_jsonl is None:
            cal = [dict(r, id="cal-"+r["id"]) for r in cal]
        if a.prompts_jsonl is None:
            hold = [dict(r, id="hold-"+r["id"]) for r in hold]
        hashes = lambda rows: {L.sha(r["prompt"].encode()) for r in rows}
        need(len(cal) == a.max_calibration and len(hold) == a.max_prompts
             and len(hashes(cal)) == len(cal) and len(hashes(hold)) == len(hold)
             and not hashes(cal)&hashes(hold), "HOLDOUT_OVERLAP_OR_COUNT")
        engine, ms = L.timed(lambda: L.Fixture(a.seed) if a.engine == "fixture" else L.Native(a.device,a.threads))
        report.update(model=engine.identity, setup_ms=ms)
        limits = K.calibrate(engine, cal, a, path, report)
        report.update(frozen_thresholds=limits, threshold_sha256=L.digest(limits))
        L.save(path, report)
        for rel, ratio in conditions:
            for row in hold:
                print("NJLV07 HOLDOUT", K.condition(rel, ratio), row["id"], flush=True)
                r = evaluate(engine, row, rel, ratio, a, limits[K.condition(rel,ratio)])
                report["rows"].append(r)
                report["summary"] = summarize(report["rows"])
                L.save(path, report)
                for width in r["widths"]:
                    last = width["certificate"][-1]
                    print("NJLV07 RESULT", r["condition"], r["id"],
                          "width", width["buckets_per_bank"], "banks", last["banks"],
                          "watermark", width["njlv06_watermark"]["accepted"],
                          "conditional_cert", last["accepted"], "bits", last["conditional_soundness_bits"],
                          "reference_greedy", r["reference_greedy"], flush=True)
        report["status"] = "MEASURED_RESEARCH_ONLY" if a.engine == "native" else "FIXTURE_ONLY"
    except Exception as exc:
        report.update(status="BLOCKED_OR_FAILED", error=f"{type(exc).__name__}: {exc}")
    L.save(path, report)
    print("NJLV07", report["status"], "REPORT", path, report.get("error", ""), flush=True)
    return 0 if report["status"] in ("FIXTURE_ONLY", "MEASURED_RESEARCH_ONLY") else 2


if __name__ == "__main__":
    raise SystemExit(main())
