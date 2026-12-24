import json,subprocess
def validate(recipes,root="interface-region:generated-root"):
 code=f"""global.window=global;require('./main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js');
 try{{global.McelSemanticOperationalRuntime.validateGeneratedRoot({{rootId:{json.dumps(root)}}},new Set({json.dumps(recipes)}));console.log('accept')}}catch(e){{console.log(e.message)}}"""
 return subprocess.check_output(["node","-e",code],text=True).strip()
def test_baseline():
 assert validate(["root","task"])=="accept"
 assert validate(["root","collection","operations","results"])=="accept"
 assert validate(["root","document"])=="accept"
 assert validate(["results"])=="MCEL_OPERATIONAL_REFUSED:generated-root-invalid"
 assert validate(["root","task"],"wrong")=="MCEL_OPERATIONAL_REFUSED:generated-root-invalid"
import tests.test_slv01b_composition as slv
def authentic(src):
 c=slv.compose(src);recipes=[r["recipe"] for r in c["regions"]]
 print(recipes);return validate(recipes,c["rootId"])
def test_a_static_normative(): assert authentic(slv.STATIC)=="accept"
def test_b_form_normative(): assert authentic(slv.FORM)=="accept"
def test_c_operational_normative(): assert authentic(slv.OPERATIONAL)=="accept"
def test_d_collection_normative(): assert authentic(slv.COLL)=="accept"
