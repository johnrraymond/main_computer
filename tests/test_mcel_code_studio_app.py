from __future__ import annotations

from pathlib import Path
import html
import json
import re
import shutil
import subprocess
import unittest



ROOT = Path(__file__).resolve().parents[1]
APP_PATH = ROOT / "main_computer" / "web" / "applications" / "apps" / "code-editor.html"
APPLICATIONS_HTML = ROOT / "main_computer" / "web" / "applications.html"
STYLE_PATH = ROOT / "main_computer" / "web" / "applications" / "styles" / "code-editor.css"
LAYOUT_CONTRACT_PATH = ROOT / "main_computer" / "web" / "applications" / "scripts" / "code-editor-layout-contract.js"
MONACO_ADAPTER_PATH = ROOT / "main_computer" / "web" / "applications" / "scripts" / "code-editor-monaco-adapter.js"
SELF_DIAGNOSIS_PATH = ROOT / "main_computer" / "web" / "applications" / "scripts" / "mcel-self-diagnosis.js"
DIAGNOSTICS_COUNTER_SCRIPT_PATH = ROOT / "main_computer" / "web" / "applications" / "scripts" / "mcel-diagnostics-counter-widget.js"
DIAGNOSTICS_COUNTER_STYLE_PATH = ROOT / "main_computer" / "web" / "applications" / "styles" / "mcel-diagnostics-counter-widget.css"
PRETTY_DOC = ROOT / "pretty_docs" / "mcel-code-studio-example.md"


# The retired controller's implementation-specific tests were removed. The
# canonical semantic Code Editor browser oracle covers supported behavior.
# Independent shared diagnostics and layout tests remain below.
class McelCodeStudioAppTests(unittest.TestCase):






























































    def test_mcel_self_diagnosis_contract_loads_for_code_editor(self) -> None:
        applications = APPLICATIONS_HTML.read_text(encoding="utf-8")
        script = SELF_DIAGNOSIS_PATH.read_text(encoding="utf-8")

        self.assertIn("applications/scripts/mcel-self-diagnosis.js", applications)
        self.assertIn("code-editor.contract.authoring.monaco-golden-path", script)
        self.assertIn("global.MCEL", script)
        self.assertIn("diagnose(appId", script)
        self.assertIn("evaluateCodeEditorAuthoringSnapshot", script)
        self.assertIn("evaluateRuntimeContractSnapshot", script)
        self.assertIn("buildReportBuckets", script)
        self.assertIn("calculator.contract.default.app-health", script)
        self.assertIn("website-builder.contract.default.app-health", script)

        expected_contract_terms = [
            "mcel-region",
            "mcel-requirement",
            "mcel-acceptance",
            "mcel-boundary",
            "mcel-form-primitive",
            "Monaco selected-file editor",
            "Supporting reasoning/evidence projection",
            "optionalRegions",
            "Generated runtime file rail",
            "Fallback textarea",
            "MCEL proof/evidence dock",
        ]
        for text in expected_contract_terms:
            with self.subTest(text=text):
                self.assertIn(text, script)

    def test_mcel_self_diagnosis_registers_without_mutating_frozen_mcel_core(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(SELF_DIAGNOSIS_PATH))
        probe = f"""
global.window = {{
  MCEL: Object.freeze({{
    compile() {{ return "existing-compile-ok"; }}
  }})
}};
require({script_literal});
console.log(JSON.stringify({{
  directApi: typeof window.McelSelfDiagnosis.diagnose,
  facadeDiagnose: typeof window.MCEL.diagnose,
  facadeCompile: window.MCEL.compile(),
  fallbackApi: typeof window.MCELDiagnosis.diagnose
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["directApi"], "function")
        self.assertEqual(payload["facadeDiagnose"], "function")
        self.assertEqual(payload["facadeCompile"], "existing-compile-ok")
        self.assertEqual(payload["fallbackApi"], "function")

    def test_mcel_self_diagnosis_queries_include_root_element_itself(self) -> None:
        script = SELF_DIAGNOSIS_PATH.read_text(encoding="utf-8")

        self.assertIn("function matchesSelector", script)
        self.assertIn("if (matchesSelector(base, selector)) return base;", script)
        self.assertIn("matches.unshift(base);", script)

    def test_mcel_self_diagnosis_ignores_inactive_widget_editor_shell(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(SELF_DIAGNOSIS_PATH))
        probe = f"""
function makeElement({{id = "", className = "", hidden = false, width = 0, height = 0, children = []}} = {{}}) {{
  const element = {{
    nodeType: 1,
    tagName: "DIV",
    id,
    className,
    hidden,
    children,
    parentElement: null,
    getAttribute(name) {{
      if (name === "style") return "";
      if (name === "aria-hidden") return null;
      return null;
    }},
    getBoundingClientRect() {{
      return {{x: 0, y: 0, left: 0, top: 0, right: width, bottom: height, width, height}};
    }},
    matches(selector) {{
      if (selector === "#mc-widget-editor-root") return id === "mc-widget-editor-root";
      if (selector === "#mc-widget-editor-pane.open") return id === "mc-widget-editor-pane" && String(className).split(/\\s+/).includes("open");
      if (selector === ".mc-widget-selection:not([hidden])") return String(className).split(/\\s+/).includes("mc-widget-selection") && !hidden;
      if (selector === ".mc-widget-dock-preview:not([hidden])") return String(className).split(/\\s+/).includes("mc-widget-dock-preview") && !hidden;
      return false;
    }},
    querySelectorAll(selector) {{
      return children.filter((child) => child.matches(selector) || (selector.includes(",") && selector.split(",").some((part) => child.matches(part.trim()))));
    }},
    querySelector(selector) {{
      return this.querySelectorAll(selector)[0] || null;
    }},
    contains(target) {{
      return target === this || children.includes(target);
    }}
  }};
  children.forEach((child) => {{ child.parentElement = element; }});
  return element;
}}

const inactiveRoot = makeElement({{id: "mc-widget-editor-root", width: 1600, height: 1000}});
global.document = {{
  querySelectorAll(selector) {{
    if (selector === "#mc-widget-editor-root") return [inactiveRoot];
    return [];
  }},
  querySelector(selector) {{
    return this.querySelectorAll(selector)[0] || null;
  }}
}};
global.getComputedStyle = () => ({{
  display: "block",
  visibility: "visible",
  opacity: "1",
  position: "fixed",
  gridTemplateRows: "",
  gridTemplateColumns: "",
  gridRow: "",
  gridColumn: "",
  gridArea: "",
  alignSelf: "",
  justifySelf: "",
  width: "",
  height: "",
  minWidth: "",
  minHeight: "",
  maxWidth: "",
  maxHeight: "",
  overflow: "",
  overflowX: "",
  overflowY: "",
  zIndex: "",
  pointerEvents: "none"
}});
global.window = {{}};
require({script_literal});
const api = window.McelSelfDiagnosis;
const inactiveOverlays = api._private.detectOverlays(inactiveRoot, {{appId: "code-editor", mode: "authoring"}});
const inactiveBox = api._private.computeForbiddenRegionBox(inactiveRoot, {{selector: "#mc-widget-editor-root"}});
const activePane = makeElement({{id: "mc-widget-editor-pane", className: "open", width: 380, height: 800}});
const activeRoot = makeElement({{id: "mc-widget-editor-root", width: 1600, height: 1000, children: [activePane]}});
global.document.querySelectorAll = (selector) => {{
  if (selector === "#mc-widget-editor-pane.open") return [activePane];
  if (selector === "#mc-widget-editor-root") return [activeRoot];
  return [];
}};
const activeOverlays = api._private.detectOverlays(activeRoot, {{appId: "code-editor", mode: "authoring"}});
const activeBox = api._private.computeForbiddenRegionBox(activeRoot, {{selector: "#mc-widget-editor-root"}});
console.log(JSON.stringify({{
  inactiveOverlayCount: inactiveOverlays.length,
  inactiveBoxVisible: inactiveBox.visible,
  inactiveShell: inactiveBox.inactiveWidgetEditorShell,
  activeOverlayCount: activeOverlays.length,
  activeClassification: activeOverlays[0]?.classification || "",
  activeBoxVisible: activeBox.visible,
  activeWidgetEditorOverlay: activeBox.activeWidgetEditorOverlay
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["inactiveOverlayCount"], 0)
        self.assertFalse(payload["inactiveBoxVisible"])
        self.assertTrue(payload["inactiveShell"])
        self.assertEqual(payload["activeOverlayCount"], 1)
        self.assertEqual(payload["activeClassification"], "widget-editor-overlay")
        self.assertTrue(payload["activeBoxVisible"])
        self.assertTrue(payload["activeWidgetEditorOverlay"])



    def test_mcel_diagnostics_counter_widget_counts_contract_findings(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(DIAGNOSTICS_COUNTER_SCRIPT_PATH))
        probe = f"""
global.window = {{}};
require({script_literal});
const widget = window.MCELDiagnosticsCounterWidget;
const report = {{
  verdict: "pass",
  mode: "authoring",
  contract: {{
    mode: "authoring",
    primarySurface: {{minWidth: 800, minHeight: 600}}
  }},
  summary: {{
    primarySurface: {{
      usable: true,
      exactlyOneAuthoritativeSurface: true
    }}
  }},
  findings: [
    {{severity: "critical", code: "example-critical", finding: "bad"}},
    {{severity: "warning", code: "example-warning", finding: "warn"}}
  ],
  measurements: {{
    requiredRegions: {{
      "code-editor.region.root": {{exists: true, visible: true}},
      "#code-editor-app": {{exists: true, visible: true}},
      "code-editor.region.explorer": {{exists: true, visible: true}}
    }},
    surfaces: {{
      monacoHost: {{exists: true, visible: true, width: 1200, height: 900}},
      monacoEditor: {{exists: true, visible: true, width: 1200, height: 900}}
    }},
    forbiddenRegions: [
      {{id: "proof", selector: ".proof", box: {{exists: false, visible: false}}}}
    ]
  }}
}};
const counts = widget._private.summarizeReport(report);
const history = widget._private.createIssueHistory("first");
widget._private.updateIssueHistory(history, report, "first");
const clearReport = {{
  ...report,
  timestamp: "second",
  findings: []
}};
widget._private.updateIssueHistory(history, clearReport, "second");
const clearCounts = widget._private.summarizeReport(clearReport, history);
const payload = widget._private.compactPayload(clearReport, clearCounts, history);
console.log(JSON.stringify({{
  counts,
  clearCounts,
  payloadCounts: payload.counts,
  payloadCurrentCounts: payload.current.counts,
  payloadVerdict: payload.verdict,
  schema: payload.schema,
  bucketKeys: Object.keys(payload.buckets).sort(),
  issueCodes: payload.issues.map((issue) => issue.code),
  currentIssueCodes: payload.current.issues.map((issue) => issue.code),
  historyCounts: payload.history.counts,
  historyIssues: payload.history.issues.map((issue) => ({{
    code: issue.code,
    currentlyActive: issue.currentlyActive,
    firstSeen: issue.firstSeen,
    lastSeen: issue.lastSeen,
    clearedAt: issue.clearedAt,
    seenCount: issue.seenCount
  }})),
  formatted: [
    widget._private.formatCount(0),
    widget._private.formatCount(7),
    widget._private.formatCount(123)
  ]
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["counts"]["errors"], 1)
        self.assertEqual(payload["counts"]["warnings"], 1)
        self.assertGreaterEqual(payload["counts"]["ok"], 8)
        self.assertEqual(payload["clearCounts"]["errors"], 1)
        self.assertEqual(payload["clearCounts"]["warnings"], 1)
        self.assertEqual(payload["payloadCounts"]["errors"], 1)
        self.assertEqual(payload["payloadCounts"]["warnings"], 1)
        self.assertEqual(payload["payloadCurrentCounts"]["errors"], 0)
        self.assertEqual(payload["payloadCurrentCounts"]["warnings"], 0)
        self.assertEqual(payload["payloadVerdict"], "pass")
        self.assertEqual(payload["schema"], "mcel-diagnostics-counter-copy-v4")
        self.assertIn("activeOverlayIssues", payload["bucketKeys"])
        self.assertIn("resolvedStartupWarnings", payload["bucketKeys"])
        self.assertEqual(payload["issueCodes"], [])
        self.assertEqual(payload["currentIssueCodes"], [])
        self.assertEqual(payload["historyCounts"], {
            "errorsSeen": 1,
            "warningsSeen": 1,
            "activeErrors": 0,
            "activeWarnings": 0,
            "resolvedErrors": 1,
            "resolvedWarnings": 1,
            "greenCaveatsSeen": 0,
            "activeGreenCaveats": 0,
            "resolvedGreenCaveats": 0,
        })
        self.assertEqual(
            [
                (
                    issue["code"],
                    issue["currentlyActive"],
                    issue["firstSeen"],
                    issue["lastSeen"],
                    issue["clearedAt"],
                    issue["seenCount"],
                )
                for issue in payload["historyIssues"]
            ],
            [
                ("example-critical", False, "first", "first", "second", 1),
                ("example-warning", False, "first", "first", "second", 1),
            ],
        )
        self.assertEqual(payload["formatted"], ["00", "07", "99"])

    def test_mcel_diagnostics_counter_keeps_real_startup_errors_as_errors(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(DIAGNOSTICS_COUNTER_SCRIPT_PATH))
        probe = f"""
global.window = {{}};
require({script_literal});
const widget = window.MCELDiagnosticsCounterWidget;
const history = widget._private.createIssueHistory("2026-07-18T20:39:20.000Z");
const startupReport = {{
  verdict: "fail",
  timestamp: "2026-07-18T20:39:21.000Z",
  findings: [
    {{
      severity: "critical",
      code: "primary-editor-missing",
      finding: "Code Editor authoring contract requires a Monaco editor instance, but none was found.",
      recommendedNextProbe: "editor.surfaceAudit"
    }}
  ],
  measurements: {{}}
}};
const startupCounts = widget._private.summarizeReport(startupReport, history);
widget._private.updateIssueHistory(history, startupReport, "2026-07-18T20:39:21.000Z");
const startupPayload = widget._private.compactPayload(startupReport, startupCounts, history);
const clearReport = {{
  ...startupReport,
  verdict: "pass",
  timestamp: "2026-07-18T20:39:22.000Z",
  findings: []
}};
widget._private.updateIssueHistory(history, clearReport, "2026-07-18T20:39:22.000Z");
const clearCounts = widget._private.summarizeReport(clearReport, history);
const payload = widget._private.compactPayload(clearReport, clearCounts, history);
console.log(JSON.stringify({{
  startupCounts,
  startupVerdict: startupPayload.verdict,
  startupRawVerdict: startupPayload.rawVerdict,
  startupIssue: startupPayload.current.issues[0],
  clearCounts,
  historyCounts: payload.history.counts,
  historyIssue: payload.history.issues[0]
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["startupCounts"]["errors"], 1)
        self.assertEqual(payload["startupCounts"]["warnings"], 0)
        self.assertEqual(payload["startupVerdict"], "fail")
        self.assertEqual(payload["startupRawVerdict"], "fail")
        self.assertEqual(payload["startupIssue"]["normalizedSeverity"], "error")
        self.assertFalse(payload["startupIssue"]["countedAsStartupWarning"])
        self.assertEqual(payload["clearCounts"]["errors"], 1)
        self.assertEqual(payload["clearCounts"]["warnings"], 0)
        self.assertEqual(payload["historyCounts"], {
            "errorsSeen": 1,
            "warningsSeen": 0,
            "activeErrors": 0,
            "activeWarnings": 0,
            "resolvedErrors": 1,
            "resolvedWarnings": 0,
            "greenCaveatsSeen": 0,
            "activeGreenCaveats": 0,
            "resolvedGreenCaveats": 0,
        })
        self.assertEqual(payload["historyIssue"]["code"], "primary-editor-missing")
        self.assertEqual(payload["historyIssue"]["normalizedSeverity"], "error")
        self.assertEqual(payload["historyIssue"]["originalNormalizedSeverity"], "error")
        self.assertFalse(payload["historyIssue"]["countedAsStartupWarning"])
        self.assertEqual(payload["historyIssue"]["lifecyclePhase"], "startup")
        self.assertFalse(payload["historyIssue"]["currentlyActive"])
        self.assertEqual(payload["historyIssue"]["clearedAt"], "2026-07-18T20:39:22.000Z")

    def test_mcel_self_diagnosis_flags_code_editor_collapsed_monaco_contract(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(SELF_DIAGNOSIS_PATH))
        probe = f"""
global.window = {{}};
require({script_literal});
const api = window.McelSelfDiagnosis;
const report = api.evaluateCodeEditorAuthoringSnapshot({{
  appId: "code-editor",
  mode: "authoring",
  route: "/applications/code-editor",
  timestamp: "test",
  viewport: {{width: 1565, height: 1403}},
  requiredRegions: {{
    "code-editor.region.root": {{exists: true, visible: true, selector: "#code-editor-app", width: 1565, height: 1403}},
    "#code-editor-app": {{exists: true, visible: true, selector: "#code-editor-app", width: 1565, height: 1403}},
    "code-editor.region.explorer": {{exists: true, visible: true, selector: ".code-studio-sidebar", width: 280, height: 1299}},
    ".code-studio-sidebar": {{exists: true, visible: true, selector: ".code-studio-sidebar", width: 280, height: 1299}},
    "code-editor.region.editor-group": {{exists: true, visible: true, selector: ".code-studio-editor-group", width: 1239, height: 1299}},
    ".code-studio-editor-group": {{exists: true, visible: true, selector: ".code-studio-editor-group", width: 1239, height: 1299}}
  }},
  surfaces: {{
    monacoHost: {{exists: true, visible: false, selector: "#code-studio-runtime-monaco", width: 1216, height: 0, display: "block", gridRow: "editor", gridColumn: "editor"}},
    monacoEditor: {{exists: true, visible: false, selector: ".monaco-editor", width: 1216, height: 0, display: "block"}},
    sourceTextarea: {{exists: true, visible: false, selector: "#code-studio-source-editor", width: 0, height: 0}},
    runtimeDraft: {{exists: true, visible: true, selector: "#code-studio-runtime-draft", width: 1216, height: 120, display: "block"}},
    fallbackTextarea: {{exists: false, visible: false, selector: ".code-studio-runtime-fallback", width: 0, height: 0}}
  }},
  forbiddenRegions: [
    {{
      id: "code-editor.forbidden.fallback-textarea",
      selector: "#code-studio-runtime-draft",
      label: "Fallback textarea",
      box: {{exists: true, visible: true, selector: "#code-studio-runtime-draft", width: 1216, height: 120}}
    }}
  ],
  ownerChain: [
    {{exists: true, selector: "#code-studio-runtime-monaco", width: 1216, height: 0, gridRow: "editor"}},
    {{exists: true, selector: ".code-studio-runtime-editor", width: 1216, height: 48, gridTemplateRows: "47.7969px 0px"}},
    {{exists: true, selector: "#code-studio-runtime-preview", width: 1239, height: 1299, gridTemplateRows: "47.7969px 1251.2px"}}
  ]
}});
console.log(JSON.stringify({{
  verdict: report.verdict,
  codes: report.findings.map((finding) => finding.code).sort(),
  contractId: report.contractId,
  primarySurface: report.summary.primarySurface
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["contractId"], "code-editor.contract.authoring.monaco-golden-path")
        self.assertEqual(payload["verdict"], "fail")
        self.assertFalse(payload["primarySurface"]["usable"])
        self.assertIn("primary-editor-host-unusable", payload["codes"])
        self.assertIn("primary-editor-unusable", payload["codes"])
        self.assertIn("competing-editor-surface-visible", payload["codes"])
        self.assertIn("forbidden-region-visible", payload["codes"])
        self.assertIn("collapsed-layout-owner", payload["codes"])

    def test_mcel_self_diagnosis_accepts_healthy_code_editor_monaco_contract(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(SELF_DIAGNOSIS_PATH))
        probe = f"""
global.window = {{}};
require({script_literal});
const api = window.McelSelfDiagnosis;
const report = api.evaluateCodeEditorAuthoringSnapshot({{
  appId: "code-editor",
  mode: "authoring",
  route: "/applications/code-editor",
  timestamp: "test",
  viewport: {{width: 1565, height: 1403}},
  requiredRegions: {{
    "code-editor.region.root": {{exists: true, visible: true, selector: "#code-editor-app", width: 1565, height: 1403}},
    "#code-editor-app": {{exists: true, visible: true, selector: "#code-editor-app", width: 1565, height: 1403}},
    "code-editor.region.explorer": {{exists: true, visible: true, selector: ".code-studio-sidebar", width: 280, height: 1299}},
    ".code-studio-sidebar": {{exists: true, visible: true, selector: ".code-studio-sidebar", width: 280, height: 1299}},
    "code-editor.region.editor-group": {{exists: true, visible: true, selector: ".code-studio-editor-group", width: 1239, height: 1299}},
    ".code-studio-editor-group": {{exists: true, visible: true, selector: ".code-studio-editor-group", width: 1239, height: 1299}},
    "code-editor.region.status-bar": {{exists: true, visible: true, selector: ".code-studio-statusbar", width: 1565, height: 22}},
    ".code-studio-statusbar": {{exists: true, visible: true, selector: ".code-studio-statusbar", width: 1565, height: 22}}
  }},
  optionalRegions: {{
    "code-editor.region.right-pane": {{exists: true, visible: true, selector: ".code-studio-inspector", width: 340, height: 1299, position: "static"}},
    ".code-studio-inspector": {{exists: true, visible: true, selector: ".code-studio-inspector", width: 340, height: 1299, position: "static"}}
  }},
  surfaces: {{
    monacoHost: {{exists: true, visible: true, selector: "#code-studio-runtime-monaco", width: 1216, height: 1200, display: "block"}},
    monacoEditor: {{exists: true, visible: true, selector: ".monaco-editor", width: 1216, height: 1200, display: "block"}},
    sourceTextarea: {{exists: true, visible: false, selector: "#code-studio-source-editor", width: 0, height: 0}},
    runtimeDraft: {{exists: false, visible: false, selector: "#code-studio-runtime-draft", width: 0, height: 0}},
    fallbackTextarea: {{exists: false, visible: false, selector: ".code-studio-runtime-fallback", width: 0, height: 0}}
  }},
  forbiddenRegions: [],
  ownerChain: [
    {{exists: true, selector: "#code-studio-runtime-monaco", width: 1216, height: 1200}},
    {{exists: true, selector: ".code-studio-monaco-authoring-surface", width: 1216, height: 1200}},
    {{exists: true, selector: ".code-studio-editor-group", width: 1239, height: 1299}}
  ]
}});
console.log(JSON.stringify({{
  verdict: report.verdict,
  codes: report.findings.map((finding) => finding.code),
  primarySurface: report.summary.primarySurface,
  optionalRegions: report.summary.optionalRegions
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["verdict"], "pass")
        self.assertEqual(payload["codes"], [])
        self.assertTrue(payload["primarySurface"]["usable"])
        self.assertTrue(payload["primarySurface"]["exactlyOneAuthoritativeSurface"])
        self.assertEqual(payload["optionalRegions"], {"visible": 1, "total": 1})


    def test_mcel_self_diagnosis_accepts_owned_medium_monaco_surface(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(SELF_DIAGNOSIS_PATH))
        probe = f"""
global.window = {{}};
require({script_literal});
const api = window.McelSelfDiagnosis;
const report = api.evaluateCodeEditorAuthoringSnapshot({{
  appId: "code-editor",
  mode: "authoring",
  route: "/applications/code-editor",
  timestamp: "test",
  viewport: {{width: 1180, height: 820}},
  requiredRegions: {{
    "code-editor.region.root": {{exists: true, visible: true, selector: "#code-editor-app", width: 1180, height: 820}},
    "#code-editor-app": {{exists: true, visible: true, selector: "#code-editor-app", width: 1180, height: 820}},
    "code-editor.region.explorer": {{exists: true, visible: true, selector: ".code-studio-sidebar", width: 244, height: 690}},
    ".code-studio-sidebar": {{exists: true, visible: true, selector: ".code-studio-sidebar", width: 244, height: 690}},
    "code-editor.region.editor-group": {{exists: true, visible: true, selector: ".code-studio-editor-group", width: 702, height: 438}},
    ".code-studio-editor-group": {{exists: true, visible: true, selector: ".code-studio-editor-group", width: 702, height: 438}},
    "code-editor.region.status-bar": {{exists: true, visible: true, selector: ".code-studio-statusbar", width: 1180, height: 22}},
    ".code-studio-statusbar": {{exists: true, visible: true, selector: ".code-studio-statusbar", width: 1180, height: 22}}
  }},
  surfaces: {{
    monacoHost: {{exists: true, visible: true, selector: "#code-studio-runtime-monaco", width: 702, height: 438, display: "block", gridRow: "2", gridColumn: "1"}},
    monacoEditor: {{exists: true, visible: true, selector: "div.monaco-editor.no-user-select.showUnused.showDeprecated.vs-dark", width: 702, height: 438, display: "block", gridRow: "1", gridColumn: "1"}},
    sourceTextarea: {{exists: true, visible: false, selector: "#code-studio-source-editor", width: 0, height: 0}},
    runtimeDraft: {{exists: false, visible: false, selector: "#code-studio-runtime-draft", width: 0, height: 0}},
    fallbackTextarea: {{exists: false, visible: false, selector: ".code-studio-runtime-fallback", width: 0, height: 0}}
  }},
  forbiddenRegions: [
    {{id: "code-editor.forbidden.proof-dock", selector: ".code-studio-proof-dock, #code-studio-bottom-panel", label: "MCEL proof/evidence dock", box: {{exists: true, visible: false, selector: "#code-studio-bottom-panel", width: 0, height: 0}}}}
  ],
  ownerChain: [
    {{exists: true, selector: "div.monaco-editor.no-user-select.showUnused.showDeprecated.vs-dark", width: 702, height: 438}},
    {{exists: true, selector: "#code-studio-runtime-monaco", width: 702, height: 438}},
    {{exists: true, selector: ".code-studio-monaco-authoring-surface", width: 702, height: 438}},
    {{exists: true, selector: ".code-studio-editor-group", width: 702, height: 438}}
  ]
}});
console.log(JSON.stringify({{
  verdict: report.verdict,
  codes: report.findings.map((finding) => finding.code).sort(),
  primarySurface: report.summary.primarySurface
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["verdict"], "pass")
        self.assertEqual(payload["codes"], [])
        self.assertTrue(payload["primarySurface"]["usable"])
        self.assertTrue(payload["primarySurface"]["exactlyOneAuthoritativeSurface"])
        self.assertEqual(payload["primarySurface"]["ownership"]["primarySurfaceId"], "code-editor.surface.monaco-selected-file-editor")
        self.assertTrue(payload["primarySurface"]["ownership"]["ownsEditor"])

    def test_mcel_self_diagnosis_accepts_legacy_fidelity_compact_monaco_surface(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(SELF_DIAGNOSIS_PATH))
        probe = f"""
global.window = {{}};
require({script_literal});
const api = window.McelSelfDiagnosis;
const report = api.evaluateCodeEditorAuthoringSnapshot({{
  appId: "code-editor",
  mode: "legacy-fidelity",
  route: "/applications/code-editor",
  timestamp: "test",
  viewport: {{width: 1054, height: 643}},
  requiredRegions: {{
    "code-editor.region.root": {{exists: true, visible: true, selector: "#code-editor-app", width: 1054, height: 643}},
    "#code-editor-app": {{exists: true, visible: true, selector: "#code-editor-app", width: 1054, height: 643}},
    "code-editor.region.explorer": {{exists: true, visible: true, selector: ".code-studio-sidebar", width: 245, height: 510}},
    ".code-studio-sidebar": {{exists: true, visible: true, selector: ".code-studio-sidebar", width: 245, height: 510}},
    "code-editor.region.editor-group": {{exists: true, visible: true, selector: ".code-studio-editor-group", width: 535, height: 510}},
    ".code-studio-editor-group": {{exists: true, visible: true, selector: ".code-studio-editor-group", width: 535, height: 510}},
    "code-editor.region.status-bar": {{exists: true, visible: true, selector: ".code-studio-statusbar", width: 1054, height: 22}},
    ".code-studio-statusbar": {{exists: true, visible: true, selector: ".code-studio-statusbar", width: 1054, height: 22}}
  }},
  optionalRegions: {{
    "code-editor.region.inspector": {{exists: true, visible: true, selector: ".code-studio-inspector", width: 326, height: 510, position: "static"}},
    ".code-studio-inspector": {{exists: true, visible: true, selector: ".code-studio-inspector", width: 326, height: 510, position: "static"}}
  }},
  surfaces: {{
    monacoHost: {{exists: true, visible: true, selector: "#code-studio-runtime-monaco", width: 535, height: 275, display: "block", gridRow: "2", gridColumn: "1"}},
    monacoEditor: {{exists: true, visible: true, selector: "div.monaco-editor.no-user-select.showUnused.showDeprecated.vs-dark", width: 535, height: 275, display: "block", gridRow: "auto", gridColumn: "auto"}},
    sourceTextarea: {{exists: true, visible: false, selector: "#code-studio-source-editor", width: 0, height: 0}},
    runtimeDraft: {{exists: true, visible: false, selector: "#code-studio-runtime-draft", width: 0, height: 0}},
    fallbackTextarea: {{exists: true, visible: false, selector: ".code-studio-runtime-fallback", width: 0, height: 0}}
  }},
  forbiddenRegions: [
    {{id: "code-editor.forbidden.proof-dock", selector: ".code-studio-proof-dock, #code-studio-bottom-panel", label: "MCEL proof/evidence dock", box: {{exists: true, visible: false, selector: "#code-studio-bottom-panel", width: 0, height: 22}}}}
  ],
  ownerChain: [
    {{exists: true, selector: "div.monaco-editor.no-user-select.showUnused.showDeprecated.vs-dark", width: 535, height: 275}},
    {{exists: true, selector: "#code-studio-runtime-monaco", width: 535, height: 275}},
    {{exists: true, selector: ".code-studio-monaco-authoring-surface", width: 535, height: 320}},
    {{exists: true, selector: ".code-studio-editor-group", width: 535, height: 510}}
  ]
}});
console.log(JSON.stringify({{
  verdict: report.verdict,
  codes: report.findings.map((finding) => finding.code).sort(),
  primarySurface: report.summary.primarySurface,
  contract: report.contract
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["verdict"], "pass")
        self.assertNotIn("mode-mismatch", payload["codes"])
        self.assertNotIn("primary-editor-host-unusable", payload["codes"])
        self.assertNotIn("primary-editor-unusable", payload["codes"])
        self.assertTrue(payload["primarySurface"]["usable"])
        self.assertTrue(payload["primarySurface"]["exactlyOneAuthoritativeSurface"])
        self.assertEqual(payload["primarySurface"]["minHeight"], 240)
        self.assertTrue(payload["primarySurface"]["compactMinimumApplied"])
        self.assertIn("legacy-fidelity", payload["contract"]["modeAliases"])



    def test_mcel_self_diagnosis_ignores_owned_activity_panel_buttons_as_overlays(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(SELF_DIAGNOSIS_PATH))
        probe = f"""
function makeElement({{tagName = "DIV", id = "", className = "", attrs = {{}}, width = 0, height = 0, position = "static", children = []}} = {{}}) {{
  const element = {{
    nodeType: 1,
    tagName,
    id,
    className,
    hidden: false,
    children,
    parentElement: null,
    _attrs: attrs,
    _position: position,
    getAttribute(name) {{
      if (name === "style") return "";
      if (name === "aria-hidden") return null;
      return this._attrs[name] || null;
    }},
    getBoundingClientRect() {{
      return {{x: 0, y: 0, left: 0, top: 0, right: width, bottom: height, width, height}};
    }},
    matches(selector) {{
      if (selector === ".code-studio-activitybar") return String(className).split(/\\s+/).includes("code-studio-activitybar");
      if (selector === '[data-code-studio-panel="assistant"]') return this._attrs["data-code-studio-panel"] === "assistant";
      return false;
    }},
    querySelectorAll(selector) {{
      const matches = [];
      const visit = (node) => {{
        if (node.matches(selector)) matches.push(node);
        for (const child of node.children || []) visit(child);
      }};
      for (const child of children) visit(child);
      return matches;
    }},
    querySelector(selector) {{
      return this.querySelectorAll(selector)[0] || null;
    }},
    contains(target) {{
      if (target === this) return true;
      return children.some((child) => child === target || child.contains?.(target));
    }}
  }};
  children.forEach((child) => {{ child.parentElement = element; }});
  return element;
}}

const assistantButton = makeElement({{tagName: "BUTTON", attrs: {{"data-code-studio-panel": "assistant"}}, width: 40, height: 48}});
const activitybar = makeElement({{tagName: "NAV", className: "code-studio-activitybar", width: 50, height: 520, children: [assistantButton]}});
const root = makeElement({{id: "code-editor-app", width: 1054, height: 643, children: [activitybar]}});
const floatingAssistant = makeElement({{tagName: "SECTION", attrs: {{"data-code-studio-panel": "assistant"}}, width: 320, height: 420, position: "fixed"}});

global.document = {{
  querySelectorAll(selector) {{
    if (selector === '[data-code-studio-panel="assistant"]') return [assistantButton];
    return [];
  }},
  querySelector(selector) {{
    return this.querySelectorAll(selector)[0] || null;
  }}
}};
global.getComputedStyle = (el) => ({{
  display: "block",
  visibility: "visible",
  opacity: "1",
  position: el._position || "static",
  gridTemplateRows: "",
  gridTemplateColumns: "",
  gridRow: "",
  gridColumn: "",
  gridArea: "",
  alignSelf: "",
  justifySelf: "",
  width: "",
  height: "",
  minWidth: "",
  minHeight: "",
  maxWidth: "",
  maxHeight: "",
  overflow: "",
  overflowX: "",
  overflowY: "",
  zIndex: "",
  pointerEvents: "auto"
}});
global.window = {{}};
require({script_literal});
const api = window.McelSelfDiagnosis;
const ownedInline = api._private.detectOverlays(root, {{appId: "code-editor", mode: "legacy-fidelity"}});

global.document.querySelectorAll = (selector) => {{
  if (selector === '[data-code-studio-panel="assistant"]') return [floatingAssistant];
  return [];
}};
const floating = api._private.detectOverlays(root, {{appId: "code-editor", mode: "legacy-fidelity"}});
console.log(JSON.stringify({{
  ownedInlineCount: ownedInline.length,
  floatingCount: floating.length,
  floatingClassification: floating[0]?.classification || ""
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertEqual(payload["ownedInlineCount"], 0)
        self.assertEqual(payload["floatingCount"], 1)
        self.assertEqual(payload["floatingClassification"], "diagnostic-overlay")




    def test_code_editor_generated_layout_contract_applies_without_raw_geometry(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(LAYOUT_CONTRACT_PATH))
        probe = f"""
global.window = {{}};
require({script_literal});
const api = window.MainComputerCodeEditorLayout;

function makeNode(selector) {{
  const attributes = {{}};
  return {{
    selector,
    attributes,
    setAttribute(name, value) {{ attributes[name] = String(value); }},
  }};
}}

const nodes = api.GENERATED_LAYOUT_CONTRACT.rules.map((rule) => makeNode(rule.selector));
const root = {{
  matches() {{ return false; }},
  querySelectorAll(selector) {{ return nodes.filter((node) => node.selector === selector); }},
}};
const result = api.applyGeneratedLayoutContract(root);
const draft = nodes.find((node) => node.selector === "#code-studio-runtime-draft");
console.log(JSON.stringify({{
  result,
  draft: draft.attributes,
  rawKeys: Object.keys(draft.attributes).filter((key) => /(?:left|top|width|height|x|y)$/i.test(key)),
}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(completed.stdout)
        self.assertTrue(payload["result"]["complete"])
        self.assertEqual(payload["result"]["missing"], [])
        self.assertEqual(payload["draft"]["data-mcel-layout-fill"], "parent")
        self.assertEqual(payload["draft"]["data-mcel-layout-overflow"], "scroll")
        self.assertEqual(payload["draft"]["data-mcel-layout-containment"], "paint-contained")
        self.assertEqual(payload["rawKeys"], [])

    def test_code_editor_layout_resolver_remediates_without_forgetting_preference(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not available")

        script_literal = json.dumps(str(LAYOUT_CONTRACT_PATH))
        probe = f"""
global.window = {{}};
require({script_literal});
const api = window.MainComputerCodeEditorLayout;
const authored = {{
  complete: true,
  missing: [],
  mismatches: [],
  units: JSON.parse(JSON.stringify(api.SAFE_DEFAULTS))
}};
const preferences = JSON.parse(JSON.stringify(api.DEFAULT_PREFERENCES));
const wide = api.resolveLayout({{
  viewport: {{width: 1600, height: 900}},
  authored,
  preferences,
  proofExpanded: false
}});
const medium = api.resolveLayout({{
  viewport: {{width: 1024, height: 720}},
  authored,
  preferences,
  proofExpanded: false
}});
const compact = api.resolveLayout({{
  viewport: {{width: 520, height: 600}},
  authored,
  preferences,
  proofExpanded: false
}});
const raw = api.normalizePreferences({{
  units: {{
    "code-editor.inspector": {{
      placement: "right",
      preferredShare: 0.24,
      left: 300,
      width: 400
    }}
  }}
}}, authored);
const hidden = api.applyOperationToPreferences(
  preferences,
  {{kind: "dock", userId: "code-editor.inspector", placement: "trigger"}},
  authored
);
const reopened = api.applyOperationToPreferences(
  hidden.preferences,
  {{kind: "collapse", userId: "code-editor.inspector", collapsed: false}},
  authored
);
const restored = api.resolveLayout({{
  viewport: {{width: 1600, height: 900}},
  authored,
  preferences: reopened.preferences,
  proofExpanded: false
}});
console.log(JSON.stringify({{wide, medium, compact, raw, hidden, reopened, restored}}));
"""
        completed = subprocess.run(
            [node, "-e", probe],
            check=True,
            capture_output=True,
            text=True,
        )
        result = json.loads(completed.stdout)

        self.assertEqual(result["wide"]["actual"]["explorer"], "left")
        self.assertEqual(result["wide"]["actual"]["inspector"], "right")
        self.assertEqual(result["wide"]["actual"]["proof"], "bottom")

        self.assertEqual(result["medium"]["preferred"]["inspector"], "right")
        self.assertEqual(result["medium"]["actual"]["inspector"], "bottom")
        self.assertTrue(result["medium"]["remediated"])

        self.assertEqual(result["compact"]["preferred"]["inspector"], "right")
        self.assertIn(result["compact"]["actual"]["inspector"], {"tab", "trigger"})
        self.assertIn(result["compact"]["capacity"], {"narrow", "compact"})

        violations = result["raw"]["rawGeometryViolations"]
        self.assertIn("preferences.units.code-editor.inspector.left", violations)
        self.assertIn("preferences.units.code-editor.inspector.width", violations)

        hidden_inspector = result["hidden"]["preferences"]["units"]["code-editor.inspector"]
        self.assertEqual(hidden_inspector["placement"], "right")
        self.assertTrue(hidden_inspector["collapsed"])
        self.assertFalse(result["reopened"]["preferences"]["units"]["code-editor.inspector"]["collapsed"])
        self.assertEqual(result["restored"]["actual"]["inspector"], "right")

    def test_pretty_doc_explains_better_than_react_lane(self) -> None:
        doc = PRETTY_DOC.read_text(encoding="utf-8")
        expected = [
            "MCEL Code Studio",
            "React, Vue, Svelte, and Web Components are better choices",
            "source-safe-code-editor",
            "author-owned source is canonical",
            "generated editor chrome is runtime-only",
            "dirty runtime drafts do not serialize until committed",
            "Repair runtime chrome from the author-owned source",
            "Serialize clean source without generated runtime nodes",
        ]
        for text in expected:
            with self.subTest(text=text):
                self.assertIn(text, doc)
