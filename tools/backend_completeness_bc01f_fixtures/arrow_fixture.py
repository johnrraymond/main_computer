import sys
import pyarrow as pa
import pyarrow.flight as f
mode,nonce=sys.argv[1:]
SCHEMA=pa.schema([('id',pa.int64()),('value',pa.float64()),('label',pa.string())])
BATCHES=[pa.record_batch([pa.array([1,2],type=pa.int64()),pa.array([1.25,None],type=pa.float64()),pa.array([nonce,'b'])],schema=SCHEMA),pa.record_batch([pa.array([3],type=pa.int64()),pa.array([2.75],type=pa.float64()),pa.array(['c'])],schema=SCHEMA)]
class Server(f.FlightServerBase):
    def __init__(self): super().__init__('grpc://0.0.0.0:8815'); self.tables={}
    def do_put(self,context,descriptor,reader,writer):
        key=descriptor.path[0]
        if key!=nonce.encode(): raise pa.ArrowInvalid('unknown fixture')
        batches=[]
        for chunk in reader: batches.append(chunk.data)
        self.tables[key]=batches
    def do_get(self,context,ticket):
        if ticket.ticket not in self.tables: raise pa.ArrowInvalid('unknown fixture ticket')
        return f.GeneratorStream(SCHEMA,iter(self.tables[ticket.ticket]))
if mode=='serve': Server().serve(); sys.exit(0)
c=f.FlightClient('grpc://flight:8815'); options=f.FlightCallOptions(timeout=10)
if mode=='put':
    w,_=c.do_put(f.FlightDescriptor.for_path(nonce),SCHEMA,options)
    for b in BATCHES: w.write_batch(b)
    w.close()
elif mode=='get':
    reader=c.do_get(f.Ticket(nonce.encode()),options); assert reader.schema.equals(SCHEMA)
    batches=[chunk.data for chunk in reader]; assert len(batches)==2
    actual=pa.Table.from_batches(batches); expected=pa.Table.from_batches(BATCHES)
    assert actual.equals(expected) and actual['value'].null_count==1 and sum(x for x in actual['value'].to_pylist() if x is not None)==4.0
elif mode=='invalid':
    try: c.do_get(f.Ticket(b'nonexistent'),options).read_all()
    except pa.ArrowInvalid as e: assert 'unknown fixture ticket' in str(e)
    else: raise AssertionError('invalid ticket accepted')
else: raise ValueError('mode')
print('BC01D_PASS')
