import pytest
from tools.python3_to_bend2 import b03v9b_compact_dependencies as c
from tools.python3_to_bend2 import b03v8_selective_emission as v8
from test_python3_to_bend2_b03v8_selective_emission import FIXTURE, PRELUDE, PROGRAM, run_ts


@pytest.mark.parametrize('warmup',[1,2])
def test_compact_preserves_exact_decisions_and_output(tmp_path,warmup):
    old=run_ts(tmp_path,'old',PRELUDE+v8.selective(FIXTURE,warmup)+PROGRAM)
    new=run_ts(tmp_path,'compact',PRELUDE+c.compact(FIXTURE,warmup)+PROGRAM)
    for k in ('text','facts','passes','emissions'):assert new[k]==old[k]
    decision_keys=('pass','skipped','dirty','cold','warmup','units','facts')
    extract=lambda r:[{k:p[k] for k in decision_keys} for p in r['events'] if p['event']=='SELECTIVE_PASS']
    assert extract(new)==extract(old)
    assert not any(x['event']=='TRACE' for x in new['events'])
    assert all(x['newly_stored_bytes']==4*x['unique_missing_observations'] for x in new['events'] if x['event']=='COMPACT_DEPENDENCIES')


def test_positive_only_not_interned_and_negative_deduplicated(tmp_path):
    pre=PRELUDE.replace('function graph(){if(v7Pass===1)fact_add("own","late");if(v7Pass===2)fact_add("own","later");}', 'function graph(){}')
    prog='''
    for(let i=0;i<20000;i++)fact_add("positive",String(i));
    for(let u=0;u<20;u++)unit(String(u),()=>{
      for(let i=0;i<20000;i++)if(!fact("positive",String(i)))throw Error("missing");
      for(let i=0;i<100;i++){fact("absent","same");fact("absent","same");}
      return "fixed";
    });
    c_units();console.log(JSON.stringify({keys:v8Keys.length,bytes:v8LiveBytes,events}));
    '''
    r=run_ts(tmp_path,'stress',pre+c.compact(FIXTURE)+prog)
    assert r['keys']==1 and r['bytes']==80
    p=next(x for x in r['events'] if x['event']=='COMPACT_DEPENDENCIES');assert p['unique_missing_observations']==20


def test_no_trace_allocations_and_fail_closed_anchors():
    s=c.compact(FIXTURE)
    assert 'v8TraceRows' not in s and 'v8StartFacts' not in s and 'B03V8_TRACE_PATH' not in s
    assert 'Uint32Array.from(reads)' in s and 'if (!present)' in s and 'FL.facts.add(key);' in s
    with pytest.raises(ValueError):c.compact(FIXTURE+'\nFL.facts.has("unknown");')
