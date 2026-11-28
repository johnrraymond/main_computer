"""Experimental production-sized primary relay; never a release certificate.

Only generated text is changed; the certified lowering and Python oracle are
unchanged. This is still a restricted source-linked candidate, not a linker.
"""
import ast
from .relay_lowering import lower_relay
from .listener_lowering import require
from .declaration_order import reorder_bend_declarations


def limits(source):
    names = {'MAX_FRAME', 'MAX_CLIENTS', 'MAX_PENDING_CLIENTS', 'MAX_ADMIN_CLIENTS',
             'MAX_LAB_TUNNELS', 'MAX_AGGREGATE_PENDING_BYTES', 'MAX_WS_BUFFERED_MESSAGES'}
    out = {}
    for stmt in ast.parse(source).body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id in names:
            def integer(node):
                if isinstance(node, ast.Constant) and type(node.value) is int: return node.value
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult): return integer(node.left)*integer(node.right)
                raise ValueError('unsupported limit expression')
            out[stmt.targets[0].id]=integer(stmt.value)
    require(set(out)==names and all(x>0 for x in out.values()), 'production limits incomplete')
    return out


def once(code, old, new):
    require(code.count(old)==1, 'production lowering source drift: '+old[:80])
    return code.replace(old,new,1)


WIRE = '''def LabWire.large(s: Socket, +deadline: Nat, op: U32) -> IO(Socket & Maybe<&2,LabPacket>):
  do IO<Socket & Maybe<&2,LabPacket>>:
    pair : Socket & Maybe<&2,List<&2,U32>> <- LabWire.read(s,8n,deadline,[])
    LabWire.large_pair(pair,deadline,op)

def LabWire.large_pair(pair: Socket & Maybe<&2,List<&2,U32>>,deadline: Nat,op: U32) -> IO(Socket & Maybe<&2,LabPacket>):
  (s,size) = pair
  LabWire.large_size(size,s,deadline,op)

def LabWire.large_size(size: Maybe<&2,List<&2,U32>>,s: Socket,deadline: Nat,+op: U32) -> IO(Socket & Maybe<&2,LabPacket>):
  match size:
    case Some{Con{0,Con{0,Con{0,Con{0,Con{0,Con{hi,Con{mid,Con{lo,Nil{}}}}}}}}}}:
      +n = U32.add(U32.mul(hi,65536),U32.add(U32.mul(mid,256),lo))
      LabWire.extended_valid(Bool.and(Bool.or(U32.is_eq(op,129),U32.is_eq(op,130)),Bool.and(U32.is_ge(n,65536),U32.is_le(n,WIRE_MAX))),s,deadline,op,U32.to_nat(n))
    case _:
      IO.pure(Socket & Maybe<&2,LabPacket>,(s,None{}))

def LabWire.encode_extended(short: Bool,op: U32,+n: U32,bytes: List<&2,U32>) -> List<&2,U32>:
  match short:
    case True{}:
      op <> 126 <> U32.div(n,256) <> U32.mod(n,256) <> bytes
    case False{}:
      op <> 127 <> 0 <> 0 <> 0 <> 0 <> 0 <> U32.div(n,65536) <> U32.mod(U32.div(n,256),256) <> U32.mod(n,256) <> bytes
'''


def lower_production(relay_source, auth_source, writer_source, *, port=8080):
    cfg=limits(relay_source)
    frame=cfg['MAX_FRAME']; wire=frame*2+8192
    require(wire<16777216, 'unsupported production wire limit')
    code=lower_relay(relay_source,auth_source,writer_source,port=port)
    code=once(code,'LabWire.extended(U32.is_eq(size,126), s, deadline, op)', 'LabWire.extended_or_large(U32.is_eq(size,126), s, deadline, op)')
    # The size marker is always <=127 after mask removal. 126 uses 16 bits;
    # 127 uses 64 bits with high bytes rejected before allocating a payload.
    code += '\n'+'''def LabWire.extended_or_large(short: Bool,s: Socket,deadline: Nat,op: U32) -> IO(Socket & Maybe<&2,LabPacket>):
  match short:
    case True{}:
      LabWire.extended(True{},s,deadline,op)
    case False{}:
      LabWire.large(s,deadline,op)
'''+WIRE.replace('WIRE_MAX',str(wire))
    code=once(code,'U32.is_lt(n,8192)','U32.is_lt(n,65536)')
    # Replace original branch before the newly appended helper (same body).
    marker='def LabWire.encode_length('
    start=code.index(marker); end=code.index('\ndef ',start+1)
    code=code[:start]+once(code[start:end],'op <> 126 <> U32.div(n,256) <> U32.mod(n,256) <> bytes','LabWire.encode_extended(U32.is_lt(n,65536),op,n,bytes)')+code[end:]
    require(code.count('Nat.is_le(List.length(&2,U32,bytes),4096n)')==2,'frame guards drift')
    code=code.replace('Nat.is_le(List.length(&2,U32,bytes),4096n)',f'Nat.is_le(List.length(&2,U32,bytes),{frame}n)')
    code=once(code,'PyJSON.decode_bounded(h, text, Nat.is_le(String.length(text), 8192n))',f'PyJSON.decode_bounded(h, text, Nat.is_le(String.length(text), {wire}n))')
    # Keep per-stream and global admission limits until byte budgets and
    # pending-stream accounting are translated. Isolated Docker memory cap.
    code=once(code,'TCP.listen("127.0.0.1",'+str(port)+')','TCP.listen("0.0.0.0",'+str(port)+')')
    # Restart the accept loop at its prior finite fuel boundary without closing
    # the listener. No credentials or resources cross this boundary.
    start=code.index('@unsafe def LabBound.serve('); end=code.index('\n\n',start)
    code=code[:start]+once(code[start:end],'Listener.close(listener)','LabBound.serve(4096n,listener,key,state,slots)')+code[end:]
    return reorder_bend_declarations(code)
