import json
import os
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path
from tools.mc_agent_handoff_smoke import Campaign, STAGES, discover_executables

class TestMCASQualification(unittest.TestCase):
    def test_initial_report_is_not_qualified(self):
        with tempfile.TemporaryDirectory() as folder:
            campaign = Campaign(Path(folder))
            self.assertFalse(campaign.report["qualified"])
            self.assertEqual(set(campaign.report["stages"]), set(STAGES))
            for stage in campaign.report["stages"].values():
                self.assertEqual(stage["status"], "NOT_RUN")

    def test_missing_implementation_blocks(self):
        with tempfile.TemporaryDirectory() as folder:
            campaign = Campaign(Path(folder))
            self.assertEqual(campaign.run(["H"]), 2)
            self.assertEqual(campaign.report["stages"]["H"]["status"], "BLOCKED")
            self.assertFalse(campaign.report["qualified"])

    def test_report_is_persisted(self):
        with tempfile.TemporaryDirectory() as folder:
            campaign = Campaign(Path(folder))
            campaign.record("D", "FAIL", {"reason": "fixture"})
            report = json.loads(campaign.report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["stages"]["D"]["status"], "FAIL")

    def test_invalid_status_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            campaign = Campaign(Path(folder))
            with self.assertRaises(ValueError):
                campaign.record("A", "ASSUMED_PASS")

    def test_partial_campaign_cannot_certify(self):
        with tempfile.TemporaryDirectory() as folder:
            campaign = Campaign(Path(folder))
            campaign.run(["M"])
            self.assertFalse(campaign.report["qualified"])

class TestExecutableDiscovery(unittest.TestCase):
    def test_windows_fallbacks_and_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            locations = {
                "codex": "local/OpenAI/Codex/bin/arbitrary-hash/codex.exe",
                "agy": "local/agy/bin/agy.exe",
                "qwen": "roaming/npm/qwen.cmd",
                "ollama": "local/Programs/Ollama/ollama.exe",
            }
            for relative in locations.values():
                p = root / relative
                p.parent.mkdir(parents=True, exist_ok=True)
                p.touch()
            env = {"LOCALAPPDATA": str(root / "local"),
                   "APPDATA": str(root / "roaming"), "USERPROFILE": str(root)}
            with patch.dict(os.environ, env, clear=True), patch("shutil.which", return_value=None):
                campaign = Campaign(root)
                campaign.environment()
                stage = campaign.report["stages"]["A"]
                self.assertEqual(stage["status"], "PASS")
                self.assertEqual(stage["evidence"]["executables"],
                                 {k: str((root / v).resolve()) for k, v in locations.items()})
                self.assertFalse(stage["evidence"]["versions_verified"])
                (root / locations["codex"]).unlink()
                extension = root / ".vscode/extensions/openai.chatgpt-123/bin/windows-x86_64/codex.exe"
                extension.parent.mkdir(parents=True)
                extension.touch()
                self.assertEqual(discover_executables()["codex"], str(extension.resolve()))
                extension.unlink()
                campaign.environment()
                self.assertEqual(campaign.report["stages"]["A"]["status"], "BLOCKED")
                self.assertIsNone(discover_executables()["codex"])

    def test_path_precedence(self):
        with tempfile.TemporaryDirectory() as folder:
            executable = Path(folder) / "codex.exe"
            executable.touch()
            with patch.dict(os.environ, {}, clear=True), patch("shutil.which", side_effect=lambda name: str(executable) if name == "codex" else None):
                self.assertEqual(discover_executables()["codex"], str(executable.resolve()))
                self.assertIsNone(discover_executables()["agy"])


if __name__ == "__main__":
    unittest.main()
