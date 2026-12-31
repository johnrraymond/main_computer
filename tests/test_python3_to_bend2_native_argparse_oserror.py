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
static void show(const char*label,SORef r){SOValue*rv=so_get(r);
 if(rv&&rv->kind==PY3_SOBJ_ERROR){printf("%s %s: %s\n",label,rv->tag,rv->text);return;}
 if(rv&&so_binary(rv)){printf("%s %s:%s\n",label,rv->kind==PY3_SOBJ_BYTEARRAY?"bytearray":"bytes",rv->text);return;}
 SORef a[]={r};SORef out=so_primitive("repr",a,1);SOValue*v=so_get(out);
 if(v)printf("%s %s\n",label,v->text);else printf("%s <null>\n",label);}
static SORef binop(const char*op,SORef x,SORef y){SORef a[]={x,y};return so_primitive(op,a,2);}
int main(int argc,char**argv){
 if(argc>1&&!strcmp(argv[1],"arith")){
  SORef t1a[]={txt("hub_url"),txt("cluster_id"),txt("chain_id")};
  SORef fields=so_primitive("tuple",t1a,3);
  SORef t2a[]={txt("account_id")};SORef extra=so_primitive("tuple",t2a,1);
  show("tuple",binop("add",fields,extra));
  SORef l1a[]={txt("a")};SORef l2a[]={txt("b")};
  show("list",binop("add",so_primitive("list",l1a,1),so_primitive("list",l2a,1)));
  SORef by=so_bytes_new("ab",2);SORef ba=so_bytearray_new(so_get(so_bytes_new("cd",2)));
  show("bytes+bytearray",binop("add",by,ba));
  show("bytearray+bytes",binop("add",ba,by));
  SORef s1a[]={txt("a"),txt("b"),txt("c")};SORef s2a[]={txt("b")};
  SORef set1=so_primitive("set",s1a,3),set2=so_primitive("set",s2a,1);
  SORef diff=binop("sub",set1,set2);SOValue*dv=so_get(diff);
  printf("set-sub count=%zu has-a=%d has-b=%d has-c=%d\n",dv?dv->count:0,
   dv&&so_lookup(dv,txt("a"))?1:0,dv&&so_lookup(dv,txt("b"))?1:0,dv&&so_lookup(dv,txt("c"))?1:0);
  show("tuple+list",binop("add",fields,so_primitive("list",l1a,1)));
  return 0;}
 if(argc>1&&!strcmp(argv[1],"slh")){
  const char*desc="SLH Organization Service \xe2\x80\x94 TLS only";
  SORef d=so_text_span(desc,strlen(desc));
  SORef args[]={d,boolean(1),boolean(1)};
  SORef pr=so_primitive("argparser",args,3);SOValue*p=so_get(pr);if(!p)return 4;
  SORef ch1[]={txt("run")};SORef choices=so_primitive("list",ch1,1);
  struct{const char*f;const char*t;int req;SORef def;SORef ch;} spec[]={
   {"command","str",0,none(),choices},
   {"--state-dir","Path",0,txt("slh-state"),none()},
   {"--parent-pid","int",1,none(),none()},
   {"--parent-created","float",1,none(),none()}};
  for(int i=0;i<4;i++){SORef a[]={pr,txt(spec[i].f),txt(spec[i].t),spec[i].def,boolean(spec[i].req),txt("store"),none(),spec[i].ch};
   if(!so_argadd(p,a,8))return 5;}
  /* Drop the mode word so process argv matches the service argv. */
  SORef inp[]={pr,none()};
  /* Rebuild argv view: parse from an explicit list instead. */
  SORef items[16];int n=0;for(int i=2;i<argc&&n<16;i++)items[n++]=txt(argv[i]);
  SORef lst=so_primitive("list",items,n);inp[1]=lst;
  SORef r=so_primitive("argparse",inp,2);SOValue*ns=so_get(r);if(!ns)return 6;
  SORef cmd=so_named(ns,"command"),pid=so_named(ns,"parent_pid"),created=so_named(ns,"parent_created");
  printf("command=%s pid=%lld created=%g\n",so_get(cmd)->text,so_get(pid)->num,so_get(created)->real);
  return 0;}
 if(argc>2&&!strcmp(argv[1],"exit")){
  SORef v;
  if(!strcmp(argv[2],"none"))v=none();
  else if(!strcmp(argv[2],"runtime"))v=so_err("RuntimeError","Organization Service requires controlling Local Service");
  else if(!strcmp(argv[2],"systemexit"))v=so_err("SystemExit",argc>3?argv[3]:"");
  else if(!strcmp(argv[2],"text"))v=txt("startup refused");
  else v=so_num(PY3_SOBJ_INT,strtoll(argv[2],NULL,10));
  SORef a[]={v};SORef r=so_primitive("script_exit",a,1);
  SOValue*rv=so_get(r);
  printf("returned %s\n",rv&&rv->kind==PY3_SOBJ_NONE?"none":"other");
  return 0;}
 if(argc>2&&!strcmp(argv[1],"entry-fail")){
  SORef v=so_err("RuntimeError","Organization Service cannot start before administrator bootstrap");
  SORef a[]={v};so_primitive("entry_fail",a,1);return 9;}
 if(argc>1&&!strcmp(argv[1],"attr")){
  SORef pa[]={txt("/a/b/c/storage.py")};SORef path=so_primitive("path",pa,1);
  SORef at[]={path};SORef parents=so_primitive("attr:parents",at,1);
  SORef la[]={parents};show("parents-len",so_primitive("len",la,1));
  SORef ia[]={parents,so_num(PY3_SOBJ_INT,2)};SORef p2=so_primitive("index",ia,2);SORef ps[]={p2};show("parents[2]",so_primitive("str",ps,1));
  SORef qa[]={txt("/a")};SORef qa2[]={so_primitive("path",qa,1),parents};
  show("contains",so_primitive("in",qa2,2));
  SORef ra[]={txt("a/b")};SORef rel=so_primitive("path",ra,1);SORef rt[]={rel};
  SORef rp=so_primitive("attr:parents",rt,1);SORef rl[]={rp};
  show("rel-parents-len",so_primitive("len",rl,1));
  SORef ri[]={rp,so_num(PY3_SOBJ_INT,1)};SORef r1=so_primitive("index",ri,2);SORef rs[]={r1};show("rel-parents[1]",so_primitive("str",rs,1));
  SORef da[]={txt(".")};SORef dot=so_primitive("path",da,1);SORef dt[]={dot};
  SORef dp=so_primitive("attr:parents",dt,1);SORef dl[]={dp};
  show("dot-parents-len",so_primitive("len",dl,1));
  show("path-missing",so_primitive("attr:parentsx",at,1));
  SORef obj=so_primitive("object:main_computer.slh.storage.MachineRoot",NULL,0);
  SORef ot[]={obj};show("object-missing",so_primitive("attr:state_dir",ot,1));
  SORef fg[]={obj,txt("state_dir")};show("getattr-missing",so_primitive("object_field_get",fg,2));
  show("method-missing",so_primitive("method_error:write",ot,1));
  show("path-method-missing",so_primitive("method_error:write",at,1));
  return 0;}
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

    def test_sequence_concat_and_set_difference(self):
        run = subprocess.run([str(self.exe), 'arith'], capture_output=True,
                             text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.splitlines(), [
            "tuple ('hub_url', 'cluster_id', 'chain_id', 'account_id')",
            "list ['a', 'b']",
            'bytes+bytearray bytes:abcd',
            'bytearray+bytes bytearray:cdab',
            "set-sub count=2 has-a=1 has-b=0 has-c=1",
            'tuple+list TypeError: unsupported operands for add: '
            'builtins.tuple and builtins.list',
        ])

    def _slh_parser(self):
        from pathlib import Path as _Path
        parser = argparse.ArgumentParser(
            prog='service-elf',
            description='SLH Organization Service \u2014 TLS only')
        parser.add_argument('command', choices=['run'])
        parser.add_argument('--state-dir', type=_Path, default=_Path('slh-state'))
        parser.add_argument('--parent-pid', type=int, required=True)
        parser.add_argument('--parent-created', type=float, required=True)
        return parser

    def test_slh_help_matches_cpython(self):
        env = dict(os.environ, COLUMNS='80')
        run = subprocess.run([str(self.exe), 'slh', '--help'],
                             capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, self._slh_parser().format_help())

    def test_slh_missing_required_matches_cpython(self):
        env = dict(os.environ, COLUMNS='80')
        run = subprocess.run(
            [str(self.exe), 'slh', 'run', '--state-dir', 'slh-state'],
            capture_output=True, text=True, env=env)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(
            run.stderr.splitlines()[-1],
            'service-elf: error: the following arguments are required: '
            '--parent-pid, --parent-created')

    def test_slh_parse_values(self):
        run = subprocess.run(
            [str(self.exe), 'slh', 'run', '--state-dir', 'slh-state',
             '--parent-pid', '0', '--parent-created', '1'],
            capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), 'command=run pid=0 created=1')

    def test_script_exit_codes(self):
        for code in (0, 1, 2):
            run = subprocess.run([str(self.exe), 'exit', str(code)],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, code, run.stderr)
            self.assertEqual(run.stderr, '')
            if code == 0:
                self.assertEqual(run.stdout.strip(), 'returned none')

    def test_script_exit_uncaught_runtime_error(self):
        run = subprocess.run([str(self.exe), 'exit', 'runtime'],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(
            run.stderr.splitlines()[-1],
            'RuntimeError: Organization Service requires controlling '
            'Local Service')

    def test_script_exit_system_exit_error_and_text(self):
        run = subprocess.run([str(self.exe), 'exit', 'systemexit', '2'],
                             capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stderr), (2, ''))
        run = subprocess.run([str(self.exe), 'exit', 'text'],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(run.stderr, 'startup refused\n')

    def test_entry_fail_uncaught_runtime_error(self):
        run = subprocess.run([str(self.exe), 'entry-fail', 'x'],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(
            run.stderr.splitlines()[-1],
            'RuntimeError: Organization Service cannot start before '
            'administrator bootstrap')

    def test_path_parents_and_attribute_error_names(self):
        run = subprocess.run([str(self.exe), 'attr'], capture_output=True,
                             text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.splitlines(), [
            'parents-len 4',
            "parents[2] '/a'",
            'contains True',
            'rel-parents-len 2',
            "rel-parents[1] '.'",
            'dot-parents-len 0',
            "path-missing AttributeError: 'pathlib.PosixPath' object has "
            "no attribute 'parentsx'",
            "object-missing AttributeError: "
            "'main_computer.slh.storage.MachineRoot' object has no "
            "attribute 'state_dir'",
            "getattr-missing AttributeError: "
            "'main_computer.slh.storage.MachineRoot' object has no "
            "attribute 'state_dir'",
            "method-missing AttributeError: "
            "'main_computer.slh.storage.MachineRoot' object has no "
            "attribute 'write'",
            "path-method-missing AttributeError: "
            "'pathlib.PosixPath' object has no attribute 'write'",
        ])

    def test_missing_file_error_matches_cpython(self):
        run = subprocess.run([str(self.exe), 'read'], capture_output=True,
                             text=True, cwd=self.tmp.name)
        self.assertEqual(run.returncode, 0)
        self.assertEqual(
            run.stdout.strip(),
            "FileNotFoundError: [Errno 2] No such file or directory: 'absent.json'")


if __name__ == '__main__':
    unittest.main()
