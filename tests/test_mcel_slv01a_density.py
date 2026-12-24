"""SLV01A: isolated compiler, composition and browser-contract tests."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import shutil
import re
import tempfile
import unittest

from main_computer.mcel_application_ir import validate_application_ir
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_composition import (
    P3_POLICY, synthesize_composition, verify_composition,
)

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "mcel_apps/worker/application.js"
RUNTIME = ROOT / "main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js"
PREFIX = 'role:"inspector",priority:"supporting",prefer:{side:"end"}'
OWNER = "interface-region:worker.runtime-observation"
GENERATED = "interface-region:generated-inspection-runtime-observation"


class DensityContract(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

    def compile(self, source):
        p = Path(self.directory.name) / "application.js"
        p.write_text(source, encoding="utf-8")
        return compile_dsl_application(p)

    def valid(self, source):
        report = self.compile(source)
        self.assertTrue(report.valid, report.diagnostics)
        return report.normalized_ir

    def with_density(self, density):
        self.assertEqual(WORKER.read_text().count(PREFIX), 1)
        return WORKER.read_text().replace(PREFIX, PREFIX[:-1] + ',density:' + json.dumps(density) + '}')

    def contract(self, ir, plan, valid):
        script = """
        require(process.argv[1]);
        const [ir, plan] = JSON.parse(require('fs').readFileSync(0,'utf8'));
        try {
          globalThis.McelSemanticOperationalRuntime.contract(ir, plan);
          console.log('accepted');
        } catch(e) { console.log(e.message); process.exitCode=1; }
        """
        result = subprocess.run(["node", "-e", script, str(RUNTIME)],
                                input=json.dumps([ir,plan]), text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, valid, result.stdout + result.stderr)
        if not valid:
            self.assertIn("generated-density", result.stdout)

    def test_roundtrip_and_determinism(self):
        baseline = self.valid(WORKER.read_text())
        base_plan = synthesize_composition(baseline, policy=P3_POLICY)
        self.contract(baseline, base_plan, True)
        self.assertTrue(all("preferences" not in r for r in base_plan["regions"]))
        fingerprints = set()
        for value in ("automatic", "compact", "comfortable"):
            ir = self.valid(self.with_density(value))
            self.assertEqual(ir["fingerprints"]["semantic"], self.valid(self.with_density(value))["fingerprints"]["semantic"])
            fingerprints.add(ir["fingerprints"]["semantic"])
            authored = next(r for r in ir["surfaces"][0]["interfaceIntent"]["regions"] if r["id"] == OWNER)
            self.assertEqual(authored["prefer"], {"side":"end", "density":value})
            plan = synthesize_composition(ir, policy=P3_POLICY)
            verify_composition(ir, plan)
            target = next(r for r in plan["regions"] if r["id"] == GENERATED)
            self.assertEqual(target["preferences"], {"density":value})
            self.assertIn("authored-density:" + OWNER + ":" + value, target["reasons"])
            self.assertEqual([r["members"] for r in plan["regions"]], [r["members"] for r in base_plan["regions"]])
            for section in ("states","intents","effects","capabilities"):
                self.assertEqual(ir[section],baseline[section])
            self.contract(ir, plan, True)
        self.assertEqual(len(fingerprints), 3)

    def test_paired_v1_and_unhinted_p1_regression(self):
        from main_computer.mcel_semantic_generated_host import compile_generated_candidate
        for app in ("calculator", "code-editor", "file-explorer", "task-manager"):
            report = compile_dsl_application(ROOT / "mcel_apps" / app / "application.js")
            self.assertTrue(report.valid, (app, report.diagnostics))
            self.assertTrue(report.normalized_ir["surfaces"][0]["interfaceIntent"]["hierarchy"])
        ir, plan = compile_generated_candidate()
        verify_composition(ir, plan)
        self.contract(ir, plan, True)

    def test_generated_density_css_in_chromium(self):
        chromium = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")
        if not chromium:
            self.skipTest("Standalone Chromium is unavailable")
        probe = subprocess.run([chromium, "--version"], capture_output=True, text=True, timeout=10)
        if probe.returncode != 0:
            self.skipTest("Chromium launcher exists but is not executable: " + probe.stderr.strip())
        css = (ROOT / "main_computer/web/applications/styles/mcel-semantic-workbench.css").read_text()
        # The actual shared stylesheet in an inert generated-region specimen;
        # no application ports, backend, or external resources.
        html = """<!doctype html><style>""" + css + """</style>
        <body class="mcel-workbench-page"><div data-mcel-presentation="expert">
        <main data-mcel-region data-mcel-natural-layout>
        <div data-mcel-natural-scroller="workspace">
        <section data-mcel-region data-mcel-generated-density data-mcel-density="automatic"><button>Apply</button></section>
        <section data-mcel-region data-mcel-generated-density data-mcel-density="compact"><button>Apply</button></section>
        <section data-mcel-region data-mcel-generated-density data-mcel-density="comfortable"><button>Apply</button></section>
        </div></main></div><output id="result"></output>
        <script>document.getElementById('result').textContent=JSON.stringify(
        [...document.querySelectorAll('[data-mcel-generated-density]')].map(x=>[
        parseFloat(getComputedStyle(x).paddingTop),
        x.querySelector('button').getBoundingClientRect().height,
        getComputedStyle(x.querySelector('button')).fontSize]));</script>"""
        p = Path(self.directory.name) / "specimen.html"
        p.write_text(html, encoding="utf-8")
        result = subprocess.run([chromium,"--headless","--no-sandbox","--disable-gpu",
                                 "--disable-dev-shm-usage","--no-first-run","--disable-background-networking",
                                 "--user-data-dir=" + str(Path(self.directory.name) / "profile"),
                                 "--window-size=1280,800","--dump-dom",p.as_uri()],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        match = re.search(r'<output id="result">(.*?)</output>', result.stdout)
        self.assertIsNotNone(match, result.stdout[-1000:])
        auto, compact, comfortable = json.loads(match.group(1))
        self.assertLess(compact[0], auto[0])
        self.assertGreater(comfortable[0], auto[0])
        self.assertGreater(auto[1], 0)
        self.assertEqual(auto[1:], compact[1:])
        self.assertEqual(auto[1:], comfortable[1:])

    def test_bad_source_and_ir(self):
        for value in ("dense", "", [], 0, None):
            self.assertFalse(self.compile(self.with_density(value)).valid)
        ir = self.valid(self.with_density("compact"))
        for value in ("dense", [], {}, None):
            altered = deepcopy(ir)
            next(r for r in altered["surfaces"][0]["interfaceIntent"]["regions"] if r["id"] == OWNER)["prefer"]["density"] = value
            self.assertFalse(validate_application_ir(altered).valid)
        # A structural root is not an emitted semantic relationship endpoint.
        source = WORKER.read_text().replace('dsl.surface.relate(navigation,"selects",hubChoices)',
                                             'dsl.surface.relate("source","selects",hubChoices)')
        report = self.compile(source)
        self.assertFalse(report.valid)
        self.assertIn("MCEL_DSL_RELATION_UNRESOLVED", str(report.diagnostics))

    def test_do_not_apply_hint_to_merged_recipe(self):
        source = WORKER.read_text().replace(
            'const workerDialTask=dsl.surface.region("worker-dial",{\n      role:"main-workarea",priority:"primary",',
            'const workerDialTask=dsl.surface.region("worker-dial",{\n      role:"main-workarea",priority:"primary",prefer:{density:"compact"},')
        self.assertNotEqual(source, WORKER.read_text())
        ir = self.valid(source)
        with self.assertRaisesRegex(ValueError, "intact generated region ownership"):
            synthesize_composition(ir, policy=P3_POLICY)

    def test_browser_contract_refuses_forged_or_dropped_preference(self):
        ir = self.valid(self.with_density("compact"))
        plan = synthesize_composition(ir, policy=P3_POLICY)
        for change in ("remove","alter","inject"):
            altered = deepcopy(plan)
            region = next(r for r in altered["regions"] if r["id"] == GENERATED)
            if change == "remove":
                del region["preferences"]
            elif change == "alter":
                region["preferences"]["density"] = "comfortable"
            else:
                altered["regions"][0]["preferences"] = {"density":"compact"}
            with self.assertRaises(ValueError):
                verify_composition(ir, altered)
            self.contract(ir, altered, False)


if __name__ == "__main__":
    unittest.main()
