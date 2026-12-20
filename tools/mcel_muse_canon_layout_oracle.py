"""Independent layout oracle for the Muse Canon MCEL app.

Human-authored expectations, not planner/compositor outputs. Operations
mapped to regions and zones before admission. Modest thresholds: catch
miscomposition, not aesthetics.
"""
from __future__ import annotations

EXPECTED_REGION_ZONES = {
    "views": "navigator",
    "conversation": "workspace",
    "checkpoints": "workspace",
    "audit": "details",
    "modes": "tools",
    "key": "tools",
    "run": "tools",
    "results": "details",
    "status": "status",
}

EXPECTED_VIEW_REGIONS = {
    "conversation": ("views", "conversation", "modes", "key", "status"),
    "checkpoints": ("views", "checkpoints", "status"),
    "audit": ("views", "audit", "status"),
    "run": ("views", "run", "status"),
}

OPERATION_REGIONS = {
    "list-items": "conversation",
    "checkpoints-list": "checkpoints",
    "audit": "audit",
    "modes-item": "modes",
    "key": "key",
    "run": "run",
}


def check_observation(observed_regions, view):
    failures = []
    for region, zone in EXPECTED_REGION_ZONES.items():
        obs = observed_regions.get(region)
        if obs is None:
            failures.append(f"{region}: missing")
        elif obs.get("zone") != zone:
            failures.append(f"{region}: zone {obs.get('zone')} != oracle {zone}")
    for region in EXPECTED_VIEW_REGIONS.get(view, ()):
        obs = observed_regions.get(region)
        if not obs or not obs.get("visible"):
            failures.append(f"{region}: not visible in view {view}")
    return failures
