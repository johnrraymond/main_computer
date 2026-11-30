"""Host tests for the source-pinned decomposition, not checker acceptance."""
import hashlib
from pathlib import Path
import shutil
import subprocess

import pytest
from tools.python3_to_bend2 import service_ledger_decomposition as d
from tools.python3_to_bend2 import service_ledger_proof as p
from tools.python3_to_bend2.production_policy import compile_candidate
from tools.python3_to_bend2.proof_system import ProofError


@pytest.fixture(scope='module')
def extracted(tmp_path_factory):
    folder=tmp_path_factory.mktemp('ledger-decomp');context=folder/'candidate'
    compile_candidate(Path(__file__).resolve().parents[1],context)
    return p.ledger_source(context)


def test_inventory_and_full_domain(extracted):
    limits,source=extracted
    cases=d.generate_cases(limits,source)
    assert tuple(cases)==d.CASES
    assert hashlib.sha256(source.encode()).hexdigest()==d.SOURCE_SHA
    for name,code in cases.items():
        assert '#define PARITY_MAX_CLIENTS 64\n' in code
        assert '#define PARITY_MAX_PENDING 16\n' in code
        assert '#define PARITY_MAX_ADMIN 8\n' in code
        assert all('"'+prop+'"' in code for prop in d.REQUIRED[name])
        if name!='initial':assert 'parity_slots[' not in code
    assert 'A(i>=0 && i<PARITY_MAX_CLIENTS)' in cases['lookup_step']
    assert 'A(i>=0 && i<PARITY_MAX_CLIENTS)' in cases['reserve_scan']
    assert 'A(ra<PARITY_MAX_CLIENTS)' in cases['reserve']
    assert 'C cutpoint projection and induction/composition rule' in d.COMPOSITION['not_kernel_checked']


@pytest.mark.parametrize('name',d.CASES)
def test_c_syntax(extracted,tmp_path,name):
    if not shutil.which('cc'):pytest.skip('C compiler unavailable')
    path=tmp_path/f'{name}.c';path.write_text(d.generate_cases(*extracted)[name])
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsyntax-only',str(path)],check=True)


@pytest.mark.parametrize('old,new',[
    ('return i;','return 0;'),('free_slot=i;','free_slot=0;'),
    ('s->pending=1','s->pending=0'),('s->bytes+=bytes','s->bytes-=bytes'),
    ('parity_total_bytes-=bytes','parity_total_bytes+=bytes'),
    ('memset(&parity_slots[i],0','memset(&parity_slots[i],1')])
def test_source_mutation_rejected(extracted,old,new):
    limits,source=extracted;assert old in source
    with pytest.raises(ProofError,match='unreviewed'):
        d.generate_cases(limits,source.replace(old,new,1))


def test_capacity_reduction_rejected(extracted):
    limits,source=extracted
    with pytest.raises(ProofError,match='unreviewed'):
        d.generate_cases({**limits,'MAX_CLIENTS':2},source)


def test_previously_verified_lean_unchanged(extracted):
    limits,_=extracted
    assert hashlib.sha256(p.lean(limits,*p.semantics(limits)).encode()).hexdigest()=='1136bb81463b1353a408faafa1236da538cedc59b4635949bf3fac17aea837b8'
