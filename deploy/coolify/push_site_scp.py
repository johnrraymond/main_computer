#!/usr/bin/env python
"""Retired transport. Web Studio remote publication uses Mother Coolify API only."""
import sys

def transfer(*args, **kwargs):
    raise ValueError("SSH/SCP publication retired; use the canonical Coolify API publisher")

if __name__ == "__main__":
    print("SSH/SCP publication retired; use the canonical Coolify API publisher", file=sys.stderr)
    raise SystemExit(2)
