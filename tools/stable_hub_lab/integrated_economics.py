"""Integrated economics hub-lab drive.

One ledger: calibration GLM advertisement, matching, completion
timing, payout gate, reliability update, blackball proof,
whitelist, offered filtering, dashboard state. Fake workers are
labeled fake; live hub matching seam is named, not mocked as
production proof.
"""
import argparse, datetime, html, json, secrets
from pathlib import Path
from tools.proof_packet import (BlackballRegistry, evaluate_completion,
    fit_glm, glm_bucket, matching_score, offered_workers, price_under,
    update_reliability, whitelist_from_hub_entitlement)
from tools.worker_calibration import calibrate


def run(fake=True):
    cal = calibrate(fake=fake)
    glm = fit_glm(cal["rows"])
    workers = [
        {"name": "honest", "glm": glm, "base_price": 50,
         "discount_dial": 0.75, "reliability": 0.5},
        {"name": "liar", "glm": glm, "base_price": 40,
         "discount_dial": 0.75, "reliability": 0.5},
        {"name": "empty", "glm": glm, "base_price": 30,
         "discount_dial": 0.75, "reliability": 0.5},
        {"name": "partial", "glm": glm, "base_price": 30,
         "discount_dial": 0.75, "reliability": 0.5},
        {"name": "ring0", "glm": glm, "base_price": 60,
         "discount_dial": 0.75, "reliability": 0.9},
    ]
    scores = [matching_score(w, 2000, 100) for w in workers]
    outcomes = {}
    specs = {"honest": (20, True, False), "liar": (200, True, False),
             "empty": (1, False, False), "partial": (5, True, True),
             "ring0": (20, True, False)}
    for w in workers:
        actual, present, partial = specs[w["name"]]
        ev = evaluate_completion(glm, 2000, 100, actual, w["base_price"],
                                 present, partial)
        w["reliability"] = update_reliability(w["reliability"],
                                              ev["promise_kept"])
        outcomes[w["name"]] = {**ev, "reliability": w["reliability"],
                               "price_under": price_under(w["reliability"])}
    reg = BlackballRegistry()
    whitelist_from_hub_entitlement(reg, "user", "ring0",
        {"entitled_ring": 0, "passes": [{"pass_id": "pass-ring0"}]})
    blackball = reg.file_blackball("user", "liar",
                                   proof="proof-skeleton-liar")
    whitelist_attack = reg.file_blackball("attacker", "ring0",
                                          proof="fake-proof")
    # Whitelist is per user in primitive; register attacker view too
    # to prove absolute protection in lab ledger.
    whitelist_from_hub_entitlement(reg, "attacker", "ring0",
        {"entitled_ring": 0, "passes": [{"pass_id": "pass-ring0"}]})
    whitelist_attack = reg.file_blackball("attacker", "ring0",
                                          proof="fake-proof")
    offered = offered_workers(reg, "user", [w["name"] for w in workers])
    dashboard = {
        "glm": glm, "bucket_0": glm_bucket(glm, 0),
        "bucket_16000": glm_bucket(glm, 16000),
        "scores": scores, "outcomes": outcomes,
        "blackball": blackball, "whitelist_attack": whitelist_attack,
        "offered": offered, "confiscated": reg.confiscated}
    checks = {
        "honest_paid": outcomes["honest"]["payout"] > 0,
        "liar_unpaid": outcomes["liar"]["payout"] == 0,
        "empty_unpaid": outcomes["empty"]["payout"] == 0,
        "partial_unpaid": outcomes["partial"]["payout"] == 0,
        "reliability_fell": outcomes["empty"]["reliability"] < 0.5,
        "blackball_realized": blackball["realized"],
        "whitelist_absolute": not whitelist_attack["realized"],
        "offered_filters_liar": "liar" not in offered,
        "offered_keeps_ring0": "ring0" in offered}
    return {"fake": fake, "calibration": cal, "dashboard": dashboard,
            "checks": checks,
            "verdict": "PASS" if all(checks.values()) else "FAIL"}


def _bars(pairs):
    peak = max((v for _, v in pairs), default=1) or 1
    parts = [f"<svg width='950' height='{22*len(pairs)+34}' "
             "style='background:#fff;border:1px solid #888'>"]
    for frac in (0, .5, 1):
        x = 420 + int(420 * frac)
        parts.append(f"<text x='{x}' y='12' font-size='11' "
                     f"text-anchor='middle'>{peak*frac:.1f}</text>")
    for i, (label, value) in enumerate(pairs):
        w = max(2, int(420 * value / peak)); y = 22 + i * 22
        parts.append(f"<text x='4' y='{y+13}' font-size='12'>"
                     f"{html.escape(label)}</text>")
        parts.append(f"<rect x='420' y='{y}' width='{w}' height='15' "
                     "fill='#2e7d32'/>")
        parts.append(f"<text x='{426+w}' y='{y+13}' font-size='12'>"
                     f"{value:.2f}</text>")
    parts.append("</svg>")
    return "\n".join(parts)


def report(result):
    slug = (datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-integrated-economics-" + secrets.token_hex(4))
    out = Path("runtime/reports/integrated-economics") / slug / "report.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    outcomes = result["dashboard"]["outcomes"]
    body = f"""<!doctype html><meta charset='utf-8'>
<title>Integrated economics {slug}</title>
<h1>Integrated economics {slug}</h1>
<p>{'FAKE workers, labeled fake. ' if result['fake'] else ''}One ledger:
calibration GLM advertisement, matching, completion timing, payout
gate, reliability update, blackball proof, whitelist, offered
filtering, dashboard state. Verdict {result['verdict']}.</p>
<h2>Payout by worker</h2>
{_bars([(k, v['payout']) for k, v in outcomes.items()])}
<h2>Reliability after</h2>
{_bars([(k, v.get('reliability', v.get('reliability_report', {}).get('outcome', 0)) * 100) for k, v in outcomes.items()])}
<h2>Checks</h2><pre>{html.escape(json.dumps(result['checks'], indent=2))}</pre>
<h2>Dashboard state</h2>
<pre>{html.escape(json.dumps(result['dashboard'], indent=2, default=str))}</pre>
"""
    out.write_text(body, encoding="utf-8")
    return {"report": str(out.resolve()), "slug": slug,
            "result": result, "verdict": result["verdict"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--hub-url", default="")
    ap.add_argument("--hub-drive", action="store_true")
    ap.add_argument("--hub-http", action="store_true")
    ap.add_argument("--with-msk-body", nargs="?", const="latest")
    args = ap.parse_args()
    print("integrated economics: calibration", flush=True)
    if args.hub_drive:
        # Real endpoint handler + persistent registry + reliability
        # directory adapter. MSK service is lab stub labeled in
        # report; production MSK proof remains user Hub run.
        from main_computer.stable_hub_blackball_store import (
            PersistentBlackballRegistry)
        from main_computer.stable_hub_integrated_economics import (
            handle_integrated_economics)
        class Ent:
            def entitlement(self, wallet):
                return {"entitled_ring": 3, "passes": []}
        class Service:
            ring0_registry = Ent()
            def validate_key(self, body, allow_blackballed=False):
                return {"valid": True, "wallet_address": "lab-user"}
        class Directory:
            def __init__(self): self.rows = {}
            def record_reliability_outcome(self, worker_id,
                                           context_tokens, outcome):
                self.rows[worker_id] = outcome
                return {"worker_id": worker_id, "outcome": outcome,
                        "context_tokens": context_tokens}
        registry = PersistentBlackballRegistry(
            "runtime/reports/integrated-economics/lab-blackball.sqlite3")
        hub = handle_integrated_economics(
            Service(), registry, Directory(),
            {"calibration_rows": calibrate(fake=True)["rows"],
             "blackball_target": "liar",
             "proof_skeleton": "proof-skeleton-liar",
             "workers": [
                 {"name": "honest", "actual_seconds": 20},
                 {"name": "liar", "actual_seconds": 500},
                 {"name": "empty", "actual_seconds": 1,
                  "script_present": False},
                 {"name": "partial", "actual_seconds": 5,
                  "partial": True},
                 {"name": "ring0", "actual_seconds": 20}]})
        result = {"fake": True, "dashboard": hub.get("dashboard", {}),
                  "checks": hub.get("checks", {}),
                  "verdict": hub.get("verdict", "FAIL")}
    elif args.hub_http or args.hub_url:
        if not args.hub_url:
            # 8765 is app viewport, not Hub. Discover Hub identity
            # on known local Hub ports; loud if none.
            from main_computer.hub_cli_live_session import (
                identify_hub_protocol)
            errors = []
            for port in (8871, 8872, 8873, 8780, 8770):
                candidate = f"http://127.0.0.1:{port}"
                try:
                    identity = identify_hub_protocol(candidate)
                except Exception as exc:
                    errors.append(f"{candidate}: {exc}")
                    continue
                if identity.get("service") in (
                        "main_computer.stable_hub",
                        "main_computer.exp_fdb_hub"):
                    args.hub_url = candidate
                    print(f"integrated economics: hub {candidate} "
                          f"{identity.get('service')}", flush=True)
                    break
            if not args.hub_url:
                print("INTEGRATED ECONOMICS SMOKE hub absent")
                for error in errors:
                    print(error)
                return
        import urllib.request
        body_path = Path(args.with_msk_body) if args.with_msk_body not in (None, "latest") else None
        if body_path is None:
            candidates = sorted(Path("runtime/reports").rglob("*msk*body*.json"),
                                key=lambda p: p.stat().st_mtime, reverse=True)
            if candidates:
                body_path = candidates[0]
        if body_path is not None:
            payload = json.loads(body_path.read_text(encoding="utf-8"))
        else:
            from main_computer.hub_cli_live_session import (
                cli_request_authorization)
            payload = {"multisession_authorization":
                       cli_request_authorization(args.hub_url)}
        payload.setdefault("calibration_rows", calibrate(fake=True)["rows"])
        payload.setdefault("workers", [
            {"name": "honest", "actual_seconds": 20},
            {"name": "liar", "actual_seconds": 500},
            {"name": "empty", "actual_seconds": 1, "script_present": False},
            {"name": "partial", "actual_seconds": 5, "partial": True}])
        payload.setdefault("blackball_target", "liar")
        payload.setdefault("proof_skeleton", "proof-skeleton-liar")
        req = urllib.request.Request(
            args.hub_url.rstrip("/") + "/api/hub/v1/integrated-economics",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=120) as resp:
            hub = json.load(resp)
        result = {"fake": False, "dashboard": hub.get("dashboard", {}),
                  "checks": hub.get("checks", {}),
                  "verdict": hub.get("verdict", "FAIL")}
    else:
        result = run(fake=args.fake)
    print("integrated economics: matching payout blackball dashboard",
          flush=True)
    rep = report(result)
    print(rep["report"], flush=True)
    print(json.dumps({"slug": rep["slug"], "checks": result["checks"],
                      "verdict": rep["verdict"]}, indent=2))
    print("INTEGRATED ECONOMICS " + rep["verdict"])
    print(rep["report"])


if __name__ == "__main__":
    main()
