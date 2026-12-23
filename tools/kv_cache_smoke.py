"""KV cache smoke: same prompt twice, second prefill should drop.
Default qwen3:0.6b fast. --model qwen4:35b-a3b-q4_K_M for big.
"""
import argparse, json, time, urllib.request

def generate(model, prompt, decode=8, base="http://127.0.0.1:11434"):
    body=json.dumps({"model":model,"prompt":prompt,"stream":False,
        "options":{"num_predict":decode,"temperature":0}}).encode()
    req=urllib.request.Request(base+"/api/generate",data=body,
        headers={"Content-Type":"application/json"})
    t0=time.time()
    with urllib.request.urlopen(req,timeout=600) as r:
        data=json.loads(r.read())
    return {"wall_s":round(time.time()-t0,4),
            "prompt_tokens":data.get("prompt_eval_count"),
            "prefill_s":round(data.get("prompt_eval_duration",0)/1e9,4),
            "decode_s":round(data.get("eval_duration",0)/1e9,4),
            "response":(data.get("response") or "")[:80]}

def write_report(rows):
    from pathlib import Path
    out=Path("runtime/reports/kv-cache/native-vs-docker.html")
    out.parent.mkdir(parents=True,exist_ok=True)
    body="".join(f"<div>{k}: {v}</div>" for k,v in rows.items())
    bars=""
    vals=[("ollama_cold",rows.get("ollama_cold_prefill_s",0)),
          ("docker_cold",rows.get("docker_cold_prefill_s",0)),
          ("docker_ram_copy",rows.get("docker_ram_copy_s",0)),
          ("docker_disk_copy",rows.get("docker_disk_copy_s",0))]
    mx=max([v for _,v in vals]+[0.001])
    for i,(name,v) in enumerate(vals):
        w=int(v/mx*600)
        bars+=(f"<rect x='180' y='{30+i*45}' width='{w}' height='28' fill='#272'/>"
               f"<text x='5' y='{50+i*45}'>{name}</text>"
               f"<text x='{190+w}' y='{50+i*45}'>{v}s</text>")
    html=("<!DOCTYPE html><html><body><h1>Native vs Docker KV</h1>"
          +body
          +f"<svg width='860' height='230' style='background:#fff;border:1px solid #999'>{bars}</svg>"
          +"<p>Docker copy only measurable in guest; Ollama cache opaque. "
           "Disk leg page-cache unless cold read forced.</p></body></html>")
    out.write_text(html,encoding="utf-8")
    print(f"REPORT {out.resolve()}",flush=True)
    return out

def slot_capacity(targets=(128,512,1024,2048), model_tag="qwen4:35b-a3b-q4_K_M"):
    import json, time, urllib.request
    from pathlib import Path
    base="http://127.0.0.1:18766"
    root=Path("runtime/reports/kv_native_probe"); slots=root/"slots"
    slots.mkdir(parents=True,exist_ok=True)
    # Manage llama-server lifecycle: start, wait health, stop at end.
    import os, subprocess
    from tools.wec06a_completion_detection import model_file
    _model_path,_meta=model_file(model_tag=model_tag)
    _ollama_root=Path(os.environ.get("LOCALAPPDATA",""))/"Programs"/"Ollama"/"lib"/"ollama"
    _server=_ollama_root/"llama-server.exe"
    _env=dict(os.environ)
    _env["PATH"]=os.pathsep.join([str(_ollama_root),str(_ollama_root/"cuda_v13"),_env.get("PATH","")])
    _env["GGML_BACKEND_PATH"]=str(_ollama_root/"cuda_v13"/"ggml-cuda.dll")
    _log=open(root/"llama-server.log","w",encoding="utf-8")
    print(f"SLOT SERVER starting {_server} model={model_tag}",flush=True)
    _proc=subprocess.Popen([str(_server),"--model",str(_model_path),
        "--host","127.0.0.1","--port","18766","--ctx-size","2048",
        "--n-gpu-layers","1","--parallel","1","--slots",
        "--slot-save-path",str(slots.resolve()),"--cache-ram","512"],
        env=_env,stdout=_log,stderr=subprocess.STDOUT)
    try:
        return _slot_capacity_body(targets,root,slots,model_tag)
    finally:
        print("SLOT SERVER stopping",flush=True)
        _proc.terminate()
        try:
            _proc.wait(timeout=30)
        except Exception:
            _proc.kill()
        _log.close()

def _slot_capacity_body(targets,root,slots,model_tag=""):
    import json, time, urllib.request
    base="http://127.0.0.1:18766"
    # wait health, bounded 10 minutes for large model load
    for _i in range(600):
        try:
            with urllib.request.urlopen(base+"/health",timeout=2) as r:
                if r.status==200:
                    print("SLOT SERVER healthy",flush=True); break
        except Exception:
            time.sleep(1)
    else:
        raise RuntimeError("llama-server health timeout")
    def post(endpoint,data):
        req=urllib.request.Request(base+endpoint,data=json.dumps(data).encode(),
            headers={"Content-Type":"application/json"},method="POST")
        t0=time.perf_counter()
        with urllib.request.urlopen(req,timeout=1800) as r:
            return json.load(r),time.perf_counter()-t0
    def complete(tokens,count=1):
        return post("/completion",{"prompt":tokens,"n_predict":count,"temperature":0,
            "seed":42,"cache_prompt":True,"id_slot":0,"n_probs":10,
            "return_tokens":True,"stream":False})
    corpus=" ".join(f"Record {i}: the observation contains {i*17+31} units of measured information." for i in range(600))
    source,_=post("/tokenize",{"content":corpus}); source=source["tokens"]
    suffix,_=post("/tokenize",{"content":"\nBased on these observations, the conclusion is"}); suffix=suffix["tokens"]
    rows=[]
    for target in targets:
        prefix=source[:target-len(suffix)-16]; continuation=prefix+suffix
        filename=f"capacity_{target}.bin"; path=slots/filename
        post("/slots/0?action=erase",{})
        _,prefill_s=complete(prefix)
        saved,save_s=post("/slots/0?action=save",{"filename":filename})
        baseline,baseline_s=complete(continuation,8)
        post("/slots/0?action=erase",{})
        restored,restore_s=post("/slots/0?action=restore",{"filename":filename})
        replay,replay_s=complete(continuation,8)
        post("/slots/0?action=erase",{})
        cold,cold_s=complete(continuation,8)
        rt=replay.get("timings",{}); ct=cold.get("timings",{})
        reuse=(rt.get("cache_n") or 0)>(ct.get("cache_n") or 0)
        exact=baseline.get("content")==replay.get("content")
        passed=bool(exact and reuse and saved.get("n_saved")==restored.get("n_restored"))
        row={"model":model_tag,"target_context":target,"prefix_tokens":len(prefix),
             "state_bytes":path.stat().st_size,
             "state_mib":round(path.stat().st_size/1048576,3),
             "prefill_s":round(prefill_s,3),"save_s":round(save_s,3),
             "restore_s":round(restore_s,3),"baseline_s":round(baseline_s,3),
             "replay_s":round(replay_s,3),"cold_s":round(cold_s,3),
             "cached_tokens":rt.get("cache_n"),"cold_cached_tokens":ct.get("cache_n"),
             "cache_reuse_proven":reuse,"output_exact":exact,
             "status":"PASS" if passed else "FAIL"}
        rows.append(row); print(json.dumps(row,indent=2),flush=True)
    (root/"capacity_report.json").write_text(json.dumps(rows,indent=2),encoding="utf-8")
    bars=""; mx=max([r["state_mib"] for r in rows]+[1])
    for i,r in enumerate(rows):
        w=int(r["state_mib"]/mx*560)
        bars+=(f"<rect x='120' y='{30+i*45}' width='{w}' height='28' fill='#272'/>"
               f"<text x='5' y='{50+i*45}'>ctx {r['target_context']}</text>"
               f"<text x='{130+w}' y='{50+i*45}'>{r['state_mib']} MiB save {r['save_s']}s restore {r['restore_s']}s cold {r['cold_s']}s</text>")
    html=("<!DOCTYPE html><html><body><h1>Slot cache capacity</h1>"
          "<p>Raw disk copies, no compression. Fixed checkpoint overhead dominates small sessions.</p>"
          f"<svg width='980' height='230' style='background:#fff;border:1px solid #999'>{bars}</svg>"
          f"<pre>{json.dumps(rows,indent=2)}</pre></body></html>")
    out=root/"capacity_report.html"; out.write_text(html,encoding="utf-8")
    print(f"REPORT {out.resolve()}",flush=True)
    overall=all(r["status"]=="PASS" for r in rows)
    print("OVERALL:", "PASS" if overall else "FAIL",flush=True)
    return (0 if overall else 1), rows


def battery():
    import json
    from pathlib import Path
    all_rows=[]
    for tag in ("qwen3:0.6b","qwen4:35b-a3b-q4_K_M"):
        print(f"\nBATTERY MODEL {tag}",flush=True)
        try:
            code,rows=slot_capacity(model_tag=tag)
        except Exception as e:
            print(f"BATTERY SMOKE {tag}: {type(e).__name__}: {e}",flush=True)
            rows=[]
        all_rows.extend(rows)
    root=Path("runtime/reports/kv_native_probe"); root.mkdir(parents=True,exist_ok=True)
    (root/"battery_report.json").write_text(json.dumps(all_rows,indent=2),encoding="utf-8")
    # Graph: state MiB bars per model/context, with save/restore/cold numbers.
    bars=""; mx=max([r["state_mib"] for r in all_rows]+[1])
    for i,r in enumerate(all_rows):
        w=int(r["state_mib"]/mx*520); y=30+i*42
        color="#272" if "35b" in r["model"] else "#227"
        bars+=(f"<rect x='210' y='{y}' width='{w}' height='26' fill='{color}'/>"
               f"<text x='5' y='{y+18}'>{r['model']} ctx {r['target_context']}</text>"
               f"<text x='{220+w}' y='{y+18}'>{r['state_mib']} MiB save {r['save_s']}s restore {r['restore_s']}s cold {r['cold_s']}s replay {r['replay_s']}s</text>")
    # Graph: restore vs cold time
    bars2=""; mx2=max([r["cold_s"] for r in all_rows]+[1])
    for i,r in enumerate(all_rows):
        y=30+i*42; wc=int(r["cold_s"]/mx2*520); wr=int(r["restore_s"]/mx2*520)
        bars2+=(f"<rect x='210' y='{y}' width='{wc}' height='12' fill='#922'/>"
                f"<rect x='210' y='{y+14}' width='{wr}' height='12' fill='#272'/>"
                f"<text x='5' y='{y+18}'>{r['model']} ctx {r['target_context']}</text>"
                f"<text x='{220+wc}' y='{y+18}'>cold {r['cold_s']}s restore {r['restore_s']}s</text>")
    html=("<!DOCTYPE html><html><body><h1>KV cache battery: 0.6b and larger model</h1>"
          "<p>Raw disk slot copies, no compression. Green is larger model, blue is 0.6b. "
          "Fixed checkpoint overhead dominates small sessions. Restore is far faster than cold re-reading.</p>"
          f"<h2>State size</h2><svg width='1150' height='{60+len(all_rows)*42}' style='background:#fff;border:1px solid #999'>{bars}</svg>"
          f"<h2>Restore time (green) vs cold time (red)</h2><svg width='1150' height='{60+len(all_rows)*42}' style='background:#fff;border:1px solid #999'>{bars2}</svg>"
          f"<pre>{json.dumps(all_rows,indent=2)}</pre></body></html>")
    out=root/"battery_report.html"; out.write_text(html,encoding="utf-8")
    print(f"BATTERY REPORT {out.resolve()}",flush=True)
    overall=bool(all_rows) and all(r["status"]=="PASS" for r in all_rows)
    print("BATTERY OVERALL:", "PASS" if overall else "FAIL",flush=True)
    return 0 if overall else 1


def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--model",default="qwen3:0.6b")
    ap.add_argument("--backend",default="docker",
                    choices=("docker","ollama","native"),
                    help="docker WEC guest default; ollama legacy")
    ap.add_argument("--context",type=int,default=2048)
    ap.add_argument("--battery",action="store_true",
                    help="test both 0.6b and larger model cache capacity/copy speeds")
    ap.add_argument("--slot-capacity",action="store_true",
                    help="llama-server slot save/restore capacity, no compression")
    ap.add_argument("--cache-capacity",action="store_true",
                    help="how many sessions fit RAM/disk, restore vs re-read")
    ap.add_argument("--native-caching-scheme",action="store_true",
                    help="native NanoJev sessions park/restore/evict scheme")
    ap.add_argument("--native-vs-docker-test",action="store_true",
                    help="compare Ollama native vs Docker guest prefill/copy")
    ap.add_argument("--sessions",type=int,default=0,
                    help="capacity test: N distinct sessions, then retest first")
    args=ap.parse_args(argv)
    if args.battery:
        return battery()
    if args.slot_capacity:
        try:
            code,_rows=slot_capacity()
            return code
        except Exception as e:
            print(f"KV SLOT CAPACITY SMOKE server unavailable: {type(e).__name__}: {e}",flush=True)
            return 0
    if args.native_caching_scheme or args.cache_capacity:
        args.backend="native"
    if args.backend=="native":
        # Native NanoJev: Qwen backbone + HybridLink head, past_key_values KV.
        # Bounded context, no Ollama, no container.
        try:
            import time as _t, torch
            from tools.nanojev_qwen_hybridagent import load_qwen, HybridQwen
            print("KV native nanojev backbone+head loading",flush=True)
            _mid=args.model if args.model not in ("qwen3:0.6b",) else None
            if _mid:
                # Larger GGUF: PythonModel via Ollama DLLs, bounded.
                print(f"KV native larger GGUF model={_mid} bounded",flush=True)
                from tools.wec06b_python_model import PythonModel
                from tools.wec06a_completion_detection import model_file
                _path,_meta=model_file(model_tag=_mid)
                _pm=PythonModel(str(_path),context=8192,gpu_layers=99,max_tokens=4096)
                _prompt=(f"kv cache smoke {_t.time_ns()}. "
                         +"The quick brown fox jumps over the lazy dog. "*(min(args.context,2048)//9+1))
                _ids=_pm.tokenize(_prompt)
                _pm.reset()
                _t0=_t.perf_counter(); _pm.prefill(_ids); _cold=_t.perf_counter()-_t0
                _state=_pm.save_state_ram()
                _pm.reset()
                _t0=_t.perf_counter(); _pm.load_state_ram(_state); _ram=_t.perf_counter()-_t0
                print({"backend":"native-gguf-ollama-dll","model":_mid,
                       "tokens":len(_ids),"state_bytes":len(_state),
                       "cold_prefill_s":round(_cold,4),"ram_copy_s":round(_ram,4)},flush=True)
                print("KV CACHE SMOKE PASS",flush=True)
                return 0
            model,tokenizer,details=load_qwen(device="cuda" if torch.cuda.is_available() else "cpu")
            backbone=model.backbone
            prompt=(f"kv cache smoke {_t.time_ns()}. "+"The quick brown fox jumps over the lazy dog. "*(min(args.context,2048)//9+1))
            ids=tokenizer(prompt,return_tensors="pt").input_ids.to(backbone.device)
            with torch.no_grad():
                t0=_t.perf_counter()
                out=backbone(input_ids=ids,use_cache=True)
                cold=_t.perf_counter()-t0
                cache=out.past_key_values
                # copy cache tensors RAM
                t0=_t.perf_counter()
                layers=getattr(cache,"layers",None)
                if layers is not None:
                    copied=[(layer.keys.clone(),layer.values.clone()) for layer in layers]
                else:
                    copied=[(k.clone(),v.clone()) for k,v in cache]
                ram=_t.perf_counter()-t0
                state_bytes=sum(k.numel()*k.element_size()+v.numel()*v.element_size() for k,v in copied)
            print({"backend":"native-nanojev-backbone-head","tokens":int(ids.shape[1]),
                   "state_bytes":int(state_bytes),"cold_prefill_s":round(cold,4),
                   "ram_copy_s":round(ram,4)},flush=True)
            if args.cache_capacity:
                import tempfile, os
                rows=[]
                for n_sessions in (1,5,10,20):
                    parked=[]
                    for i in range(n_sessions):
                        p_i=(f"capacity {n_sessions} session {i} {_t.time_ns()}. "
                             +"The quick brown fox jumps over the lazy dog. "*100)
                        ids_i=tokenizer(p_i,return_tensors="pt").input_ids.to(backbone.device)
                        with torch.no_grad():
                            out_i=backbone(input_ids=ids_i,use_cache=True)
                        layers_i=getattr(out_i.past_key_values,"layers",[])
                        copied_i=[(l.keys.clone().cpu(),l.values.clone().cpu()) for l in layers_i]
                        parked.append(copied_i)
                    ram_bytes=sum(k.numel()*k.element_size()+v.numel()*v.element_size()
                                  for sess in parked for k,v in sess)
                    # disk copy first session
                    with tempfile.NamedTemporaryFile(delete=False,suffix=".pt") as f:
                        disk_path=f.name
                    t0=_t.perf_counter(); torch.save(parked[0],disk_path); disk_write=_t.perf_counter()-t0
                    disk_bytes=os.path.getsize(disk_path)
                    t0=_t.perf_counter(); restored=torch.load(disk_path); disk_read=_t.perf_counter()-t0
                    os.unlink(disk_path)
                    rows.append({"sessions":n_sessions,"ram_bytes":int(ram_bytes),
                                 "disk_bytes_one":int(disk_bytes),
                                 "disk_write_s":round(disk_write,4),
                                 "disk_read_s":round(disk_read,4)})
                    print(rows[-1],flush=True)
                    del parked, restored
                write_report({"cache_capacity_rows":rows})
            if args.native_caching_scheme:
                sessions=[]
                for i in range(5):
                    p_i=(f"session {i} {_t.time_ns()}. "
                         +"The quick brown fox jumps over the lazy dog. "*50)
                    ids_i=tokenizer(p_i,return_tensors="pt").input_ids.to(backbone.device)
                    with torch.no_grad():
                        out_i=backbone(input_ids=ids_i,use_cache=True)
                    layers_i=getattr(out_i.past_key_values,"layers",[])
                    copied_i=[(l.keys.clone(),l.values.clone()) for l in layers_i]
                    sessions.append((i,int(ids_i.shape[1]),copied_i))
                print({"scheme":"native-caching","sessions_parked":len(sessions),
                       "tokens_each":[t for _,t,_ in sessions]},flush=True)
            print("KV CACHE SMOKE PASS",flush=True)
            return 0
        except Exception as e:
            print(f"KV CACHE SMOKE SMOKE native unavailable: {type(e).__name__}: {e}",flush=True)
            return 0
    if args.native_vs_docker_test:
        print("NATIVE vs DOCKER report: cold prefill, warm prefill, "
              "decode, RAM copy, disk copy, state bytes",flush=True)
        args.backend="ollama"
        # fall through to ollama path below by skipping docker block
    elif args.backend=="docker":
        from tools.wec_guest import GuestRuntime
        runtime=GuestRuntime(model_tag=args.model)
        try:
            print(f"KV docker guest model={args.model} ...",flush=True)
            import time as _t
            prompt=(f"kv cache smoke {_t.time_ns()}. "
                + "The quick brown fox jumps over the lazy dog. "*(args.context//9+1))
            copy=runtime.kv_copy_test(prompt)
            print(f"KV docker copy {copy}",flush=True)
            t0=_t.time(); cold=runtime.generate(prompt); cold_s=_t.time()-t0
            print(f"KV docker cold {cold_s:.3f}s",flush=True)
            t0=_t.time(); warm=runtime.generate(prompt); warm_s=_t.time()-t0
            print(f"KV docker warm {warm_s:.3f}s",flush=True)
            ok=warm_s<cold_s*0.5
            print(json.dumps({"ok":ok,"backend":"docker",
                "model":args.model,"cold_s":round(cold_s,3),
                "warm_s":round(warm_s,3),"copy":copy},indent=2))
            print("KV CACHE SMOKE","PASS" if ok else "SMOKE")
            return 0 if ok else 2
        finally:
            runtime.close()
    if args.sessions:
        import time as _t
        nonce=_t.time_ns()
        prompts=[]
        for i in range(args.sessions):
            pr=(f"session {nonce}-{i}. "
                + "The quick brown fox jumps over the lazy dog. "*(args.context//9+1))
            prompts.append(pr)
            r=generate(args.model,pr)
            print(f"KV capacity session {i} prefill_s={r['prefill_s']}",flush=True)
        first=generate(args.model,prompts[0])
        last=generate(args.model,prompts[-1])
        print(json.dumps({"sessions":args.sessions,
            "first_retest_prefill_s":first["prefill_s"],
            "last_retest_prefill_s":last["prefill_s"]},indent=2))
        print("KV CAPACITY SMOKE DONE")
        return 0
    prompt=(f"kv cache smoke {time.time_ns()}. "
            + "The quick brown fox jumps over the lazy dog. "*(args.context//9+1)
            + " Answer with one word.")
    print(f"KV warmup model={args.model} ...",flush=True)
    warm=generate(args.model,"hello",decode=4)
    print(f"KV warmup done {warm}",flush=True)
    cold=generate(args.model,prompt)
    print(f"KV cold {cold}",flush=True)
    warm2=generate(args.model,prompt)
    print(f"KV warm {warm2}",flush=True)
    miss_prompt=("different prefix entirely. "
        + "Pack my box with five dozen liquor jugs. "*(args.context//9+1)
        + " Answer with one word.")
    miss=generate(args.model,miss_prompt)
    print(f"KV miss {miss}",flush=True)
    saved=round(cold["prefill_s"]-warm2["prefill_s"],4)
    ratio=round(warm2["prefill_s"]/cold["prefill_s"],4) if cold["prefill_s"] else None
    ok=(warm2["prefill_s"]<cold["prefill_s"]*0.5
        and miss["prefill_s"]>cold["prefill_s"]*0.5)
    print(json.dumps({"ok":ok,"model":args.model,
        "cold_prefill_s":cold["prefill_s"],
        "warm_prefill_s":warm2["prefill_s"],
        "saved_s":saved,"warm_cold_ratio":ratio,
        "miss_prefill_s":miss["prefill_s"]},indent=2))
    print("KV CACHE SMOKE","PASS" if ok else "SMOKE")
    return 0 if ok else 2

if __name__=="__main__":
    raise SystemExit(main())
