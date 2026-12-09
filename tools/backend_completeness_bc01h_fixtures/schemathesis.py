import sys,json,pathlib
import schemathesis
from hypothesis import given,settings,seed
mode=sys.argv[1]; p=pathlib.Path('/data'); endpoint='/ok/{n}' if mode=='bounded_conforming' else '/bad/{n}'
operation={'parameters':[{'name':'n','in':'path','required':True,'schema':{'type':'integer','minimum':1,'maximum':9}}],'responses':{'200':{'description':'integer','content':{'application/json':{'schema':{'type':'object','required':['value'],'properties':{'value':{'type':'integer'}}}}}}}}
schema=schemathesis.from_dict({'openapi':'3.0.0','info':{'title':'fixture','version':'1'},'paths':{endpoint:{'get':operation}}},base_url='http://api:8000')
op=schema[endpoint]['GET']; seen=[]
@seed(421)
@settings(max_examples=9,deadline=None,database=None)
@given(op.as_strategy())
def good(case):
 response=case.call(); case.validate_response(response); assert response.json()['value']==int(case.path_parameters['n'])*7; seen.append(case.path_parameters['n'])
if mode=='bounded_conforming': good(); assert len(seen)>=3
else:
 case=op.make_case(path_parameters={'n':1}); response=case.call(); assert response.status_code==200 and response.json()=={'value':'invalid'}
 try: case.validate_response(response)
 except AssertionError: pass
 else: raise AssertionError('SCHEMA_VIOLATION_NOT_DETECTED')
 counter={'seed':421,'path':'/bad/1','value':'invalid'}
 if mode=='seeded_violation': (p/'counter.json').write_text(json.dumps(counter))
 else: assert json.loads((p/'counter.json').read_text())==counter
print('BC01D_PASS')
