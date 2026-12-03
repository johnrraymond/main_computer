from pathlib import Path
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2.b03d_records import records_gate
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
ROOT=Path(__file__).resolve().parents[1]

def test_actual_financial_model_emits(tmp_path):
    r=records_gate(ROOT,tmp_path,SimpleNamespace(source_only=True,timeout=60))
    assert r['status']=='FINANCIAL_RECORDS_EMITTED_NOT_VERIFIED'
    assert r['cases']==5
    assert r['oracle'][-1]=='ERR:ValueError:Unsupported credit hold status: invalid'
    assert not r['production_promotion']

def test_frozen_mutation_outside_post_init_rejected():
    source='''from __future__ import annotations
from dataclasses import dataclass
@dataclass(frozen=True)
class R:
    x: int
    def illicit(self):
        object.__setattr__(self,"x",3)
def main():
    R(1).illicit()
'''
    with pytest.raises(TranslationError,match='object.__setattr__ restricted'):
        Compiler(source,'entry.py').compile(entry=True)
