import json,sys
from pathlib import Path
ROOT=Path.home()/'workspace/main_computer/fresh-1439/main_computer_test';sys.path.insert(0,str(ROOT))
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_composition import P3_POLICY,synthesize_composition,verify_composition
import tests.test_slv01b_composition as t,tempfile
with tempfile.TemporaryDirectory() as d:
 p=Path(d)/'application.js';p.write_text(t.FORM);r=compile_dsl_application(p);assert r.valid
 c=synthesize_composition(r.normalized_ir,policy=P3_POLICY);verify_composition(r.normalized_ir,c)
 payload=json.dumps({'ir':r.normalized_ir,'composition':c}).replace('<','\\u003c')
 base=ROOT/'main_computer/web/applications'
 css=(base/'styles/mcel-semantic-workbench.css').read_text()
 scripts=''.join('<script>\n'+(base/'scripts'/n).read_text()+'\n</script>' for n in ('mcel-semantic-layout-inference.js','mcel-semantic-value-updaters.js','mcel-semantic-operational-runtime.js'))
 html=f'''<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body class=mcel-workbench-page><div id=root-a></div><div id=root-b></div><p id=mcel-workbench-status></p><script type="application/json" id=mcel-generated-data>{payload}</script>{scripts}<script>const data=JSON.parse(document.getElementById("mcel-generated-data").textContent);const app=McelSemanticOperationalRuntime.mount(document.getElementById("root-a"),data.ir,{{capabilities:{{authorize:async()=>true,invoke:async req=>{{window.__invocations=(window.__invocations||[]);window.__invocations.push(req);return req.operation==="observe"?(window.__obs=(window.__obs||0)+1,window.__obs===2?"busy":"ready"):"Accepted"}}}},composition:data.composition,presentation:"expert"}});window.__appA=app;window.__appB=McelSemanticOperationalRuntime.mount(document.getElementById("root-b"),data.ir,{{capabilities:{{authorize:async()=>true,invoke:async req=>{{window.__invocationsB=(window.__invocationsB||[]);window.__invocationsB.push(req);return "Accepted: "+req.arguments.name}}}},composition:data.composition,presentation:"expert"}});</script></body></html>'''
 Path('/tmp/mth.html').write_text(html);print('page',len(html))
