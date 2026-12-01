"""Report the permanent canonical Worker cutover (no legacy rollback)."""
from __future__ import annotations
import argparse
from main_computer.mcel_worker_application import ROOT, render_worker_page


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("promote", "rollback", "status"))
    args = parser.parse_args(argv)
    if args.action == "rollback":
        print("WORKER_CANONICAL_ROUTE REFUSED legacy implementation retired")
        return 2
    if args.action == "promote":
        page = render_worker_page(ROOT, canonical=True)
        if 'data-mcel-worker-phase="promoted"' not in page:
            return 2
    print("WORKER_CANONICAL_ROUTE PROMOTED permanent backend-unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
