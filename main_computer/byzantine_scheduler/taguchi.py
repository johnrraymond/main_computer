"""BS01J Taguchi screening over deterministic fixture responses.

L27 orthogonal array (3-level factors) via Z3 linear construction.
Correctness qualification is separate; this ranks main effects only.
Confirmation corners and held-out packages required before presets (AD11).
"""
from __future__ import annotations

FACTORS = {
    "chats": (2, 6, 12), "monitor_workers": (1, 2, 4),
    "coverage_pct": (25, 50, 100), "check_scope": ("targeted", "final", "full"),
    "priority_burst": (1, 3, 5), "suspicion_promotion": ("low", "med", "high"),
    "window_days": (1, 7, 30), "budget": ("low", "med", "high"),
}
_SCOPE_COST = {"targeted": 5, "final": 17, "full": 20}
_BUDGET = {"low": 50, "med": 100, "high": 200}


def l27_rows(factors=FACTORS):
    names = list(factors)
    rows = []
    for a in range(3):
        for b in range(3):
            for c in range(3):
                cols = [a, b, c, (a + b) % 3, (a + 2 * b) % 3,
                        (a + c) % 3, (b + c) % 3, (a + b + c) % 3]
                rows.append({name: factors[name][cols[i]]
                             for i, name in enumerate(names)})
    return rows


def simulate(row):
    """Deterministic fixture response model; not live measurement."""
    arrival = row["chats"] / 151.3
    service = row["monitor_workers"] / (_SCOPE_COST[row["check_scope"]] * 1.31)
    coverage = row["coverage_pct"] / 100
    utilization = arrival * coverage / service if service else 9.9
    lag = _SCOPE_COST[row["check_scope"]] * 1.31 * (1 + max(0.0, utilization - 0.8) * 5)
    exposure = row["chats"] * (1 - coverage) + max(0.0, utilization - 1) * 10
    cost = min(_BUDGET[row["budget"]],
               row["chats"] * coverage * _SCOPE_COST[row["check_scope"]])
    return {"utilization_milli": int(utilization * 1000),
            "lag_seconds": int(lag), "exposure_milli": int(exposure * 1000),
            "validation_cost": int(cost),
            "queue_stable": utilization < 1.0}


def screen(factors=FACTORS):
    rows = l27_rows(factors)
    results = [simulate(r) for r in rows]
    effects = {}
    for name, levels in factors.items():
        means = []
        for level in levels:
            vals = [res["lag_seconds"] for r, res in zip(rows, results)
                    if r[name] == level]
            means.append(sum(vals) // len(vals))
        effects[name] = {"level_mean_lag": means,
                         "range": max(means) - min(means)}
    ranking = sorted(effects, key=lambda n: -effects[n]["range"])
    return {"runs": len(rows), "effects": effects, "ranking": ranking,
            "stable_runs": sum(1 for r in results if r["queue_stable"]),
            "note": "main effects only; confirmation corners + held-out required"}
