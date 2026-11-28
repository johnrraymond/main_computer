"""Separate hash-guarded production-parity candidate, not a general linker."""
from pathlib import Path
import ast
import json
import re
from .experimental_baseline import lower_experimental_baseline
from .production_lowering import lower_production, limits, once
from .bakeoff_lowering import block, replace_block, effect_files
from .declaration_order import reorder_bend_declarations
from .listener_lowering import bend_string, extract_policy

ROOT=Path(__file__).parent
NAME='replacement_candidate'
STATE='Chan(Maybe<&2,RelaySession>)'
LABS='Chan(List<&2,ParityLab>)'

def source_policies(source):
    tree=ast.parse(source)
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='SEHRelay')
    slh=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_handle_slh')
    statement=next(n.value for n in ast.walk(slh) if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and n.targets[0].id=='statement')
    fields={ast.literal_eval(k): v for k,v in zip(statement.keys,statement.values)}
    assert set(fields)=={'version','action','nonce'} and isinstance(fields['nonce'],ast.Name) and fields['nonce'].id=='nonce'
    lab=next(n for n in ast.walk(slh) if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=="statement['lab_id']")
    assert ast.unparse(lab.value)=='lab_id'
    # Both runtime values are validated URL-safe ASCII strings; all other fields
    # originate from the actual Python dictionary expressions.
    fixed={k:ast.literal_eval(v) for k,v in fields.items() if k!='nonce'}
    sample=json.dumps(dict(fixed,lab_id='LAB_ID_MARKER',nonce='NONCE_MARKER'),sort_keys=True,separators=(',',':'))
    a,b=sample.split('LAB_ID_MARKER'); b,c=b.split('NONCE_MARKER')
    statement_expr=' ++ '.join([bend_string(a),'id',bend_string(b),'nonce',bend_string(c)])
    challenge=next(n.args[0] for n in ast.walk(slh) if isinstance(n,ast.Call) and ast.unparse(n.func)=='ws.send' and 'seh.auth.challenge' in ast.unparse(n))
    assert ast.unparse(challenge)=="_frame({'type': 'seh.auth.challenge', 'statement': statement})"
    _,body,*_=extract_policy(source)
    # _frame(dict) + newline, exact source shape validated by extract_policy.
    unbound=json.dumps(ast.literal_eval(body.left.args[0]),sort_keys=True,separators=(',',':'))+ast.literal_eval(body.right)
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='process_request')
    capability=next(n.args[0] for n in ast.walk(method) if isinstance(n,ast.Call) and ast.unparse(n.func)=='_frame' and 'isolated_lab_channels' in ast.unparse(n))
    cap=json.dumps(ast.literal_eval(capability),sort_keys=True,separators=(',',':'))+'\n'
    return statement_expr,unbound,cap

CONFIG='''def LabBound.start(validated: Maybe<&2,String>,key: String) -> IO(Unit):
  match validated:
    case None{}:
      IO.die(Unit,1,"invalid bound public key")
    case Some{out}:
      ParityConfig.start(key)

def LabBound.start_state(state: ParityState,key: String) -> IO(Unit):
  do IO<Unit>:
    +port : U32 <- ParityNative.port()
    host : Result<&1,&1,U32 & String,String> <- IO.get_env("SEH_HOST")
    ParityConfig.port(U32.is_zero(port),port,host,state,key)

def ParityConfig.port(invalid: Bool,port: U32,host: Result<&1,&1,U32 & String,String>,state: ParityState,key: String) -> IO(Unit):
  match invalid:
    case True{}:
      IO.die(Unit,1,"invalid SEH_PORT")
    case False{}:
      ParityConfig.host(host,port,state,key)

def ParityConfig.host(host: Result<&1,&1,U32 & String,String>,port: U32,state: ParityState,key: String) -> IO(Unit):
  match host:
    case Fail{err}:
      ParityConfig.listen("0.0.0.0",port,state,key)
    case Done{value}:
      ParityConfig.listen(value,port,state,key)

def ParityConfig.listen(host: String,port: U32,state: ParityState,key: String) -> IO(Unit):
  do IO<Unit>:
    slots : Chan(Unit) <- Chan.new(Unit,96)
    listener : Listener <- IO.try(Listener,TCP.listen(host,port))
    LabBound.serve(4096n,listener,key,state,slots)

def ParityConfig.start(key: String) -> IO(Unit):
  do IO<Unit>:
    +primary : Chan(Maybe<&2,RelaySession>) <- Chan.new(Maybe<&2,RelaySession>,1)
    +labs : Chan(List<&2,ParityLab>) <- Chan.new(List<&2,ParityLab>,1)
    seeded : Result<&1,&1,Maybe<&2,RelaySession>,Unit> <- Chan.send(Maybe<&2,RelaySession>,primary,None{})
    lab_seed : Result<&1,&1,List<&2,ParityLab>,Unit> <- Chan.send(List<&2,ParityLab>,labs,[])
    LabBound.start_state(ParityState{primary,labs},key)

def LabBound.config(config: Result<&1,&1,U32 & String,String>) -> IO(Unit):
  match config:
    case Fail{err}:
      ParityConfig.start("")
    case Done{+key}:
      ParityConfig.key(String.eq(key,""),key)

def ParityConfig.key(empty: Bool,+key: String) -> IO(Unit):
  match empty:
    case True{}:
      ParityConfig.start("")
    case False{}:
      do IO<Unit>:
        checked : Maybe<&2,String> <- LabCrypto.call(["validate",key],"")
        LabBound.start(checked,key)
'''

HTTP='''def LabBound.ws_route(s: Socket,path: String,+key: String,state: ParityState) -> IO(Unit):
  ParityHTTP.ws_bound(String.eq(key,""),s,path,key,state)

def ParityHTTP.ws_bound(unbound: Bool,s: Socket,path: String,key: String,state: ParityState) -> IO(Unit):
  match unbound:
    case True{}:
      LabWire.close(s,1008,"SEH_NOT_BOUND")
    case False{}:
      ParityLabs.route(path,s,key,state)

def LabBound.route(s: Socket,+path: String,headers: List<&2,String>,+key: String,state: ParityState) -> IO(Unit):
  ParityHTTP.capability(Bool.and(Bool.not(String.eq(key,"")),String.eq(path,"/lab-capabilities")),s,path,headers,key,state)

def ParityHTTP.capability(cap: Bool,s: Socket,+path: String,headers: List<&2,String>,key: String,state: ParityState) -> IO(Unit):
  match cap:
    case True{}:
      LabNet.write(s,LabNet.http("200 OK",PARITY_CAPABILITIES))
    case False{}:
      +health = String.eq(path,"/healthz")
      LabBound.route_http(Bool.or(health,String.eq(path,"/readyz")),health,s,path,headers,key,state)

def LabBound.route_http(http: Bool,health: Bool,s: Socket,path: String,headers: List<&2,String>,+key: String,state: ParityState) -> IO(Unit):
  match http:
    case True{}:
      ParityHTTP.health(String.eq(key,""),health,s,state)
    case False{}:
      LabBound.upgrade(s,headers,path,key,state)

def ParityHTTP.health(unbound: Bool,health: Bool,s: Socket,state: ParityState) -> IO(Unit):
  match unbound:
    case True{}:
      ParityHTTP.unbound(health,s)
    case False{}:
      ParityHTTP.bound(state,health,s)

def ParityHTTP.unbound(health: Bool,s: Socket) -> IO(Unit):
  match health:
    case True{}:
      LabNet.write(s,LabNet.http("200 OK",PARITY_UNBOUND))
    case False{}:
      LabNet.write(s,LabNet.http("503 Service Unavailable",PARITY_UNBOUND))

def ParityHTTP.bound(state: ParityState,health: Bool,s: Socket) -> IO(Unit):
  match state:
    case ParityState{primary,labs}:
      do IO<Unit>:
        ready : Bool <- LabState.ready(primary)
        LabBound.http_ready(health,ready,s)
'''

AUTH_CHAIN=('authenticate','challenge_nonce','challenge_sent','challenge_ok','proof_packet_pair','proof_packet','proof_ascii','proof_signature','verified')
ROUTE_CHAIN=('ws_handshake','ws_handshake_pair','ws_handshake_ok','ws_key','ws_key_valid','upgrade','upgrade_valid','parse','request','read','read_bounded','read_complete','read_more','read_pair','read_poll','task','serve','serve_pair','serve_result','spawn')

def add_labs(code,statement):
    blocks=[]
    for name in AUTH_CHAIN:
        original=block(code,'LabBound.'+name).rstrip()
        changed=original
        for n in AUTH_CHAIN:changed=changed.replace('LabBound.'+n+'(', 'ParityLabAuth.'+n+'(')
        changed=once(changed,'state: '+STATE,'labs: '+LABS+(',+id: String' if name=='challenge_nonce' else ',id: String'))
        changed=re.sub(r'\bstate\b','labs,id',changed)
        if name=='challenge_nonce':
            changed=once(changed,'LabBound.challenge(value)','ParityLabAuth.challenge(value,id)')
            changed=once(changed,'LabBound.statement(value)','ParityLabAuth.statement(value,id)')
        if name=='verified':changed=once(changed,'LabBound.admit(s,labs,id)','ParityLabs.admit(s,labs,id)')
        blocks.append(changed)
    blocks.append('def ParityLabAuth.statement(nonce: String,id: String) -> String:\n  '+statement)
    blocks.append('def ParityLabAuth.challenge(nonce: String,id: String) -> String:\n  '+bend_string('{"statement":')+' ++ ParityLabAuth.statement(nonce,id) ++ '+bend_string(',"type":"seh.auth.challenge"}'))
    return code+'\n'+'\n\n'.join(blocks)+'\n'

def add_admission(code):
    code=once(code,'RelayClient.capacity(Bool.and(RelayState.absent(RelayState.find(items,id)),Bool.and(Nat.is_lt(List.length(&2,RelayStream,items),16n),Bool.or(Bool.not(admin),Nat.is_lt(RelayState.admin_count(items),8n)))),items,id,admin,s,outbox,registry)','ParityAdmission.reserve(items,id,admin,s,outbox,registry)')
    code=once(code,'def RelayClient.capacity(','def ParityAdmission.capacity(')
    code=once(code,'RelayClient.cleanup(id,outbox,registry)','ParityNative.release(id)\n        RelayClient.cleanup(id,outbox,registry)')
    old=block(code,'RelayTunnel.dispatch'); new=once(old,'>,op: PyValue','>,+op: PyValue')
    new=once(new,'valid : Bool <- RelayTunnel.operation(op,data,cause,inbox,stop)','ParityAdmission.note(op,id)\n        valid : Bool <- RelayTunnel.operation(op,data,cause,inbox,stop)')
    code=once(code,old,new)
    return code

def add_fragmentation(code):
    # Accept only the six legal data-frame first bytes, or FIN control frames.
    code=code.replace('Bool.or(U32.is_eq(op,129),U32.is_eq(op,130))','ParityWire.data_opcode(op)')
    old=block(code,'LabWire.frame_at'); raw=once(old,'def LabWire.frame_at(','def ParityWire.raw(')
    code=replace_block(code,'LabWire.frame_at','''def LabWire.frame_at(s: Socket,+deadline: Nat) -> IO(Socket & Maybe<&2,LabPacket>):
  do IO<Socket & Maybe<&2,LabPacket>>:
    pair : Socket & Maybe<&2,LabPacket> <- ParityWire.raw(s,deadline)
    ParityWire.start(pair,deadline)''')
    code=code+'\n'+raw
    code=once(code,'return RelayIO.convert(got)','message : Socket & Maybe<&2,LabPacket> <- ParityWire.start(got,deadline)\n    return RelayIO.convert(message)')
    return code

def writer_limits(source):
    cls=next(n for n in ast.parse(source).body if isinstance(n,ast.ClassDef) and n.name=='StreamWriter')
    init=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='__init__')
    defaults=dict(zip((a.arg for a in init.args.kwonlyargs),init.args.kw_defaults))
    def integer(n):
        if isinstance(n,ast.Constant) and type(n.value) is int:return n.value
        if isinstance(n,ast.BinOp) and isinstance(n.op,ast.Mult):return integer(n.left)*integer(n.right)
        raise ValueError('unsupported writer budget')
    return {'items':integer(defaults['max_items']),'bytes':integer(defaults['max_pending_bytes'])}

def add_byte_budget(code,cfg,writer):
    code=once(code,'RelayData{bytes: List<&2,U32>}','RelayData{bytes: List<&2,U32>,size: U32}')
    code=once(code,'Chan.new(RelayMessage,16)',f"Chan.new(RelayMessage,{writer['items']})")
    # Thread the authenticated tunnel's looked-up stream ID through only the
    # data branch. Auth and control messages do not consume payload credit.
    chain=[('RelayTunnel.operation','RelayTunnel.op_auth'),('RelayTunnel.op_auth','RelayTunnel.op_data'),('RelayTunnel.op_data','RelayTunnel.decode_data'),('RelayTunnel.decode_data','BakeDecode.dispatch'),('BakeDecode.dispatch','RelayTunnel.decoded_data'),('RelayTunnel.decoded_data','RelayTunnel.data_size')]
    for name,target in chain:
        old=block(code,name);new=once(old,'stop: Chan(RelayMessage))','stop: Chan(RelayMessage),id: String)')
        new,n=re.subn(r'(?m)(^\s*'+re.escape(target)+r'\(.*),inbox,stop\)$',r'\1,inbox,stop,id)',new)
        if n!=(2 if name=='BakeDecode.dispatch' else 1):raise ValueError('data accounting call drift: '+name)
        code=once(code,old,new)
    code=once(code,'RelayTunnel.data_size(Nat.is_le(List.length(&2,U32,bytes),'+str(cfg['MAX_FRAME'])+'n),bytes,inbox,stop,id)','RelayTunnel.data_size(List.length(&2,U32,bytes),bytes,inbox,stop,id)')
    code=replace_block(code,'RelayTunnel.data_size',f'''def RelayTunnel.data_size(+size: Nat,bytes: List<&2,U32>,inbox: Chan(RelayMessage),stop: Chan(RelayMessage),id: String) -> IO(Bool):
  ParityBudget.data_size(Nat.is_le(size,{cfg['MAX_FRAME']}n),id,U32.from_nat(size),bytes,inbox,stop)''')
    old=block(code,'RelayTunnel.dispatch');new=once(old,'RelayStream{id,admin,inbox,stop}','RelayStream{+id,admin,inbox,stop}')
    new=once(new,'RelayTunnel.operation(op,data,cause,inbox,stop)','RelayTunnel.operation(op,data,cause,inbox,stop,id)');code=once(code,old,new)
    old=block(code,'RelayClient.incoming');new=once(old,'s: Socket,id: String','s: Socket,+id: String')
    new=once(new,'RelayData{bytes}','RelayData{bytes,size}')
    new=once(new,'        RelayClient.sent(sent,id,outbox,inbox,stop,deadline,authenticated)','        ParityNative.uncharge(id,size)\n        RelayClient.sent(sent,id,outbox,inbox,stop,deadline,authenticated)')
    return once(code,old,new)

def lower_replacement(relay,auth,writer):
    cfg=limits(relay)
    code=lower_experimental_baseline(lower_production(relay,auth,writer,port=8080))
    statement,unbound,cap=source_policies(relay)
    for n in ROUTE_CHAIN:
        old=block(code,'LabBound.'+n);code=once(code,old,once(old,STATE,'ParityState'))
    # Replace declarations using the same local declaration parser, preserving
    # the complete frozen generator and its native effect implementation.
    for new in (CONFIG,HTTP.replace('PARITY_CAPABILITIES',bend_string(cap)).replace('PARITY_UNBOUND',bend_string(unbound))):
        for m in list(re.finditer(r'(?m)^def ([\w.]+)\(',new)):
            name=m[1]; fragment=block(new,name)
            if name.startswith('LabBound.'):code=replace_block(code,name,fragment)
            else:code+='\n'+fragment
    code=add_labs(code,statement)
    code=add_admission(code)
    code=add_fragmentation(code)
    code=add_byte_budget(code,cfg,writer_limits(writer))
    transport=(ROOT/'parity_transport.bend').read_text(encoding='utf-8').replace('PARITY_LABS',str(cfg['MAX_LAB_TUNNELS'])+'n').replace('PARITY_WIRE',str(cfg['MAX_FRAME']*2+8192)+'n')
    return reorder_bend_declarations(code+'\n'+transport)

def write_runtime(context,code,cfg,writer):
    effect_files(context,code)
    header='\n'.join(f'#define PARITY_{n} {cfg[key]}' for n,key in [('MAX_CLIENTS','MAX_CLIENTS'),('MAX_PENDING','MAX_PENDING_CLIENTS'),('MAX_ADMIN','MAX_ADMIN_CLIENTS')])+'\n'
    header+=f"#define PARITY_MAX_STREAM_BYTES {writer_limits(writer)['bytes']}ull\n#define PARITY_MAX_AGGREGATE_BYTES {cfg['MAX_AGGREGATE_PENDING_BYTES']}ull\n"
    native=(ROOT/'parity_effects.c').read_text(encoding='utf-8')
    native=once(native,'/* PARITY_ADMISSION */',header+(ROOT/'parity_admission.h').read_text(encoding='utf-8'))
    (context/'parity_effects.c').write_text(native,encoding='utf-8')
    (context/'parity_effects.js').write_text('// Native only.\n',encoding='utf-8')
