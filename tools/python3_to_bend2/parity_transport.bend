# Replacement candidate only. Existing baseline remains hash pinned.
def ParityNative.port() -> IO(U32):
  import "./parity_effects.c"
  import "./parity_effects.js"

def ParityNative.lab_id(path: String) -> IO(String):
  import "./parity_effects.c"
  import "./parity_effects.js"

def ParityNative.reserve(id: String,admin: U32) -> IO(U32):
  import "./parity_effects.c"
  import "./parity_effects.js"

def ParityNative.auth(id: String) -> IO(Unit):
  import "./parity_effects.c"
  import "./parity_effects.js"

def ParityNative.release(id: String) -> IO(Unit):
  import "./parity_effects.c"
  import "./parity_effects.js"

def ParityAdmission.flag(admin: Bool) -> U32:
  match admin:
    case True{}:
      1
    case False{}:
      0

def ParityAdmission.reserve(items: List<&2,RelayStream>,+id: String,+admin: Bool,s: Socket,outbox: Chan(String),registry: Chan(List<&2,RelayStream>)) -> IO(Unit):
  do IO<Unit>:
    reserved : U32 <- ParityNative.reserve(id,ParityAdmission.flag(admin))
    ParityAdmission.capacity(U32.is_eq(reserved,1),items,id,admin,s,outbox,registry)

# A registry for each tunnel; the primary state cell remains independent.
type ParityLab is Data:
  ParityLab{id: String,session: RelaySession}

type ParityState is Data:
  ParityState{primary: Chan(Maybe<&2,RelaySession>),labs: Chan(List<&2,ParityLab>)}

@unsafe def ParityLabs.find(items: List<&2,ParityLab>,+id: String) -> Maybe<&2,RelaySession>:
  match items:
    case Nil{}:
      None{}
    case Con{ParityLab{lid,session},rest}:
      ParityLabs.hit(String.eq(lid,id),session,rest,id)

@unsafe def ParityLabs.hit(ok: Bool,session: RelaySession,rest: List<&2,ParityLab>,id: String) -> Maybe<&2,RelaySession>:
  match ok:
    case True{}:
      Some{session}
    case False{}:
      ParityLabs.find(rest,id)

@unsafe def ParityLabs.remove(items: List<&2,ParityLab>,+id: String) -> List<&2,ParityLab>:
  match items:
    case Nil{}:
      []
    case Con{ParityLab{+lid,session},rest}:
      ParityLabs.remove_hit(String.eq(lid,id),ParityLab{lid,session},rest,id)

@unsafe def ParityLabs.remove_hit(ok: Bool,row: ParityLab,rest: List<&2,ParityLab>,id: String) -> List<&2,ParityLab>:
  match ok:
    case True{}:
      rest
    case False{}:
      row <> ParityLabs.remove(rest,id)

def ParityLabs.absent(value: Maybe<&2,RelaySession>) -> Bool:
  match value:
    case None{}:
      True{}
    case Some{session}:
      False{}

def ParityLabs.route(+path: String,s: Socket,key: String,state: ParityState) -> IO(Unit):
  do IO<Unit>:
    +id : String <- ParityNative.lab_id(path)
    ParityLabs.route_id(String.eq(id,""),id,path,s,key,state)

def ParityLabs.route_id(empty: Bool,id: String,path: String,s: Socket,key: String,state: ParityState) -> IO(Unit):
  match empty:
    case True{}:
      ParityLabs.primary(state,s,path,key)
    case False{}:
      ParityLabs.route_kind(String.starts_with(path,"/v1/seh/lab/slh/id/"),id,s,key,state)

def ParityLabs.primary(state: ParityState,s: Socket,+path: String,key: String) -> IO(Unit):
  match state:
    case ParityState{primary,labs}:
      LabBound.ws_primary(String.eq(path,"/v1/seh/slh"),s,path,key,primary)

def ParityLabs.route_kind(tunnel: Bool,id: String,s: Socket,key: String,state: ParityState) -> IO(Unit):
  match state:
    case ParityState{primary,labs}:
      ParityLabs.route_lab(tunnel,id,s,key,labs)

def ParityLabs.route_lab(tunnel: Bool,id: String,s: Socket,key: String,+labs: Chan(List<&2,ParityLab>)) -> IO(Unit):
  match tunnel:
    case True{}:
      ParityLabAuth.authenticate(s,key,labs,id)
    case False{}:
      do IO<Unit>:
        rows : Maybe<&1,List<&2,ParityLab>> <- Chan.recv(List<&2,ParityLab>,labs)
        ParityLabs.client(rows,id,s,labs)

def ParityLabs.client(rows: Maybe<&1,List<&2,ParityLab>>,id: String,s: Socket,labs: Chan(List<&2,ParityLab>)) -> IO(Unit):
  match rows:
    case None{}:
      LabWire.close(s,1013,"SLH_UNAVAILABLE_OR_BUSY")
    case Some{+items}:
      do IO<Unit>:
        sent : Result<&1,&1,List<&2,ParityLab>,Unit> <- Chan.send(List<&2,ParityLab>,labs,items)
        RelayClient.session(ParityLabs.find(items,id),False{},s)

def ParityLabs.admit(s: Socket,+labs: Chan(List<&2,ParityLab>),id: String) -> IO(Unit):
  do IO<Unit>:
    rows : Maybe<&1,List<&2,ParityLab>> <- Chan.recv(List<&2,ParityLab>,labs)
    ParityLabs.admit_rows(rows,s,labs,id)

def ParityLabs.admit_rows(rows: Maybe<&1,List<&2,ParityLab>>,s: Socket,labs: Chan(List<&2,ParityLab>),+id: String) -> IO(Unit):
  match rows:
    case None{}:
      LabWire.close(s,1008,"LAB_TUNNEL_UNAVAILABLE")
    case Some{+items}:
      ParityLabs.admit_capacity(Bool.and(ParityLabs.absent(ParityLabs.find(items,id)),Nat.is_lt(List.length(&2,ParityLab,items),PARITY_LABS)),items,s,labs,id)

def ParityLabs.admit_capacity(ok: Bool,items: List<&2,ParityLab>,s: Socket,+labs: Chan(List<&2,ParityLab>),+id: String) -> IO(Unit):
  match ok:
    case False{}:
      do IO<Unit>:
        sent : Result<&1,&1,List<&2,ParityLab>,Unit> <- Chan.send(List<&2,ParityLab>,labs,items)
        LabWire.close(s,1008,"LAB_TUNNEL_UNAVAILABLE")
    case True{}:
      do IO<Unit>:
        +outbox : Chan(String) <- Chan.new(String,64)
        +registry : Chan(List<&2,RelayStream>) <- Chan.new(List<&2,RelayStream>,1)
        seeded : Result<&1,&1,List<&2,RelayStream>,Unit> <- Chan.send(List<&2,RelayStream>,registry,[])
        sent : Result<&1,&1,List<&2,ParityLab>,Unit> <- Chan.send(List<&2,ParityLab>,labs,ParityLab{id,RelaySession{outbox,registry}} <> items)
        pair : Socket & Bool <- LabWire.send(s,LabWire.encode(129,LabNet.bytes(LabBound.accepted())))
        RelayTunnel.sent(pair,outbox,registry)
        ParityLabs.finish(labs,id,outbox,registry)

def ParityLabs.finish(+labs: Chan(List<&2,ParityLab>),id: String,outbox: Chan(String),+registry: Chan(List<&2,RelayStream>)) -> IO(Unit):
  do IO<Unit>:
    old : Maybe<&1,List<&2,ParityLab>> <- Chan.recv(List<&2,ParityLab>,labs)
    ParityLabs.retire_lab(old,labs,id)
    BakeWake.close(String,outbox)
    rows : Maybe<&1,List<&2,RelayStream>> <- Chan.recv(List<&2,RelayStream>,registry)
    Chan.close(List<&2,RelayStream>,registry)
    RelayState.retire(rows)

def ParityLabs.retire_lab(old: Maybe<&1,List<&2,ParityLab>>,labs: Chan(List<&2,ParityLab>),id: String) -> IO(Unit):
  match old:
    case None{}:
      IO.pure(Unit,Unit{})
    case Some{items}:
      do IO<Unit>:
        sent : Result<&1,&1,List<&2,ParityLab>,Unit> <- Chan.send(List<&2,ParityLab>,labs,ParityLabs.remove(items,id))
        return Unit{}

# Shared bounded message reassembly. Control frames never become application data.
def ParityWire.data_opcode(+op: U32) -> Bool:
  Bool.or(Bool.or(U32.is_eq(op,129),U32.is_eq(op,130)),Bool.or(Bool.or(U32.is_eq(op,0),U32.is_eq(op,128)),Bool.or(U32.is_eq(op,1),U32.is_eq(op,2))))

def ParityWire.start(pair: Socket & Maybe<&2,LabPacket>,deadline: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  (s,p) = pair
  ParityWire.start_packet(p,s,deadline)

def ParityWire.start_packet(p: Maybe<&2,LabPacket>,s: Socket,deadline: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  match p:
    case Some{LabPacket{1,bytes}}:
      ParityWire.more(s,129,bytes,deadline,4096n)
    case Some{LabPacket{2,bytes}}:
      ParityWire.more(s,130,bytes,deadline,4096n)
    case Some{LabPacket{0,bytes}}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))
    case Some{LabPacket{128,bytes}}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))
    case Some{LabPacket{op,bytes}}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,Some{LabPacket{op,bytes}}))
    case None{}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))

@unsafe def ParityWire.more(s: Socket,op: U32,acc: List<&2,U32>,+deadline: Nat,fuel: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  match fuel:
    case 0n:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))
    case 1n+rest:
      do IO<Socket & Maybe<&2,LabPacket>>:
        pair : Socket & Maybe<&2,LabPacket> <- ParityWire.raw(s,deadline)
        ParityWire.part(pair,op,acc,deadline,rest)

@unsafe def ParityWire.part(pair: Socket & Maybe<&2,LabPacket>,op: U32,acc: List<&2,U32>,deadline: Nat,fuel: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  (s,p) = pair
  ParityWire.part_packet(p,s,op,acc,deadline,fuel)

@unsafe def ParityWire.part_packet(p: Maybe<&2,LabPacket>,s: Socket,op: U32,acc: List<&2,U32>,deadline: Nat,fuel: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  match p:
    case Some{LabPacket{0,bytes}}:
      ParityWire.append(False{},s,op,acc,bytes,deadline,fuel)
    case Some{LabPacket{128,bytes}}:
      ParityWire.append(True{},s,op,acc,bytes,deadline,fuel)
    case Some{LabPacket{137,bytes}}:
      do IO<Socket & Maybe<&2,LabPacket>>:
        pair : Socket & Bool <- LabWire.send(s,LabWire.encode(138,bytes))
        ParityWire.pong(pair,op,acc,deadline,fuel)
    case Some{LabPacket{138,bytes}}:
      ParityWire.more(s,op,acc,deadline,fuel)
    case Some{LabPacket{136,bytes}}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,Some{LabPacket{136,bytes}}))
    case _:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))

@unsafe def ParityWire.pong(pair: Socket & Bool,op: U32,acc: List<&2,U32>,deadline: Nat,fuel: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  (s,ok) = pair
  ParityWire.pong_ok(ok,s,op,acc,deadline,fuel)

@unsafe def ParityWire.pong_ok(ok: Bool,s: Socket,op: U32,acc: List<&2,U32>,deadline: Nat,fuel: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  match ok:
    case True{}:
      ParityWire.more(s,op,acc,deadline,fuel)
    case False{}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))

@unsafe def ParityWire.append(finished: Bool,s: Socket,op: U32,+acc: List<&2,U32>,+bytes: List<&2,U32>,deadline: Nat,fuel: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  ParityWire.append_ok(Nat.is_le(Nat.add(List.length(&2,U32,acc),List.length(&2,U32,bytes)),PARITY_WIRE),finished,s,op,acc,bytes,deadline,fuel)

@unsafe def ParityWire.append_ok(ok: Bool,finished: Bool,s: Socket,op: U32,acc: List<&2,U32>,bytes: List<&2,U32>,deadline: Nat,fuel: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  match ok:
    case False{}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))
    case True{}:
      ParityWire.finish(finished,s,op,List.append(&2,U32,acc,bytes),deadline,fuel)

@unsafe def ParityWire.finish(finished: Bool,s: Socket,op: U32,bytes: List<&2,U32>,deadline: Nat,fuel: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  match finished:
    case True{}:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,Some{LabPacket{op,bytes}}))
    case False{}:
      ParityWire.more(s,op,bytes,deadline,fuel)

def ParityAdmission.note(op: PyValue,id: String) -> IO(Unit):
  match op:
    case VStr{kind}:
      ParityAdmission.note_kind(String.eq(kind,"authenticated"),id)
    case _:
      IO.pure(Unit,Unit{})

def ParityAdmission.note_kind(auth: Bool,id: String) -> IO(Unit):
  match auth:
    case True{}:
      ParityNative.auth(id)
    case False{}:
      IO.pure(Unit,Unit{})

# Byte budget includes queued data and the active socket send. On retirement,
# all reservations belonging to the stream are released by the ledger.
def ParityNative.charge(id: String,size: U32) -> IO(U32):
  import "./parity_effects.c"
  import "./parity_effects.js"

def ParityNative.uncharge(id: String,size: U32) -> IO(Unit):
  import "./parity_effects.c"
  import "./parity_effects.js"

def ParityBudget.enqueue(+id: String,+size: U32,bytes: List<&2,U32>,inbox: Chan(RelayMessage),stop: Chan(RelayMessage)) -> IO(Bool):
  do IO<Bool>:
    charged : U32 <- ParityNative.charge(id,size)
    ParityBudget.charged(U32.is_eq(charged,1),id,size,bytes,inbox,stop)

def ParityBudget.charged(ok: Bool,id: String,+size: U32,bytes: List<&2,U32>,inbox: Chan(RelayMessage),stop: Chan(RelayMessage)) -> IO(Bool):
  match ok:
    case True{}:
      do IO<Bool>:
        r : Poll<&1,&1,Result<&1,&1,RelayMessage,Unit>,RelayMessage> <- BakeWake.send(RelayMessage,inbox,RelayData{bytes,size})
        ParityBudget.queued(r,id,size,stop)
    case False{}:
      ParityBudget.pressure(stop)

def ParityBudget.queued(r: Poll<&1,&1,Result<&1,&1,RelayMessage,Unit>,RelayMessage>,id: String,size: U32,stop: Chan(RelayMessage)) -> IO(Bool):
  match r:
    case Ready{Done{u}}:
      IO.pure(Bool,True{})
    case _:
      do IO<Bool>:
        ParityNative.uncharge(id,size)
        ParityBudget.pressure(stop)

def ParityBudget.pressure(stop: Chan(RelayMessage)) -> IO(Bool):
  do IO<Bool>:
    RelayState.signal(stop,RelayClose{1013,"STREAM_BACKPRESSURE"})
    return True{}

def ParityBudget.data_size(ok: Bool,id: String,size: U32,bytes: List<&2,U32>,inbox: Chan(RelayMessage),stop: Chan(RelayMessage)) -> IO(Bool):
  match ok:
    case True{}:
      ParityBudget.enqueue(id,size,bytes,inbox,stop)
    case False{}:
      RelayTunnel.invalid(stop)
