"""Independent layout oracle for the Pantry MCEL app.

Human-authored expectations, not planner/compositor outputs. Operations
mapped to regions and zones before admission. Modest thresholds: catch
miscomposition, not aesthetics.
"""
from __future__ import annotations

EXPECTED_REGION_ZONES = {
    "views": "navigator",
    "inventory": "workspace",
    "shopping": "workspace",
    "expiring": "details",
    "add": "tools",
    "adjust": "tools",
    "settings": "tools",
    "results": "details",
    "status": "status",
}

EXPECTED_VIEW_REGIONS = {
    "inventory": ("views", "inventory", "add", "adjust", "status"),
    "shopping": ("views", "shopping", "status"),
    "expiring": ("views", "expiring", "status"),
    "settings": ("views", "settings", "status"),
}

OPERATION_REGIONS = {
    "list-items": "inventory",
    "shopping-list": "shopping",
    "expiring": "expiring",
    "add-item": "add",
    "adjust": "adjust",
    "settings": "settings",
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
