"""Exercise the actual inserted TypeScript and component-probe admission."""
import pytest
from tools.python3_to_bend2 import sid03_term_memory as t
from tools.python3_to_bend2 import sid03_bounded_native as s
from tools.python3_to_bend2 import sid03_compact_emitter as c
from tools.python3_to_bend2 import b03v9b_compact_dependencies as compact
from test_python3_to_bend2_b03v8_selective_emission import FIXTURE, PRELUDE, PROGRAM, run_ts


DECLS = '''
function file_new() {
  return {
    teles: new Map<object, number>(),
    opens: new Map<object, object>(),
    uses: new Map<object, number>(),
    spines: new Map<object, number>(),
    ground: new Map<object, boolean>(),
    steps: new Map<string, object>(),
    consts: new Map<object, object>(),
    facts: new Set<string>(),
    units: new Map<string, Unit>(),
  };
}
function touch(key:object, value:object) {
  FL.opens.set(key, value);
  const memo = (m:any, k:object) => m.get(k);
  memo(FL.teles, key); memo(FL.opens, key); memo(FL.uses, key);
  memo(FL.spines, key); memo(FL.ground, key);
  return memo(FL.opens, key) === value;
}
'''


def transformed():
    return t.transform(compact.compact(FIXTURE)+DECLS)


def test_only_term_keys_replaced_and_no_explicit_eviction():
    code=transformed()
    for name in t.TABLES:
        assert f'{name}: new Sid03Memo<' in code
        assert f'("{name}"),' in code
    assert 'steps: new Map' in code and 'consts: new Map' in code
    assert 'FL.facts.add(key);' in code and 'while (was !== FL.facts.size)' in code
    assert '++v8EmittedSinceGC >= 64' in code
    assert 'FL.opens.clear' not in code


@pytest.mark.parametrize('change',[
    lambda x:x.replace('    teles: new Map','    teles: new WeakMap'),
    lambda x:x+'\nFL.opens.clear();',
    lambda x:x+'\nfor (const k of FL.uses.keys()) {}',
    lambda x:x.replace('++v8EmittedSinceGC >= 128','++v8EmittedSinceGC >= 999'),
])
def test_transform_refuses_unexpected_anchors_or_enumeration(change):
    with pytest.raises(ValueError):t.transform(change(compact.compact(FIXTURE)+DECLS))


def test_actual_ts_keeps_fixed_point_and_live_binder_identity(tmp_path):
    pre=PRELUDE.replace('const FL={facts:new Set<string>(),units:new Map<string,Unit>()};','let FL: ReturnType<typeof file_new>;')
    pre=pre.replace('const process={env:{B03V8_TRACE_PATH:"fixture"}};', '''
let collections = 0;
const PROBES = [];
(globalThis as any).Bun={gc:(_:boolean)=>{collections++}};
const process={env:{B03V8_TRACE_PATH:"fixture"}, memoryUsage:()=>({rss:5*1073741824,heapUsed:123})};
''')
    # Allocate FL only after the class declaration, as in the real compiler.
    prog='''
FL=file_new();
const key={}, binder={};
if (!touch(key,binder)) throw Error("binder drift");
for(let i=0;i<130;i++)unit("extra"+i,()=>"fixed");
'''+PROGRAM.replace('events}));','events,collections,binder:FL.opens.get(key)===binder}));')
    base=run_ts(tmp_path,'old',pre+compact.compact(FIXTURE)+DECLS+prog)
    new=run_ts(tmp_path,'new',pre+transformed()+prog)
    for k in ('text','facts','passes','emissions','binder'):assert new[k]==base[k]
    assert new['binder'] is True and new['collections']>base['collections']
    samples=[x for x in new['events'] if x['event']=='TERM_MEMORY']
    assert samples and any(x['gc_requested'] for x in samples)
    assert samples[-1]['memo_operations']['opens']['writes']==1
    assert samples[-1]['memo_operations']['opens']['hits']>=1


def test_probe_only_does_not_claim_full_qualification(tmp_path,monkeypatch):
    seen=[]
    class FakeScope:
        def __init__(self,*a,**k):pass
        def qualify(self,*a):return {'status':'PASS'}
    monkeypatch.setattr(c,'Scope',FakeScope)
    def stage(name,fn,expected='PASS'):
        seen.append(name)
        if name=='COMPACT_EMITTER_CONTROLS':assert fn()['status']==expected
    scope=s.native_preconditions(tmp_path,{},'', 'bend','cc',{},123,None,stage,scratch=tmp_path,probe_only=True)
    assert isinstance(scope,FakeScope)
    assert seen==['FLOW_CODEC','SCHEDULER','CONCURRENT_MAILBOX','COMPACT_EMITTER_CONTROLS']
    assert s.PROBED not in (s.BUILT,s.PLANNED)


@pytest.mark.parametrize('part,source_only',[(-1,False),(1,True),(True,False)])
def test_probe_argument_validation(tmp_path,part,source_only):
    with pytest.raises(ValueError,match='component probe'):
        s.run(tmp_path,tmp_path,tmp_path/'out',probe_part=part,source_only=source_only)


def test_probe_target_requires_exact_prior_recipe_and_bytes(tmp_path):
    import json
    path=tmp_path/'full/part000';path.mkdir(parents=True)
    source=path/'program.bend';source.write_text('exact source')
    p={'id':0,'source_sha256':s.split.digest(source),'asset_sha256':{},'generated_declarations':5,'owned':['owner']}
    manifest={'parts':[p],'source_sha256':'source'}
    m=path.parent/'manifest.json';m.write_text(json.dumps(manifest))
    (tmp_path/'report.json').write_text(json.dumps({'partition_manifest_sha256':s.split.digest(m)}))
    assert s.probe_target(manifest,0,tmp_path)['prior_recipe']=='EXACT_MATCH'
    assert s.probe_target(manifest,0,None)['prior_recipe']=='NOT_REQUESTED'
    with pytest.raises(ValueError,match='out of range'):s.probe_target(manifest,1,tmp_path)
    with pytest.raises(ValueError,match='differs'):s.probe_target({'parts':[dict(p,owned=['changed'])],'source_sha256':'source'},0,tmp_path)
    source.write_text('tampered')
    with pytest.raises(ValueError,match='input drift'):s.probe_target(manifest,0,tmp_path)
    m.write_text('{}')
    with pytest.raises(ValueError,match='manifest missing or changed'):s.probe_target(manifest,0,tmp_path)


def test_weak_values_only_recomputable_tables():
    code = t.transform(compact.compact(FIXTURE) + DECLS, weak_values=True)
    for name in t.WEAK_VALUE_TABLES:
        assert f'{name}: new Sid03WeakValueMemo<' in code
    assert 'opens: new Sid03Memo<' in code
    assert 'opens: new Sid03WeakValueMemo<' not in code
