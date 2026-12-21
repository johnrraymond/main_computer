"""BS01K user presets: small surface, full control underneath (AD11/AD12)."""
from __future__ import annotations

PRESETS = {
    "paranoid": {"coverage_pct": 100, "check_scope": "full",
                 "window_days": 7, "provisional_visible": True,
                 "hold_authoritative_effects": True,
                 "auto_validation": True, "auto_regeneration": False},
    "standard": {"coverage_pct": 50, "check_scope": "final",
                 "window_days": 7, "provisional_visible": True,
                 "hold_authoritative_effects": True,
                 "auto_validation": True, "auto_regeneration": False},
    "relaxed": {"coverage_pct": 25, "check_scope": "targeted",
                "window_days": 1, "provisional_visible": True,
                "hold_authoritative_effects": True,
                "auto_validation": False, "auto_regeneration": False},
}


def qualify_preset(name, held_out_scenarios):
    """Held-out qualification: preset invariants on unseen scenarios."""
    preset = PRESETS[name]
    failures = []
    if preset["auto_regeneration"]:
        failures.append("auto regeneration forbidden")
    if not preset["provisional_visible"]:
        failures.append("provisional state must be visible (AD12)")
    if not preset["hold_authoritative_effects"]:
        failures.append("authoritative effects must be held")
    for scenario in held_out_scenarios:
        if scenario.get("adverse_evidence") and preset["coverage_pct"] == 0:
            failures.append(f"{scenario['id']}: adverse evidence must be investigated")
    return {"preset": name, "held_out": len(held_out_scenarios),
            "result": "PASS" if not failures else "FAIL", "failures": failures}
