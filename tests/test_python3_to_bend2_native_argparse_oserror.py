"""Native argparse --help and OSError message parity with CPython."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'tools' / 'python3_to_bend2'

HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "bakeoff_primitives.h"
#include "native_scalar_runtime.h"
#include "service_objects.h"
static SORef txt(const char*s){return so_text(PY3_SOBJ_STR,s);}
static SORef none(void){return so_new(PY3_SOBJ_NONE);}
static SORef boolean(int v){return so_num(PY3_SOBJ_BOOL,v);}
int main(int argc,char**argv){
 if(argc>1&&!strcmp(argv[1],"read")){
  SORef a[]={txt("absent.json")};SORef pr=so_primitive("path",a,1);
  SORef b[]={pr,none()};SORef r=so_primitive("read_text",b,2);SOValue*v=so_get(r);
  printf("%s: %s\n",v->tag,v->text);return 0;}
 SORef args[]={txt("Run one concrete stable Hub from a topology file."),boolean(1),boolean(1)};
 SORef pr=so_primitive("argparser",args,3);SOValue*p=so_get(pr);
 struct{const char*f;int req;const char*act;const char*h;} spec[]={
  {"--topology",1,"store","Path to a stable Hub topology JSON file."},
  {"--hub-id",1,"store","Concrete hub_id from the topology to serve."},
  {"--bind-host",0,"store","Override bind host for tests/dev. Defaults to the host in the concrete hub_url."},
  {"--bind-port",0,"store","Override bind port for tests/dev. Defaults to the port in the concrete hub_url."},
  {"--print-identity",0,"store_true","Print this Hub's resolved identity as JSON and exit."}};
 for(int i=0;i<5;i++){SORef a[]={pr,txt(spec[i].f),txt("str"),none(),boolean(spec[i].req),txt(spec[i].act),txt(spec[i].h),none()};
  if(!so_argadd(p,a,8))return 2;}
 SORef inp[]={pr,none()};so_primitive("argparse",inp,2);return 3;
}
'''


class NativeParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
        if not cc:
            raise unittest.SkipTest('no C compiler')
        cls.tmp = tempfile.TemporaryDirectory()
        work = Path(cls.tmp.name)
        for header in SRC.glob('*.h'):
            shutil.copy(header, work / header.name)
        shutil.copy(SRC / 'native_crypto.c', work / 'native_crypto.c')
        (work / 'harness.c').write_text(HARNESS, encoding='utf-8')
        cls.exe = work / 'service-elf'
        subprocess.run([cc, '-w', '-o', str(cls.exe), str(work / 'harness.c'),
                        '-lpthread', '-lm', '-ldl'], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_help_matches_cpython(self):
        parser = argparse.ArgumentParser(
            prog='service-elf',
            description='Run one concrete stable Hub from a topology file.')
        parser.add_argument('--topology', required=True,
                            help='Path to a stable Hub topology JSON file.')
        parser.add_argument('--hub-id', required=True,
                            help='Concrete hub_id from the topology to serve.')
        parser.add_argument('--bind-host', help='Override bind host for tests/dev. '
                            'Defaults to the host in the concrete hub_url.')
        parser.add_argument('--bind-port', help='Override bind port for tests/dev. '
                            'Defaults to the port in the concrete hub_url.')
        parser.add_argument('--print-identity', action='store_true',
                            help="Print this Hub's resolved identity as JSON and exit.")
        env = dict(os.environ, COLUMNS='80')
        run = subprocess.run([str(self.exe), '--help'], capture_output=True,
                             text=True, env=env)
        self.assertEqual(run.returncode, 0)
        self.assertEqual(run.stdout, parser.format_help())
        self.assertEqual(run.stderr, '')

    def test_missing_file_error_matches_cpython(self):
        run = subprocess.run([str(self.exe), 'read'], capture_output=True,
                             text=True, cwd=self.tmp.name)
        self.assertEqual(run.returncode, 0)
        self.assertEqual(
            run.stdout.strip(),
            "FileNotFoundError: [Errno 2] No such file or directory: 'absent.json'")


if __name__ == '__main__':
    unittest.main()
