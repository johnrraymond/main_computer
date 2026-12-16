from tools.native_managed import candidate, guest, run


def test_default_deadline_and_trace_unchanged(monkeypatch):
    monkeypatch.setattr(guest, 'REPORT', {})
    assert guest.msk_timeout() == 20
    assert 'PY3_SERVICE_GC_TRACE' not in guest.native_stable_hub_env()
    guest.REPORT['diagnostic_profile'] = guest.MSK_DIAGNOSTIC
    assert guest.msk_timeout() == 180
    assert guest.native_stable_hub_env()['PY3_SERVICE_GC_TRACE'] == '1'


def test_diagnostic_receipt_never_admitted_as_normal():
    assets={'slh-linux-x86_64':(1,'a'), 'seh-linux-x86_64':(2,'b')}
    prov={'kind':'LOCAL_UNPUBLISHED_FULL_SLH_CANDIDATE'}
    g={'lane':'combined','status':'PASS','gates':{n:{'status':'PASS'} for n in run.expected_gates('combined')},'executable_sha256':{'slh':'a','seh':'b'},'release_assets':{k:list(v) for k,v in assets.items()},'artifact_provenance':prov}
    row={'status':'PASS','guest':g}
    assert candidate.admit_guest('combined',row,assets,prov)
    assert not candidate.admit_guest('combined',row,assets,prov,diagnostic=True)
    g.update(diagnostic_profile=candidate.MSK_DIAGNOSTIC,msk_timeout_seconds=180)
    assert not candidate.admit_guest('combined',row,assets,prov)
    assert candidate.admit_guest('combined',row,assets,prov,diagnostic=True)
    assert candidate.DIAGNOSTIC_PASS!='LOCAL_CANDIDATE_REQUESTED_GATES_PASS'
    g['msk_timeout_seconds']=20
    assert not candidate.admit_guest('combined',row,assets,prov,diagnostic=True)


def test_samples_are_saved_on_failure(tmp_path,monkeypatch):
    monkeypatch.setattr(guest,'OUT',tmp_path)
    monkeypatch.setattr(guest,'REPORT',{'diagnostic_profile':guest.MSK_DIAGNOSTIC,'gates':{}})
    def fail():raise RuntimeError('timeout')
    assert not guest.sampled_gate('MSK',fail,[])
    assert len(guest.REPORT['gates']['MSK']['diagnostic_samples'])>=2
    assert guest.REPORT['gates']['MSK']['status']=='FAIL'
