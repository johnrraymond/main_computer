"""Independent layout oracle for the Byzantine Scheduler MCEL app.

Human-authored expectations, not outputs of the layout planner or
compositor. Authored before the app is admitted or edited further:
operations learned from the BS01 backend, mapped to regions and zones.
Thresholds are modest: catch miscomposition, not aesthetics.
"""
from __future__ import annotations

# Region -> zone ownership, authored independent of any plan.
EXPECTED_REGION_ZONES = {
    "views": "controls",
    "chats": "workspace",
    "obligations": "workspace",
    "findings": "workspace",
    "remedies": "workspace",
    "mark": "workspace",
    "consent": "workspace",
    "validate": "workspace",
    "policy": "workspace",
    "results": "tools",
    "status": "status",
}

# View -> regions that must be visible in that view.
EXPECTED_VIEW_REGIONS = {
    "chats": ("views", "chats", "status"),
    "obligations": ("views", "obligations", "status"),
    "findings": ("views", "findings", "status"),
    "remedies": ("views", "remedies", "mark", "consent", "validate", "status"),
    "policy": ("views", "policy", "status"),
}

# Operation -> region where its intent surface lives.
OPERATION_REGIONS = {
    "list-chats": "chats",
    "list-obligations": "obligations",
    "list-findings": "findings",
    "list-remedies": "remedies",
    "mark": "mark",
    "consent": "consent",
    "validate": "validate",
    "policy": "policy",
}

# Provisional state must be visible wherever chats are shown (AD12);
# findings must show strength and scope, never a bare verdict (AD05).
REQUIRED_ROW_FIELDS = ("title", "detail", "value")


def check_observation(observed_regions, view):
    """Score browser-observed regions against the oracle.

    observed_regions: {region: {"zone": str, "visible": bool}}
    Returns list of failure strings; empty means oracle green.
    """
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

# Runtime zone vocabulary is controls/workspace/tools/status; oracle
# authored in navigator/details vocabulary scored 7 false failures
# against real DOM (2026-12-19). Score check_observation against
# browser-observed regions (zone from closest [data-mcel-zone]),
# plus geometry: visible regions must not overlap each other.
def check_geometry(observed_regions):
    failures=[]
    visible=[(n,o["rect"]) for n,o in observed_regions.items()
             if o.get("visible") and o.get("rect") and n!="application"]
    for i,(n1,r1) in enumerate(visible):
        for n2,r2 in visible[i+1:]:
            ox=min(r1["x"]+r1["w"],r2["x"]+r2["w"])-max(r1["x"],r2["x"])
            oy=min(r1["y"]+r1["h"],r2["y"]+r2["h"])-max(r1["y"],r2["y"])
            if ox>4 and oy>4:
                failures.append(f"{n1} overlaps {n2} by {ox:.0f}x{oy:.0f}")
    return failures
