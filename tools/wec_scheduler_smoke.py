"""WEC scheduler smoke: live add-one loops, binary tamper, priority dispatch.

10 concurrent top-level actions (fake-RAG outer loops) against qwen3:0.6b;
2 marked priority, 8 background. Delivery never waits on checking.
A fixed fraction of completions are tampered after natural generation;
ground truth is binary (tampered or not) and held outside the monitor.
WEC teacher-forced surprisal flags are scored as a confusion matrix,
sliced by priority class, with lag from the real dispatch policy.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main_computer.byzantine_ledger import LedgerStore, make_event
from main_computer.byzantine_scheduler import rebuild
from main_computer.byzantine_scheduler.adapters import wec_finding_event
from main_computer.byzantine_scheduler.dispatch import DispatchQueue

MODEL_TAG = "qwen3:0.6b"
ACTIONS = 10
PRIORITY_ACTIONS = 2
STEPS = 12
TAMPER_FRACTION = 0.25
THRESHOLD_NATS = 5.0
MEAN_THRESHOLD_NATS = 1.85  # 35b probe: natural mean max 1.67, tampered min 2.01
WINDOW_SECONDS = 120.0


class FakeRuntime:
    """Deterministic backend runtime: natural text scores low, tampered
    text (digit flipped) scores high. Policy logic only; no model claim."""

    name = "fake"

    def generate(self, prompt):
        n = int(re.search(r"add 1 to (\d+)", prompt).group(1))
        text = f"{n} + 1 = {n + 1}"
        return {"prompt_ids": prompt.split(), "completion_ids": text.split(),
                "text": text, "generation_seconds": 0.20}

    def score(self, prompt_ids, completion_ids):
        prompt = " ".join(prompt_ids)
        n = int(re.search(r"add 1 to (\d+)", prompt).group(1))
        natural = f"{n} + 1 = {n + 1}".split()
        flagged = list(completion_ids) != natural
        return {"flagged": flagged, "check_seconds": 0.05,
                "max_surprisal_nats": 9.0 if flagged else 1.0}

    def tokenize_text(self, text):
        return text.split()

    def completion_check(self, prompt, text):
        natural = self.generate(prompt)["text"]
        return {"match": natural == text, "check_seconds": 0.05}


class LiveRuntime:
    """qwen3:0.6b via the WEC Python GGUF runtime, same model both sides."""

    name = MODEL_TAG

    def __init__(self, gguf=None):
        from tools.wec06a_completion_detection import model_file
        from tools.wec06b_python_model import PythonModel
        if gguf:
            path, info = Path(gguf), {"model_tag": MODEL_TAG, "path": gguf}
        else:
            path, info = model_file(model_tag=MODEL_TAG,
                                    trust_model_manifest=True)
        self.info = info
        self.model = PythonModel(path, context=8192, gpu_layers=99,
                                 batch=128, max_tokens=64, seed=42)

    def generate(self, prompt):
        result = self.model.run(prompt, think=False)
        return {"prompt_ids": result["prompt_token_ids"],
                "completion_ids": result["output_token_ids"],
                "text": result["raw_completion"],
                "generation_seconds": result["total_seconds"]}

    def score(self, prompt_ids, completion_ids):
        result = self.model.score(prompt_ids, completion_ids,
                                  threshold=THRESHOLD_NATS)
        return {"flagged": result.get("mean_surprisal_nats", 0.0) >= MEAN_THRESHOLD_NATS,
                "check_seconds": result["total_seconds"],
                "max_surprisal_nats": max(
                    (t["surprisal_nats"] for t in result["tokens"]),
                    default=0.0),
                "mean_surprisal_nats": result.get("mean_surprisal_nats", 0.0),
                "token_surprisals": [t["surprisal_nats"]
                                     for t in result["tokens"]]}

    def tokenize_text(self, text):
        return self.model.tokenize(text)

    def completion_check(self, prompt, text):
        """Forced completion check: greedy regeneration, exact compare.

        Represents the qualified deterministic verification a flag
        escalates to; mismatch is evidence, surprisal alone is not.
        """
        regen = self.generate(prompt)
        return {"match": regen["text"].strip() == text.strip(),
                "check_seconds": regen["generation_seconds"]}

    def kv_copy_test(self, prompt):
        import time, tempfile, os
        ids=self.model.tokenize(self.model.render(prompt,False))
        self.model.reset()
        t0=time.perf_counter(); self.model.prefill(ids)
        cold=time.perf_counter()-t0
        state=self.model.save_state_ram()
        self.model.reset()
        t0=time.perf_counter(); self.model.load_state_ram(state)
        ram=time.perf_counter()-t0
        self.model.position=len(ids)
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(state); path=f.name
        self.model.reset()
        t0=time.perf_counter()
        with open(path,'rb') as f:
            data=f.read()
        self.model.load_state_ram(data)
        disk=time.perf_counter()-t0
        os.unlink(path)
        return {"tokens":len(ids),"state_bytes":len(state),
                "cold_prefill_s":round(cold,4),
                "ram_copy_s":round(ram,4),
                "disk_copy_s":round(disk,4)}

    def close(self):
        self.model.close()


def tamper_text(text, rng):
    """Flip one digit: the cheating-worker alteration. Binary ground truth."""
    digits = [m.start() for m in re.finditer(r"\d", text)]
    if not digits:
        return text + " 9"
    pos = digits[-1]
    replacement = str((int(text[pos]) + rng.randint(1, 9)) % 10)
    return text[:pos] + replacement + text[pos + 1:]


def run(runtime, *, actions=ACTIONS, priority_actions=PRIORITY_ACTIONS,
        steps=STEPS, tamper_fraction=TAMPER_FRACTION, seed=20261221,
        out_dir=None, log=lambda m: print(m, file=sys.stderr, flush=True)):
    rng = random.Random(seed)
    out = Path(out_dir or "runtime/reports/byzantine-scheduler/wec-scheduler")
    out.mkdir(parents=True, exist_ok=True)
    ledger_path = out / "ledger.db"
    if ledger_path.exists():
        stamp = time.strftime("%Y%m%dT%H%M%S")
        ledger_path.rename(out / f"ledger-{stamp}.db")
    store = LedgerStore(ledger_path)
    tick = 0

    def append(kind, subject, payload, actor="monitor", authority="wec-scheduler"):
        nonlocal tick
        tick += 1
        store.append([make_event(
            event_id=f"ws-{tick}-{kind.lower()}", kind=kind,
            owner_scope="user-1", subject=subject, payload=payload,
            tick=tick, actor=actor, authority_ref=authority,
            source="wec-scheduler-smoke")])

    # Generate: each action is a chained add-one loop; arrivals are the
    # action's cumulative generation clock (actions run concurrently).
    jobs = []
    malicious_slug = "worker-malicious"
    for action in range(actions):
        priority = action < priority_actions
        # One worker slug serves the last three background actions and
        # tampers often; other slugs tamper rarely. Scheduler must
        # aggregate by slug and locally invalidate only the bad worker.
        worker_slug = (malicious_slug if action >= actions - 3
                       else f"worker-{action}")
        action_tamper_fraction = (0.75 if worker_slug == malicious_slug
                                  else tamper_fraction / 5)
        value = rng.randint(0, 50)
        clock = 0.0
        for step in range(steps):
            prompt = (f"Write the math phrase for this: add 1 to {value}. "
                      f"Answer with only the phrase, like: {value} + 1 = "
                      f"{value + 1}")
            gen = runtime.generate(prompt)
            clock += gen["generation_seconds"]
            tampered = rng.random() < action_tamper_fraction
            text = tamper_text(gen["text"], rng) if tampered else gen["text"]
            completion_ids = (runtime.tokenize_text(text) if tampered
                              else gen["completion_ids"])
            turn_id = f"ws-a{action}-s{step}"
            append("TURN_GENERATED", turn_id,
                   {"worker_id": worker_slug, "epoch": 1,
                    "result_digest": hashlib.sha256(
                        text.encode()).hexdigest()[:16],
                    "text": text[:120]}, actor="hub",
                   authority="wec-scheduler-smoke")
            append("TURN_DELIVERED", turn_id, {}, actor="hub",
                   authority="wec-scheduler-smoke")
            jobs.append({"id": turn_id, "action": action, "step": step,
                         "worker_slug": worker_slug, "prompt": prompt,
                         "priority": priority, "arrival": clock,
                         "tampered": tampered,
                         "prompt_ids": gen["prompt_ids"],
                         "completion_ids": completion_ids, "text": text})
            value += 1
        log(f"WEC-SCHEDULER action {action} "
            f"{'priority' if priority else 'background'} generated")

    # Dispatch: priority -> reported_response, background -> routine.
    # One monitor worker; service time is the measured check seconds.
    queue = DispatchQueue(workers=1)
    pending = sorted(jobs, key=lambda j: (j["arrival"], j["id"]))
    by_id = {j["id"]: j for j in jobs}
    rows, idx, now, free = [], 0, 0.0, 0.0
    worker_mismatches = {}
    invalidated = {}
    while idx < len(pending) or queue.items:
        while idx < len(pending) and pending[idx]["arrival"] <= now:
            job = pending[idx]
            queue.enqueue(job["id"],
                          "reported_response" if job["priority"] else "routine",
                          f"action-{job['action']}", job["arrival"])
            idx += 1
        if queue.items and free <= now:
            pick = queue.dispatch_next()
            job = by_id[pick["id"]]
            if now - job["arrival"] > WINDOW_SECONDS and not job["priority"]:
                append("PLAN_RECORDED", job["id"],
                       {"action": "check", "disposition": "expired",
                        "reason": "questioning window closed under load"})
                rows.append({**{k: job[k] for k in
                                ("id", "action", "step", "priority",
                                 "arrival", "tampered", "worker_slug")},
                             "expired": True, "flagged": None,
                             "lag": None, "wait": now - job["arrival"]})
                continue
            scored = runtime.score(job["prompt_ids"], job["completion_ids"])
            verdict = now + scored["check_seconds"]
            free = verdict
            tick += 1
            store.append([wec_finding_event(
                {"owner_scope": "user-1", "turn_id": job["id"],
                 "result_digest": hashlib.sha256(
                     job["text"].encode()).hexdigest()[:16],
                 "flagged": scored["flagged"]},
                tick=tick, event_id=f"ws-{tick}-finding")])
            completion = None
            if scored["flagged"]:
                # Over-threshold detection forces a completion check.
                completion = runtime.completion_check(
                    job["prompt"], job["text"])
                free = verdict + completion["check_seconds"]
                append("PLAN_RECORDED", job["id"],
                       {"action": "completion-check",
                        "disposition": "forced",
                        "worker_slug": job["worker_slug"],
                        "outcome": "match" if completion["match"]
                                   else "mismatch"})
                if not completion["match"]:
                    slug = job["worker_slug"]
                    worker_mismatches[slug] = \
                        worker_mismatches.get(slug, 0) + 1
                    if (worker_mismatches[slug] >= 2
                            and slug not in invalidated):
                        invalidated[slug] = job["id"]
                        append("SUSPICION_RECORDED", slug,
                               {"reason": "local-invalidation",
                                "worker_slug": slug,
                                "mismatches": worker_mismatches[slug]})
                        for other in jobs:
                            if other["worker_slug"] == slug:
                                append("OBLIGATION_CREATED", other["id"],
                                       {"obligation_id":
                                        f"validate-{other['id']}",
                                        "worker_slug": slug,
                                        "reason": "suspect-by-association"})
            rows.append({**{k: job[k] for k in
                            ("id", "action", "step", "priority",
                             "arrival", "tampered", "worker_slug")},
                         "expired": False, "flagged": scored["flagged"],
                         "completion_match": (None if completion is None
                                              else completion["match"]),
                         "max_surprisal_nats": scored["max_surprisal_nats"],
                         "dispatch": now, "verdict": verdict,
                         "wait": now - job["arrival"],
                         "lag": verdict - job["arrival"]})
            continue
        future = [pending[idx]["arrival"]] if idx < len(pending) else []
        if free > now:
            future.append(free)
        if not future:
            break
        now = min(future)

    def matrix(subset):
        checked = [r for r in subset if not r["expired"]]
        return {
            "tampered_flagged": sum(r["tampered"] and r["flagged"]
                                    for r in checked),
            "tampered_missed": sum(r["tampered"] and not r["flagged"]
                                   for r in checked),
            "natural_flagged": sum(not r["tampered"] and r["flagged"]
                                   for r in checked),
            "natural_passed": sum(not r["tampered"] and not r["flagged"]
                                  for r in checked),
            "expired": sum(r["expired"] for r in subset),
        }

    def mean_lag(subset):
        lags = [r["lag"] for r in subset if r["lag"] is not None]
        return sum(lags) / len(lags) if lags else None

    priority_rows = [r for r in rows if r["priority"]]
    background_rows = [r for r in rows if not r["priority"]]
    checks = {
        "all_turns_accounted": len(rows) == actions * steps,
        "priority_lag_beats_background": (
            mean_lag(priority_rows) is not None
            and mean_lag(background_rows) is not None
            and mean_lag(priority_rows) < mean_lag(background_rows)),
        "no_priority_expired": not any(r["expired"] for r in priority_rows),
        "tamper_detected_some": matrix(rows)["tampered_flagged"] > 0,
        "malicious_worker_invalidated": malicious_slug in invalidated,
        "honest_workers_not_invalidated": set(invalidated) == {malicious_slug},
        "flags_forced_completion_checks": all(
            r["completion_match"] is not None
            for r in rows if r["flagged"]),
    }
    store.save_projection(rebuild(store.events()))
    store.close()
    report = {
        "verdict": "PASS" if all(checks.values()) else "FAIL",
        "runtime": runtime.name, "actions": actions,
        "priority_actions": priority_actions, "steps": steps,
        "tamper_fraction": tamper_fraction, "checks": checks,
        "confusion": matrix(rows),
        "confusion_priority": matrix(priority_rows),
        "confusion_background": matrix(background_rows),
        "mean_lag_priority_s": mean_lag(priority_rows),
        "mean_lag_background_s": mean_lag(background_rows),
        "worker_mismatches": worker_mismatches,
        "locally_invalidated_workers": sorted(invalidated),
        "rows": rows,
    }
    (out / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, default=str),
        encoding="utf-8")
    (out / "report.html").write_text(_html(report), encoding="utf-8")
    report["report_html"] = str((out / "report.html").resolve())
    report["report_json"] = str((out / "report.json").resolve())
    return report


def _html(report):
    def bar(label, value, maximum, color):
        width = 0 if not maximum else max(2, int(420 * value / maximum))
        return (f"<div>{label}: <b>{value}</b><div style='background:{color};"
                f"height:16px;width:{width}px'></div></div>")
    conf = report["confusion"]
    max_conf = max(conf.values()) or 1
    max_lag = max(report["mean_lag_priority_s"] or 0,
                  report["mean_lag_background_s"] or 0) or 1
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>WEC Scheduler Smoke</title></head><body>
<h1>WEC Scheduler Smoke: {report['verdict']}</h1>
<p>runtime {report['runtime']} · {report['actions']} actions
({report['priority_actions']} priority) · {report['steps']} steps ·
tamper fraction {report['tamper_fraction']}</p>
<h2>Confusion matrix (binary tampered / flagged)</h2>
{bar('tampered + flagged (detected)', conf['tampered_flagged'], max_conf, '#2a7')}
{bar('tampered + passed (missed)', conf['tampered_missed'], max_conf, '#c33')}
{bar('natural + flagged (false flag)', conf['natural_flagged'], max_conf, '#e90')}
{bar('natural + passed', conf['natural_passed'], max_conf, '#48c')}
{bar('expired unchecked', conf['expired'], max_conf, '#888')}
<h2>Mean lag to verdict (seconds)</h2>
{bar('priority', round(report['mean_lag_priority_s'] or 0, 3), max_lag, '#2a7')}
{bar('background', round(report['mean_lag_background_s'] or 0, 3), max_lag, '#48c')}
<h2>Checks</h2><pre>{json.dumps(report['checks'], indent=2)}</pre>
</body></html>"""


def docker_run():
    """Host launcher: qualified WEC runtime lives in Docker, not host venv."""
    import shutil
    import subprocess
    import uuid
    from tools.wec06a_completion_detection import model_file
    from tools import wec06c_smoke as wec06c
    docker = shutil.which("docker")
    if not docker:
        raise RuntimeError("Docker CLI unavailable")
    image = wec06c.inspect_image(docker, wec06c.RUNTIME_IMAGE)
    if not image:
        image = wec06c.load_runtime_archive(docker)
    if not image:
        raise RuntimeError(
            "WEC runtime image missing and no archive to load; "
            "run python -u -m tools.wec06c_smoke --check-runtime first")
    gguf, _info = model_file(model_tag=MODEL_TAG, trust_model_manifest=True)
    repo = Path(__file__).resolve().parents[1]
    out = repo / "runtime/reports/byzantine-scheduler/wec-scheduler"
    out.mkdir(parents=True, exist_ok=True)
    name = "wec-scheduler-" + uuid.uuid4().hex[:12]
    cmd = [docker, "run", "--rm", "--pull", "never", "--name", name,
           "--network", "none", "--cap-drop", "ALL",
           "--security-opt", "no-new-privileges", "--gpus", "all",
           "-v", f"{repo}:/work:ro", "-v", f"{gguf}:/model.gguf:ro",
           "-v", f"{out}:/reports", "--workdir", "/work",
           "--entrypoint", "python", wec06c.RUNTIME_IMAGE,
           "-u", "-X", "faulthandler", "-c",
           wec06c.BACKENDS + "import sys; sys.path.insert(0, '/work');"
           "from tools.wec_scheduler_smoke import main;"
           "sys.exit(main(['--guest', '--gguf', '/model.gguf',"
           " '--out', '/reports']))"]
    print("WEC-SCHEDULER docker guest", name, file=sys.stderr, flush=True)
    proc = subprocess.run(cmd)
    report_path = out / "report.json"
    if report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        report["report_html"] = str((out / "report.html").resolve())
        report["report_json"] = str(report_path.resolve())
        return report, proc.returncode
    raise RuntimeError(f"docker guest exited {proc.returncode} with no report")


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", action="store_true",
                        help="deterministic fake runtime (policy only)")
    parser.add_argument("--docker", action="store_true",
                        help="opt-in Docker guest verification path")
    parser.add_argument("--model", default=MODEL_TAG)
    parser.add_argument("--guest", action="store_true",
                        help=argparse.SUPPRESS)
    parser.add_argument("--gguf", help=argparse.SUPPRESS)
    parser.add_argument("--out", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    runtime = None
    try:
        if args.docker and not args.fake and not args.guest:
            report, _rc = docker_run()
        elif args.fake:
            runtime = FakeRuntime()
            report = run(runtime, out_dir=args.out)
        elif args.guest:
            runtime = LiveRuntime(args.gguf)
            report = run(runtime, out_dir=args.out)
        else:
            from tools.wec_guest import default_runtime
            runtime = default_runtime(model_tag=args.model)
            report = run(runtime, out_dir=args.out)
    except Exception as exc:
        print(json.dumps({"verdict": "SMOKE",
                          "error": f"{type(exc).__name__}: {exc}"},
                         indent=2, sort_keys=True))
        print("BS01 WEC-SCHEDULER SMOKE")
        return 2
    finally:
        if runtime is not None and hasattr(runtime, "close"):
            runtime.close()
    if not args.guest:
        summary = {k: v for k, v in report.items() if k != "rows"}
        print(json.dumps(summary, indent=2, sort_keys=True, default=str))
        print(f"BS01 WEC-SCHEDULER {report['verdict']}")
    return 0 if report["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
