"""WUI01A isolated calibration qualification; no real AI or Hub calls."""
from pathlib import Path
import json
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from main_computer import worker_calibration_dial as dial
from main_computer.mcel_worker_application import compile_worker_application, render_worker_page

ROOT = Path(__file__).resolve().parents[1]
PORT = ROOT / "main_computer/web/applications/scripts/mcel-semantic-worker-ports.js"
RUNTIME = ROOT / "main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js"


class CalibrationLifecycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "record.json"
        self.threads = []
        original = threading.Thread
        def track(*args, **kwargs):
            worker = original(*args, **kwargs)
            self.threads.append(worker)
            return worker
        patcher = patch.object(dial.threading, "Thread", side_effect=track)
        patcher.start()
        self.addCleanup(patcher.stop)

    def snapshot(self):
        return dial.calibration_snapshot(self.path)["calibrationLifecycle"]

    def controlled(self):
        ready, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def runner():
            ready.set()
            if not release.wait(10):
                raise RuntimeError("test synchronization failure")
            return dial.record_from_result({"model": "test", "fake": True, "rows": [
                {"context_tokens":0,"prefill_seconds":1,"measured_tps":10},
                {"context_tokens":16000,"prefill_seconds":2,"measured_tps":8}]})
        return ready, release, runner

    def finish(self, release):
        release.set()
        self.threads[-1].join(10)
        self.assertFalse(self.threads[-1].is_alive())

    def test_cancellation_single_flight_and_stale_restart(self):
        initial = self.snapshot()
        self.assertEqual(initial["phase"], "IDLE")
        ready, release, runner = self.controlled()
        self.assertTrue(dial.start_calibration(runner,self.path,expected_revision=initial["revision"])["started"])
        self.assertTrue(ready.wait(5))
        running = self.snapshot()
        self.assertEqual((running["phase"],running["canStart"],running["canCancel"]),("RUNNING",False,True))
        self.assertFalse(dial.start_calibration(runner,self.path,expected_revision=initial["revision"])["started"])
        self.assertFalse(dial.start_calibration(runner,self.path,expected_revision=running["revision"])["started"])
        self.assertTrue(dial.cancel_calibration(running["revision"])["cancelled"])
        pending = self.snapshot()
        self.assertEqual((pending["phase"],pending["canStart"],pending["canCancel"]),("CANCELLING",False,False))
        self.assertFalse(dial.cancel_calibration(pending["revision"])["cancelled"])
        self.finish(release)
        terminal = self.snapshot()
        self.assertEqual((terminal["phase"],terminal["canStart"],terminal["canCancel"]),("CANCELED",True,False))
        self.assertLess(initial["revision"],running["revision"])
        self.assertLess(running["revision"],pending["revision"])
        self.assertLess(pending["revision"],terminal["revision"])
        self.assertIsNone(dial.load_record(self.path))
        self.assertTrue(json.loads(self.path.read_text())["cancelled"])
        self.assertFalse(dial.cancel_calibration(running["revision"])["cancelled"])
        self.assertFalse(dial.start_calibration(runner,self.path,expected_revision=initial["revision"])["started"])
        ready, release, runner = self.controlled()
        self.assertTrue(dial.start_calibration(runner,self.path,expected_revision=terminal["revision"])["started"])
        self.assertTrue(ready.wait(5))
        self.assertFalse(dial.cancel_calibration(running["revision"])["cancelled"])
        self.finish(release)
        self.assertEqual(self.snapshot()["phase"],"COMPLETED")
        self.assertIsNotNone(dial.load_record(self.path))
        self.assertFalse(dial.cancel_calibration(self.snapshot()["revision"])["cancelled"])

    def test_failure_visible_without_advertisement(self):
        def runner():
            raise ValueError("test failure")
        self.assertTrue(dial.start_calibration(runner,self.path,expected_revision=self.snapshot()["revision"])["started"])
        self.threads[-1].join(5)
        self.assertFalse(self.threads[-1].is_alive())
        observed=dial.calibration_snapshot(self.path)
        self.assertEqual(observed["calibrationLifecycle"]["phase"],"FAILED")
        self.assertTrue(observed["calibrationLifecycle"]["canStart"])
        self.assertIn("test failure",observed["calibrationDial"]["calibrationError"])
        self.assertIsNone(dial.load_record(self.path))

    def test_compiled_control_and_read_only_lifecycle(self):
        ir, plan = compile_worker_application()
        nodes={x["id"].split(".")[-1]:x for x in ir["surfaces"][0]["nodes"]}
        intents={x["id"]:x for x in ir["intents"]}
        start, cancel = nodes["calibrate-worker"], nodes["cancel-calibration"]
        self.assertEqual(start["visibleWhen"]["all"][1]["equals"],False)
        self.assertEqual(cancel["visibleWhen"]["all"][1]["equals"],True)
        self.assertEqual(start["enabledWhen"]["path"],"canStart")
        self.assertEqual(cancel["enabledWhen"]["path"],"canCancel")
        self.assertEqual(start["labelByState"]["labels"]["CANCELLING"],"Canceling…")
        for ident in ("intent:calibrate-worker","intent:cancel-calibration"):
            self.assertEqual(intents[ident]["resultBindings"],[])
            self.assertEqual(intents[ident]["requestArguments"][0]["state"]["ref"],"state:calibration-progress")
        self.assertEqual(intents["intent:refresh-calibration-progress"]["resultBindings"][0]["target"]["ref"],"state:calibration-progress")
        result=subprocess.run(["node","-e",
            "require(process.argv[1]);const [ir,p]=JSON.parse(require('fs').readFileSync(0,'utf8'));McelSemanticOperationalRuntime.contract(ir,p);",
            str(RUNTIME)],input=json.dumps([ir,plan]),text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertNotIn("calibration-progress-beside-buttons",render_worker_page())

    def test_http_handler_requires_observed_revision(self):
        # Isolate the exact route method from its host: this export omits the
        # game manifest needed when importing the full viewport module.
        import ast
        from http import HTTPStatus
        source=ROOT / "main_computer/viewport_routes_energy.py"
        module=ast.parse(source.read_text())
        owner=next(n for n in module.body if isinstance(n,ast.ClassDef) and n.name=="ViewportEnergyRoutesMixin")
        methods=[n for n in owner.body if isinstance(n,ast.FunctionDef) and n.name=="_handle_worker_calibration"]
        scope={"HTTPStatus":HTTPStatus}
        exec(compile(ast.Module(body=methods,type_ignores=[]),str(source),"exec"),scope)
        handler=scope["_handle_worker_calibration"]
        class Host:
            def __init__(self,body,local=True): self.body=body; self.local=local; self.sent=None
            def _worker_ui_client_is_local(self): return self.local
            def _read_json(self): return self.body
            def _send_json(self,data,status=HTTPStatus.OK): self.sent=(status,data)
            def _load_worker_settings(self): return {}
            def _worker_calibration_snapshot(self,settings): return dial.calibration_snapshot(self.path)
        with patch.object(dial,"start_calibration",return_value={"started":False,"state":"STALE_OBSERVATION"}) as start, \
             patch.object(dial,"cancel_calibration",return_value={"cancelled":True,"state":"CANCELLING"}) as cancel:
            for body in ({},{"action":"oops","expectedRevision":1},{"action":"cancel","expectedRevision":True},[]):
                host=Host(body); handler(host)
                self.assertEqual(host.sent[0],HTTPStatus.BAD_REQUEST)
            host=Host({"action":"calibrate","expectedRevision":1},False);handler(host)
            self.assertEqual(host.sent[0],HTTPStatus.FORBIDDEN)
            start.assert_not_called();cancel.assert_not_called()
            host=Host({"action":"calibrate","expectedRevision":1});host.path=self.path;handler(host)
            start.assert_called_once_with(expected_revision=1)
            self.assertFalse(host.sent[1]["started"])
            host=Host({"action":"cancel","expectedRevision":2});host.path=self.path;handler(host)
            cancel.assert_called_once_with(expected_revision=2)
            self.assertTrue(host.sent[1]["cancelled"])

    def test_generated_buttons_in_browser(self):
        try:
            from playwright.sync_api import sync_playwright
            from test_mcel_worker_hub_navigation import MOCK_LOCAL_BACKEND
        except ImportError as exc:
            self.skipTest("Browser test dependencies unavailable: " + str(exc))
        import shutil
        with sync_playwright() as pw:
            try:
                chrome=shutil.which("chromium") or shutil.which("chromium-browser")
                browser=pw.chromium.launch(headless=True, **({"executable_path":chrome} if chrome else {}))
            except Exception as exc:
                self.skipTest("Chromium unavailable: " + str(exc))
            try:
                page=browser.new_page(viewport={"width":1280,"height":800})
                page.on("dialog",lambda dialog:dialog.accept())
                page.set_default_timeout(15000)
                page.evaluate(MOCK_LOCAL_BACKEND)
                page.evaluate("""dial => {
                  const original=window.fetch;
                  let revision=1;
                  const life=phase=>({phase,revision,canStart:!['RUNNING','CANCELLING'].includes(phase),
                    canCancel:phase==='RUNNING',progressSummary:phase});
                  window.calibrationLife=life('IDLE');
                  window.calibrationWrites=[];
                  window.finishCalibration=()=>{revision++;window.calibrationLife=life('CANCELED');};
                  window.fetch=async(url,options={})=>{
                    if(String(url).endsWith('/calibration')){
                      const body=JSON.parse(options.body);
                      window.calibrationWrites.push(body);
                      if(body.expectedRevision!==revision)throw Error('stale command');
                      revision++;
                      if(body.action==='calibrate'){
                        window.calibrationLife=life('RUNNING');
                        const captured=window.calibrationLife;
                        await new Promise(resolve=>window.releaseCalibrationStart=resolve);
                        return {ok:true,status:200,json:async()=>({ok:true,started:true,calibrationLifecycle:captured})};
                      }
                      window.calibrationLife=life('CANCELLING');
                      return {ok:true,status:200,json:async()=>({ok:true,cancelled:true,calibrationLifecycle:window.calibrationLife})};
                    }
                    const response=await original(url,options);
                    if(!String(url).endsWith('/mcel-observation'))return response;
                    const data=await response.json();
                    return {...response,json:async()=>({...data,calibrationDial:dial,calibrationLifecycle:window.calibrationLife})};
                  };
                }""",dial.dial_shape(None))
                page.set_content(render_worker_page(),wait_until="domcontentloaded",timeout=30000)
                page.wait_for_function("window.__mcelWorker?.app.readState('state:selected-network')==='testnet'")
                page.locator('[data-mcel-purpose="navigation"] [data-value="worker"]').click()
                start=page.locator('[data-intent="intent:calibrate-worker"]')
                cancel=page.locator('[data-intent="intent:cancel-calibration"]')
                from playwright.sync_api import expect
                expect(start).to_be_visible()
                expect(start).to_be_enabled()
                expect(cancel).to_be_hidden()
                start.click()
                expect(cancel).to_be_visible()
                expect(start).to_be_hidden()
                cancel.click()
                expect(start).to_have_text("Canceling…")
                expect(start).to_be_disabled()
                expect(cancel).to_be_hidden()
                page.evaluate("window.releaseCalibrationStart()")
                page.evaluate("window.finishCalibration()")
                expect(start).to_have_text("Calibrate")
                expect(start).to_be_enabled()
                expect(cancel).to_be_hidden()
                self.assertEqual(page.evaluate("window.calibrationWrites"),
                    [{"action":"calibrate","expectedRevision":1},{"action":"cancel","expectedRevision":2}])
            finally:
                browser.close()

    def test_real_worker_port_with_out_of_order_replies(self):
        script = ROOT / "tests/worker_wui01a_port.cjs"
        result=subprocess.run(["node",str(script),str(PORT)],text=True,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


if __name__ == "__main__":
    unittest.main()
