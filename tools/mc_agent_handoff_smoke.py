"""Canonical MCAS qualification controller."""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES = dict(zip("ABCDEFGHIJKLM", (
    "Environment discovery", "Skill installation", "Local inference connectivity",
    "Recipe contract", "Workspace provisioning", "Codex requester",
    "Antigravity requester", "Local worker execution", "Independent verification",
    "Receipt correlation", "Candidate packaging", "Failure handling",
    "Consolidated reporting")))
VALID_STATUS = {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}

def discover_executables():
    """Discover executable files only; do not launch providers."""
    commands = {"codex": ("codex",), "agy": ("agy", "antigravity"),
                "qwen": ("qwen",), "ollama": ("ollama",)}
    patterns = {
        "codex": (("LOCALAPPDATA", "OpenAI/Codex/bin/*/codex.exe"),
                  ("USERPROFILE", ".vscode/extensions/openai.chatgpt-*/bin/windows-x86_64/codex.exe")),
        "agy": (("LOCALAPPDATA", "agy/bin/agy.exe"),),
        "qwen": (("APPDATA", "npm/qwen.cmd"),),
        "ollama": (("LOCALAPPDATA", "Programs/Ollama/ollama.exe"),),
    }
    discovered = {}
    for name, aliases in commands.items():
        found = next((p for alias in aliases if (p := shutil.which(alias))), None)
        if not found:
            for variable, pattern in patterns[name]:
                root = os.environ.get(variable)
                if not root:
                    continue
                matches = sorted(Path(root).glob(pattern), reverse=True)
                found = next((p for p in matches if p.is_file()), None)
                if found:
                    break
        discovered[name] = str(Path(found).resolve()) if found else None
    return discovered


class Campaign:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.run_id = uuid.uuid4().hex
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.folder = self.root / "runtime" / "reports" / "mc-agent-handoff" / f"{stamp}-{self.run_id[:8]}"
        self.folder.mkdir(parents=True, exist_ok=False)
        self.report_path = self.folder / "report.json"
        self.report = {"schema": "mcas-smoke-v1", "run_id": self.run_id,
                       "complete": False, "qualified": False,
                       "stages": {key: {"name": name, "status": "NOT_RUN", "evidence": {}} for key, name in STAGES.items()}}
        self.save()

    def save(self):
        temporary = self.report_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.report, indent=2), encoding="utf-8")
        temporary.replace(self.report_path)

    def record(self, stage, status, evidence=None):
        if stage not in STAGES:
            raise ValueError("Unknown stage")
        if status not in VALID_STATUS:
            raise ValueError("Unknown status")
        self.report["stages"][stage].update(status=status, evidence=evidence or {})
        self.save()
        print(f"MCAS {stage} {status} {STAGES[stage]}", flush=True)

    def environment(self):
        discovered = discover_executables()
        self.record("A", "PASS" if all(discovered.values()) else "BLOCKED", {"executables": discovered, "python": sys.version, "discovery_only": True, "versions_verified": False})

    def skills(self):
        results = {}
        for name in ("mc-requester", "mc-worker"):
            path = self.root / ".agents" / "skills" / name / "SKILL.md"
            if not path.is_file():
                results[name] = {"exists": False}
                continue
            results[name] = {"exists": True, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "native_discovery_verified": False}
        self.record("B", "BLOCKED", {"files": results, "reason": "Native skill discovery and invocation have not been qualified."})

    def unavailable(self, stage):
        self.record(stage, "BLOCKED", {"reason": "Production integration and qualification are not implemented in MCAS01A."})

    def run(self, stages):
        print(f"MCAS REPORT {self.report_path}", flush=True)
        self.report["requested_stages"] = stages
        self.save()
        handlers = {"A": self.environment, "B": self.skills}
        try:
            for stage in stages:
                if stage == "M":
                    continue
                started = time.monotonic()
                try:
                    handler = handlers.get(stage)
                    if handler:
                        handler()
                    else:
                        self.unavailable(stage)
                except Exception as exc:
                    self.record(stage, "FAIL", {"error": str(exc), "type": type(exc).__name__})
                self.report["stages"][stage]["elapsed_seconds"] = round(time.monotonic() - started, 6)
                self.save()
            self.record("M", "PASS", {"report_path": str(self.report_path)})
            self.report["complete"] = True
        finally:
            self.report["qualified"] = self.report["complete"] and all(item["status"] == "PASS" for item in self.report["stages"].values())
            self.save()
            print(f"MCAS REPORT {self.report_path}", flush=True)
            print("MCAS QUALIFIED" if self.report["qualified"] else "MCAS NOT QUALIFIED", flush=True)
        if self.report["qualified"]:
            return 0
        return 1 if any(item["status"] == "FAIL" for item in self.report["stages"].values()) else 2


def main():
    parser = argparse.ArgumentParser(description="Canonical MCAS qualification")
    modes = parser.add_mutually_exclusive_group()
    for flag in ("doctor", "selftest", "live", "codex", "agy", "benchmark"):
        modes.add_argument("--" + flag, action="store_true")
    modes.add_argument("--stage", choices=list(STAGES))
    args = parser.parse_args()
    if args.doctor:
        stages = list("ABC")
    elif args.selftest:
        stages = list("DEIJKL")
    elif args.stage:
        stages = list(STAGES)[:list(STAGES).index(args.stage)+1]
    elif args.codex:
        stages = list("ABCDEF")
    elif args.agy:
        stages = list("ABCDEG")
    else:
        stages = list(STAGES)
    campaign = Campaign()
    campaign.report["mode"] = vars(args)
    return campaign.run(stages)

if __name__ == "__main__":
    sys.exit(main())
