"""Regression guards for graph processing and observable strict compilation."""
import json
import time
from pathlib import Path
from tools.python3_to_bend2.declaration_order import reorder_bend_declarations
from tools.python3_to_bend2.service_continuation_gc import instrument
from tools.python3_to_bend2.b03_progress import BuildProgress


def test_declaration_order_sparse_graph():
    # A large sparse graph must not search every declaration for every token.
    # Keep independent groups so this tests the sparse graph rather than the
    # recursion limit of the existing depth-first traversal.
    code = 'import Base\n\n' + '\n\n'.join(
        f'def F.f{i}() -> U32:\n  ' + (f'F.f{i-1}()' if i % 5 else '0')
        for i in reversed(range(20000))) + '\n'
    out = reorder_bend_declarations(code)
    assert out.count('def F.f') == 20000
    assert out.index('def F.f19995(') < out.index('def F.f19999(')
    assert '@unsafe' not in out


def test_declaration_order_cycle_and_constructor():
    code = '''def F.a() -> T:
  F.b()

def F.b() -> T:
  F.a()

type T is Data:
  C{}

def F.c() -> T:
  C{}
'''
    out = reorder_bend_declarations(code)
    assert out.count('@unsafe def F.') == 2
    assert out.index('type T') < out.index('def F.a(')
    assert out.index('type T') < out.index('def F.c(')


def test_gc_reverse_graph_retains_transitive_roots():
    code = '''@unsafe def SOJoin.decide(pending: Bool,target: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
    IO.pure(String,target)
'''
    for i in range(30):
        call = 'SOJoin.decide(True{},root,pause)' if not i else f'F.f{i-1}(root,pause)'
        code += f'\ndef F.f{i}(root: String,pause: Chan(Unit)) -> IO(String):\n  do IO<String>:\n    x : String <- {call}\n    IO.pure(String,root)\n'
    code += '''
def main() -> IO(Unit):
  do IO<Unit>:
    +frame : String <- Service.raw("frame","")
    IO.pure(Unit,Unit{})
'''
    out = instrument(code)
    assert out.count('Service.raw("gc_pin",') == 30
    assert out.count('Service.raw("gc_unpin",') == 30
    assert 'F.f29(+root: String' in out


def test_progress_heartbeat_and_stack(tmp_path):
    with BuildProgress(tmp_path, interval=0.02) as progress:
        progress('TEST_STAGE', declarations=7)
        deadline = time.monotonic()+3
        while not (tmp_path/'stacks.txt').exists() and time.monotonic()<deadline:
            time.sleep(0.01)
    rows = [json.loads(s) for s in (tmp_path/'progress.jsonl').read_text().splitlines()]
    assert rows[0]['event'] == 'START'
    assert any(r['event']=='HEARTBEAT' and r['stage']=='TEST_STAGE' for r in rows)
    assert rows[-1]['event'] == 'FINISH'
    assert 'test_progress_heartbeat_and_stack' in (tmp_path/'stacks.txt').read_text()
