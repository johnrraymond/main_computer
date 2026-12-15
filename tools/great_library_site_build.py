"""Build the two existing React applications for a pinned local persistent deployment.

No service lifecycle or credentials are managed here. No CRA development server.
"""
from __future__ import annotations
import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path


def build(root: Path, deployment: str):
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", deployment):
        raise ValueError("Expected the observed persistent deployment UUID")
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js required")
    roots = [root / "react-frontend", root / "react-dashboard-main"]
    for site in roots:
        if not (site / "node_modules/react-scripts/scripts/build.js").is_file():
            raise RuntimeError(f"Install dependencies first in {site}")
    scope = {"runtime_id": "great-library", "deployment_id": deployment, "network_scope": "local-persistent"}
    for site in roots:
        # Remove stale release markers before building either artifact.
        (site / "build/glr-release.json").unlink(missing_ok=True)
    for site in roots:
        env = {k: v for k, v in os.environ.items() if not k.startswith("REACT_APP_") and k not in {"BUILD_PATH", "NODE_ENV", "DISABLE_ESLINT_PLUGIN", "ESLINT_NO_DEV_ERRORS", "TSC_COMPILE_ON_ERROR"}}
        env.update(PUBLIC_URL="/", CI="false", GENERATE_SOURCEMAP="false", BUILD_PATH="build",
                   REACT_APP_GLR_AUTHOR="1", REACT_APP_GLR_COMMERCE="0",
                   REACT_APP_GLR_NETWORK_SCOPE="local-persistent", REACT_APP_GLR_DEPLOYMENT=deployment,
                   REACT_APP_GLR_PUBLIC_ORIGIN="http://127.0.0.1:8780", REACT_APP_GLR_AUTHOR_ORIGIN="http://127.0.0.1:8781")
        if "--openssl-legacy-provider" not in env.get("NODE_OPTIONS", ""):
            env["NODE_OPTIONS"] = (env.get("NODE_OPTIONS", "") + " --openssl-legacy-provider").strip()
        print(f"GLR06F build {site.name}", flush=True)
        subprocess.run([node, str(site / "node_modules/react-scripts/scripts/build.js")], cwd=site, env=env, check=True)
        if not (site / "build/index.html").is_file():
            raise RuntimeError(f"Missing production artifact: {site}")
    for site in roots:
        (site / "build/glr-release.json").write_text(json.dumps(scope), encoding="utf-8")
    print("GLR06F PASS_PRODUCTION_ARTIFACTS", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--deployment", required=True)
    p.add_argument("--source-root", type=Path, help="Explicit independent Great Library source checkout; defaults to the registered runtime's repository")
    args = p.parse_args()
    from tools.great_library_source import source_checkout
    try:
        checkout, _ = source_checkout(Path(__file__).resolve().parents[1], source_root=args.source_root)
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    print(f"GLR06F source checkout {checkout}", flush=True)
    build(checkout, args.deployment)


if __name__ == "__main__":
    main()
