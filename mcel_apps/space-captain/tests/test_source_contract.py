from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application

def test_paired_space_captain_source():
    result=compile_dsl_application(Path(__file__).resolve().parents[1]/'application.js')
    assert result.valid, result.diagnostics
    ir=result.normalized_ir
    assert ir['application']['appId']=='space-captain'
    assert not ir['layouts']
    assert all(e['risk']=='external-read' for e in ir['effects'])

def test_action_vocabulary_matches_native_executor():
    import json,re,subprocess
    repo=Path(__file__).resolve().parents[3]
    lab=repo/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'
    vis=repo/'main_computer/web/applications/scripts/mcel-space-captain-visualization.js'
    kinds=set(re.findall(r"case'([^']+)'",lab.read_text(encoding='utf-8').split('function execute(',1)[1].split('function tick(',1)[0]))
    actual=json.loads(subprocess.check_output(['node','-e','require(process.argv[1]);console.log(JSON.stringify(globalThis.McelSpaceCaptainVisualization.actionKinds))',str(vis)],text=True))
    assert set(actual)==kinds


def test_semantic_instruments_bind_typed_compiled_fields():
    import json, subprocess
    base=Path(__file__).resolve().parents[1]
    repo=base.parents[1]
    result=compile_dsl_application(base/'application.js')
    assert result.valid, result.diagnostics
    ir=result.normalized_ir
    spec=json.loads((base/'instruments.json').read_text())
    script=repo/'main_computer/web/applications/scripts/mcel-semantic-instruments-shim.js'
    probe="""require(process.argv[1]);const fs=require('fs'),{ir,spec}=JSON.parse(fs.readFileSync(0,'utf8')),api=globalThis.McelSemanticInstrumentsShim;api.validate(ir,spec);for(const m of spec.metrics){const s=structuredClone(spec);s.metrics.find(x=>x.field===m.field).field='nonexistent';let denied=false;try{api.validate(ir,s);}catch(e){denied=true;}if(!denied)throw Error('Accepted missing field');}if(api.niceMax(0)!==1||api.niceMax(31)!==50)throw Error('scale');"""
    subprocess.run(['node','-e',probe,str(script)],input=json.dumps({'ir':ir,'spec':spec}),text=True,check=True)
