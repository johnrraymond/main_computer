"""Source-bound differential tests for complete immutable-value modules.

Probe inputs are independent test data, not replacement application logic.
Only the reviewed, unchanged source is compiled; all its functions are emitted.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from . import native_execution as native
from .build import compile_native, unpack_native
from .compiler_semantics_gate import RUN_ELF
from .value_module import translate_module

MODEL = 'main_computer/model_execution_contract.py'
CREDIT = 'main_computer/credit_units.py'


def model_cases():
    work={'model':'gemma4:26b-a4b-it','operation':'chat.completions','capabilities':['chat.completions','stream']}
    market={'models':[work['model']],'capabilities':['chat.completions','stream']}
    success={'status':'success','response':{'model':work['model']}}
    return [
        *[('model_id',(x,)) for x in ['m','a'*128,'a'*129,'a.b_c:/-','/invalid','a\n','é','',None,True,42,[]]],
        *[('operation_id',(x,)) for x in ['chat.completions','a:b-c_d','a/b','a'*128,'a'*129,None]],
        *[('advertised_models',(x,)) for x in [market,{'models':['a','a']},{'models':['a'],'model':'b'},{'models':[]},{'models':[1]},{'models':['a']*33},None]],
        *[('advertised_operations',(x,)) for x in [market,{'capabilities':['chat','chat']},{'capabilities':[]},{'capabilities':['a/b']},False]],
        *[('request_contract',(x,)) for x in [work,{'model':'a','operation':'chat'}, {'model':'a','capabilities':['chat','stream','chat']},{'model':'a','input':{'kind':'chat'}},{'model':'a','input':{'kind':True}}, {'model':'a','requires_verified_execution':True,'operation':'chat'},{'model':'a','requires_verified_execution':1,'operation':'chat'},{'model':'a','confidential':True},{'model':'a','trust_tier':'verified'},{'model':'a','execution_assurance':'attested'},{'model':'a','capabilities':['chat'],'required_capabilities':['other']},{'model':'a','operation':'chat','capabilities':['stream']},{'model':'a','capabilities':'chat'},{'model':'a','capabilities':[None]},{'model':'a'},None]],
        *[('market_supports',x) for x in [(market,work),({'models':['other'],'capabilities':market['capabilities']},work),({'models':market['models'],'capabilities':['chat.completions']},work),(None,work),(market,{'model':'a','requires_verified_execution':True})]],
        *[('verify_execution_result',(work,x)) for x in [success,{'status':'success','response':{'model':'other'}},{'status':'error'},{'status':'success','response':None},{**success,'solution':{'model':{'family':work['model']}}},{**success,'solution':{'model':{'family':'other'}}},{**success,'solution':{'model':None}},None]],
    ]


def credit_cases():
    # Actual-module probes: every original function, including defaults,
    # explicit keyword binding, exact huge integers, and error paths.
    unit=10**18
    return [
        *[('positive_credit_wei',(x,)) for x in [0,1,-1,unit,2**96,'  12  ','+12','1_000','-001','1.0','bad',None,True]],
        ('positive_credit_wei',('bad',),{'default':27}),
        ('positive_credit_wei',('bad',),{'default':-27}),
        ('positive_credit_wei',('bad',),{'default':'99'}),
        ('positive_credit_wei',('bad',),{'default':'bad'}),
        *[('credit_wei_to_display_text',(x,)) for x in [0,1,unit,unit+1,-3,'bad',2**96]],
        ('credit_wei_to_display_text',(unit+125000000000000000,),{'unit':'energy credits'}),
        *[('eth_wei_to_decimal_text',(x,)) for x in [0,1,10,unit-1,unit,unit+1,unit+100000000000000000,2**96,-1,'bad']],
        *[('eth_wei_to_display_text',(x,)) for x in [0,unit+1,2**96]],
        *[('require_credit_wei',(x,)) for x in [1,0,-1,'+123','bad',True,None,2**96]],
        ('require_credit_wei',(0,),{'allow_zero':True}),
        ('require_credit_wei',(-1,),{'allow_zero':True,'field_name':'cost'}),
        ('require_credit_wei',('bad',),{'field_name':'price'}),
        *[('credit_count_to_wei',(x,)) for x in [0,1,-1,True,False,2**96,'1_001','bad',None,[],{},'\x1c2']],
        *[('credit_wei_to_whole_credits_floor',(x,)) for x in [0,unit-1,unit,2*unit+1,2**96,'bad']],
        *[('credit_wei_to_decimal_text',(x,)) for x in [0,1,unit-1,unit,unit+1,unit+100000000000000000,2**96,'bad']],
        *[('credit_decimal_text_to_wei',(x,)) for x in ['0','-0','1','1.25','.5','1.','+1.25','1_000.00','1e-18','1e-19','1.000000000000000001','1.0000000000000000001','2.5e-18','9.9999999999999999999999999995','1.2345678901234567890123456785','1.2345678901234567890123456795','9999999999999999999999999999.5','NaN','sNaN','Infinity','-Infinity','-1','bad','.',None,True,2**96]],
        ('credit_decimal_text_to_wei',('1e-19',),{'round_up':False}),
        ('credit_decimal_text_to_wei',('0.000000000000000001',),{'round_up':False}),
        ('credit_decimal_text_to_wei',('bad',),{'default':'1.25'}),
        ('credit_decimal_text_to_wei',('bad',),{'default':'bad'}),
        ('credit_decimal_text_to_wei',('0',),{'minimum_wei':23}),
        ('credit_decimal_text_to_wei',('1',),{'maximum_wei':23}),
        ('credit_decimal_text_to_wei',('1',),{'maximum_wei':5,'minimum_wei':7}),
        ('credit_decimal_text_to_wei',('1',),{'maximum_wei':-5}),
        ('credit_decimal_text_to_wei',('1',),{'minimum_wei':'bad'}),
        *[('credit_wei_product',x) for x in [(0,1),(3,unit+1),(-2,1),(True,unit),('bad',1),(2,'bad'),(2**96,2**96),('123','456')]],
        *[('exact_selection_credit_wei',(x,),{'field_name':'price'}) for x in (
            '0','1','0000000001','10','0.25','1.2','1.000000000000000001',
            '0.000000000000000001','9999999999.999999999999999999',
            '10000000000','1.0000000000000000000','1.','.1','1..2','1.2.3',
            '-1','+1','1e2',' 1','1 ','1\n','١','1.٢','',None,True,1)],
    ]


ORACLE = r'''
import json,runpy,sys
from pathlib import Path
p=Path(sys.argv[1]); cases=json.loads(Path(sys.argv[2]).read_text(encoding='utf8'))
namespace=runpy.run_path(str(p),run_name='source_bound_module_probe')
def encode(x):
    if x is None:return 'N;'
    if type(x) is bool:return 'B1;' if x else 'B0;'
    if type(x) is int:return 'I'+str(x)+';'
    if type(x) is str:return 'S'+str(len(x))+':'+x
    if type(x) is list:return 'L['+''.join(map(encode,x))+']'
    if type(x) is tuple:return 'T['+''.join(map(encode,x))+']'
    if type(x) is dict:return 'D['+''.join(encode(v) for pair in x.items() for v in pair)+']'
    raise RuntimeError('unsupported probe result')
for case in cases:
    name,args=case[:2];kwargs=case[2] if len(case)==3 else {}
    try: result=namespace[name](*args,**kwargs)
    except Exception as exc:
        print('ERR:'+type(exc).__name__+(':'+str(exc) if type(exc).__module__=='source_bound_module_probe' else ''))
    else:print('OK:'+encode(result))
'''


def sha(x):return hashlib.sha256(x).hexdigest()


def expected_lines(path,cases,folder,timeout):
    manifest=folder/'cases.json';manifest.write_text(json.dumps(cases,ensure_ascii=True),encoding='utf8')
    proc=subprocess.run([sys.executable,'-I','-c',ORACLE,str(path),str(manifest)],capture_output=True,encoding='utf8',timeout=min(60,timeout))
    if proc.returncode or proc.stderr:raise RuntimeError('Python oracle failed: '+proc.stderr[-4000:])
    lines=proc.stdout.splitlines()
    if len(lines)!=len(cases):raise RuntimeError('probe output framing mismatch')
    return lines


def match(expected,actual):
    # Domain refusals must never compare equal to application exceptions.
    # Compare explicit custom exception messages, and built-in exception type.
    if expected.startswith('ERR:') and expected.count(':')==1:
        return actual==expected or actual.startswith(expected+':')
    return actual==expected


def cases_for(rel):return {MODEL:model_cases,CREDIT:credit_cases}.get(rel,lambda:[])()


def run(path,rel,folder,*,bend='bend',wsl=False,timeout=600,source_only=False,ready=False,cases_override=None):
    path=Path(path);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    raw=path.read_bytes();cases=cases_for(rel) if cases_override is None else list(cases_override)
    code=translate_module(raw.decode('utf-8-sig'),rel,cases=cases)
    data=code.encode('utf8');(folder/'program.bend').write_bytes(data)
    row={'backend':'immutable_value_module','source_sha256':sha(raw),'bend_sha256':sha(data),'scope':'ALL_SOURCE_FUNCTIONS_EMITTED_CLOSED_IMMUTABLE_ABI','cases':len(cases),'native_matches':0,'status':'EMITTED'}
    if rel==CREDIT:
        row['limitations']=['Default Decimal context only (precision 28, ROUND_HALF_EVEN); bounded coefficient/exponent and reviewed finite arithmetic.', 'Exception outcome ABI is kind/message, not traceback or cause identity.', 'No general Python float, container repr, arbitrary object conversion or unsupported Unicode numeric input.', 'A differential pass establishes only the tested input cases.']
    if cases:
        expected=expected_lines(path,cases,folder,timeout)
        row['oracle']=expected
    if not source_only and ready:
        try:
            result=compile_native(code,bend,wsl,timeout)
            (folder/'compiler.stderr.txt').write_text(result.stderr,encoding='utf8')
            binary,compiler,h=unpack_native(result);elf=folder/'program.bin';elf.write_bytes(binary)
            row.update(status='LIBRARY_NATIVE_BUILT',binary_sha256=h,compiler_sha256=compiler)
            if cases:
                if wsl:proc=native._wsl(RUN_ELF,bend,h,source=binary,timeout=timeout)
                else:
                    elf.chmod(0o700);proc=subprocess.run([str(elf)],capture_output=True,encoding='utf8',timeout=timeout)
                row['actual']=proc.stdout.splitlines();row['exit']=proc.returncode;row['stderr']=proc.stderr
                row['native_matches']=sum(match(a,b) for a,b in zip(expected,row['actual']))
                row['status']='LIBRARY_NATIVE_DIFFERENTIAL_PASS' if proc.returncode==0 and not proc.stderr and len(row['actual'])==len(expected) and row['native_matches']==len(expected) else 'LIBRARY_NATIVE_DIFFERENTIAL_FAILED'
        except Exception as exc:
            row.update(status='LIBRARY_NATIVE_REJECTED',error=str(exc))
    if path.read_bytes()!=raw:row['status']='INPUT_CHANGED'
    (folder/'value_module.json').write_text(json.dumps(row,indent=2,ensure_ascii=True)+'\n',encoding='utf8')
    return row


def main(argv=None):
    """Fast repeatable native gate for a single actual module."""
    import argparse,time,uuid
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--module',required=True,choices=('model_execution_contract','credit_units'))
    parser.add_argument('--project-root',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--bend',default='bend')
    parser.add_argument('--wsl',action='store_true')
    parser.add_argument('--source-only',action='store_true')
    parser.add_argument('--timeout',type=int,default=600)
    args=parser.parse_args(argv)
    if args.timeout<1:parser.error('--timeout must be positive')
    root=args.project_root.resolve();rel='main_computer/'+args.module+'.py'
    folder=root/'runtime/reports/python3_to_bend2_value_module'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    try:
        row=run(root/rel,rel,folder,bend=args.bend,wsl=args.wsl,timeout=args.timeout,source_only=args.source_only,ready=not args.source_only)
    except Exception as exc:
        folder.mkdir(parents=True,exist_ok=True)
        row={'status':'LIBRARY_GATE_ERROR','error':str(exc),'native_matches':0,'cases':len(cases_for(rel))}
        (folder/'value_module.json').write_text(json.dumps(row,indent=2)+'\n',encoding='utf8')
    print('SLH_COMPILE LIBRARY_GATE '+rel+' '+row['status']+' '+str(row['native_matches'])+'/'+str(row['cases']),flush=True)
    if row.get('error'):print(row['error'],flush=True)
    print('REPORT '+str(folder/'value_module.json'),flush=True)
    return 0 if row['status']==('EMITTED' if args.source_only else 'LIBRARY_NATIVE_DIFFERENTIAL_PASS') else 2

if __name__=='__main__':raise SystemExit(main())
