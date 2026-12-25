"""Worker dial calibration record: GLM advertisement from calibration rows.

One shared calibration run at a time (single-flight thread). The record
is persisted under runtime/ so the worker app observation, the offer
advertisement, and matching all read the same measured values. Fake
calibration is labeled fake and never presented as measured.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

_LOCK = threading.RLock()
_RUNNING = False
_PROGRESS = {"step": "", "done": 0, "total": 0, "started": 0.0}
_CANCEL = False
_REVISION = time.time_ns() // 1000
_LAST_PATH = None
_LAST_OUTCOME = None

class CalibrationCancelled(RuntimeError):
    pass

def _advance_revision():
    global _REVISION
    _REVISION = max(_REVISION + 1, time.time_ns() // 1000)


def cancel_calibration(expected_revision=None):
    global _CANCEL
    with _LOCK:
        if expected_revision is not None and expected_revision != _REVISION:
            return {"cancelled": False, "state": "STALE_OBSERVATION"}
        if not _RUNNING:
            return {"cancelled": False, "state": "NOT_RUNNING"}
        if _CANCEL:
            return {"cancelled": False, "state": "CANCELLING"}
        _CANCEL = True
        pass  # preserve last measured step/behavior during cancellation
        _advance_revision()
        return {"cancelled": True, "state": "CANCELLING"}

RECORD_PATH = Path("runtime/worker-calibration-record.json")
WINDOWS = (0, 2000, 8000, 16000)


def _glm(rows):
    def line(xs, ys):
        n = len(xs); sx = sum(xs); sy = sum(ys)
        sxx = sum(x * x for x in xs); sxy = sum(x * y for x, y in zip(xs, ys))
        den = n * sxx - sx * sx
        slope = (n * sxy - sx * sy) / den if den else 0.0
        return (sy - slope * sx) / n, slope
    ctx = [float(r["context_tokens"]) for r in rows]
    a0, a1 = line(ctx, [float(r.get("prefill_seconds", 0)) for r in rows])
    b0, b1 = line(ctx, [1.0 / float(r["measured_tps"]) for r in rows])
    return {"a0": a0, "a1": a1, "b0": b0, "b1": b1}


def _bucket(glm, context):
    rate = 1.0 / (glm["b0"] + glm["b1"] * context)
    promised = rate * 0.9
    bucket = int(promised) if promised < 10 else int(promised // 5 * 5)
    return rate, promised, bucket


def record_from_result(result: dict[str, Any], *, slug: str = "",
                       report: str = "") -> dict[str, Any]:
    rows = result.get("rows") or []
    if not rows:
        raise ValueError("calibration_rows_required")
    glm = _glm(rows)
    buckets = {}
    for ctx in WINDOWS:
        rate, promised, bucket = _bucket(glm, ctx)
        buckets[str(ctx)] = {"measured_tps": rate, "promised_tps": promised,
                             "advertised_bucket_tps": bucket,
                             "prefill_seconds": glm["a0"] + glm["a1"] * ctx}
    return {"schema": "main-computer.worker-calibration-record.v1",
            "model": str(result.get("model") or ""), "fake": bool(result.get("fake")),
            "slug": slug, "report": report, "timestamp": time.time(),
            "rows": rows, "glm": glm, "buckets": buckets,
            "reliability_start": 0.5, "price_to_catch": 50.0}


def save_record(record, path=RECORD_PATH):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Readers see the prior complete record or the next complete record.
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(record, stream, indent=2, sort_keys=True)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return record


def _raw_record(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def load_record(path=RECORD_PATH):
    # Only successful GLM evidence may become an advertisement.
    with _LOCK:
        data = _LAST_OUTCOME if _LAST_PATH == Path(path).resolve() and _LAST_OUTCOME is not None else _raw_record(path)
        return data if data and data.get("glm") else None


def calibration_snapshot(path=RECORD_PATH, **dial_options):
    """One lock-consistent observation; terminal outcomes are not GLM evidence."""
    with _LOCK:
        raw = _LAST_OUTCOME if _LAST_PATH == Path(path).resolve() and _LAST_OUTCOME is not None else _raw_record(path)
        error = str((raw or {}).get("error") or "")
        if _RUNNING:
            phase = "CANCELLING" if _CANCEL else "RUNNING"
        elif (raw or {}).get("cancelled"):
            phase = "CANCELED"
        elif error:
            phase = "FAILED"
        elif (raw or {}).get("glm"):
            phase = "COMPLETED"
        else:
            phase = "IDLE"
        dial = dial_shape(raw if raw and raw.get("glm") else None,
                          running=_RUNNING, error="" if _RUNNING else error, **dial_options)
        if phase in {"CANCELLING", "CANCELED", "FAILED"}:
            dial["calibrationState"] = phase
        last = _PROGRESS.get("step") or ""
        summary = dial["progressSummary"] if _RUNNING else {
            "IDLE": "Ready to calibrate",
            "COMPLETED": "Calibration completed" + (f" ({last})" if last else ""),
            "CANCELED": "Calibration canceled" + (f" ({last})" if last else ""),
            "FAILED": "Calibration failed: " + error + (f" ({last})" if last else "")
        }[phase]
        if not _RUNNING and last:
            dial["progressStep"] = (
                last if phase == "COMPLETED" else f"Last activity: {last}")
            dial["progressSummary"] = summary
            total = _PROGRESS.get("total") or 1
            dial["progressPercent"] = f"{int(100 * (_PROGRESS.get('done') or 0) / total)}%"
            started = _PROGRESS.get("started") or 0
            finished = _PROGRESS.get("finished") or time.time()
            dial["progressElapsed"] = (
                f"{max(0.0, finished - started):.0f}s elapsed" if started else "")
            behavior = _PROGRESS.get("behavior") or {}
            if behavior:
                dial["observedContext"] = str(behavior.get("contextTokens", ""))
                dial["observedTps"] = f"{float(behavior.get('measuredTps') or 0):.2f} tps"
                dial["observedPrefill"] = f"{float(behavior.get('prefillSeconds') or 0):.2f}s"
        return {"calibrationDial": dial, "calibrationLifecycle": {
            "phase": phase, "revision": _REVISION, "canStart": not _RUNNING,
            "canCancel": _RUNNING and not _CANCEL, "progressSummary": summary,
            "measurementRevision": _PROGRESS.get("measurementRevision") or 0
        }}


def dial_shape(record, *, discount_dial=0.75, base_price=50.0,
               reliability=0.5, running=False, error="",
               speed_promise_bucket=None) -> dict[str, str]:
    """All-text MCEL shape; unavailable is named, never assumed."""
    price_under = 100.0 * float(reliability)
    base = {"speedPromiseBucket": ("" if speed_promise_bucket in (None, "")
                                   else f"{float(speed_promise_bucket):g}"),
            "speedPromiseWarning": "",
            "discountDial": str(discount_dial), "basePrice": str(base_price),
            "reliabilityOverall": str(reliability),
            "priceUnder": f"{price_under:.0f}",
            "priceUnderWarning": (f"Based on reliability {float(reliability):.2f}, "
                                  f"price under {price_under:.0f} to catch a job"),
            "calibrationState": "RUNNING" if running else "UNAVAILABLE",
            "calibrationError": error, "model": "unavailable", "slug": "",
            "report": "", "source": "unavailable", "glmEquation": "unavailable",
            "promisedTps": "unavailable", "bucketShort": "unavailable",
            "bucketLong": "unavailable", "contextBuckets": "unavailable",
            "prefillLong": "unavailable", "decodeLong": "unavailable",
            "freshness": "unavailable", "progressStep": "", "progressPercent": "", "progressSummary": "",
            "progressElapsed": "", "observedContext": "", "observedTps": "",
            "observedPrefill": "",
            "calibrateNote": ("Calibrate loads one shared model, discards warmup, "
                              "cache off, windows 0-16k. Hub pays only if promise "
                              "kept; two-times predicted time terminates.")}
    if running:
        with _LOCK:
            prog = dict(_PROGRESS)
        total = prog["total"] or 1
        base["progressStep"] = prog["step"] or "starting"
        base["progressPercent"] = f"{int(100 * prog['done'] / total)}%"
        base["progressElapsed"] = f"{max(0.0, time.time() - prog['started']):.0f}s elapsed"
        base["progressSummary"] = (
            f"{base['progressStep']} {base['progressPercent']} "
            f"{base['progressElapsed']}")
        behavior = prog.get("behavior") or {}
        if behavior:
            base["observedContext"] = str(behavior.get("contextTokens", ""))
            base["observedTps"] = f"{float(behavior.get('measuredTps') or 0):.2f} tps"
            base["observedPrefill"] = f"{float(behavior.get('prefillSeconds') or 0):.2f}s"
    if speed_promise_bucket in (None, "") and record:
        base["speedPromiseBucket"] = str(
            record["buckets"]["0"]["advertised_bucket_tps"])
        base["speedPromiseWarning"] = (
            "calibrated bucket forced by calibration; frob to override, "
            "blank is not saveable uncalibrated")
    if speed_promise_bucket not in (None, "") and record:
        measured_bucket = record["buckets"]["0"]["advertised_bucket_tps"]
        if float(speed_promise_bucket) > measured_bucket:
            base["speedPromiseWarning"] = (
                f"WARNING promised bucket {float(speed_promise_bucket):g} exceeds "
                f"calibrated bucket {measured_bucket}; Hub pays only if promise "
                "kept, two-times predicted time terminates, reliability falls")
        else:
            base["speedPromiseWarning"] = (
                f"promised bucket {float(speed_promise_bucket):g} within "
                f"calibrated bucket {measured_bucket}")
    if not record:
        return base
    glm = record["glm"]; buckets = record.get("buckets") or {}
    age_h = max(0.0, (time.time() - float(record.get("timestamp") or 0)) / 3600)
    base.update({
        "calibrationState": "RUNNING" if running else "READY",
        "model": str(record.get("model") or "unavailable"),
        "slug": str(record.get("slug") or ""), "report": str(record.get("report") or ""),
        "source": "fake-calibration" if record.get("fake") else "measured-calibration",
        "glmEquation": (f"total(C,N)={glm['a0']:.3f}+{glm['a1']:.6f}C"
                        f"+{glm['b0']:.5f}N+{glm['b1']:.9f}CN"),
        "promisedTps": f"{buckets.get('0', {}).get('promised_tps', 0):.2f}",
        "bucketShort": str(buckets.get("0", {}).get("advertised_bucket_tps", "unavailable")),
        "bucketLong": str(buckets.get("16000", {}).get("advertised_bucket_tps", "unavailable")),
        "contextBuckets": " ".join(
            f"{int(ctx)//1000 if int(ctx) else 0}k ctx bucket "
            f"{buckets[ctx]['advertised_bucket_tps']}" for ctx in buckets),
        "prefillLong": f"{buckets.get('16000', {}).get('prefill_seconds', 0):.2f}s",
        "decodeLong": f"{buckets.get('16000', {}).get('measured_tps', 0):.2f} tps",
        "freshness": f"{age_h:.1f}h old" + (" stale" if age_h > 24 else "")})
    return base


def advertisement(record, speed_promise_bucket=None) -> dict[str, Any]:
    """Offer advertisement fields published with the worker profile."""
    if not record:
        return {}
    return {"calibration_glm": record["glm"],
            "advertised_buckets": {ctx: b["advertised_bucket_tps"]
                                   for ctx, b in (record.get("buckets") or {}).items()},
            "calibration_slug": record.get("slug") or "",
            "calibration_fake": bool(record.get("fake")),
            "calibration_model": record.get("model") or "",
            "speed_promise_bucket": (None if speed_promise_bucket in (None, "")
                                     else float(speed_promise_bucket)),
            "regime_buckets": record.get("regime_buckets") or {}, "runtimeOptimization": record.get("runtime_optimization"),
            "audit_bucket_tps": record.get("audit_bucket_tps")}


def start_calibration(runner: Callable[[], dict[str, Any]] | None = None,
                      path=RECORD_PATH, *, expected_revision=None) -> dict[str, Any]:
    """Single flight; cancellation wins if admitted before terminal publication."""
    global _RUNNING, _CANCEL
    with _LOCK:
        if expected_revision is not None and expected_revision != _REVISION:
            return {"started": False, "state": "STALE_OBSERVATION"}
        if _RUNNING:
            return {"started": False, "state": "CANCELLING" if _CANCEL else "RUNNING"}
        _RUNNING = True
        _CANCEL = False
        _advance_revision()
        _PROGRESS.update({"step": "starting", "done": 0, "total": 7,
                          "started": time.time(), "behavior": None,
                          "measurementRevision": 0, "finished": None})

    def failure(exc, cancelled=False):
        return {"schema": "main-computer.worker-calibration-record.v1",
                "error": str(exc), "cancelled": cancelled,
                "timestamp": time.time(), "glm": None}

    def finish(record):
        global _RUNNING, _CANCEL, _LAST_PATH, _LAST_OUTCOME
        with _LOCK:
            persisted = False
            try:
                if _CANCEL:
                    record = failure("calibration cancelled by worker", True)
                save_record(record, path)
                persisted = True
                if record.get("glm") and not _CANCEL:
                    _PROGRESS["done"] = _PROGRESS.get("total") or 7
                    _PROGRESS["step"] = "calibration completed"
            except Exception as exc:
                # A failed persist cannot be advertised as measured success.
                record = failure("calibration record persistence failed: " + str(exc))
                try:
                    save_record(record, path)
                    persisted = True
                except Exception:
                    pass
            finally:
                _LAST_PATH = Path(path).resolve()
                # Keep an in-memory failure only if even the error record
                # could not be persisted; normal readers use the durable file.
                _LAST_OUTCOME = None if persisted else record
                _PROGRESS["finished"] = time.time()
                _RUNNING = False
                _CANCEL = False
                _advance_revision()

    def work():
        try:
            if runner is None:
                from tools.worker_calibration import calibrate, report
                def _progress(step, done, total, behavior=None):
                    with _LOCK:
                        _PROGRESS.update({"step": step, "done": done, "total": total})
                        _PROGRESS["measurementRevision"] = (
                            _PROGRESS.get("measurementRevision") or 0) + 1
                        if _CANCEL and not behavior:
                            raise CalibrationCancelled("calibration cancelled by worker")
                        if behavior:
                            _PROGRESS["behavior"] = behavior
                rep = report(calibrate(progress=_progress))
                record = record_from_result(rep["result"], slug=rep["slug"], report=rep["report"])
            else:
                record = runner()
        except CalibrationCancelled as exc:
            record = failure(exc, True)
        except Exception as exc:
            record = failure(exc)
        finish(record)

    try:
        threading.Thread(target=work, daemon=True, name="worker-calibration").start()
    except Exception as exc:
        finish(failure(exc))
        return {"started": False, "state": "FAILED"}
    return {"started": True, "state": "RUNNING"}


def is_running() -> bool:
    with _LOCK:
        return _RUNNING
