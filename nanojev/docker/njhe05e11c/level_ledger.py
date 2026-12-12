"""Record public DSL metadata, not values or ciphertext bytes. No mutation of lowering."""
from collections import Counter
from numbers import Real

OPS=('ready','refresh','mul','scale','shift','add','pmul_raw','mod','lift','unlift','raw_rotate','stride_sum','lane_scale','estrin','fast_normalize','scaled_stride_sum')

def metadata(x):
    level=getattr(x,'level',None)
    if level is None: return None
    l=level() if callable(level) else level
    scale=getattr(x,'scale',None); s=scale() if callable(scale) else scale
    return dict(level=int(l),scale=None if s is None else int(s))

class Ledger:
    pass

def traced(op):
    def call(self,*args,**kwargs):
        entries=self.r.setdefault('level_ledger',[])
        before=int(self.bootstrap_calls); ins=[metadata(x) for x in args]; ins=[x for x in ins if x is not None]
        stack=getattr(self,'_ledger_stack',None)
        if stack is None: self._ledger_stack=stack=[]
        row=dict(seq=len(entries),parent_seq=stack[-1] if stack else None,node=self.active,op=op,inputs=ins,boot_before=before)
        if op=='ready': row['requested_level']=int(args[1] if len(args)>1 else kwargs.get('need',-1))
        if op=='mod' and len(args)>1: row['requested_level']=int(args[1])
        if op in ('scale','shift','pmul_raw') and len(args)>1 and isinstance(args[1],Real): row['public_scalar']=float(args[1])
        if op=='pmul_raw':
            numeric=args[2] if len(args)>2 else kwargs.get('numeric_scale')
            if isinstance(numeric,Real): row['public_numeric_scale']=float(numeric)
        entries.append(row); stack.append(row['seq'])
        try:
            result=getattr(super(Ledger,self),op)(*args,**kwargs)
            row.update(output=metadata(result),bootstrap_delta=int(self.bootstrap_calls)-before)
            return result
        except Exception as exc:
            row['error']=type(exc).__name__; raise
        finally: stack.pop()
    return call
for op in OPS: setattr(Ledger,op,traced(op))

def reconcile(row):
    """Refresh delta is exclusive to refresh calls; parent ready/mul deltas are inclusive."""
    ledger=row.get('level_ledger',[]); nodes=row.get('nodes',[])
    if not ledger or any(x.get('seq')!=i or 'error' in x or 'bootstrap_delta' not in x for i,x in enumerate(ledger)): raise ValueError('INCOMPLETE_LEDGER')
    by={}
    for n in nodes:
        name=n['node']; entries=[x for x in ledger if x['node']==name]; refs=[x for x in entries if x['op']=='refresh']; boots=sum(x['bootstrap_delta'] for x in refs)
        if not entries or any(x['bootstrap_delta'] not in (0,1) for x in refs) or boots!=n['bootstrap_calls']: raise ValueError('REFRESH_LEDGER_MISMATCH:'+name)
        causes=[]
        for x in refs:
            parent=x.get('parent_seq'); p=ledger[parent] if isinstance(parent,int) and 0<=parent<x['seq'] else {}
            causes.append(dict(actual=bool(x['bootstrap_delta']),input=x['inputs'][0],output=x['output'],parent_operation=p.get('op'),requested_level=p.get('requested_level')))
        by[name]=dict(refresh_causes=causes,operations=dict(Counter(x['op'] for x in entries)),actual_bootstraps=boots,cached_refreshes=sum(x['bootstrap_delta']==0 for x in refs),refresh_input_levels=[x['inputs'][0]['level'] for x in refs if x['bootstrap_delta']],output_levels=n['output_levels'])
    if set(x['node'] for x in ledger)!=set(by) or sum(x['actual_bootstraps'] for x in by.values())!=row['bootstrap_calls']: raise ValueError('BOOTSTRAP_LEDGER_TOTAL')
    return by
