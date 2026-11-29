"""Production source integration tests; not substitute for actual native gate."""
from pathlib import Path
import base64
import hashlib
import json
import shutil
import subprocess

import pytest
from tools.python3_to_bend2.production_integer import compile_exports, EXPORTS, REVIEWED_MODULES, Linker, MAX_INT
from tools.python3_to_bend2.production_policy import compile_candidate, check_context
from tools.python3_to_bend2.production_build import collect_oracle, payload, SEPARATOR, accept_native, sha
from tools.python3_to_bend2.proof_system import ProofError
from tools.python3_to_bend2.syntax import TranslationError
from tools.python3_to_bend2.bakeoff_lowering import block

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='module')
def hub():
    return compile_exports(ROOT)

@pytest.fixture(scope='module')
def policy(tmp_path_factory):
    folder=tmp_path_factory.mktemp('linked')/'candidate'
    return folder,compile_candidate(ROOT,folder)


def test_real_source_comparisons(hub):
    code,compiled,meta=hub
    rows=collect_oracle(ROOT,compiled)
    assert len(rows)==256 and {r['export'] for r in rows}==set(EXPORTS)
    assert len(meta['linked_symbols'])==11
    assert meta['whole_service_proof']=='NOT_ESTABLISHED'
    assert all('def HubExport.'+name+'(' in code for name in EXPORTS)
    assert 'PY_BEND_A' in code and 'PY_BEND_B' in code
    assert sha(code.encode())==meta['source_sha256']
    # Cases are runtime data; changing the test vector does not change code.
    left,right=payload(code,rows).split(SEPARATOR.encode())
    assert len(right.strip().splitlines())==len(rows)
    assert left==code.rstrip('\n').encode()+b'\n'


def test_source_review_drift(tmp_path):
    for module in REVIEWED_MODULES:
        name=module.replace('.','/')+'.py';p=tmp_path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((ROOT/name).read_bytes())
    p=tmp_path/'main_computer/credit_units.py'
    p.write_bytes(p.read_bytes()+b'\n# drift\n')
    with pytest.raises(TranslationError,match='source drift'):compile_exports(tmp_path)


def test_non_total_divisor_refused(tmp_path):
    (tmp_path/'probe.py').write_text('def divide(a,b):\n    return a // b\n')
    with pytest.raises(TranslationError,match='divisor'):Linker(tmp_path).compile({'divide':('probe','divide',('a','b'))})


def test_live_policy_linkage(policy):
    folder,record=policy;check_context(folder,record)
    assert record['proof_laws']==21
    assert record['files']['PROOF.bend']=='5905ceb75939c3e950c7171f6ecb3abba156b0e421c0f9f465c14dffac0afec5'
    assert len(record['sites'])==8
    source=(folder/'service.bend').read_text()
    for site in record['sites']:
        if site.get('backend')=='C':assert site['new'] in (folder/'parity_effects.c').read_text()
        else:assert site['new'] in block(source,site['native_function'])
    assert record['whole_service_proof']=='NOT_ESTABLISHED'
    assert record['production_promotion'] is False


def test_context_drift(policy,tmp_path):
    folder,record=policy;copy=tmp_path/'candidate';shutil.copytree(folder,copy)
    (copy/'service.bend').write_text('changed')
    with pytest.raises(ProofError,match='context drift'):check_context(copy,record)


def test_real_generated_c_ledger(policy,tmp_path):
    cc=shutil.which('cc') or shutil.which('gcc')
    if not cc:pytest.skip('C compiler unavailable')
    folder,record=policy
    # Compile the exact patched ledger header, extracted from the staged C,
    # rather than reconstructing a mathematically similar test ledger.
    staged=(folder/'parity_effects.c').read_text()
    header=(ROOT/'tools/python3_to_bend2/parity_admission.h').read_text()
    for site in record['sites']:
        if site.get('backend')=='C':header=header.replace(site['old'],site['new'])
    assert header in staged
    (tmp_path/'ledger.h').write_text(header)
    c=tmp_path/'test.c';exe=tmp_path/'test'
    c.write_text('''#include <assert.h>
#include <stdio.h>
#define PARITY_MAX_CLIENTS 64
#define PARITY_MAX_PENDING 16
#define PARITY_MAX_ADMIN 8
#define PARITY_MAX_STREAM_BYTES 2097152ull
#define PARITY_MAX_AGGREGATE_BYTES 8388608ull
#include "ledger.h"
static void id(char *b,int i){sprintf(b,"stream-%d",i);}
int main(void){char b[81];
 for(int i=0;i<16;i++){id(b,i);assert(parity_reserve(b,strlen(b),0));}
 id(b,16);assert(!parity_reserve(b,strlen(b),0));
 for(int i=0;i<16;i++){id(b,i);parity_auth(b,strlen(b));}
 for(int i=16;i<64;i++){id(b,i);assert(parity_reserve(b,strlen(b),0));parity_auth(b,strlen(b));}
 id(b,64);assert(!parity_reserve(b,strlen(b),0));
 for(int i=0;i<64;i++){id(b,i);parity_release(b,strlen(b));}
 for(int i=0;i<8;i++){id(b,i);assert(parity_reserve(b,strlen(b),1));parity_auth(b,strlen(b));}
 id(b,8);assert(!parity_reserve(b,strlen(b),1));assert(parity_reserve(b,strlen(b),0));
 for(int i=0;i<4;i++){id(b,i);assert(parity_charge(b,strlen(b),2097152));assert(!parity_charge(b,strlen(b),1));}
 id(b,4);assert(!parity_charge(b,strlen(b),1));
 id(b,0);parity_uncharge(b,strlen(b),1048576);id(b,4);assert(parity_charge(b,strlen(b),1048576));
 for(int i=0;i<9;i++){id(b,i);parity_release(b,strlen(b));}assert(parity_total_bytes==0);
 return 0;}
''')
    subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)


def test_native_evidence_fails_closed(tmp_path):
    rows=[{'export':'positive_credit_wei','args':[1,0],'expected':1}]
    assert accept_native(subprocess.CompletedProcess([],70,'','compile failed'),rows,tmp_path)['status']=='NATIVE_FAILED'
    with pytest.raises(ProofError,match='native tag'):accept_native(subprocess.CompletedProcess([],0,'1\n',''),rows,tmp_path)
    assert not (tmp_path/'hub-integer-native.bin').exists()
    fake=b'\x7fELFtest'
    tags=f'PRODUCTION_BINARY_BASE64={base64.b64encode(fake).decode()}\nPRODUCTION_BINARY_SHA256={sha(fake)}\nPRODUCTION_COMPILER_SHA256={"a"*64}\nPRODUCTION_REFUSAL=invalid_export\nPRODUCTION_REFUSAL=positive_credit_wei\n'
    with pytest.raises(ProofError,match='result mismatch'):accept_native(subprocess.CompletedProcess([],0,'true\n',tags),rows,tmp_path)
    with pytest.raises(ProofError,match='binary integrity'):accept_native(subprocess.CompletedProcess([],0,'1\n',tags.replace(sha(fake),'b'*64)),rows,tmp_path)
    assert not (tmp_path/'hub-integer-native.bin').exists()


def test_generated_bend_has_no_local_match_scrutinee(hub, policy):
    """Regression for the pinned Bend 2.0.40 local-binder diagnostic.

    This structural check is not a replacement for running Bend itself.
    """
    import re
    from tools.python3_to_bend2.bakeoff_lowering import block
    codes=(hub[0], (policy[0]/'service.bend').read_text())
    # Each of the 15 failing sites used this exact emitted structure. Scan
    # both complete generated files, not just the first failing definition.
    invalid=re.compile(r'(?m)^([ \t]+)(\w+)\s*=[^\n]*\n\1match\s+\2(?:\s|:)')
    for code in codes:
        assert not invalid.search(code)
    for name, flag in [('ProdInt.pow_step','zero'),('ProdInt.digits_step','valid'),('ProdInt.unsigned_step','valid')]+[(f'HubExport.dispatch_case_{i}','found') for i in range(len(EXPORTS))]:
        body=block(codes[0],name)
        assert flag+': Bool' in body.splitlines()[0]
        assert 'match '+flag+':' in body
    for name, flag in [('ParityProof.proof_type','allowed'),('ParityProof.primary_verified','refused'),('ParityProof.lab_verified','refused')]:
        body=block(codes[1],name)
        assert flag+': Bool' in body.splitlines()[0]
        assert 'match '+flag+':' in body


def test_failed_candidate_skips_entire_differential_suite(monkeypatch,tmp_path,capsys):
    from tools.python3_to_bend2 import seh_replacement_docker as replacement
    from types import SimpleNamespace
    def fail_probe(*args,**kwargs):
        pytest.fail('probe must never run following failed candidate build')
    monkeypatch.setattr(replacement,'case_run',fail_probe)
    monkeypatch.setattr(replacement,'image_contract',fail_probe)
    def fail_build(docker,work,base,sources,report):
        report['service_builds'].append({'status':'BUILD_FAILED','detail':'compiler diagnostic'})
        return None
    docker=SimpleNamespace(call=lambda *a,**kw:SimpleNamespace(stdout='base-image\n'))
    report={'bend_version':'bend 2.0.40','source_integrity':'PASS'}
    replacement.run_replacement(docker,ROOT,tmp_path,'native',report,builder=fail_build,measure=False)
    replacement.finalize_replacement(report)
    assert report['replacement_build_gate']=='BUILD_FAILED'
    assert report['replacement_measurement_gate']=='NOT_RUN_BUILD_FAILED'
    assert report['replacement_cases']==[]
    assert 'compiler diagnostic' in report['error']
    assert report['replacement_gate']=='NOT_REPLACEABLE'
    assert report['replacement_milestone_gate']=='INCOMPLETE'
    assert 'functional probes skipped' in capsys.readouterr().out


def _assert_ordered_parameter_matches(source):
    """Check direct multi-scrutinee matches in generated Bend declarations.

    This is a targeted static regression, not Bend's parser/type checker.
    Ignore type argument commas and nested parameter-type parentheses.
    """
    import re
    definition = re.compile(r'^(?:@unsafe )?def\s+([\w.]+)\(')
    parameters = []
    name = None
    for line in source.splitlines():
        decl = definition.match(line)
        if decl:
            name = decl.group(1)
            parameters = []
            start = decl.end()
            depth = 0
            field = start
            for i in range(start, len(line)):
                c = line[i]
                if c == ')' and depth == 0 or c == ',' and depth == 0:
                    param = re.match(r'\s*\+?([\w]+)\s*:', line[field:i])
                    if param:
                        parameters.append(param.group(1))
                    if c == ')':
                        break
                    field = i + 1
                elif c in '(<[{':
                    depth += 1
                elif c in ')>]}' and depth:
                    depth -= 1
        m = re.fullmatch(r'\s+match\s+([\w]+(?:\s+[\w]+)+):\s*', line)
        if m:
            fields = m.group(1).split()
            assert all(x in parameters for x in fields), (name, fields, parameters)
            indices = [parameters.index(x) for x in fields]
            assert indices == sorted(set(indices)), (name, fields, parameters)


def test_multi_match_parameter_order(hub, policy):
    _assert_ordered_parameter_matches(hub[0])
    _assert_ordered_parameter_matches((policy[0]/'service.bend').read_text())
    assert 'def ProdInt.finish(parsed: Maybe<&2,List<&2,U32>>, negative: Bool)' in hub[0]
    assert 'ProdInt.finish(ProdInt.digits(text,Nil{}),negative)' in hub[0]


def test_multi_match_regression_rejects_reversed_or_duplicate():
    for fields in ('parsed negative', 'negative negative'):
        with pytest.raises(AssertionError):
            _assert_ordered_parameter_matches('def probe(negative: Bool, parsed: Maybe<&2,List<&2,U32>>) -> Bool:\n  match '+fields+':\n')
    _assert_ordered_parameter_matches('def probe(parsed: Maybe<&2,List<&2,U32>>, negative: Bool) -> Bool:\n  match parsed negative:\n')
