import unittest
from tools.nj_native_smoke import VOCAB, cases_for, compare, gate, token_list

def response(pred, digests=None, counts=True):
    return dict(predicted=list(pred),row_sha256=digests or ["0"*64]*len(pred),
                axis2_graph_builds=int(counts),indexed_graph_builds=int(counts))

class PacketTests(unittest.TestCase):
    def setUp(self):
        self.claim=[10,20,30,40]
        self.cases=cases_for(self.claim)
        self.oracle={k:response(self.claim) for k in self.cases}
    def run_gate(self, candidate=None, production=None, vt=(1,1), wt=(2,2)):
        return gate(self.cases,self.oracle,candidate or self.oracle,
                    production or [response(self.claim)],wt,vt)
    def test_exact_and_economic(self):
        self.assertTrue(self.run_gate()["accepted"])
    def test_wrong_hash_even_same_token(self):
        cand=dict(self.oracle);cand["honest"]=response(self.claim,["1"*64]*4)
        self.assertFalse(self.run_gate(cand)["accepted"])
    def test_false_rejection(self):
        cand=dict(self.oracle);cand["honest"]=response([0,20,30,40])
        self.assertFalse(self.run_gate(cand)["accepted"])
    def test_mutated_accepted(self):
        cand=dict(self.oracle);cand["mutation_0"]=response(self.cases["mutation_0"])
        self.assertFalse(self.run_gate(cand)["accepted"])
    def test_slow(self):
        self.assertFalse(self.run_gate(vt=(3,3))["accepted"])
    def test_no_native_path(self):
        cand={k:response(self.claim,counts=False) for k in self.cases}
        self.assertFalse(self.run_gate(cand)["accepted"])
    def test_production_differs(self):
        self.assertFalse(self.run_gate(production=[response([0,20,30,40])])["accepted"])
    def test_wrong_length(self):
        with self.assertRaises(RuntimeError):compare(self.claim,response(self.claim),response([1]))
    def test_token_validation(self):
        for x in [[True,2],[-1,2],[VOCAB,2],[1.0,2]]:
            with self.assertRaises(RuntimeError):token_list(x,2)
    def test_cases_only_change_one(self):
        for name,packet in self.cases.items():
            diff=[i for i,(a,b) in enumerate(zip(self.claim,packet)) if a!=b]
            self.assertEqual(diff,[] if name=="honest" else [int(name.split("_")[1])])
    def test_hash_absent(self):
        r=response(self.claim);r["row_sha256"]=[]
        with self.assertRaises(RuntimeError):compare(self.claim,response(self.claim),r)
if __name__=="__main__":unittest.main()

import json, os, sys, tempfile
from pathlib import Path
from tools.nj_native_smoke import Peer, provision_env

class ProvisionTests(unittest.TestCase):
    def fake_home(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        home=Path(tmp.name); ollama=home/"AppData/Local/Programs/Ollama/lib/ollama"
        ollama.mkdir(parents=True); (ollama/"ggml-cpu-alderlake.dll").write_bytes(b"x")
        cuda=home/"cuda/v13.0/bin/x64"; cuda.mkdir(parents=True)
        (cuda/"cublas64_13.dll").write_bytes(b"x")
        return home,ollama,str(home/"cuda/*/bin/x64")
    def test_provisions_both_paths(self):
        home,ollama,pattern=self.fake_home()
        env,info=provision_env({"PATH":"ORIGINAL"},home=home,cuda_glob=pattern)
        self.assertEqual(env["NJ_BACKEND_DLL"],str(ollama/"ggml-cpu-alderlake.dll"))
        self.assertEqual(env["LLAMA_CPP_LIB_PATH"],str(ollama))
        parts=env["PATH"].split(os.pathsep)
        self.assertIn(str(ollama),parts); self.assertTrue(any("cuda" in p for p in parts))
        self.assertEqual(parts[-1],"ORIGINAL")
    def test_explicit_env_wins_and_no_dupes(self):
        home,ollama,pattern=self.fake_home()
        env,info=provision_env({"PATH":str(ollama),"NJ_BACKEND_DLL":"X","LLAMA_CPP_LIB_PATH":"Y"},
                               home=home,cuda_glob=pattern)
        self.assertEqual((env["NJ_BACKEND_DLL"],env["LLAMA_CPP_LIB_PATH"]),("X","Y"))
        self.assertEqual(env["PATH"].lower().count(str(ollama).lower()),1)
    def test_absent_dirs_invent_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            env,info=provision_env({"PATH":"P"},home=Path(tmp),cuda_glob=str(Path(tmp)/"none/*"))
            self.assertEqual(env,{"PATH":"P"}); self.assertIsNone(info["ollama_dir"])

class PeerLogTests(unittest.TestCase):
    def test_stderr_goes_to_log_not_stdout(self):
        script=("import json,sys\n"
                "print('llama spam line',file=sys.stderr,flush=True)\n"
                "sys.stdin.readline()\n"
                "print('NJ '+json.dumps({'ready':True,'vocab':248320,'prompt_ids':[1]}),flush=True)\n"
                "for line in sys.stdin:\n"
                "    if line.startswith('QUIT'): break\n")
        with tempfile.TemporaryDirectory() as tmp:
            log=Path(tmp)/"peer.log"
            with Peer([sys.executable,"-c",script],"prompt",0,30,log_path=log) as peer:
                self.assertTrue(peer.ready["ready"])
            self.assertIn("llama spam line",log.read_text())

class Mode3Tests(unittest.TestCase):
    def test_mode3_selectable_and_group4_locked(self):
        root=Path(__file__).resolve().parents[1]
        smoke=(root/"tools/nj_native_smoke.py").read_text()
        self.assertIn("choices=(1,2,3)",smoke)
        patch=(root/"tools/nj_native/native.patch").read_text()
        self.assertIn('std::strcmp(std::getenv("NJ_NATIVE_VERIFY"), "3") == 0 ? 4 : 1',patch)
        self.assertIn("eight is inexact, do not raise",patch)
    def test_build_disables_autocrlf_for_patch_apply(self):
        # Windows git with core.autocrlf=true converts patched LF sources to
        # CRLF, breaking the pinned after-hashes (live 2026-12-30).
        root=Path(__file__).resolve().parents[1]
        build=(root/"tools/nj_native/build.py").read_text()
        self.assertEqual(build.count('"git","-c","core.autocrlf=false","apply"'),4)
        self.assertNotIn('"git","apply"',build)

class BuildProvisionTests(unittest.TestCase):
    # Bare terminal has no cl; default vcvars loads 14.52 which CUDA 13
    # rejects; nvcc not on PATH (all live 2026-12-30). build.py must
    # locate MSVC 14.44 + CUDA itself and fail clearly if absent.
    def _tree(self,toolsets=("14.52.37025","14.44.35207"),cuda=True):
        import tempfile
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup)
        pf=Path(td.name)
        vc=pf/"Microsoft Visual Studio"/"18"/"Community"/"VC"
        (vc/"Auxiliary"/"Build").mkdir(parents=True)
        (vc/"Auxiliary"/"Build"/"vcvarsall.bat").write_text("@echo off")
        for t in toolsets: (vc/"Tools"/"MSVC"/t).mkdir(parents=True)
        if cuda:
            b=pf/"NVIDIA GPU Computing Toolkit"/"CUDA"/"v13.0"/"bin"
            b.mkdir(parents=True); (b/"nvcc.exe").write_text("x")
        return {"ProgramFiles":str(pf),"PATH":"C:\\\\Windows"}
    def _build(self):
        from tools.nj_native import build
        return build
    def test_provisions_msvc1444_and_cuda(self):
        build=self._build(); env=self._tree()
        seen={}
        def capture(cmd,e):
            seen["cmd"]=cmd
            return "VCToolsVersion=14.44.35207\nPATH=C:\\\\msvc\\\\bin;C:\\\\Windows\n"
        out=build.provision_build_env(env,_platform="win32",_capture=capture)
        self.assertIn("-vcvars_ver=14.44",seen["cmd"])
        self.assertTrue(seen["cmd"].startswith('cmd /c call "'),seen["cmd"])
        self.assertNotIn('\\"',seen["cmd"])
        self.assertTrue(out["VCToolsVersion"].startswith("14.44"))
        self.assertTrue(out["CUDAToolkit_ROOT"].endswith("v13.0"))
        self.assertIn("v13.0",out["PATH"].split(";")[0] if ";" in out["PATH"] else out["PATH"])
    def test_vcvars_command_verbatim_no_escaped_quotes(self):
        # Live 2026-12-30: ["cmd","/c",cmd] -> list2cmdline backslash-escapes
        # inner quotes, cmd.exe executes '\"C:\...vcvarsall.bat\"' literally
        # and fails. The command must be one verbatim string using `call`.
        import subprocess
        build=self._build()
        vcvars=Path(r"C:\Program Files\Microsoft Visual Studio\18\Community"
                    r"\VC\Auxiliary\Build\vcvarsall.bat")
        old=f'"{vcvars}" x64 -vcvars_ver=14.44 && set'
        self.assertIn('\\"',subprocess.list2cmdline(["cmd","/c",old]))
        cmd=build.vcvars_command(vcvars)
        self.assertEqual(cmd,f'cmd /c call "{vcvars}" x64 -vcvars_ver=14.44 >nul '
                             f'&& echo {build.ENV_MARKER} && set')
        self.assertNotIn('\\"',cmd)
        # Simulate cmd.exe parsing the /c remainder: `call` + one quoted
        # token must recover the spaced path exactly.
        import re
        m=re.fullmatch(r'cmd /c call "([^"]+)" x64 -vcvars_ver=14\.44 >nul '
                       r'&& echo __NJ_VCVARS_ENV_BEGIN__ && set',cmd)
        self.assertIsNotNone(m); self.assertEqual(m.group(1),str(vcvars))
    def test_provision_runs_verbatim_string_not_list(self):
        # Simulate the CreateProcess boundary: provision must hand
        # subprocess.run a str (passed verbatim on Windows), never a list
        # that list2cmdline would re-quote with \" escapes.
        from types import SimpleNamespace
        from unittest import mock
        build=self._build(); env=self._tree(); seen={}
        def fake_run(args,**kw):
            seen["args"]=args
            return SimpleNamespace(returncode=0,stderr="",
                stdout="VCToolsVersion=14.44.35207\nPATH=C:\\\\msvc\\\\bin\n")
        with mock.patch.object(build.subprocess,"run",fake_run):
            out=build.provision_build_env(env,_platform="win32",need_cuda=False)
        self.assertIsInstance(seen["args"],str)
        self.assertTrue(seen["args"].startswith('cmd /c call "'),seen["args"])
        self.assertNotIn('\\"',seen["args"])
        self.assertTrue(out["VCToolsVersion"].startswith("14.44"))
    def test_parse_realistic_vcvars_banner_dump(self):
        # Live 2026-12-30: manual dump showed VCToolsVersion=14.44.35207
        # yet provision said unset. Realistic capture: banner (with a
        # decoy '=' line and a stale version) before the marker, CRLF,
        # BOM, mixed-case duplicate keys after it. Marker wins, banner
        # never masquerades as env, last duplicate wins.
        build=self._build()
        dump=("\ufeff**********************************************************************\r\n"
              "** Visual Studio 2026 Developer Command Prompt v18.0\r\n"
              "** Copyright (c) Microsoft Corporation\r\n"
              "VCToolsVersion=14.52.37025\r\n"
              "[vcvarsall.bat] Environment initialized for: 'x64'\r\n"
              f"{build.ENV_MARKER}\r\n"
              "EXTERNAL_INCLUDE=C:\\Program Files\\Microsoft Visual Studio\\18\\Community\\VC\\Tools\\MSVC\\14.44.35207\\include\r\n"
              "Path=C:\\Program Files\\Microsoft Visual Studio\\18\\Community\\VC\\Tools\\MSVC\\14.44.35207\\bin\\HostX64\\x64;C:\\Windows\r\n"
              "vctoolSversion=14.44.35207\r\n"
              "VCToolsInstallDir=C:\\Program Files\\Microsoft Visual Studio\\18\\Community\\VC\\Tools\\MSVC\\14.44.35207\\\r\n"
              "VisualStudioVersion=18.0\r\n")
        out=build.provision_build_env(self._tree(),_platform="win32",
                                      _capture=lambda c,e:dump)
        self.assertEqual(out["VCToolsVersion"],"14.44.35207")
        self.assertNotIn("vctoolSversion",out)
    def test_install_dir_fallback_and_diagnostic(self):
        build=self._build()
        # Version key absent but install dir proves the toolset: accept.
        dump=(f"{build.ENV_MARKER}\n"
              "VCToolsInstallDir=C:\\VS\\VC\\Tools\\MSVC\\14.44.35207\\\nPATH=C:\\Windows\n")
        out=build.provision_build_env(self._tree(),_platform="win32",need_cuda=False,
                                      _capture=lambda c,e:dump)
        self.assertEqual(out["VCToolsVersion"],"14.44.35207")
        # Neither proof present: error names keys seen + capture tail.
        with self.assertRaises(RuntimeError) as cm:
            build.provision_build_env(self._tree(),_platform="win32",need_cuda=False,
                _capture=lambda c,e:f"{build.ENV_MARKER}\nVisualStudioVersion=18.0\n")
        self.assertIn("VisualStudioVersion",str(cm.exception))
    def test_missing_1444_fails_clearly_listing_found(self):
        build=self._build()
        with self.assertRaises(RuntimeError) as cm:
            build.provision_build_env(self._tree(toolsets=("14.52.37025",)),
                                      _platform="win32",_capture=lambda c,e:"")
        self.assertIn("14.44",str(cm.exception)); self.assertIn("14.52",str(cm.exception))
    def test_wrong_toolset_loaded_refused(self):
        build=self._build()
        with self.assertRaises(RuntimeError):
            build.provision_build_env(self._tree(),_platform="win32",
                _capture=lambda c,e:"VCToolsVersion=14.52.37025\n")
    def test_missing_cuda_fails_clearly(self):
        build=self._build()
        with self.assertRaises(RuntimeError) as cm:
            build.provision_build_env(self._tree(cuda=False),_platform="win32",
                _capture=lambda c,e:"VCToolsVersion=14.44.35207\n")
        self.assertIn("CUDA",str(cm.exception))
    def test_non_windows_passthrough(self):
        build=self._build()
        self.assertEqual(build.provision_build_env({"A":"1"},_platform="linux"),{"A":"1"})


ROOT=Path(__file__).resolve().parents[1]
class Mode3RunnerEnvTests(unittest.TestCase):
    def test_runner_allows_mode3_candidate(self):
        runner=(ROOT/"tools/nj_native/runner.cpp").read_text()
        self.assertIn('std::string(mode)=="3"',runner)
    def test_resume_runner_only_update(self):
        build=(ROOT/"tools/nj_native/build.py").read_text()
        self.assertIn("RUNNER UPDATED (runner-only rebuild)",build)

class MultiSeqTests(unittest.TestCase):
    # NJ_MULTI01: shared-model multi-sequence exact verification. Pure-logic
    # locks here; exactness itself is live-decided against the serial oracle.
    def _row(self,claims,digests=None):
        flat=[t for c in claims for t in c]
        return dict(predicted=flat,row_sha256=digests or ["0"*64]*len(flat),
                    axis2_graph_builds=1,indexed_graph_builds=1)
    def test_split_and_compare_exact(self):
        from tools.nj_native_smoke import multiseq_compare
        claims=[[10,20,30],[40,50,60]]
        refs=[response(c) for c in claims]
        comps=multiseq_compare(claims,refs,self._row(claims))
        self.assertTrue(all(c["logits_exact"] and c["accepted"] for c in comps))
    def test_cross_script_contamination_detected(self):
        # Script 1 returning script 0's predictions must fail script 1 only.
        from tools.nj_native_smoke import multiseq_compare
        claims=[[10,20,30],[40,50,60]]
        refs=[response(c) for c in claims]
        row=self._row([claims[0],claims[0]])
        comps=multiseq_compare(claims,refs,row)
        self.assertTrue(comps[0]["accepted"]); self.assertFalse(comps[1]["accepted"])
        self.assertFalse(comps[1]["prediction_exact"])
    def test_mutation_position_per_script(self):
        from tools.nj_native_smoke import multiseq_compare
        claims=[[10,20,30],[40,50,60]]
        refs=[response(c) for c in claims]
        mut=[[10,21,30],[40,50,61]]
        comps=multiseq_compare(mut,refs,self._row(claims))
        self.assertEqual([c["mismatches"][0] for c in comps],[1,2])
    def test_throughput_math(self):
        from tools.nj_native_smoke import multiseq_throughput
        t=multiseq_throughput(4,128,32.0)
        self.assertEqual(t["tokens_per_second"],16.0)
        self.assertEqual(t["per_script_seconds"],8.0)
        with self.assertRaises(RuntimeError):multiseq_throughput(4,128,0)
    def test_runner_multiseq_locks(self):
        runner=(ROOT/"tools/nj_native/runner.cpp").read_text()
        self.assertIn('std::getenv("NJ_NSEQ")',runner)
        self.assertIn("decode_mixed",runner)
        self.assertIn("cp.n_seq_max=nseq",runner)
        # mode 3 group-4 lock survives the multi-sequence extension
        patch=(ROOT/"tools/nj_native/native.patch").read_text()
        self.assertIn('std::strcmp(std::getenv("NJ_NATIVE_VERIFY"), "3") == 0 ? 4 : 1',patch)
        self.assertIn("nj_verify_shape",patch)
        self.assertIn("ubatch.n_seqs <= 4",patch)
        smoke=(ROOT/"tools/nj_native_smoke.py").read_text()
        self.assertIn("--multiseq",smoke); self.assertIn("NJ_MULTI01",smoke)

class MultiCtxTests(unittest.TestCase):
    # NJ_MULTI02: one model, independent contexts/threads, matrix A-I.
    # Bottleneck stays undetermined without DRAM counters (audit correction:
    # NJ_MULTI01 did not establish bandwidth saturation; sparse MoE, CPU run).
    def test_matrix_a_to_i(self):
        from tools.nj_native_smoke import multi02_matrix
        m=multi02_matrix(6)
        self.assertEqual([c["id"] for c in m],list("ABCDEFGHI"))
        by={c["id"]:c for c in m}
        for cid in "ACEG":  # fixed total thread budget
            c=by[cid]; self.assertEqual(c["contexts"]*c["threads_per_context"],6,cid)
        # sequential controls match concurrent per-context threads
        for seq,conc in (("B","C"),("D","E"),("F","G")):
            self.assertEqual(by[seq]["contexts"],by[conc]["contexts"])
            self.assertEqual(by[seq]["threads_per_context"],by[conc]["threads_per_context"])
            self.assertEqual(by[seq]["kind"],"sequential")
            self.assertEqual(by[conc]["kind"],"concurrent")
        self.assertEqual(by["H"]["contexts"]*by["H"]["threads_per_context"],12)  # oversubscribed
        self.assertEqual((by["I"]["contexts"],by["I"]["threads_per_context"]),(1,1))
        with self.assertRaises(RuntimeError): multi02_matrix(4)
    def test_overlap_stats(self):
        from tools.nj_native_smoke import overlap_stats
        conc=overlap_stats([(0.0,10.0),(0.1,9.0),(0.2,11.0)],11.0)
        self.assertEqual(conc["max_concurrent"],3)
        self.assertAlmostEqual(conc["common_overlap_seconds"],8.8)
        seq=overlap_stats([(0.0,5.0),(5.0,9.0),(9.0,12.0)],12.0)
        self.assertEqual(seq["max_concurrent"],1)
        self.assertEqual(seq["common_overlap_seconds"],0.0)
        # serialized-in-disguise concurrent config must not verify as overlap
        fake=overlap_stats([(0.0,5.0),(5.01,9.0)],9.0)
        self.assertEqual(fake["max_concurrent"],1)
    def test_runner_multictx_locks(self):
        runner=(ROOT/"tools/nj_native/runner.cpp").read_text()
        self.assertIn('std::getenv("NJ_NCTX")',runner)
        self.assertIn("NJ_CTX_SEQUENTIAL",runner)
        self.assertIn("owns_model=false",runner)  # one model allocation shared
        self.assertIn("cp2.n_seq_max=1",runner)   # qualified single-seq graph per context
        self.assertIn("std::thread",runner)
        self.assertIn("Bottleneck is NOT assumed",runner)
        smoke=(ROOT/"tools/nj_native_smoke.py").read_text()
        self.assertIn("--multictx",smoke); self.assertIn("NJ_MULTI02",smoke)
        self.assertIn('"undetermined"',smoke)
        self.assertIn("does NOT establish memory",smoke)

from tools.nj_native_smoke import (parse_gpu_sweep, parse_nvidia_smi, parse_placement,
    gpu01_gates, placement_equivalence, production_exact, classify_exception,
    GpuSampler, GPU01_ARMS)
class Gpu01Tests(unittest.TestCase):
    def test_sweep_gpu_only_ascending(self):
        self.assertEqual(parse_gpu_sweep("1,2,3,4,6,8"),[1,2,3,4,6,8])
        for bad in ("0,1","2,1","1,1","43","x",""):
            with self.assertRaises(RuntimeError): parse_gpu_sweep(bad)
    def test_nvidia_smi_parse(self):
        rows=parse_nvidia_smi("NVIDIA GeForce RTX 3060 Laptop GPU, 5123, 6144, 87\njunk\n")
        self.assertEqual(rows[0]["memory_used_mib"],5123.0)
        self.assertEqual(rows[0]["utilization_gpu_pct"],87.0)
        self.assertEqual(parse_nvidia_smi(""),[])
    def test_placement_parse(self):
        log=("NJ_DEVICE 0 CUDA0 type 1\nNJ_DEVICES_FORCED 2 installed_cpu_last\n"
             "llama_model_load: offloaded 4/42 layers to GPU\n"
             "llama_model_load: offloading output layer to GPU\n"
             "llama_model_load: offloading 3 repeating layers to GPU\n"
             "llama_context: CUDA0 KV buffer size = 100.00 MiB\n")
        pl=parse_placement(log)
        self.assertEqual(len(pl["devices"]),1)
        self.assertIn("4/42",pl["offloaded"][0])
        self.assertEqual(len(pl["offloading"]),2)
        self.assertEqual(len(pl["cuda_buffers"]),1)
    def entry(self,**kw):
        e=dict(completed=True,exact=True,placement_equivalent=True,
               exact_mode3_vs_installed=True,exact_mode3_vs_native_serial=True,
               exact_native_serial_vs_installed=True,honest_accepted=True,
               production_predictions_exact=True,repeatable=True,
               mutations_rejected=True,native_paths_constructed=True,
               ordinary_exact_vs_native_serial=False); e.update(kw); return e
    def test_gates_pass_and_truncation_blocks(self):
        self.assertTrue(all(gpu01_gates([self.entry(),self.entry()],[1,2]).values()))
        g=gpu01_gates([self.entry(),dict(completed=False,error="OOM")],[1,2])
        self.assertFalse(g["sweep_completed"]); self.assertTrue(g["exact_mode3_vs_installed"])
    def test_gates_inexact_blocks(self):
        g=gpu01_gates([self.entry(exact=False,exact_mode3_vs_installed=False,
                                  honest_accepted=False)],[1])
        self.assertFalse(g["exact_mode3_vs_installed"])
        self.assertFalse(g["honest_accepted"])
    def test_ordinary_inexact_is_descriptive_not_gated(self):
        # Ordinary batching is a control expected to be inexact; it must
        # not block PASS, and no gate may be named for it.
        g=gpu01_gates([self.entry(ordinary_exact_vs_native_serial=False)],[1])
        self.assertTrue(all(g.values()),g)
        self.assertFalse(any("ordinary" in k for k in g))
    def test_each_new_gate_blocks_independently(self):
        for key in ("placement_equivalent","exact_mode3_vs_native_serial",
                    "exact_native_serial_vs_installed",
                    "production_predictions_exact"):
            g=gpu01_gates([self.entry(**{key:False})],[1])
            self.assertFalse(g[key],key)
            self.assertFalse(all(g.values()),key)
    def test_gates_missing_fields_block_not_crash(self):
        g=gpu01_gates([dict(completed=True)],[1])
        self.assertTrue(g["sweep_completed"])
        self.assertFalse(g["placement_equivalent"])
        self.assertFalse(g["production_predictions_exact"])


class Gpu01ControlsTests(unittest.TestCase):
    # NJ_GPU01 controls fix: placement equivalence, native serial + ordinary
    # controls, production exactness, GPU sampling, failure classification.
    def log(self,off=4,model=42,device="CUDA0",buffer=True):
        lines=[f"llama_model_load: offloaded {off}/{model} layers to GPU"]
        if buffer:
            lines.append(f"llama_context: {device} KV buffer size = 100.00 MiB")
            lines.append(f"llama_model_load: {device} model buffer size = 900.00 MiB")
        return "\n".join(lines)+"\n"
    def placements(self,**over):
        pl={arm:parse_placement(self.log()) for arm in GPU01_ARMS}
        pl.update(over); return pl
    def test_parse_placement_structured(self):
        pl=parse_placement(self.log())
        self.assertEqual(pl["offloaded_layers"],4)
        self.assertEqual(pl["model_layers"],42)
        self.assertTrue(pl["cuda_buffer_present"])
        self.assertEqual(pl["cuda_buffer_devices"],["CUDA0"])
        empty=parse_placement("")
        self.assertIsNone(empty["offloaded_layers"])
        self.assertFalse(empty["cuda_buffer_present"])
    def test_placement_equivalent_all_arms(self):
        r=placement_equivalence(self.placements(),4)
        self.assertTrue(r["placement_equivalent"],r["reasons"])
        self.assertEqual(r["expected_offloaded_layers"],4)
        self.assertEqual(set(r["arms"]),set(GPU01_ARMS))
    def test_placement_capped_at_model_layers(self):
        pl={arm:parse_placement(self.log(off=42)) for arm in GPU01_ARMS}
        self.assertTrue(placement_equivalence(pl,50)["placement_equivalent"])
    def test_placement_missing_evidence_fails_not_crashes(self):
        for over in (dict(candidate=parse_placement("")),
                     dict(worker=parse_placement(self.log(buffer=False))),
                     dict(ordinary=None)):
            r=placement_equivalence(self.placements(**over),4)
            self.assertFalse(r["placement_equivalent"],over)
            self.assertTrue(r["reasons"])
        self.assertFalse(placement_equivalence({},4)["placement_equivalent"])
        self.assertFalse(placement_equivalence(None,4)["placement_equivalent"])
    def test_placement_disagreement_and_wrong_level_fail(self):
        r=placement_equivalence(
            self.placements(native_serial=parse_placement(self.log(off=3))),4)
        self.assertFalse(r["placement_equivalent"])
        self.assertTrue(any("native_serial" in x for x in r["reasons"]))
        # all arms agree with each other but not with the requested level
        pl={arm:parse_placement(self.log(off=2)) for arm in GPU01_ARMS}
        self.assertFalse(placement_equivalence(pl,4)["placement_equivalent"])
        # different CUDA device on one arm
        r=placement_equivalence(
            self.placements(candidate=parse_placement(self.log(device="CUDA1"))),4)
        self.assertFalse(r["placement_equivalent"])
        # zero offload is not a GPU placement
        pl={arm:parse_placement(self.log(off=0)) for arm in GPU01_ARMS}
        self.assertFalse(placement_equivalence(pl,4)["placement_equivalent"])
    def test_production_exact(self):
        tokens=[10,20,30]
        oracle=response(tokens)
        score=dict(predicted=list(tokens))  # SCORE rows carry no row hashes
        self.assertTrue(production_exact(tokens,oracle,[score]*3))
        self.assertFalse(production_exact(
            tokens,oracle,[dict(predicted=[10,20,31])]))
        self.assertFalse(production_exact(tokens,oracle,[]))
        hashed=response(tokens)  # row_sha256 present: production must not audit
        self.assertFalse(production_exact(tokens,oracle,[hashed]))
        no_hash=dict(predicted=list(tokens),row_sha256=[])
        self.assertTrue(production_exact(tokens,oracle,[no_hash]))
        # oracle itself disagrees with the claim: not production-exact
        self.assertFalse(production_exact(tokens,response([10,20,31]),[no_hash]))
        self.assertFalse(production_exact(tokens,oracle,[dict(predicted=[1])]))
        self.assertFalse(production_exact(tokens,{},[no_hash]))
    def test_classify_vram_only_on_explicit_cuda_oom(self):
        self.assertEqual(classify_exception(
            RuntimeError("peer exited: 1"),
            "ggml_backend_cuda_buffer_type_alloc_buffer: allocating 900 MiB "
            "on device 0: cudaMalloc failed: out of memory"),"vram_exhaustion")
        self.assertEqual(classify_exception(
            RuntimeError("CUDA out of memory. Tried to allocate 2 GiB")),
            "vram_exhaustion")
        # arbitrary failures are never read as VRAM exhaustion
        for exc,log in ((RuntimeError("peer exited: 1"),"some log tail"),
                        (RuntimeError("out of memory"),""),
                        (RuntimeError("something failed"),""),
                        (ValueError("bad value"),"")):
            self.assertNotEqual(classify_exception(exc,log),"vram_exhaustion",exc)
    def test_classify_other_categories(self):
        import subprocess as sp
        self.assertEqual(classify_exception(
            RuntimeError("peer response timed out")),"timeout")
        self.assertEqual(classify_exception(
            sp.TimeoutExpired("runner",30)),"timeout")
        self.assertEqual(classify_exception(
            RuntimeError("peer exited: 1; stderr tail: boom")),"protocol")
        self.assertEqual(classify_exception(
            RuntimeError("invalid peer identity")),"protocol")
        self.assertEqual(classify_exception(
            AssertionError("nope")),"assertion")
        self.assertEqual(classify_exception(RuntimeError(
            "serial oracle rejects its own device's honest script")),"assertion")
        self.assertEqual(classify_exception(RuntimeError(
            "candidate reports no CUDA backend at gpu_layers>=1")),"assertion")
        self.assertEqual(classify_exception(
            FileNotFoundError("runner.exe")),"missing_dependency")
        self.assertEqual(classify_exception(RuntimeError("peer exited: 1"),
            "ImportError: DLL load failed while importing llama_cpp"),
            "missing_dependency")
        self.assertEqual(classify_exception(
            ZeroDivisionError("x")),"arithmetic")
        self.assertEqual(classify_exception(
            RuntimeError("something failed")),"unknown")
    def test_sampler_stats_injected(self):
        rows=[dict(name="GPU X",memory_used_mib=1000.0,memory_total_mib=6144.0,
                   utilization_gpu_pct=50.0),
              dict(name="GPU X",memory_used_mib=1500.0,memory_total_mib=6144.0,
                   utilization_gpu_pct=90.0),
              dict(name="GPU X",memory_used_mib=1200.0,memory_total_mib=6144.0,
                   utilization_gpu_pct=70.0)]
        it=iter([[r] for r in rows])
        sampler=GpuSampler(sample_fn=lambda:next(it),interval=0.01)
        for _ in rows: self.assertTrue(sampler.poll_once())
        st=sampler.stats()
        self.assertTrue(st["available"]); self.assertEqual(st["samples"],3)
        self.assertEqual(st["mean_utilization_gpu_pct"],70.0)
        self.assertEqual(st["max_utilization_gpu_pct"],90.0)
        self.assertEqual(st["max_memory_used_mib"],1500.0)
        self.assertEqual(st["device"],"GPU X")
    def test_sampler_unavailable_named_not_invented(self):
        for fn in (lambda:None,lambda:[],
                   lambda:(_ for _ in ()).throw(OSError("no nvidia-smi"))):
            sampler=GpuSampler(sample_fn=fn,interval=0.01)
            self.assertFalse(sampler.poll_once())
            st=sampler.stats()
            self.assertFalse(st["available"]); self.assertEqual(st["samples"],0)
            self.assertIsNone(st["max_utilization_gpu_pct"])
            self.assertIn("not gated",st["unavailable_reason"])
    def test_sampler_threaded_interval(self):
        import time as _time
        row=[dict(name="GPU X",memory_used_mib=1.0,memory_total_mib=2.0,
                  utilization_gpu_pct=10.0)]
        sampler=GpuSampler(sample_fn=lambda:row,interval=0.01)
        with sampler:
            _time.sleep(0.06)
        st=sampler.stats()
        self.assertTrue(st["available"]); self.assertGreaterEqual(st["samples"],2)
    def test_smoke_source_locks_controls(self):
        smoke=(ROOT/"tools/nj_native_smoke.py").read_text()
        for needle in ('native("oracle",0,"native_serial")',
                       'native("ordinary",0,"ordinary")',
                       "placement_equivalence(placements,g)",
                       "production_exact(\n                    tokens,oracle,score_rows)",
                       'entry["failure_category"]=="vram_exhaustion"',
                       "GpuSampler()"):
            self.assertIn(needle,smoke)

from tools.nj_native_smoke import (gpu02_gates, multi02_matrix,
    production_exact_multi, screen_cost_ratio)
class Gpu02Tests(unittest.TestCase):
    def entries(self,**over):
        out={}
        for c in multi02_matrix(6):
            e=dict(c,completed=True,exact=True,production_predictions_exact=True,
                   mutations_rejected=True,native_paths_constructed=True,
                   overlap=dict(common_overlap_seconds=1.0 if c["kind"]=="concurrent" else 0.0,
                                max_concurrent=c["contexts"] if c["kind"]=="concurrent" else 1))
            e.update(over); out[c["id"]]=e
        return out
    def test_gates_pass(self):
        self.assertTrue(all(gpu02_gates(self.entries(),multi02_matrix(6),True).values()))
    def test_each_gate_blocks(self):
        for key in ("exact","production_predictions_exact","mutations_rejected",
                    "native_paths_constructed","completed"):
            self.assertFalse(all(gpu02_gates(self.entries(**{key:False}),
                                             multi02_matrix(6),True).values()),key)
        self.assertFalse(all(gpu02_gates(self.entries(),multi02_matrix(6),False).values()))
        e=self.entries(); e["C"]["overlap"]=dict(common_overlap_seconds=0.0,max_concurrent=1)
        self.assertFalse(gpu02_gates(e,multi02_matrix(6),True)["concurrent_overlap_verified"])
        e=self.entries(); del e["I"]
        self.assertFalse(gpu02_gates(e,multi02_matrix(6),True)["matrix_completed"])
    def test_production_exact_multi(self):
        claims=[[1,2,3],[4,5,6]]
        refs=[dict(predicted=c) for c in claims]
        good=[dict(predicted=[1,2,3,4,5,6])]
        self.assertTrue(production_exact_multi(claims,refs,good))
        self.assertFalse(production_exact_multi(claims,refs,[dict(predicted=[1,2,3,4,5,9])]))
        self.assertFalse(production_exact_multi(claims,refs,[dict(predicted=[1,2,3,4,5,6],row_sha256=["0"*64]*6)]))
        self.assertFalse(production_exact_multi(claims,refs,[]))
    def test_screen_cost_ratio(self):
        self.assertAlmostEqual(screen_cost_ratio(4.0,2,5.0),0.4)
        with self.assertRaises(RuntimeError): screen_cost_ratio(0,2,5.0)
    def test_source_locks_gpu02(self):
        src=Path("tools/nj_native_smoke.py").read_text(encoding="utf-8")
        for needle in ("--gpuparallel","NJ_GPU02","evaluate_gpu02",
                       "placement_equivalence","production_exact_multi",
                       "classify_exception","GpuSampler","screen_cost_ratio"):
            self.assertIn(needle,src)

from types import SimpleNamespace
from unittest import mock
import tools.nj_native_smoke as smoke
from tools.nj_native_smoke import (parse_int_list, perf_metrics, scaling_efficiency,
    arithmetic_result, gpuperf_status, evaluate_gpuperf, evaluate_leanperf, lean_claims, MODEL_SHA)

class GpuPerfTests(unittest.TestCase):
    def test_metrics_eta_native_denominator(self):
        m=perf_metrics(3.0,2,128,4.0)  # per-script 1.5 / native gen 4
        self.assertAlmostEqual(m["R"],0.375); self.assertTrue(m["R_target_met"])
        self.assertAlmostEqual(m["Q_tokens_per_second"],256/3)
        q1=perf_metrics(2.0,1,128,4.0)["Q_tokens_per_second"]
        self.assertAlmostEqual(scaling_efficiency(m["Q_tokens_per_second"],2,q1),2/3)
        with self.assertRaises(RuntimeError): perf_metrics(1,1,128,0)
    def test_parse_lists(self):
        self.assertEqual(parse_int_list("4,8",2,16,"chunks"),[4,8])
        for bad in ("8,4","4,4","1","x",""):
            with self.assertRaises(RuntimeError): parse_int_list(bad,2,16,"chunks")
    def test_inexact_still_perf_complete_exact_distinguished(self):
        cfgs=[dict(performance_result="COMPLETED",arithmetic_result="EXACT"),
              dict(performance_result="COMPLETED",arithmetic_result="INEXACT")]
        self.assertEqual(gpuperf_status(cfgs),"PERF_COMPLETE")
        self.assertEqual(gpuperf_status(cfgs+[dict(performance_result="FAILED")]),"PERF_PARTIAL")
        self.assertEqual(gpuperf_status([dict(performance_result="FAILED")]),"BLOCKED")
        self.assertEqual(arithmetic_result(dict(arithmetic_measured=True,exact=True,
            production_predictions_exact=True,mutations_rejected=True)),"EXACT")
        self.assertEqual(arithmetic_result(dict(arithmetic_measured=True,exact=False,
            production_predictions_exact=True,mutations_rejected=True)),"INEXACT")
        self.assertEqual(arithmetic_result({}),"NOT_TESTED")

    def test_fake_peer_sweep_inexact_does_not_stop(self):
        count=4
        class FakeSampler:
            def start(self): return self
            def stop(self): return dict(available=True,samples=3,
                max_utilization_gpu_pct=40.0,max_memory_used_mib=800.0)
        class FakePeer:
            def __init__(self,cmd,prompt,mode,timeout,log_path=None,env_extra=None):
                self.role=cmd[2]; self.placement=int(cmd[3]); self.chunk=int(cmd[5])
                self.n=int((env_extra or {}).get("NJ_NCTX","1"))
                self.ready=dict(ready=True,vocab=smoke.VOCAB,load_seconds=0.1,
                                nctx=self.n,sequential=False)
                if log_path:
                    Path(log_path).parent.mkdir(parents=True,exist_ok=True)
                    Path(log_path).write_text(
                        f"offloaded {self.placement}/40 layers to GPU\n"
                        "CUDA0 model buffer size = 100 MiB\n",encoding="utf-8")
            def __enter__(self): return self
            def __exit__(self,*exc): pass
            def request(self,line):
                kind=line.split()[0]
                if kind=="GENERATE":
                    return dict(tokens=[1]*count),4.0  # native denominator
                ids=[int(x) for x in line.split()[1:]]
                n=len(ids)//count
                # Honest prediction always all-ones: mutation rejected at its pos.
                digest=("1" if (self.role=="candidate" and self.placement==3) else "0")*64
                row=dict(predicted=[1]*len(ids),axis2_graph_builds=1,indexed_graph_builds=1,
                         process_peak_working_set_bytes=123)
                if kind=="VERIFY": row["row_sha256"]=[digest]*len(ids)
                if kind=="SCORE":
                    row["per_context"]=[dict(start_offset_s=0.0,end_offset_s=1.0)
                                        for _ in range(n)]
                wall={1:2.0,2:3.0}.get(n,3.0)
                return row,wall
        with tempfile.TemporaryDirectory() as tmp:
            runner=Path(tmp)/"runner.exe"; model=Path(tmp)/"model.gguf"
            runner.write_bytes(b"x"); model.write_bytes(b"y")
            args=SimpleNamespace(runner=str(runner),model=str(model),modes=[3],threads=6,
                count=count,context=1024,repeats=1,timeout=10,gpu_sweep="2,3",
                perf_chunks="4,8",perf_contexts="1,2",chunk=8,gpu_layers=2)
            report={}
            with mock.patch.object(smoke,"Peer",FakePeer), \
                 mock.patch.object(smoke,"GpuSampler",FakeSampler), \
                 mock.patch.object(smoke,"file_sha",lambda p:MODEL_SHA), \
                 mock.patch.object(smoke,"sample_vram",lambda:[dict(name="fake",
                     memory_used_mib=800.0,memory_total_mib=6000.0,utilization_gpu_pct=40.0)]):
                evaluate_gpuperf(args,report,log_path=str(Path(tmp)/"peer.log"))
        self.assertEqual(report["status"],"PERF_COMPLETE")  # inexact g3 did not stop sweep
        self.assertEqual(report["summary"]["performance_completed"],8)
        self.assertEqual(report["summary"]["arithmetic_exact"],4)
        self.assertEqual(report["summary"]["arithmetic_inexact"],4)
        g2n2=[c for c in report["configs"] if c["gpu_layers"]==2 and c["contexts"]==2][0]
        self.assertAlmostEqual(g2n2["R"],0.375)  # (3/2)/native-gen 4, not installed
        self.assertAlmostEqual(g2n2["eta"],2/3)
        self.assertEqual(g2n2["score_overlap_status"],"OBSERVED")
        self.assertTrue(all(p["placement"]["placement_equivalent"]
                            for p in report["placements"]))
        self.assertEqual(report["bottleneck"]["status"],"undetermined")


class LeanPerfTests(unittest.TestCase):
    def test_claims_deterministic_bounded(self):
        a=lean_claims(8,3); self.assertEqual(a,lean_claims(8,3))
        self.assertTrue(all(0<=t<smoke.VOCAB for c in a for t in c))
    def test_fake_peer_score_only(self):
        calls=[]
        class FakeSampler:
            def start(self): return self
            def stop(self): return dict(available=True,samples=1,max_utilization_gpu_pct=10.0)
        class FakePeer:
            def __init__(self,cmd,prompt,mode,timeout,log_path=None,env_extra=None):
                self.n=int((env_extra or {}).get("NJ_NCTX","1")); self.ready=dict(ready=True,vocab=smoke.VOCAB,load_seconds=0.1,nctx=self.n,sequential=False)
            def __enter__(self): return self
            def __exit__(self,*exc): pass
            def request(self,line):
                calls.append(line.split()[0]); return dict(predicted=[1]*(8*self.n),per_context=[dict(start_offset_s=0,end_offset_s=1)]*self.n),2.0
        with tempfile.TemporaryDirectory() as tmp:
            runner=Path(tmp)/"r"; model=Path(tmp)/"m"; runner.write_bytes(b"x"); model.write_bytes(b"y")
            args=SimpleNamespace(runner=str(runner),model=str(model),modes=[3],count=8,context=1024,repeats=2,timeout=10,gpu_sweep="1",perf_chunks="4",perf_contexts="1,3",perf_threads="6",gen_seconds=4.0)
            report={}
            with mock.patch.object(smoke,"Peer",FakePeer),mock.patch.object(smoke,"GpuSampler",FakeSampler),mock.patch.object(smoke,"file_sha",lambda p:MODEL_SHA):
                evaluate_leanperf(args,report,log_path=str(Path(tmp)/"peer.log"))
        self.assertEqual(report["status"],"PERF_COMPLETE"); self.assertEqual(set(calls),{"SCORE"})
        self.assertEqual(len(calls),6)  # 2 cells x (warm+2 timed), no GEN/REF/VERIFY
        self.assertTrue(all(c["arithmetic_result"]=="NOT_TESTED" for c in report["configs"]))

class Shared02Tests(unittest.TestCase):
    def test_architecture_env_inactive_absent(self):
        self.assertEqual(smoke.architecture_env("nctx",3),{"NJ_NCTX":"3"})
        self.assertEqual(smoke.architecture_env("nseq",3),{"NJ_NSEQ":"3"})
        self.assertIsNone(smoke.architecture_env("nseq",1))
        self.assertEqual(smoke.parse_architectures("nctx,nseq"),["nctx","nseq"])
        with self.assertRaises(RuntimeError): smoke.parse_architectures("nctx,nctx")
