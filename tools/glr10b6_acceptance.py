"""GLR10B6 evidence driver. No live remote publication or production source edits."""
from __future__ import annotations

import argparse
import codecs
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    'A': (
        'tests/test_glr10b6_integrated_workflow.py',
        'tests/test_glr10b6_acceptance_driver.py',
        'tests/test_revision_service_repository_ownership.py',
        'tests/test_revision_service_website_production.py',
        'tests/test_revision_service_website_origin.py',
        'tests/test_revision_control_main02b.py::test_origin_publication',
        'tests/test_great_library_source_checkout.py',
        'tests/test_web_studio_repository_archive.py',
        'tests/test_great_library_site_build.py',
        'tests/test_great_library_public_frontend_readiness.py',
        'tests/test_great_library_author_frontend.py',
    ),
    'B': (
        'tests/test_web_studio_repository_observation.py',
        'tests/test_mcel_web_studio_ws07.py',
        'tests/test_mcel_code_editor_repository.py::test_real_source_routes_keep_same_names_separate',
        'tests/test_mcel_code_editor_repository.py::test_actual_editor_restores_repository_tabs_and_active_file',
        'tests/test_mcel_code_editor_workspace_completion.py::test_real_file_explorer_resolves_exact_code_target_and_directory',
    ),
}


def now():
    return datetime.now(timezone.utc).isoformat()


def xml_result(path):
    cases = list(ET.parse(path).getroot().iter('testcase'))
    if not cases:
        raise ValueError('No test cases in JUnit evidence')
    counts = dict(passed=0, failed=0, errors=0, skipped=0)
    skipped = []
    for case in cases:
        kind = next((tag for tag in ('error','failure','skipped') if case.find(tag) is not None), None)
        counts[{None:'passed','error':'errors','failure':'failed','skipped':'skipped'}[kind]] += 1
        if kind == 'skipped':
            skipped.append({'test':case.get('classname','')+'::'+case.get('name',''),
                            'reason':case.find('skipped').get('message','')})
    return counts, skipped


def stream_group(command, *, cwd, env, log, timeout, stage, heartbeat=15):
    """Tee the child's durable log to the terminal, including partial pytest lines.

    Polling the file avoids blocking on a silent child or a pipe on Windows.
    Preserve timeout semantics and retain the log even when the group fails.
    """
    started = time.monotonic()
    next_heartbeat = started + heartbeat
    decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')

    def display(text):
        if text:
            encoding = getattr(sys.stdout, 'encoding', None) or 'utf-8'
            sys.stdout.write(text.encode(encoding, errors='backslashreplace').decode(encoding))
            sys.stdout.flush()

    with log.open('wb') as stream, log.open('rb') as reader:
        child = subprocess.Popen(command, cwd=cwd, env=env, stdout=stream,
                                 stderr=subprocess.STDOUT)
        try:
            while True:
                display(decoder.decode(reader.read(65536)))
                code = child.poll()
                if code is not None:
                    while chunk := reader.read(65536):
                        display(decoder.decode(chunk))
                    display(decoder.decode(b'', final=True))
                    return code
                current = time.monotonic()
                if current - started >= timeout:
                    raise subprocess.TimeoutExpired(command, timeout)
                if current >= next_heartbeat:
                    print(f'\nGLR10B6 {stage} RUNNING elapsed={current-started:.0f}s '
                          f'timeout={timeout}s (child active)', flush=True)
                    next_heartbeat = current + heartbeat
                time.sleep(min(0.2, max(0, started + timeout - current)))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
            # On timeout/interruption, show any final bytes already written.
            while chunk := reader.read(65536):
                display(decoder.decode(chunk))


def tests(stage, folder, timeout):
    xml = folder / (stage+'.xml'); log = folder / (stage+'.log')
    started = time.monotonic()
    result = {'status':'FAIL','tests':list(GROUPS[stage]),'log':str(log),'junit':str(xml)}
    with tempfile.TemporaryDirectory(prefix='glr10b6-') as temporary:
        temp = Path(temporary)
        # Never use real user Git credentials or global config in disposable tests.
        env = {k:v for k,v in os.environ.items() if not k.upper().startswith(('GIT_', 'MAIN_COMPUTER_REVISION_'))}
        env.pop('PYTEST_ADDOPTS',None); env.pop('PYTEST_PLUGINS',None)
        config = temp/'gitconfig'; config.write_bytes(b'')
        env.update(GIT_CONFIG_GLOBAL=str(config), GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0',
                   GCM_INTERACTIVE='Never', MCEL_WS07_LIVE_NAVIGATION='1', PYTHONDONTWRITEBYTECODE='1',
                   PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8')
        command = [sys.executable,'-m','pytest','-v','--color=no','--durations=10','--confcutdir=tests','-p','no:cacheprovider',
                   '--basetemp',str(temp/'fixtures'),'--junitxml',str(xml),*GROUPS[stage]]
        print(f'GLR10B6 {stage} LOG {log}', flush=True)
        try:
            result['returncode'] = stream_group(command, cwd=ROOT, env=env, log=log,
                                               timeout=timeout, stage=stage)
        except subprocess.TimeoutExpired:
            result['reason'] = 'Test group timed out; inspect log; no qualification inferred'
        if xml.is_file():
            try:
                counts, skipped = xml_result(xml); result.update(counts=counts,skipped=skipped)
                if result.get('returncode') == 0 and not counts['failed'] and not counts['errors'] and counts['passed']:
                    result['status'] = 'INCOMPLETE' if counts['skipped'] else 'PASS'
            except (ValueError, ET.ParseError) as exc:
                result['reason'] = str(exc)
        else:
            result.setdefault('reason','JUnit evidence missing')
    result['elapsed_seconds'] = round(time.monotonic()-started,3)
    return result


def installed(root):
    """Only observe local checkout, binding, and current process configuration.
    Do not call website authority (which can recover pending mutation journals),
    registry initialization, Git credential lookup, or network preflight.
    """
    from main_computer.revision_service.service import Git
    from main_computer.revision_service.cutover import independent_website
    from main_computer.revision_service.publication_preflight import website_origin_grant, origin_target, CheckoutGit
    from main_computer.viewport_routes_revision_service import scope_config
    from main_computer.web_studio_glr_binding import inspect
    from tools.great_library_source import source_checkout
    from main_computer.website_project_manifest import load_website_project
    root = root.resolve(); site = root/'runtime/websites/great-library'
    git = Git()
    def snapshot():
        return {str(p): {'head':git.state(p), 'index_sha256':hashlib.sha256((p/'.git/index').read_bytes()).hexdigest()}
                for p in (root,site)}
    initial = snapshot()
    manifest = site/'site.json'; before = manifest.read_bytes()
    independent_website(root,site,git)
    project = load_website_project(root,'great-library')
    bound = inspect(root)
    checkout, package = source_checkout(root)
    if project.path != site or bound['status'] != 'registered' or checkout != site or Path(bound['path']) != package:
        raise ValueError('Actual Great Library project or runtime binding is not the nested checkout')
    service = scope_config(SimpleNamespace(debug_root=root))
    db = service.state_root/'registry.sqlite3'; row = None
    if db.is_file():
        # Read-only connection, no creation or migration of registry state.
        with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as conn:
            row = conn.execute('SELECT locked,archived FROM projects WHERE path_key=?', (os.path.normcase(str(site)),)).fetchone()
    grant = website_origin_grant(service,site)
    # The origin is a local Git config observation; no credential or network access.
    destination = origin_target(CheckoutGit(),site) if grant else None
    authorization = {'registry':'unregistered' if row is None else 'archived' if row[1] else 'locked' if row[0] else 'registered',
                     'local_write_scope':service.writable(site), 'origin_granted':bool(grant),
                     'origin_matches_grant':bool(grant and destination==grant)}
    if snapshot()!=initial or manifest.read_bytes()!=before:
        raise ValueError('Repository state changed during observation; rerun on a stable checkout')
    ready = authorization['registry']=='registered' and authorization['local_write_scope'] and authorization['origin_matches_grant']
    return {'status':'PASS' if ready else 'INCOMPLETE','scope':'local source and binding observation only',
            'runtime':bound,'repository':str(site),'head':initial[str(site)]['head'],
            'authorization':authorization,'authorization_ready':ready,
            'manifest_index_head_unchanged':True,'live_publication':'NOT_RUN','running_host_configuration_verified':False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage',choices=['all','A','B','C','D'],default='all')
    parser.add_argument('--timeout',type=int,default=3600,help='Seconds per disposable test group')
    args=parser.parse_args(argv)
    if args.timeout<1: parser.error('--timeout must be positive')
    selected = ('A','B','C') if args.stage=='all' else (args.stage,)
    folder=ROOT/'runtime/reports/glr10b6'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]); folder.mkdir(parents=True)
    report={'schema':'glr10b6.acceptance.v1','started_at':now(),'requested_stages':list(selected),
            'status':'RUNNING','stages':{s:{'status':'NOT_RUN'} for s in ('A','B','C','D')},
            'qualification':{'hosted_production_gateway':'NOT_RUN','live_github_publication':'NOT_RUN','complete_campaign_qualified':False}}
    path=folder/'report.json'
    def save():
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');tmp.replace(path)
    save();print('GLR10B6 REPORT',path,flush=True)
    for stage in selected:
        stage_started = time.monotonic()
        report['stages'][stage] = {'status':'RUNNING','started_at':now()}
        if stage in GROUPS:
            report['stages'][stage].update(log=str(folder/(stage+'.log')),junit=str(folder/(stage+'.xml')))
        save()
        print(f'GLR10B6 START {stage} ({selected.index(stage)+1}/{len(selected)})',flush=True)
        try:
            if stage == 'D':
                from tools.glr10b6_debug import run
                result = run(ROOT)
            else:
                result=tests(stage,folder,args.timeout) if stage in GROUPS else installed(ROOT)
        except Exception as exc:
            result={'status':'FAIL','reason':str(exc)}
        result.setdefault('elapsed_seconds',round(time.monotonic()-stage_started,3))
        report['stages'][stage]=result;save()
        print('GLR10B6',stage,result['status'],result.get('counts',result.get('reason','')),
              f"elapsed={result['elapsed_seconds']:.1f}s",flush=True)
        if stage == 'C' and 'authorization' in result:
            print('GLR10B6 C authorization:',json.dumps(result['authorization'],sort_keys=True),flush=True)
    states=[report['stages'][s]['status'] for s in selected]
    report['status']='FAIL' if 'FAIL' in states else 'INCOMPLETE' if 'INCOMPLETE' in states else 'PASS_REQUESTED_SCOPE'
    report['finished_at']=now();save();print('GLR10B6',report['status'],'REPORT',path,flush=True)
    return 0 if report['status']=='PASS_REQUESTED_SCOPE' else 1


if __name__=='__main__':
    raise SystemExit(main())
