from main_computer.worker_calibration_dial import (
    advertisement, dial_shape, record_from_result, start_calibration)

ROWS=[{"context_tokens":c,"prefill_seconds":2.333+0.001173*c,
       "measured_tps":1/(0.10196+2.19e-6*c)} for c in (0,1000,2000,4000,8000,16000)]

def test_record_glm_buckets_and_shape():
    rec=record_from_result({"model":"qwen4:35b-a3b-q4_K_M","fake":False,"rows":ROWS},
                           slug="s1",report="/tmp/report.html")
    assert rec["buckets"]["0"]["advertised_bucket_tps"]==8
    assert rec["buckets"]["16000"]["advertised_bucket_tps"]==6
    shape=dial_shape(rec)
    assert shape["calibrationState"]=="READY"
    assert shape["source"]=="measured-calibration"
    assert "price under 50" in shape["priceUnderWarning"]
    assert "total(C,N)=" in shape["glmEquation"]
    ad=advertisement(rec)
    assert ad["advertised_buckets"]["0"]==8 and ad["calibration_fake"] is False

def test_unavailable_named_not_assumed():
    shape=dial_shape(None)
    assert shape["calibrationState"]=="UNAVAILABLE"
    assert shape["bucketShort"]=="unavailable"
    assert advertisement(None)=={}

def test_fake_labeled():
    rec=record_from_result({"model":"m","fake":True,"rows":ROWS})
    assert dial_shape(rec)["source"]=="fake-calibration"

def test_single_flight(tmp_path):
    import threading, time
    gate=threading.Event()
    def runner():
        gate.wait(5)
        return record_from_result({"model":"m","fake":True,"rows":ROWS})
    first=start_calibration(runner, path=tmp_path/"rec.json")
    second=start_calibration(runner, path=tmp_path/"rec.json")
    assert first["started"] is True and second["started"] is False
    gate.set(); time.sleep(0.3)

def test_progress_reported_while_running():
    import main_computer.worker_calibration_dial as dial
    with dial._LOCK:
        dial._PROGRESS.update({"step":"measuring context 8000","done":5,"total":7,"started":0})
    shape=dial_shape(None, running=True)
    assert shape["progressStep"]=="measuring context 8000"
    assert shape["progressPercent"]=="71%"
    assert "elapsed" in shape["progressElapsed"]

def test_cancel_flag():
    import main_computer.worker_calibration_dial as dial
    with dial._LOCK:
        dial._RUNNING=True
    try:
        result=dial.cancel_calibration()
        assert result["cancelled"] is True
        assert dial._CANCEL is True
    finally:
        with dial._LOCK:
            dial._RUNNING=False; dial._CANCEL=False

def test_speed_promise_override_warning():
    rec=record_from_result({"model":"m","fake":True,"rows":ROWS})
    over=dial_shape(rec, speed_promise_bucket=20)
    assert "WARNING" in over["speedPromiseWarning"]
    under=dial_shape(rec, speed_promise_bucket=5)
    assert "within" in under["speedPromiseWarning"]
    assert advertisement(rec, speed_promise_bucket=5)["speed_promise_bucket"]==5.0

def test_calibration_forces_promise_bucket():
    rec=record_from_result({"model":"m","fake":True,"rows":ROWS})
    shape=dial_shape(rec, speed_promise_bucket="")
    assert shape["speedPromiseBucket"]=="8"
    assert "forced by calibration" in shape["speedPromiseWarning"]
    assert dial_shape(None)["speedPromiseBucket"]==""

def test_terminal_summary_preserves_last_progress(tmp_path):
    import main_computer.worker_calibration_dial as dial
    with dial._LOCK:
        dial._RUNNING=False; dial._CANCEL=False
        dial._PROGRESS.update({"step":"measured context 8000: 8.10 tps, prefill 11.83s","done":5,"total":7,"started":0})
        dial._LAST_OUTCOME={"error":"calibration cancelled by worker","cancelled":True,"glm":None}
        dial._LAST_PATH=(tmp_path/"rec.json").resolve()
    snap=dial.calibration_snapshot(tmp_path/"rec.json")
    assert snap["calibrationLifecycle"]["phase"]=="CANCELED"
    assert "measured context 8000" in snap["calibrationLifecycle"]["progressSummary"]
    assert "8.10 tps" in snap["calibrationDial"]["progressStep"]

def test_real_calibrate_publishes_structured_behavior():
    from tools.worker_calibration import calibrate
    seen=[]
    class Runtime:
        def generate(self, prompt, **kw):
            return {"decode_seconds":10.0,"prefill_seconds":2.5,
                    "predicted_tps":8.0,"text":"x "*80}
        def close(self): pass
    calibrate(runtime=Runtime(), progress=lambda *a: seen.append(a))
    behavior=[a[3] for a in seen if len(a)>3]
    assert behavior and behavior[-1]["measuredTps"]==8.0
    assert behavior[-1]["prefillSeconds"]==2.5

def test_measurement_revision_exposed_and_terminal_100(tmp_path):
    import main_computer.worker_calibration_dial as dial, time
    rec=record_from_result({"model":"m","fake":True,"rows":ROWS})
    result=dial.start_calibration(lambda: rec, path=tmp_path/"rec.json")
    assert result["started"] is True
    for _ in range(50):
        snap=dial.calibration_snapshot(tmp_path/"rec.json")
        if snap["calibrationLifecycle"]["phase"]=="COMPLETED": break
        time.sleep(0.05)
    assert snap["calibrationLifecycle"]["phase"]=="COMPLETED"
    assert "measurementRevision" in snap["calibrationLifecycle"]
    assert snap["calibrationDial"]["progressPercent"]=="100%"
