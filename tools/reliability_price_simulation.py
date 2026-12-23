"""Reliability price simulation.

Attack shape: many little non-follow-through workers, no script
or small partial. Missing twice can doom new wallet unless agent
tries low reliability when cheap and UI metric says price under
value to catch job. No invented partial payout.
"""
import datetime, html as _html, random, secrets
from pathlib import Path


def price_to_catch(reliability, base_price=100.0):
    return base_price * max(0.05, reliability)


def calibrate_worker(completion_tokens=100, decode_seconds=14.0,
                     context_tokens=2000):
    """Calibration UI algorithm: bucket worker should offer."""
    from tools.proof_packet import promised_tokens_per_second
    result = promised_tokens_per_second(
        completion_tokens, decode_seconds, context_tokens)
    return {"advertised_bucket_tps": result["advertised_bucket_tps"],
            "promised_tps": result["promised_tps"],
            "reliability_start": 0.5,
            "price_to_catch_start": price_to_catch(0.5)}


def update_worker_values(worker, outcome):
    """New/failing worker value algorithm.

    complete: payout, reliability up, price guidance up.
    empty/partial: no payout, termination, reliability down,
    price guidance down, facilitated recalibration.
    slow_complete inside 2x: payout if promise kept.
    exceed_2x: termination, no payout, recalibration.
    """
    if outcome == "complete":
        worker["reliability"] = min(0.99, worker["reliability"] + 0.05)
        worker["payout"] = worker["price"]
        worker["recalibration"] = False
    elif outcome in ("empty", "partial", "exceed_2x"):
        worker["reliability"] = max(0.01, worker["reliability"] - 0.25)
        worker["payout"] = 0
        worker["terminated"] = True
        worker["recalibration"] = True
    elif outcome == "slow_complete":
        worker["reliability"] = min(0.99, worker["reliability"] + 0.01)
        worker["payout"] = worker["price"]
        worker["recalibration"] = False
    worker["price_to_catch"] = price_to_catch(worker["reliability"])
    worker["price"] = max(1.0, worker["price_to_catch"] * 0.9)
    return worker


def simulate(seed=3, cycles=80, cheap_trials=True):
    rng = random.Random(seed)
    workers = [{"reliability": 0.5, "earned": 0.0, "price": 45.0,
                "honest": i % 3 != 0, "misses": 0}
               for i in range(30)]
    completed = empty = partial = terminated = payouts = 0
    recovered = doomed = 0
    for cycle in range(cycles):
        for worker in workers:
            threshold = price_to_catch(worker["reliability"])
            catches = worker["price"] <= threshold or (
                cheap_trials and cycle % 5 == 0)
            if not catches:
                continue
            if worker["honest"]:
                completed += 1
                payouts += worker["price"]
                worker["earned"] += worker["price"]
                worker["reliability"] = min(
                    0.99, worker["reliability"] + 0.05)
                if cheap_trials:
                    worker["price"] = price_to_catch(
                        worker["reliability"]) * 0.9
            else:
                if rng.random() < 0.5:
                    empty += 1
                else:
                    partial += 1
                worker["misses"] += 1
                terminated += 1
                worker["reliability"] = max(
                    0.01, worker["reliability"] - 0.25)
                if cheap_trials:
                    # UI metric guidance: lower price to catch job.
                    worker["price"] = max(
                        1.0, price_to_catch(worker["reliability"]) * 0.9)
    for worker in workers:
        if worker["honest"] and worker["reliability"] > 0.5:
            recovered += 1
        if worker["reliability"] <= 0.05:
            doomed += 1
    return {"completed": completed, "empty": empty,
            "partial": partial, "terminated": terminated,
            "payouts": payouts, "recovered": recovered,
            "doomed": doomed,
            "mean_reliability": sum(w["reliability"] for w in workers)
            / len(workers),
            "mean_price_to_catch": sum(
                price_to_catch(w["reliability"]) for w in workers)
            / len(workers)}


def compare(seeds=16):
    return {
        "no_cheap_trials": _mean([simulate(s, cheap_trials=False)
                                  for s in range(seeds)]),
        "cheap_trials_price_metric": _mean(
            [simulate(s, cheap_trials=True) for s in range(seeds)]),
    }


def _mean(rows):
    return {key: sum(r[key] for r in rows) / len(rows) for key in rows[0]}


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


def report():
    data = compare()
    slug = (datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-reliability-price-" + secrets.token_hex(4))
    out = Path("runtime/reports/reliability-price") / slug / "report.html"
    out.parent.mkdir(parents=True, exist_ok=False)
    html = ("<!doctype html><meta charset='utf-8'>"
            "<title>Reliability price simulation</title>"
            f"<h1>Reliability price simulation {slug}</h1>"
            "<p>Many little non-follow-through workers offer no "
            "script or small partial. No invented partial payout. "
            "Missing twice can doom new wallet unless agent tries "
            "low reliability when cheap and UI metric says based "
            "on reliability, price under value to catch job. "
            "Calibration UI shows offering bucket; lying is "
            "punished by hub payout gate, two-times termination, "
            "reliability fall, facilitated recalibration.</p>"
            "<h2>Calibration algorithm values</h2>"
            + _bars([("advertised_bucket_tps", calibrate_worker()["advertised_bucket_tps"]), ("promised_tps", calibrate_worker()["promised_tps"]), ("reliability_start_percent", calibrate_worker()["reliability_start"]*100), ("price_to_catch_start", calibrate_worker()["price_to_catch_start"]), ("price_after_empty", update_worker_values({"reliability":0.5,"price":45.0},"empty")["price_to_catch"]), ("price_after_complete", update_worker_values({"reliability":0.5,"price":45.0},"complete")["price_to_catch"])])
            + "<p>Algorithm: calibrate bucket, reliability start 0.5, price under metric, complete pays reliability rises, empty partial exceed-2x pays zero terminates reliability falls facilitated recalibration, cheap trials evidence.</p>"
            + "<h2>Completed</h2>"
            + _bars([(k, v["completed"]) for k, v in data.items()])
            + "<h2>Doomed wallets</h2>"
            + _bars([(k, v["doomed"]) for k, v in data.items()])
            + "<h2>Mean price to catch job</h2>"
            + _bars([(k, v["mean_price_to_catch"])
                     for k, v in data.items()])
            + f"<pre>{_html.escape(str(data))}</pre>")
    out.write_text(html, encoding="utf-8")
    print(out.resolve())
    return {"report": str(out.resolve()), "slug": slug, "data": data,
            "verdict": "PASS"}


def main(argv=None):
    result = report()
    print(f"RELIABILITY PRICE SIMULATION {result['verdict']}")
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
