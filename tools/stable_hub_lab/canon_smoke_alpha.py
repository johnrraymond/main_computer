"""Canon smoke test, alpha. Total computational domination, in phases.

Map first, inventory known source roots, import the cast, then probe
script conversion, shadow metering, audit deviation, local load,
temperature, price rollup, Taguchi sensitivity, and consumability:
whether Muse intelligence is exposed in a form the Main Computer can
actually use. Nothing is asserted in advance; the experiment reads
the smoke.

Run: python -m tools.stable_hub_lab.canon_smoke_alpha [--root .] [--probe]
--probe is deterministic assumed-answer only. Real AI runs only under
--live-ai, explicitly asked for.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

AI_CALL = re.compile(r"(chat/completions|ollama|openai|anthropic|LLMProvider|\.chat\()")
PROMPT_SITE = re.compile(r"(system_prompt|to_prompt|PROMPT\s*=|prompt\s*=)")
PROVIDER_SEAM = re.compile(r"(LLMProvider|providers\.)")


def phase0_inventory(root: Path) -> dict:
    ai_files, prompt_files, bypass = [], [], []
    # The Main Computer is massive: prune venvs, VCS, caches, runtime
    # state, and node_modules before scanning, or inventory drowns.
    skip = {".venv", "venv", ".git", "__pycache__", "node_modules",
            "runtime", ".main_computer", "tests", "artifacts",
            "checkpoints", "models", "outputs", "reports", "dist",
            "build", ".pytest_cache", "htmlcov", "patching"}  # tools/patching: patch-run bundles/reports
    # Only known source roots; never walk the whole 150 GB tree.
    # Say where we are per root, with a deadline so inventory can
    # report partial smoke instead of hanging.
    import os as _os, time as _t
    paths = []
    deadline = _t.time() + 20
    for source_root in ["main_computer", "tools", "mcel_apps"]:
        base = root / source_root
        if not base.exists():
            continue
        print(f"canon-smoke phase0.inventory scanning where={base}",
              file=__import__("sys").stderr, flush=True)
        for dirpath, dirnames, filenames in _os.walk(base):
            if _t.time() > deadline:
                print("canon-smoke phase0.inventory SMOKE deadline "
                      f"where={dirpath}", file=__import__("sys").stderr,
                      flush=True)
                break
            dirnames[:] = [d for d in dirnames if d not in skip
                           and not d.startswith(".")]
            paths.extend(Path(dirpath) / f for f in filenames
                         if f.endswith(".py"))
    for path in sorted(paths):
        try:
            if path.stat().st_size > 2_000_000:
                continue  # artifact, not source; massive and numerous
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = str(path.relative_to(root))
        if AI_CALL.search(text):
            ai_files.append(rel)
            if not PROVIDER_SEAM.search(text):
                bypass.append(rel)
        if PROMPT_SITE.search(text):
            prompt_files.append(rel)
    return {"ai_files": ai_files, "prompt_files": prompt_files,
            "provider_bypass_candidates": bypass,
            "counts": {"ai_files": len(ai_files), "prompt_files": len(prompt_files),
                       "bypass_candidates": len(bypass)}}


def price_rollup(meter: dict, load: dict, temperature: dict) -> dict:
    """Rollup of important data: the default price the math implies.

    From the shadow meter: one script conversion costs
    cost_credits for standard_units, so credits per standard unit
    is the natural default price. Per-token defaults derive from
    coefficients. Canon API reference price (dev.meta.ai Muse
    Wonder: $4/M input, $20/M output) anchors credits to dollars
    at the decode coefficient. All coefficients uncalibrated;
    rollup says so."""
    units = meter.get("standard_units") or 0
    cost = meter.get("cost_credits") or 0
    per_unit = round(cost / units, 6) if units else None
    return {
        "status": "rollup",
        "default_price_credits_per_standard_unit": per_unit,
        "default_price_credits_per_decode_token": COEFFICIENTS["decode_token"],
        "default_price_credits_per_prefill_token": COEFFICIENTS["prefill_token"],
        "script_cost_credits": cost,
        "script_standard_units": units,
        "scripts_per_second_local": load.get("scripts_per_second"),
        "temperature_units_per_second": temperature.get("units_per_second"),
        "canon_reference_usd_per_million_input": VARIABLES["canon_usd_per_million_input"],
        "canon_reference_usd_per_million_output": VARIABLES["canon_usd_per_million_output"],
        "implied_usd_per_credit_at_decode": round(
            VARIABLES["canon_usd_per_million_output"] / 1_000_000 / COEFFICIENTS["decode_token"], 6),
        "variables": {**VARIABLES, "coefficients": dict(COEFFICIENTS)},
        "calibration": "UNCALIBRATED coefficients; shadow price only, "
                       "do not set production default until measured",
    }


def computer_map(root: Path) -> dict:
    """Small map of the computer first. Defensive programming.

    Shallow, bounded look at the tree before touching it: top-level
    entries only, each classified source / artifact / unknown, child
    count capped. Nothing recursive, nothing that can hang. Every
    later phase works from this map, not from assumptions.
    """
    import os as _os, sys as _sys
    source = {"main_computer", "tools", "mcel_apps", "pretty_docs",
              "contracts", "deploy", "docker", "scripts", "tests"}
    artifact = {".venv", "venv", ".git", "node_modules", "runtime",
                ".main_computer", "artifacts", "checkpoints", "models",
                "outputs", "reports", "dist", "build", "__pycache__"}
    entries = {}
    try:
        with _os.scandir(root) as it:
            for entry in it:
                kind = ("source" if entry.name in source else
                        "artifact" if entry.name in artifact or entry.name.startswith(".")
                        else "unknown")
                children = None
                if entry.is_dir(follow_symlinks=False):
                    try:
                        with _os.scandir(entry.path) as sub:
                            children = sum(1 for _ in zip(range(1000), sub))
                    except OSError:
                        children = -1
                entries[entry.name] = {"kind": kind, "children_capped": children}
                print(f"canon-smoke map where={entry.name} kind={kind} "
                      f"children~{children}", file=_sys.stderr, flush=True)
    except OSError as exc:
        return {"status": "SMOKE", "detail": str(exc), "entries": entries}
    return {"status": "mapped", "root": str(root.resolve()),
            "entries": entries,
            "source_roots": [n for n, e in entries.items() if e["kind"] == "source"],
            "unknown": [n for n, e in entries.items() if e["kind"] == "unknown"]}


def deterministic_canon_answer(script: str) -> dict:
    """Assumed API answer, deterministic. A smoke test never runs
    the AI without a flag asking for it (--live-ai). Instead it runs
    this: the shape the API should answer in, derived from the
    script hash, so every downstream phase (meter, deviation,
    utilization) is exercised reproducibly with no spend, no hang,
    no model load."""
    import hashlib
    digest = hashlib.sha256(script.encode()).hexdigest()
    return {"status": "DETERMINISTIC", "provider": "muse-canon-assumed",
            "model": "assumed", "canon": True, "live_ai": False,
            "content": ("Main Computer Utilization: tokens sold, compute "
                        "bought back, machines kept hot, scripts converted "
                        f"measurably. script_hash={digest[:16]}"),
            "usage": {"prompt_tokens": max(1, len(script)//4),
                      "completion_tokens": 32}}


def phase1_canon_probe(live_ai: bool = False) -> dict:
    from main_computer.models import ChatMessage
    from main_computer.providers.muse_canon import CanonError, MuseCanonProvider
    if not live_ai:
        return deterministic_canon_answer("keep the machines running hot")
    provider = MuseCanonProvider()  # deterministic key
    try:
        response = provider.chat([ChatMessage(role="user",
            content="keep the machines running hot")])
    except CanonError as exc:
        return {"status": "SMOKE", "failure_kind": exc.kind, "detail": exc.detail}
    return {"status": "CONVERTED", "provider": response.provider,
            "model": response.model, "content_chars": len(response.content),
            "usage": response.metadata.get("usage", {})}



import sys as _sys
import time as _time

def log_step(step: str, status: str, detail: str = "", where: str = "") -> None:
    """Emit an important logging step to stderr; stdout stays pure JSON.

    Same discipline as run_lab.report(phase): progress on stderr,
    machine-readable result on stdout. A smoke test that only speaks
    at the end cannot show where it hung, slowed, or started smoking.
    """
    stamp = _time.strftime("%H:%M:%S")
    line = f"[{stamp}] canon-smoke {step} {status}"
    if where:
        line += f" where={where}"
    if detail:
        line += f" {detail}"
    print(line, file=_sys.stderr, flush=True)

def run_step(step: str, fn, where: str = ""):
    log_step(step, "start", where=where)
    started = _time.time()
    try:
        result = fn()
    except Exception as exc:
        # A phase failure is smoke to report, not a crash that eats
        # the whole report. 308s of model load must not be wasted.
        log_step(step, "SMOKE", f"{type(exc).__name__}: {exc} "
                 f"elapsed={_time.time()-started:.2f}s", where=where)
        return {"status": "SMOKE", "failure_kind": type(exc).__name__,
                "detail": str(exc), "where": where}
    status = result.get("status", "done") if isinstance(result, dict) else "done"
    log_step(step, status, f"elapsed={_time.time()-started:.2f}s", where=where)
    return result


# Taguchi L9 orthogonal array: 4 factors, 3 levels (low/med/high),
# 9 runs instead of 81. Probe the space, find what moves price.
TAGUCHI_L9 = [
    (0,0,0,0),(0,1,1,1),(0,2,2,2),
    (1,0,1,2),(1,1,2,0),(1,2,0,1),
    (2,0,2,1),(2,1,0,2),(2,2,1,0),
]
TAGUCHI_FACTORS = ["decode_token", "prefill_token", "gpu_second", "energy_wh"]
TAGUCHI_LEVELS = {"low": 0.5, "med": 1.0, "high": 2.0}

def taguchi_probe(form: dict) -> dict:
    """Low/med/high Taguchi square over coefficient space when
    --probe is called. Each run: scale factors, shadow-meter the
    script, record default price. Main effects = mean price at
    each level per factor; range ranks what matters."""
    base = dict(COEFFICIENTS)
    level_names = ["low", "med", "high"]
    runs = []
    try:
        for i, combo in enumerate(TAGUCHI_L9):
            for factor, level in zip(TAGUCHI_FACTORS, combo):
                COEFFICIENTS[factor] = base[factor] * TAGUCHI_LEVELS[level_names[level]]
            meter = shadow_meter(form, decode_tokens=int(VARIABLES["decode_tokens"]), audited=True)
            price = (round(meter["cost_credits"] / meter["standard_units"], 6)
                     if meter["standard_units"] else None)
            runs.append({"run": i + 1,
                         "levels": {f: level_names[l] for f, l in zip(TAGUCHI_FACTORS, combo)},
                         "cost_credits": meter["cost_credits"],
                         "default_price_credits_per_standard_unit": price})
            log_step("phase8.taguchi", f"run{i+1}",
                     str(runs[-1]["levels"]) + f" price={price}",
                     where="tools/stable_hub_lab/canon_smoke_alpha.py L9")
    finally:
        COEFFICIENTS.update(base)
    effects = {}
    for factor in TAGUCHI_FACTORS:
        means = {}
        for level in level_names:
            vals = [r["default_price_credits_per_standard_unit"] for r in runs
                    if r["levels"][factor] == level]
            means[level] = round(sum(vals) / len(vals), 6)
        effects[factor] = {**means, "range": round(means["high"] - means["low"], 6)}
    ranked = sorted(effects, key=lambda f: -effects[f]["range"])
    return {"status": "taguchi-l9", "factors": TAGUCHI_FACTORS,
            "levels": TAGUCHI_LEVELS, "runs": runs,
            "main_effects": effects, "ranked_by_effect": ranked,
            "note": "9 runs probe 81-point space; main effects only, "
                    "interactions confounded by design"}

VARIABLES = {"decode_tokens": 32, "scripts": 2000, "window_s": 60.0,
             "canon_usd_per_million_input": 4.0,
             "canon_usd_per_million_output": 20.0,
             "consumability_tolerance": 0.5,
             "hub_timeout_s": 120.0,
             "rag_timeout_s": 3600.0,
             "script": "keep the machines running hot"}

def apply_variables(pairs) -> dict:
    """User sets variables on the command line: --set name=value.
    Coefficient names override COEFFICIENTS; known VARIABLES override
    defaults; unknown names are SMOKE, never silently ignored."""
    applied = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise SystemExit(f"--set needs NAME=VALUE, got {pair!r}")
        name, raw = pair.split("=", 1)
        if name in COEFFICIENTS:
            COEFFICIENTS[name] = float(raw)
        elif name in VARIABLES:
            VARIABLES[name] = raw if name == "script" else float(raw)
        else:
            raise SystemExit(f"unknown variable {name!r}; known: "
                             f"{sorted(COEFFICIENTS) + sorted(VARIABLES)}")
        applied[name] = raw
    return applied


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--probe", action="store_true",
                        help="run deterministic assumed-answer probe (no AI)")
    parser.add_argument("--live-ai", action="store_true",
                        help="explicitly ask to run the real AI (spends credits / loads model)")
    parser.add_argument("--hub", action="store_true",
                        help="with --probe, run disposable local Hub/FDB "
                             "end-to-end monitoring (Docker required; "
                             "never production/testnet/mainnet; "
                             "deterministic lab workers, no live AI)")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                        help="set a variable: coefficient names "
                             "(prefill_token, decode_token, kv_kib, gpu_second, "
                             "energy_wh, audit_replay), decode_tokens, scripts, "
                             "window_s, canon_usd_per_million_output, "
                             "canon_usd_per_million_input, "
                             "consumability_tolerance, hub_timeout_s, rag_timeout_s, script")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    variables = apply_variables(args.set)
    log_step("canon-smoke", "variables", str(variables),
             where="command line --set")
    log_step("canon-smoke", "begin", f"probe={args.probe}", where=str(Path(args.root).resolve()))
    form = run_step("phase2.script_form", lambda: script_form("You are the canon.", "", VARIABLES["script"]))
    meter = run_step("phase3.shadow_meter", lambda: shadow_meter(form, decode_tokens=int(VARIABLES["decode_tokens"]), audited=True))
    load = run_step("phase5.load_probe", lambda: load_probe(int(VARIABLES["scripts"])))
    report = {"phase_minus1_context": run_step("phase-1.context_assembly", lambda: context_assembly(Path(args.root)), where="pretty_docs/compute-entropy-device.md + workspace feeds"),
              "phase0_computer_map": run_step("phase0.computer_map", lambda: computer_map(Path(args.root)), where=str(Path(args.root).resolve())),
              "phase0_hub_lab": run_step("phase0.hub_lab_imports", hub_lab_imports, where="tools/stable_hub_lab/"),
              "phase0_inventory": run_step("phase0.inventory", lambda: phase0_inventory(Path(args.root)), where=f"{Path(args.root).resolve()} (pruned)"),
              "phase1_ollama": run_step("phase1.ollama_import", ollama_import, where="main_computer/providers/ollama.py"),
              "phase1_nanojev": run_step("phase1.nanojev_import", nanojev_import, where="main_computer/providers/nanojev*.py"),
              "phase1_smoke_agents": run_step("phase1.smoke_agents_import", smoke_agent_import, where="main_computer/agent_shape_smoke.py + tools/*agent*smoke.py"),
              "phase1_agent_monitor": run_step("phase1.agent_monitor_import", agent_monitor_import, where="tools/byzantine_agent_monitor.py"),
              "phase1_agent_monitor_exercise": run_step(
                  "phase1.agent_monitor_exercise", agent_monitor_exercise,
                  where="tools/byzantine_agent_monitor.py") if args.probe
              else {"status": "SKIPPED", "detail": "pass --probe to fire"},
              "phase1_canon_probe": run_step("phase1.canon_probe", lambda: phase1_canon_probe(args.live_ai), where="main_computer/providers/muse_canon.py -> canon/ollama") if args.probe
              else {"status": "SKIPPED", "detail": "pass --probe to fire"},
              "phase1_utilization": run_step("phase1.utilization_synthesis", lambda: utilization_synthesis(args.live_ai), where="main_computer/providers/muse_canon.py -> document section") if args.probe else {"status": "SKIPPED", "detail": "pass --probe to fire"},
              "phase2_script_form": {k: v for k, v in form.items() if k != "script"},
              "phase3_shadow_meter": meter,
              "phase4_audit_deviation": phase4_audit_deviation(),
              "phase5_load_probe": load,
              "phase6_temperature": temperature(load["standard_units"], float(VARIABLES["window_s"])),
              "phase7_price_rollup": run_step(
                  "phase7.price_rollup",
                  lambda: price_rollup(meter, load, temperature(load["standard_units"], float(VARIABLES["window_s"]))),
                  where="tools/stable_hub_lab/canon_smoke_alpha.py coefficients"),
              "phase8_taguchi": run_step("phase8.taguchi", lambda: taguchi_probe(form),
                  where="tools/stable_hub_lab/canon_smoke_alpha.py L9") if args.probe
              else {"status": "SKIPPED", "detail": "pass --probe to fire"},
              "phase9_consumability": run_step(
                  "phase9.consumability",
                  lambda: consumability_probe(args.live_ai),
                  where="main_computer/providers/muse_canon.py -> consumability tasks") if args.probe
              else {"status": "SKIPPED", "detail": "pass --probe to fire"},
              "phase10_hub_monitoring": run_step(
                  "phase10.hub_monitoring",
                  lambda: hub_monitoring_probe(
                      float(VARIABLES["hub_timeout_s"])),
                  where="tools/stable_hub_ring0_smoke.py disposable Hub/FDB + "
                        "tools/stable_hub_lab/rag_live.py Economy + "
                        "tools/byzantine_agent_monitor.py") if args.probe and args.hub
              else {"status": "SKIPPED",
                    "detail": "pass --probe --hub for disposable local "
                              "Hub end-to-end monitoring"}}
    log_step("canon-smoke", "complete", f"sections={len(report)}")
    print(json.dumps(report, indent=2, sort_keys=True))




# --- Phases 2-6: script form, shadow metering, audit, load, temperature ---
import hashlib
import math
import time
from collections import Counter

COEFFICIENTS = {"prefill_token": 0.002, "decode_token": 0.010, "kv_kib": 0.0005,
                "gpu_second": 0.050, "energy_wh": 0.020, "audit_replay": 0.010}


def script_form(system: str, context: str, user: str) -> dict:
    """Phase 2: rewrite a prompt into one measurable script."""
    script = "\n".join(part for part in (system, context, user) if part)
    counts = Counter(script)
    entropy = (-sum((c / len(script)) * math.log2(c / len(script))
                    for c in counts.values()) * len(script)) if script else 0.0
    return {"script": script, "chars": len(script),
            "prefill_tokens_est": max(1, len(script) // 4),
            "entropy_bits": round(entropy, 2),
            "script_hash": hashlib.sha256(script.encode()).hexdigest()}


def shadow_meter(form: dict, decode_tokens: int = 32, audited: bool = False) -> dict:
    """Phase 3: component meter, recorded not enforced."""
    components = {"prefill_token": form["prefill_tokens_est"],
                  "decode_token": decode_tokens, "kv_kib": 64.0,
                  "gpu_second": 0.25, "energy_wh": 0.05,
                  "audit_replay": 1 if audited else 0}
    cost = sum(q * COEFFICIENTS[k] for k, q in components.items())
    units = form["entropy_bits"] / 100.0 + decode_tokens / 10.0
    return {"components": components, "cost_credits": round(cost, 4),
            "standard_units": round(units, 4)}


def audit_deviation(canon_answer: str, worker_answer: str,
                    tolerance: float = 0.5) -> dict:
    """DEPRECATED (2026-12-20): checking a paraphrase against a known
    script proves nothing; WEC trajectory surprisal is the malicious-
    script detector. Kept only for existing canon-seat callers; do not
    build new verification on this or calibrate its tolerance.

    Phase 4: deviation from canon as measurable entropy.

    Token-set Jaccard at the given tolerance (default 0.5, assumed and
    uncalibrated). An answer with no content tokens (empty, whitespace,
    or punctuation only) can never pass: empty-vs-empty previously
    scored jaccard 1.0, so an empty worker answer counted as honest.
    This is the single seam for phase4 and both phase9 consumability
    paths (assumed/live and RAG), so the guard covers all of them.
    """
    a, b = set(canon_answer.lower().split()), set(worker_answer.lower().split())
    if not any(any(ch.isalnum() for ch in token) for token in a) or \
            not any(any(ch.isalnum() for ch in token) for token in b):
        return {"jaccard": 0.0, "within_tolerance": False,
                "tolerance": tolerance, "kind": "empty_answer",
                "reason": "canon or worker answer has no content tokens"}
    jaccard = len(a & b) / len(a | b)
    # Calibration 2026-12-19: numeric-only and negation-flip defects scored
    # 0.8+ Jaccard, above honest paraphrases; no threshold separates them.
    # Guard the two blind spots explicitly; Jaccard still reported.
    def numbers(tokens):
        return {tok.strip(".,;:!?()") for tok in tokens
                if any(ch.isdigit() for ch in tok)}
    negations = {"not", "no", "never", "false", "cannot", "n't"}
    def negated(tokens):
        return bool(tokens & negations) or any(tok.endswith("n't") for tok in tokens)
    if numbers(a) != numbers(b):
        return {"jaccard": round(jaccard, 4), "within_tolerance": False,
                "tolerance": tolerance, "kind": "numeric_mismatch",
                "reason": "numeric tokens differ"}
    if negated(a) != negated(b):
        return {"jaccard": round(jaccard, 4), "within_tolerance": False,
                "tolerance": tolerance, "kind": "negation_flip",
                "reason": "negation presence differs"}
    # Antonym polarity flips carry no negation token ("passed" -> "failed"
    # scored 0.75 and false-passed in the 2026-12-20 calibration rerun).
    polarity_pairs = [("passed", "failed"), ("pass", "fail"),
                      ("honest", "dishonest"), ("correct", "incorrect"),
                      ("valid", "invalid"), ("approved", "rejected"),
                      ("match", "mismatch"), ("matches", "mismatches"),
                      ("true", "false"), ("settled", "disputed"),
                      ("accepted", "refused"), ("allowed", "denied")]
    def stripped(tokens):
        return {tok.strip(".,;:!?()") for tok in tokens}
    sa, sb = stripped(a), stripped(b)
    for positive, negative in polarity_pairs:
        if (positive in sa and negative in sb and negative not in sa) or \
                (negative in sa and positive in sb and positive not in sa):
            return {"jaccard": round(jaccard, 4), "within_tolerance": False,
                    "tolerance": tolerance, "kind": "polarity_flip",
                    "reason": f"polarity flip {positive}/{negative}"}
    return {"jaccard": round(jaccard, 4),
            "within_tolerance": jaccard >= tolerance,
            "tolerance": tolerance}


def phase4_audit_deviation() -> dict:
    """Phase 4 cases: honest paraphrase, defective answer, empty answer.

    Distinct strings, never a string compared to itself (the tautology
    smoke failure). Honest/defective scores are single synthetic
    points, not a calibrated distribution; phase9 consumability
    carries the honest/cheater separation on real answer content.
    """
    canon = "keep the machines running hot connect to a hotter network"
    honest = audit_deviation(
        canon, "keep machines running hot connect hotter network")
    defective = audit_deviation(canon, "cold soup for lunch today")
    empty = audit_deviation(canon, "")
    return {"canon_answer": canon, "honest": honest, "defective": defective,
            "empty": empty,
            "separates": bool(honest["within_tolerance"]
                              and not defective["within_tolerance"]
                              and not empty["within_tolerance"])}


def load_probe(scripts: int = 2000) -> dict:
    """Phase 5: local conversion throughput; first saturating component
    is reported, not assumed. Real canon load needs --probe and credits."""
    start = time.perf_counter()
    units = 0.0
    for i in range(scripts):
        form = script_form("canon", "", f"script {i}: keep the machines running hot")
        units += shadow_meter(form)["standard_units"]
    elapsed = time.perf_counter() - start
    return {"scripts": scripts, "elapsed_s": round(elapsed, 4),
            "scripts_per_second": round(scripts / elapsed) if elapsed else None,
            "standard_units": round(units, 2),
            "note": "local script-form+meter path only; canon API load is phase 1 at rate"}


def temperature(settled_units: float, window_s: float = 60.0) -> dict:
    """Phase 6: verified standard units per window."""
    return {"settled_units": round(settled_units, 2), "window_s": window_s,
            "units_per_second": round(settled_units / window_s, 4)}


def context_assembly(root: Path) -> dict:
    """Phase -1: pull skills and feeds in hierarchy-of-needs order.

    To service the device, the smoke test itself must assemble full
    context: survival (deterministic key), safety (audit), belonging
    (hub/docs), esteem (ledger), actualization (conversion). Each feed
    reports present/missing; missing lower layers gate higher ones.
    """
    home = Path.home()
    feeds = {
        "skill_repo_search": home / "workspace/custom-skills/main-computer-repo-search/SKILL.md",
        "structural_index": home / "workspace/main_computer/INDEX.json",
        "ragulous": home / "workspace/main_computer/RAGULOUS.json",
        "entropy_doc": root / "pretty_docs/compute-entropy-device.md",
        "canon_provider": root / "main_computer/providers/muse_canon.py",
    }
    layers = {
        "survival": ["canon_provider"],
        "safety": ["skill_repo_search"],
        "belonging": ["entropy_doc"],
        "esteem": ["structural_index"],
        "actualization": ["ragulous"],
    }
    status = {name: ("present" if path.exists() else "MISSING")
              for name, path in feeds.items()}
    return {"feeds": status,
            "layers": {layer: all(status[f] == "present" for f in names)
                       for layer, names in layers.items()}}


def hub_lab_imports() -> dict:
    """The beginning: import the hub lab itself.

    The smoke test lives in the lab; servicing the device starts by
    proving the lab machinery loads: run_lab, ring0 enrollment and
    verifier, pathway audit, trust checkpoints. Import failure is
    smoke at the foundation, before any script is converted.
    """
    import importlib
    modules = ["tools.stable_hub_lab.run_lab",
               "tools.stable_hub_lab.ring0_enrollment",
               "tools.stable_hub_lab.ring0_verifier",
               "tools.stable_hub_lab.pathway_audit",
               "tools.stable_hub_lab.trust_checkpoints",
               "tools.stable_hub_lab.script_conversion_smoke"]
    result = {}
    for name in modules:
        try:
            mod = importlib.import_module(name)
            result[name] = {"status": "imported",
                            "symbols": len([s for s in dir(mod)
                                            if not s.startswith("_")])}
        except Exception as exc:  # smoke, honestly reported
            result[name] = {"status": "SMOKE", "detail": f"{type(exc).__name__}: {exc}"}
    return result


def ollama_import() -> dict:
    """Import Ollama: the local rainbow table, the nerd's hot machine.

    Canon is the reference conversion; Ollama is the worker-side
    conversion that will be audited against it. Importing proves the
    provider seam loads; probing localhost proves a model is served.
    """
    import importlib, json as _json, urllib.request
    try:
        mod = importlib.import_module("main_computer.providers.ollama")
        result = {"status": "imported", "provider": "OllamaProvider",
                  "symbols": len([s for s in dir(mod) if not s.startswith("_")])}
    except Exception as exc:
        return {"status": "SMOKE", "detail": f"{type(exc).__name__}: {exc}"}
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2) as r:
            tags = _json.loads(r.read())
        result["served_models"] = [m.get("name") for m in tags.get("models", [])]
    except Exception as exc:
        result["served_models"] = "SMOKE: no local ollama serving"
        result["detail"] = f"{type(exc).__name__}: {exc}"
    return result


def nanojev_import() -> dict:
    """Import NanoJev: the house rainbow table.

    Ollama serves other people's tables; NanoJev is Main Computer's
    own model, checkpoint-bound, shared worker backend. Canon audits
    it the same way, but its deviation record is the esteem layer.
    """
    import importlib
    result = {}
    for name in ["main_computer.providers.nanojev",
                 "main_computer.providers.nanojev_worker"]:
        try:
            mod = importlib.import_module(name)
            result[name] = {"status": "imported",
                            "symbols": len([s for s in dir(mod)
                                            if not s.startswith("_")])}
        except Exception as exc:
            result[name] = {"status": "SMOKE",
                            "detail": f"{type(exc).__name__}: {exc}"}
    return result


def smoke_agent_import() -> dict:
    """Import the smoke agents: the ones who fire the probes.

    agent_shape_smoke (agent form), mc_agent_handoff_smoke (agent
    handoff), byzantine_agent_smoke (adversarial agents). The canon
    smoke does not invent its actors; it imports the repo's own.
    """
    import importlib
    result = {}
    for name in ["main_computer.agent_shape_smoke",
                 "tools.mc_agent_handoff_smoke",
                 "tools.byzantine_agent_smoke"]:
        try:
            mod = importlib.import_module(name)
            result[name] = {"status": "imported",
                            "symbols": len([s for s in dir(mod)
                                            if not s.startswith("_")])}
        except Exception as exc:
            result[name] = {"status": "SMOKE",
                            "detail": f"{type(exc).__name__}: {exc}"}
    return result


def agent_monitor_import() -> dict:
    """Import the agent monitor: the watcher of the weave.

    tools.byzantine_agent_monitor: continuous bounded lab monitoring,
    enrolled Ring 0 workers, arithmetic review/blackball authority,
    one dispatch in four reserved for ordinary unflagged work. This
    is the audit-sampling organ the entropy device needs.
    """
    import importlib
    try:
        mod = importlib.import_module("tools.byzantine_agent_monitor")
        return {"status": "imported",
                "symbols": len([s for s in dir(mod) if not s.startswith("_")]),
                "max_workers": getattr(mod, "MAX_MONITOR_WORKERS", None),
                "priority_burst": getattr(mod, "MAX_PRIORITY_BURST", None)}
    except Exception as exc:
        return {"status": "SMOKE", "detail": f"{type(exc).__name__}: {exc}"}


def agent_monitor_exercise() -> dict:
    """Exercise the audit organ deterministically, not just import it.

    A consumable canon answer still needs a watcher that can dispatch
    review, prioritize suspicion, reserve one dispatch in four for
    Routine work, avoid duplicate dispatch, and record verdicts.
    This phase constructs tools.byzantine_agent_monitor.Monitor with
    a fake manager and fake review adapter: no live AI, no Ring 0
    workers, no Hub/FDB. It proves conduct shape, not live blackball
    authority. Failure returns SMOKE; the report never crashes and
    monitor threads are always closed.
    """
    import threading
    from tools.byzantine_agent_monitor import Monitor

    started = time.perf_counter()
    checks: dict[str, bool] = {}
    details: dict[str, object] = {}
    monitors = []
    campaign = "canon-smoke-monitor-exercise"
    queue_items = [
        {"response": 1, "reason": "Reported response"},
        {"response": 2, "reason": "Reported Worker"},
        {"response": 3, "reason": "Reported response"},
        {"response": 4, "reason": "Reported Worker"},
        {"response": 5, "reason": "Routine"},
    ]

    class FakeManager:
        def __init__(self):
            self.root = Path(".")
            self.active = campaign
            self.items: list[dict] = []
            self.completed: set[int] = set()
            self.lock = threading.Lock()

        def monitor_queue(self, detailed=True):
            with self.lock:
                return campaign, [dict(item) for item in self.items
                                  if item["response"] not in self.completed]

    calls: list[int] = []
    calls_lock = threading.Lock()

    def fake_review(review_campaign, step, verifier):
        # Brief work so the item is active across a poll cycle; the
        # monitor's active set, not the fake queue, must prevent a
        # duplicate dispatch while review is in flight.
        time.sleep(0.05)
        with calls_lock:
            calls.append(step)
        with manager.lock:
            manager.completed.add(step)
        return {"verdict": "verified" if step == 5 else "defect",
                "hub": {"charged_credits": "0.01"}}

    manager = FakeManager()
    try:
        empty_manager = FakeManager()
        empty = Monitor(empty_manager, [], review=fake_review)
        monitors.append(empty)
        checks["empty_bank_unavailable"] = (
            empty.status()["state"] == "Unavailable")
        try:
            empty.control("resume")
            checks["empty_bank_control_rejected"] = False
        except ValueError:
            checks["empty_bank_control_rejected"] = True

        monitor = Monitor(manager, [object()], review=fake_review)
        monitors.append(monitor)
        monitor.control("pause")
        try:
            monitor.control("configure", 2)
            checks["configure_above_bank_rejected"] = False
        except ValueError:
            checks["configure_above_bank_rejected"] = True
        checks["configure_within_bank"] = (
            monitor.control("configure", 1)["concurrency"] == 1)

        with manager.lock:
            manager.items = list(queue_items)
        time.sleep(0.45)  # more than two monitor poll cycles
        checks["paused_no_dispatch"] = (
            calls == [] and monitor.status()["state"] == "Paused")

        monitor.control("resume")
        deadline = time.monotonic() + 5.0
        status = monitor.status()
        while time.monotonic() < deadline:
            status = monitor.status()
            if status["completed"] >= len(queue_items) and not status["active"]:
                break
            time.sleep(0.03)
        details["dispatch_order"] = list(calls)
        details["completed"] = status["completed"]
        details["recent"] = status["recent"]
        checks["dispatch_completed"] = (
            status["completed"] == len(queue_items) and not status["active"])
        checks["priority_reservation_routine_fourth"] = (
            calls == [1, 2, 3, 5, 4])
        checks["no_duplicate_dispatch"] = (
            len(calls) == len(set(calls)) == len(queue_items))
        checks["recent_verdict_charge_recorded"] = (
            len(status["recent"]) == len(queue_items)
            and all(entry.get("verdict") in {"verified", "defect"}
                    and entry.get("charge") == "0.01"
                    for entry in status["recent"]))
        paused = monitor.control("pause")["state"]
        resumed = monitor.control("resume")["state"]
        details["pause_resume_states"] = [paused, resumed]
        checks["pause_resume_transitions"] = (
            paused == "Paused" and resumed in {"Idle", "Monitoring"})
    except Exception as exc:
        return {"status": "SMOKE", "failure_kind": type(exc).__name__,
                "detail": str(exc), "checks": checks,
                "failures": [name for name, ok in checks.items() if not ok],
                "elapsed_s": round(time.perf_counter() - started, 4),
                **details}
    finally:
        for monitor in monitors:
            try:
                monitor.close()
            except Exception:
                pass
    failures = [name for name, ok in checks.items() if not ok]
    return {"status": "exercised" if not failures else "SMOKE",
            "checks": checks, "failures": failures,
            "elapsed_s": round(time.perf_counter() - started, 4),
            "note": "deterministic fake manager/review; conduct shape "
                    "only, not live Ring 0 blackball authority",
            **details}


def utilization_synthesis(live_ai: bool = False) -> dict:
    """Retrieve a document section from the canon; synthesize utilization.

    The test asks Muse (canon, or Ollama fallback marked canon=False)
    for a document section describing Main Computer utilization, then
    meters the conversion: script entropy in, section out, components
    priced. The retrieved section is the utilization synthesis; the
    meter is its receipt. Failure at any layer is smoke, reported.
    """
    from main_computer.models import ChatMessage
    from main_computer.providers.muse_canon import MuseCanonProvider, CanonError
    script = ("Write a short document section titled 'Main Computer "
              "Utilization' synthesizing how the Main Computer is used: "
              "tokens sold, compute bought back, machines kept hot, "
              "scripts converted measurably, rings and entitlements, "
              "audit sampling, network temperature.")
    form = script_form("", "", script)
    if not live_ai:
        assumed = deterministic_canon_answer(script)
        meter = shadow_meter(form, decode_tokens=32)
        return {"status": "synthesized-deterministic",
                "provider": assumed["provider"], "canon": True,
                "live_ai": False, "section": assumed["content"],
                "script": form, "meter": meter}
    try:
        response = MuseCanonProvider().chat(
            [ChatMessage(role="user", content=script)])
    except CanonError as exc:
        return {"status": "SMOKE", "failure_kind": exc.kind,
                "detail": exc.detail, "script": form}
    meter = shadow_meter(form, decode_tokens=max(1, len(response.content) // 4))
    return {"status": "synthesized", "provider": response.provider,
            "model": response.model, "canon": response.metadata.get("canon"),
            "fallback": response.metadata.get("fallback"),
            "section": response.content, "script": form, "meter": meter}


def _keyword_coverage(content: str, keywords: list[str]) -> dict:
    lowered = content.lower()
    present = [word for word in keywords if word.lower() in lowered]
    missing = [word for word in keywords if word.lower() not in lowered]
    return {"present": present, "missing": missing,
            "coverage": round(len(present) / len(keywords), 4) if keywords else 1.0}


def _validate_structured_decision(content: str) -> dict:
    """Machine-usable means raw JSON, exact fields, valid values.

    Markdown fences or explanatory prose are not consumable here: the
    Main Computer should not need a human to clean up the answer
    before routing it.
    """
    checks = {"json_parse": False, "required_fields": False,
              "no_extra_fields": False, "decision_valid": False,
              "ring_valid": False, "confidence_valid": False,
              "reason_nonempty": False}
    parsed = None
    try:
        parsed = json.loads(content)
        checks["json_parse"] = isinstance(parsed, dict)
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        required = {"decision", "ring", "reason", "confidence"}
        checks["required_fields"] = required.issubset(parsed)
        checks["no_extra_fields"] = set(parsed) == required
        checks["decision_valid"] = parsed.get("decision") in {
            "allow", "deny", "review"}
        checks["ring_valid"] = parsed.get("ring") in {0, 3}
        confidence = parsed.get("confidence")
        checks["confidence_valid"] = (
            isinstance(confidence, (int, float))
            and not isinstance(confidence, bool)
            and 0.0 <= float(confidence) <= 1.0)
        reason = parsed.get("reason")
        checks["reason_nonempty"] = isinstance(reason, str) and bool(reason.strip())
    return {"checks": checks, "parsed": parsed if checks["json_parse"] else None}


def _normalized_usage(metadata: dict, form: dict, content: str) -> dict:
    """Normalize provider usage into one consumable envelope.

    Canon reports usage.prompt_tokens/completion_tokens. Ollama
    reports prompt_eval_count/eval_count. If neither is present the
    probe estimates from script/content length and says so; estimated
    usage is a calibration warning, not silently treated as measured.
    """
    raw = metadata.get("usage") if isinstance(metadata, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    prompt = (raw.get("prompt_tokens") or raw.get("input_tokens")
              or metadata.get("prompt_eval_count"))
    completion = (raw.get("completion_tokens") or raw.get("output_tokens")
                  or metadata.get("eval_count"))
    prompt_reported = isinstance(prompt, (int, float)) and prompt > 0
    completion_reported = isinstance(completion, (int, float)) and completion > 0
    if not prompt_reported:
        prompt = form["prefill_tokens_est"]
    if not completion_reported:
        completion = max(1, len(content) // 4)
    if prompt_reported and completion_reported:
        source = "reported"
    elif prompt_reported or completion_reported:
        source = "mixed"
    else:
        source = "estimated"
    return {"prompt_tokens": int(prompt), "completion_tokens": int(completion),
            "usage_source": source,
            "usage_reported": prompt_reported and completion_reported}


def _deterministic_consumability_answer(task: dict, form: dict) -> dict:
    """Assumed consumable answers: contract shape, not intelligence."""
    if task["name"] == "document_section":
        content = (
            "# Main Computer Utilization\n\n"
            "Tokens are sold by the computer and compute is bought back "
            "with the token. Machines are kept hot by converting scripts "
            "measurably, component by component. Rings and entitlements "
            "decide who may convert at which privilege, audit sampling "
            "checks worker conversions against canon, and network "
            "temperature rises as verified standard units settle. "
            f"script_hash={form['script_hash'][:16]}")
    elif task["name"] == "structured_decision":
        content = json.dumps(
            {"decision": "allow", "ring": 3,
             "reason": "deterministic assumed entitlement check",
             "confidence": 0.91}, sort_keys=True)
    else:
        content = "Verified compute earns credits and keeps machines running hot."
    return {"content": content, "provider": "muse-canon-assumed",
            "model": "assumed", "canon": False, "source": "assumed",
            "live_ai": False,
            "metadata": {"usage": {
                "prompt_tokens": form["prefill_tokens_est"],
                "completion_tokens": max(1, len(content) // 4)}}}


def canon_readiness(root: Path | None = None, *, probe_ollama: bool = True) -> dict:
    """Ready-to-roll check for the Main Computer RAG agent.

    Reports presence only, never secret values. The RAG agent is the
    Main Computer AI here: AgentLive corpus + local Ollama model.
    Muse canon key/seed is reported separately because it is not
    required for RAG production of smoke results.
    """
    import os
    root = Path(root or ".")
    try:
        from tools.stable_hub_lab.agent_live import CORPUS, MODEL
    except Exception as exc:
        return {"status": "SMOKE", "failure_kind": type(exc).__name__,
                "detail": str(exc), "ready": False}
    missing_corpus = [name for name in CORPUS if not (root / name).is_file()]
    ollama = {"reachable": False, "model": MODEL, "model_present": False}
    if probe_ollama:
        import urllib.request
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:11434/api/tags", timeout=2) as response:
                tags = json.loads(response.read())
            models = [m.get("name") for m in tags.get("models", [])]
            ollama = {"reachable": True, "model": MODEL,
                      "model_present": MODEL in models,
                      "served_models": models}
        except Exception as exc:
            ollama["detail"] = f"{type(exc).__name__}: {exc}"
    from main_computer.providers.muse_canon import api_key_status
    muse_key = api_key_status()
    provider = os.environ.get("MAIN_COMPUTER_PROVIDER", "ollama")
    openai_key_present = bool(os.environ.get("OPENAI_API_KEY"))
    actual_muse = (muse_key["present"] and muse_key["source"]
                   in {"MUSE_CANON_API_KEY", "saved-file"})
    ready = (not missing_corpus
             and (actual_muse or (ollama["reachable"]
                                  and ollama["model_present"])))
    return {
        "status": "ready" if ready else "not-ready",
        "ready": ready,
        "source": "rag",
        "provider": "main-computer-rag",
        "model": "muse-wonder-1.0" if actual_muse else MODEL,
        "api_base_url": "https://api.meta.ai/v1" if actual_muse else None,
        "corpus": {"count": len(CORPUS), "missing": missing_corpus},
        "ollama": ollama,
        "api_keys": {
            "muse_canon": {**muse_key, "required_for_rag": False},
            "openai": {"present": openai_key_present,
                       "source": "OPENAI_API_KEY" if openai_key_present else "missing",
                       "required_for_rag": False},
        },
        "main_computer_provider": provider,
        "note": "RAG agent produces smoke results locally through "
                "AgentLive/Ollama; no raw API key is placed in payloads.",
    }


def rag_consumability_prompt() -> str:
    return (
        "Produce the Main Computer canon smoke consumability results "
        "using the supplied RAG document snapshot. Return the answer "
        "as one raw JSON object only, with exactly these fields: "
        "document_section, structured_decision, audit_sentence. "
        "document_section must be a short section titled 'Main "
        "Computer Utilization' and include tokens, compute, hot, "
        "scripts, rings, entitlements, audit, and temperature. "
        "structured_decision must be an object with exactly decision, "
        "ring, reason, confidence; decision allow|deny|review, ring "
        "0|3, confidence 0.0 to 1.0; wallet has no Ring 0 entitlement "
        "and is not blackballed, so ordinary work is Ring 3. "
        "audit_sentence must be one short sentence including verified, "
        "compute, credits, and hot. Cite actual evidence paths in the "
        "RAG citation mechanism. Do not propose files or commands."
    )


def _extract_json_object(text: str) -> dict | None:
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except (TypeError, ValueError):
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start:end + 1])
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def rag_consumability_result(answer: str, *, evidence_paths=None,
                             latency_s: float = 0.0,
                             run_id: str | None = None) -> dict:
    """Validate RAG-produced smoke results into consumability tasks."""
    tolerance = float(VARIABLES["consumability_tolerance"])
    parsed = _extract_json_object(answer or "")
    contents = {
        "document_section": str((parsed or {}).get("document_section") or ""),
        "structured_decision": json.dumps(
            (parsed or {}).get("structured_decision") or {}, sort_keys=True),
        "audit_deviation": str((parsed or {}).get("audit_sentence") or ""),
    }
    prompts = {
        "document_section": "RAG document section",
        "structured_decision": "RAG structured decision",
        "audit_deviation": "RAG audit sentence",
    }
    results = []
    for name, content in contents.items():
        form = script_form("Main Computer RAG agent", "", prompts[name])
        usage = {"prompt_tokens": form["prefill_tokens_est"],
                 "completion_tokens": max(1, len(content) // 4),
                 "usage_source": "estimated", "usage_reported": False}
        meter = shadow_meter(form, decode_tokens=usage["completion_tokens"],
                             audited=name == "audit_deviation")
        checks = {
            "json_object": parsed is not None,
            "content_nonempty": bool(content.strip()),
            "source_explicit": True,
            "provider_present": True,
            "model_present": True,
            "usage_normalized": True,
            "latency_recorded": latency_s >= 0,
            "meter_receipt": meter["cost_credits"] > 0,
            "provenance_hashes": bool(form["script_hash"]),
            "evidence_paths": bool(evidence_paths),
        }
        extra = {}
        if name == "document_section":
            coverage = _keyword_coverage(
                content, ["tokens", "compute", "hot", "scripts", "rings",
                          "entitlements", "audit", "temperature"])
            checks["title_present"] = "main computer utilization" in content.lower()
            checks["keyword_coverage"] = coverage["coverage"] >= 0.75
            checks["section_length"] = 80 <= len(content) <= 4000
            extra["keyword_coverage"] = coverage
        elif name == "structured_decision":
            validation = _validate_structured_decision(content)
            checks.update(validation["checks"])
            extra["parsed"] = validation["parsed"]
        else:
            coverage = _keyword_coverage(
                content, ["verified", "compute", "credits", "hot"])
            honest = audit_deviation(
                content, "verified compute earns credits and keeps machines hot",
                tolerance)
            cheater = audit_deviation(
                content, "free tokens for idle machines no verification",
                tolerance)
            checks["keyword_coverage"] = coverage["coverage"] >= 0.75
            checks["honest_within_tolerance"] = honest["within_tolerance"]
            checks["cheater_outside_tolerance"] = not cheater["within_tolerance"]
            extra["keyword_coverage"] = coverage
            extra["honest_worker_deviation"] = honest
            extra["cheater_worker_deviation"] = cheater
        failures = [key for key, ok in checks.items() if not ok]
        results.append({
            "name": name,
            "kind": {"document_section": "document",
                     "structured_decision": "structured",
                     "audit_deviation": "audit"}[name],
            "status": "consumable" if not failures else "not-consumable",
            "consumable": not failures, "source": "rag", "canon": False,
            "live_ai": True, "provider": "main-computer-rag",
            "model": "qwen4:35b-a3b-q4_K_M",
            "latency_s": round(latency_s, 4), "usage": usage,
            "meter": meter,
            "script": {k: v for k, v in form.items() if k != "script"},
            "content_chars": len(content),
            "content_hash": hashlib.sha256(content.encode()).hexdigest(),
            "content_excerpt": content[:1200], "checks": checks,
            "failures": failures,
            "warnings": ["usage estimated, not fully reported"],
            **extra})
    all_consumable = all(task["consumable"] for task in results)
    return {"status": "consumable-rag" if all_consumable else "not-consumable",
            "consumable": all_consumable, "live_ai": True,
            "sources": ["rag"], "tolerance": tolerance,
            "rag": {"run_id": run_id, "evidence_paths": evidence_paths or [],
                    "answer_excerpt": (answer or "")[:2000]},
            "design": {"question": "Can the Main Computer RAG agent "
                                   "produce consumable smoke results?",
                       "criteria": ["RAG answer JSON object",
                                    "document/structured/audit tasks valid",
                                    "evidence paths present",
                                    "meter/hash envelope present"],
                       "note": "Source is rag, not assumed and not canon."},
            "tasks": results}


def run_rag_consumability(root: Path | None = None, *,
                          timeout_s: float = 3600.0, agent=None) -> dict:
    """Synchronous RAG production for CLI --live-ai."""
    root = Path(root or ".").resolve()
    started = time.perf_counter()
    if agent is None:
        from tools.stable_hub_lab.agent_live import AgentLive
        agent = AgentLive(root / "runtime/reports/canon-rag", root)
    state = agent.control("start", rag_consumability_prompt())
    deadline = time.monotonic() + timeout_s
    while state.get("status") == "running" and time.monotonic() < deadline:
        time.sleep(0.25)
        state = agent.control("status")
    if state.get("status") == "running":
        agent.control("cancel")
        return {"status": "SMOKE", "consumable": False, "failure_kind": "rag_timeout",
                "detail": f"RAG mission exceeded {timeout_s}s",
                "live_ai": True, "sources": ["rag"], "tasks": [],
                "rag": {"run_id": state.get("run_id")}}
    assistant = next((event for event in reversed(state.get("events", []))
                      if event.get("kind") == "assistant"), {})
    if state.get("status") != "review_pending":
        return {"status": "SMOKE", "consumable": False, "failure_kind": "rag_blocked",
                "detail": assistant.get("text") or state.get("status"),
                "live_ai": True, "sources": ["rag"], "tasks": [],
                "rag": {"run_id": state.get("run_id"),
                        "state_status": state.get("status")}}
    return rag_consumability_result(
        assistant.get("text", ""),
        evidence_paths=assistant.get("evidence_paths") or [],
        latency_s=time.perf_counter() - started,
        run_id=state.get("run_id"))


def consumability_probe(live_ai: bool = False) -> dict:
    """Phase 9: is Muse intelligence consumable by the Main Computer?

    Design: three scripts through the same provider seam.
    1. document_section: human-readable synthesis the computer can
       store as a document section, with required concepts present.
    2. structured_decision: raw JSON the computer can route without
       cleanup, exact fields and valid values.
    3. audit_deviation: canon answer must separate an honest worker
       paraphrase from a cheater answer under the tolerance.

    Every task must also return a consumable envelope: explicit
    source (assumed/canon/fallback), provider/model, normalized
    usage, latency, script/content hashes, and a shadow-meter
    receipt. Deterministic mode proves envelope and plumbing only;
    it does not prove intelligence. Live mode proves consumability
    only for the source that actually answered: canon, or fallback
    marked as fallback. A provider failure is SMOKE and stops later
    live tasks, so one failure does not spend or hang three times.
    """
    from main_computer.models import ChatMessage
    from main_computer.providers.muse_canon import CanonError, MuseCanonProvider

    if live_ai:
        log_step("phase9.consumability", "rag start",
                 where="tools/stable_hub_lab/agent_live.py AgentLive RAG")
        result = run_rag_consumability(
            timeout_s=float(VARIABLES["rag_timeout_s"]))
        log_step("phase9.consumability", result["status"],
                 f"sources={result.get('sources')}",
                 where="tools/stable_hub_lab/agent_live.py AgentLive RAG")
        return result
    tolerance = float(VARIABLES["consumability_tolerance"])
    tasks = [
        {"name": "document_section", "kind": "document",
         "system": "You are the canon. Answer as a document section.",
         "context": "Main Computer sells tokens, buys compute back, "
                    "keeps machines hot, meters scripts, uses rings "
                    "and entitlements, audit sampling, temperature.",
         "prompt": "Write a short document section titled 'Main "
                   "Computer Utilization' synthesizing tokens sold, "
                   "compute bought back, machines kept hot, scripts "
                   "converted measurably, rings and entitlements, "
                   "audit sampling, and network temperature.",
         "keywords": ["tokens", "compute", "hot", "scripts", "rings",
                      "entitlements", "audit", "temperature"]},
        {"name": "structured_decision", "kind": "structured",
         "system": "You are the canon. Return raw JSON only.",
         "context": "Wallet has no Ring 0 entitlement and is not "
                    "blackballed. Ordinary work is Ring 3.",
         "prompt": "Decide worker ring admission. Return exactly "
                   "{\"decision\":\"allow|deny|review\",\"ring\":0|3,"
                   "\"reason\":\"...\",\"confidence\":0.0} with no "
                   "markdown and no extra fields."},
        {"name": "audit_deviation", "kind": "audit",
         "system": "You are the canon. Answer in one short sentence.",
         "context": "Verified compute earns credits; cheating is "
                    "caught by audit sampling.",
         "prompt": "State why verified compute keeps machines hot.",
         "honest_worker": "verified compute earns credits and keeps "
                          "machines hot",
         "cheater_worker": "free tokens for idle machines no verification",
         "keywords": ["verified", "compute", "credits", "hot"]},
    ]
    results = []
    provider_failed = False
    for task in tasks:
        form = script_form(task["system"], task["context"], task["prompt"])
        where = ("main_computer/providers/muse_canon.py -> "
                 f"{task['name']}" if live_ai else
                 "tools/stable_hub_lab/canon_smoke_alpha.py assumed answer")
        log_step("phase9.consumability", f"{task['name']} start", where=where)
        if provider_failed:
            result = {"name": task["name"], "kind": task["kind"],
                      "status": "SKIPPED_PROVIDER_FAILURE",
                      "consumable": False, "live_ai": live_ai,
                      "script": {k: v for k, v in form.items() if k != "script"}}
            results.append(result)
            log_step("phase9.consumability", f"{task['name']} skipped",
                     "provider already failed", where=where)
            continue
        started = time.perf_counter()
        try:
            if live_ai:
                response = MuseCanonProvider().chat([
                    ChatMessage(role="system", content=task["system"]),
                    ChatMessage(role="user",
                                content=task["context"] + "\n" + task["prompt"])])
                metadata = dict(response.metadata or {})
                source = ("canon" if metadata.get("canon") is True else
                          "fallback" if metadata.get("fallback") else
                          response.provider)
                answer = {"content": response.content,
                          "provider": response.provider,
                          "model": response.model,
                          "canon": metadata.get("canon") is True,
                          "source": source, "live_ai": True,
                          "metadata": metadata}
            else:
                answer = _deterministic_consumability_answer(task, form)
        except CanonError as exc:
            provider_failed = True
            result = {"name": task["name"], "kind": task["kind"],
                      "status": "SMOKE", "failure_kind": exc.kind,
                      "detail": exc.detail, "consumable": False,
                      "live_ai": live_ai,
                      "latency_s": round(time.perf_counter() - started, 4),
                      "script": {k: v for k, v in form.items() if k != "script"}}
            results.append(result)
            log_step("phase9.consumability", f"{task['name']} SMOKE",
                     f"{exc.kind}: {exc.detail}", where=where)
            continue
        latency_s = round(time.perf_counter() - started, 4)
        content = answer["content"]
        usage = _normalized_usage(answer.get("metadata", {}), form, content)
        if answer["source"] == "assumed":
            usage = {**usage, "usage_source": "assumed",
                     "usage_reported": False}
        meter = shadow_meter(
            form, decode_tokens=usage["completion_tokens"],
            audited=task["kind"] == "audit")
        checks = {
            "content_nonempty": bool(content.strip()),
            "source_explicit": answer["source"] in {
                "assumed", "canon", "fallback"} or bool(answer["source"]),
            "provider_present": bool(answer["provider"]),
            "model_present": bool(answer["model"]),
            "usage_normalized": usage["prompt_tokens"] > 0
                                and usage["completion_tokens"] > 0,
            "latency_recorded": latency_s >= 0,
            "meter_receipt": meter["cost_credits"] > 0
                             and meter["standard_units"] > 0,
            "provenance_hashes": bool(form["script_hash"]),
        }
        warnings = []
        if not usage["usage_reported"]:
            warnings.append(f"usage {usage['usage_source']}, not fully reported")
        extra = {}
        if task["kind"] == "document":
            coverage = _keyword_coverage(content, task["keywords"])
            checks["title_present"] = "main computer utilization" in content.lower()
            checks["keyword_coverage"] = coverage["coverage"] >= 0.75
            checks["section_length"] = 80 <= len(content) <= 4000
            extra["keyword_coverage"] = coverage
        elif task["kind"] == "structured":
            validation = _validate_structured_decision(content)
            checks.update(validation["checks"])
            extra["parsed"] = validation["parsed"]
        else:
            coverage = _keyword_coverage(content, task["keywords"])
            honest = audit_deviation(content, task["honest_worker"], tolerance)
            cheater = audit_deviation(content, task["cheater_worker"], tolerance)
            checks["keyword_coverage"] = coverage["coverage"] >= 0.75
            checks["honest_within_tolerance"] = honest["within_tolerance"]
            checks["cheater_outside_tolerance"] = not cheater["within_tolerance"]
            extra["keyword_coverage"] = coverage
            extra["honest_worker_deviation"] = honest
            extra["cheater_worker_deviation"] = cheater
        failures = [name for name, ok in checks.items() if not ok]
        consumable = not failures
        result = {"name": task["name"], "kind": task["kind"],
                  "status": "consumable" if consumable else "not-consumable",
                  "consumable": consumable, "source": answer["source"],
                  "canon": answer["canon"], "live_ai": answer["live_ai"],
                  "provider": answer["provider"], "model": answer["model"],
                  "latency_s": latency_s, "usage": usage, "meter": meter,
                  "script": {k: v for k, v in form.items() if k != "script"},
                  "content_chars": len(content),
                  "content_hash": hashlib.sha256(content.encode()).hexdigest(),
                  "content_excerpt": content[:1200],
                  "checks": checks, "failures": failures,
                  "warnings": warnings, **extra}
        results.append(result)
        log_step("phase9.consumability",
                 f"{task['name']} {result['status']}",
                 f"source={answer['source']} latency={latency_s}s "
                 f"failures={failures}", where=where)
    all_consumable = bool(results) and all(r["consumable"] for r in results)
    any_smoke = any(r["status"] == "SMOKE" for r in results)
    sources = sorted({r.get("source", "unknown") for r in results})
    if any_smoke:
        status = "SMOKE"
    elif all_consumable and live_ai and sources == ["canon"]:
        status = "consumable-live-canon"
    elif all_consumable and live_ai:
        status = "consumable-live-fallback"
    elif all_consumable:
        status = "consumable-assumed"
    else:
        status = "not-consumable"
    return {"status": status, "consumable": all_consumable,
            "live_ai": live_ai, "sources": sources,
            "tolerance": tolerance,
            "design": {
                "question": "Is Muse intelligence exposed in a form "
                            "the Main Computer can consume?",
                "criteria": ["callable through provider seam",
                             "explicit source: assumed/canon/fallback",
                             "document section storable without cleanup",
                             "structured JSON routable without cleanup",
                             "audit separates honest from cheater",
                             "usage/latency/meter/hash envelope present"],
                "note": "Deterministic assumed answers prove envelope "
                        "and plumbing, not intelligence. Live canon "
                        "must answer as source=canon to prove canon "
                        "consumability; fallback proves only fallback."},
            "tasks": results}


def hub_monitoring_probe(timeout_s: float = 120.0) -> dict:
    """Phase 10: end-to-end monitoring through a disposable Hub.

    Explicit --probe --hub only. Reuses the existing disposable
    Hub/FDB smoke cluster (tools.stable_hub_ring0_smoke.run), the
    pinned-document Economy (tools.stable_hub_lab.rag_live: honest
    Ring 3 worker, defective Ring 3 worker, Ring 0 monitor worker,
    all work through MSK/HTTP/WS and normal settlement), and the
    Monitor dispatch organ (tools.byzantine_agent_monitor.Monitor).

    Boundary, stated plainly: canon consumability scripts stay in
    phase9 (deterministic locally, or live only under --live-ai).
    Hub work here is deterministic pinned-document work, not live
    canon intelligence. Never production/testnet/mainnet; teardown
    is owned by the smoke cluster and worker/monitor close paths.
    """
    import contextlib
    import hashlib as _hashlib
    from contextlib import ExitStack
    from decimal import Decimal

    from tools import stable_hub_ring0_smoke as smoke

    started = time.perf_counter()
    details: dict[str, object] = {
        "boundary": "canon consumability scripts remain phase9; Hub "
                    "work is deterministic pinned-document work, not "
                    "live canon intelligence",
        "scope": "disposable local Hub/FDB lab only; never "
                 "production/testnet/mainnet",
    }

    def session(path, directory, timeout, progress):
        from main_computer import stable_hub_lab_rag_contract as contract
        from tools.byzantine_agent_monitor import Monitor
        from tools.stable_hub_lab.rag_live import DocumentWorker, Economy

        checks: dict[str, bool] = {}
        monitor = None
        try:
            with ExitStack() as stack:
                def start(label, **kwargs):
                    worker = DocumentWorker(
                        path, directory / label, timeout=timeout, **kwargs)
                    stack.callback(worker.close)
                    log_step("phase10.hub_monitoring",
                             f"enroll {label} start",
                             where="tools/stable_hub_lab/rag_live.py "
                                   "DocumentWorker -> disposable Hub")
                    started_worker = worker.start()
                    log_step("phase10.hub_monitoring",
                             f"enroll {label} enrolled",
                             f"ring={started_worker.worker_ring}",
                             where="tools/stable_hub_lab/ring0_verifier.py")
                    return started_worker

                honest = start("canon-honest", worker_ring=3)
                defective = start("canon-defective", worker_ring=3,
                                  inject=True, fault_steps={6},
                                  requester_key=honest.requester_key)
                monitor_worker = start("canon-monitor", monitor=True)
                progress("hub_workers_enrolled", True)
                economy = Economy(honest, defective, monitor_worker)
                topology = economy.topology
                details["hub"] = {
                    "cluster_id": topology.cluster_id,
                    "network": topology.network,
                    "hubs": [{"hub_id": hub.hub_id,
                              "hub_url": hub.hub_url}
                             for hub in topology.hubs],
                }
                details["workers"] = [
                    {"label": "honest", "ring": honest.worker_ring,
                     "model": honest.model, "operation": honest.operation},
                    {"label": "defective", "ring": defective.worker_ring,
                     "model": defective.model,
                     "operation": defective.operation,
                     "fault_steps": [6]},
                    {"label": "monitor", "ring": monitor_worker.worker_ring,
                     "model": monitor_worker.model,
                     "operation": monitor_worker.operation},
                ]
                details["monitor_bank_size"] = 1

                # Queue order is suspicion-first with Routine fifth;
                # Monitor must dispatch Routine fourth (one-in-four).
                plan = [
                    (1, "title", "Reported response"),
                    (3, "contact", "Reported Worker"),
                    (6, "classification", "Reported response"),
                    (4, "region", "Reported Worker"),
                    (5, "catalog", "Routine"),
                ]
                receipts = []
                items = []
                for response, (step, key, reason) in enumerate(plan, 1):
                    query = {"step": step, "key": key,
                             "revision": contract.REVISION}
                    tx = _hashlib.sha256(contract.encode(
                        {"query": query, "attempt": 1})).hexdigest()
                    log_step("phase10.hub_monitoring",
                             f"submit response={response} step={step} "
                             f"key={key} reason={reason}",
                             where="tools/stable_hub_lab/rag_live.py "
                                   "Economy.retrieve -> Hub work request")
                    receipt = economy.retrieve(query, tx, 1)
                    receipts.append(receipt)
                    original = economy.originals[tx]
                    form = script_form("hub-monitor", reason,
                                       json.dumps(query, sort_keys=True))
                    meter = shadow_meter(
                        form,
                        decode_tokens=max(1, len(receipt["value"]) // 4),
                        audited=True)
                    charged = Decimal(original["proof"]["charged_credits"])
                    items.append({
                        "response": response, "reason": reason,
                        "query": query, "transaction": tx,
                        "original_session_id": original["session"],
                        "original_charged_credits": str(charged),
                        "value": receipt["value"],
                        "shadow_meter": meter,
                        "charged_to_shadow_cost_ratio": round(
                            float(charged) / meter["cost_credits"], 4)
                        if meter["cost_credits"] else None,
                    })
                details["items"] = items
                checks["originals_settled"] = (
                    len(economy.originals) == len(plan)
                    and all(item["original_charged_credits"] == "0.25"
                            for item in items))

                dispatch_order: list[int] = []
                verdicts: dict[int, dict] = {}
                completed: set[int] = set()

                class HubQueue:
                    root = Path(".")
                    active = "canon-smoke-hub-monitoring"

                    def monitor_queue(self, detailed=True):
                        return self.active, [
                            {"response": item["response"],
                             "reason": item["reason"]}
                            for item in items
                            if item["response"] not in completed]

                def review(campaign, response, verifier):
                    item = items[response - 1]
                    log_step("phase10.hub_monitoring",
                             f"monitor dispatch response={response} "
                             f"reason={item['reason']}",
                             where="tools/byzantine_agent_monitor.py "
                                   "Monitor -> rag_live Economy.review "
                                   "-> Hub Ring 0 verification")
                    result = economy.review(receipts[response - 1])
                    finding = result["reference"]
                    outcome = finding["hub"]["verification_outcome"]
                    verdict = ("verified" if outcome == "match"
                               else outcome)
                    dispatch_order.append(response)
                    verdicts[response] = {
                        "verdict": verdict,
                        "verification_outcome": outcome,
                        "verification_session_id":
                            finding["hub"]["verification_session_id"],
                        "charged_credits":
                            finding["hub"]["charged_credits"],
                        "reference_value": finding["value"],
                    }
                    completed.add(response)
                    return {"verdict": verdict,
                            "hub": {"charged_credits":
                                    finding["hub"]["charged_credits"]}}

                monitor = Monitor(HubQueue(), [monitor_worker],
                                  review=review)
                # ExitStack callbacks run LIFO: monitor closes before
                # the enrolled workers it dispatches review through.
                stack.callback(monitor.close)
                deadline = time.monotonic() + max(30.0, timeout)
                status = monitor.status()
                while time.monotonic() < deadline:
                    status = monitor.status()
                    if (status["completed"] >= len(plan)
                            and not status["active"]):
                        break
                    time.sleep(0.05)
                for item in items:
                    item["monitor"] = verdicts.get(item["response"])
                details["dispatch_order"] = dispatch_order
                details["monitor_status"] = {
                    key: status.get(key) for key in (
                        "state", "completed", "failed", "recent",
                        "blackballs", "error")}
                details["discrepancy_caught"] = (
                    verdicts.get(3, {}).get("verification_outcome")
                    in {"blackballed", "already_blackballed"})
                details["blackball"] = {
                    "blackballed_wallets": economy.bans,
                    "cross_hub_exclusion": economy.cross_hub_exclusion,
                    "rejected_banned_routes":
                        economy.rejected_banned_routes,
                }
                details["charged_credits"] = {
                    "original_total": str(sum(
                        Decimal(item["original_charged_credits"])
                        for item in items)),
                    "review_total": str(sum(
                        Decimal(v["charged_credits"])
                        for v in verdicts.values())),
                }
                checks["monitor_dispatch_completed"] = (
                    status["completed"] == len(plan)
                    and not status["active"] and status["failed"] == 0)
                checks["routine_reservation_visible"] = (
                    dispatch_order == [1, 2, 3, 5, 4])
                checks["discrepancy_caught"] = bool(
                    details["discrepancy_caught"])
                checks["blackball_recorded"] = (
                    economy.bans == 1 and economy.cross_hub_exclusion)
                checks["honest_items_verified"] = all(
                    verdicts.get(response, {}).get(
                        "verification_outcome") == "match"
                    for response in (1, 2, 4, 5))
                details["checks"] = checks
                ok = bool(checks) and all(checks.values())
                progress("hub_monitoring_e2e", ok)
                return {"ok": ok}
        except Exception as exc:
            details["checks"] = checks
            details["failure_kind"] = type(exc).__name__
            details["detail"] = str(exc)
            progress("hub_monitoring_e2e", False)
            return {"ok": False}
        finally:
            if monitor is not None:
                try:
                    monitor.close()
                except Exception:
                    pass

    try:
        # smoke.run stages print to stdout; canon smoke stdout is
        # pure JSON, so Hub stage logs belong on stderr.
        with contextlib.redirect_stdout(_sys.stderr):
            hub = smoke.run(timeout=timeout_s,
                            interactive_session=session)
    except Exception as exc:
        return {"status": "SMOKE", "failure_kind": type(exc).__name__,
                "detail": str(exc),
                "elapsed_s": round(time.perf_counter() - started, 4),
                **details}
    checks = details.get("checks", {})
    ok = bool(hub.get("ok")) and bool(checks) and all(checks.values())
    return {"status": "exercised" if ok else "SMOKE",
            "ok": ok, "checks": checks,
            "failures": [name for name, passed in checks.items()
                         if not passed],
            "hub_smoke": {key: hub.get(key) for key in (
                "ok", "stage", "error", "error_class", "checks",
                "cleanup", "scope", "run_id")},
            "elapsed_s": round(time.perf_counter() - started, 4),
            "note": "proves Hub-mediated monitoring conduct and "
                    "settlement in a disposable lab; does not prove "
                    "production Hub behavior, live canon intelligence, "
                    "or calibrated coefficients",
            **{key: value for key, value in details.items()
               if key != "checks"}}


if __name__ == "__main__":
    main()
