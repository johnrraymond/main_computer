"""Script-conversion smoke test for the standard compute entropy device.

Every human input is a script. Inference converts that script through the
rainbow table inside a language (the model weights) by a measurable amount.
This smoke test superimposes one actor as requester, worker, and auditor:

* requester funds script-conversion jobs in credits;
* honest worker converts each script and is paid after a challenge window
  during which earnings are held as collateral;
* cheater returns a fake conversion (quantized/substituted output);
* auditor randomly samples jobs and replays the conversion; a mismatch
  slashes the cheater's held earnings to the Reserve.

Each job meters its components (prefill, decode, KV footprint, batch share,
GPU-seconds, energy, audit overhead) so cost maps to compute component by
component: cost = sum(measured quantity * standard coefficient).
Network temperature is verified standard units settled per window: a hotter
network has more compute entropy in it.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter
from dataclasses import dataclass, field

COEFFICIENTS = {
    "prefill_token": 0.002,
    "decode_token": 0.010,
    "kv_kib": 0.0005,
    "gpu_second": 0.050,
    "energy_wh": 0.020,
    "audit_replay": 0.010,
}


def script_entropy_bits(script: str) -> float:
    """Shannon entropy of the script's character distribution, in bits."""
    if not script:
        return 0.0
    counts = Counter(script)
    n = len(script)
    return -sum((c / n) * math.log2(c / n) for c in counts.values()) * n


def convert(script: str, *, honest: bool = True) -> str:
    """Traverse the language rainbow table; cheaters traverse a fake one."""
    material = ("real:" if honest else "quantized-fake:") + script
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


@dataclass
class JobMeter:
    script: str
    prefill_tokens: int
    decode_tokens: int
    kv_kib: float
    gpu_seconds: float
    energy_wh: float
    audited: bool = False

    def components(self) -> dict[str, float]:
        return {
            "prefill_token": self.prefill_tokens,
            "decode_token": self.decode_tokens,
            "kv_kib": self.kv_kib,
            "gpu_second": self.gpu_seconds,
            "energy_wh": self.energy_wh,
            "audit_replay": 1 if self.audited else 0,
        }

    def cost_credits(self) -> float:
        return sum(qty * COEFFICIENTS[name] for name, qty in self.components().items())

    def standard_units(self) -> float:
        """Verified compute entropy contributed if the job settles."""
        return script_entropy_bits(self.script) / 100.0 + self.decode_tokens / 10.0


@dataclass
class SmokeResult:
    balances: dict[str, float] = field(default_factory=dict)
    audits: int = 0
    cheater_caught_at: int | None = None
    settled_units: float = 0.0
    jobs_settled: int = 0

    @property
    def network_temperature(self) -> float:
        """Verified standard units settled in the window."""
        return self.settled_units


def run_smoke(*, jobs: int = 100, audit_rate: float = 0.05, seed: int = 42) -> SmokeResult:
    rng = random.Random(seed)
    result = SmokeResult(
        balances={"requester": 10000.0, "muse-worker": 0.0, "cheater": 0.0, "reserve": 0.0}
    )
    scripts = [f"script-{i}: keep the machines running hot" for i in range(jobs)]

    def run_worker(worker: str, honest: bool) -> None:
        for i, script in enumerate(scripts):
            meter = JobMeter(
                script=script,
                prefill_tokens=max(1, len(script) // 4),
                decode_tokens=32,
                kv_kib=64.0,
                gpu_seconds=0.25,
                energy_wh=0.05,
            )
            output = convert(script, honest=honest)
            held = meter.cost_credits()  # earnings held as collateral
            result.balances["requester"] -= held
            if rng.random() < audit_rate:
                meter.audited = True
                result.audits += 1
                if output != convert(script, honest=True):
                    result.balances["reserve"] += held
                    if worker == "cheater" and result.cheater_caught_at is None:
                        result.cheater_caught_at = i
                    return  # slashed and removed
            result.balances[worker] += held
            result.settled_units += meter.standard_units()
            result.jobs_settled += 1

    run_worker("muse-worker", honest=True)
    run_worker("cheater", honest=False)
    return result


def main() -> None:
    result = run_smoke()
    print(json.dumps({
        "balances": {k: round(v, 4) for k, v in result.balances.items()},
        "audits": result.audits,
        "cheater_caught_at": result.cheater_caught_at,
        "jobs_settled": result.jobs_settled,
        "network_temperature_units": round(result.network_temperature, 4),
        "status": "SMOKE_OK" if result.cheater_caught_at is not None else "SMOKE_FAIL",
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
