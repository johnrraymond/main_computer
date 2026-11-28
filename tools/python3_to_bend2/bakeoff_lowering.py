"""Experimental optimizations selected on generated code, not application source.

Native receive and Base64 retain existing list interfaces. They do NOT establish
an opaque-buffer lifetime ABI, general bytes lowering, or full service parity.
"""
from pathlib import Path
import re
from .production_lowering import once
from .declaration_order import reorder_bend_declarations

ROOT=Path(__file__).parent
BASELINE_SHA='dfcd6c772f0b4e75d343f37c2e5e2a651131d4ad09a77a81ec1f6b7891c5c0b3'
EFFECTS='''def BakeClock.us() -> IO(U32):
  import "./bakeoff_effects.c"
  import "./bakeoff_effects.js"

def BakeBytes.encode(bytes: List<&2,U32>) -> IO(String):
  import "./bakeoff_effects.c"
  import "./bakeoff_effects.js"

def BakeBytes.decode(text: String) -> IO(Maybe<&2,List<&2,U32>>):
  import "./bakeoff_effects.c"
  import "./bakeoff_effects.js"

def BakeBytes.mask(bytes: List<&2,U32>,a: U32,b: U32,c: U32,d: U32) -> IO(List<&2,U32>):
  import "./bakeoff_effects.c"
  import "./bakeoff_effects.js"

def BakeBytes.read_masked(s: Socket,n: U32,ms: U32) -> IO(Socket & Maybe<&2,List<&2,U32>>):
  import "./bakeoff_effects.c"
  import "./bakeoff_effects.js"
'''

def selected_effect_source(code, template):
    """Prune absent foreign definitions before Bend resolves CID(Name).

    The compiler resolves CID references before the C preprocessor runs.
    Its #ifdef convention works for declared but unused names, not names
    absent from the Bend program. Keep complete shared implementation groups.
    """
    declared=set(re.findall(r'(?m)^def (Bake(?:Clock|Bytes|Wake)\.[\w]+)\([^\n]*\n  import "\./bakeoff_effects\.c"',code))
    groups=list(re.finditer(r'(?ms)^#ifdef CID\((Bake[\w.]+)\)\n(.*?)^#endif[ \t]*(?:\n|$)',template))
    if not groups:raise ValueError('native effect group census missing')
    covered=set()
    out=[];cursor=0
    for group in groups:
        out.append(template[cursor:group.start()]);cursor=group.end()
        names=set(re.findall(r'CID\((Bake[\w.]+)\)',group.group()))
        covered.update(names)
        present=names & declared
        if present and present!=names:raise ValueError('partial shared native effect group: '+str(sorted(names)))
        if present:out.append(group.group())
    out.append(template[cursor:])
    result=''.join(out)
    if declared-covered or set(re.findall(r'CID\((Bake[\w.]+)\)',result))!=declared:
        raise ValueError('native effect declaration/registration mismatch')
    return result


def effect_files(context,code):
    # Inline header because the compiler splices native sources into its own C.
    c=(ROOT/'bakeoff_effects.c').read_text(encoding='utf-8')
    h=(ROOT/'bakeoff_primitives.h').read_text(encoding='utf-8')
    (context/'bakeoff_effects.c').write_text(once(selected_effect_source(code,c),'/* BAKEOFF_PRIMITIVES */',h),encoding='utf-8')
    (context/'bakeoff_effects.js').write_text('// Native-only experiment. No JS effect registrations.\n',encoding='utf-8')


def block(code,name):
    pattern=r'(?m)^(?:@unsafe )?def '+re.escape(name)+r'\('
    matches=list(re.finditer(pattern,code))
    if len(matches)!=1: raise ValueError('ambiguous declaration '+name)
    start=matches[0].start(); end=re.search(r'(?m)^(?:@unsafe )?def |^type ',code[matches[0].end():])
    end=matches[0].end()+end.start() if end else len(code)
    return code[start:end]


def replace_block(code,name,body):
    return once(code,block(code,name),body.rstrip()+'\n\n')


def adaptive(code):
    # Active/idle policy, NOT exponential backoff: one immediate read after
    # a successful write, then normal queue check and 1 ms bounded idle poll.
    # The client still checks its authentication deadline before that read.
    old=block(code,'RelayIO.poll')
    fast=once(old,'def RelayIO.poll(s: Socket)','def BakePoll.fast(s: Socket)')
    fast=once(fast,'TCP.try_recv_bytes(s,1,10)','TCP.try_recv_bytes(s,1,0)')
    code=once(code,'TCP.try_recv_bytes(s,1,10)','TCP.try_recv_bytes(s,1,1)')
    for name in ('RelayClient.poll','RelayClient.deadline','RelayTunnel.poll'):
        s=block(code,name)
        for before,after in (('RelayClient.poll','BakePoll.client'),('RelayClient.deadline','BakePoll.deadline'),('RelayTunnel.poll','BakePoll.tunnel'),('RelayIO.poll','BakePoll.fast')):
            s=s.replace(before+'(',after+'(')
        fast+='\n'+s
    for name,before,after in (('RelayClient.sent_ok','RelayClient.poll(','BakePoll.client('),('RelayTunnel.sent_ok','RelayTunnel.poll(','BakePoll.tunnel(')):
        s=block(code,name);code=once(code,s,once(s,before,after))
    return reorder_bend_declarations(code+'\n'+fast)


def native_receive(code):
    new='''def LabWire.payload_start(s: Socket, +deadline: Nat, op: U32, n: Nat) -> IO(Socket & Maybe<&2, LabPacket>):
  do IO<Socket & Maybe<&2, LabPacket>>:
    +now : Nat <- IO.now()
    BakeRead.start(Nat.is_lt(now,deadline),s,op,n,Nat.sub(deadline,now))

def BakeRead.start(ok: Bool,s: Socket,op: U32,n: Nat,remaining: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  match ok:
    case False{}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))
    case True{}:
      do IO<Socket & Maybe<&2,LabPacket>>:
        pair : Socket & Maybe<&2,List<&2,U32>> <- BakeBytes.read_masked(s,U32.from_nat(n),U32.from_nat(remaining))
        return BakeRead.packet(pair,op)

def BakeRead.packet(pair: Socket & Maybe<&2,List<&2,U32>>,op: U32) -> Socket & Maybe<&2,LabPacket>:
  (s,bytes) = pair
  (s,BakeRead.value(bytes,op))

def BakeRead.value(bytes: Maybe<&2,List<&2,U32>>,op: U32) -> Maybe<&2,LabPacket>:
  match bytes:
    case Some{payload}:
      Some{LabPacket{op,payload}}
    case None{}:
      None{}
'''
    return replace_block(code,'LabWire.payload_start',new)


def native_base64(code):
    # Source-derived frame template remains exact. Only b64 representation is
    # changed. Noncanonical/invalid input goes through the previous decoder.
    old=block(code,'RelayFrame.data')
    new=once(old,'bytes: List<&2,U32>','encoded: String')
    new=once(new,'LabB64.encode(bytes)','encoded')
    code=once(code,old,new)
    code=once(code,'sent : Bool <- RelayState.offer(outbox,RelayFrame.data(id,bytes))',
              'encoded : String <- BakeBytes.encode(bytes)\n        sent : Bool <- RelayState.offer(outbox,RelayFrame.data(id,encoded))')
    code=once(code,'case VStr{text}:\n      RelayTunnel.decoded_data(LabB64.decode(text),inbox,stop)',
              'case VStr{+text}:\n      do IO<Bool>:\n        fast : Maybe<&2,List<&2,U32>> <- BakeBytes.decode(text)\n        BakeDecode.dispatch(fast,text,inbox,stop)')
    return code+'''
def BakeDecode.dispatch(fast: Maybe<&2,List<&2,U32>>,text: String,inbox: Chan(RelayMessage),stop: Chan(RelayMessage)) -> IO(Bool):
  match fast:
    case Some{+bytes}:
      RelayTunnel.decoded_data(Done{bytes},inbox,stop)
    case None{}:
      RelayTunnel.decoded_data(LabB64.decode(text),inbox,stop)
'''


def lower_variant(code,policy,receive=False,base64=False):
    if policy=='adaptive': code=adaptive(code)
    elif policy=='event_ready': code=event_ready(code)
    elif policy in ('poll_10','poll_1','poll_0'):
        code=once(code,'TCP.try_recv_bytes(s,1,10)',f'TCP.try_recv_bytes(s,1,{policy[5:]})')
    else: raise ValueError('unsupported policy')
    if receive:code=native_receive(code)
    if base64:code=native_base64(code)
    if receive or base64:code=reorder_bend_declarations(code+'\n'+EFFECTS)
    return code

WAKE_EFFECTS='''def BakeWake.wait_one(s: Socket,c: Chan(String),ms: U32) -> IO(Socket & U32):
  import "./bakeoff_effects.c"
  import "./bakeoff_effects.js"

def BakeWake.wait_two(s: Socket,inbox: Chan(RelayMessage),stop: Chan(RelayMessage),ms: U32) -> IO(Socket & U32):
  import "./bakeoff_effects.c"
  import "./bakeoff_effects.js"

def BakeWake.notify(-A: Type,c: Chan(A)) -> IO(Unit):
  import "./bakeoff_effects.c"
  import "./bakeoff_effects.js"

def BakeWake.send(-A: Type,+c: Chan(A),value: A) -> IO(Poll<&1,&1,Result<&1,&1,A,Unit>,A>):
  do IO<Poll<&1,&1,Result<&1,&1,A,Unit>,A>>:
    result : Poll<&1,&1,Result<&1,&1,A,Unit>,A> <- Chan.try_send(A,c,value,0)
    BakeWake.notify(A,c)
    return result

def BakeWake.close(-A: Type,+c: Chan(A)) -> IO(Unit):
  do IO<Unit>:
    Chan.close(A,c)
    BakeWake.notify(A,c)

def BakeWake.read(pair: Socket & U32) -> IO(Socket & RelayRead):
  (s,status) = pair
  BakeWake.status(status,s)

def BakeWake.status(status: U32,s: Socket) -> IO(Socket & RelayRead):
  match status:
    case 1:
      RelayIO.poll(s)
    case 3:
      IO.pure(Socket & RelayRead,(s,RelayEnd{}))
    case _:
      IO.pure(Socket & RelayRead,(s,RelayIdle{}))

def BakeWake.timeout(authenticated: Bool,remaining: Nat) -> U32:
  match authenticated:
    case True{}:
      0
    case False{}:
      U32.from_nat(remaining)
'''


def event_ready(code):
    # Replace every mutation of the three data/stop channels. Channel-state
    # cells (registry/slots) are not watched and retain their normal ABI.
    for expr in ('Chan.try_send(String,outbox,text,0)','Chan.try_send(RelayMessage,inbox,msg,0)','Chan.try_send(RelayMessage,stop,msg,0)'):
        code=once(code,expr,expr.replace('Chan.try_send','BakeWake.send').removesuffix(',0)')+')')
    for expr,count in [('Chan.close(String,outbox)',2),('Chan.close(RelayMessage,inbox)',2),('Chan.close(RelayMessage,stop)',1)]:
        if code.count(expr)!=count:raise ValueError('watched channel close census changed')
        code=code.replace(expr,expr.replace('Chan.close','BakeWake.close'))
    if re.search(r'Chan\.(?:try_send|send|close)\((?:String|RelayMessage),',code):raise ValueError('unnotified channel mutation')
    code=once(code,'TCP.try_recv_bytes(s,1,10)','TCP.try_recv_bytes(s,1,0)')
    code=replace_block(code,'RelayTunnel.poll','''@unsafe def RelayTunnel.poll(s: Socket,+outbox: Chan(String),registry: Chan(List<&2,RelayStream>)) -> IO(Unit):
  do IO<Unit>:
    ready : Socket & U32 <- BakeWake.wait_one(s,outbox,0)
    pair : Socket & RelayRead <- BakeWake.read(ready)
    RelayTunnel.read_pair(pair,outbox,registry)''')
    code=replace_block(code,'RelayClient.poll','''@unsafe def RelayClient.poll(s: Socket,id: String,outbox: Chan(String),inbox: Chan(RelayMessage),stop: Chan(RelayMessage),+deadline: Nat,+authenticated: Bool) -> IO(Unit):
  do IO<Unit>:
    +now : Nat <- IO.now()
    RelayClient.deadline(Bool.or(authenticated,Nat.is_lt(now,deadline)),s,id,outbox,inbox,stop,deadline,authenticated,Nat.sub(deadline,now))''')
    code=replace_block(code,'RelayClient.deadline','''@unsafe def RelayClient.deadline(ok: Bool,s: Socket,id: String,outbox: Chan(String),+inbox: Chan(RelayMessage),+stop: Chan(RelayMessage),deadline: Nat,+authenticated: Bool,remaining: Nat) -> IO(Unit):
  match ok:
    case False{}:
      LabWire.close(s,1008,"AUTH_TIMEOUT")
    case True{}:
      do IO<Unit>:
        ready : Socket & U32 <- BakeWake.wait_two(s,inbox,stop,BakeWake.timeout(authenticated,remaining))
        pair : Socket & RelayRead <- BakeWake.read(ready)
        RelayClient.read_pair(pair,id,outbox,inbox,stop,deadline,authenticated)''')
    return reorder_bend_declarations(code+'\n'+WAKE_EFFECTS)
