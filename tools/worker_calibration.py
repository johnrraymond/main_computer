"""Real worker calibration.

Bounded setup run: one shared model runtime, representative
prompts, completion tokens and decode seconds measured,
advertised bucket derived, reliability start, price-to-catch,
slug HTML report with graphs. Calibration UI shows what worker
should offer; lying punished by hub, not physically prevented.
"""
import argparse, datetime, html as _html, json, secrets, time
from pathlib import Path
from tools.proof_packet import promised_tokens_per_second
from tools.reliability_price_simulation import calibrate_worker, price_to_catch


def calibrate(runtime=None, model="qwen4:35b-a3b-q4_K_M", fake=False, progress=None):
    rows = []
    prompts = [
        "Write the math phrase for this: add 1 to 6. Answer with only the phrase, like: 6 + 1 = 7",
        "Write the math phrase for this: add 1 to 87. Answer with only the phrase, like: 87 + 1 = 88",
        "Write the math phrase for this: add 1 to 71. Answer with only the phrase, like: 71 + 1 = 72",
    ]
    windows = [0, 1000, 2000, 4000, 8000, 16000]
    # Separate prefill from decode by slope: total time at two
    # completion lengths, intercept is prefill, slope decode.
    def separate(short_tokens, short_seconds, long_tokens, long_seconds):
        decode = ((long_seconds - short_seconds)
                  / max(1, long_tokens - short_tokens))
        prefill = max(0.0, short_seconds - decode * short_tokens)
        return prefill, 1.0 / decode if decode > 0 else 0.0
    if fake:
        for ctx in windows:
            rate = 1.0 / (0.232 + 2.86e-6 * ctx)
            prefill, decode_rate = separate(
                20, ctx * 0.003 + 20 / rate,
                100, ctx * 0.003 + 100 / rate)
            rows.append({"prompt": prompts[0], "completion_tokens": 100,
                         "decode_seconds": 100 / decode_rate,
                         "prefill_seconds": prefill,
                         "context_tokens": ctx, "text": "fake",
                         "measured_tps": decode_rate})
            if progress: progress(
                f"measured context {ctx}", windows.index(ctx)+1,
                len(windows)+1,
                {"contextTokens": ctx, "measuredTps": decode_rate,
                 "prefillSeconds": prefill})
    else:
        if runtime is None:
            from tools.wec_guest import default_runtime
            runtime = default_runtime(model_tag=model)
        try:
            if progress: progress("loading model / warmup discarded", 0, len(windows)+1)
            # Warmup discarded.
            try:
                runtime.generate(prompts[0], think=False)
            except TypeError:
                runtime.generate(prompts[0])
            for index, ctx in enumerate(windows):
                if progress: progress(f"measuring context {ctx}", index, len(windows)+1)
                prompt = (("word " * max(0, ctx // 2))
                          + "Repeat this phrase 10 times: "
                          "6 + 1 = 7. Answer with only repeats.")
                start = time.monotonic()
                try:
                    gen = runtime.generate(prompt, think=False, cache_prompt=False)
                except TypeError:
                    gen = runtime.generate(prompt)
                elapsed = time.monotonic() - start
                if not gen.get("decode_seconds"):
                    raise RuntimeError(
                        "calibration timings missing: predicted_ms absent")
                completion = gen.get("completion_ids") or gen.get("text", "")
                tokens = (len(completion) if isinstance(completion, list)
                          else max(1, len(str(completion).split())))
                decode_rate = gen.get("predicted_tps") or (
                    tokens / gen["decode_seconds"])
                rows.append({
                    "prompt": f"context {ctx} calibration",
                    "completion_tokens": tokens,
                    "decode_seconds": gen["decode_seconds"],
                    "prefill_seconds": gen.get("prefill_seconds", 0),
                    "total_seconds_long": elapsed,
                    "context_tokens": ctx,
                    "text": gen.get("text", ""),
                    "measured_tps": decode_rate})
                if progress: progress(
                    f"measured context {ctx}", index+1, len(windows)+1,
                    {"contextTokens": ctx, "measuredTps": decode_rate,
                     "prefillSeconds": gen.get("prefill_seconds", 0)})
            if progress: progress("fitting GLM / writing report", len(windows), len(windows)+1)
        finally:
            runtime.close()
    total_tokens = sum(r["completion_tokens"] for r in rows)
    total_seconds = sum(r["decode_seconds"] for r in rows)
    context = int(sum(r["context_tokens"] for r in rows) / len(rows))
    promise = promised_tokens_per_second(
        total_tokens, total_seconds, context)
    algorithm = calibrate_worker(total_tokens, total_seconds, context)
    return {"model": model, "fake": fake, "rows": rows,
            "completion_tokens": total_tokens,
            "decode_seconds": total_seconds,
            "measured_tps": total_tokens / total_seconds if total_seconds else 0,
            **promise, **algorithm,
            "price_to_catch": price_to_catch(0.5),
            "curve": [{"context_tokens": r["context_tokens"],
                       "measured_tps": r.get("measured_tps", 0),
                       "promised_tps": r.get("measured_tps", 0) * 0.9,
                       "advertised_bucket_tps": int(r.get("measured_tps", 0) * 0.9) if r.get("measured_tps", 0) * 0.9 < 10 else int(r.get("measured_tps", 0) * 0.9 // 5 * 5)}
                      for r in rows]}


def _bars(pairs):
    peak = max((v for _, v in pairs), default=1) or 1
    parts = [f"<svg width='950' height='{22*len(pairs)+34}' "
             "style='background:#fff;border:1px solid #888'>"]
    for frac in (0.0, 0.5, 1.0):
        x = 420 + int(420 * frac)
        parts.append(f"<text x='{x}' y='12' font-size='11' "
                     f"text-anchor='middle'>{peak*frac:.1f}</text>")
    for i, (label, value) in enumerate(pairs):
        w = max(2, int(420 * value / peak)); y = 22 + i * 22
        parts.append(f"<text x='4' y='{y+13}' font-size='12'>"
                     f"{_html.escape(label)}</text>")
        parts.append(f"<rect x='420' y='{y}' width='{w}' height='15' "
                     "fill='#2e7d32'/>")
        parts.append(f"<text x='{426+w}' y='{y+13}' font-size='12'>"
                     f"{value:.2f}</text>")
    parts.append("</svg>")
    return "\n".join(parts)


def report(result):
    slug = (datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-worker-calibration-" + secrets.token_hex(4))
    out = Path("runtime/reports/worker-calibration") / slug / "report.html"
    out.parent.mkdir(parents=True, exist_ok=False)
    label = "FAKE calibration, labeled fake. " if result["fake"] else ""
    html = ("<!doctype html><meta charset='utf-8'>"
            "<title>Worker calibration</title>"
            f"<h1>Worker calibration {slug}</h1>"
            f"<p>{label}Calibration UI shows what worker should "
            "offer: advertised bucket from completion tokens per "
            "second at context, reliability start 0.5, price under "
            "metric to catch job. Lying punished by hub payout "
            "gate, two-times termination, reliability fall, "
            "facilitated recalibration.</p>"
            "<h2>Calibration values</h2>"
            + _bars([
                ("measured_tps", result["measured_tps"]),
                ("promised_tps", result["promised_tps"]),
                ("advertised_bucket_tps",
                 result["advertised_bucket_tps"]),
                ("reliability_start_percent", 50),
                ("price_to_catch", result["price_to_catch"]),
                ("completion_tokens", result["completion_tokens"]),
                ("decode_seconds", result["decode_seconds"]),
            ])
            + "<h2>Measured curve full windows</h2>"
            + _bars([(str(r["context_tokens"]), r["measured_tps"])
                     for r in result.get("curve", [])])
            + f"<pre>{_html.escape(json.dumps(result, indent=2))}</pre>")
    out.write_text(html, encoding="utf-8")
    print(out.resolve())
    rates = [r["measured_tps"] for r in result.get("curve", [])]
    verdict = "PASS" if rates and all(0 < r < 30 for r in rates) else "FAIL"
    return {"report": str(out.resolve()), "slug": slug,
            "result": result, "verdict": verdict}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen4:35b-a3b-q4_K_M")
    parser.add_argument("--fake", action="store_true",
                        help="deterministic fake calibration, labeled fake")
    args = parser.parse_args(argv)
    result = report(calibrate(model=args.model, fake=args.fake))
    print(json.dumps(result, indent=2))
    print(f"WORKER CALIBRATION {result['verdict']}")
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
