import json
from pathlib import Path
import sys
import pytest
from tools.python3_to_bend2 import b03v7_bend_perf_smoke as b


def test_anchor_refuses_drift():
    assert b.once('abc','b','z')=='azc'
    for s in ('abc','bb'):
        with pytest.raises(ValueError):b.once(s,'x' if s=='abc' else 'b','z')


def test_profile_and_lexical(tmp_path):
    p=tmp_path/'program.bend';p.write_text('def SOG.f(x: String) -> String:\n  match x:\n    case "a":\n      "b"\n')
    assert b.lexical(p)['string_literal_case_lines']==1
    assert b.stages('hello\nB03V7_PROFILE {"event":"PASS_END","pass":2}\n')[0]['pass']==2


def test_select_completed_part(tmp_path):
    f=tmp_path/'full';f.mkdir();b.save(f/'manifest.json',{'parts':[{},{}]})
    for i,seconds,status in [(0,90,'PASS'),(1,70,'RUNNING')]:
        p=f/f'part{i:03}';p.mkdir();(p/'program.bend').write_text('def main() -> U32:\n  1\n');b.save(p/'build.json',{'status':status,'stages':{'BEND_TO_C':{'elapsed_seconds':seconds,'max_rss_kib':20}}})
    d,r=b.select_part(tmp_path);assert d.name=='part000' and r['prior_seconds']==90 and r['full_parts']==2
    with pytest.raises(ValueError):b.select_part(tmp_path,1)


@pytest.mark.skipif(sys.platform!='linux',reason='Linux subprocess group guard')
def test_stage_diagnostic_and_timeout(tmp_path,capsys):
    r=b.stage(tmp_path,'negative',[sys.executable,'-c','import sys; print("observed"); print("source error",file=sys.stderr); sys.exit(3)'],tmp_path,5,2**30)
    assert r['status']=='FAILED' and r['exit_code']==3 and 'source error' in r['stderr_tail'] and 'observed' in r['stdout_tail']
    assert 'source error' in capsys.readouterr().out
    t=b.stage(tmp_path,'timeout',[sys.executable,'-c','import time; time.sleep(5)'],tmp_path,.1,2**30)
    assert t['status']=='TIME_BUDGET' and t['seconds']<2
    assert Path(t['stderr_path']).is_file()


def test_cache_integrity(tmp_path):
    p=tmp_path/'bun';p.write_bytes(b'a');b.save(tmp_path/'receipt.json',{'tag':b.TAG,'bun_tag':b.BUN_TAG,'files':{'bun':b.digest(p)}})
    assert b.enrolled(tmp_path)['files']['bun']==b.digest(p)
    p.write_bytes(b'b')
    with pytest.raises(ValueError):b.enrolled(tmp_path)


def test_existing_source_receipt_upgrades_effects_without_redownloading_bun(tmp_path,monkeypatch):
    commit='a'*40
    base=tmp_path/'bend2/base.bend';base.parent.mkdir();base.write_text('import "./effs/write.c"\nimport "./effs/read.js"\n')
    bun=tmp_path/'bun';bun.write_bytes(b'existing Bun')
    receipt={'tag':b.TAG,'bun_tag':b.BUN_TAG,'commit':commit,'files':{'bun':b.digest(bun),'bend2/base.bend':b.digest(base)}}
    b.save(tmp_path/'receipt.json',receipt)
    files={'bend2/effs/write.c':b'write C','bend2/effs/read.js':b'read JS','bend2/effs/nested/helper.h':b'header'}
    inventory={k:b.git_blob_sha(v) for k,v in files.items()}
    monkeypatch.setattr(b,'effect_inventory',lambda sha: inventory if sha==commit else pytest.fail('commit drift'))
    calls=[]
    def fetch(url):
        prefix=f'https://raw.githubusercontent.com/bendlang/bend/{commit}/'
        assert url.startswith(prefix)
        name=url.removeprefix(prefix);calls.append(name);return files[name]
    monkeypatch.setattr(b,'fetch',fetch)
    new=b.prepare(tmp_path)
    assert set(calls)==set(files) and new['effect_git_blobs']==inventory
    assert bun.read_bytes()==b'existing Bun' and new['files']['bun']==receipt['files']['bun']
    for name,data in files.items():assert (tmp_path/name).read_bytes()==data
    calls.clear();assert b.prepare(tmp_path)==new and not calls
    (tmp_path/'bend2/effs/write.c').write_bytes(b'tampered')
    with pytest.raises(ValueError,match='integrity mismatch'):b.prepare(tmp_path)


def test_missing_base_dependency_prevents_enrollment(tmp_path,monkeypatch):
    base=tmp_path/'bend2/base.bend';base.parent.mkdir();base.write_text('import "./effs/write.c"\nimport "./effs/missing.c"\n')
    receipt={'tag':b.TAG,'bun_tag':b.BUN_TAG,'commit':'a'*40,'files':{'bend2/base.bend':b.digest(base)}}
    b.save(tmp_path/'receipt.json',receipt)
    monkeypatch.setattr(b,'effect_inventory',lambda _: {'bend2/effs/write.c':b.git_blob_sha(b'write')})
    monkeypatch.setattr(b,'fetch',lambda _:b'write')
    with pytest.raises(ValueError,match='unstaged Base effect dependency'):b.prepare(tmp_path)
    assert b.read(tmp_path/'receipt.json')==receipt


def test_effect_tree_inventory_includes_nested_files_and_refuses_truncation(monkeypatch):
    commit='a'*40;tree='b'*40;subtree='c'*40
    response={'tree':[{'path':'effs','type':'tree'},{'path':'effs/write.c','type':'blob','mode':'100644','sha':'d'*40},{'path':'effs/extra/helper.h','type':'blob','mode':'100644','sha':'e'*40},{'path':'base.bend','type':'blob','mode':'100644','sha':'f'*40}]}
    calls={f'repos/bendlang/bend/git/commits/{commit}':{'tree':{'sha':tree}},f'repos/bendlang/bend/git/trees/{tree}':{'tree':[{'path':'bend2','type':'tree','sha':subtree}]},f'repos/bendlang/bend/git/trees/{subtree}?recursive=1':response}
    monkeypatch.setattr(b,'api',lambda path:calls[path])
    assert b.effect_inventory(commit)=={'bend2/effs/write.c':'d'*40,'bend2/effs/extra/helper.h':'e'*40}
    response['truncated']=True
    with pytest.raises(ValueError,match='incomplete'):b.effect_inventory(commit)
