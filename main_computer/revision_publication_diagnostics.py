"""Bounded, credential-free diagnostics; never part of approval evidence."""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import uuid

_current = ContextVar('revision_publication_trace', default=None)


def request_key(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


class Trace:
    def __init__(self, state, body):
        self.key = request_key(body)
        self.id = uuid.uuid4().hex
        self.path = Path(state) / 'publication-diagnostics' / (self.key + '-' + self.id + '.json')
        self.started = time.time(); self.clock = time.monotonic()
        self.lock = threading.Lock(); self.stop = threading.Event()
        self.stack = []; self.totals = {}; self.counts = {}; self.status = 'running'; self.error_type = None

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            return {'schema':'revision-publication-diagnostics.v1','request_key':self.key,'trace_id':self.id,
                    'pid':os.getpid(),'started_at':self.started,'updated_at':time.time(),
                    'elapsed_seconds':round(now-self.clock,3),'status':self.status,'error_type':self.error_type,
                    'active_stages':[{'stage':n,'seconds':round(now-t,3)} for n,t in self.stack],
                    'stages':{n:{'calls':v[0],'seconds':round(v[1],3),'max_seconds':round(v[2],3)} for n,v in self.totals.items()},
                    'counts':dict(self.counts)}

    def save(self):
        # Diagnostics must not alter the result of publication planning.
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.snapshot(),indent=2),encoding='utf-8')
            os.replace(tmp,self.path)
        except OSError: pass

    def heartbeat(self):
        while not self.stop.wait(2): self.save()

    @contextmanager
    def stage(self,name):
        start=time.monotonic()
        with self.lock:self.stack.append((name,start))
        try:yield
        finally:
            elapsed=time.monotonic()-start
            with self.lock:
                self.stack.pop(); old=self.totals.setdefault(name,[0,0.,0.]); old[0]+=1;old[1]+=elapsed;old[2]=max(old[2],elapsed)


@contextmanager
def trace_request(state,body):
    t=Trace(state,body);token=_current.set(t)
    t.save(); thread=threading.Thread(target=t.heartbeat,daemon=True,name='revision-publication-diagnostics');thread.start()
    try:
        yield
    except BaseException as e:
        with t.lock:t.status='error';t.error_type=type(e).__name__
        raise
    else:
        with t.lock:t.status='completed'
    finally:
        t.stop.set();thread.join();t.save();_current.reset(token)


@contextmanager
def stage(name):
    t=_current.get()
    if t is None:yield
    else:
        with t.stage(name):yield


def count(name, amount=1):
    t=_current.get()
    if t is not None:
        with t.lock:t.counts[name]=t.counts.get(name,0)+amount


def traces(state,body,since):
    key=request_key(body); result=[]
    for p in (Path(state)/'publication-diagnostics').glob(key+'-*.json'):
        try:
            data=json.loads(p.read_text(encoding='utf-8'))
            if data['request_key']==key and data['started_at']>=since-1:
                result.append({'path':str(p),**data})
        except (OSError,ValueError,KeyError,TypeError):continue
    return sorted(result,key=lambda x:x['started_at'])
