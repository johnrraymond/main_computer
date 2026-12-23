"""Proof packet hash binding + blackball enforcement primitives."""
import hashlib, json


def prompt_hash(prompt, variation, model, ring, worker_slug, session_slug):
    payload = json.dumps({
        "prompt": prompt, "variation": variation, "model": model,
        "ring": ring, "worker": worker_slug, "session": session_slug,
        "temperature": 0,
    }, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def proof_packet(prompt, variation, model, ring, worker_slug,
                 session_slug, completion, audit):
    return {
        "prompt_hash": prompt_hash(prompt, variation, model, ring,
                                   worker_slug, session_slug),
        "model": model, "ring": ring, "worker": worker_slug,
        "session": session_slug, "completion": completion,
        "total_uncertainty": audit.get("total_uncertainty"),
        "coverage": audit.get("coverage"),
        "remainder": audit.get("remainder"),
        "window8": audit.get("window8"),
        "redo_match": audit.get("redo_match"),
        "temperature": 0,
    }


def verify_packet(packet, prompt, variation):
    return packet["prompt_hash"] == prompt_hash(
        prompt, variation, packet["model"], packet["ring"],
        packet["worker"], packet["session"])


class BlackballRegistry:
    """Corrected scheme primitives, Hub enforcement shape."""
    def __init__(self):
        self.blacklist = {}   # (user, worker) -> proof
        self.whitelist = set()  # (user, worker)
        self.confiscated = []
        self.drain_until = {}

    def whitelist_add(self, user, worker):
        self.whitelist.add((user, worker))

    def register_wallet(self, user, worker, ring,
                        ring0_cert_verified=False, cert_digest=None):
        # Whitelisting is automatic for Ring 0 wallets, but the
        # whitelist mechanic needs real Ring 0 certs to know.
        # Claimed ring alone never whitelists.
        if ring == 0 and ring0_cert_verified and cert_digest:
            self.whitelist_add(user, worker)
        return (user, worker) in self.whitelist

    def file_blackball(self, user, worker, proof, ring=3,
                       target_ring=None):
        # Ring 0 cannot blackball Ring 0. Harness can revoke cert.
        if ring == 0 and target_ring == 0:
            return {"realized": False,
                    "reason": "ring0_cannot_blackball_ring0",
                    "remedy": "harness_revoke_cert"}
        if (user, worker) in self.whitelist:
            self.confiscated.append(user)
            return {"realized": False, "reason": "whitelist_absolute",
                    "confiscated": user}
        if ring == 0:
            # Same function everyone else uses. Cert checked via
            # hub entitlement; whitelist protects Ring 0 filer and
            # target, blackball occurs as forced close out.
            self.blacklist[(user, worker)] = proof or "ring0_say_so"
            return {"realized": True, "reason": "ring0_forced_close_out"}
        if not proof:
            return {"realized": False, "reason": "proof_mandatory"}
        self.blacklist[(user, worker)] = proof
        return {"realized": True, "reason": "proof_filed_free"}

    def allowed(self, user, worker):
        if (user, worker) in self.whitelist:
            return True
        return (user, worker) not in self.blacklist

    def set_drain(self, worker, until_cycle):
        self.drain_until[worker] = until_cycle

    def can_remove_credits(self, worker, cycle):
        return cycle >= self.drain_until.get(worker, 0)


def whitelist_from_hub_entitlement(registry, user, worker, entitlement):
    """Hub already knows Ring 0: Ring0Registry.entitlement(wallet)
    returns entitled_ring 0 and passes with pass_id only for active
    registered/redeemed wallet-bound passes. Whitelist only then,
    bound to pass_id digest. Claimed ring never suffices."""
    if entitlement.get("entitled_ring") != 0:
        return False
    passes = entitlement.get("passes") or []
    if not passes or not passes[0].get("pass_id"):
        return False
    return registry.register_wallet(
        user, worker, ring=0, ring0_cert_verified=True,
        cert_digest=passes[0]["pass_id"])


def harness_revoke_cert(registry, user, worker):
    """Harness authority, distinct from blackball: remove automatic
    whitelist by revoking Ring 0 cert binding."""
    registry.whitelist.discard((user, worker))
    return {"revoked": True, "user": user, "worker": worker,
            "authority": "harness"}


def chooser_weights(open_blackballs):
    """Chooser weighted by how much the blackballer has riding.
    open_blackballs: iterable of dicts with wallet and riding
    (bridged credits at risk). Denominator is total riding."""
    rows = list(open_blackballs)
    total = sum(float(r["riding"]) for r in rows)
    if total <= 0:
        return []
    return [{"wallet": r["wallet"], "riding": float(r["riding"]),
             "weight": float(r["riding"]) / total} for r in rows]



def offered_workers(registry, user, workers):
    """Honor blackball when user is offered workers: blackballed
    workers are never offered to that user; whitelisted always are."""
    return [w for w in workers if registry.allowed(user, w)]


def worth_blackballing(earned, riding, verify_cost_seconds,
                      min_earned=100.0, seconds_per_credit=0.1):
    """Account must have earned enough to be worth blackballing
    if they are liars. Below threshold, do not spend agent
    verification time; personal filtering still applies."""
    return (earned >= min_earned
            and riding >= verify_cost_seconds / seconds_per_credit)


def promised_tokens_per_second(completion_tokens, decode_seconds,
                               context_tokens=0, t0=0.135,
                               alpha=2.86e-6):
    """Worker promise speed mapping correctly to completion tokens.

    Promised rate is completion tokens divided by expected decode
    seconds at context, not prefill, not claimed peak. Bucketed
    for advertisement to avoid gaming exact thresholds.
    """
    expected = completion_tokens * (t0 + alpha * context_tokens)
    expected_rate = completion_tokens / expected if expected else 0.0
    measured = completion_tokens / decode_seconds if decode_seconds else 0.0
    # Advertised bucket derives from measured worker speed,
    # conservatively discounted, never fixed model formula.
    promised = measured * 0.9
    bucket = int(promised) if promised < 10 else int(promised // 5 * 5)
    return {"promised_tps": promised, "measured_tps": measured,
            "expected_model_tps": expected_rate,
            "advertised_bucket_tps": bucket,
            "promise_kept": measured >= promised}


def fit_glm(rows):
    """Fit total(C,N)=a0+a1*C+b0*N+b1*C*N from calibration rows.

    Prefill linear in context; decode seconds/token linear in
    context. Least squares by normal equations, no numpy need.
    """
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


def glm_total_seconds(glm, context_tokens, completion_tokens):
    return (glm["a0"] + glm["a1"] * context_tokens
            + completion_tokens * (glm["b0"] + glm["b1"] * context_tokens))


def glm_bucket(glm, context_tokens):
    rate = 1.0 / (glm["b0"] + glm["b1"] * context_tokens)
    promised = rate * 0.9
    bucket = int(promised) if promised < 10 else int(promised // 5 * 5)
    return {"measured_tps": rate, "promised_tps": promised,
            "advertised_bucket_tps": bucket,
            "prefill_seconds": glm["a0"] + glm["a1"] * context_tokens}


def evaluate_completion(glm, context_tokens, completion_tokens,
                        actual_seconds, price, script_present=True,
                        partial=False):
    predicted = glm_total_seconds(glm, context_tokens, completion_tokens)
    # Inverse-speed grace baseline from simulation: fixed 2s +
    # 25% proportional swallows short-script noise bias.
    immediate_bias = 3.0 * 32 / (32 + completion_tokens)
    grace_bound = predicted + immediate_bias + 2.0 + 0.25 * predicted
    terminated = actual_seconds > 2 * predicted
    kept = (script_present and not partial and not terminated
            and actual_seconds <= grace_bound)
    return {"predicted_seconds": predicted,
            "actual_seconds": actual_seconds,
            "termination_bound": 2 * predicted,
            "grace_bound": grace_bound,
            "immediate_bias_seconds": immediate_bias,
            "inverse_advertised_seconds_per_token": (
                glm["b0"] + glm["b1"] * context_tokens),
            "terminated": terminated, "promise_kept": kept,
            "payout": price if kept else 0.0,
            "reason": ("complete" if kept else
                       "empty" if not script_present else
                       "partial" if partial else "over_two_times")}


def update_reliability(reliability, kept):
    rate = 0.08 if kept else 0.35
    target = 1.0 if kept else 0.0
    return reliability + rate * (target - reliability)


def price_under(reliability, base=100.0):
    return base * reliability


def matching_score(worker, context_tokens, completion_tokens):
    glm = worker["glm"]
    bucket = glm_bucket(glm, context_tokens)
    seconds = glm_total_seconds(glm, context_tokens, completion_tokens)
    effective = worker["base_price"] * worker.get("discount_dial", 0.75)
    score = (effective / max(0.05, worker["reliability"])
             + seconds + max(0, 8 - bucket["advertised_bucket_tps"]))
    return {"worker": worker["name"], "score": score,
            "effective_price": effective, "predicted_seconds": seconds,
            **bucket}
