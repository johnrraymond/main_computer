"""Primitive-level native Bend benchmarks. Full output compared in Python.

Measure conversion-inclusive paths; do not equate a kernel-only C prototype
with an integrated runtime representation. No result is a release decision.
"""
import base64
import json
import re
from .bakeoff_lowering import EFFECTS, replace_block
from .declaration_order import reorder_bend_declarations

SIZES=(64,1024,65536,1048576)
VARIANTS=('list_mask','chunk4_mask','packed_words','packed_array','native_mask',
          'bend_b64_encode','native_b64_encode','bend_b64_decode','native_b64_decode',
          'bend_json_decode','bend_json_encode')
KEY=(17,42,193,255)

# Powers of two are used for array capacity. All four-byte representations
# include both packing and unpacking in the measured interval.
HELPERS='''@unsafe def BakeData.make(+n: U32,+i: U32) -> List<&2,U32>:
  match n:
    case 0:
      []
    case _:
      U32.mod(U32.add(U32.mul(i,73),19),256) <> BakeData.make(U32.sub(n,1),U32.add(i,1))

type BakeChunk is Data:
  Bake4{a: U32,b: U32,c: U32,d: U32}

@unsafe def BakeChunk.pack(bytes: List<&2,U32>) -> List<&2,BakeChunk>:
  match bytes:
    case Con{a,Con{b,Con{c,Con{d,rest}}}}:
      Bake4{a,b,c,d} <> BakeChunk.pack(rest)
    case _:
      []

@unsafe def BakeChunk.mask(chunks: List<&2,BakeChunk>) -> List<&2,U32>:
  match chunks:
    case Con{Bake4{a,b,c,d},rest}:
      U32.xor(a,17) <> U32.xor(b,42) <> U32.xor(c,193) <> U32.xor(d,255) <> BakeChunk.mask(rest)
    case Nil{}:
      []

def BakeWord.word(a: U32,b: U32,c: U32,d: U32) -> U32:
  U32.add(a,U32.add(U32.mul(b,256),U32.add(U32.mul(c,65536),U32.mul(d,16777216))))

@unsafe def BakeWord.pack(bytes: List<&2,U32>) -> List<&2,U32>:
  match bytes:
    case Con{a,Con{b,Con{c,Con{d,rest}}}}:
      BakeWord.word(a,b,c,d) <> BakeWord.pack(rest)
    case _:
      []

@unsafe def BakeWord.unpack(words: List<&2,U32>) -> List<&2,U32>:
  match words:
    case Nil{}:
      []
    case Con{word,rest}:
      BakeWord.emit(U32.xor(word,BakeWord.word(17,42,193,255)),rest)

@unsafe def BakeWord.emit(+word: U32,rest: List<&2,U32>) -> List<&2,U32>:
  U32.mod(word,256) <> U32.mod(U32.div(word,256),256) <> U32.mod(U32.div(word,65536),256) <> U32.div(word,16777216) <> BakeWord.unpack(rest)

@unsafe def BakeArray.pack(words: List<&2,U32>,a: Array<U32>,+i: U32) -> Array<U32>:
  match words:
    case Nil{}:
      a
    case Con{word,rest}:
      BakeArray.pack(rest,Array.set(U32,a,i,word),U32.add(i,1))

@unsafe def BakeArray.read(a: Array<U32>,+i: U32,+n: U32) -> List<&2,U32>:
  match n:
    case 0:
      []
    case _:
      BakeArray.next(Array.get(U32,a,i),U32.add(i,1),U32.sub(n,1))

@unsafe def BakeArray.next(pair: Array<U32> & U32,i: U32,n: U32) -> List<&2,U32>:
  (a,w) = pair
  w <> BakeArray.read(a,i,n)

def BakeData.decoded(value: Result<&1,&1,Pair(U32,String),List<&2,U32>>) -> List<&2,U32>:
  match value:
    case Done{bytes}:
      bytes
    case Fail{error}:
      []

def BakeData.maybe(value: Maybe<&2,List<&2,U32>>) -> List<&2,U32>:
  match value:
    case Some{bytes}:
      bytes
    case None{}:
      []

def BakeData.field(pair: PyHeap & PyValue) -> String:
  (h,v) = pair
  BakeData.text(PyHeap.dict_get(h,v,VStr{"data"},VNone{}))

def BakeData.text(v: PyValue) -> String:
  match v:
    case VStr{text}:
      text
    case _:
      "ERROR"
'''


def payload(n):
    return bytes((i*73+19)%256 for i in range(n))


def expected(variant,n):
    data=payload(n)
    b64=base64.b64encode(data).decode('ascii')
    if variant.endswith('_mask') or variant in ('packed_words','packed_array'):
        return base64.b64encode(bytes(v^KEY[i%4] for i,v in enumerate(data))).decode('ascii')
    if variant=='bend_json_encode':
        return json.dumps({'data':b64,'id':'bench','op':'data'},sort_keys=True,separators=(',',':'))
    return b64


def micro_program(baseline,variant):
    if variant not in VARIANTS:raise ValueError(variant)
    # Generate one executable per variant to isolate build incompatibilities.
    # Read sizes at runtime via separate helper invocations with constant args.
    input_type='List<&2,U32>'
    input_name='bytes'
    input_expr='BakeData.make(n,0)'
    input_timer='BakeClock.end_list'
    if variant.endswith('_decode'):
        input_type='String';input_name='encoded';input_timer='BakeClock.end_text'
        input_expr='LabB64.encode(BakeData.make(n,0))'
    if variant=='bend_json_decode':
        input_name='raw'
        input_expr='RelayFrame.data("bench",BakeData.make(n,0))'
    # The result is used after the second clock effect; construction and
    # verification/output are outside the timed interval. Native output for
    # list results is serialized with the same existing encoder after timing.
    ops={
      'list_mask':('List<&2,U32>','=', 'LabWire.unmask(bytes,17,42,193,255)'),
      'chunk4_mask':('List<&2,U32>','=', 'BakeChunk.mask(BakeChunk.pack(bytes))'),
      'packed_words':('List<&2,U32>','=', 'BakeWord.unpack(BakeWord.pack(bytes))'),
      'packed_array':('List<&2,U32>','=', 'BakeWord.unpack(BakeArray.read(BakeArray.pack(BakeWord.pack(bytes),Array.new(U32,depth,0),0),0,U32.div(n,4)))'),
      'native_mask':('List<&2,U32>','<-', 'BakeBytes.mask(bytes,17,42,193,255)'),
      'bend_b64_encode':('String','=', 'LabB64.encode(bytes)'),
      'native_b64_encode':('String','<-', 'BakeBytes.encode(bytes)'),
      'bend_b64_decode':('List<&2,U32>','=', 'BakeData.decoded(LabB64.decode(encoded))'),
      'native_b64_decode':('Maybe<&2,List<&2,U32>>','<-', 'BakeBytes.decode(encoded)'),
      'bend_json_decode':('String','=', 'BakeData.field(PyJSON.decode(PyHeap.empty(),VStr{raw}))'),
      'bend_json_encode':('String','=', 'RelayFrame.data("bench",bytes)')}
    typ,op,expr=ops[variant]
    # n is reused in the array case only, but a reusable U32 is safe in all cases.
    if variant=='native_b64_decode': output='LabB64.encode(BakeData.maybe(result))'
    elif typ=='String':output='result'
    else:output='LabB64.encode(result)'
    # A typed let can otherwise be inlined past the clock. Clock.end_list /
    # end_text receives the actual result, forcing evaluation at the boundary.
    timer='BakeClock.end_text(result)' if typ=='String' else 'BakeClock.end_maybe(result)' if variant=='native_b64_decode' else 'BakeClock.end_list(result)'
    # Avoid extra shared values inside the native timer by returning it intact.
    entry=f'''def BakeMicro.run(+n: U32,depth: Nat) -> IO(Unit):
  do IO<Unit>:
    prepared : {input_type} & U32 <- {input_timer}({input_expr})
    BakeMicro.measure(prepared,n,depth)

def BakeMicro.measure(prepared: {input_type} & U32,+n: U32,depth: Nat) -> IO(Unit):
  ({input_name},start) = prepared
  do IO<Unit>:
    result : {typ} {op} {expr}
    timed : {typ} & U32 <- {timer}
    BakeMicro.emit(timed,start,n)

def BakeMicro.emit(timed: {typ} & U32,start: U32,n: U32) -> IO(Unit):
  (result,end) = timed
  do IO<Unit>:
    IO.print(U32.show(n) ++ ":" ++ U32.show(U32.sub(end,start)))
    IO.print({output})

def main() -> IO(Unit):
  do IO<Unit>:
'''+''.join(f'    BakeMicro.run({n},{(n//4).bit_length()-1}n)\n' for n in SIZES)
    end_effects=''
    for name,ty in [('end_list','List<&2,U32>'),('end_text','String'),('end_maybe','Maybe<&2,List<&2,U32>>')]:
        end_effects+=f'\ndef BakeClock.{name}(value: {ty}) -> IO({ty} & U32):\n  import "./bakeoff_effects.c"\n  import "./bakeoff_effects.js"\n'
    groups=['BakeData.make']
    if variant=='chunk4_mask':groups+=['BakeChunk','BakeChunk.pack','BakeChunk.mask']
    if variant in ('packed_words','packed_array'):groups+=['BakeWord.word','BakeWord.pack','BakeWord.unpack','BakeWord.emit']
    if variant=='packed_array':groups+=['BakeArray.pack','BakeArray.read','BakeArray.next']
    if variant=='bend_b64_decode':groups+=['BakeData.decoded']
    if variant=='native_b64_decode':groups+=['BakeData.maybe']
    if variant=='bend_json_decode':groups+=['BakeData.field','BakeData.text']
    heads=list(re.finditer(r'(?m)^(?:@unsafe )?def ([\w.]+)\(|^type (\w+) is Data:',HELPERS))
    helpers='\n'.join(HELPERS[h.start():heads[i+1].start() if i+1<len(heads) else len(HELPERS)] for i,h in enumerate(heads) if (h[1] or h[2]) in groups)
    return reorder_bend_declarations(replace_block(baseline,'main',helpers+'\n'+EFFECTS+end_effects+'\n'+entry))


def verify_micro(variant,stdout):
    lines=stdout.splitlines()
    if len(lines)!=2*len(SIZES):raise ValueError('wrong primitive output count')
    results=[]
    for i,n in enumerate(SIZES):
        size,us=map(int,lines[2*i].split(':'))
        if size!=n or us<0 or lines[2*i+1]!=expected(variant,n):raise ValueError(f'primitive result mismatch {variant} size={n}')
        results.append({'bytes':n,'elapsed_usec':us,'verified':True})
    return results
