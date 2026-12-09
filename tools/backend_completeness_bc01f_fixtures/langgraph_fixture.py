import sys,sqlite3,os
from typing import TypedDict
from langgraph.graph import StateGraph,START,END
from langgraph.types import interrupt,Command
from langgraph.checkpoint.sqlite import SqliteSaver
mode,nonce=sys.argv[1:]
class State(TypedDict,total=False):
    value:int
    result:int
    identity:str

def gate(state): return {'result':state['value']*int(interrupt('factor'))}
def effect(state):
    # Real side-effect sink; uniqueness is deliberately a fixture-level contract.
    with sqlite3.connect('/data/effects.sqlite') as db:
        db.execute('CREATE TABLE IF NOT EXISTS effects (identity TEXT PRIMARY KEY, result INTEGER)')
        db.execute('CREATE TABLE IF NOT EXISTS attempts (identity TEXT NOT NULL)')
        db.execute('INSERT INTO attempts VALUES (?)',(state['identity'],))
        db.execute('INSERT OR IGNORE INTO effects VALUES (?,?)',(state['identity'],state['result']))
        assert db.execute('SELECT result FROM effects WHERE identity=?',(state['identity'],)).fetchone()==(state['result'],)
    return {'result':state['result']}
def count(identity,table='effects'):
    with sqlite3.connect('/data/effects.sqlite') as db:
        assert table in ('effects','attempts')
        return db.execute('SELECT count(*) FROM '+table+' WHERE identity=?',(identity,)).fetchone()[0]
def assert_pending(snapshot, identity, value):
    # LangGraph 0.3.34 exposes interrupts in persisted PregelTask objects.
    # A pending node alone is insufficient: verify the actual resumable payload.
    assert snapshot.next==('gate',), 'LG_PENDING_GATE_MISMATCH'
    assert snapshot.values.get('value')==value and snapshot.values.get('identity')==identity, 'LG_PENDING_STATE_MISMATCH'
    tasks=[task for task in snapshot.tasks if task.name=='gate']
    assert len(tasks)==1 and tasks[0].error is None, 'LG_PENDING_TASK_MISMATCH'
    interrupts=tasks[0].interrupts
    assert len(interrupts)==1 and interrupts[0].value=='factor' and interrupts[0].resumable is True, 'LG_INTERRUPT_MISSING'

g=StateGraph(State); g.add_node('gate',gate); g.add_node('effect',effect); g.add_edge(START,'gate'); g.add_edge('gate','effect'); g.add_edge('effect',END)
conf={'configurable':{'thread_id':nonce}}
with SqliteSaver.from_conn_string('/data/checkpoints.sqlite') as saver:
    app=g.compile(checkpointer=saver)
    if mode=='start':
        app.invoke({'value':6,'identity':nonce},conf)
        assert_pending(app.get_state(conf),nonce,6)
        assert not os.path.exists('/data/effects.sqlite'), 'LG_PREMATURE_EFFECT'
    elif mode=='resume':
        assert_pending(app.get_state(conf),nonce,6)
        assert not os.path.exists('/data/effects.sqlite'), 'LG_PREMATURE_EFFECT'
        out=app.invoke(Command(resume=7),conf); assert out['result']==42 and not app.get_state(conf).next and count(nonce)==1 and count(nonce,'attempts')==1
    elif mode=='retry':
        # Explicit replay of effect-producing workload, same idempotency identity.
        app.invoke({'value':6,'identity':nonce},conf); assert_pending(app.get_state(conf),nonce,6)
        assert count(nonce)==1 and count(nonce,'attempts')==1, 'LG_PREMATURE_EFFECT'
        out=app.invoke(Command(resume=7),conf); assert out['result']==42 and count(nonce)==1 and count(nonce,'attempts')==2
    elif mode=='isolate':
        second={'configurable':{'thread_id':nonce+'-other'}}
        assert not app.get_state(second).values
        app.invoke({'value':3,'identity':nonce+'-other'},second); assert_pending(app.get_state(second),nonce+'-other',3); out=app.invoke(Command(resume=5),second)
        assert out['result']==15 and app.get_state(conf).values['result']==42 and count(nonce+'-other')==1
    else: raise ValueError('mode')
print('BC01D_PASS')
