import hashlib
import json
from pathlib import Path
import shutil
import sys

import pytest
from tools.python3_to_bend2 import b03_native_diagnostic as diag

pytestmark = pytest.mark.skipif(sys.platform != 'linux' or not shutil.which('timeout'), reason='Linux shell fixtures')


def fixture(tmp_path, body):
    fake=tmp_path/'bend-fixture'
    fake.write_text('#!/bin/sh\nif [ "$1" = version ]; then echo "bend 2.0.40"; exit 0; fi\n'+body+'\n')
    fake.chmod(0o700)
    root=tmp_path/'repo';root.mkdir()
    src=b'def x(): pass\n';(root/'x.py').write_bytes(src)
    old=root/'previous';(old/'actual_hub').mkdir(parents=True)
    code=b'def main() -> U64:\n  0\n';(old/'actual_hub/program.bend').write_bytes(code)
    (old/'report.json').write_text(json.dumps({'actual_entry':{'bend_sha256':hashlib.sha256(code).hexdigest(),'source_sha256':{'x.py':hashlib.sha256(src).hexdigest()}}}))
    return fake,root,old


def test_silent_compiler_failure(tmp_path):
    fake,root,old=fixture(tmp_path,'exit 1')
    out=root/'diag';report=diag.run(root,old,out,bend=str(fake),timeout=10)
    log=(out/'compiler.stderr.raw').read_bytes()
    assert report['status']=='FAILED' and report['exit_code']==1
    assert b'STAGING_END' in log and b'COMPILER_END rc=1' in log and b'SHELL_EXIT rc=1' in log
    assert b'ARTIFACT_CHECK_BEGIN' not in log


def test_artifact_failure_is_distinct(tmp_path):
    fake,root,old=fixture(tmp_path,'exit 0')
    out=root/'diag';report=diag.run(root,old,out,bend=str(fake),timeout=10)
    log=(out/'compiler.stderr.raw').read_bytes()
    assert report['status']=='FAILED' and report['exit_code']==1
    assert b'COMPILER_END rc=0' in log and b'ARTIFACT_CHECK_BEGIN' in log and b'ARTIFACT_CHECK_END' not in log


def test_artifact_protocol_preserved(tmp_path):
    fake,root,old=fixture(tmp_path,'cp /bin/true "$3"; chmod +x "$3"')
    out=root/'diag';report=diag.run(root,old,out,bend=str(fake),timeout=10)
    assert report['status']=='NATIVE_BUILT_NOT_CERTIFIED'
    assert (out/'program.bin').read_bytes()==Path('/bin/true').read_bytes()
    assert b'ARTIFACT_CHECK_END' in (out/'compiler.stderr.raw').read_bytes()


def test_changed_source_refused(tmp_path):
    fake,root,old=fixture(tmp_path,'exit 0')
    (root/'x.py').write_text('changed')
    report=diag.run(root,old,root/'diag',bend=str(fake),timeout=10)
    assert report['status']=='FAILED' and 'source changed' in report['diagnostic']
    assert not (root/'diag/compiler.stdout.raw').exists()


def test_deadline(tmp_path):
    fake,root,old=fixture(tmp_path,'sleep 60')
    out=root/'diag';report=diag.run(root,old,out,bend=str(fake),timeout=1)
    assert report['status']=='FAILED' and report['exit_code']==124
    assert b'COMPILER_END rc=124' in (out/'compiler.stderr.raw').read_bytes()


def test_companion_staging(tmp_path):
    fake,root,old=fixture(tmp_path,'test -s native_scalar_effects.c && test -f native_scalar_effects.js || exit 71; cp /bin/true "$3"; chmod +x "$3"')
    code=b'def PyNative.scalar(x: U64) -> U64:\n  x\n'
    (old/'actual_hub/program.bend').write_bytes(code)
    manifest=json.loads((old/'report.json').read_text());manifest['actual_entry']['bend_sha256']=hashlib.sha256(code).hexdigest();(old/'report.json').write_text(json.dumps(manifest))
    report=diag.run(root,old,root/'diag',bend=str(fake),timeout=10)
    assert report['status']=='NATIVE_BUILT_NOT_CERTIFIED'
    assert set(report['current_runtime_sha256'])=={'native_scalar_effects.c','native_scalar_effects.js'}
