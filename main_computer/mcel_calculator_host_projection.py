"""Retired legacy host projection; never serve or synthesize an old Calculator."""
from pathlib import Path

def project(repo_root: Path) -> str:
    raise RuntimeError("CALCULATOR_LEGACY_HOST_RETIRED: use the canonical paired Calculator renderer")
