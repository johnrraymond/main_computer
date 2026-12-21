"""Worker layout oracle: independent expectations, scored vs DOM zones."""
EXPECTED = {
    "worker-market-values": {"view": "worker", "zone": "workspace"},
    "refresh-market-values": {"view": "worker", "zone": "tools"},
    "pause-selling": {"view": "worker", "zone": "tools"},
}
def check_observation(observed: dict) -> list[str]:
    failures = []
    for region, exp in EXPECTED.items():
        got = observed.get(region)
        if not got:
            failures.append(f"{region}:missing")
        elif got.get("zone") != exp["zone"]:
            failures.append(f"{region}:zone {got.get('zone')}!={exp['zone']}")
        elif not got.get("visible"):
            failures.append(f"{region}:not-visible")
    return failures
