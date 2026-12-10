import json, subprocess, zipfile
from pathlib import Path
import pytest
from tools import nanojev_sc15f_dependency_diagnostic as F

def test_fixture():
    p=subprocess.run(['node',str(Path(__file__).with_name('sc15f_dependency_fixture.js'))],capture_output=True,text=True,timeout=30)
    assert p.returncode==0,p.stderr
    assert 'SC15F_FIXTURE_PASS' in p.stdout

def test_wait_block_does_not_cross_tick_or_control():
    def frame(i,key=None):
        return {'state':{'i':i},'event':{'type':'action','receipt':{'key':key}} if key else {'type':'tick'}}
    frames=[frame(0),frame(1,'wait::::'),frame(2),frame(3,'wait::::'),frame(4,'wait::::'),frame(5,'route:1:2:energy:')]
    root,block=F.wait_fixture(frames)
    assert root=={'i':2} and [x['state']['i'] for x in block]==[3,4]

def test_archive_wrong_schema_refused(tmp_path):
    p=tmp_path/'invalid.zip'
    with zipfile.ZipFile(p,'w') as z:z.writestr('summary.json',json.dumps({'schema':'other'}))
    with pytest.raises(ValueError,match='SC15E_REPORT_TYPE'):F.read_archive(p)

def test_no_wait_fixture():
    with pytest.raises(ValueError,match='NO_WAIT_FIXTURE'):F.wait_fixture([{'state':{},'event':{'type':'authorization'}}])
