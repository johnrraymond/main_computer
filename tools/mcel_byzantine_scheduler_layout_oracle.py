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


# Head-mount expectations: how the app variant sits in the agent-smoke
# shell. Authored from the settled shell grammar (Agent Live shell,
# Bastion RAG accordions, destination-vs-subchoice nav), independent of
# the head implementation. Scored by tools/layout_irregularity.py.
HEAD_MOUNT = {
    # Exactly one nav destination pressed, and it is the Scheduler.
    "pressed_destinations": ["ba-scheduler-open"],
    # Canon subchoices never appear in nav; three radios in workspace.
    "canon_mode_controls_in_nav": 0,
    "canon_mode_radios_in_workspace": 3,
    # Scheduler pane visible by default, RAG page hidden.
    "scheduler_visible": True,
    "rag_visible": False,
    # Toolbar carries the four remedy actions in legal order.
    "toolbar_actions": ["mark", "validate", "consent", "regenerate"],
    # Conversation rows render as Bastion RAG accordions, newest open.
    "min_conversation_rows": 3,
    "open_rows": 1,
    # MCEL workspace embedded below conversation, composer at bottom.
    "embedded_app_src_suffix": "/scheduler-app",
    "composer_visible": True,
    "workspace_fold_present": True,
    # No hand-rolled inline style on shell surfaces.
    "inline_style_surfaces": [],
}


def check_head_mount(observed):
    """Score a head-mount observation against HEAD_MOUNT.

    observed: dict with the HEAD_MOUNT keys. Returns failure strings;
    empty means the mount matches the authored shell grammar.
    """
    failures = []
    for key, expected in HEAD_MOUNT.items():
        actual = observed.get(key)
        if key == "min_conversation_rows":
            if not isinstance(actual, int) or actual < expected:
                failures.append(f"head-mount {key}: {actual!r} < {expected}")
        elif key == "embedded_app_src_suffix":
            if not str(actual or "").endswith(expected):
                failures.append(f"head-mount {key}: {actual!r} !endswith {expected}")
        elif actual != expected:
            failures.append(f"head-mount {key}: {actual!r} != {expected!r}")
    return failures
