"""C14: actual runtime route and Revision Service under a stalled external read."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

from main_computer import web_studio_glr_binding as binding
from main_computer import website_project_manifest as websites
from main_computer.viewport_routes_revision_service import ROOT, dispatch, scope_config
from main_computer.web_studio_project_routes import BASE, handle_web_studio_projects
from main_computer.web_studio_read_probe import run_read_probe


def git(path, *args):
    return subprocess.run(['git', '-C', str(path), '-c', 'user.name=C14',
                           '-c', 'user.email=c14@example.invalid', '-c', 'commit.gpgsign=false',
                           '-c', 'core.autocrlf=false', '-c', 'core.hooksPath=.git/c14-no-hooks', *args],
                          stdout=subprocess.DEVNULL, check=True, timeout=20)


def route(root, path, body=None):
    responses = []
    handler = SimpleNamespace(path=path,
        server=SimpleNamespace(debug_root=root, signal=lambda *a, **k: None),
        _read_json=lambda:body,
        _send_json=lambda data,status=200:responses.append((int(status), data)))
    handle_web_studio_projects(handler, 'GET' if body is None else 'POST')
    assert len(responses) == 1
    return responses[0]


class RuntimeReadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        git(self.root, 'init', '-q', '--template=')
        (self.root/'.gitignore').write_text('/runtime/websites/*\n/runtime/\n')
        git(self.root, 'add', '.gitignore')
        git(self.root, 'commit', '-qm', 'installation')
        project = websites.create_website_project(self.root, 'great-library', 'Great Library')
        self.site = project.path
        git(self.site, 'init', '-q', '--template=')
        (self.site/'.git/info').mkdir(exist_ok=True)
        (self.site/'.git/info/exclude').write_text('/site.json\n')
        (self.site/'great-library-runtime').mkdir()
        git(self.site, 'add', 'index.html')
        git(self.site, 'commit', '-qm', 'website')
        self.binding_path = self.root/binding.RELATIVE
        self.binding_path.parent.mkdir(parents=True, exist_ok=True)
        self.binding_path.write_text(json.dumps({'schema':binding.SCHEMA,
            'path':str(self.site/'great-library-runtime')}))
        self.env = patch.dict(os.environ, {
            'MAIN_COMPUTER_REVISION_READ_ROOTS':'',
            'MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS':'',
            'MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS':str(self.site)})
        self.env.start()
        self.addCleanup(self.env.stop)
        service = scope_config(SimpleNamespace(debug_root=self.root))
        service.register(str(self.site), 'Great Library')
        self.revision = websites._website_revision(project)

    def observe(self):
        service = scope_config(SimpleNamespace(debug_root=self.root))
        return dispatch(service, 'GET', ROOT+'/website-observation',
                        urlencode({'site':'great-library','revision':self.revision}), None)

    def run_stalled(self, mutation=None):
        entered, release = threading.Event(), threading.Event()
        real_probe = binding.run_read_probe
        def stalled(*args, **kwargs):
            entered.set()
            if not release.wait(30):
                raise RuntimeError('test failed to release read')
            return real_probe(*args, **kwargs)
        with patch.object(binding, 'run_read_probe', stalled), ThreadPoolExecutor(2) as pool:
            running = pool.submit(route, self.root, BASE+'/runtime?site=great-library')
            try:
                self.assertTrue(entered.wait(10), 'runtime never reached nested Git probe')
                status, observed = pool.submit(self.observe).result(timeout=20)
                self.assertEqual(status, 200)
                self.assertTrue(observed['ok'])
                self.assertEqual(observed['ownership'], 'independent')
                self.assertFalse(running.done())
                if mutation:
                    pool.submit(mutation).result(timeout=10)
                    self.assertFalse(running.done())
            finally:
                release.set()
            return running.result(timeout=20)

    def test_revision_observation_does_not_wait_for_runtime_probe(self):
        status, value = self.run_stalled()
        self.assertEqual(status, 200)
        self.assertEqual(value['revision'], self.revision)

    def test_real_save_wins_and_stale_runtime_read_is_refused(self):
        def save():
            status, value = route(self.root, BASE+'/save', {
                'site_id':'great-library', 'revision':self.revision,
                'file':'css','body':'/* changed during stalled runtime read */'})
            self.assertEqual(status, 200)
            self.assertNotEqual(value['revision'], self.revision)
        status, value = self.run_stalled(save)
        self.assertEqual(status, 409)
        self.assertFalse(value['ok'])
        self.assertIn('changed during runtime observation', value['error'])

    def test_binding_change_refuses_stale_read_even_with_same_site_revision(self):
        def change_binding():
            from main_computer.website_mutation_authority import authority
            with authority(self.root):
                self.binding_path.unlink()
        status, value = self.run_stalled(change_binding)
        self.assertEqual(status, 409)
        self.assertFalse(value['ok'])
        self.assertEqual(websites._website_revision(
            websites.load_website_project(self.root, 'great-library')), self.revision)

    def test_runtime_post_retains_mutation_authority(self):
        from main_computer.website_mutation_authority import LOCK
        entered, release = threading.Event(), threading.Event()
        real_probe = binding.run_read_probe
        def stalled(*args, **kwargs):
            entered.set()
            if not release.wait(30):
                raise RuntimeError('test failed to release read')
            return real_probe(*args, **kwargs)
        body = {'site_id':'great-library','revision':self.revision,
                'operation':'configure-backend','confirm':True,
                'config':json.dumps({'runtimes':[]})}
        with patch.object(binding,'run_read_probe',stalled), ThreadPoolExecutor(1) as pool:
            running = pool.submit(route, self.root, BASE+'/runtime', body)
            try:
                self.assertTrue(entered.wait(10))
                acquired = LOCK.acquire(timeout=0.25)
                if acquired:
                    LOCK.release()
                self.assertFalse(acquired, 'mutation lost outer authority')
            finally:
                release.set()
            status, value = running.result(timeout=20)
        self.assertEqual(status, 200)
        self.assertEqual(value['runtime']['config'], {'runtimes':[]})

    def test_invalid_route_keeps_exact_address_admission(self):
        for query in ('site=great-library&site=other-site', 'site=../great-library',
                      'site=Great-Library', 'site=great-library&extra=1', ''):
            self.assertEqual(route(self.root, BASE+'/runtime?'+query)[0], 400)


class FileProbeTests(unittest.TestCase):
    def test_real_output_failure_and_timeout(self):
        args = [sys.executable, '-c', 'import sys;sys.stdout.write("ok");sys.stderr.write("note")']
        result = run_read_probe(args, timeout=5, check=True)
        self.assertEqual((result.stdout, result.stderr, result.returncode), (b'ok', b'note', 0))
        with self.assertRaises(subprocess.CalledProcessError):
            run_read_probe([sys.executable, '-c','raise SystemExit(7)'],timeout=5,check=True)
        then = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            run_read_probe([sys.executable, '-c','import time;time.sleep(15)'],timeout=0.25)
        self.assertLess(time.monotonic()-then, 8)

    def test_inherited_output_handle_does_not_hold_read_open(self):
        # A descendant keeps the standard output handles open until a marker
        # appears. The probe must return before we release that descendant.
        with tempfile.TemporaryDirectory() as folder:
            gate = Path(folder)/'release'
            done = Path(folder)/'done'
            child = ("import pathlib,sys,time; g=pathlib.Path(sys.argv[1]); "
                     "end=time.monotonic()+12; "
                     "exec('while not g.exists() and time.monotonic()<end: time.sleep(0.05)'); "
                     "pathlib.Path(sys.argv[2]).touch()")
            parent = ("import subprocess,sys; "
                      "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2],sys.argv[3]], "
                      "stdin=subprocess.DEVNULL,stdout=sys.stdout,stderr=sys.stderr); "
                      "print('parent complete',flush=True)")
            start = time.monotonic()
            try:
                result = run_read_probe([sys.executable,'-c',parent,child,str(gate),str(done)],timeout=4)
                self.assertEqual(result.stdout.strip(), b'parent complete')
                self.assertLess(time.monotonic()-start, 7)
                self.assertFalse(done.exists())
            finally:
                gate.touch()
                deadline = time.monotonic()+15
                while not done.exists() and time.monotonic()<deadline:
                    time.sleep(0.05)
            self.assertTrue(done.exists())

    def test_oversize_is_not_truncated_success(self):
        with patch('main_computer.web_studio_read_probe.MAX_OUTPUT', 8):
            with self.assertRaisesRegex(OSError, 'exceeds budget'):
                run_read_probe([sys.executable,'-c','print("123456789")'],timeout=5)


if __name__ == '__main__':
    unittest.main()
