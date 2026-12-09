"""QWEN4-01: bounded local inference and Main Computer provider smoke.

No model pulls, production configuration changes, shell tool execution, or
automatic eviction. The Ollama service controls placement and residency.
"""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import threading
import time
import traceback
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import uuid

from main_computer.models import ChatMessage
from main_computer.providers.ollama import OllamaProvider
from tools.mcel_calculator_live_ollama_smoke import run_live_calculator_smoke

ROOT = Path(__file__).resolve().parents[1]
MODEL = "qwen4:35b-a3b-q4_K_M"
GIB = 1024**3
TOOL = {"type": "function", "function": {"name": "lookup_smoke_receipt",
    "description": "Return the opaque receipt for a smoke-test ticket.",
    "parameters": {"type": "object", "properties": {"ticket": {"type": "string"}},
                   "required": ["ticket"], "additionalProperties": False}}}


def api(base, path, payload=None, timeout=15):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(base + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as response:
            obj = json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"HTTP {exc.code} {path}: {exc.read().decode(errors='replace')}") from exc
    if not isinstance(obj, dict) or obj.get("error"):
        raise RuntimeError(f"Unexpected {path} response: {obj!r}")
    return obj


def host_memory():
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("total", "available", "page_total",
                "page_available", "virtual_total", "virtual_available", "extended")]
        mem = MEMORYSTATUSEX()
        mem.length = ctypes.sizeof(mem)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            raise OSError("GlobalMemoryStatusEx failed")
        return {"total_bytes": mem.total, "available_bytes": mem.available}
    if Path("/proc/meminfo").exists():
        values = {line.split(":", 1)[0]: int(line.split()[1])*1024
                  for line in Path("/proc/meminfo").read_text().splitlines()
                  if line.startswith(("MemTotal:", "MemAvailable:"))}
        return {"total_bytes": values["MemTotal"], "available_bytes": values["MemAvailable"]}
    raise RuntimeError("Host memory probe unsupported on this platform")


def resources():
    result = {"utc": datetime.now(timezone.utc).isoformat()}
    try:
        result.update(host_memory())
    except Exception as exc:
        result["memory_error"] = str(exc)
    exe = shutil.which("nvidia-smi")
    if exe:
        try:
            p = subprocess.run([exe, "--query-gpu=index,name,memory.total,memory.used,utilization.gpu",
                "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
            result["nvidia_smi"] = {"exit": p.returncode, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()}
            if p.returncode == 0:
                result["gpus"] = [dict(index=int(a), name=b.strip(), total_mib=int(c), used_mib=int(d),
                                        utilization_pct=int(e)) for a,b,c,d,e in
                                  (line.split(",") for line in p.stdout.splitlines() if line.strip())]
        except Exception as exc:
            result["gpu_error"] = str(exc)
    else:
        result["gpu_error"] = "nvidia-smi not found; GPU usage unverified"
    return result


class Sampler:
    def __init__(self):
        self.samples = []
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, daemon=True)

    def loop(self):
        while not self.stop.is_set():
            self.samples.append(resources())
            if len(self.samples) % 5 == 1:
                print("QWEN4 RESOURCE", json.dumps(summarize(self.samples)), flush=True)
            self.stop.wait(2)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(timeout=7)


def summarize(samples):
    mem = [s["available_bytes"] for s in samples if "available_bytes" in s]
    peaks = {}
    for sample in samples:
        for gpu in sample.get("gpus", []):
            i = str(gpu["index"])
            peaks[i] = max(peaks.get(i, 0), gpu["used_mib"])
    return {"samples": len(samples), "min_available_ram_gib": round(min(mem)/GIB, 2) if mem else None,
            "peak_device_used_vram_mib": peaks}


class MeasuredProvider(OllamaProvider):
    """Retain the actual terminal stream counters even beyond the provider's preview cap."""
    def _diagnostic_model_io_log(self, label, payload, **metadata):
        if label == "ollama model parsed stream object" and isinstance(payload, dict) and payload.get("done") is True:
            self.terminal = payload.copy()
        if label == "ollama model raw stream line" and self.diagnostic_log_file:
            with Path(self.diagnostic_log_file).with_name("raw_stream.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps({"call": len(self.measurements), "raw": payload}, ensure_ascii=True)+"\n")
        super()._diagnostic_model_io_log(label, payload, **metadata)

    def _chat_streaming(self, *args, **kwargs):
        self.terminal = {}
        started = time.monotonic()
        entry = {"model": self.model}
        self.measurements.append(entry)
        try:
            response = super()._chat_streaming(*args, **kwargs)
            entry.update(content=response.content, done_reason=response.metadata.get("done_reason"),
                         first_output_ms=response.metadata.get("first_output_ms"),
                         tool_calls=response.metadata.get("tool_calls"))
            return response
        except Exception as exc:
            entry.update(error=f"{type(exc).__name__}: {exc}",
                         fault=getattr(exc, "terminal_fault_type", None),
                         partial_content=getattr(exc, "partial_content", None))
            raise
        finally:
            entry["wall_s"] = round(time.monotonic()-started, 3)
            for key in ("total_duration", "load_duration", "prompt_eval_count", "prompt_eval_duration",
                        "eval_count", "eval_duration", "done_reason"):
                if key in self.terminal:
                    entry[key] = self.terminal[key]
            for prefix in ("prompt_eval", "eval"):
                n, ns = entry.get(prefix+"_count"), entry.get(prefix+"_duration")
                if isinstance(n, (int,float)) and isinstance(ns, (int,float)) and ns > 0:
                    entry[prefix+"_tokens_per_s"] = round(n*1e9/ns, 2)
            print("QWEN4 CALL", json.dumps(entry, ensure_ascii=True), flush=True)


def check(expected, observed):
    return {"status": "PASS" if type(observed) is type(expected) and observed == expected else "FAIL",
            "expected": expected, "observed": observed}


def text_probe(provider, prompt, expected, structured=False):
    response = provider.chat([ChatMessage("user", prompt)])
    observed = response.content.strip()
    if structured:
        try:
            observed = json.loads(observed)
        except ValueError:
            pass
        # JSON equality alone would let True compare equal to 1.
        if isinstance(observed, dict) and type(observed.get("answer")) is not int:
            return {"status": "FAIL", "expected": expected, "observed": observed}
    result = check(expected, observed)
    if response.metadata.get("done_reason") == "length":
        result.update(status="FAIL", error="Generation terminated at token limit")
    return result


def native_probe(provider, ticket, secret):
    messages = [{"role": "user", "content": f"Call lookup_smoke_receipt exactly once for ticket {ticket}. "
        "After the tool returns, output only its receipt string, without quotation marks or explanation."}]
    first = provider.chat_with_tools(messages, tools=[TOOL])
    calls = first.metadata.get("tool_calls") or []
    expected = {"name": "lookup_smoke_receipt", "arguments": {"ticket": ticket}}
    actual = calls[0].get("function") if len(calls) == 1 and isinstance(calls[0], dict) else None
    actual = {k: actual.get(k) for k in expected} if isinstance(actual, dict) else actual
    selected = check(expected, actual)
    if selected["status"] != "PASS" or first.content.strip():
        return {"status": "FAIL", "selection": selected, "assistant_text": first.content,
                "observed_calls": calls, "receipt_executed": False}
    # Fixed local fixture; no model-generated commands or real-world effects.
    messages += [{"role": "assistant", "content": "", "tool_calls": calls},
                 {"role": "tool", "tool_name": "lookup_smoke_receipt", "content": json.dumps({"receipt": secret})}]
    final = provider.chat_with_tools(messages, tools=[TOOL])
    result = check(secret, final.content.strip())
    extra = final.metadata.get("tool_calls") or []
    return {"status": "PASS" if result["status"] == "PASS" and not extra and final.metadata.get("done_reason") != "length" else "FAIL",
            "selection": selected, "receipt_executed": True, "final": result, "unexpected_calls": extra}


def execute(args, report_dir):
    report = {"schema": "mc.qwen4.local-smoke.v1", "status": "BLOCKED", "model": args.model,
              "platform": platform.platform(), "base_url": args.base_url, "options": {"num_ctx": args.context,
              "num_predict": 128, "temperature": 0, "seed": 42}, "checks": {}, "calls": [],
              "report": str(report_dir/"report.json"), "production_configuration_changed": False}
    checks = report["checks"]
    def record(name, result):
        checks[name] = result
        print("QWEN4", name, json.dumps(result, ensure_ascii=True), flush=True)
        save()
    def save():
        (report_dir/"report.json").write_text(json.dumps(report, indent=2, ensure_ascii=True, default=str)+"\n", encoding="utf-8")
    def step(name, fn):
        print("QWEN4 START", name, flush=True)
        try:
            record(name, fn())
        except Exception as exc:
            record(name, {"status": "FAIL", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()})
        return checks[name]["status"] == "PASS"
    save()
    try:
        report["host_before"] = resources()
        report["ollama_version"] = api(args.base_url, "/api/version")
        tags = api(args.base_url, "/api/tags").get("models", [])
        tag = next((m for m in tags if m.get("name") == args.model or m.get("model") == args.model), None)
        if not tag:
            raise RuntimeError(f"Model not installed: {args.model}. Run ollama pull {args.model}")
        report["installed_model"] = tag
        resident = api(args.base_url, "/api/ps").get("models", [])
        report["resident_before"] = resident
        foreign = [m for m in resident if args.model not in (m.get("name"),m.get("model"))]
        if foreign:
            raise RuntimeError("Other Ollama models resident; stop them explicitly before running: " + str([m.get("name") for m in foreign]))
        available = report["host_before"].get("available_bytes")
        minimum = 4 if resident else args.min_free_ram_gib
        if available is None or available < minimum*GIB:
            raise RuntimeError(f"Insufficient verified free host RAM: expected >= {minimum} GiB; observed {None if available is None else round(available/GIB,2)} GiB")
        record("preflight", {"status": "PASS", "available_ram_gib": round(available/GIB,2),
                             "minimum_free_ram_gib": minimum, "installed_size_bytes": tag.get("size")})
    except Exception as exc:
        record("preflight", {"status": "BLOCKED", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()})
        return report
    provider = MeasuredProvider(model=args.model, base_url=args.base_url, timeout_s=args.timeout,
        options=report["options"].copy(), think=False, fallback=False,
        content_stall_watchdog_s=args.timeout, diagnostic_log_file=str(report_dir/"provider.log"),
        diagnostic_label="QWEN4-01", diagnostic_run_id=report_dir.name)
    provider.measurements = report["calls"]
    report["status"] = "FAIL"
    save()
    try:
        with Sampler() as sampler:
            if step("cold_or_resident_generation", lambda: text_probe(provider, "Reply with exactly READY and nothing else.", "READY")):
                try:
                    report["resident_after_load"] = api(args.base_url, "/api/ps")
                    print("QWEN4 PLACEMENT", json.dumps(report["resident_after_load"]), flush=True)
                except Exception as exc:
                    report["placement_error"] = str(exc)
                step("warm_structured_reasoning", lambda: text_probe(provider,
                     "A box holds 17 bolts. Remove 5 and add 3 boxes of 8. Return only JSON with integer key answer, no markdown.",
                     {"answer": 36}, structured=True))
                step("native_tool_roundtrip", lambda: native_probe(provider, "MC-Q4-01", "R-"+uuid.uuid4().hex[:12]))
                def calculator():
                    receipt = run_live_calculator_smoke(provider=provider, repo_root=ROOT)
                    return {"status": "PASS" if receipt.get("passed") is True else "FAIL", "evidence": receipt}
                step("production_calculator", calculator)
        report["resource_samples"] = sampler.samples
        report["resource_summary"] = summarize(sampler.samples)
        expected = ("preflight", "cold_or_resident_generation", "warm_structured_reasoning", "native_tool_roundtrip", "production_calculator")
        for name in expected:
            checks.setdefault(name, {"status": "NOT_RUN"})
        report["status"] = "PASS" if all(checks[n]["status"] == "PASS" for n in expected) else "FAIL"
    finally:
        report["host_after"] = resources()
        save()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--context", type=int, default=4096)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--min-free-ram-gib", type=float, default=38)
    args = parser.parse_args(argv)
    args.base_url = args.base_url.rstrip("/")
    url = urlsplit(args.base_url)
    if url.scheme != "http" or url.hostname not in ("localhost", "127.0.0.1", "::1") or url.username or url.password or url.path or url.query or url.fragment:
        parser.error("Use a loopback Ollama URL, with no path or credentials")
    if not 512 <= args.context <= 8192 or not 10 <= args.timeout <= 1800 or not 8 <= args.min_free_ram_gib <= 128:
        parser.error("context 512..8192; timeout 10..1800; free RAM 8..128 GiB")
    directory = ROOT/"runtime"/"reports"/"qwen4_local_smoke"/uuid.uuid4().hex
    directory.mkdir(parents=True)
    print("QWEN4 REPORT", directory/"report.json", flush=True)
    try:
        report = execute(args, directory)
    except Exception as exc:
        print("QWEN4 HARNESS ERROR", traceback.format_exc(), flush=True)
        (directory/"harness_error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        return 1
    print("QWEN4 RESULT", json.dumps({"status": report["status"], "checks": {k:v["status"] for k,v in report["checks"].items()},
          "resource_summary": report.get("resource_summary"), "report": report["report"]}), flush=True)
    return {"PASS": 0, "BLOCKED": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
