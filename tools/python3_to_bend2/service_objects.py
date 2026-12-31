"""AOT Bend lowering using one native identity store for frames and objects.

This is an opt-in service backend, not a Python interpreter. Python application
branches, loops, calls, exception handlers and cleanup are emitted as Bend
functions with explicit continuations. The C companion implements primitive
object, JSON, Path and synchronization operations. Unsupported syntax and
foreign bindings fail closed. Native execution is required for certification.
"""
from __future__ import annotations
import ast
import copy
import hashlib
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from .syntax import TranslationError
from .value_module import text
from .declaration_order import reorder_bend_declarations
from . import native_scalar

SERVICE_MAX_INT_DIGITS = 256

RUNTIME = r'''import Base

type ServiceFlow is Data:
  SFNormal{}
  SFReturn{value: String}
  SFError{value: String}
  SFBreak{}
  SFContinue{}

def PyNative.scalar(op: U32,a: String,b: String) -> IO(Maybe<&2,String>):
  import "./native_scalar_effects.c"
  import "./native_scalar_effects.js"

def Service.raw_result(r: Maybe<&2,String>) -> IO(String):
  match r:
    case Some{value}:
      IO.pure(String,value)
    case None{}:
      IO.die(String,1,"service object runtime: unsupported domain or exhausted native store")

def Service.raw(command: String,payload: String) -> IO(String):
  do IO<String>:
    r : Maybe<&2,String> <- PyNative.scalar(100,command,payload)
    Service.raw_result(r)

def Service.is_error(value: String) -> Bool:
  match value:
    case SCon{Chr{code},rest}:
      U32.is_eq(code,101)
    case SNil{}:
      False{}

def Service.is_end(value: String) -> Bool:
  match value:
    case SCon{Chr{code},rest}:
      U32.is_eq(code,110)
    case SNil{}:
      False{}

def Service.bool_flag(value: String) -> Bool:
  match value:
    case SCon{Chr{code},rest}:
      U32.is_eq(code,49)
    case SNil{}:
      False{}

def Service.flag(value: String) -> IO(Bool):
  do IO<Bool>:
    r : String <- Service.raw("flag",value)
    IO.pure(Bool,Service.bool_flag(r))

def Service.truth(value: String) -> IO(Bool):
  do IO<Bool>:
    v : String <- Service.raw("truth",value)
    Service.flag(v)

def Service.finish(flow: ServiceFlow) -> IO(String):
  match flow:
    case SFNormal{}:
      Service.raw("none","")
    case SFReturn{value}:
      IO.pure(String,value)
    case SFError{value}:
      IO.pure(String,value)
    case SFBreak{}:
      IO.die(String,1,"break escaped function")
    case SFContinue{}:
      IO.die(String,1,"continue escaped function")

def Service.finish_init(flow: ServiceFlow) -> IO(Unit):
  match flow:
    case SFNormal{}:
      IO.pure(Unit,Unit{})
    case SFError{value}:
      do IO<Unit>:
        msg : String <- Service.raw("entry_fail",value)
        IO.die(Unit,1,msg)
    case _:
      IO.die(Unit,1,"invalid module completion")

def Service.probe(value: String) -> IO(Unit):
  do IO<Unit>:
    r : String <- Service.raw("probe",value)
    IO.write(r ++ "\n")
'''

# The service ABI is deliberately separate from the differential probe ABI.
# SEH.main returns None; an unexpected return is an error, not stdout data.
SERVICE_ENTRY_RUNTIME = r'''def Service.finish_entry(+value: String) -> IO(Unit):
  do IO<Unit>:
    +normal : String <- Service.raw("isnone",value)
    done : Bool <- Service.flag(normal)
    Service.entry_result(done,value)

def Service.entry_result(done: Bool,value: String) -> IO(Unit):
  match done:
    case True{}:
      IO.pure(Unit,Unit{})
    case False{}:
      do IO<Unit>:
        msg : String <- Service.raw("entry_fail",value)
        IO.die(Unit,1,msg)
'''

# The existing native transport uses Chan.try_recv to yield to the Bend IO
# scheduler. The empty channel is private to this wait; it is never used for
# object storage. The native poll owns the authoritative completion state.
JOIN_RUNTIME = r'''@unsafe def SOJoin.loop(+target: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +result : String <- Service.raw("join_poll",target)
    SOJoin.decide(Service.is_end(result),target,pause,result)

@unsafe def SOJoin.decide(pending: Bool,target: String,+pause: Chan(Unit),result: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOJoin.loop(target,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,result)

def SOJoin.wait(target: String) -> IO(String):
  do IO<String>:
    pause : Chan(Unit) <- Chan.new(Unit,1)
    SOJoin.loop(target,pause)
'''

# Timed StreamWriter queue reads yield to the same scheduler as join.
# Native polling owns the deadline and queue identity; it never blocks the
# scheduler in a pthread condition wait.
QUEUE_POLL_RUNTIME = r'''@unsafe def SOQueue.loop(+q: String,+deadline: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +result : String <- Service.raw("queue_get_poll",q ++ "," ++ deadline)
    SOQueue.decide(Service.is_end(result),q,deadline,pause,result)

@unsafe def SOQueue.decide(pending: Bool,q: String,deadline: String,+pause: Chan(Unit),result: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOQueue.loop(q,deadline,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,result)

@unsafe def SOQueue.wait_ready(bad: Bool,q: String,deadline: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,deadline)
    case False{}:
      do IO<String>:
        pause : Chan(Unit) <- Chan.new(Unit,1)
        SOQueue.loop(q,deadline,pause)

def SOQueue.wait(q: String,timeout: String) -> IO(String):
  do IO<String>:
    +deadline : String <- Service.raw("queue_deadline",timeout)
    SOQueue.wait_ready(Service.is_error(deadline),q,deadline)
'''

WS_RUNTIME = r'''@unsafe def SOWs.poll_loop(+cmd: String,+payload: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +r : String <- Service.raw(cmd,payload)
    SOWs.poll_decide(Service.is_end(r),cmd,payload,pause,r)

@unsafe def SOWs.poll_decide(pending: Bool,cmd: String,payload: String,+pause: Chan(Unit),r: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOWs.poll_loop(cmd,payload,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,r)

def SOWs.poll(cmd: String,payload: String) -> IO(String):
  do IO<String>:
    pause : Chan(Unit) <- Chan.new(Unit,1)
    SOWs.poll_loop(cmd,payload,pause)

def SOWs.send_ready(bad: Bool,operation: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,operation)
    case False{}:
      SOWs.poll("ws_send_poll",operation)

def SOWs.send(ws: String,message: String) -> IO(String):
  do IO<String>:
    +operation : String <- Service.raw("ws_send_begin",ws ++ "," ++ message)
    SOWs.send_ready(Service.is_error(operation),operation)

def SOWs.close_ready(bad: Bool,ws: String,result: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,result)
    case False{}:
      SOWs.poll("ws_close_poll",ws)

def SOWs.close(+ws: String,code: String,reason: String) -> IO(String):
  do IO<String>:
    +result : String <- Service.raw("ws_close_begin",ws ++ "," ++ code ++ "," ++ reason)
    SOWs.close_ready(Service.is_error(result),ws,result)

def SOWs.pump(+conn: String) -> IO(Unit):
  do IO<Unit>:
    result : String <- SOWs.poll("ws_pump_poll",conn)
    stopped : String <- Service.raw("ws_pump_done",conn)
    IO.pure(Unit,Unit{})

def SOWs.pump_start(extended: Bool,+conn: String) -> IO(String):
  match extended:
    case False{}:
      Service.raw("none","")
    case True{}:
      do IO<String>:
        IO.spawn(Unit,SOWs.pump(conn))
        Service.raw("none","")

def SOWs.open_client(ticket: String) -> IO(String):
  do IO<String>:
    +conn : String <- SOWs.poll("ws_open_poll",ticket)
    SOWs.open_client_ready(Service.is_error(conn),conn)

def SOWs.open_client_ready(bad: Bool,+conn: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,conn)
    case False{}:
      do IO<String>:
        +enabled : String <- Service.raw("ws_pump_begin",conn)
        SOWs.open_client_pump(Service.is_error(enabled),conn,enabled)

def SOWs.open_client_pump(bad: Bool,+conn: String,result: String) -> IO(String):
  match bad:
    case True{}:
      do IO<String>:
        closed : String <- Service.raw("ws_shutdown",conn)
        IO.pure(String,result)
    case False{}:
      do IO<String>:
        flag : Bool <- Service.flag(result)
        started : String <- SOWs.pump_start(flag,conn)
        IO.pure(String,conn)

def SOWs.finish_connection(+conn: String) -> IO(Unit):
  do IO<Unit>:
    raw : String <- Service.raw("http_raw_mode",conn)
    raw_mode : Bool <- Service.flag(raw)
    SOWs.finish_kind(raw_mode,conn)

def SOWs.finish_kind(raw: Bool,+conn: String) -> IO(Unit):
  match raw:
    case True{}:
      do IO<Unit>:
        closed : String <- Service.raw("ws_shutdown",conn)
        retired : String <- Service.raw("ws_task_done",conn)
        IO.pure(Unit,Unit{})
    case False{}:
      SOWs.finish_websocket(conn)

def SOWs.finish_websocket(+conn: String) -> IO(Unit):
  do IO<Unit>:
    code : String <- Service.raw("integer","1000")
    reason : String <- Service.raw("text","")
    result : String <- SOWs.close(conn,code,reason)
    closed : String <- Service.raw("ws_shutdown",conn)
    stopped : String <- SOWs.poll("ws_pump_join",conn)
    retired : String <- Service.raw("ws_task_done",conn)
    IO.pure(Unit,Unit{})

def SOWs.recv_ready(bad: Bool,ws: String,deadline: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,deadline)
    case False{}:
      SOWs.poll("ws_recv_poll",ws ++ "," ++ deadline)

def SOWs.recv(ws: String,timeout: String) -> IO(String):
  do IO<String>:
    +deadline : String <- Service.raw("ws_deadline",timeout)
    SOWs.recv_ready(Service.is_error(deadline),ws,deadline)

def SOWs.iter_result(bad: Bool,+value: String) -> IO(String):
  match bad:
    case False{}:
      IO.pure(String,value)
    case True{}:
      do IO<String>:
        normal : String <- Service.raw("erris:ConnectionClosedOK",value)
        done : Bool <- Service.flag(normal)
        SOWs.iter_end(done,value)

def SOWs.iter_end(done: Bool,value: String) -> IO(String):
  match done:
    case True{}:
      IO.pure(String,"n")
    case False{}:
      IO.pure(String,value)

def SOWs.iter_recv(it: String) -> IO(String):
  do IO<String>:
    nil : String <- Service.raw("none","")
    +value : String <- SOWs.recv(it,nil)
    SOWs.iter_result(Service.is_error(value),value)

def SOWs.iter_next_kind(is_ws: Bool,it: String) -> IO(String):
  match is_ws:
    case True{}:
      SOWs.iter_recv(it)
    case False{}:
      Service.raw("next",it)

def SOWs.iter_next(+it: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("is_ws_connection",it)
    yes : Bool <- Service.flag(flag)
    SOWs.iter_next_kind(yes,it)

@unsafe def SOWs.accept_loop(+server: String) -> IO(String):
  do IO<String>:
    +conn : String <- SOWs.poll("ws_accept_poll",server)
    SOWs.accept_check(Service.is_error(conn),server,conn)

@unsafe def SOWs.accept_check(bad: Bool,server: String,+conn: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,conn)
    case False{}:
      do IO<String>:
        done : String <- Service.raw("isnone",conn)
        stop : Bool <- Service.flag(done)
        SOWs.accept_dispatch(stop,server,conn)

@unsafe def SOWs.accept_dispatch(stop: Bool,server: String,+conn: String) -> IO(String):
  match stop:
    case True{}:
      SOWs.poll("ws_drain_poll",server)
    case False{}:
      do IO<String>:
        active : String <- Service.raw("ws_task_begin",conn)
        IO.spawn(Unit,SOWs.connection_task(conn))
        SOWs.accept_loop(server)

# Only emitted at a compiler-proven entry-point listener boundary. The
# caller frame and server are the entire retained native continuation root set
# when no spawned tasks or native blocking calls remain. The C primitive
# rechecks quiescence while holding the arena mutex.
@unsafe def SOWs.accept_rooted_loop(+server: String,+root: String) -> IO(String):
  do IO<String>:
    +conn : String <- SOWs.poll("ws_accept_rooted_poll",server ++ "," ++ root)
    SOWs.accept_rooted_check(Service.is_error(conn),server,root,conn)

@unsafe def SOWs.accept_rooted_check(bad: Bool,server: String,root: String,+conn: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,conn)
    case False{}:
      do IO<String>:
        done : String <- Service.raw("isnone",conn)
        stop : Bool <- Service.flag(done)
        SOWs.accept_rooted_dispatch(stop,server,root,conn)

@unsafe def SOWs.accept_rooted_dispatch(stop: Bool,server: String,root: String,+conn: String) -> IO(String):
  match stop:
    case True{}:
      SOWs.poll("ws_drain_poll",server)
    case False{}:
      do IO<String>:
        active : String <- Service.raw("ws_task_begin",conn)
        IO.spawn(Unit,SOWs.connection_task(conn))
        SOWs.accept_rooted_loop(server,root)

def SOWs.connection_task(+conn: String) -> IO(Unit):
  do IO<Unit>:
    result : String <- SOWs.connection(conn)
    SOWs.finish_connection(conn)

def SOWs.connection(+conn: String) -> IO(String):
  do IO<String>:
    +request : String <- SOWs.poll("ws_request_poll",conn)
    SOWs.request_ready(Service.is_error(request),conn,request)

def SOWs.request_ready(bad: Bool,+conn: String,request: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,request)
    case False{}:
      do IO<String>:
        +cb : String <- Service.raw("ws_http_handler",conn)
        absent : String <- Service.raw("isnone",cb)
        skip : Bool <- Service.flag(absent)
        SOWs.http_callback(skip,conn,request,cb)

def SOWs.http_callback(skip: Bool,+conn: String,request: String,cb: String) -> IO(String):
  match skip:
    case True{}:
      SOWs.upgrade(conn)
    case False{}:
      do IO<String>:
        +context : String <- Service.raw("ws_context",conn)
        +reply : String <- SOCallback.call2(context,cb,conn,request)
        SOWs.http_result(Service.is_error(reply),conn,reply)

def SOWs.http_result(bad: Bool,conn: String,+reply: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,reply)
    case False{}:
      do IO<String>:
        absent : String <- Service.raw("isnone",reply)
        upgrade : Bool <- Service.flag(absent)
        SOWs.http_dispatch(upgrade,conn,reply)

def SOWs.http_dispatch(upgrade: Bool,conn: String,reply: String) -> IO(String):
  match upgrade:
    case True{}:
      SOWs.upgrade(conn)
    case False{}:
      Service.raw("ws_http_finish",conn ++ "," ++ reply)

def SOWs.upgrade(+conn: String) -> IO(String):
  do IO<String>:
    +status : String <- Service.raw("ws_upgrade",conn)
    SOWs.upgraded(Service.is_error(status),conn,status)

def SOWs.upgraded(bad: Bool,+conn: String,status: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,status)
    case False{}:
      do IO<String>:
        enabled : String <- Service.raw("ws_pump_begin",conn)
        flag : Bool <- Service.flag(enabled)
        started : String <- SOWs.pump_start(flag,conn)
        cb : String <- Service.raw("ws_handler",conn)
        context : String <- Service.raw("ws_context",conn)
        SOCallback.call1(context,cb,conn)
'''

WAIT_RUNTIME = WS_RUNTIME[:WS_RUNTIME.index('def SOWs.send_ready')].replace('SOWs.', 'SOAsync.')

FDB_RUNTIME = r'''@unsafe def SOFdb.wait_loop(+future: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +result : String <- Service.raw("fdb_future_poll",future)
    SOFdb.wait_choose(Service.is_end(result),future,pause,result)

@unsafe def SOFdb.wait_choose(pending: Bool,future: String,+pause: Chan(Unit),result: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOFdb.wait_loop(future,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,result)

def SOFdb.wait(future: String) -> IO(String):
  do IO<String>:
    pause : Chan(Unit) <- Chan.new(Unit,1)
    SOFdb.wait_loop(future,pause)
'''

def reviewed_search_regex(pattern):
    # A single greedy repetition or literal concatenation has no competing
    # greedy paths. Retain Python's selection rule rather than generalizing
    # POSIX longest-match behavior to arbitrary regex syntax.
    if not reviewed_regex(pattern):return False
    import re
    atoms=re.sub(r'\[[^\]]+\]','X',pattern)
    return len(re.findall(r'[+*?]|\{[0-9]+(?:,[0-9]+)?\}',atoms))<=1


def reviewed_regex(pattern):
    import re
    # Concatenated ASCII literals/classes, optionally bounded repetitions and
    # absolute/start/end anchors. No alternation, escapes in classes, or
    # locale-dependent shorthand classes. Python and POSIX agree on this domain.
    if type(pattern) is not str or not pattern.isascii() or len(pattern)>512:return False
    atom=r'(?:[A-Za-z0-9_:/-]|\\[.\\nrt]|\[[A-Za-z0-9_.:/-]+\])'
    if not re.fullmatch(r'\^?(?:'+atom+r'(?:[+*?]|\{[0-9]{1,3}(?:,[0-9]{1,3})?\})?)+(?:\$|\\Z)?',pattern):return False
    try:re.compile(pattern)
    except re.error:return False
    return True

def reviewed_capture_regex(pattern):
    # Anchored ASCII segment with a bounded identifier and optional literal
    # slash-prefixed suffix choices. Delimiter cannot occur in the identifier,
    # so Python's ordered matching and POSIX captures agree in this domain.
    import re
    if type(pattern) is not str or not pattern.isascii() or len(pattern)>512:return False
    if pattern == r'main-computer-seh:git-v(?:1|2|3) target=([A-Za-z0-9_.-]+)(?: org=[A-Za-z0-9_.-]+)?(?: slh=[A-Za-z0-9_.-]+)?\Z':
        return True
    return bool(re.fullmatch(r'\^[A-Za-z0-9_:/-]+\(\[A-Za-z0-9\]\[A-Za-z0-9_.-\]\{0,[1-9][0-9]{0,2}\}\)\(/[-A-Za-z0-9_]+(?:\|/[-A-Za-z0-9_]+){0,15}\)\?\$',pattern))

def reviewed_fullmatch_regex(pattern):
    # Bytes use the same positive ASCII grammar, but retain their type at runtime.
    if type(pattern) is bytes:
        if not pattern.isascii():return False
        pattern=pattern.decode('ascii')
    elif type(pattern) is str:
        # Fullmatch only: literal prefix, decimal run, and a repeated
        # hyphen-delimited decimal run. No captures or ambiguous alternatives.
        import re
        if len(pattern)<=512 and re.fullmatch(r'[A-Za-z0-9_:/-]+\\d\+\(\?:-\\d\+\)\{[1-9][0-9]{0,2},\}',pattern):
            return True
    return reviewed_regex(pattern)

def reviewed_optional_fullmatch(pattern):
    import re
    # A single optional noncapturing group, no captures or alternation.
    # Both branches use the existing positive ASCII fullmatch grammar.
    if type(pattern) is not str or len(pattern)>512 or not pattern.isascii():return None
    try: re.compile(pattern)
    except re.error: return None
    groups=list(re.finditer(r'\(\?:([^()]+)\)\?',pattern))
    if len(groups)!=1:return None
    g=groups[0];before,after=pattern[:g.start()],pattern[g.end():]
    arms=[before+g.group(1)+after,before+after]
    return arms if all(reviewed_regex(a) for a in arms) else None

def reviewed_prefix_alternatives(pattern):
    # Only a top-level noncapturing group with fixed reviewed arms. Preserve
    # Python's left-to-right choice; POSIX longest-alternative choice differs.
    if type(pattern) is not str or not pattern.startswith('^(?:') or not pattern.endswith(')'):
        return None
    arms=pattern[4:-1].split('|')
    if not 2<=len(arms)<=16:return None
    arms=['^'+arm for arm in arms]
    if all(reviewed_search_regex(arm) and not arm.endswith(('$',r'\Z')) for arm in arms):return arms
    return None

BUILTINS = {'abs','str','repr','bool','len','isinstance','dict','list','tuple','set','sorted','max','min','int','range','enumerate','print','getattr','hasattr','setattr','sum','all','any','open','id','type','issubclass','callable','float','format','iter','next','object','divmod','bytes','bytearray','hex','round','map','pow','zip','reversed','ord'}
ERRORS = {'ArithmeticError','LookupError','EOFError','BrokenPipeError','ConnectionResetError','ConnectionAbortedError','ConnectionRefusedError','ValueError','TypeError','RuntimeError','KeyError','IndexError','AttributeError','NameError','UnboundLocalError','OSError','TimeoutError','ConnectionError','FileNotFoundError','FileExistsError','Exception','BaseException','JSONDecodeError','AssertionError','ZeroDivisionError','OverflowError','UnicodeError','UnicodeDecodeError','UnicodeEncodeError','StopIteration','ImportError','ModuleNotFoundError','KeyboardInterrupt','BlockingIOError','InterruptedError','PermissionError','NotADirectoryError','IsADirectoryError'}
FOREIGN_IMPORTS = {'fdb':{'api_version','open','tuple','tuple.pack','tuple.range','FDBError','transactional'},'fdb.tuple':{'pack','range'},'json':{'loads','dumps','JSONDecodeError'},'pathlib':{'Path'},'re':{'fullmatch','findall','compile'},'threading':{'Lock','RLock','Event','Condition','Thread','Timer','local','get_ident','current_thread','main_thread'},'queue':{'Queue','Empty','Full'},'collections':{'deque','Counter'},'typing':None,'http':{'HTTPStatus','HTTPStatus.OK','HTTPStatus.SERVICE_UNAVAILABLE'},'argparse':{'ArgumentParser'},'os':{'getenv','environ','path','fsync','replace'},'tempfile':{'NamedTemporaryFile'},'hashlib':{'sha256'},'hmac':{'new'},'base64':{'b64encode','urlsafe_b64encode','b64decode','urlsafe_b64decode','binascii','binascii.Error'},'secrets':{'token_urlsafe'},'gzip':{'compress','decompress'},'time':{'time_ns','monotonic_ns','monotonic','sleep'},'sys':{'stderr','stdout'},'contextlib':{'nullcontext'},'cryptography.exceptions':{'InvalidSignature'},'websockets.exceptions':{'ConnectionClosed'},'websockets.sync.server':{'serve'},'websockets.sync.client':{'connect'},'dataclasses':{'dataclass','replace','asdict','field','is_dataclass','FrozenInstanceError'},'datetime':{'datetime','datetime.now','datetime.fromisoformat','timezone','timezone.utc','timedelta'},'cryptography.hazmat.primitives':{'hashes','serialization','hashes.SHA256','serialization.Encoding','serialization.Encoding.PEM','serialization.Encoding.DER','serialization.PublicFormat','serialization.PublicFormat.SubjectPublicKeyInfo','serialization.load_pem_public_key'},'cryptography.hazmat.primitives.asymmetric':{'ec','ec.SECP256R1','ec.ECDSA','ec.EllipticCurvePublicKey','ec.generate_private_key'}}
FOREIGN_IMPORTS['websockets.exceptions'].add('InvalidHandshake')
FOREIGN_IMPORTS['pathlib'].update(('PureWindowsPath','PurePosixPath'))
FOREIGN_IMPORTS['unicodedata']={'normalize'}
BUILTINS.add('frozenset')
FOREIGN_IMPORTS["http.client"]={"HTTPConnection","HTTPSConnection","HTTPResponse","HTTPException"}
from http import HTTPStatus as _CompilerHTTPStatus
HTTP_STATUS_VALUES={"HTTPStatus."+name:int(value) for name,value in _CompilerHTTPStatus.__members__.items()}
FOREIGN_IMPORTS["http"].update(HTTP_STATUS_VALUES)
from .service_http_source import WIRE_MODULE, WIRE
FOREIGN_IMPORTS[WIRE_MODULE]=set(WIRE)
FOREIGN_IMPORTS["socketserver"]={"ThreadingMixIn"}
FOREIGN_IMPORTS["wsgiref.simple_server"]={"make_server"}
from .service_private_https import PRIVATE_MODULE
FOREIGN_IMPORTS[PRIVATE_MODULE]={'open_route'}
FOREIGN_IMPORTS['ipaddress']={'ip_address'}
FOREIGN_IMPORTS['time'].add('time')
FOREIGN_IMPORTS['hashlib'].add('sha1')
FOREIGN_IMPORTS['eth_utils']={'keccak','to_checksum_address'}
FOREIGN_IMPORTS['eth_account']={'Account','Account.from_key','Account.sign_transaction'}
FOREIGN_IMPORTS['secrets'].update(('compare_digest','token_hex'))
FOREIGN_IMPORTS['contextlib'].add('contextmanager')
FOREIGN_IMPORTS['dataclasses'].update(('InitVar','fields','MISSING'))
FOREIGN_IMPORTS['functools']={'wraps'}
FOREIGN_IMPORTS['enum']={'Enum'}
FOREIGN_IMPORTS['types']={'MappingProxyType','UnionType'}
FOREIGN_IMPORTS['threading'].add('BoundedSemaphore')
FOREIGN_IMPORTS['abc']={'ABC','abstractmethod'}
FOREIGN_IMPORTS['collections.abc']={'Callable','Sequence','Mapping','Iterable'}
FOREIGN_IMPORTS['logging']={'getLogger'}
FOREIGN_IMPORTS['os'].update(('getpid','geteuid','chmod'))
FOREIGN_IMPORTS['platform']={'machine'}
FOREIGN_IMPORTS['importlib']={'import_module'}
FOREIGN_IMPORTS['random']={'Random','SystemRandom'}
FOREIGN_IMPORTS['decimal']={'Decimal','InvalidOperation','ROUND_HALF_EVEN','ROUND_CEILING'}
FOREIGN_IMPORTS['pathlib'].update(('Path.cwd','Path.home'))
FOREIGN_IMPORTS['os'].update(('pathsep','name','path.normcase','path.normpath','PathLike'))
FOREIGN_IMPORTS['sys'].update(('platform','maxsize','executable'))
FOREIGN_IMPORTS["socket"]={"timeout","SHUT_RD","SHUT_WR","SHUT_RDWR","create_connection"}
FOREIGN_IMPORTS.update({"urllib.error":{"HTTPError","URLError"},"urllib.request":{"Request","urlopen"},"urllib.parse":{"urlparse","urlsplit","parse_qs","quote","quote_plus","unquote","unquote_plus","urlencode"}})
from . import service_sqlite
FOREIGN_IMPORTS["sqlite3"]=service_sqlite.IMPORTS
FOREIGN_IMPORTS["uuid"]={"uuid4"}
FOREIGN_IMPORTS.update({"csv":{"reader","Error"},"html":{"escape"},
    "math":{"ceil","floor","isfinite","fsum"},"shlex":{"split","quote"},
    "binascii":{"Error","hexlify","unhexlify","b2a_hex","a2b_hex"},
    "struct":{"pack","unpack","error"}})
FOREIGN_IMPORTS['re'].update(('match','search','sub','split'))
# Runtime constants come from the target C headers, not the compiler host.
OS_CONSTANTS={'os':{'O_RDONLY','O_WRONLY','O_RDWR','O_CREAT','O_EXCL','O_TRUNC','O_APPEND','O_DIRECTORY','O_NOFOLLOW','O_CLOEXEC'},
    'errno':{'EADDRNOTAVAIL','ENOENT','EEXIST','EACCES','EPERM','EBADF','ENOTDIR','EISDIR','EINVAL','EINTR','ESRCH','EAGAIN'},
    'signal':{'SIGINT','SIGTERM'}}
FOREIGN_IMPORTS['os'].update(OS_CONSTANTS['os']|{'open','close','fdopen','fchmod','stat','lstat','unlink','path.exists','path.lexists','path.getsize','mkdir','link'})
FOREIGN_IMPORTS['errno']=OS_CONSTANTS['errno']
FOREIGN_IMPORTS['signal']=OS_CONSTANTS['signal']|{'signal'}
FOREIGN_IMPORTS['stat']={'S_ISDIR','S_ISREG','S_ISLNK','S_IMODE'}
FOREIGN_IMPORTS['tempfile'].update(('mkstemp','gettempdir'))
FOREIGN_IMPORTS['fcntl']={'flock','LOCK_EX','LOCK_UN'}
PSUTIL_ERRORS={'NoSuchProcess','AccessDenied','ZombieProcess'}
FOREIGN_IMPORTS['psutil']={'pid_exists','Process','STATUS_ZOMBIE'}|PSUTIL_ERRORS
PROCESS_CONSTANTS={'PIPE':-1,'STDOUT':-2,'DEVNULL':-3}
PROCESS_ERRORS={'SubprocessError','TimeoutExpired','CalledProcessError'}
FOREIGN_IMPORTS['subprocess']={'run','CompletedProcess','Popen'}|set(PROCESS_CONSTANTS)|PROCESS_ERRORS
TLS_CONSTANTS={'PROTOCOL_TLS_CLIENT':16,'PROTOCOL_TLS_SERVER':17,'TLSVersion.TLSv1_2':771,'TLSVersion.TLSv1_3':772,'CERT_NONE':0,'CERT_REQUIRED':2}
FOREIGN_IMPORTS['ssl']={'SSLContext','create_default_context','PEM_cert_to_DER_cert','TLSVersion','SSLError'}|set(TLS_CONSTANTS)
# Closed crypto subset. Static algorithm/format descriptors are never runtime
# strings; unadmitted algorithms and certificate extensions fail translation.
X509_MEMBERS={'Name','NameAttribute','CertificateBuilder','BasicConstraints','random_serial_number','load_pem_x509_certificate'}
FOREIGN_IMPORTS['cryptography']={'x509'}|{'x509.'+x for x in X509_MEMBERS}
FOREIGN_IMPORTS['cryptography.x509']=X509_MEMBERS
FOREIGN_IMPORTS['cryptography.x509.oid']={'NameOID','NameOID.COMMON_NAME'}
FOREIGN_IMPORTS['cryptography.hazmat.primitives.ciphers.aead']={'AESGCM'}
FOREIGN_IMPORTS['cryptography.exceptions'].add('InvalidTag')
FOREIGN_IMPORTS['cryptography.hazmat.primitives'].update({'serialization.load_pem_private_key','serialization.PrivateFormat','serialization.PrivateFormat.PKCS8','serialization.NoEncryption'})
FOREIGN_IMPORTS['cryptography.hazmat.primitives.asymmetric'].add('ec.EllipticCurvePrivateKey')
FOREIGN_IMPORTS['secrets'].add('token_bytes')
FOREIGN_IMPORTS['base64'].update({'b32encode','b32decode'})
FOREIGN_IMPORTS['contextvars']={'ContextVar','Context','copy_context'}
FOREIGN_IMPORTS['weakref']={'WeakValueDictionary','ref'}
ERRORS.add('LookupError')
# Shared common-library extensions; no runtime import or placeholder bindings.
FOREIGN_IMPORTS['copy']={'deepcopy'}
FOREIGN_IMPORTS['shutil']={'rmtree'}
# Canonical YAML data subset: safe loading only; unsupported syntax raises YAMLError.
FOREIGN_IMPORTS['yaml']={'safe_load','YAMLError'}
FOREIGN_IMPORTS['collections'].add('defaultdict')
FOREIGN_IMPORTS['os'].update(('environ.get','urandom'))
FOREIGN_IMPORTS['time'].add('perf_counter')
FOREIGN_IMPORTS['secrets'].update(('randbelow','choice'))
FOREIGN_IMPORTS['hmac'].add('compare_digest')
FOREIGN_IMPORTS['json'].add('dump')
FOREIGN_IMPORTS['traceback']={'format_exc'}


BINOPS = {ast.Add:'add',ast.Sub:'sub',ast.Mult:'mul',ast.Div:'join',ast.FloorDiv:'floordiv',ast.Mod:'mod',ast.LShift:'bit_left',ast.RShift:'bit_right',ast.BitAnd:'bit_and',ast.BitOr:'bit_or',ast.BitXor:'bit_xor'}
CMPOPS = {ast.Eq:'eq',ast.NotEq:'ne',ast.Lt:'lt',ast.LtE:'le',ast.Gt:'gt',ast.GtE:'ge',ast.Is:'is',ast.IsNot:'is',ast.In:'in',ast.NotIn:'in'}
METHODS = {'keys':([],{}),'values':([],{}),'discard':(['value'],{}),'split':(['sep','maxsplit'],{'sep':None,'maxsplit':-1}),'strip':([],{}),'lower':([],{}),'upper':([],{}),'startswith':(['prefix'],{}),'endswith':(['suffix'],{}),'get':(['key','default'],{'default':None}),'items':([],{}),'append':(['value'],{}),'index':(['value'],{}),'count':(['value'],{}),'add':(['value'],{}),'with_name':(['name'],{}),'read_text':(['encoding'],{'encoding':None}),'write_text':(['data','encoding'],{}),'mkdir':(['parents','exist_ok'],{'parents':False,'exist_ok':False}),'is_file':([],{}),'is_absolute':([],{}),'exists':([],{}),'replace':(['target'],{}),'read_bytes':([],{}),'unlink':(['missing_ok'],{'missing_ok':False}),'poll':([],{}),'kill':([],{}),'wait':(['timeout'],{'timeout':None})}


def mkname(name, store=False):return ast.Name(id=name,ctx=ast.Store() if store else ast.Load())
def const(x):return ast.Constant(value=x)
def literal_ast(x):
    if x is None or type(x) in (str,int,bool,float,complex):return const(x)
    if type(x) is list:return ast.List(elts=[literal_ast(v) for v in x],ctx=ast.Load())
    if type(x) is tuple:return ast.Tuple(elts=[literal_ast(v) for v in x],ctx=ast.Load())
    if type(x) is dict:return ast.Dict(keys=[literal_ast(k) for k in x],values=[literal_ast(v) for v in x.values()])
    raise ValueError('unsupported probe value')

@dataclass
class Scope:
    module: 'SourceModule'
    locals: set[str] = field(default_factory=set)
    globals: set[str] = field(default_factory=set)
    top: bool = False
    loop: int = 0
    init: bool = False
    active_error: str | None = None
    captures: set[str] = field(default_factory=set)
    lexical_parent: object = None
    capture_depth: dict[str,int] = field(default_factory=dict)
    nonlocals: set[str] = field(default_factory=set)
    local_imports: dict = field(default_factory=dict)
    fdb_callbacks: dict[str,int] = field(default_factory=dict)
    fdb_imports: set[str] = field(default_factory=set)
    def local(self,name):return not self.top and name in self.locals|self.captures and name not in self.globals

@dataclass
class SourceModule:
    name: str
    path: str
    tree: ast.Module
    imports: dict = field(default_factory=dict)
    functions: dict = field(default_factory=dict)
    classes: dict = field(default_factory=dict)
    base_classes: dict = field(default_factory=dict)
    mapping_delegates: dict = field(default_factory=dict)
    ordinary_slots: dict = field(default_factory=dict)
    dict_delegates: dict = field(default_factory=dict)
    http_kinds: dict = field(default_factory=dict)
    http11_classes: set = field(default_factory=set)
    properties: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    error_ctors: dict = field(default_factory=dict)
    error_validators: dict = field(default_factory=dict)
    error_field_helpers: dict = field(default_factory=dict)
    inherited_error_ctors: dict = field(default_factory=dict)
    record_errors: set = field(default_factory=set)
    slotted_records: set = field(default_factory=set)
    explicit_repr_records: set = field(default_factory=set)
    record_initvar_defaults: dict = field(default_factory=dict)
    mutable_records: set = field(default_factory=set)
    bindings: set = field(default_factory=set)
    initializers: list = field(default_factory=list)
    parents: list = field(default_factory=list)
    value_imports: set = field(default_factory=set)
    literal_defaults: dict = field(default_factory=dict)
    frozen_records: dict = field(default_factory=dict)
    enum_members: dict = field(default_factory=dict)
    record_init_params: dict = field(default_factory=dict)
    record_initvars: dict = field(default_factory=dict)
    classmethods: dict = field(default_factory=dict)
    static_methods: dict = field(default_factory=dict)
    class_constants: dict = field(default_factory=dict)
    abstract_methods: dict = field(default_factory=dict)
    callback_fields: dict = field(default_factory=dict)
    callable_aliases: set = field(default_factory=set)
    protocols: set = field(default_factory=set)
    deferred_module_hook: bool = False
    value_library: object = None
    source_text_sha256: str = ""

class Compiler:
    def __init__(self, source, filename, *, module_name=None, project_root=None, without_temporal=False, progress=None, share_helpers=True, named_module_probe=False):
        self.progress=progress
        self.named_module_probe=bool(named_module_probe)
        if self.named_module_probe and not project_root:raise ValueError("named module probe requires a project")
        self.share_helpers=share_helpers
        self.helper_sharing=None
        self.filename=filename;self.project_root=Path(project_root).resolve() if project_root else None
        self.without_temporal=bool(without_temporal)
        if self.without_temporal and (not self.project_root or filename.replace('\\','/')!='main_computer/stable_hub.py'):raise ValueError('Temporal exclusion restricted to Stable Hub entry')
        self.early_parents=set();self.partial_imports=[];self.generator_targets=[];self.generator_runtime=False;self.runtime_import_nodes={};self.lazy_modules=set();self.runtime_module_objects=False
        self.defs=[];self.serial=0;self.modules={};self.loading=set();self.compiled=set();self.parents={};self.scope='';self.integer_runtime=False;self.value_library=None;self.stateful_decimal=False;self.thread_targets={};self.thread_runtime=False;self.join_runtime=False;self.queue_poll_runtime=False;self.callbacks={};self.wraps_decorators={};self.callback_targets={};self.callback_signatures={};self.callback_packed=False;self.callback_calls=set();self.callback_threads=set();self.ws_runtime=False;self.bound_ws_callbacks=set();self.fdb_runtime=False;self.fdb_transaction_runtime=False;self.fdb_decorator_receivers={};self.wait_runtime=False;self.service_entry=False;self.http_runtime=False;self.http_linked_runtime=False
        name=module_name or filename.replace('\\','/').removesuffix('.py').replace('/','.').removesuffix('.__init__')
        if self.project_root:
            self.ensure_parents(name)
            if name in self.modules:
                # Executing an entry that its own package already imported as a
                # named module needs distinct __main__ identity (runpy).
                if not self.named_module_probe:raise TranslationError('service objects: entry preloaded by package requires separate __main__ identity',source=filename)
        self.module=self.add_module(name,filename,source)
        if self.project_root:self.load_parents(self.module)
    def phase(self, name, **details):
        if self.progress is not None:self.progress(name, **details)
    def fail(self,n,msg,mod=None):
        owner=mod or getattr(self,'current',None) or getattr(self,'module',None)
        raise TranslationError('service objects: '+msg,n,owner.path if owner else self.filename)
    def fresh(self,prefix='t'):
        self.serial+=1;return prefix+str(self.serial)
    def label(self,mod,name):return 'SOF.f'+hashlib.sha256((mod.name+':'+name).encode()).hexdigest()[:20]
    def fn(self,typ,args,body,name=None):
        name=name or 'SOG.'+self.fresh('f')
        params=', '.join('+'+a+': String' if isinstance(a,str) else ('+' if a[2] else '')+a[0]+': '+a[1] for a in args)
        self.defs.append('def '+name+'('+params+') -> IO('+typ+'):\n'+'\n'.join('  '+line for line in body));return name
    @staticmethod
    def indent(lines,n=2):return [' '*n+s for s in lines]
    @staticmethod
    def call(name,*args):return name+'('+','.join(args)+')'
    @staticmethod
    def pure(typ,value):return 'IO.pure('+typ+','+value+')'
    def raw(self,command,args=()):
        if self.stateful_decimal and command in ('lt','le','gt','ge','eq','ne'):
            return self.call('SODec.compare',str(('lt','le','gt','ge','eq','ne').index(command)),text(command),*args)
        if self.stateful_decimal and command=='int':return self.call('SODec.int',*args)
        if command in ('add','sub','mul','floordiv','mod','neg','lt','le','gt','ge','max','min'):
            self.integer_runtime=True
            if command=='neg':return self.call('SOInt.neg',*args)
            return self.call('SOInt.binary',str(('add','sub','mul','floordiv','mod','lt','le','gt','ge','max','min').index(command)),text(command),*args)
        return 'Service.raw('+text(command)+','+(' ++ "," ++ '.join(args) if args else '""')+')'
    def rawtext(self,command,value):return 'Service.raw('+text(command)+','+text(value)+')'
    def do(self,typ,binds,last):return ['do IO<'+typ+'>:',*[f'  +{v} : {t} <- {x}' for v,t,x in binds],*self.indent(last)]
    def add_module(self,name,path,source):
        if name in self.modules:
            existing=self.modules[name]
            if existing.source_text_sha256!=hashlib.sha256(source.encode("utf-8")).hexdigest():
                raise TranslationError('service objects: conflicting source for module identity '+name,source=path)
            return existing
        tree=ast.parse(source,filename=path);compile(source,path,'exec')
        from .service_http_source import lower as lower_http
        tree=lower_http(tree,path,linked=self.project_root is not None)
        from .service_private_https import lower as lower_private_https
        tree=lower_private_https(tree,path,source)
        from .service_redirect_policy import lower as lower_redirect_policy
        tree=lower_redirect_policy(tree,path,source)
        if self.without_temporal:
            from .service_optional_temporal import lower as lower_optional_temporal
            tree=lower_optional_temporal(tree,path,source)
        # The native service backend targets Linux ELF, independently of the
        # controller's OS. Keep target specialization before eager linkage.
        from .service_target_platform import lower as lower_platform
        tree=lower_platform(tree,self.project_root)
        platform_omitted=getattr(tree,"_so_platform_omitted",set())
        from .service_tcp_linked import lower as lower_tcp
        tree=lower_tcp(tree,path,linked=self.project_root is not None)
        from .service_wsgi_linked import lower as lower_wsgi
        tree=lower_wsgi(tree,path,linked=self.project_root is not None)
        from .service_atomic_wrapper import lower as lower_atomic_wrapper
        tree=lower_atomic_wrapper(tree,path)
        from .object_normalization import normalize
        try:tree=normalize(copy.deepcopy(tree),path,preserve_single_inheritance=self.project_root is not None)
        except TranslationError:pass  # unsupported specialization remains on the strict original path
        if any(isinstance(x,ast.AsyncFunctionDef) for x in tree.body):
            from .scopes_async import ScopeAsyncPass
            tree=ScopeAsyncPass(path)._pure_async(tree)
        tree._so_platform_omitted=platform_omitted
        mod=SourceModule(name,path,tree,source_text_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest());self.modules[name]=mod;self.loading.add(name)
        self.parents.update({c:n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)})
        try:self.scan(mod)
        finally:self.loading.remove(name)
        return mod
    def local_module(self,name,mod,n):
        if not self.project_root:return None
        if not all(x.isidentifier() for x in name.split('.')):self.fail(n,'invalid local import',mod)
        base=self.project_root.joinpath(*name.split('.'));p=base/'__init__.py' if (base/'__init__.py').is_file() else base.with_suffix('.py')
        if not p.is_file():return None
        if not p.resolve().is_relative_to(self.project_root):self.fail(n,'module outside source root',mod)
        source=p.read_text(encoding='utf-8-sig');path=p.relative_to(self.project_root).as_posix()
        self.ensure_parents(name)
        if name in self.modules:local=self.modules[name]
        elif self.closed_decimal_library(source):
            local=self.add_value_library(name,path,source)
        else:local=self.add_module(name,path,source)
        self.load_parents(local)
        return local
    @staticmethod
    def closed_decimal_library(source):
        tree=ast.parse(source)
        if not any(isinstance(n,ast.ImportFrom) and n.module=='decimal' and not n.level for n in tree.body):return False
        # The immutable compiler can represent only closed value code. A
        # stateful module importing Decimal is not itself a value library.
        return all(not isinstance(n,(ast.Import,ast.ImportFrom)) or isinstance(n,ast.ImportFrom) and not n.level and n.module in ('decimal','typing','__future__') or isinstance(n,ast.Import) and all(a.name=='re' for a in n.names) for n in tree.body)
    def add_value_library(self,name,path,source):
        # Closed Decimal libraries already have a certified immutable compiler.
        # Link its emitted declarations, not a second Decimal implementation.
        # Scalar values only cross the ABI; references/containers cannot escape.
        from .value_module import Compiler as ValueCompiler
        if self.value_library is not None:self.fail(None,'multiple immutable value-library namespaces not linked')
        compiler=ValueCompiler(source,path);code=compiler.compile(cases=[])
        if not compiler.decimal:self.fail(None,'expected closed Decimal library')
        mod=SourceModule(name,path,compiler.tree,functions=dict(compiler.functions),bindings=set(compiler.functions),value_library=compiler,source_text_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest())
        # The immutable compiler already evaluates scalar declarations. Link
        # their exact values through ordinary module initialization/snapshots;
        # do not expose container globals or interpreter-only objects.
        for st in compiler.tree.body:
            if isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],ast.Name):
                key=st.targets[0].id
                if key in compiler.static and type(compiler.static[key]) in (str,int,bool,type(None)):
                    value=ast.copy_location(const(compiler.static[key]),st.value)
                    mod.bindings.add(key);mod.literal_defaults[key]=value
                    mod.initializers.append(('stmt',ast.copy_location(ast.Assign(targets=[mkname(key,True)],value=value),st),None))
        self.modules[name]=mod;self.value_library=(mod,code);self.integer_runtime=True
        return mod
    def ensure_parents(self,name):
        parts=name.split('.')
        for i in range(1,len(parts)):
            parent='.'.join(parts[:i]);q=self.project_root.joinpath(*parts[:i],'__init__.py')
            if q.is_file() and parent not in self.modules:
                self.add_module(parent,q.relative_to(self.project_root).as_posix(),q.read_text(encoding='utf-8-sig'))
    def load_parents(self,mod):
        # Empty or executable package initializers run once, outermost first.
        parts=mod.name.split('.')
        for i in range(1,len(parts)):
            parent='.'.join(parts[:i]);q=self.project_root.joinpath(*parts[:i],'__init__.py')
            if not q.is_file():continue
            dep=self.add_module(parent,q.relative_to(self.project_root).as_posix(),q.read_text(encoding='utf-8-sig'))
            if parent in self.loading:
                # A package is allowed to import a descendant before finishing.
                # At execution the child must not mark itself initialized until
                # parent initialization has been entered (or completed).
                self.early_parents.add(mod.name)
            if dep.name not in mod.parents:mod.parents.append(dep.name)
    def bind(self,mod,name,value,n):
        if name in mod.bindings or name in BUILTINS or name in ERRORS or name.startswith('__so_'):self.fail(n,'duplicate or reserved module binding '+name,mod)
        mod.bindings.add(name);return value
    def scan(self,mod):
        future=any(isinstance(n,ast.ImportFrom) and n.module=='__future__' and all(a.name=='annotations' for a in n.names) for n in mod.tree.body)
        for n in mod.tree.body:
            if isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and type(n.value.value) is str or isinstance(n,ast.Pass):continue
            if isinstance(n,ast.ImportFrom) and n.module=='__future__' and not n.level and all(a.name=='annotations' and not a.asname for a in n.names):continue
            if isinstance(n,(ast.Import,ast.ImportFrom)):
                if isinstance(n,ast.Import):rows=[(a.name,None,a.asname or a.name.split('.')[0],a.asname is None and '.' in a.name) for a in n.names]
                else:
                    base=n.module or ''
                    if n.level:
                        pkg=mod.name if mod.path.endswith('/__init__.py') else mod.name.rpartition('.')[0];parts=pkg.split('.') if pkg else []
                        if n.level>len(parts):self.fail(n,'relative import escapes package',mod)
                        base='.'.join(parts[:len(parts)-n.level+1]+([base] if base else []))
                    rows=[(base,a.name,a.asname or a.name,False) for a in n.names]
                for module,member,name,unaliased_dotted in rows:
                    local=self.local_module(module,mod,n)
                    if local:
                        if member in getattr(local.tree,'_so_platform_omitted',set()):self.fail(n,'Windows-only export unavailable on Linux target: '+module+'.'+member,mod)
                        if member is None:
                            if '.' in module and name==module.split('.')[0]:
                                top=module.split('.')[0]
                                if top not in self.modules:self.fail(n,'implicit namespace package not linked',mod)
                                binding=('local_namespace',top,module)
                            else:binding=('local_module',local.name)
                        elif member not in local.bindings and local.path.endswith('/__init__.py'):
                            child=self.local_module(module+'.'+member,mod,n)
                            if child is None:self.fail(n,'unbound local export '+module+'.'+member,mod)
                            local=child;binding=('local_module',child.name)
                        else:
                            if member not in local.bindings:self.fail(n,'unbound local export '+module+'.'+member,mod)
                            if member in local.functions or member in local.classes:
                                if member=='__getattr__' and local.deferred_module_hook:self.fail(n,'deferred module hook cannot be imported',mod)
                                binding=('local_export',local.name,member)
                            elif member in local.protocols:
                                binding=('type_only',local.name,member)
                            elif member in local.errors:
                                binding=('source_error',local.name,member)
                            elif member in local.imports and member not in local.value_imports:
                                # Immutable static binding identity is preserved
                                # across re-exports; value imports use snapshots.
                                binding=local.imports[member]
                            else:
                                binding=('value_import',local.name,member)
                                mod.value_imports.add(name)
                        if local.name in self.loading:
                            self.partial_imports.append((mod.name,local.name,member))
                        mod.initializers.append(('import',local.name,n))
                        if binding[0]=='value_import':mod.initializers.append(('snapshot',(local.name,member,name),n))
                    else:
                        if module not in FOREIGN_IMPORTS or member and FOREIGN_IMPORTS[module] is not None and member not in FOREIGN_IMPORTS[module]:self.fail(n,'native foreign binding unavailable: '+module+('.'+member if member else ''),mod)
                        if module=='decimal':self.stateful_decimal=True;self.integer_runtime=True
                        if module=='typing' and not future:self.fail(n,'typing import needs postponed annotations',mod)
                        if unaliased_dotted:
                            # Python binds the root package, not the leaf module.
                            # Only explicitly imported, reviewed children are linked.
                            # Repeated sibling imports extend the same static namespace.
                            previous=mod.imports.get(name)
                            if previous and previous[:2]==('foreign_namespace',name):
                                mod.imports[name]=('foreign_namespace',name,tuple(sorted(set(previous[2])|{module})))
                                continue
                            binding=('foreign_namespace',name,(module,))
                        else:binding=('foreign',module,member)
                    mod.imports[name]=self.bind(mod,name,binding,n)
                continue
            if isinstance(n,ast.FunctionDef):
                self.bind(mod,n.name,None,n);self.prepare_contextmanager(mod,n);self.signature(n,mod);mod.functions[n.name]=n
                if n.name=='__getattr__' and mod.path.endswith('/__init__.py'):
                    # Module attribute lookup is closed-world. Retain the hook
                    # in the source inventory, but do not emit an uncalled lazy
                    # import hook. Any attempt to access it or an unresolved
                    # module attribute is rejected below.
                    mod.deferred_module_hook=True
                continue
            if isinstance(n,ast.ClassDef):
                self.bind(mod,n.name,None,n)
                if len(n.bases)==1 and self.lookup_binding(n.bases[0],Scope(mod,top=True))==('foreign','enum','Enum'):
                    if n.decorator_list or n.keywords:self.fail(n,'custom enum metaclass or decorator not admitted',mod)
                    members={}
                    for st in n.body:
                        if isinstance(st,ast.Pass) or isinstance(st,ast.Expr) and isinstance(st.value,ast.Constant) and type(st.value.value) is str:continue
                        if not (isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],ast.Name) and not st.targets[0].id.startswith('_') and isinstance(st.value,ast.Constant) and type(st.value.value) in (str,int,bool,type(None))):self.fail(st,'enum requires literal scalar members; custom enum protocol not linked',mod)
                        name=st.targets[0].id
                        if name in members or name in ('name','value'):self.fail(st,'reserved or repeated enum member',mod)
                        members[name]=st.value
                    if not members:self.fail(n,'empty enum extension domain not linked',mod)
                    mod.enum_members[n.name]=members;mod.classes[n.name]={};mod.initializers.append(('enum_declare',(n.name,members),None));continue
                if n.decorator_list:
                    self.prepare_frozen_record(mod,n,future)
                if n.decorator_list or n.keywords:self.fail(n,'decorated class/metaclass needs runtime class construction',mod)
                if n.name not in mod.record_errors and len(n.bases)==1 and isinstance(n.bases[0],ast.Name) and n.bases[0].id in ERRORS|set(mod.errors):
                    body=[x for x in n.body if not (isinstance(x,ast.Pass) or isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and type(x.value.value) is str)]
                    base=n.bases[0].id
                    if base in mod.record_errors:self.fail(n,"inherited record exception constructor not linked",mod)
                    if base in mod.error_ctors:
                        if body:self.fail(n,"overridden inherited custom exception constructor not linked",mod)
                        # Reuse the declaration-time signature, defaults and fields.
                        # Keep the subclass name for the native exception carrier;
                        # guarded constructors call the original validator once.
                        mod.error_ctors[n.name]=mod.error_ctors[base]
                        mod.inherited_error_ctors[n.name]=mod.inherited_error_ctors.get(base,base)
                    elif body:self.prepare_error_constructor(mod,n,body)
                    mod.errors[n.name]=n.bases[0].id;continue
                if len(n.bases)==1 and self.lookup_binding(n.bases[0],Scope(mod,top=True))==('foreign','typing','Protocol'):
                    if not future or any(not (isinstance(st,ast.FunctionDef) and not st.decorator_list and len(st.body)==1 and isinstance(st.body[0],ast.Expr) and isinstance(st.body[0].value,ast.Constant) and st.body[0].value.value is Ellipsis or isinstance(st,ast.Expr) and isinstance(st.value,ast.Constant) and type(st.value.value) is str or isinstance(st,ast.Pass) or isinstance(st,ast.AnnAssign) and isinstance(st.target,ast.Name) and st.simple==1 and st.value is None) for st in n.body):self.fail(n,'only annotation-only Protocol declarations supported',mod)
                    mod.protocols.add(n.name);mod.imports[n.name]=('type_only',mod.name,n.name);continue
                from .service_wsgi_linked import prepare_mixin
                prepare_mixin(self,mod,n,Scope(mod,top=True))
                from .service_mapping_protocol import prepare as prepare_mapping, prepare_dict
                mapping=prepare_mapping(self,mod,n,Scope(mod,top=True))
                if mapping:mod.mapping_delegates[n.name]=mapping
                dict_delegate=prepare_dict(self,mod,n,Scope(mod,top=True))
                if dict_delegate:mod.dict_delegates[n.name]=dict_delegate
                abc_root=len(n.bases)==1 and self.lookup_binding(n.bases[0],Scope(mod,top=True))==('foreign','abc','ABC')
                if n.bases and not abc_root and not mapping and not dict_delegate and n.name not in mod.record_errors:
                    # Single inheritance in the linked project retains the
                    # defining module and exact runtime receiver identity.
                    if len(n.bases)!=1 or not self.project_root:self.fail(n,'class inheritance not lowered',mod)
                    base=self.lookup_binding(n.bases[0],Scope(mod,top=True))
                    if not base or base[0] not in ('class','local_export') or base[2] not in self.modules[base[1]].classes:self.fail(n,'base must be a previously resolved ordinary source class',mod)
                    bm=self.modules[base[1]];bc=base[2]
                    if bc in bm.enum_members:self.fail(n,'enum inheritance outside literal declaration domain',mod)
                    if bc in bm.mapping_delegates or bc in bm.dict_delegates:self.fail(n,'derived Mapping delegation not linked',mod)
                    if bc in bm.ordinary_slots:self.fail(n,'inheritance from ordinary slotted class not linked',mod)
                    if bc in bm.frozen_records or (bm.classmethods.get(bc) and bm is not mod) or any(m.startswith('_py12_super_') for m in bm.classes[bc]):self.fail(n,'specialized record/C3/classmethod inheritance not linked',mod)
                    mod.base_classes[n.name]=(bm.name,bc)
                http_kind=getattr(n,'_so_http_kind',None)
                if n.name in mod.base_classes:
                    bm,bc=mod.base_classes[n.name]
                    http_kind=self.modules[bm].http_kinds.get(bc)
                if http_kind:mod.http_kinds[n.name]=http_kind
                if http_kind and not getattr(n,'_so_http_kind',None):
                    from .service_http_linked import UNLINKED_HANDLER, UNLINKED_SERVER
                    unsupported=UNLINKED_HANDLER if http_kind=='handler' else UNLINKED_SERVER
                    if http_kind=='tcp_handler':unsupported={'__init__'}
                    if http_kind=='tcp_server':unsupported=UNLINKED_SERVER|{'process_request','process_request_thread','finish_request','shutdown_request','close_request','serve_forever','shutdown','server_close'}
                    if http_kind=='wsgi_server':
                        unsupported=(UNLINKED_SERVER-{'server_bind'})|{'__init__','process_request_thread','finish_request','shutdown_request','close_request'}
                    for method in n.body:
                        if isinstance(method,ast.FunctionDef) and (method.name in unsupported or method.name.startswith('_native_') or http_kind=='wsgi_server' and method.name.startswith('_wsgi_')) and not (method.name=='log_message' and getattr(method,'_so_http_log_linked',False)):self.fail(method,'HTTP lifecycle override not linked: '+method.name,mod)
                methods={};properties={};constants=dict(mod.class_constants.get(n.name,{}));abstract=set()
                if n.name in mod.base_classes:
                    bm,bc=mod.base_classes[n.name];abstract.update(self.modules[bm].abstract_methods.get(bc,set()))
                for m in n.body:
                    if isinstance(m,ast.FunctionDef):
                        if m.name in methods or m.name in properties or m.name in constants or m.name in mod.classmethods.get(n.name,{}) or m.name in mod.static_methods.get(n.name,{}) or m.name.startswith('__') and m.name not in ('__init__','__enter__','__exit__') and not (m.name=='__post_init__' and n.name in mod.frozen_records or m.name=='__str__' and n.name in mod.record_errors or m.name=='__repr__' and n.name in mod.explicit_repr_records or mapping and m.name in ('__getitem__','__iter__','__len__','__repr__','__hash__') or dict_delegate and m.name in ('__iter__','__len__')):self.fail(m,'dynamic method protocol not lowered',mod)
                        if m.name in ('__enter__','__exit__'):
                            from .service_object_context import validate_method
                            validate_method(self,mod,m)
                        is_abstract=len(m.decorator_list)==1 and self.lookup_binding(m.decorator_list[0],Scope(mod,top=True))==('foreign','abc','abstractmethod')
                        if is_abstract:
                            if not (abc_root or n.name in mod.base_classes and bc in self.modules[bm].abstract_methods):self.fail(m,'abstractmethod requires linked ABC domain',mod)
                            if m.name=='__init__':self.fail(m,'abstract constructor not linked',mod)
                            abstract.add(m.name);m.decorator_list=[]
                        else:abstract.discard(m.name)
                        if len(m.decorator_list)==1 and isinstance(m.decorator_list[0],ast.Name) and m.decorator_list[0].id=='staticmethod':
                            methods[m.name]=self.prepare_staticmethod(mod,n,m)
                            continue
                        if len(m.decorator_list)==1 and isinstance(m.decorator_list[0],ast.Name) and m.decorator_list[0].id=='classmethod':
                            self.prepare_classmethod(mod,n,m)
                            continue
                        getter=len(m.decorator_list)==1 and isinstance(m.decorator_list[0],ast.Name) and m.decorator_list[0].id=='property'
                        if getter:
                            if m.name=='__init__' or len(m.args.args)!=1 or m.args.posonlyargs or m.args.kwonlyargs or m.args.defaults or m.args.vararg or m.args.kwarg:self.fail(m,'property requires a simple instance getter',mod)
                            if any(isinstance(x,ast.Name) and x.id=='property' and isinstance(x.ctx,(ast.Store,ast.Del)) or isinstance(x,ast.arg) and x.arg=='property' or isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name=='property' or isinstance(x,ast.alias) and (x.asname or x.name.split('.')[0])=='property' for x in ast.walk(mod.tree)):self.fail(m,'shadowed property constructor',mod)
                            m.decorator_list=[]
                        if m.name=='__init__' and n.name in mod.base_classes and m.args.vararg and m.args.kwarg:
                            self.forwarding_ctor(mod,n,m)
                        self.prepare_contextmanager(mod,m)
                        self.signature(m,mod)
                        if m.name=='__init__' and any(isinstance(t,ast.Return) and t.value is not None and not (isinstance(t.value,ast.Constant) and t.value.value is None) for t in ast.walk(m)):self.fail(m,'constructor must return None',mod)
                        if not (m.args.posonlyargs or m.args.args) or (m.args.posonlyargs or m.args.args)[0].arg!='self':self.fail(m,'instance method needs self',mod)
                        (properties if getter else methods)[m.name]=m
                    elif (mapping or dict_delegate) and isinstance(m,ast.Assign) and len(m.targets)==1 and isinstance(m.targets[0],ast.Name) and m.targets[0].id=='__slots__':continue
                    elif isinstance(m,ast.Assign) and len(m.targets)==1 and isinstance(m.targets[0],ast.Name) and m.targets[0].id=='__slots__':
                        if n.bases or http_kind or n.name in mod.frozen_records or n.name in mod.ordinary_slots:self.fail(m,'ordinary slots require a base-free source class',mod)
                        values=m.value.elts if isinstance(m.value,(ast.Tuple,ast.List)) else [m.value]
                        if not all(isinstance(v,ast.Constant) and type(v.value) is str and v.value.isascii() and v.value.isidentifier() and not v.value.startswith('__') and len(v.value)<=200 for v in values):self.fail(m,'slots require literal ordinary identifiers without mangling or special descriptors',mod)
                        names=tuple(v.value for v in values)
                        if len(set(names))!=len(names):self.fail(m,'duplicate ordinary slot',mod)
                        mod.ordinary_slots[n.name]=names;continue
                    elif http_kind and isinstance(m,ast.Assign) and len(m.targets)==1 and isinstance(m.targets[0],ast.Name) and isinstance(m.value,ast.Constant) and ((http_kind=='server' and m.targets[0].id=='daemon_threads' and m.value.value is True) or (http_kind=='handler' and m.targets[0].id=='protocol_version' and m.value.value=='HTTP/1.1')):continue
                    elif n.name not in mod.frozen_records and isinstance(m,ast.Assign) and len(m.targets)==1 and isinstance(m.targets[0],ast.Name) and (not http_kind or http_kind in ('server','wsgi_server','tcp_server') or http_kind=='handler' and m.targets[0].id in ('server_version','sys_version') and isinstance(m.value,ast.Constant) and type(m.value.value) is str and m.value.value.isascii() and all(32<=ord(ch)<127 for ch in m.value.value)):
                        from .project import literal
                        field_name=m.targets[0].id;value=literal(m.value)
                        if http_kind=='tcp_server':
                            from socketserver import ThreadingTCPServer
                            if hasattr(ThreadingTCPServer,field_name) and not (field_name in ('daemon_threads','allow_reuse_address','allow_reuse_port','block_on_close') and isinstance(m.value,ast.Constant) and type(m.value.value) is bool and (field_name!='allow_reuse_port' or not m.value.value)):self.fail(m,'TCP server configuration not linked',mod)
                        if http_kind in ('server','wsgi_server'):
                            from http.server import ThreadingHTTPServer
                            if field_name=='_wsgi_multithread' and http_kind=='wsgi_server' and not (getattr(n,'_so_http_kind',None) or getattr(n,'_so_wsgi_mixin',False)):
                                self.fail(m,'WSGI concurrency configuration is compiler-owned',mod)
                            wsgi_flag=http_kind=='wsgi_server' and field_name in ('daemon_threads','block_on_close') and getattr(n,'_so_wsgi_mixin',False) and isinstance(m.value,ast.Constant) and m.value.value is (field_name=='daemon_threads')
                            if hasattr(ThreadingHTTPServer,field_name) and not wsgi_flag and not (isinstance(m.value,ast.Constant) and (field_name=='allow_reuse_address' and type(m.value.value) is bool or field_name=='allow_reuse_port' and m.value.value is False)):
                                self.fail(m,'HTTP server configuration not linked: '+field_name,mod)
                        if value is None and isinstance(m.value,ast.Constant) and type(m.value.value) is float and math.isfinite(m.value.value):value=m.value
                        if value is None and not http_kind:
                            self.declaration_class_scope(m.value,n,m,mod)
                            if self.declaration_value(m.value,mod):
                                self.validate_eager_import_reads(m.value,mod)
                                value=m.value
                        if value is None or field_name.startswith('__') or field_name in constants or field_name in methods or field_name in properties or field_name in mod.classmethods.get(n.name,{}) or field_name in abstract:self.fail(m,'class attribute needs a unique immutable scalar declaration',mod)
                        constants[field_name]=value
                        mod.initializers.append(('class_constant',(n.name,field_name,value),None))
                    elif isinstance(m,ast.AnnAssign) and isinstance(m.target,ast.Name) and m.value is None and (future or isinstance(m.annotation,ast.Name) and m.annotation.id in ('int','str','bool','list','dict','tuple','set')):continue
                    elif isinstance(m,ast.Pass) or isinstance(m,ast.Expr) and isinstance(m.value,ast.Constant) and type(m.value.value) is str:continue
                    else:self.fail(m,'executable class body not lowered',mod)
                if n.name in mod.base_classes:
                    bm,bc=mod.base_classes[n.name]
                    if mod.classmethods.get(n.name):self.fail(n,'inherited classmethod descriptors not linked',mod)
                    for member,original in self.modules[bm].classmethods.get(bc,{}).items():
                        if bm!=mod.name or member in methods or member in properties or member in constants or member in abstract:
                            self.fail(n,'inherited classmethod descriptor conflict not linked',mod)
                        inherited=copy.deepcopy(original)
                        for node in ast.walk(inherited):
                            if getattr(node,'_so_class_constructor_receiver',False):node.id=n.name
                        self.parents.update({child:parent for parent in ast.walk(inherited) for child in ast.iter_child_nodes(parent)})
                        mod.classmethods.setdefault(n.name,{})[member]=inherited
                    for field_name in constants:
                        if self.method_owner(self.modules[bm],bc,field_name) or self.method_owner(self.modules[bm],bc,field_name,property_=True):self.fail(n,'class constant shadows inherited descriptor',mod)
                    for name in methods:
                        if self.method_owner(self.modules[bm],bc,name,property_=True):self.fail(n,'method overrides inherited property',mod)
                    for name in properties:
                        if self.method_owner(self.modules[bm],bc,name):self.fail(n,'property overrides inherited method',mod)
                if http_kind=='handler' and not getattr(n,'_so_http_kind',None):
                    # Do not silently promote an HTTP/1.0 handler to 1.1.
                    explicit=any(isinstance(m,ast.Assign) and len(m.targets)==1 and isinstance(m.targets[0],ast.Name) and m.targets[0].id=='protocol_version' and isinstance(m.value,ast.Constant) and m.value.value=='HTTP/1.1' for m in n.body)
                    parent=mod.base_classes.get(n.name)
                    inherited=bool(parent and parent[1] in self.modules[parent[0]].http11_classes)
                    if not (explicit or inherited):self.fail(n,'linked HTTP handler requires explicit HTTP/1.1',mod)
                    mod.http11_classes.add(n.name)
                    if '__init__' in methods:self.fail(n,'custom handler constructor not linked',mod)
                if n.name in mod.ordinary_slots and set(mod.ordinary_slots[n.name]) & (set(methods)|set(properties)|set(constants)|set(mod.classmethods.get(n.name,{}))|set(mod.static_methods.get(n.name,{}))):self.fail(n,'slot conflicts with class member',mod)
                mod.classes[n.name]=methods;mod.properties[n.name]=properties
                if constants:mod.class_constants[n.name]=constants
                if abc_root or n.name in mod.base_classes and bc in self.modules[bm].abstract_methods:mod.abstract_methods[n.name]=abstract
                # A source-declared Callable field is a callable-valued slot,
                # not a foreign transport method. Do not guess from its name.
                ctor=methods.get('__init__')
                if ctor:
                    def callable_annotation(annotation):
                        if isinstance(annotation,ast.BinOp) and isinstance(annotation.op,ast.BitOr):
                            if isinstance(annotation.left,ast.Constant) and annotation.left.value is None:return callable_annotation(annotation.right)
                            if isinstance(annotation.right,ast.Constant) and annotation.right.value is None:return callable_annotation(annotation.left)
                            return False
                        if isinstance(annotation,ast.Subscript):annotation=annotation.value
                        ref=self.lookup_binding(annotation,Scope(mod,top=True))
                        return ref in (('foreign','typing','Callable'),('foreign','collections.abc','Callable')) or bool(ref and ref[0]=='type_only' and ref[2] in self.modules[ref[1]].callable_aliases)
                    params={a.arg for a in [*ctor.args.posonlyargs,*ctor.args.args,*ctor.args.kwonlyargs] if callable_annotation(a.annotation)}
                    params.update(k for k,v in self.params(ctor)[1].items() if getattr(v,'_so_callable_default',False))
                    fields=set()
                    ctor_params={a.arg for a in [*ctor.args.posonlyargs,*ctor.args.args,*ctor.args.kwonlyargs]}-{'self'}
                    direct_calls={x.func.attr for f in methods.values() for x in self.own_nodes(f) if isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute) and isinstance(x.func.value,ast.Name) and x.func.value.id=='self'}
                    for st in ctor.body:
                        if not (isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],ast.Attribute) and isinstance(st.targets[0].value,ast.Name) and st.targets[0].value.id=='self'):continue
                        value=st.value
                        attr=st.targets[0].attr
                        if isinstance(value,ast.Name) and (value.id in params or value.id in ctor_params and attr in direct_calls):fields.add(attr)
                        elif isinstance(value,ast.Constant) and value.value is None and attr in direct_calls and attr not in methods and attr not in properties and attr not in constants:fields.add(attr)
                        elif isinstance(value,ast.BoolOp) and isinstance(value.op,ast.Or) and len(value.values)==2:
                            first,last=value.values
                            if isinstance(first,ast.Name) and first.id in ctor_params and attr in direct_calls and isinstance(last,ast.Lambda):fields.add(attr)
                            if isinstance(first,ast.Name) and first.id in params and isinstance(last,ast.Attribute) and isinstance(last.value,ast.Name) and last.value.id=='self' and last.attr in methods and last.attr!='__init__' and last.attr not in mod.static_methods.get(n.name,{}) and not getattr(methods[last.attr],'_so_contextmanager_yield',None):
                                fields.add(st.targets[0].attr);last._so_callback_default=True
                    if getattr(n,"_so_http_kind",None) in ("server","tcp_server"):fields.add("_native_handler_factory")
                    if getattr(n,"_so_http_kind",None)=="wsgi_server":fields.add("_wsgi_application")
                    mod.callback_fields[n.name]=fields
                if n.name in mod.frozen_records:
                    for declaration in n.body:
                        if not isinstance(declaration,ast.AnnAssign) or not isinstance(declaration.target,ast.Name):continue
                        annotation=declaration.annotation
                        if isinstance(annotation,ast.BinOp) and isinstance(annotation.op,ast.BitOr):
                            if isinstance(annotation.right,ast.Constant) and annotation.right.value is None:annotation=annotation.left
                            elif isinstance(annotation.left,ast.Constant) and annotation.left.value is None:annotation=annotation.right
                        if isinstance(annotation,ast.Subscript):annotation=annotation.value
                        if self.lookup_binding(annotation,Scope(mod,top=True)) in (('foreign','typing','Callable'),('foreign','collections.abc','Callable')) and declaration.target.id in mod.frozen_records[n.name][0]:
                            mod.callback_fields.setdefault(n.name,set()).add(declaration.target.id)
                continue
            if isinstance(n,(ast.Assign,ast.AnnAssign)):
                targets=n.targets if isinstance(n,ast.Assign) else [n.target]
                if len(targets)!=1 or not isinstance(targets[0],ast.Name) or n.value is None:self.fail(n,'module initialization needs single binding',mod)
                self.bind(mod,targets[0].id,None,n)
                # Callable aliases, like Literal aliases, remain type-only
                # in postponed-annotation code. Runtime uses are rejected.
                if future and isinstance(n.value,ast.Subscript) and self.lookup_binding(n.value.value,Scope(mod,top=True)) in (('foreign','typing','Callable'),('foreign','collections.abc','Callable')):
                    name=targets[0].id;mod.imports[name]=('type_only',mod.name,name);mod.callable_aliases.add(name);continue
                # Literal aliases are type metadata only in postponed-annotation
                # code. Any runtime use is rejected, including imported aliases.
                if future and isinstance(n.value,ast.Subscript) and self.lookup_binding(n.value.value,Scope(mod,top=True))==('foreign','typing','Literal'):
                    vals=n.value.slice.elts if isinstance(n.value.slice,ast.Tuple) else [n.value.slice]
                    if vals and all(isinstance(v,ast.Constant) and type(v.value) in (str,int,bool,type(None),bytes) for v in vals):
                        name=targets[0].id;mod.imports[name]=('type_only',mod.name,name);continue
                # Share the existing bounded literal evaluator. Defaults capture
                # declaration-time values; do not substitute later global reads.
                from .project import literal
                folded=literal(n.value)
                if folded is not None:
                    n.value=ast.copy_location(folded,n.value)
                    mod.literal_defaults[targets[0].id]=n.value
                self.validate_eager_import_reads(n.value,mod)
                mod.initializers.append(('stmt',n,None));continue
            if isinstance(n,ast.For) and self.constructor_install_loop(n,mod):
                self.bind(mod,n.target.id,None,n.target)
                mod.initializers.append(('stmt',n,None));continue
            from .project import main_guard
            exit_guard=False
            if isinstance(n,ast.If) and len(n.body)==1 and isinstance(n.body[0],ast.Raise) and n.body[0].cause is None:
                exc=n.body[0].exc
                if isinstance(exc,ast.Call) and isinstance(exc.func,ast.Name) and exc.func.id=='SystemExit' and len(exc.args)==1 and not exc.keywords and 'SystemExit' not in mod.bindings:
                    probe=copy.copy(n);probe.body=[ast.Expr(value=exc.args[0])];exit_guard=main_guard(probe)
            if n is mod.tree.body[-1] and '__name__' not in mod.bindings and (main_guard(n) or exit_guard):
                mod.system_exit_guard=exit_guard
                # The entry probe invokes main once; imported modules do not.
                continue
            self.fail(n,'executable module statement not lowered: '+type(n).__name__,mod)
        # Static bindings are not first-class Python functions/classes. Rebinding
        # them, shadowing builtins in admitted code, or inspecting them is rejected.
    def prepare_error_constructor(self,mod,cls,body):
        # Reviewed declarative exception constructors: base message plus
        # named instance fields sourced from the explicitly bound arguments.
        # Arbitrary effects and overridden constructor protocols remain
        # outside this lowering; unchanged inheritance reuses this metadata.
        if len(body)!=1 or not isinstance(body[0],ast.FunctionDef) or body[0].name!='__init__' or cls.bases[0].id not in ERRORS:
            self.fail(cls,'custom exception constructor not linked',mod)
        fn=body[0];self.signature(fn,mod)
        if fn.args.vararg or fn.args.kwarg or not fn.args.args or fn.args.args[0].arg!='self':self.fail(fn,'invalid exception constructor signature',mod)
        params=self.params(fn,1)[0];steps=fn.body
        # Guard-only constructors may validate their bound arguments before
        # assigning instance fields. Keep the guards and message in an
        # ordinary compiled helper in the declaring module, rather than
        # executing them at translation time or dropping validation.
        guards=[]
        def pure_guard(node):
            if isinstance(node,ast.Constant):return type(node.value) in (int,bool,str,type(None))
            if isinstance(node,ast.Name):return node.id in params
            if isinstance(node,ast.BoolOp):return isinstance(node.op,(ast.And,ast.Or)) and all(pure_guard(x) for x in node.values)
            if isinstance(node,ast.UnaryOp):return isinstance(node.op,ast.Not) and pure_guard(node.operand)
            if isinstance(node,ast.Compare):
                return pure_guard(node.left) and all(pure_guard(x) or isinstance(x,ast.Name) and x.id in ('int','str','bool','type','list','dict','tuple') and x.id not in mod.bindings and x.id not in params for x in node.comparators) and all(isinstance(op,(ast.Eq,ast.NotEq,ast.Is,ast.IsNot,ast.Lt,ast.LtE,ast.Gt,ast.GtE)) for op in node.ops)
            if isinstance(node,ast.Call) and not node.keywords and isinstance(node.func,ast.Name) and node.func.id not in mod.bindings and node.func.id not in params:
                if node.func.id=='type':return len(node.args)==1 and pure_guard(node.args[0])
                if node.func.id=='isinstance':return len(node.args)==2 and pure_guard(node.args[0]) and isinstance(node.args[1],ast.Name) and node.args[1].id in ('int','str','bool','list','dict','tuple') and node.args[1].id not in mod.bindings and node.args[1].id not in params
            return False
        while steps and isinstance(steps[0],ast.If):
            st=steps[0]
            if st.orelse or len(st.body)!=1 or not isinstance(st.body[0],ast.Raise) or st.body[0].cause is not None or not pure_guard(st.test):self.fail(st,'exception validation requires reviewed parameter guard',mod)
            exc=st.body[0].exc
            if not (isinstance(exc,ast.Call) and isinstance(exc.func,ast.Name) and exc.func.id in ('TypeError','ValueError') and exc.func.id not in mod.bindings and exc.func.id not in params and len(exc.args)==1 and isinstance(exc.args[0],ast.Constant) and type(exc.args[0].value) is str and not exc.keywords):self.fail(st,'exception validation requires literal builtin error',mod)
            guards.append(st);steps=steps[1:]

        # A base-message call may also follow pure parameter-to-field writes.
        # These writes cannot escape a not-yet-returned exception instance.
        # Effectful conversions and arbitrary constructor statements remain
        # subject to the existing message-first contract.
        if steps and not isinstance(steps[0],ast.Expr) and isinstance(steps[-1],ast.Expr):
            if not all(isinstance(st,ast.Assign) and isinstance(st.value,ast.Name) and st.value.id in params or isinstance(st,ast.Assign) and isinstance(st.value,(ast.List,ast.Tuple)) and all(isinstance(v,ast.Name) and v.id in params for v in st.value.elts) for st in steps[:-1]):self.fail(fn,'exception constructor before base message must use pure parameter fields',mod)
            steps=[steps[-1],*steps[:-1]]
        if not steps or not isinstance(steps[0],ast.Expr):self.fail(fn,'exception constructor needs base message',mod)
        call=steps[0].value
        if not (isinstance(call,ast.Call) and not call.keywords and len(call.args)==1 and isinstance(call.func,ast.Attribute) and call.func.attr=='__init__' and isinstance(call.func.value,ast.Call) and isinstance(call.func.value.func,ast.Name) and call.func.value.func.id=='super' and not call.func.value.args and not call.func.value.keywords):
            self.fail(fn,'exception constructor needs direct super message',mod)
        message=call.args[0]
        plain=isinstance(message,ast.Name) and message.id in params
        formatted=isinstance(message,ast.JoinedStr) and all(isinstance(part,ast.Constant) and type(part.value) is str or isinstance(part,ast.FormattedValue) and isinstance(part.value,ast.Name) and part.value.id in params and part.conversion==-1 and part.format_spec is None for part in message.values)
        if not (plain or formatted):self.fail(fn,'exception constructor needs direct parameter or formatted parameter message',mod)
        fields=[]
        computed=False
        assignments=[]
        for st in steps[1:]:
            # A fixed-length parallel assignment of parameter reads has no
            # observable RHS effects. Reject arbitrary expressions/unpacking:
            # the declarative exception ABI is not a general Python executor.
            if (isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],(ast.Tuple,ast.List))
                and isinstance(st.value,(ast.Tuple,ast.List)) and len(st.targets[0].elts)==len(st.value.elts)
                and all(isinstance(v,ast.Name) and v.id in params for v in st.value.elts)):
                assignments.extend(ast.copy_location(ast.Assign(targets=[t],value=v),st) for t,v in zip(st.targets[0].elts,st.value.elts))
            else:assignments.append(st)
        for st in assignments:
            if not (isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],ast.Attribute) and isinstance(st.targets[0].value,ast.Name) and st.targets[0].value.id=='self' and not st.targets[0].attr.startswith('__') and st.targets[0].attr not in ('args',) ):self.fail(st,'exception field must be an instance field assignment',mod)
            value=st.value;operation=None
            if isinstance(value,ast.Call) and isinstance(value.func,ast.Attribute) and value.func.attr in ('upper','lower') and not value.args and not value.keywords:
                operation=value.func.attr;value=value.func.value
            if not isinstance(value,ast.Name) or value.id not in params:
                # Only reviewed parameter computations: length and slicing.
                # Bounds are read at invocation in the declaring module.
                def bound(x):
                    return (x is None or isinstance(x,ast.Constant) and type(x.value) is int or
                            isinstance(x,ast.Name) and (x.id in params or x.id != 'self') or
                            isinstance(x,ast.UnaryOp) and isinstance(x.op,ast.USub) and isinstance(x.operand,ast.Constant) and type(x.operand.value) is int)
                length=(isinstance(value,ast.Call) and isinstance(value.func,ast.Name) and value.func.id=='len' and value.func.id not in params and value.func.id not in mod.bindings and len(value.args)==1 and not value.keywords and isinstance(value.args[0],ast.Name) and value.args[0].id in params)
                slicing=(isinstance(value,ast.Subscript) and isinstance(value.value,ast.Name) and value.value.id in params and isinstance(value.slice,ast.Slice) and all(bound(x) for x in (value.slice.lower,value.slice.upper,value.slice.step)))
                if operation is not None or not (length or slicing):self.fail(st,'exception field requires a parameter or reviewed parameter conversion',mod)
                computed=True
                # All values for this constructor will be evaluated by a
                # compiled helper in lexical scope, not at the raise site.
                value=None
            if st.targets[0].attr in [k for k,_,_ in fields]:self.fail(st,'duplicate exception field',mod)
            fields.append((st.targets[0].attr,value.id if value is not None else None,operation))
        if computed:
            # Evaluate the original RHS expressions in source order after
            # guards and message, with ordinary expression/error lowering.
            # No exception instance escapes before the helper succeeds.
            result=ast.Tuple(elts=[copy.deepcopy(message),*[copy.deepcopy(st.value) for st in assignments]],ctx=ast.Load())
            helper=ast.FunctionDef(name='__so_error_fields',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=p) for p in params],vararg=None,kwonlyargs=[],kw_defaults=[],kwarg=None,defaults=[]),body=[*copy.deepcopy(guards),ast.Return(value=result)],decorator_list=[])
            ast.copy_location(helper,fn);ast.fix_missing_locations(helper)
            self.parents.update({c:n for n in ast.walk(helper) for c in ast.iter_child_nodes(n)})
            mod.error_field_helpers[cls.name]=helper
        elif guards or formatted:
            if any(op is not None for _,_,op in fields):self.fail(fn,'guarded exception constructor needs pure parameter fields',mod)
            # All arguments have already been bound at the call site. The
            # helper accepts them positionally and does not rerun defaults.
            validator=ast.FunctionDef(name='__so_error_validate',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=p) for p in params],vararg=None,kwonlyargs=[],kw_defaults=[],kwarg=None,defaults=[]),body=[*copy.deepcopy(guards),ast.Return(value=copy.deepcopy(message))],decorator_list=[])
            ast.copy_location(validator,fn);ast.fix_missing_locations(validator)
            self.parents.update({c:n for n in ast.walk(validator) for c in ast.iter_child_nodes(n)})
            mod.error_validators[cls.name]=validator
        mod.error_ctors[cls.name]=(fn,message.id if plain else None,fields)

    def source_error_ref(self,n,sc):
        ref=self.lookup_binding(n,sc)
        if ref and ref[0]=='source_error':return self.modules[ref[1]],ref[2]
        if ref and ref[0]=='error' and ref[1] in sc.module.errors:return sc.module,ref[1]
        if ref and ref[0]=='local_export' and ref[2] in self.modules[ref[1]].errors and ref[2] not in self.modules[ref[1]].record_errors:return self.modules[ref[1]],ref[2]
        return None

    def error_construction(self,n,sc,owner,name,cause=None,*,as_value=False):
        typ='String' if as_value else 'ServiceFlow'
        def result(args):
            command=('source_error_value:' if as_value else 'source_error_from:' if cause is not None else 'source_error:')+name
            if as_value:return [self.raw(command,args)]
            return self.do(typ,[(r:=self.fresh('err'),'String',self.raw(command,args))],[self.pure(typ,'SFError{'+r+'}')])
        if name not in owner.error_ctors:
            if len(n.args)!=1 or n.keywords:self.fail(n,'exception needs one message',sc.module)
            nodes=n.args;indices=[0];fields=[]
        else:
            fn,message,fields=owner.error_ctors[name];params,defaults,po,kw=self.params(fn,1)
            nodes,order=self.bind_call(n,params,defaults,posonly=po,kwonly=kw,sc=sc)
            validator_name=owner.inherited_error_ctors.get(name,name)
            if validator_name in owner.error_field_helpers:
                narg=len(nodes);names=[const(k) for k,_,_ in fields]
                def build_fields(v):
                    cap=['frame',*v]
                    def unpack(packed):
                        # Extract each evaluated value exactly once from the
                        # helper's tuple, then construct the original subtype.
                        def extract(values):
                            args=[values[0]]+[z for j,value in enumerate(values[1:]) for z in (v[narg+j],value)]
                            def raised(extra):return result([*args,*extra])
                            if cause is not None:return self.eval_nodes([cause],sc,typ,list(dict.fromkeys([*cap,*values])),raised)
                            return raised([])
                        def index_values(idx):
                            return self.evals([self.raw('index',[packed,i]) for i in idx],typ,[*cap,packed,*idx],extract)
                        return self.evals([self.rawtext('integer',str(i)) for i in range(len(fields)+1)],typ,[*cap,packed],index_values)
                    return self.check(self.raw('module',['frame']),typ,cap,lambda root:self.check(self.call(self.label(owner,validator_name+'.@error_fields'),root,*[v[i] for i in order]),typ,cap,unpack))
                return self.fn(typ,['frame'],self.eval_nodes([*nodes,*names],sc,typ,['frame'],build_fields))
            indices=[order[params.index(message)] if message is not None else None]+[order[params.index(v)] for _,v,_ in fields]
            if validator_name in owner.error_validators:
                narg=len(nodes);names=[const(k) for k,_,_ in fields]
                def validate(v):
                    cap=['frame',*v]
                    def validated(msg):
                        args=[msg]+[z for j,idx in enumerate(indices[1:]) for z in (v[narg+j],v[idx])]
                        def raised(extra):return result([*args,*extra])
                        if cause is not None:return self.eval_nodes([cause],sc,typ,[*cap,msg],raised)
                        return raised([])
                    return self.check(self.raw('module',['frame']),typ,cap,lambda root:self.check(self.call(self.label(owner,validator_name+'.@error_validate'),root,*[v[i] for i in order]),typ,cap,validated))
                return self.fn(typ,['frame'],self.eval_nodes([*nodes,*names],sc,typ,['frame'],validate))
        # Constructor argument order is retained; metadata names are constants.
        narg=len(nodes);names=[const(k) for k,_,_ in fields]
        def build(v):
            def finish(i,values):
                if i==len(fields):
                    args=[v[indices[0]]]+[z for j,value in enumerate(values) for z in (v[narg+j],value)]
                    if cause is not None:args.append(v[-1])
                    return result(args)
                value=v[indices[i+1]];op=fields[i][2]
                if op is None:return finish(i+1,values+[value])
                # Receiver is evaluated exactly once; use the existing string ABI.
                return self.check(self.raw(op,[value]),typ,list(dict.fromkeys([*v,*values])),lambda field_value:finish(i+1,values+[field_value]))
            return finish(0,[])
        return self.fn(typ,['frame'],self.eval_nodes([*nodes,*names,*([cause] if cause is not None else [])],sc,typ,['frame'],build))

    def validate_eager_import_reads(self,node,mod):
        # Static callable lookup is closed-world after scanning. A module
        # initializer cannot exploit that to observe future declarations in
        # a partially initialized peer. Ordinary global reads remain runtime
        # checked by the shared frame store.
        for item in ast.walk(node):
            if not isinstance(item,ast.Attribute):continue
            ref=self.lookup_binding(item.value,Scope(mod,top=True))
            if not ref or ref[0] not in ('local_module','local_namespace'):continue
            if self.lookup_binding(item,Scope(mod,top=True)) is None:
                self.fail(item,'unavailable module attribute during initialization: '+ref[1]+'.'+item.attr,mod)

    def forwarding_ctor(self,mod,cls,fn):
        # Closed *args/**kwargs forwarding to the already resolved parent
        # constructor, with no observation or mutation of the argument bags.
        a=fn.args
        if len(a.args)!=1 or a.posonlyargs or a.kwonlyargs or a.defaults:self.fail(fn,'mixed forwarding constructor not linked',mod)
        bm,bc=mod.base_classes[cls.name];owner=self.method_owner(self.modules[bm],bc,'__init__')
        if not owner:self.fail(fn,'forwarding constructor needs parent initializer',mod)
        parent=owner[2].args
        if parent.vararg or parent.kwarg:self.fail(fn,'unresolved parent variadic constructor',mod)
        body=fn.body[1:] if fn.body and isinstance(fn.body[0],ast.Expr) and isinstance(fn.body[0].value,ast.Constant) and isinstance(fn.body[0].value.value,str) else fn.body
        call=body[0].value if body and isinstance(body[0],ast.Expr) and isinstance(body[0].value,ast.Call) else None
        if not (call and isinstance(call.func,ast.Attribute) and call.func.attr=='__init__' and isinstance(call.func.value,ast.Call) and isinstance(call.func.value.func,ast.Name) and call.func.value.func.id=='super' and not call.func.value.args and not call.func.value.keywords and len(call.args)==len(call.keywords)==1 and isinstance(call.args[0],ast.Starred) and isinstance(call.args[0].value,ast.Name) and call.args[0].value.id==a.vararg.arg and call.keywords[0].arg is None and isinstance(call.keywords[0].value,ast.Name) and call.keywords[0].value.id==a.kwarg.arg):self.fail(fn,'constructor must forward directly to super',mod)
        names={a.vararg.arg,a.kwarg.arg};allowed={call.args[0].value,call.keywords[0].value}
        params={x.arg for x in [*parent.posonlyargs,*parent.args[1:],*parent.kwonlyargs]}
        if any(isinstance(n,ast.Name) and (n.id in names and n not in allowed or n.id in params) or isinstance(n,ast.arg) and n.arg in params or isinstance(n,ast.ExceptHandler) and n.name in names|params for n in ast.walk(fn)):self.fail(fn,'forwarding bags observed or parent parameter shadows source binding',mod)
        fn.args=copy.deepcopy(parent)
        call.args=[mkname(x.arg) for x in [*parent.posonlyargs,*parent.args][1:]]
        call.keywords=[ast.keyword(arg=x.arg,value=mkname(x.arg)) for x in parent.kwonlyargs]
        self.parents.update({c:p for p in ast.walk(fn) for c in ast.iter_child_nodes(p)})
    def prepare_frozen_record(self,mod,cls,future):
        # The native constructor and replace share the declared record schema.
        # Ordinary method-only bases can participate in linked dispatch without
        # contributing storage or changing the generated initializer.
        dec=cls.decorator_list[0]
        target=dec.func if isinstance(dec,ast.Call) else dec
        options={}
        if isinstance(dec,ast.Call):
            if dec.args or any(k.arg not in ('frozen','slots','repr') or not isinstance(k.value,ast.Constant) or type(k.value.value) is not bool for k in dec.keywords) or len({k.arg for k in dec.keywords})!=len(dec.keywords):self.fail(cls,'unsupported dataclass configuration',mod)
            options={k.arg:k.value.value for k in dec.keywords}
        frozen=options.get('frozen',False)
        # Do not merge inherited dataclass layouts. A non-dataclass base can
        # contribute methods and ABC contracts, but not storage or descriptors.
        error_record=bool(frozen and len(cls.bases)==1 and self.lookup_binding(cls.bases[0],Scope(mod,top=True))==('error','Exception'))
        inherited_members=set()
        if cls.bases and not error_record:
            base=self.lookup_binding(cls.bases[0],Scope(mod,top=True)) if len(cls.bases)==1 else None
            if not self.project_root or not base or base[0] not in ('class','local_export') or base[2] not in self.modules[base[1]].classes or options.get('slots'):
                self.fail(cls,'dataclass inheritance requires linked ordinary method-only base',mod)
            parent=(base[1],base[2])
            while parent is not None:
                owner=self.modules[parent[0]];name=parent[1];methods=owner.classes[name]
                if (name in owner.frozen_records or name in owner.enum_members or name in owner.ordinary_slots or name in owner.mapping_delegates or name in owner.dict_delegates or name in owner.http_kinds or owner.properties.get(name) or owner.classmethods.get(name) or owner.class_constants.get(name) or owner.static_methods.get(name) or any(k.startswith('__') or k.startswith('_py12_super_') for k in methods)):
                    self.fail(cls,'dataclass inheritance requires linked ordinary method-only base',mod)
                inherited_members.update(methods)
                parent=owner.base_classes.get(name)
        if len(cls.decorator_list)!=1 or cls.keywords or self.lookup_binding(target,Scope(mod,top=True))!=('foreign','dataclasses','dataclass') or options.get('slots') and not frozen:
            self.fail(cls,'only plain dataclass records reviewed',mod)
        if error_record:
            mod.record_errors.add(cls.name);mod.errors[cls.name]='Exception'
        # Only explicit source repr is admitted for repr=False records. Native
        # fallback rendering of arbitrary objects stays unsupported, including
        # container representations, rather than revealing private fields.
        if options.get('repr') is False:
            if error_record:self.fail(cls,'custom exception record repr not linked',mod)
            methods=[st for st in cls.body if isinstance(st,ast.FunctionDef) and st.name=='__repr__']
            if len(methods)!=1:self.fail(cls,'repr=False record requires explicit source repr',mod)
            fn=methods[0];args=fn.args
            if fn.decorator_list or args.posonlyargs or len(args.args)!=1 or args.kwonlyargs or args.vararg or args.kwarg or args.defaults:self.fail(fn,'record repr requires ordinary receiver-only method',mod)
            mod.explicit_repr_records.add(cls.name)
        if options.get('slots'):mod.slotted_records.add(cls.name)
        if not frozen:mod.mutable_records.add(cls.name)
        if not future:self.fail(cls,'frozen record requires postponed annotations',mod)
        fields=[];initvars=[];parameters=[];defaults={};factory_targets={};annotations={};classvars=set();seen_default=False;post_init=None
        for st in cls.body:
            if isinstance(st,ast.AnnAssign) and isinstance(st.target,ast.Name):
                name=st.target.id
                annotation=st.annotation.value if isinstance(st.annotation,ast.Subscript) else st.annotation
                binding=self.lookup_binding(annotation,Scope(mod,top=True))
                initvar=binding==('foreign','dataclasses','InitVar')
                if binding==('foreign','typing','ClassVar') or (isinstance(annotation,ast.Attribute) and annotation.attr=='ClassVar' and self.lookup_binding(annotation.value,Scope(mod,top=True))==('foreign','typing',None)):
                    if name.startswith('__') or name in parameters or name in classvars:self.fail(st,'duplicate or reserved dataclass class variable',mod)
                    classvars.add(name)
                    if st.value is not None:
                        self.declaration_class_scope(st.value,cls,st,mod)
                        if not self.declaration_value(st.value,mod):self.fail(st,'dataclass ClassVar requires previously initialized declaration value',mod)
                        self.validate_eager_import_reads(st.value,mod)
                        mod.class_constants.setdefault(cls.name,{})[name]=st.value
                        mod.initializers.append(('record_default',('__so_class_constant_'+cls.name+'.'+name,st.value),None))
                        st.value=None
                    continue
                if name.startswith('__') or name in parameters or name in classvars or (not initvar and any(isinstance(x,ast.Name) and x.id in ('ClassVar','InitVar','KW_ONLY') or isinstance(x,ast.Attribute) and x.attr in ('ClassVar','InitVar','KW_ONLY') for x in ast.walk(st.annotation))):
                    self.fail(st,'unsupported dataclass field declaration',mod)
                parameters.append(name)
                if initvar:
                    # Required InitVars are never instance fields. Optional
                    # InitVars additionally introduce a class default and
                    # require a separate class-namespace representation.
                    initvars.append(name)
                else:fields.append(name);annotations[name]=ast.unparse(st.annotation)
                if isinstance(st.value,ast.Call) and self.lookup_binding(st.value.func,Scope(mod,top=True))==('foreign','dataclasses','field'):
                    field_call=st.value
                    if not field_call.args and not field_call.keywords:st.value=None
                    elif not field_call.args and len(field_call.keywords)==1 and field_call.keywords[0].arg=='default':
                        st.value=field_call.keywords[0].value
                        if self.lookup_binding(st.value,Scope(mod,top=True))==('foreign','dataclasses','MISSING'):st.value=None
                    elif not field_call.args and len(field_call.keywords)==1 and field_call.keywords[0].arg=='default_factory' and self.lookup_binding(field_call.keywords[0].value,Scope(mod,top=True))==('foreign','dataclasses','MISSING'):
                        st.value=None
                if self.lookup_binding(st.value,Scope(mod,top=True))==('foreign','dataclasses','MISSING'):st.value=None
                if st.value is None:
                    if seen_default:self.fail(st,'required dataclass field follows default',mod)
                else:
                    seen_default=True
                    if isinstance(st.value,ast.Call) and self.lookup_binding(st.value.func,Scope(mod,top=True))==('foreign','dataclasses','field'):
                        if initvar:self.fail(st,'InitVar cannot use a default factory',mod)
                        factory=st.value
                        if factory.args or len(factory.keywords)!=1 or factory.keywords[0].arg!='default_factory':self.fail(st,'only default_factory field configuration reviewed',mod)
                        target=factory.keywords[0].value
                        if isinstance(target,ast.Lambda):
                            a=target.args
                            if a.posonlyargs or a.args or a.kwonlyargs or a.vararg or a.kwarg:self.fail(target,'record factory lambda must accept no arguments',mod)
                            if any(isinstance(x,(ast.NamedExpr,ast.Lambda,ast.Yield,ast.YieldFrom,ast.Await)) for x in ast.walk(target.body)):self.fail(target,'record factory lambda needs separate lexical execution',mod)
                            body=copy.deepcopy(target.body)
                            simple=False
                        else:
                            # Direct callable references are captured at declaration, not looked up in the caller.
                            # The closed-world compiler disallows rebinding static imports/functions/classes.
                            root=target
                            while isinstance(root,ast.Attribute):root=root.value
                            preceding=cls.body[:cls.body.index(st)]
                            if isinstance(root,ast.Name) and any(isinstance(x,ast.AnnAssign) and isinstance(x.target,ast.Name) and x.target.id==root.id and x.target.id in defaults or isinstance(x,ast.FunctionDef) and x.name==root.id for x in preceding):self.fail(target,'class-local factory binding not linked',mod)
                            ref=self.lookup_binding(target,Scope(mod,top=True))
                            if not isinstance(target,(ast.Name,ast.Attribute)) or not ref or not (ref[0] in ('builtin','class','classmethod') or ref[0]=='foreign' and ref[2] is not None or ref[0]=='local_export' and ref[2] in self.modules[ref[1]].functions.keys()|self.modules[ref[1]].classes.keys()):self.fail(target,'record factory requires a statically linked callable or zero-argument lambda',mod)
                            body=ast.Call(func=copy.deepcopy(target),args=[],keywords=[])
                            simple=ref in [('builtin',k) for k in ('dict','list','set')]
                        body=ast.copy_location(body,target)
                        body._so_record_factory_module=mod.name
                        body._so_record_factory_simple=simple
                        defaults[name]=body
                        factory_targets[name]=copy.deepcopy(target)
                        st.value=None
                        continue
                    # Capture declaration-time values, not later lookup in the
                    # caller namespace. Restrict mutable/default-factory forms.
                    self.declaration_class_scope(st.value,cls,st,mod)
                    def allowed(x):
                        if isinstance(x,ast.Tuple):return all(allowed(y) for y in x.elts)
                        if isinstance(x,ast.Call):
                            ref=self.lookup_binding(x.func,Scope(mod,top=True))
                            if ref==('foreign','pathlib','Path'):return len(x.args)==1 and not x.keywords and allowed(x.args[0])
                            return bool(ref and ref[0] in ('class','local_export') and ref[1]==mod.name and ref[2] in mod.mapping_delegates and '__hash__' in mod.classes[ref[2]] and not x.args and not x.keywords)
                        return self.declaration_value(x,mod)
                    if not allowed(st.value):self.fail(st,'unsupported frozen record default expression',mod)
                    from .project import literal
                    folded=literal(st.value)
                    value=folded if folded is not None else st.value
                    self.validate_eager_import_reads(value,mod)
                    key='__so_record_default_'+cls.name+'_'+name
                    if initvar:
                        key='__so_class_constant_'+cls.name+'.'+name
                        mod.class_constants.setdefault(cls.name,{})[name]=value
                        mod.record_initvar_defaults.setdefault(cls.name,set()).add(name)
                    # Internal global values cannot collide with source names.
                    mod.initializers.append(('record_default',(key,value),None))
                    placeholder=const(mod.name+'.'+key);placeholder._so_default_key=mod.name+'.'+key
                    defaults[name]=placeholder;st.value=None
            elif isinstance(st,ast.FunctionDef):
                if st.name.startswith('__') and st.name!='__post_init__' and not (error_record and st.name=='__str__' or cls.name in mod.explicit_repr_records and st.name=='__repr__'):self.fail(st,'dataclass custom protocol not lowered',mod)
                if st.name=='__post_init__':
                    a=st.args
                    post_init=st
                    if st.decorator_list or not a.args or a.args[0].arg!='self' or a.posonlyargs or a.kwonlyargs or a.defaults or a.vararg or a.kwarg:self.fail(st,'post-init requires a simple instance method',mod)
                    if any(isinstance(x,ast.Name) and x.id=='self' and isinstance(x.ctx,(ast.Store,ast.Del)) or isinstance(x,ast.arg) and x is not a.args[0] and x.arg=='self' for x in ast.walk(st)):self.fail(st,'post-init receiver rebound',mod)
            elif not (isinstance(st,ast.Pass) or isinstance(st,ast.Expr) and isinstance(st.value,ast.Constant) and type(st.value.value) is str):self.fail(st,'unsupported frozen record class body',mod)
        if inherited_members & (set(parameters)|classvars):self.fail(cls,'dataclass field shadows inherited method',mod)
        if len(parameters)!=len(set(parameters)):self.fail(cls,'duplicate dataclass field',mod)
        if any(isinstance(st,ast.FunctionDef) and st.name in set(parameters)|classvars for st in cls.body):self.fail(cls,'field and method overlap',mod)
        if post_init is not None and len(post_init.args.args)!=1+len(initvars):self.fail(post_init,'post-init requires a simple instance method matching InitVar arity',mod)
        if error_record:
            # The explicit base initializer must run last, after all source
            # validation and field initialization. No exception message is
            # fabricated from fields and no validation statement is skipped.
            tail=post_init.body[-1] if post_init and post_init.body else None
            call=tail.value if isinstance(tail,ast.Expr) else None
            if not (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and call.func.attr=='__init__' and self.lookup_binding(call.func.value,Scope(mod,top=True))==('error','Exception') and len(call.args)==2 and not call.keywords and isinstance(call.args[0],ast.Name) and call.args[0].id=='self'):
                self.fail(cls,'exception dataclass needs final explicit Exception.__init__(self, message)',mod)
            if any(isinstance(x,ast.Return) for x in ast.walk(post_init)):self.fail(post_init,'exception dataclass post-init cannot return early',mod)
            if 'args' in parameters:self.fail(cls,'exception args must not overlap record fields',mod)
            custom=next((st for st in cls.body if isinstance(st,ast.FunctionDef) and st.name=='__str__'),None)
            if custom:
                # Only the same side-effect-free string expression is admitted
                # here; arbitrary custom conversion needs a separate dispatcher.
                args=custom.args
                body=custom.body
                expr=call.args[1]
                def plain(x):
                    if isinstance(x,ast.Constant):return type(x.value) is str
                    if isinstance(x,ast.JoinedStr):return all(plain(v) for v in x.values)
                    return isinstance(x,ast.FormattedValue) and x.conversion==-1 and x.format_spec is None and isinstance(x.value,ast.Attribute) and isinstance(x.value.value,ast.Name) and x.value.value.id=='self' and x.value.attr in fields
                if custom.decorator_list or args.posonlyargs or args.kwonlyargs or args.defaults or args.vararg or args.kwarg or [a.arg for a in args.args]!=['self'] or len(body)!=1 or not isinstance(body[0],ast.Return) or ast.dump(body[0].value)!=ast.dump(expr) or not plain(expr):self.fail(custom,'exception dataclass custom string protocol not linked',mod)
                # Verify that formatted fields are actually strings in the
                # native initializer (annotations alone do not prove this).
                call._so_error_text_fields=tuple(dict.fromkeys(x.value.attr for x in ast.walk(expr) if isinstance(x,ast.FormattedValue)))
        if initvars:
            mod.record_init_params[cls.name]=parameters
            mod.record_initvars[cls.name]=initvars
        mod.frozen_records[cls.name]=(fields,defaults)
        # Register the actual declaration metadata after the captured defaults.
        # InitVars and ClassVars are deliberately excluded from fields().
        mod.initializers.append(('record_field_metadata',(cls.name,fields,defaults,factory_targets,annotations),None))
        cls.decorator_list=[]

    def prepare_staticmethod(self,mod,cls,method):
        # Preserve both class-qualified and instance-qualified invocation via
        # the existing instance dispatcher. The receiver is evaluated once by
        # its ordinary call path; the wrapper does not pass it to the function.
        a=method.args
        if method.name=='__init__' or a.vararg or a.kwarg or any(x.arg in ('self',cls.name) for x in [*a.posonlyargs,*a.args,*a.kwonlyargs]):self.fail(method,'staticmethod signature outside linked domain',mod)
        if any(isinstance(x,ast.Name) and x.id=='staticmethod' and isinstance(x.ctx,(ast.Store,ast.Del)) or isinstance(x,ast.arg) and x.arg=='staticmethod' or isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name=='staticmethod' or isinstance(x,ast.alias) and (x.asname or x.name.split('.')[0])=='staticmethod' for x in ast.walk(mod.tree)):self.fail(method,'shadowed staticmethod',mod)
        method.decorator_list=[];self.signature(method,mod)
        mod.static_methods.setdefault(cls.name,{})[method.name]=method
        wrapper=copy.deepcopy(method)
        if wrapper.args.posonlyargs:wrapper.args.posonlyargs.insert(0,ast.arg(arg='self'))
        else:wrapper.args.args.insert(0,ast.arg(arg='self'))
        call=ast.Call(func=ast.Attribute(value=mkname(cls.name),attr=method.name,ctx=ast.Load()),args=[mkname(x.arg) for x in [*a.posonlyargs,*a.args]],keywords=[ast.keyword(arg=x.arg,value=mkname(x.arg)) for x in a.kwonlyargs])
        wrapper.body=[ast.copy_location(ast.Return(value=call),method)]
        ast.fix_missing_locations(wrapper)
        self.parents.update({c:p for p in ast.walk(wrapper) for c in ast.iter_child_nodes(p)})
        return wrapper

    def prepare_classmethod(self,mod,cls,method):
        # This is static class dispatch, not first-class class objects. Only a
        # direct cls(...) construction and the reviewed dataclass field-key
        # projection are admitted; descriptor escape is refused.
        if cls.bases or method.name in mod.classmethods.get(cls.name,{}) or not method.args.args or method.args.posonlyargs or method.args.vararg or method.args.kwarg:
            self.fail(method,'classmethod outside closed noninherited class domain',mod)
        if any(isinstance(x,ast.Name) and x.id=='classmethod' and isinstance(x.ctx,(ast.Store,ast.Del)) or isinstance(x,ast.arg) and x.arg=='classmethod' or isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name=='classmethod' or isinstance(x,ast.alias) and (x.asname or x.name.split('.')[0])=='classmethod' for x in ast.walk(mod.tree)):
            self.fail(method,'shadowed classmethod',mod)
        receiver=method.args.args[0].arg
        if len(method.args.defaults)>=len(method.args.args):self.fail(method,'classmethod receiver default',mod)
        own=set(self.own_nodes(method))
        for n in ast.walk(method):
            if isinstance(n,ast.Name) and n.id==receiver:
                parent=self.parents.get(n)
                # Only the key set is needed here. Field objects themselves
                # have no native representation and must not escape. The
                # builtin identity is checked again in the emitting scope.
                if (cls.name in mod.frozen_records and n in own and isinstance(n.ctx,ast.Load)
                    and isinstance(parent,ast.Attribute) and parent.value is n
                    and parent.attr=='__dataclass_fields__' and isinstance(parent.ctx,ast.Load)):
                    consumer=self.parents.get(parent)
                    if (isinstance(consumer,ast.Call) and isinstance(consumer.func,ast.Name)
                        and consumer.func.id=='set' and consumer.args==[parent] and not consumer.keywords):
                        consumer._so_record_field_names=tuple(mod.record_init_params.get(cls.name,mod.frozen_records[cls.name][0]))
                        n.id=cls.name
                        continue
                if isinstance(n.ctx,ast.Load) and isinstance(parent,ast.Attribute) and parent.value is n and isinstance(parent.ctx,ast.Load):
                    consumer=self.parents.get(parent)
                    if isinstance(consumer,ast.Call) and consumer.func is parent:
                        n.id=cls.name;continue
                if not isinstance(n.ctx,ast.Load) or not isinstance(parent,ast.Call) or parent.func is not n:self.fail(n,'class object escapes static classmethod',mod)
                n.id=cls.name
                n._so_class_constructor_receiver=True
            elif (isinstance(n,ast.arg) and n is not method.args.args[0] and n.arg==receiver
                  or isinstance(n,(ast.ExceptHandler,ast.MatchAs,ast.MatchStar)) and n.name==receiver
                  or isinstance(n,ast.MatchMapping) and n.rest==receiver
                  or isinstance(n,ast.alias) and (n.asname or n.name.split('.')[0])==receiver
                  or isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) and n is not method and n.name==receiver
                  or isinstance(n,(ast.Global,ast.Nonlocal)) and receiver in n.names):
                self.fail(n,'classmethod receiver rebound',mod)
        method.args.args.pop(0);method.decorator_list=[];self.signature(method,mod)
        mod.classmethods.setdefault(cls.name,{})[method.name]=method

    def prepare_contextmanager(self,mod,fn):
        from .service_contextmanager import prepare, marked
        prepare(self,mod,fn)
        if marked(fn):self.contextmanager_declared=True

    def object_action(self,mod,cls):
        if cls in mod.dict_delegates:return self.raw('object_mapping:2:'+mod.name+'.'+cls+':'+':'.join(mod.dict_delegates[cls]))
        slots=mod.mapping_delegates.get(cls)
        if slots:return self.raw('object_mapping:'+('1' if '__hash__' in mod.classes[cls] else '0')+':'+mod.name+'.'+cls+':'+':'.join(slots))
        if cls in mod.ordinary_slots:return self.raw('object_slots:'+mod.name+'.'+cls+':'+':'.join(mod.ordinary_slots[cls]))
        return self.raw('object:'+mod.name+'.'+cls)

    def static_callable_spec(self,ref):
        # These are closed-world invocation descriptors, not general Python
        # type objects. Preserve the existing native callback ABI.
        if not ref:return None
        if ref==('foreign','time','time'):
            sig=ast.parse('def clock(): pass').body[0]
            return ('native',None,'time.time',sig,None)
        if ref==('foreign','time','sleep'):
            sig=ast.parse('def sleep(seconds, /): pass').body[0]
            return ('native',None,'time.sleep',sig,None)
        if ref[0] not in ('class','local_export'):return None
        owner=self.modules[ref[1]];name=ref[2]
        if owner.value_library is not None:return None
        if name in owner.functions:
            fn=owner.functions[name]
            if getattr(fn,'_so_contextmanager_yield',None):return None
            return ('function',owner,name,fn,None)
        if name not in owner.classes or name in owner.frozen_records or name in owner.enum_members or owner.abstract_methods.get(name) or name in owner.http_kinds:return None
        ctor=self.method_owner(owner,name,'__init__')
        if ctor:
            original=ctor[2];args=copy.deepcopy(original.args)
            pos=args.posonlyargs if args.posonlyargs else args.args
            if not pos or args.vararg or args.kwarg:return None
            if len(args.defaults)==len(args.posonlyargs)+len(args.args):args.defaults.pop(0)
            pos.pop(0)
            sig=ast.FunctionDef(name='construct',args=args,body=[],decorator_list=[])
        else:sig=ast.parse('def construct(): pass').body[0]
        return ('class',owner,name,sig,ctor)

    def static_callable_expr(self,node,sc,ref):
        kind,owner,name,sig,ctor=self.static_callable_spec(ref)
        # Canonicalize aliases via the existing module-handle callback cache.
        module_name=owner.name if owner is not None else '@native.time'
        label=self.label(owner,'@import_callable:'+name) if kind=='function' else self.label(owner or sc.module,'@static_callable:'+module_name+':'+name)
        if kind=='native':label='SOCallback.native_wall_seconds' if name=='time.time' else 'SOCallback.native_sleep'
        if label not in self.callback_targets:
            self.register_callback(label,sig,Scope(owner or sc.module))
            args=['arg'+str(i) for i in range(len(self.params(sig)[0]))]
            if kind=='native':
                if name=='time.time':body=[self.raw('wall_seconds',[])]
                else:
                    self.wait_runtime=True
                    body=self.check(self.raw('duration_deadline',args),'String',[],lambda deadline:[self.call('SOAsync.poll',text('sleep_poll'),deadline)])
            elif kind=='function':body=[self.call(self.label(owner,name),'module',*args)]
            else:
                body=self.check(self.object_action(owner,name),'String',['module',*args],lambda obj:self.check(self.call(self.label(ctor[0],ctor[1]+'.__init__'),'module',obj,*args),'String',[obj],lambda result:[self.pure('String',obj)]) if ctor else [self.pure('String',obj)])
            self.fn('String',['module','parent',*args],body,name=label)
        def retrieve(handle):
            action=self.raw('module_callback:'+label,[handle])
            if kind!='function' or not self.has_foreign_domain('functools'):return [action]
            return self.check(action,'String',['frame'],lambda cb:self.callback_metadata(cb,sig,owner,['frame',cb]))
        return self.fn('String',['frame'],self.check(self.raw('module_handle:'+module_name,['frame']),'String',['frame'],retrieve))

    def callback_metadata(self,cb,fn,mod,cap):
        parts=[fn.name];p=self.parents.get(fn)
        while p is not None:
            if isinstance(p,ast.FunctionDef):parts[:0]=[p.name,'<locals>']
            elif isinstance(p,ast.ClassDef):parts.insert(0,p.name)
            p=self.parents.get(p)
        # Postponed annotations are not yet reflected by this callback ABI.
        nodes=[const(fn.name),const('.'.join(parts)),const(mod.name),const(ast.get_docstring(fn,clean=False))]
        scope=Scope(mod,top=True)
        return self.eval_nodes(nodes,scope,'String',cap,lambda vs:[self.raw('callback_metadata',[cb,*vs])])

    def declaration_value(self,node,mod):
        """Admit already bound native values and bounded scalar expressions.

        Resolve names at the declaration frontier, not against the completed
        module inventory. Imported values retain the existing import snapshot
        semantics; qualified reads observe the exporting module at this point.
        The expression itself is evaluated by the native initializer.
        """
        from .project import literal
        sc=Scope(mod,top=True)
        def initialized(owner,name):
            for kind,stmt,_ in owner.initializers:
                if kind=='snapshot' and stmt[2]==name:return True
                if kind=='stmt' and isinstance(stmt,(ast.Assign,ast.AnnAssign)):
                    targets=stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]
                    if len(targets)==1 and isinstance(targets[0],ast.Name) and targets[0].id==name:return True
            return False
        if self.lookup_binding(node,sc)==('foreign','dataclasses','MISSING'):return True
        if literal(node) is not None:return True
        if isinstance(node,ast.Constant):
            return type(node.value) is float and math.isfinite(node.value) or type(node.value) is bytes and len(node.value)<=4096
        if isinstance(node,ast.Name):
            return node.id in mod.bindings and self.lookup_binding(node,sc) is None and initialized(mod,node.id)
        if isinstance(node,ast.Attribute):
            ref=self.lookup_binding(node,sc)
            if ref and ref[0]=='enum_member':return True
            if ref and ref[:2]==('foreign','http') and ref[2] in HTTP_STATUS_VALUES:return True
            return bool(ref and ref[0]=='local_export' and ref[1] not in self.loading and initialized(self.modules[ref[1]],ref[2]))
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.Invert)):
            return self.declaration_value(node.operand,mod)
        if isinstance(node,ast.BinOp) and (type(node.op) in BINOPS and not isinstance(node.op,ast.Div) or isinstance(node.op,ast.Pow)):
            return self.declaration_value(node.left,mod) and self.declaration_value(node.right,mod)
        if isinstance(node,ast.Call) and self.lookup_binding(node.func,sc)==('builtin','frozenset') and len(node.args)<=1 and not node.keywords:
            if not node.args:return True
            arg=node.args[0]
            if isinstance(arg,(ast.Set,ast.Tuple,ast.List)):
                return all(self.declaration_value(elt,mod) for elt in arg.elts)
            return self.declaration_value(arg,mod)
        return False

    def declaration_class_scope(self,node,owner,member,mod):
        # Class namespace values are not module globals. Until class namespace
        # storage is linked, reject a reference shadowed by a prior member.
        if not isinstance(owner,ast.ClassDef) or member not in owner.body:return
        bound=set()
        for st in owner.body[:owner.body.index(member)]:
            if isinstance(st,(ast.FunctionDef,ast.ClassDef)):bound.add(st.name)
            elif isinstance(st,ast.AnnAssign) and isinstance(st.target,ast.Name):bound.add(st.target.id)
            elif isinstance(st,ast.Assign):bound.update(t.id for t in st.targets if isinstance(t,ast.Name))
        if any(isinstance(x,ast.Name) and x.id in bound for x in ast.walk(node)):
            self.fail(node,'class-local declaration value not linked',mod)

    def signature(self,n,mod):
        if n.decorator_list:self.fail(n,'decorators not lowered',mod)
        from .project import literal
        def default(d):
            if d is None:return None
            if hasattr(d,'_so_default_key'):return d  # inherited forwarding signature
            self.declaration_class_scope(d,self.parents.get(n),n,mod)
            # Tuple defaults are immutable but have declaration-time identity.
            # Store one object in the same root-frame facility as record defaults.
            if isinstance(d,ast.Tuple):
                def immutable_tuple(node):
                    if isinstance(node,ast.Tuple):return all(immutable_tuple(x) for x in node.elts)
                    return isinstance(node,ast.Constant) and (literal(node) is not None or type(node.value) is bytes and len(node.value)<=4096 or type(node.value) is float and math.isfinite(node.value))
                if not immutable_tuple(d):self.fail(d,'tuple default requires immutable literal elements',mod)
                key='__so_tuple_default_'+self.fresh('d')
                mod.initializers.append(('record_default',(key,d),None))
                placeholder=const(mod.name+'.'+key);placeholder._so_default_key=mod.name+'.'+key
                return ast.copy_location(placeholder,d)
            # Preserve the existing closed single-module literal specialization
            # only where no source global write can invalidate it. Linked
            # modules must use ordered native capture for nonliteral values.
            bindings={}
            if not self.project_root:
                names={x.id for x in ast.walk(d) if isinstance(x,ast.Name)}
                if names and not any(isinstance(x,ast.Global) and names.intersection(x.names) for x in ast.walk(mod.tree)):
                    bindings=mod.literal_defaults
            folded=literal(d,bindings)
            if folded is None and isinstance(d,ast.Constant) and (type(d.value) is float and math.isfinite(d.value) or type(d.value) is bytes and len(d.value)<=4096):folded=d
            if folded is not None:
                if type(folded.value) is int and len(str(abs(folded.value)))>SERVICE_MAX_INT_DIGITS:self.fail(d,'default exceeds immutable scalar literal domain',mod)
                return ast.copy_location(folded,d)
            ref=self.lookup_binding(d,Scope(mod,top=True))
            callable_default=self.static_callable_spec(ref) is not None
            if callable_default:d._so_static_callable_ref=ref
            elif not self.declaration_value(d,mod):self.fail(d,'default must be immutable scalar literal or previously initialized declaration value',mod)
            # Keep the existing sentinel ABI for the already admitted object()
            # case. Other expressions use an ordinary native global capture.
            prefix='__so_decl_default_'
            if isinstance(d,ast.Name):
                for kind,stmt,_ in mod.initializers:
                    if kind!='stmt' or not isinstance(stmt,(ast.Assign,ast.AnnAssign)):continue
                    targets=stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]
                    val=stmt.value
                    if len(targets)==1 and isinstance(targets[0],ast.Name) and targets[0].id==d.id and isinstance(val,ast.Call) and isinstance(val.func,ast.Name) and val.func.id=='object' and not val.args and not val.keywords:
                        prefix='__so_sentinel_default_';break
            key=prefix+self.fresh('d')
            # Use the existing ordered statement initializer and global store.
            # Never execute user Python during translation.
            stmt=ast.copy_location(ast.Assign(targets=[mkname(key,True)],value=d),d)
            mod.initializers.append(('stmt',stmt,None))
            # Distinct placeholders are important for overload/dispatch
            # signature comparisons that use ast.dump rather than custom attrs.
            placeholder=const(mod.name+'.'+key);placeholder._so_default_key=mod.name+'.'+key
            if callable_default:placeholder._so_callable_default=True
            return ast.copy_location(placeholder,d)
        n.args.defaults=[default(d) for d in n.args.defaults]
        n.args.kw_defaults=[default(d) for d in n.args.kw_defaults]
    @staticmethod
    def own_nodes(fn):
        """Walk one lexical body, never another function's body."""
        stack=list(reversed(fn.body))
        while stack:
            n=stack.pop();yield n
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)):continue
            stack.extend(reversed(list(ast.iter_child_nodes(n))))

    def scope_for(self,mod,fn,outer=None):
        locals_={a.arg for a in [*fn.args.posonlyargs,*fn.args.args,*fn.args.kwonlyargs]};globals_=set();local_imports={};fdb_imports=set();nonlocals=set()
        if fn.args.vararg:locals_.add(fn.args.vararg.arg)
        if fn.args.kwarg:locals_.add(fn.args.kwarg.arg)
        for n in self.own_nodes(fn):
            if isinstance(n,ast.FunctionDef):
                locals_.add(n.name)
                continue
            if isinstance(n,ast.Import) and len(n.names)==1 and n.names[0].name in ('fdb','fdb.tuple') and (n.names[0].name=='fdb' or not n.names[0].asname):
                alias=n.names[0].asname or 'fdb';locals_.add(alias);fdb_imports.add(alias);continue
            if isinstance(n,ast.ImportFrom) and (n.module,len(n.names),n.names[0].name) in (('websockets.sync.server',1,'serve'),('websockets.sync.client',1,'connect')) and not n.level:
                alias=n.names[0].asname or n.names[0].name;parent=self.parents.get(n)
                block=next((v for _,v in ast.iter_fields(parent) if isinstance(v,list) and n in v),[]) if parent else []
                after={x for st in block[block.index(n)+1:] for x in ast.walk(st)} if n in block else set()
                if alias in locals_ or alias in local_imports or any(isinstance(x,ast.Name) and x.id==alias and (x not in after or not isinstance(x.ctx,ast.Load)) for x in ast.walk(fn)):
                    self.fail(n,'WebSocket import must dominate all uses with no rebinding',mod)
                local_imports[alias]=('foreign',n.module,n.names[0].name);continue
            if isinstance(n,(ast.Import,ast.ImportFrom)):
                from .service_dynamic_imports import scope_import
                scope_import(self,mod,fn,n,locals_,local_imports);continue
            if isinstance(n,ast.Nonlocal):
                nonlocals.update(n.names);continue
            if isinstance(n,(ast.AsyncFunctionDef,ast.ClassDef,ast.Import,ast.ImportFrom,ast.Await)):
                self.fail(n,'dynamic lexical/import/suspension semantics unavailable',mod)
            if isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)):
                ancestor=self.parents.get(n)
                while ancestor is not None and ancestor is not fn and not isinstance(ancestor,ast.comprehension):ancestor=self.parents.get(ancestor)
                if not isinstance(ancestor,ast.comprehension):locals_.add(n.id)
            if isinstance(n,ast.ExceptHandler) and n.name:locals_.add(n.name)
            if isinstance(n,ast.Global):globals_.update(n.names)
        if any(isinstance(n,ast.ExceptHandler) and n.name in nonlocals for n in self.own_nodes(fn)):
            self.fail(fn,'nonlocal exception alias cleanup not linked',mod)
        locals_-=nonlocals
        if any(k.startswith('__so_') for k in locals_|nonlocals):self.fail(fn,'reserved generated binding',mod)
        if globals_ & (set(mod.functions)|set(mod.classes)|set(mod.errors)|(set(mod.imports)-mod.value_imports)):self.fail(fn,'dynamic callable/import rebinding',mod)
        shadowed=(locals_-globals_)&(set(mod.functions)|set(mod.classes)|set(mod.errors)|(set(mod.imports)-mod.value_imports)|BUILTINS|ERRORS)
        # `log_message(self, format, *args)` is the stdlib signature. The
        # local parameter is data, not a redefinition of the format builtin.
        if fn.name=='log_message' and 'format' not in mod.bindings and not any(isinstance(x,ast.Call) and isinstance(x.func,ast.Name) and x.func.id=='format' for x in ast.walk(fn)):shadowed.discard('format')
        if shadowed:self.fail(fn,'shadowed static binding',mod)
        if set(local_imports)&(locals_|globals_):self.fail(fn,'shadowed local import',mod)
        sc=Scope(mod,locals_,globals_,local_imports=local_imports,fdb_imports=fdb_imports,lexical_parent=outer,nonlocals=nonlocals)
        loads={n.id for n in self.own_nodes(fn) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load)}
        for name in (loads-locals_-globals_-set(local_imports))|nonlocals:
            parent=outer;depth=1
            while parent is not None:
                if name in parent.globals:break
                if name in parent.local_imports:
                    # scope_import has already established dominance over all
                    # uses (including nested function bodies) and no rebinding.
                    # Only immutable static aliases live in local_imports;
                    # value imports use real captured frame cells instead.
                    if name in nonlocals:self.fail(fn,'cannot rebind captured static import',mod)
                    sc.local_imports[name]=parent.local_imports[name];break
                if name in parent.locals and name not in parent.nonlocals:
                    sc.captures.add(name);sc.capture_depth[name]=depth;break
                parent=parent.lexical_parent;depth+=1
            if name in nonlocals and name not in sc.capture_depth:self.fail(fn,'nonlocal has no linked lexical owner: '+name,mod)
        return sc
    def lookup_binding(self,n,sc):
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='__import__' and not sc.local('__import__') and '__import__' not in sc.module.bindings and len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Constant) and n.args[0].value=='re':return ('foreign','re',None)
        if isinstance(n,ast.Name) and n.id in sc.local_imports:return sc.local_imports[n.id]
        if isinstance(n,ast.Name) and not sc.local(n.id):
            if n.id in getattr(sc.module.tree,'_so_platform_omitted',set()):self.fail(n,'Windows-only binding unavailable on Linux target: '+n.id,sc.module)
            if n.id in sc.module.imports and n.id not in sc.module.value_imports:return sc.module.imports[n.id]
            if n.id in sc.module.functions:
                if n.id=='__getattr__' and sc.module.deferred_module_hook:self.fail(n,'deferred module hook is not callable in closed-world linkage',sc.module)
                return ('local_export',sc.module.name,n.id)
            if n.id in sc.module.classes:return ('class',sc.module.name,n.id)
            if n.id in sc.module.errors or n.id in ERRORS:return ('error',n.id)
            if n.id in BUILTINS|{'hash'} and n.id not in sc.module.bindings:return ('builtin',n.id)
        if isinstance(n,ast.Attribute):
            ref=self.lookup_binding(n.value,sc)
            if ref and ref[0]=='foreign_namespace':
                child=ref[1]+'.'+n.attr
                if any(path.startswith(child+'.') for path in ref[2]):return ('foreign_namespace',child,ref[2])
                if child in ref[2]:return ('foreign',child,None)
                if ref[1] in ref[2] and FOREIGN_IMPORTS[ref[1]] is not None and n.attr in FOREIGN_IMPORTS[ref[1]]:return ('foreign',ref[1],n.attr)
                self.fail(n,'unlinked foreign package member: '+child,sc.module)
            if ref and ref[0]=='foreign' and FOREIGN_IMPORTS[ref[1]] is not None:
                member=(ref[2]+'.' if ref[2] else '')+n.attr
                if member in FOREIGN_IMPORTS[ref[1]]:return ('foreign',ref[1],member)
            if ref and ref[0] in ('local_module','local_namespace'):
                target=self.modules[ref[1]]
                if n.attr in getattr(target.tree,'_so_platform_omitted',set()):self.fail(n,'Windows-only export unavailable on Linux target: '+target.name+'.'+n.attr,sc.module)
                if ref[0]=='local_namespace':
                    child=ref[1]+'.'+n.attr
                    if ref[2]==child or ref[2].startswith(child+'.'):
                        if n.attr in target.bindings and target.imports.get(n.attr)!=('local_module',child):self.fail(n,'package attribute shadows imported submodule',sc.module)
                        if child not in self.modules:self.fail(n,'unresolved package namespace '+child,sc.module)
                        return ('local_module',child) if child==ref[2] else ('local_namespace',child,ref[2])
                if n.attr in target.bindings:
                    if n.attr=='__getattr__' and target.deferred_module_hook:self.fail(n,'deferred module hook is not callable in closed-world linkage',sc.module)
                    if n.attr in target.imports and n.attr not in target.value_imports:return target.imports[n.attr]
                    return ('local_export',ref[1],n.attr)
                if target.deferred_module_hook:self.fail(n,'dynamic module attribute requires deferred hook: '+target.name+'.'+n.attr,sc.module)
            if ref and ref[0] in ('class','local_export') and n.attr in self.modules[ref[1]].classmethods.get(ref[2],{}):return ('classmethod',ref[1],ref[2],n.attr)
            if ref and ref[0] in ('class','local_export') and ref[2] in self.modules[ref[1]].classes:
                m=self.modules[ref[1]];c=ref[2]
                if c in m.enum_members:
                    if n.attr in m.enum_members[c]:return ('enum_member',m.name,c,n.attr)
                    if n.attr=='__name__':return None
                    self.fail(n,'unlinked enum class member: '+n.attr,sc.module)
                owner=self.method_owner(m,c,n.attr)
                if owner and n.attr in owner[0].static_methods.get(owner[1],{}):return ('staticmethod',owner[0].name,owner[1],n.attr)
                field=self.class_constant_owner(m,c,n.attr)
                if field:return ('class_constant',field[0].name,field[1],n.attr)
        return None
    def get(self,sc,name):
        if name in sc.captures and name not in sc.locals:
            depth=sc.capture_depth[name]
            return 'getcapture:'+name if depth==1 else 'capture_get:'+str(depth)+':'+name
        return ('get:' if sc.local(name) else 'getg:')+(name if sc.local(name) else sc.module.name+'.'+name)
    def put(self,sc,name):
        if name in sc.nonlocals:return 'capture_put:'+str(sc.capture_depth[name])+':'+name
        return ('put:' if sc.local(name) else 'putg:')+(name if sc.local(name) else sc.module.name+'.'+name)
    def failed(self,typ,value):return self.pure(typ,value if typ=='String' else 'SFError{'+value+'}')
    def checked_continuation(self,action,typ,cap,v,body):
        """Emit one error-propagating continuation with an already allocated value."""
        k=self.fn(typ,[('bad','Bool',False),v,*cap],['match bad:','  case True{}:','    '+self.failed(typ,v),'  case False{}:',*self.indent(body,4)])
        return self.do(typ,[(v,'String',action)],[self.call(k,'Service.is_error('+v+')',v,*cap)])
    def check(self,action,typ,cap,cont,*,allow_error=False):
        """Evaluate once, propagate an error, then enter explicit continuation."""
        v=self.fresh('r')
        if allow_error:return self.do(typ,[(v,'String',action)],cont(v))
        return self.checked_continuation(action,typ,cap,v,cont(v))
    def evals(self,actions,typ,cap,final,values=()):
        # Build the same left-to-right runtime chain from the inside out.
        # Python recursion proportional to argument count used to make large
        # field tables fail even though each individual expression was valid.
        # Allocate names first, retaining the original evaluation/capture order.
        initial=list(values)
        refs=[self.fresh('r') for _ in actions]
        body=final(initial+refs)
        for i in range(len(actions)-1,-1,-1):
            body=self.checked_continuation(actions[i],typ,cap+initial+refs[:i],refs[i],body)
        return body
    def eval_nodes(self,nodes,sc,typ,cap,final):return self.evals([self.call(self.expr(n,sc),'frame') for n in nodes],typ,cap,final)
    def truth(self,value,typ,cap,yes,no):
        k=self.fn(typ,[('flag','Bool',False),*cap],['match flag:','  case True{}:',*self.indent(yes,4),'  case False{}:',*self.indent(no,4)])
        b=self.fresh('b');return self.do(typ,[(b,'Bool','Service.truth('+value+')')],[self.call(k,b,*cap)])
    def method_owner(self,mod,cls,name,*,property_=False):
        # Resolve against the lexical owner, not a copied AST or caller globals.
        while True:
            table=mod.properties if property_ else mod.classes
            if name in table.get(cls,{}):return mod,cls,table[cls][name]
            base=mod.base_classes.get(cls)
            if base is None:return None
            mod,cls=self.modules[base[0]],base[1]
    def class_family(self,mod,cls):
        rows=[]
        for m in self.modules.values():
            for c in m.classes:
                ancestor=(m.name,c)
                while ancestor is not None:
                    if ancestor==(mod.name,cls):rows.append((m,c));break
                    ancestor=self.modules[ancestor[0]].base_classes.get(ancestor[1])
        return rows
    def method_rows(self,name,*,property_=False,family=None):
        rows=family if family is not None else [(m,c) for m in self.modules.values() for c in m.classes]
        return [(m,c,*owner) for m,c in rows if (owner:=self.method_owner(m,c,name,property_=property_)) is not None]
    def linked_inheritance(self):
        return any(m.base_classes for m in self.modules.values())
    def linked_method_call(self,n,sc,name,rows,*,native_fallback=None):
        # Evaluate receiver and all explicit arguments once. Bind defaults
        # only after resolving the actual class, including override signatures.
        if self.expanded_call(n) or any(f.args.kwarg or f.args.vararg for _,_,_,_,f in rows):
            if native_fallback is not None:self.fail(n,"context method overload with variadic source dispatch not reviewed",sc.module)
            return self.packed_method_call(n,sc,name,rows)
        explicit=[*n.args,*(k.value for k in n.keywords)]
        def dispatch(v):
            cap=['frame',*v];receiver=v[0]
            def bad(kind,msg):return self.check(self.rawtext('text',msg),'String',cap,lambda r:[self.raw('error:'+kind,[r])])
            def branch(i):
                if i==len(rows):
                    if native_fallback is not None:return native_fallback(v)
                    fail=[self.raw('method_error:'+name,[receiver])]
                    # A linked source class and an ordinary FILE may both
                    # expose read/write/flush/close (SLH closure has a
                    # source write()). Preserve actual FILE effects by kind.
                    if name in ('read','write','flush','close') and len(explicit)==(1 if name=='write' else 0) and not n.keywords:
                        return self.check(self.raw('is_file_handle',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,[self.raw('file_'+name,[receiver,*v[1:]])],fail))
                    return fail
                m,c,owner,oc,f=rows[i]
                try:
                    if f.args.vararg:self.fail(n,'variadic method not reviewed',sc.module)
                    p,d,po,k=self.params(f,1);nodes,order=self.bind_call(n,p,d,posonly=po,kwonly=k,sc=sc)
                except TranslationError:yes=bad('TypeError','invalid '+name+' arguments')
                else:
                    def invoke(extra):
                        args=[(*v[1:],*extra)[j] for j in order]
                        return self.check(self.raw('module',['frame']),'String',list(dict.fromkeys(cap+args)),lambda root:[self.call(self.label(owner,oc+'.'+name),root,receiver,*args)])
                    yes=self.eval_nodes(nodes[len(explicit):],sc,'String',cap,invoke)
                return self.check(self.raw('isclass:'+m.name+'.'+c,[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
            return branch(0)
        return self.fn('String',['frame'],self.eval_nodes([n.func.value,*explicit],sc,'String',['frame'],dispatch))
    def bound_method_reflection(self,n,sc,name,rows,*,strict=False):
        # Reflected bound methods share the ordinary packed argument binder.
        # Remove precisely the bound receiver from the source signature.
        for m,c,owner,oc,f in rows:
            if getattr(f,"_so_contextmanager_yield",None):self.fail(n,"contextmanager cannot escape as reflected descriptor",sc.module)
            a=f.args
            if not a.args and not a.posonlyargs:
                self.fail(n,'reflected method has no receiver',sc.module)
            label=self.label(owner,oc+'.@bound:'+name)
            if label in self.callback_targets:continue
            adapter=copy.deepcopy(f);sig=adapter.args
            if len(sig.defaults)==len(sig.posonlyargs)+len(sig.args):sig.defaults.pop(0)
            (sig.posonlyargs if sig.posonlyargs else sig.args).pop(0)
            self.register_callback(label,adapter,Scope(owner,set(),set()))
            args=['arg'+str(i) for i in range(len(self.params(adapter)[0]))]
            self.fn('String',['module','parent',*args],self.check(self.raw('get:__so_bound_receiver',['parent']),'String',['module',*args],lambda receiver:[self.call(self.label(owner,oc+'.'+name),'module',receiver,*args)]),name=label)
        def dispatch(v):
            cap=['frame',*v]
            def branch(i):
                if i==len(rows):return [self.contextual_attribute('attr:'+name,[v[0]]) if strict else self.contextual_attribute('getattr_default',v)]
                m,c,owner,oc,f=rows[i];label=self.label(owner,oc+'.@bound:'+name)
                def bind(env):
                    return self.check(self.raw('put:__so_bound_receiver',[env,v[0]]),'String',cap+[env],lambda _:self.check(self.raw('callback:'+label,[env]),'String',cap,lambda callback:[self.contextual_attribute('getattr_default',[v[0],v[1],callback])]))
                yes=self.check(self.raw('frame',['frame']),'String',cap,bind)
                return self.check(self.raw('isclass:'+m.name+'.'+c,[v[0]]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
            return branch(0)
        return self.fn('String',['frame'],self.eval_nodes(n.args,sc,'String',['frame'],dispatch))
    def http_client_method(self,n,sc,name):
        # Dispatch through the existing packed binder so user-defined request
        # methods (including variadic signatures) retain their own semantics.
        definitions={
            'request':'def f(self, method, url, body=None, headers={}, *, encode_chunked=False): pass',
            'getresponse':'def f(self): pass',
            'begin':'def f(self): pass',
            'connect':'def f(self): pass',
            'getpeercert':'def f(self,binary_form=False): pass',
            'getheader':'def f(self, name, default=None): pass',
            'getheaders':'def f(self): pass',
        }
        spec=ast.parse(definitions[name]).body[0];rows=self.method_rows(name)
        def native(args):
            if name in ('request','connect'):
                self.wait_runtime=True
                return self.check(self.raw('http_client_'+name,args),'String',[],lambda conn:[self.call('SOAsync.poll',text('http_client_poll'),conn)])
            if name=='begin':
                self.wait_runtime=True
                return self.check(self.raw('http_response_begin',args),'String',[],lambda resp:[self.call('SOAsync.poll',text('http_response_poll'),resp)])
            cmd={'getresponse':'http_client_response','getheader':'http_client_getheader','getheaders':'http_client_getheaders','getpeercert':'http_client_peer'}[name]
            return [self.raw(cmd,args)]
        def fallback(pos,kw,caps):
            return self.bind_packed(sc,spec,pos,kw,caps,native)
        return self.packed_method_call(n,sc,name,rows,native_fallback=fallback)
    def url_response_call(self,n,sc,name,rows):
        if any(isinstance(a,ast.Starred) for a in n.args) or any(k.arg is None for k in n.keywords):self.fail(n,"URL method expansion not linked",sc.module)
        explicit=[*n.args,*(k.value for k in n.keywords)]
        def dispatch(v):
            cap=["frame",*v];receiver=v[0]
            def bad(kind,msg):return self.check(self.rawtext("text",msg),"String",cap,lambda r:[self.raw("error:"+kind,[r])])
            def bind(params,defaults,po,kw,invoke):
                try:nodes,order=self.bind_call(n,params,defaults,posonly=po,kwonly=kw,sc=sc)
                except TranslationError:return bad("TypeError","invalid "+name+" arguments")
                return self.eval_nodes(nodes[len(explicit):],sc,"String",cap,lambda extra:invoke([(*v[1:],*extra)[i] for i in order]))
            def branch(i):
                if i==len(rows):
                    fail=[self.raw("method_error:"+name,[receiver])]
                    if name=="close":
                        filecall=bind([],{},[],[],lambda _:[self.raw("file_close",[receiver])])
                        return self.check(self.raw("is_file_handle",[receiver]),"String",cap,lambda flag:self.truth(flag,"String",cap,filecall,fail))
                    return fail
                m,c,owner,oc,f=rows[i];p,d,po,kw=self.params(f,1)
                if f.args.vararg or f.args.kwarg:self.fail(n,"variadic URL override not linked",sc.module)
                yes=bind(p,d,po,kw,lambda args:self.check(self.raw("module",["frame"]),"String",list(dict.fromkeys(cap+args)),lambda root:[self.call(self.label(owner,oc+"."+name),root,receiver,*args)]))
                return self.check(self.raw("isclass:"+m.name+"."+c,[receiver]),"String",cap,lambda flag:self.truth(flag,"String",cap,yes,branch(i+1)))
            p,d=(["size"],{"size":-1}) if name=="read" else ([],{})
            yes=bind(p,d,[],[],lambda args:[self.raw("url_"+name,[receiver,*args])])
            normal=self.check(self.raw("is_url_response",[receiver]),"String",cap,lambda flag:self.truth(flag,"String",cap,yes,branch(0)))
            if name=='close' and self.has_foreign_domain('http.client'):
                close=bind([],{},[],[],lambda _:[self.raw('http_client_close',[receiver])])
                normal=self.check(self.raw('http_client_is',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,close,normal))
            if name=='close' and self.has_foreign_domain('sqlite3'):
                close=bind([],{},[],[],lambda _:[self.raw('sqlite_close',[receiver])])
                return self.check(self.raw('sqlite_is_resource',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,close,normal))
            return normal
        return self.fn("String",["frame"],self.eval_nodes([n.func.value,*explicit],sc,"String",["frame"],dispatch))
    def super_call(self,n,sc):
        target=n.func.value;cls=getattr(sc,'cls',None)
        if not cls or target.args or target.keywords or sc.local('super') or 'super' in sc.module.bindings:self.fail(n,'super requires unshadowed zero-argument instance dispatch',sc.module)
        if any(isinstance(x,ast.Name) and x.id=='self' and isinstance(x.ctx,(ast.Store,ast.Del)) for x in ast.walk(sc.module.classes[cls].get(getattr(sc,'method_name',''),ast.Pass()))):self.fail(n,'super receiver rebound',sc.module)
        if cls in sc.module.dict_delegates:
            if n.func.attr!='__init__' or getattr(sc,'method_name',None)!='__init__' or len(n.args)>1 or n.keywords or self.expanded_call(n):self.fail(n,'dict base initializer requires at most one positional mapping',sc.module)
            return self.fn('String',['frame'],self.eval_nodes([mkname('self'),*n.args],sc,'String',['frame'],lambda v:[self.raw('dict_base_init',v)]))
        base=sc.module.base_classes.get(cls)
        if base is None:self.fail(n,'super has no linked base',sc.module)
        owner=self.method_owner(self.modules[base[0]],base[1],n.func.attr)
        if owner is None:self.fail(n,'super method unavailable: '+n.func.attr,sc.module)
        mod,c,f=owner
        return self.user_call(n,sc,mod,c+'.'+n.func.attr,f,receiver=mkname('self'))
    def class_constant_owner(self,mod,cls,name):
        while True:
            if name in mod.class_constants.get(cls,{}):return mod,cls
            if name in mod.classes.get(cls,{}) or name in mod.properties.get(cls,{}) or name in mod.classmethods.get(cls,{}):return None
            base=mod.base_classes.get(cls)
            if base is None:return None
            mod,cls=self.modules[base[0]],base[1]
    @staticmethod
    def class_constant_key(mod,cls,name):return mod.name+'.__so_class_constant_'+cls+'.'+name
    def class_constant_candidates(self,name):
        if not any(name in fields for m in self.modules.values() for fields in m.class_constants.values()):return []
        return [(m,c,*owner) for m in self.modules.values() for c in m.classes if (owner:=self.class_constant_owner(m,c,name)) is not None]
    def class_constant_read(self,name,value,cap,fallback):
        rows=self.class_constant_candidates(name)
        def branch(i):
            if i==len(rows):return fallback
            m,c,owner,oc=rows[i]
            yes=self.check(self.raw('getg:'+self.class_constant_key(owner,oc,name),['frame']),'String',cap,lambda default:self.check(self.rawtext('text',name),'String',[*cap,default],lambda key:[self.contextual_attribute('getattr_default',[value,key,default])]))
            return self.check(self.raw('isclass:'+m.name+'.'+c,[value]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
        return branch(0)
    def property_candidates(self,name):
        return [(m,c) for m,c,_,_,_ in self.method_rows(name,property_=True)]
    def has_task_local_domain(self):
        # Keep existing SEH and unrelated programs byte-for-byte unchanged.
        if not hasattr(self,"_task_local_domain"):
            self._task_local_domain=any(isinstance(n,ast.Call) and self.lookup_binding(n.func,Scope(m,top=True))==('foreign','threading','local') for m in self.modules.values() for n in ast.walk(m.tree))
        return self._task_local_domain
    def contextual_attribute(self,cmd,args):
        return self.raw('ctx_'+cmd,['frame',*args]) if self.has_task_local_domain() else self.raw(cmd,args)
    def read_attribute(self,name,value,cap):
        candidates=self.property_candidates(name)
        def branch(i):
            if i==len(candidates):return self.class_constant_read(name,value,cap,[self.contextual_attribute('attr:'+name,[value])])
            mod,cls=candidates[i]
            owner,oc,_=self.method_owner(mod,cls,name,property_=True)
            yes=self.check(self.raw('module',['frame']),'String',cap,lambda root:[self.call(self.label(owner,oc+'.@property:'+name),root,value)])
            return self.check(self.raw('isclass:'+mod.name+'.'+cls,[value]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
        from .service_dynamic_imports import attribute
        return attribute(self,name,value,cap,branch(0))
    def dynamic_record_constructors(self):
        if not hasattr(self,'_dynamic_record_constructors'):
            self._dynamic_record_constructors=any(isinstance(n,ast.Attribute) and n.attr=='__init__' and isinstance(n.ctx,ast.Store) for m in self.modules.values() for n in ast.walk(m.tree))
        return self._dynamic_record_constructors

    def record_type_value(self,ref):
        if not self.dynamic_record_constructors() or not ref or ref[0] not in ('class','local_export'):return None
        if ref[2] in self.modules[ref[1]].frozen_records:return ref[1]+'.'+ref[2]
        return None

    def enum_type_key(self,ref):
        if ref==('foreign','enum','Enum'):return 'enum.Enum'
        if ref and ref[0] in ('class','local_export') and ref[2] in self.modules[ref[1]].enum_members:return ref[1]+'.'+ref[2]
        return None

    @staticmethod
    def annotation_domain(mod):
        return any(b[:2]==('foreign','typing') and b[2] in (None,'get_type_hints','get_origin','get_args','TypeVar') for b in mod.imports.values())

    def annotation_type_key(self,ref):
        key=self.reflected_type_key(ref)
        if key:return key
        if ref in (('foreign','types','UnionType'),('foreign','pathlib','Path'),('foreign','pathlib','PurePosixPath')):return ref[1]+'.'+ref[2]
        if ref in (('foreign','typing','Any'),('foreign','typing','Mapping'),('foreign','typing','ClassVar'),('foreign','dataclasses','InitVar'),('foreign','collections.abc','Mapping')):return ref[1]+'.'+ref[2]
        return None

    def annotation_shape(self,n,sc):
        # Closed annotation syntax. No evaluation of arbitrary Python text.
        if isinstance(n,ast.Constant):
            if n.value is None:return ('type','builtins.NoneType')
            if n.value is Ellipsis:return ('ellipsis',)
            if isinstance(n.value,str):
                try:return self.annotation_shape(ast.parse(n.value,mode='eval').body,sc)
                except (SyntaxError,RecursionError):return None
            return None
        if isinstance(n,ast.BinOp) and isinstance(n.op,ast.BitOr):
            left=self.annotation_shape(n.left,sc);right=self.annotation_shape(n.right,sc)
            if left and right:return ('union',left,right)
            return None
        if isinstance(n,ast.Subscript):
            base=self.annotation_type_key(self.lookup_binding(n.value,sc))
            if base not in ('builtins.tuple','builtins.list','builtins.dict','builtins.set','builtins.type','typing.Mapping','collections.abc.Mapping','typing.ClassVar','dataclasses.InitVar'):return None
            items=n.slice.elts if isinstance(n.slice,ast.Tuple) else [n.slice]
            args=tuple(self.annotation_shape(x,sc) for x in items)
            if not args or not all(args):return None
            if base in ('builtins.dict','typing.Mapping','collections.abc.Mapping') and len(args)!=2:return None
            if base not in ('builtins.tuple','builtins.dict','typing.Mapping','collections.abc.Mapping') and len(args)!=1:return None
            return ('generic',base,*args)
        key=self.annotation_type_key(self.lookup_binding(n,sc))
        if key:return ('type',key)
        return None

    def emit_annotation(self,shape,sc):
        def E(body):return self.fn('String',['frame'],body)
        kind=shape[0]
        if kind=='type':
            key=shape[1]
            # The type ref is the same canonical descriptor as type(instance).
            # Class metadata is resolved from the linked declaration, never eval().
            return E([self.raw('type_ref:'+key,['frame'])])
        if kind=='ellipsis':return E([self.raw('annotation_ellipsis',['frame'])])
        if kind=='union':
            actions=[self.call(self.emit_annotation(x,sc),'frame') for x in shape[1:]]
            return E(self.evals(actions,'String',['frame'],lambda v:[self.raw('annotation_union',['frame',*v])]))
        origin=shape[1];args=shape[2:]
        actions=[self.raw('type_ref:'+origin,['frame']),*[self.call(self.emit_annotation(x,sc),'frame') for x in args]]
        return E(self.evals(actions,'String',['frame'],lambda v:[self.raw('annotation_generic',['frame',*v])]))

    def type_hints_expr(self,node,sc):
        # Only record declarations have reviewed annotation storage. Emit a
        # dispatch to their actual linked class identity, not field-name guesses.
        rows=[]
        for m in self.modules.values():
            scope=Scope(m,top=True)
            for cls in m.frozen_records:
                declared=next((x for x in m.tree.body if isinstance(x,ast.ClassDef) and x.name==cls),None)
                if declared is None:continue
                hints=[]
                for st in declared.body:
                    if isinstance(st,ast.AnnAssign) and isinstance(st.target,ast.Name):
                        hints.append((st.target.id,self.annotation_shape(st.annotation,scope)))
                rows.append((m,cls,hints))
        def get(value):
            cap=['frame',value]
            def branch(i):
                if i==len(rows):
                    return self.check(self.rawtext('text','get_type_hints requires a linked record declaration'),'String',[],lambda msg:[self.raw('error:TypeError',[msg])])
                m,cls,hints=rows[i];scope=Scope(m,top=True)
                if any(shape is None for _,shape in hints):
                    yes=self.check(self.rawtext('text','unresolved or unsupported type annotation in '+m.name+'.'+cls),'String',[],lambda msg:[self.raw('error:TypeError',[msg])])
                else:
                    actions=[a for name,shape in hints for a in (self.rawtext('text',name),self.call(self.emit_annotation(shape,scope),'frame'))]
                    yes=self.evals(actions,'String',['frame'],lambda vals:[self.raw('dict',vals)])
                return self.check(self.raw('type_is:'+m.name+'.'+cls,[value]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
            return branch(0)
        ref=self.lookup_binding(node,sc)
        key=self.annotation_type_key(ref)
        action=self.raw('type_ref:'+key,['frame']) if key else self.call(self.expr(node,sc),'frame')
        return self.fn('String',['frame'],self.check(action,'String',['frame'],get))

    def reflected_type_key(self,ref):
        if not ref:return None
        enum=self.enum_type_key(ref)
        if enum:return enum
        if ref[0]=='builtin' and ref[1] in ('type','str','int','bool','float','bytes','bytearray','complex','dict','list','tuple','set','frozenset','object'):
            return 'builtins.'+ref[1]
        if ref[0] in ('class','local_export') and (ref[2] in self.modules[ref[1]].frozen_records or ref[2] in self.modules[ref[1]].mapping_delegates or ref[2] in self.modules[ref[1]].dict_delegates):
            return self.modules[ref[1]].name+'.'+ref[2]
        return None

    def expr(self,n,sc):
        if hasattr(n,'_so_record_factory_module'):
            owner=self.modules[n._so_record_factory_module]
            if sc.init and not n._so_record_factory_simple:self.fail(n,'non-container record factory during module initialization needs declaration-order linkage',owner)
            # The native frame supplies the root store; lexical lookup belongs to the factory's defining module.
            n=copy.deepcopy(n)
            del n._so_record_factory_module
            return self.expr(n,Scope(owner,top=True,init=sc.init))
        self.current=sc.module
        ref=getattr(n,'_so_static_callable_ref',None)
        if ref is not None:return self.static_callable_expr(n,sc,ref)
        def E(body):return self.fn('String',['frame'],body)
        def op(name,nodes):return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda vals:[self.raw(name,vals)]))
        if getattr(n,'_so_dataclass_missing',False):return E([self.raw('dataclass_missing',['frame'])])
        if hasattr(n,'_so_record_factory_descriptor'):
            owner_name,cls,field_name,target,body=n._so_record_factory_descriptor
            owner=self.modules[owner_name]
            ref=self.lookup_binding(target,Scope(owner,top=True))
            key=(owner_name,cls,field_name) if isinstance(target,ast.Lambda) else tuple(ref or (owner_name,cls,field_name))
            label='SOF.f'+hashlib.sha256(repr(('record_factory',key)).encode()).hexdigest()[:20]
            if label not in self.callback_targets:
                sig=ast.parse('def factory(): pass').body[0]
                self.register_callback(label,sig,Scope(owner))
                action=self.expr(body,Scope(owner,top=True))
                self.fn('String',['module','parent'],[self.call(action,'module')],name=label)
            cache_owner=owner_name if isinstance(target,ast.Lambda) else ref[1] if ref and ref[0] in ('class','local_export','classmethod','staticmethod') else '@record_factory'
            return E(self.check(self.raw('module_handle:'+cache_owner,['frame']),'String',[],lambda handle:[self.raw('module_callback:'+label,[handle])]))
        if isinstance(n,ast.Constant):
            if hasattr(n,'_so_default_key'):return E([self.raw('getg:'+n._so_default_key,['frame'])])
            x=n.value
            if x is None:return E([self.raw('none')])
            if type(x) is bool:return E([self.raw('true' if x else 'false')])
            if type(x) is int:
                if len(str(abs(x)))>SERVICE_MAX_INT_DIGITS:self.fail(n,f'integer literal exceeds reviewed {SERVICE_MAX_INT_DIGITS}-digit object domain',sc.module)
                return E([self.rawtext('integer',str(x))])
            if type(x) in (float,complex):
                values=(x,) if type(x) is float else (x.real,x.imag)
                if not all(math.isfinite(v) for v in values):self.fail(n,'nonfinite numeric literal outside reviewed domain',sc.module)
                return E([self.rawtext('float_bits' if type(x) is float else 'complex_bits',''.join(struct.pack('>d',v).hex() for v in values))])
            if type(x) is bytes:return E([self.rawtext('bytes',x.hex())])
            if type(x) is str and x.isascii() and '\x00' not in x:return E([self.rawtext('text',x)])
            if type(x) is str and not any(0xd800<=ord(ch)<=0xdfff for ch in x):return E([self.rawtext('text_hex',x.encode('utf-8').hex())])
            self.fail(n,'literal outside native object domain',sc.module)
        if isinstance(n,ast.Name):
            ref=self.lookup_binding(n,sc)
            if ref:
                if ref==('foreign','dataclasses','MISSING'):return E([self.raw('dataclass_missing',['frame'])])
                key=self.enum_type_key(ref)
                if key:return E([self.raw(('type_ref:' if key=='enum.Enum' else 'enum_type_get:')+key,['frame'])])
                key=self.record_type_value(ref)
                if key:return E([self.raw('record_type_get:'+key,['frame'])])
                if self.annotation_domain(sc.module) or ref==('foreign','types','UnionType'):
                    key=self.annotation_type_key(ref)
                    if key:return E([self.raw('type_ref:'+key,['frame'])])
                if getattr(n,"_so_http_factory",False):return self.http_factory(n,sc,ref)
                if not sc.init and self.static_callable_spec(ref) is not None:return self.static_callable_expr(n,sc,ref)
                if ref[:2]==('foreign','socket') and ref[2] in ('SHUT_RD','SHUT_WR','SHUT_RDWR'):return E([self.rawtext('integer',str(('SHUT_RD','SHUT_WR','SHUT_RDWR').index(ref[2])))])
                if ref and ref[:2]==('foreign','decimal') and ref[2] in ('ROUND_HALF_EVEN','ROUND_CEILING'):return E([self.rawtext('text',ref[2])])
                if ref and ref[0]=='foreign' and ref[2] in OS_CONSTANTS.get(ref[1],set()):return E([self.raw('os_const:'+ref[2])])
                if ref and ref[:2]==('foreign','subprocess') and ref[2] in PROCESS_CONSTANTS:return E([self.rawtext('integer',str(PROCESS_CONSTANTS[ref[2]]))])
                if ref==('foreign','psutil','STATUS_ZOMBIE'):return E([self.rawtext('text','zombie')])
                if ref and ref[:2]==('foreign','ssl') and ref[2] in TLS_CONSTANTS:return E([self.rawtext('integer',str(TLS_CONSTANTS[ref[2]]))])
                if ref==('foreign','sqlite3','Row'):return E([self.raw('sqlite_row_factory')])
                if ref==('foreign','os','environ'):return E([self.raw('environment')])
                if ref==('foreign','fdb',None):return E([self.raw('fdb_module')])
                if ref[0]=='local_export' and ref[2] not in self.modules[ref[1]].functions and ref[2] not in self.modules[ref[1]].classes and ref[2] not in self.modules[ref[1]].errors:return E([self.raw('getg:'+ref[1]+'.'+ref[2],['frame'])])
                self.fail(n,'static callable/import escapes as value: '+n.id,sc.module)
            if n.id=='__file__' and not sc.local(n.id) and n.id not in sc.module.bindings:return E([self.rawtext('module_file',sc.module.path)])
            if n.id=='__name__' and not sc.local(n.id) and n.id not in sc.module.bindings:return E([self.rawtext('text',sc.module.name)])
            return E([self.raw(self.get(sc,n.id),['frame'])])
        if isinstance(n,ast.Attribute):
            if getattr(n,'_so_callback_default',False):
                rows=self.method_rows(n.attr)
                if not rows:self.fail(n,'optional callable default has no linked method',sc.module)
                if self.class_constant_candidates(n.attr) or self.property_candidates(n.attr) or any(n.attr in owner.static_methods.get(oc,{}) for _,_,owner,oc,_ in rows):self.fail(n,'optional callable default mixes descriptor kinds',sc.module)
                call=ast.Call(func=mkname('getattr'),args=[n.value,const(n.attr),const(None)],keywords=[])
                return self.bound_method_reflection(call,sc,n.attr,rows)
            if getattr(self,'contextmanager_declared',False):
                from .service_contextmanager import potentially_marked
                if potentially_marked(self,n.value,n.attr,sc):self.fail(n,'contextmanager descriptor escapes direct with invocation',sc.module)
            if n.attr=='st_mode' and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='stat' and not n.value.args and not n.value.keywords and not self.method_rows('stat'):
                return op('path_stat_mode',[n.value.func.value])
            if n.attr=='__name__' and isinstance(n.value,ast.Attribute) and n.value.attr=='__class__':
                return op('type_name',[n.value.value])
            if n.attr=='__name__' and isinstance(n.value,ast.Call) and self.lookup_binding(n.value.func,sc)==('builtin','type') and len(n.value.args)==1 and not n.value.keywords:
                return op('type_name',n.value.args)
            ref=self.lookup_binding(n,sc)
            if ref==('foreign','dataclasses','MISSING'):return E([self.raw('dataclass_missing',['frame'])])
            if ref and ref[0]=='enum_member':return E([self.raw('enum_member_get:'+ref[1]+'.'+ref[2]+':'+ref[3],['frame'])])
            key=self.enum_type_key(ref)
            if key:return E([self.raw(('type_ref:' if key=='enum.Enum' else 'enum_type_get:')+key,['frame'])])
            key=self.record_type_value(ref)
            if key:return E([self.raw('record_type_get:'+key,['frame'])])
            if self.annotation_domain(sc.module) or ref==('foreign','types','UnionType'):
                key=self.annotation_type_key(ref)
                if key:return E([self.raw('type_ref:'+key,['frame'])])
            if ref and getattr(n,"_so_http_factory",False):return self.http_factory(n,sc,ref)
            if not sc.init and self.static_callable_spec(ref) is not None:return self.static_callable_expr(n,sc,ref)
            if ref and ref[0]=='local_export' and ref[2] not in self.modules[ref[1]].functions and ref[2] not in self.modules[ref[1]].classes:return E([self.raw('getg:'+ref[1]+'.'+ref[2],['frame'])])
            if ref and ref[:2]==('foreign','http') and ref[2] in HTTP_STATUS_VALUES:return E([self.rawtext('integer',str(HTTP_STATUS_VALUES[ref[2]]))])
            if ref and ref[:2]==('foreign','socket') and ref[2] in ('SHUT_RD','SHUT_WR','SHUT_RDWR'):return E([self.rawtext('integer',str(('SHUT_RD','SHUT_WR','SHUT_RDWR').index(ref[2])))])
            if ref and ref[:2]==('foreign','decimal') and ref[2] in ('ROUND_HALF_EVEN','ROUND_CEILING'):return E([self.rawtext('text',ref[2])])
            if ref and ref[0]=='foreign' and ref[2] in OS_CONSTANTS.get(ref[1],set()):return E([self.raw('os_const:'+ref[2])])
            if ref and ref[:2]==('foreign','subprocess') and ref[2] in PROCESS_CONSTANTS:return E([self.rawtext('integer',str(PROCESS_CONSTANTS[ref[2]]))])
            if ref==('foreign','psutil','STATUS_ZOMBIE'):return E([self.rawtext('text','zombie')])
            if ref and ref[:2]==('foreign','ssl') and ref[2] in TLS_CONSTANTS:return E([self.rawtext('integer',str(TLS_CONSTANTS[ref[2]]))])
            if ref==('foreign','sqlite3','Row'):return E([self.raw('sqlite_row_factory')])
            if ref==('foreign','os','environ'):return E([self.raw('environment')])
            if ref==('foreign','sys','platform'):return E([self.rawtext('text','linux')])
            if ref==('foreign','sys','maxsize'):return E([self.raw('sys_maxsize')])
            if ref==('foreign','sys','executable'):return E([self.raw('sys_executable')])
            if ref==('foreign','os','name'):return E([self.rawtext('text','posix')])
            if ref==('foreign','os','pathsep'):return E([self.rawtext('text',':')])
            if ref==('foreign','datetime','timezone.utc'):return E([self.raw('datetime_utc')])
            if ref and ref[0]=='class_constant':return E([self.raw('getg:'+self.class_constant_key(self.modules[ref[1]],ref[2],ref[3]),['frame'])])
            if ref and ref[0] in ('classmethod','staticmethod','type_only'):self.fail(n,'static descriptor/type escapes runtime binding',sc.module)
            return E(self.eval_nodes([n.value],sc,'String',['frame'],lambda v:self.read_attribute(n.attr,v[0],['frame',*v])))
        if self.annotation_domain(sc.module) and (isinstance(n,ast.Subscript) or isinstance(n,ast.BinOp) and isinstance(n.op,ast.BitOr)):
            shape=self.annotation_shape(n,sc)
            if shape:return self.emit_annotation(shape,sc)
        if isinstance(n,ast.Subscript):
            if isinstance(n.slice,ast.Slice):return op('slice',[n.value,n.slice.lower or const(None),n.slice.upper or const(None),n.slice.step or const(None)])
            return op('index',[n.value,n.slice])
        if isinstance(n,ast.BinOp) and isinstance(n.op,ast.Pow):
            self.integer_runtime=True;self.power_runtime=True
            return E(self.eval_nodes([n.left,n.right],sc,'String',['frame'],lambda v:[self.call('SOInt.power',*v)]))
        if isinstance(n,ast.BinOp) and type(n.op) in BINOPS:return op(BINOPS[type(n.op)],[n.left,n.right])
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.Invert):return op('bit_invert',[n.operand])
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.Not,ast.USub)):return op('not' if isinstance(n.op,ast.Not) else 'neg',[n.operand])
        if isinstance(n,ast.Compare):
            if (len(n.ops)==1 and isinstance(n.ops[0],(ast.In,ast.NotIn)) and isinstance(n.left,ast.Call)
                    and self.lookup_binding(n.left.func,sc)==('builtin','type') and len(n.left.args)==1 and not n.left.keywords
                    and isinstance(n.comparators[0],ast.Tuple) and all((ref:=self.lookup_binding(t,sc)) and ref[0]=='builtin' and self.reflected_type_key(ref) for t in n.comparators[0].elts)):
                keys=[self.reflected_type_key(self.lookup_binding(t,sc)) for t in n.comparators[0].elts]
                def match(v):
                    def compare(t):
                        return self.evals([self.raw('type_ref:'+k,['frame']) for k in keys],'String',['frame',t],lambda refs:self.check(self.raw('tuple',refs),'String',[t],lambda group:self.check(self.raw('in',[t,group]),'String',[],lambda flag:[self.raw('not',[flag])]) if isinstance(n.ops[0],ast.NotIn) else [self.raw('in',[t,group])]))
                    return self.check(self.raw('type_of',['frame',*v]),'String',['frame'],compare)
                return E(self.eval_nodes(n.left.args,sc,'String',['frame'],match))
            if len(n.ops)==1 and isinstance(n.ops[0],(ast.Is,ast.IsNot)) and isinstance(n.left,ast.Call) and self.lookup_binding(n.left.func,sc)==('builtin','type') and len(n.left.args)==1 and not n.left.keywords and isinstance(n.comparators[0],ast.Name) and n.comparators[0].id in ('int','bool','str','dict','list','tuple','set') and not sc.local(n.comparators[0].id) and n.comparators[0].id not in sc.module.bindings:
                cmd='isexact:'+n.comparators[0].id
                if isinstance(n.ops[0],ast.Is):return op(cmd,n.left.args)
                return E(self.eval_nodes(n.left.args,sc,'String',['frame'],lambda v:self.check(self.raw(cmd,v),'String',[],lambda flag:[self.raw('not',[flag])])))
            if len(n.ops)==1 and isinstance(n.ops[0],(ast.Is,ast.IsNot,ast.Eq,ast.NotEq)):
                left,right=n.left,n.comparators[0]
                if isinstance(right,ast.Call) and self.lookup_binding(right.func,sc)==('builtin','type'):left,right=right,left
                if isinstance(left,ast.Call) and self.lookup_binding(left.func,sc)==('builtin','type') and len(left.args)==1 and not left.keywords:
                    key=self.reflected_type_key(self.lookup_binding(right,sc))
                    if key:
                        negate=isinstance(n.ops[0],(ast.IsNot,ast.NotEq))
                        return E(self.eval_nodes(left.args,sc,'String',['frame'],lambda v:self.check(self.raw('type_of',['frame',*v]),'String',['frame'],lambda t:self.check(self.raw('type_ref:'+key,['frame']),'String',['frame',t],lambda rhs:self.check(self.raw('is',[t,rhs]),'String',[],lambda flag:[self.raw('not',[flag])]) if negate else [self.raw('is',[t,rhs])]))))
            def cmp(i,left):
                right=self.call(self.expr(n.comparators[i],sc),'frame');kind=CMPOPS.get(type(n.ops[i]))
                if kind is None:self.fail(n,'comparison not lowered',sc.module)
                def after_right(r):
                    result=self.raw(kind,[left,r])
                    if isinstance(n.ops[i],(ast.IsNot,ast.NotIn)):
                        inv=self.fn('String',['frame',left,r],self.check(result,'String',['frame',left,r],lambda v:[self.raw('not',[v])]))
                        result=self.call(inv,'frame',left,r)
                    if i==len(n.ops)-1:return [result]
                    return self.check(result,'String',['frame',left,r],lambda v:self.truth(v,'String',['frame',r,v],cmp(i+1,r),[self.pure('String',v)]))
                return self.check(right,'String',['frame',left],after_right)
            return E(self.eval_nodes([n.left],sc,'String',['frame'],lambda v:cmp(0,v[0])))
        if isinstance(n,ast.BoolOp):
            def step(i):
                a=self.call(self.expr(n.values[i],sc),'frame')
                if i==len(n.values)-1:return [a]
                def choose(v):
                    onward=step(i+1);short=[self.pure('String',v)]
                    return self.truth(v,'String',['frame',v],onward if isinstance(n.op,ast.And) else short,short if isinstance(n.op,ast.And) else onward)
                return self.check(a,'String',['frame'],choose)
            return E(step(0))
        if isinstance(n,ast.IfExp):
            yes=[self.call(self.expr(n.body,sc),'frame')];no=[self.call(self.expr(n.orelse,sc),'frame')]
            return E(self.eval_nodes([n.test],sc,'String',['frame'],lambda v:self.truth(v[0],'String',['frame'],yes,no)))
        if isinstance(n,(ast.List,ast.Tuple,ast.Set)):
            if any(isinstance(x,ast.Starred) for x in n.elts):
                if isinstance(n,ast.Set):self.fail(n,'starred set expansion not linked',sc.module)
                synthetic=ast.Call(func=mkname('list'),args=n.elts,keywords=[])
                return E(self.pack_call(synthetic,sc,['frame'],None,lambda pos,kw,caps:[self.raw('tuple_from',[pos])] if isinstance(n,ast.Tuple) else [self.pure('String',pos)]))
            return op({ast.List:'list',ast.Tuple:'tuple',ast.Set:'set'}[type(n)],n.elts)
        if isinstance(n,ast.Dict):
            # Each insertion/merge follows its own ordered evaluation.
            def insert(i,d):
                if i==len(n.keys):return [self.pure('String',d)]
                if n.keys[i] is None:
                    return self.eval_nodes([n.values[i]],sc,'String',['frame',d],lambda vs:self.check(self.raw('merge',[d,vs[0]]),'String',['frame',d],lambda _:insert(i+1,d)))
                return self.eval_nodes([n.keys[i],n.values[i]],sc,'String',['frame',d],lambda vs:self.check(self.raw('itemset',[d,*vs]),'String',['frame',d],lambda _:insert(i+1,d)))
            return E(self.check(self.raw('dict'),'String',['frame'],lambda d:insert(0,d)))
        if isinstance(n,ast.FormattedValue) and n.conversion==-1 and isinstance(n.format_spec,ast.JoinedStr):
            spec=n.format_spec.values
            if (len(spec)==3 and isinstance(spec[0],ast.Constant) and spec[0].value=='0' and isinstance(spec[1],ast.FormattedValue)
                    and spec[1].conversion==-1 and spec[1].format_spec is None and isinstance(spec[2],ast.Constant) and spec[2].value=='d'):
                return op('format_decimal_dynamic_width',[n.value,spec[1].value])
        if isinstance(n,ast.FormattedValue) and n.conversion==-1 and isinstance(n.format_spec,ast.JoinedStr) and len(n.format_spec.values)==1 and isinstance(n.format_spec.values[0],ast.Constant):
            import re
            spec=n.format_spec.values[0].value
            if spec=='g':return op('format_general',[n.value])
            if isinstance(spec,str) and re.fullmatch(r'\.(?:[0-9]|1[0-9]|20)f',spec):
                return op('format_fixed',[n.value,const(int(spec[1:-1]))])
            if spec=='016x':return op('format_hex16',[n.value])
            if spec=='%y-%m-%d':return op('datetime_format_ymd',[n.value])
            if isinstance(spec,str) and re.fullmatch(r'0[1-9][0-9]{0,2}d',spec):
                return op('format_decimal_width',[n.value,const(int(spec[1:-1]))])
            if isinstance(spec,str) and re.fullmatch(r'0[1-9][0-9]{0,2}x',spec):
                return op('format_hex_width',[n.value,const(int(spec[1:-1]))])
        if isinstance(n,ast.JoinedStr):
            parts=[]
            for v in n.values:
                if isinstance(v,ast.Constant):parts.append(v)
                elif isinstance(v,ast.FormattedValue) and v.format_spec is None and v.conversion in (-1,115,114):parts.append(ast.Call(func=mkname('repr' if v.conversion==114 else 'str'),args=[v.value],keywords=[]))
                elif isinstance(v,ast.FormattedValue) and v.format_spec is not None:parts.append(v)
                else:self.fail(v,'format protocol not lowered',sc.module)
            node=const('')
            for p in parts:node=ast.BinOp(left=node,op=ast.Add(),right=p)
            return self.expr(node,sc)
        if isinstance(n,ast.GeneratorExp):
            from .service_generators import expression
            return expression(self,n,sc)
        if isinstance(n,(ast.ListComp,ast.DictComp,ast.SetComp)):
            return self.comprehension(n,sc)
        if isinstance(n,ast.Lambda):return self.lambda_expr(n,sc)
        if isinstance(n,ast.NamedExpr) and isinstance(n.target,ast.Name):
            if n.target.id not in sc.locals and not sc.top and n.target.id not in sc.globals|sc.nonlocals:self.fail(n,'named expression scope not resolved',sc.module)
            return E(self.eval_nodes([n.value],sc,'String',['frame'],lambda vs:self.check(self.raw(self.put(sc,n.target.id),['frame',vs[0]]),'String',['frame',vs[0]],lambda _:[self.pure('String',vs[0])])))
        if isinstance(n,ast.Call):
            if isinstance(n.func,ast.Attribute) and n.func.attr=='format' and isinstance(n.func.value,ast.Constant) and type(n.func.value.value) is str and all(isinstance(x,ast.Constant) and type(x.value) in (str,int,bool,type(None)) for x in n.args):
                # Existing literal formatting pass; literal inputs cannot change
                # binding order or cause repeated effectful evaluation.
                from .normalization import NormalizationPass
                return self.expr(NormalizationPass(sc.module.path)._strings(copy.deepcopy(n)),sc)
            return self.call_expr(n,sc)
        self.fail(n,'expression not lowered: '+type(n).__name__,sc.module)
    def bind_call(self,node,params,defaults,*,posonly=(),kwonly=(),sc):
        if len(node.args)>len(params)-len(kwonly) or any(isinstance(a,ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):self.fail(node,'unsupported call expansion/arity',sc.module)
        order=list(zip(params,node.args))+[(k.arg,k.value) for k in node.keywords]
        names=[p for p,_ in order]
        if len(set(names))!=len(names) or any(p not in params for p in names) or any(k.arg in posonly for k in node.keywords):self.fail(node,'invalid keyword binding',sc.module)
        for p in params:
            if p not in names:
                if p not in defaults:self.fail(node,'missing argument '+p,sc.module)
                order.append((p,defaults[p] if isinstance(defaults[p],ast.AST) else const(defaults[p])))
        return [v for _,v in order],[next(i for i,(k,_) in enumerate(order) if k==p) for p in params]
    def params(self,fn,skip=0):
        a=fn.args;pos=[x.arg for x in [*a.posonlyargs,*a.args]];kw=[x.arg for x in a.kwonlyargs]
        if a.vararg:return pos[skip:]+[a.vararg.arg]+kw+([a.kwarg.arg] if a.kwarg else []),{k:v for k,v in zip(kw,a.kw_defaults) if v is not None},[x.arg for x in a.posonlyargs][skip:],kw+([a.kwarg.arg] if a.kwarg else [])
        defaults=dict(zip(pos[len(pos)-len(a.defaults):],a.defaults));defaults.update({k:v for k,v in zip(kw,a.kw_defaults) if v is not None})
        return pos[skip:]+kw+([a.kwarg.arg] if a.kwarg else []),defaults,[x.arg for x in a.posonlyargs][skip:],kw+([a.kwarg.arg] if a.kwarg else [])
    @staticmethod
    def expanded_call(node):
        return any(isinstance(a,ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords)
    def pack_call(self,node,sc,cap,receiver,invoke):
        # Each expansion is consumed immediately, including duplicate-key
        # checks. Later keyword expressions cannot mutate an earlier snapshot.
        def with_pos(pos):
            def position(i):
                if i==len(node.args):
                    return self.check(self.raw('dict'),'String',cap+[pos],lambda kw:keyword(kw,0))
                item=node.args[i];star=isinstance(item,ast.Starred)
                return self.eval_nodes([item.value if star else item],sc,'String',cap+[pos],lambda v:self.check(self.raw('call_pos_extend' if star else 'append',[pos,v[0]]),'String',cap+[pos],lambda _:position(i+1)))
            def keyword(kw,i):
                caps=cap+[pos,kw]
                if i==len(node.keywords):return invoke(pos,kw,caps)
                item=node.keywords[i]
                if item.arg is None:
                    return self.eval_nodes([item.value],sc,'String',caps,lambda v:self.check(self.raw('call_kw_merge',[kw,v[0]]),'String',caps,lambda _:keyword(kw,i+1)))
                return self.eval_nodes([const(item.arg),item.value],sc,'String',caps,lambda v:self.check(self.raw('call_kw_add',[kw,*v]),'String',caps,lambda _:keyword(kw,i+1)))
            return position(0)
        return self.check(self.raw('list',[receiver] if receiver else []),'String',cap,with_pos)
    def bind_packed(self,sc,fn,pos,kw,cap,invoke):
        # The descriptor is statically derived from the original declaration.
        # Defaults are the admitted immutable declaration-time constants.
        a=fn.args
        positional=[*a.posonlyargs,*a.args];defaults=dict(zip([x.arg for x in positional[len(positional)-len(a.defaults):]],a.defaults))
        defaults.update({k.arg:v for k,v in zip(a.kwonlyargs,a.kw_defaults) if v is not None})
        rows=[(x.arg,'P') for x in a.posonlyargs]+[(x.arg,'A') for x in a.args]+([(a.vararg.arg,'V')] if a.vararg else [])+[(x.arg,'K') for x in a.kwonlyargs]+([(a.kwarg.arg,'D')] if a.kwarg else [])
        descriptor=ast.Tuple(elts=[ast.Tuple(elts=[const(name),const(mode),const(name in defaults),defaults.get(name,const(None))],ctx=ast.Load()) for name,mode in rows],ctx=ast.Load())
        def unpack(bound):
            def step(i,values):
                if i==len(rows):return invoke(values)
                caps=list(dict.fromkeys([*cap,bound,*values]))
                return self.check(self.rawtext('integer',str(i)),'String',caps,lambda index:self.check(self.raw('index',[bound,index]),'String',caps,lambda value:step(i+1,values+[value])))
            return step(0,[])
        return self.eval_nodes([descriptor],sc,'String',cap,lambda v:self.check(self.raw('call_bind',[pos,kw,v[0]]),'String',cap,unpack))
    def bind_packed_record(self,sc,fn,pos,kw,cap,invoke):
        params=[x.arg for x in fn.args.args]
        defaults=dict(zip(params[len(params)-len(fn.args.defaults):],fn.args.defaults))
        deferred={k:v for k,v in defaults.items() if hasattr(v,'_so_record_factory_module')}
        if not deferred:return self.bind_packed(sc,fn,pos,kw,cap,invoke)
        # A fresh opaque marker is private to this call and cannot alias supplied values.
        # Existing native call_bind validates the entire argument bag before any factory runs.
        def with_marker(marker):
            caps=[*cap,marker]
            actions=[]
            for name in params:
                nodes=[const(name),const('A'),const(name in defaults)]
                row=[self.call(self.expr(x,sc),'frame') for x in nodes]
                row.append(self.pure('String',marker) if name in deferred else self.call(self.expr(defaults.get(name,const(None)),sc),'frame'))
                helper=self.fn('String',caps,self.evals(row,'String',caps,lambda vs:[self.raw('tuple',vs)]))
                actions.append(self.call(helper,*caps))
            def descriptor(rows):
                def unpack(bound):
                    def collect(i,values):
                        live=list(dict.fromkeys([*caps,bound,*values]))
                        if i==len(params):
                            actions=[]
                            for name,value in zip(params,values):
                                if name not in deferred:actions.append(self.pure('String',value));continue
                                fcap=['frame',marker,value]
                                factory=self.call(self.expr(deferred[name],sc),'frame')
                                helper=self.fn('String',fcap,self.check(self.raw('is',[value,marker]),'String',fcap,lambda flag:self.truth(flag,'String',fcap,[factory],[self.pure('String',value)])))
                                actions.append(self.call(helper,*fcap))
                            return self.evals(actions,'String',live,invoke)
                        return self.check(self.rawtext('integer',str(i)),'String',live,lambda index:self.check(self.raw('index',[bound,index]),'String',live,lambda value:collect(i+1,values+[value])))
                    return collect(0,[])
                return self.check(self.raw('tuple',rows),'String',caps,lambda desc:self.check(self.raw('call_bind',[pos,kw,desc]),'String',caps,unpack))
            return self.evals(actions,'String',caps,descriptor)
        return self.check(self.raw('object:builtins.object'),'String',cap,with_marker)

    def packed_user_call(self,node,sc,mod,name,fn,receiver):
        def run(v):
            cap=['frame',*v]
            def call(pos,kw,caps):
                return self.bind_packed(sc,fn,pos,kw,caps,lambda args:self.check(self.raw('module',['frame']),'String',list(dict.fromkeys(caps+args)),lambda root:[self.call(self.label(mod,name),root,*args)]))
            return self.pack_call(node,sc,cap,v[0] if v else None,call)
        return self.fn('String',['frame'],self.eval_nodes([receiver] if receiver is not None else [],sc,'String',['frame'],run))
    def packed_method_call(self,n,sc,name,rows,*,native_fallback=None):
        def run(v):
            receiver=v[0];cap=['frame',receiver]
            def dispatch(pos,kw,caps):
                def branch(i):
                    if i==len(rows):
                        if native_fallback is not None:return native_fallback(pos,kw,caps)
                        return [self.raw('method_error:'+name,[receiver])]
                    m,c,owner,oc,f=rows[i]
                    yes=self.bind_packed(sc,f,pos,kw,caps,lambda args:self.check(self.raw('module',['frame']),'String',list(dict.fromkeys(caps+args)),lambda root:[self.call(self.label(owner,oc+'.'+name),root,*args)]))
                    return self.check(self.raw('isclass:'+m.name+'.'+c,[receiver]),'String',caps,lambda flag:self.truth(flag,'String',caps,yes,branch(i+1)))
                return branch(0)
            return self.pack_call(n,sc,cap,receiver,dispatch)
        return self.fn('String',['frame'],self.eval_nodes([n.func.value],sc,'String',['frame'],run))
    def http_ctor_args(self,n,sc,mod,cls):
        if mod.http_kinds.get(cls)=='wsgi_server':
            for value in [*n.args[1:2],*(k.value for k in n.keywords if k.arg=='application')]:
                if isinstance(value,ast.Attribute) and self.method_rows(value.attr):value._so_callback_default=True
            return
        server_kind=mod.http_kinds.get(cls)
        if server_kind not in ('server','tcp_server'):return
        handler_kind='handler' if server_kind=='server' else 'tcp_handler'
        for value in [*n.args,*(k.value for k in n.keywords)]:
            ref=self.lookup_binding(value,sc)
            if ref and ref[0] in ('class','local_export') and self.modules[ref[1]].http_kinds.get(ref[2])==handler_kind:
                value._so_http_factory=True
    def http_factory(self,n,sc,ref):
        mod=self.modules[ref[1]];cls=ref[2];owner=self.method_owner(mod,cls,'__init__')
        if not owner or cls not in mod.base_classes or mod.http_kinds.get(cls) not in ('handler','tcp_handler'):self.fail(n,'invalid linked HTTP handler factory',sc.module)
        om,oc,ctor=owner;params,defaults,po,kw=self.params(ctor,1)
        if len(params)!=3 or defaults or kw:self.fail(n,'HTTP handler factory signature unavailable',sc.module)
        label=self.label(mod,cls+'.@http_factory')
        if label not in self.callback_targets:
            self.callback_targets[label]=3
            args=['request','address','server']
            self.fn('String',['module','parent',*args],self.check(self.raw('object:'+mod.name+'.'+cls),'String',['module',*args],lambda obj:self.check(self.call(self.label(om,oc+'.__init__'),'module',obj,*args),'String',[obj],lambda _:[self.pure('String',obj)])),name=label)
        return self.fn('String',['frame'],[self.raw('callback:'+label,['frame'])])
    def safe_mapping_initializer(self,node,sc,mod,cls):
        # A declaration-time call must not observe any later source callable.
        # This closed path covers prior mapping constructors, with ordinary
        # global values still checked by the runtime. No dynamic callbacks,
        # imports, class mutations or arbitrary module-level calls are admitted.
        if mod is not sc.module or cls not in mod.mapping_delegates or node.args or node.keywords:return False
        if '__hash__' not in mod.classes[cls]:return False
        cutoff=getattr(node,'lineno',0)
        declarations={x.name:x for x in mod.tree.body if isinstance(x,(ast.FunctionDef,ast.ClassDef))}
        if cls not in declarations or declarations[cls].lineno>=cutoff:return False
        seen=set()
        def review(fn):
            if fn in seen:return True
            seen.add(fn)
            if getattr(fn,'lineno',0)>=cutoff:return False
            scope=self.scope_for(mod,fn)
            for x in self.own_nodes(fn):
                if isinstance(x,(ast.Import,ast.ImportFrom,ast.Global,ast.Nonlocal,ast.FunctionDef,ast.ClassDef,ast.Lambda)):return False
                if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Load) and not scope.local(x.id):
                    ref=self.lookup_binding(x,scope)
                    if x.id in declarations:
                        d=declarations[x.id]
                        if d.lineno>=cutoff:return False
                        if isinstance(d,ast.FunctionDef) and not review(d):return False
                        if isinstance(d,ast.ClassDef):
                            # Only this mapping family may be constructed or
                            # inspected through a source class reference.
                            if d.name!=cls:return False
                    elif ref and ref[0] in ('class','local_export','classmethod','staticmethod'):return False
                if isinstance(x,ast.Call):
                    if isinstance(x.func,ast.Name) and scope.local(x.func.id):return False
                    if isinstance(x.func,ast.Attribute):
                        # Native read-only collection operations only.
                        if x.func.attr not in ('items','keys','values','get'):return False
            return True
        ctor=mod.classes[cls].get('__init__')
        return ctor is not None and review(ctor)

    def constructor_installer(self,mod,fn):
        # A closed declaration-time constructor installer only captures the
        # already-declared constructor, creates a real lexical wrapper, and
        # installs that wrapper. The wrapper's body remains ordinary source
        # execution and is NOT restricted to this initialization subset.
        args=fn.args
        if args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg or args.defaults or len(args.args)!=1:return False
        cls=args.args[0].arg
        body=[x for x in fn.body if not (isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and type(x.value.value) is str)]
        if len(body)!=3:return False
        original,wrapper,install=body
        def init_attr(node):return isinstance(node,ast.Attribute) and node.attr=='__init__' and isinstance(node.value,ast.Name) and node.value.id==cls
        if not (isinstance(original,ast.Assign) and len(original.targets)==1 and isinstance(original.targets[0],ast.Name) and init_attr(original.value)):return False
        old=original.targets[0].id
        if not isinstance(wrapper,ast.FunctionDef) or wrapper.name in (old,cls) or old==cls or len(wrapper.decorator_list)!=1:return False
        dec=wrapper.decorator_list[0]
        if not (isinstance(dec,ast.Call) and self.lookup_binding(dec.func,Scope(mod,top=True))==('foreign','functools','wraps') and len(dec.args)==1 and not dec.keywords and isinstance(dec.args[0],ast.Name) and dec.args[0].id==old):return False
        if not (isinstance(install,ast.Assign) and len(install.targets)==1 and init_attr(install.targets[0]) and isinstance(install.value,ast.Name) and install.value.id==wrapper.name):return False
        # Wraps must actually resolve to the admitted foreign decorator in
        # the installer's lexical scope (not a local with the same name).
        scope=self.scope_for(mod,fn)
        return self.lookup_binding(dec.func,scope)==('foreign','functools','wraps')

    def constructor_install_loop(self,node,mod):
        if not isinstance(node.target,ast.Name) or node.target.id in mod.bindings or node.orelse or len(node.body)!=1:return False
        expr=node.body[0];it=node.iter
        if not (isinstance(expr,ast.Expr) and isinstance(expr.value,ast.Call) and isinstance(expr.value.func,ast.Name) and len(expr.value.args)==1 and not expr.value.keywords and isinstance(expr.value.args[0],ast.Name) and expr.value.args[0].id==node.target.id):return False
        if not (isinstance(it,ast.Call) and isinstance(it.func,ast.Attribute) and it.func.attr=='values' and not it.args and not it.keywords and isinstance(it.func.value,ast.Name) and self.declaration_value(it.func.value,mod)):return False
        fn=mod.functions.get(expr.value.func.id)
        return bool(fn and self.constructor_installer(mod,fn))

    def safe_initializer_call(self,node,sc,mod,fn):
        # A closed expression-only factory declared before its call has no
        # late globals or source-function dependencies to observe prematurely.
        # Do not grant this permission to arbitrary module-init code.
        if mod is not sc.module or fn.lineno>=getattr(node,'lineno',0):return False
        if self.constructor_installer(mod,fn):return len(node.args)==1 and not node.keywords and not self.expanded_call(node)
        body=[x for x in fn.body if not (isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and type(x.value.value) is str)]
        if len(body)!=1 or not isinstance(body[0],ast.Return) or body[0].value is None:return False
        scope=self.scope_for(mod,fn);pure={'list','tuple','dict','set','str','int','bool','len'}
        allowed=(ast.Return,ast.Dict,ast.List,ast.Tuple,ast.Set,ast.Constant,ast.Name,ast.Load,ast.BoolOp,ast.And,ast.Or,ast.IfExp,ast.UnaryOp,ast.Not,ast.Call,ast.keyword,ast.Subscript,ast.Slice,ast.Attribute,ast.BinOp,ast.Add)
        for x in ast.walk(body[0]):
            if not isinstance(x,allowed):return False
            if isinstance(x,ast.Call) and self.lookup_binding(x.func,scope) not in {('builtin',b) for b in pure} and (self.lookup_binding(x.func,scope) or (None,))[0]!='foreign' and not isinstance(x.func,ast.Attribute):return False
            if isinstance(x,ast.Name) and not scope.local(x.id) and self.lookup_binding(x,scope) not in {('builtin',b) for b in pure} and (self.lookup_binding(x,scope) or (None,))[0]!='foreign':return False
        return True
    def user_call(self,node,sc,mod,name,fn,*,receiver=None):
        if getattr(fn,"_so_contextmanager_yield",None):self.fail(node,"contextmanager requires a direct with invocation",sc.module)
        if getattr(fn,'_so_private_https',False):
            # The reviewed production call sites use the default urllib
            # opener or explicitly pass that exact statically bound function.
            # Arbitrary Python callback substitution is not supported.
            defaults=[k for k in node.keywords if k.arg=='default_open']
            if defaults:
                if len(defaults)!=1 or self.lookup_binding(defaults[0].value,sc)!=('foreign','urllib.request','urlopen'):self.fail(node,'private HTTPS requires the reviewed default opener',sc.module)
                node=ast.Call(func=node.func,args=node.args,keywords=[k for k in node.keywords if k.arg!='default_open'])
        if receiver is not None and name.endswith(".__init__"):self.http_ctor_args(node,sc,mod,name.rsplit(".",1)[0])
        params,defaults,pos,kw=self.params(fn,1 if receiver is not None else 0)
        if fn.args.kwarg or fn.args.vararg and fn.args.defaults or self.expanded_call(node):return self.packed_user_call(node,sc,mod,name,fn,receiver)
        if fn.args.vararg:
            prefix=len(fn.args.posonlyargs)+len(fn.args.args)-(receiver is not None)
            if any(isinstance(a,ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords) or len(node.args)<prefix or any(k.arg not in kw for k in node.keywords):self.fail(node,'variadic call requires explicit positional prefix and named keyword-only arguments',sc.module)
            packed=ast.Call(func=node.func,args=[*node.args[:prefix],ast.Tuple(elts=node.args[prefix:],ctx=ast.Load())],keywords=node.keywords)
            nodes,order=self.bind_call(packed,params,defaults,posonly=pos,kwonly=kw,sc=sc)
        else:nodes,order=self.bind_call(node,params,defaults,posonly=pos,kwonly=kw,sc=sc)
        values=([receiver] if receiver is not None else [])+nodes
        def final(vs):
            args=([vs[0]] if receiver is not None else [])+[vs[i+(1 if receiver is not None else 0)] for i in order]
            return self.check(self.raw('module',['frame']),'String',['frame',*vs],lambda m:[self.call(self.label(mod,name),m,*args)])
        return self.fn('String',['frame'],self.eval_nodes(values,sc,'String',['frame'],final))
    def value_call(self,n,sc,mod,name):
        fn=mod.functions[name];params,_,pos,kw=self.params(fn)
        nodes,order=self.bind_call(n,params,mod.value_library.defaults[name],posonly=pos,kwonly=kw,sc=sc)
        def bridge(vs):
            binds=[(self.fresh('dv'),'DValue',self.call('SOValue.read',v)) for v in vs]
            args=[binds[i][0] for i in order]
            return self.do('String',binds,[self.call('SOValue.finish',self.call('DExport.'+name,*args))])
        return self.fn('String',['frame'],self.eval_nodes(nodes,sc,'String',['frame'],bridge))
    def bound_target(self,node,sc,*,kind):
        cls=sc.cls;name=node.attr;owner=self.method_owner(sc.module,cls,name)
        if not owner:self.fail(node,'bound target missing source declaration',sc.module)
        m,c,fn=owner
        if getattr(fn,"_so_contextmanager_yield",None):self.fail(node,"contextmanager cannot escape as a bound callback",sc.module)
        if fn.args.vararg or fn.args.kwarg:self.fail(node,'variadic bound callback registration not linked',sc.module)
        family=self.class_family(sc.module,cls) if self.linked_inheritance() else [(sc.module,cls)]
        if len(family)==1:return self.label(m,c+'.'+name),fn
        rows=self.method_rows(name,family=family)
        # A thread or transport registration binds arguments once. Reject
        # heterogeneous defaults instead of binding the lexical base signature
        # and calling a differently shaped runtime override.
        def sig(f):return ast.dump(f.args,include_attributes=False)
        if any(sig(f)!=sig(fn) for _,_,_,_,f in rows):self.fail(node,'heterogeneous bound-target signature',sc.module)
        label=self.label(sc.module,cls+'.@virtual:'+kind+':'+name)
        if label not in getattr(self,'virtual_targets',set()):
            if not hasattr(self,'virtual_targets'):self.virtual_targets=set()
            self.virtual_targets.add(label)
            args=['obj',*['arg'+str(i) for i in range(len(self.params(fn,1)[0]))]]
            cap=['module',*args]
            def branch(i):
                if i==len(rows):return self.check(self.rawtext('text','invalid bound receiver'),'String',[],lambda msg:[self.raw('error:TypeError',[msg])])
                am,ac,om,oc,_=rows[i]
                yes=[self.call(self.label(om,oc+'.'+name),*cap)]
                return self.check(self.raw('isclass:'+am.name+'.'+ac,['obj']),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
            self.fn('String',cap,branch(0),name=label)
        return label,fn
    def thread_ctor(self,n,sc):
        # Reuse Bend's existing IO.spawn path (bound_transport.bend). Targets
        # are source functions, never interpreter callbacks or Python threads.
        opts={k.arg:k.value for k in n.keywords}
        if n.args or len(opts)!=len(n.keywords) or set(opts)-{'target','args','kwargs','name','daemon'} or 'target' not in opts:self.fail(n,'Thread requires closed target and keyword schema',sc.module)
        if not isinstance(opts.get('daemon'),ast.Constant) or opts['daemon'].value is not True:self.fail(n,'only explicit daemon=True thread lifetime is reviewed',sc.module)
        target=opts['target'];ref=self.lookup_binding(target,sc);receiver=None;bound_label=None
        field_callback=(isinstance(target,ast.Attribute) and ref is None and isinstance(target.value,ast.Name) and target.value.id=='self' and getattr(sc,'cls',None) and not self.method_rows(target.attr) and not self.property_candidates(target.attr) and not self.class_constant_candidates(target.attr))
        # Resolve source methods at registration and retain their receiver.
        if isinstance(target,ast.Attribute) and ref is None:
            lexical_self=isinstance(target.value,ast.Name) and target.value.id=='self' and getattr(sc,'cls',None) and self.method_owner(sc.module,sc.cls,target.attr)
            if (not lexical_self and not field_callback) or 'kwargs' in opts:
                return self.thread_bound_ctor(n,sc,opts)
        if 'kwargs' in opts:self.fail(n,'thread kwargs currently require a linked bound method',sc.module)
        if ref and ref[0]=='local_export' and ref[2] in self.modules[ref[1]].functions:
            mod=self.modules[ref[1]];name=ref[2];fn=mod.functions[name]
            if getattr(fn,"_so_contextmanager_yield",None):self.fail(n,"contextmanager cannot escape as thread target",sc.module)
            if mod.value_library:self.fail(n,'immutable library thread target not lowered',sc.module)
            if mod.functions[name].args.vararg or mod.functions[name].args.kwarg:self.fail(n,'variadic thread target not lowered',sc.module)
        elif isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id=='self' and getattr(sc,'cls',None) and self.method_owner(sc.module,sc.cls,target.attr):
            bound_label,fn=self.bound_target(target,sc,kind='thread');mod=sc.module;name=sc.cls+'.'+target.attr;receiver=target.value
        elif field_callback or (isinstance(target,ast.Name) and sc.local(target.id)):
            args=opts.get('args',ast.Tuple(elts=[],ctx=ast.Load()))
            if not isinstance(args,ast.Tuple) or any(isinstance(x,ast.Starred) for x in args.elts):self.fail(n,'callback thread args must be explicit tuple',sc.module)
            count=len(args.elts);label='SOCallback.thread'+str(count);self.callback_threads.add(count);self.callback_calls.add(count);self.thread_targets[label]=count+1;self.thread_runtime=True
            values=[];target_i=None;arg_indices=[];name_i=None
            for k in n.keywords:
                if k.arg=='target':target_i=len(values);values.append(target)
                elif k.arg=='args':arg_indices=list(range(len(values),len(values)+count));values.extend(args.elts)
                elif k.arg=='name':name_i=len(values);values.append(k.value)
            def make_dynamic(vs):
                create=lambda:self.check(self.raw('module',['frame']),'String',['frame',*vs],lambda module:self.thread_named_create(label,[module,vs[target_i],*[vs[i] for i in arg_indices]],vs,name_i))
                return create() if name_i is None else self.check(self.raw('thread_name',[vs[name_i]]),'String',['frame',*vs],lambda _:create())
            return self.fn('String',['frame'],self.eval_nodes(values,sc,'String',['frame'],make_dynamic))
        else:self.fail(n,'thread target must be static source function, self method or lexical callback',sc.module)
        args=opts.get('args',ast.Tuple(elts=[],ctx=ast.Load()))
        if not isinstance(args,ast.Tuple) or any(isinstance(x,ast.Starred) for x in args.elts):self.fail(n,'thread args must be explicit tuple',sc.module)
        params,defaults,po,kw=self.params(fn,1 if receiver is not None else 0)
        call=ast.Call(func=target,args=args.elts,keywords=[])
        nodes,order=self.bind_call(call,params,defaults,posonly=po,kwonly=kw,sc=sc)
        # Evaluate target receiver, supplied tuple and name in Python keyword
        # order; defaults are immutable values. Preserve the supplied name.
        values=[];indices={};receiver_i=None;name_i=None
        for k in n.keywords:
            if k.arg=='target' and receiver is not None:receiver_i=len(values);values.append(receiver)
            elif k.arg=='args':
                for i,node in enumerate(nodes[:len(args.elts)]):indices[i]=len(values);values.append(node)
            elif k.arg=='name':name_i=len(values);values.append(k.value)
        for i,node in enumerate(nodes):
            if i not in indices:indices[i]=len(values);values.append(node)
        label=bound_label or self.label(mod,name);self.thread_targets[label]=len(params)+(receiver is not None);self.thread_runtime=True
        def make(vs):
            bound=([vs[receiver_i]] if receiver_i is not None else [])+[vs[indices[i]] for i in order]
            create=lambda:self.check(self.raw('module',['frame']),'String',['frame',*vs],lambda module:self.thread_named_create(label,[module,*bound],vs,name_i))
            return create() if name_i is None else self.check(self.raw('thread_name',[vs[name_i]]),'String',['frame',*vs],lambda _:create())
        return self.fn('String',['frame'],self.eval_nodes(values,sc,'String',['frame'],make))
    def thread_bound_ctor(self,n,sc,opts):
        target=opts['target'];name=target.attr;rows=self.method_rows(name)
        if not rows:self.fail(target,'thread bound target has no linked source method',sc.module)
        if self.class_constant_candidates(name) or self.property_candidates(name) or any(name in owner.static_methods.get(oc,{}) for _,_,owner,oc,_ in rows):self.fail(target,'thread bound target mixes descriptor kinds',sc.module)
        args=opts.get('args',ast.Tuple(elts=[],ctx=ast.Load()))
        if not isinstance(args,ast.Tuple) or any(isinstance(x,ast.Starred) for x in args.elts):self.fail(n,'thread args must be explicit tuple',sc.module)
        kwargs=opts.get('kwargs',ast.Dict(keys=[],values=[]))
        if not isinstance(kwargs,ast.Dict) or any(k is None for k in kwargs.keys):self.fail(n,'bound thread kwargs must be explicit dict',sc.module)
        # Reflected callbacks retain the original receiver. The packed binder
        # uses the selected override's own argument signature at invocation.
        reflect=ast.copy_location(ast.Call(func=mkname('getattr'),args=[target.value,const(name),const(None)],keywords=[]),target)
        actions=[];indices={}
        for k in n.keywords:
            if k.arg=='daemon':continue
            indices[k.arg]=len(actions)
            if k.arg=='target':expr=self.bound_method_reflection(reflect,sc,name,rows,strict=True)
            elif k.arg=='args':expr=self.expr(ast.copy_location(ast.List(elts=args.elts,ctx=ast.Load()),args),sc)
            else:expr=self.expr(k.value,sc)
            actions.append(self.call(expr,'frame'))
        for key,expr in [('args',ast.List(elts=[],ctx=ast.Load())),('kwargs',kwargs)]:
            if key not in indices:
                indices[key]=len(actions);actions.append(self.call(self.expr(expr,sc),'frame'))
        label='SOCallback.callPacked';self.callback_packed=True;self.thread_targets[label]=3;self.thread_runtime=True
        def make(vs):
            name_i=indices.get('name')
            bound=[vs[indices[k]] for k in ('target','args','kwargs')]
            create=lambda:self.check(self.raw('module',['frame']),'String',['frame',*vs],lambda module:self.thread_named_create(label,[module,*bound],vs,name_i))
            return create() if name_i is None else self.check(self.raw('thread_name',[vs[name_i]]),'String',['frame',*vs],lambda _:create())
        return self.fn('String',['frame'],self.evals(actions,'String',['frame'],make))
    def thread_named_create(self,label,args,vs,name_i):
        action=self.raw('thread:'+label,args)
        if name_i is None:return [action]
        return self.check(action,'String',[vs[name_i]],lambda thread:[self.raw('thread_set_name',[thread,vs[name_i]])])
    def callback_call(self,n,sc,target):
        decorated=isinstance(target,ast.Name) and target.id in sc.fdb_callbacks
        if n.keywords or any(isinstance(a,ast.Starred) for a in n.args):
            if decorated:self.fail(n,'FDB transactional callback requires explicit positional transaction',sc.module)
            self.callback_packed=True
            def invoke(v):
                cb=v[0];cap=['frame',cb]
                return self.pack_call(n,sc,cap,None,lambda pos,kw,caps:self.check(self.raw('module',['frame']),'String',caps,lambda context:[self.call('SOCallback.callPacked',context,cb,pos,kw)]))
            return self.fn('String',['frame'],self.eval_nodes([target],sc,'String',['frame'],invoke))
        count=len(n.args);self.callback_calls.add(count)
        if decorated and count!=sc.fdb_callbacks[target.id]:self.fail(n,'FDB transactional callback positional arity mismatch',sc.module)
        callee=('SOFdb.invoke' if count==1 else 'SOFdb.invoke2') if decorated else 'SOCallback.call'+str(count)
        return self.fn('String',['frame'],self.eval_nodes([target,*n.args],sc,'String',['frame'],lambda vs:self.check(self.raw('module',['frame']),'String',vs,lambda context:[self.call(callee,context,*vs)])))

    def emit_callback_runtime(self):
        # Callback descriptors retain the lexical frame in the same native
        # graph as every other object. All application execution remains Bend.
        for count in sorted(self.callback_calls):
            args=['module','cb']+['arg'+str(i) for i in range(count)]
            labels=[label for label,n in self.callback_targets.items() if n==count]
            def dispatch(i):
                if i==len(labels):
                    if any(n<0 for n in self.callback_targets.values()):
                        return self.check(self.raw('list',args[2:]),'String',args[:2],lambda pos:self.check(self.raw('dict'),'String',[*args[:2],pos],lambda kw:[self.call('SOCallback.callPacked',*args[:2],pos,kw)]))
                    return self.check(self.rawtext('text','callback target or argument count not supported'),'String',[],lambda msg:[self.raw('error:TypeError',[msg])])
                label=labels[i]
                yes=self.check(self.raw('callback_frame',['cb']),'String',args,lambda parent:[self.call(label,'module',parent,*args[2:])])
                return self.check(self.raw('callback_is:'+label,['cb']),'String',args,lambda flag:self.truth(flag,'String',args,yes,dispatch(i+1)))
            body=dispatch(0)
            if count==0 and self.has_weakref_domain():
                body=self.check(self.raw('weakref_is',['cb']),'String',args,lambda flag:self.truth(flag,'String',args,[self.raw('weakref_deref',['cb'])],body))
            if count==1 and self.has_foreign_domain('enum'):
                body=self.check(self.raw('enum_type_is',['cb']),'String',args,lambda flag:self.truth(flag,'String',args,[self.raw('enum_convert',['cb','arg0'])],body))
            if count==1 and self.has_fdb_domain():
                body=self.check(self.raw('is_fdb_method',['cb']),'String',args,lambda flag:self.truth(flag,'String',args,[self.raw('fdb_bound_call',['cb','arg0'])],body))
            self.fn('String',args,body,name='SOCallback.call'+str(count))
        if self.callback_packed:
            args=['module','cb','pos','kw']
            labels=list(self.callback_signatures)
            def packed_dispatch(i):
                if i==len(labels):return self.check(self.rawtext('text','callback target or signature not supported'),'String',[],lambda msg:[self.raw('error:TypeError',[msg])])
                label=labels[i];fn,sc=self.callback_signatures[label]
                yes=self.check(self.raw('callback_frame',['cb']),'String',args,lambda parent:self.do('String',[('frame','String',self.pure('String',parent))],self.bind_packed(sc,fn,'pos','kw',['module','frame','pos','kw'],lambda vals:[self.call(label,'module','frame',*vals)])))
                return self.check(self.raw('callback_is:'+label,['cb']),'String',args,lambda flag:self.truth(flag,'String',args,yes,packed_dispatch(i+1)))
            body=packed_dispatch(0)
            if self.dynamic_record_constructors():
                def construct(obj):
                    return self.check(self.raw('attr:__init__',['cb']),'String',args+[obj],lambda ctor:self.check(self.raw('list',[obj]),'String',args+[obj,ctor],lambda pos:self.check(self.raw('call_pos_extend',[pos,'pos']),'String',['module','kw',obj,ctor,pos],lambda _:self.check(self.call('SOCallback.callPacked','module',ctor,pos,'kw'),'String',[obj],lambda result:[self.raw('record_type_finish',[obj,result])]))))
                yes=self.check(self.raw('record_type_allocate',['cb']),'String',args,construct)
                body=self.check(self.raw('record_type_callable',['cb']),'String',args,lambda flag:self.truth(flag,'String',args,yes,body))
            if self.has_foreign_domain('enum'):
                body=self.check(self.raw('enum_type_is',['cb']),'String',args,lambda flag:self.truth(flag,'String',args,[self.raw('enum_convert_packed',['cb','pos','kw'])],body))
            self.fn('String',args,body,name='SOCallback.callPacked')
        for count in sorted(self.callback_threads):
            args=['cb']+['arg'+str(i) for i in range(count)]
            self.fn('String',['module',*args],[self.call('SOCallback.call'+str(count),'module',*args)],name='SOCallback.thread'+str(count))

    def emit_signal_runtime(self):
        if not getattr(self,'signal_runtime',False):return
        if not self.http_linked_runtime:
            self.fail(self.module.tree,'signal registration requires linked listener polling',self.module)
        # The OS handler sets a flag; application callbacks run in Bend.
        def one(name,after):
            def invoke(cb,number):
                return self.check(self.raw('isnone',[cb]),'String',['context',cb,number],lambda absent:self.truth(absent,'String',['context',cb,number],after(),self.check(self.raw('none'),'String',['context',cb,number],lambda nil:self.check(self.call('SOCallback.call2','context',cb,number,nil),'String',['context'],lambda _:after()))))
            return self.check(self.raw('os_const:'+name),'String',['context'],lambda number:self.check(self.raw('signal_take',['context',number]),'String',['context',number],lambda cb:invoke(cb,number)))
        self.fn('String',['context'],one('SIGTERM',lambda:[self.raw('none')]),name='SOSignal.term')
        self.fn('String',['context'],one('SIGINT',lambda:[self.call('SOSignal.term','context')]),name='SOSignal.dispatch')
        self.defs.append('''@unsafe def SOSignal.accept_poll_loop(+server: String,+context: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +result : String <- SOSignal.dispatch(context)
    SOSignal.accept_poll_dispatch(Service.is_error(result),server,context,pause,result)

@unsafe def SOSignal.accept_poll_dispatch(bad: Bool,+server: String,+context: String,+pause: Chan(Unit),+result: String) -> IO(String):
  match bad:
    case True{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,result)
    case False{}:
      do IO<String>:
        +r : String <- Service.raw("ws_accept_poll",server)
        SOSignal.accept_poll_decide(Service.is_end(r),server,context,pause,r)

@unsafe def SOSignal.accept_poll_decide(pending: Bool,+server: String,+context: String,+pause: Chan(Unit),+r: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOSignal.accept_poll_loop(server,context,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,r)

def SOSignal.accept_poll(server: String,context: String) -> IO(String):
  do IO<String>:
    pause : Chan(Unit) <- Chan.new(Unit,1)
    SOSignal.accept_poll_loop(server,context,pause)
''')

    def emit_thread_runtime(self):
        if not self.thread_runtime:return
        # A descriptor holds the source target and captured handles. Start is
        # atomic; the spawned task owns its completion notification.
        def dispatch(i,targets):
            if i==len(targets):return ['IO.die(Unit,1,"unknown native thread target")']
            label,count=targets[i]
            def invoke():
                binds=[];args=[]
                for j in range(count+1):
                    idx=self.fresh('idx');arg=self.fresh('arg');binds.append((idx,'String',self.rawtext('integer',str(j))));binds.append((arg,'String',self.raw('thread_arg',['thread',idx])));args.append(arg)
                result=self.fresh('result');done=self.fresh('done');binds.extend([(result,'String',self.call(label,*args)),(done,'String',self.raw('thread_done',['thread',result]))]);return self.do('Unit',binds,[self.pure('Unit','Unit{}')])
            flag=self.fresh('flag');b=self.fresh('bool');choose=self.fn('Unit',[('flag','Bool',False),'thread'],['match flag:','  case True{}:',*self.indent(invoke(),4),'  case False{}:',*self.indent(dispatch(i+1,targets),4)])
            return self.do('Unit',[(flag,'String',self.raw('thread_is:'+label,['thread'])),(b,'Bool','Service.flag('+flag+')')],[self.call(choose,b,'thread')])
        self.fn('Unit',['thread'],dispatch(0,list(self.thread_targets.items())),name='SOThread.invoke')
        self.wait_runtime=True
        self.defs.append('''def SOThread.run(+thread: String) -> IO(Unit):
  do IO<Unit>:
    +ready : String <- SOAsync.poll("timer_poll",thread)
    flag : Bool <- Service.flag(ready)
    SOThread.run_ready(flag,thread)

def SOThread.run_ready(ready: Bool,thread: String) -> IO(Unit):
  match ready:
    case True{}:
      SOThread.invoke(thread)
    case False{}:
      do IO<Unit>:
        nil : String <- Service.raw("none","")
        done : String <- Service.raw("thread_done",thread ++ "," ++ nil)
        IO.pure(Unit,Unit{})''')
        self.fn('String',['thread'],self.check(self.raw('thread_begin',['thread']),'String',['thread'],lambda _ : ['do IO<String>:','  IO.spawn(Unit,SOThread.run(thread))','  Service.raw("none","")']),name='SOThread.start')

    def websocket_callback(self,node,sc,count):
        if isinstance(node,ast.Constant) and node.value is None and count==2:return self.expr(node,sc)
        if isinstance(node,ast.Name) and sc.local(node.id):return self.expr(node,sc)
        cls=getattr(sc,'cls',None)
        if cls and isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.value.id=='self' and self.method_owner(sc.module,cls,node.attr):
            target,fn=self.bound_target(node,sc,kind='transport');params,defaults,po,kw=self.params(fn,1)
            if len(params)!=count or defaults or kw or fn.args.vararg:self.fail(node,'WebSocket callback signature not reviewed',sc.module)
            label=self.label(sc.module,cls+'.@ws_callback:'+node.attr)
            if label not in self.bound_ws_callbacks:
                self.bound_ws_callbacks.add(label);self.callback_targets[label]=count
                args=['arg'+str(i) for i in range(count)]
                self.fn('String',['module','parent',*args],self.check(self.raw('get:self',['parent']),'String',['module',*args],lambda obj:[self.call(target,'module',obj,*args)]),name=label)
            return self.fn('String',['frame'],[self.raw('callback:'+label,['frame'])])
        self.fail(node,'WebSocket callback must be a closed lexical callback or self method',sc.module)
    def websocket_ctor(self,n,sc):
        parent=self.parents.get(n)
        if not isinstance(parent,ast.withitem) or parent.context_expr is not n:self.fail(n,'WebSocket listener requires an explicit context manager',sc.module)
        # Scoped binding intentionally refuses production options until the
        # native implementation can preserve them (not merely parse them).
        params=['handler','host','port','process_request','compression','max_size','max_queue','open_timeout','ping_interval','close_timeout','ssl']
        defaults={'process_request':None,'compression':'deflate','max_size':1048576,'max_queue':16,'open_timeout':10,'ping_interval':20,'close_timeout':10,'ssl':None}
        nodes,order=self.bind_call(n,params,defaults,kwonly=params[3:],sc=sc)
        for key,value in [('compression',None)]:
            x=nodes[order[params.index(key)]]
            if not isinstance(x,ast.Constant) or x.value!=value:self.fail(x,'native loopback WebSocket transport requires '+key+'='+repr(value),sc.module)
        self.ws_runtime=True;self.callback_calls.update((1,2))
        handler_i=order[0];http_i=order[3]
        exprs=[self.websocket_callback(x,sc,1) if i==handler_i else self.websocket_callback(x,sc,2) if i==http_i else self.expr(x,sc) for i,x in enumerate(nodes)]
        # Dynamic SSL expressions must yield a valid server context.
        tls=nodes[order[10]]
        secure=not (isinstance(tls,ast.Constant) and tls.value is None)
        indices=(1,2,5,0,3,6,7,8,9,10) if secure else (1,2,5,0,3,6,7,8,9)
        return self.fn('String',['frame'],self.evals([self.call(x,'frame') for x in exprs],'String',['frame'],lambda v:[self.raw('ws_listen_tls' if secure else 'ws_listen_extended',[v[order[i]] for i in indices])]))
    def has_tcp_domain(self):
        if not hasattr(self,'_tcp_domain'):
            self._tcp_domain=any(isinstance(n,ast.Call) and self.lookup_binding(n.func,Scope(m,top=True))==('foreign','socket','create_connection') for m in self.modules.values() for n in ast.walk(m.tree))
        return self._tcp_domain
    def has_url_domain(self):
        return self.has_foreign_domain("urllib.request") or self.has_foreign_domain("http.client")

    def has_foreign_domain(self, module):
        return any(b[:2]==("foreign",module) or b[0]=="foreign_namespace" and module in b[2] for m in self.modules.values() for b in m.imports.values())

    def has_traceback_domain(self):
        if not hasattr(self,'_traceback_domain'):
            self._traceback_domain=self.has_foreign_domain('traceback') or any(isinstance(x,ast.ImportFrom) and x.module=='traceback' or isinstance(x,ast.Import) and any(a.name=='traceback' for a in x.names) for m in self.modules.values() for x in ast.walk(m.tree))
        return self._traceback_domain

    def has_weakref_domain(self):
        if not hasattr(self,'_weakref_domain'):
            self._weakref_domain=self.has_foreign_domain('weakref') or any(isinstance(x,ast.ImportFrom) and x.module=='weakref' or isinstance(x,ast.Import) and any(a.name=='weakref' for a in x.names) for m in self.modules.values() for x in ast.walk(m.tree))
        return self._weakref_domain

    def has_fdb_domain(self):
        if not hasattr(self,'_fdb_domain'):
            self._fdb_domain=self.has_foreign_domain('fdb') or any(isinstance(x,ast.Import) and any(a.name=='fdb' for a in x.names) for m in self.modules.values() for x in ast.walk(m.tree))
        return self._fdb_domain
    def has_websocket_domain(self):
        return self.ws_runtime or any(self.has_foreign_domain(m) for m in ('websockets.sync.server','websockets.sync.client')) or any(isinstance(x,ast.ImportFrom) and x.module in ('websockets.sync.server','websockets.sync.client') for m in self.modules.values() for x in ast.walk(m.tree))

    def entry_listener_gc_safe(self,n,sc):
        """Prove a narrowly scoped idle root boundary, not general live GC.

        No user call may enter main, and the serve_forever expression must be
        the sole statement in its with body, at entry function scope (possibly
        nested in if branches). No expression operand, loop iterator, enclosing
        context manager, or exception flow can be suspended across the call.
        The source frame owns its locals and global frame; the explicit server
        root owns the callbacks and their captured lexical frames.
        """
        if not self.service_entry or sc.module is not self.module or n.args or n.keywords:
            return False
        expr=self.parents.get(n);with_=self.parents.get(expr)
        if not isinstance(expr,ast.Expr) or not isinstance(with_,ast.With) or with_.body!=[expr] or len(with_.items)!=1:
            return False
        item=with_.items[0];ctx=item.context_expr
        if not isinstance(item.optional_vars,ast.Name) or not isinstance(n.func.value,ast.Name) or n.func.value.id!=item.optional_vars.id:
            return False
        if not isinstance(ctx,ast.Call) or self.lookup_binding(ctx.func,sc)!=('foreign','websockets.sync.server','serve'):
            return False
        parent=self.parents.get(with_)
        while isinstance(parent,ast.If):parent=self.parents.get(parent)
        if parent is not self.module.functions.get('main'):
            return False
        # Reject recursion, aliases, or explicit source calls into the entry.
        # The module-level __main__ guard is removed from emitted control flow.
        for mod in self.modules.values():
            for node in ast.walk(mod.tree):
                if isinstance(node,ast.Name) and node.id=='main' and isinstance(node.ctx,ast.Load):
                    if mod is not self.module:return False
                    from .project import main_guard
                    guard=mod.tree.body[-1]
                    if not main_guard(guard) or node not in set(ast.walk(guard)):return False
        return True

    def transport_method(self,n,sc,name):
        # Evaluate receiver and explicit arguments exactly once, in source
        # order. Resolve overloaded names against runtime receiver identity.
        # Defaults are evaluated only for the selected branch.
        if any(isinstance(a,ast.Starred) for a in n.args) or any(k.arg is None for k in n.keywords):self.fail(n,'transport method expansion not reviewed',sc.module)
        explicit=[*n.args,*(k.value for k in n.keywords)]
        native={'send':(['message'],{}),'close':(['code','reason'],{'code':1000,'reason':''}),'respond':(['status','text'],{}),'getsockname':([],{}),'shutdown':([],{}),'serve_forever':([],{}),'recv':(['timeout'],{'timeout':None}),'start':([],{})}
        candidates=self.method_rows(name)
        tcp_specs={'close':([],{}),'shutdown':(['how'],{}),'recv':(['bufsize'],{}),'sendall':(['data'],{}),'settimeout':(['value'],{}),'gettimeout':([],{}),'getsockname':([],{})}
        self.ws_runtime=True;self.callback_calls.update((1,2))
        if name in tcp_specs and self.has_tcp_domain():self.wait_runtime=True
        if name=='start':self.thread_runtime=True
        def bad(kind,msg,cap):return self.check(self.rawtext('text',msg),'String',cap,lambda r:[self.raw('error:'+kind,[r])])
        def dispatch(v):
            cap=['frame',*v];receiver=v[0];provided=v[1:]
            def bound(params,defaults,pos,kw,call):
                try:nodes,order=self.bind_call(n,params,defaults,posonly=pos,kwonly=kw,sc=sc)
                except TranslationError:return bad('TypeError','invalid '+name+' arguments',cap)
                return self.eval_nodes(nodes[len(explicit):],sc,'String',cap,lambda extra:call([(*provided,*extra)[i] for i in order]))
            def native_call(args):
                if name=='start':return [self.call('SOThread.start',receiver)]
                if name=='recv':return [self.call('SOWs.recv',receiver,*args)]
                if name=='send':return [self.call('SOWs.send',receiver,*args)]
                if name=='close':return [self.call('SOWs.close',receiver,*args)]
                if name=='serve_forever':
                    if self.entry_listener_gc_safe(n,sc):return [self.call('SOWs.accept_rooted_loop',receiver,'frame')]
                    return [self.call('SOWs.accept_loop',receiver)]
                cmd={'send':'ws_send','close':'ws_close','respond':'ws_http_respond','getsockname':'ws_sockname','shutdown':'ws_shutdown'}[name]
                return [self.raw(cmd,[receiver,*args])]
            def branch(i):
                if i==len(candidates):
                    fail=[self.raw('method_error:'+name,[receiver])]
                    if name=='close':
                        filecall=bound([],{},[],[],lambda _:[self.raw('file_close',[receiver])])
                        return self.check(self.raw('is_file_handle',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,filecall,fail))
                    return fail
                m,c,owner,oc,f=candidates[i]
                if f.args.vararg or f.args.kwarg:yes=bad('TypeError','variadic method not reviewed',cap)
                else:
                    p,d,po,k=self.params(f,1)
                    yes=bound(p,d,po,k,lambda args:self.check(self.raw('module',['frame']),'String',list(dict.fromkeys(cap+args)),lambda root:[self.call(self.label(owner,oc+'.'+name),root,receiver,*args)]))
                return self.check(self.raw('isclass:'+m.name+'.'+c,[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
            normal=branch(0)
            if name in native:
                p,d=native[name];yes=bound(p,d,[],[],native_call)
                kind='is_thread' if name=='start' else 'is_ws_server' if name in ('getsockname','shutdown','serve_forever') else 'is_ws_connection'
                normal=self.check(self.raw(kind,[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,normal))
            if name in tcp_specs and self.has_tcp_domain():
                p,d=tcp_specs[name]
                def tcp_call(args):
                    if name in ('recv','sendall'):
                        return [self.call('SOAsync.poll',text('tcp_'+name+'_poll'),' ++ "," ++ '.join([receiver,*args]))]
                    return [self.raw('tcp_'+name,[receiver,*args])]
                yes=bound(p,d,[],[],tcp_call)
                normal=self.check(self.raw('tcp_is',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,normal))
            if name=='close' and self.has_foreign_domain('http.client'):
                close=bound([],{},[],[],lambda _:[self.raw('http_client_close',[receiver])])
                normal=self.check(self.raw('http_client_is',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,close,normal))
            if name=='close' and self.has_url_domain():
                close=bound([],{},[],[],lambda _:[self.raw('url_close',[receiver])])
                normal=self.check(self.raw('is_url_response',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,close,normal))
            if name=='close' and self.has_foreign_domain('sqlite3'):
                close=bound([],{},[],[],lambda _:[self.raw('sqlite_close',[receiver])])
                return self.check(self.raw('sqlite_is_resource',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,close,normal))
            return normal
        return self.fn('String',['frame'],self.eval_nodes([n.func.value,*explicit],sc,'String',['frame'],dispatch))

    def record_opcode(self,mod,name):
        if name in mod.record_errors:return 'record_exception_slots:' if name in mod.slotted_records else 'record_exception:'
        if name in mod.slotted_records:return 'record_slots:'
        return 'record_mutable:' if name in mod.mutable_records else 'record:'
    def finish_record(self,action,mod,cls,initargs=()):
        if '__post_init__' not in mod.classes[cls]:return [action]
        return self.check(action,'String',['frame',*initargs],lambda obj:self.invoke_post_init(mod,cls,obj,['frame',obj,*initargs],initargs))
    def invoke_post_init(self,mod,cls,obj,cap,initargs=()):
        def scoped(root):
            active=list(dict.fromkeys([*cap,root,obj,*initargs]))
            def run(_):
                result=self.fresh('post');leave=self.fresh('leave')
                # Leave even when source post-init returns an error handle.
                # Only then propagate the original result. Both handles are
                # already evaluated String values, not IO(String) actions;
                # lift them into pure IO for the checked continuation.
                return self.do('String',[(result,'String',self.call(self.label(mod,cls+'.__post_init__'),root,obj,*initargs)),(leave,'String',self.raw('record_post_init_leave',[root,obj]))],self.check(self.pure('String',leave),'String',[result,obj],lambda _:self.check(self.pure('String',result),'String',[obj],lambda _:[self.pure('String',obj)])))
            return self.check(self.raw('record_post_init_enter',[root,obj]),'String',active,run)
        return self.check(self.raw('module',['frame']),'String',cap,scoped)
    def record_replace_result(self,n,sc,action):
        rows=[(m,c) for m in self.modules.values() for c in m.frozen_records if '__post_init__' in m.classes[c]]
        if not rows:return [action]
        if sc.init:self.fail(n,'record replace with post-init requires declaration-order linkage',sc.module)
        def finish(obj):
            cap=['frame',obj]
            def branch(i):
                if i==len(rows):return [self.pure('String',obj)]
                m,c=rows[i]
                return self.check(self.raw('isclass:'+m.name+'.'+c,[obj]),'String',cap,lambda flag:self.truth(flag,'String',cap,self.invoke_post_init(m,c,obj,cap),branch(i+1)))
            return branch(0)
        return self.check(action,'String',['frame'],finish)
    def dynamic_replace_record(self,n,sc):
        # Evaluate the record once and consume keyword expansions in source
        # order. Reconstruct via its live type descriptor, so a wrapped
        # __init__ and __post_init__ execute as for a normal call.
        self.callback_packed=True
        kwargs=copy.copy(n);kwargs.args=[]
        def with_record(values):
            obj=values[0]
            def invoke(pos,kw,caps):
                return self.check(self.raw('record_replace_arguments',['frame',obj,kw]),'String',caps,lambda changes:
                    self.check(self.raw('type_of',['frame',obj]),'String',['frame',pos,changes],lambda cls:
                        self.check(self.raw('module',['frame']),'String',[cls,pos,changes],lambda context:
                            [self.call('SOCallback.callPacked',context,cls,pos,changes)])))
            return self.pack_call(kwargs,sc,['frame',obj],None,invoke)
        return self.fn('String',['frame'],self.eval_nodes(n.args,sc,'String',['frame'],with_record))
    def replace_record(self,n,sc,nodes):
        return self.fn('String',['frame'],self.eval_nodes(nodes,sc,'String',['frame'],lambda v:self.record_replace_result(n,sc,self.raw('record_replace',v))))
    def keyed_extrema(self,n,sc,name):
        # One iterable, explicit key, no default. Evaluate each key once,
        # interleave iteration and comparison, retain first item on ties.
        self.callback_calls.add(1)
        if self.has_websocket_domain():self.ws_runtime=True;self.callback_calls.update((1,2))
        next_item=lambda it:self.call('SOGenerator.next',it) if self.generator_runtime else self.call('SOWs.iter_next',it) if self.has_websocket_domain() else self.raw('next',[it])
        key=self.fn('String',['root','cb','item'],self.check(self.raw('isnone',['cb']),'String',['root','cb','item'],lambda flag:self.truth(flag,'String',['root','cb','item'],[self.pure('String','item')],[self.call('SOCallback.call1','root','cb','item')])))
        loop='SOG.'+self.fresh('extrema')
        caps=['root','cb','it','best','bestkey','item']
        def keyed(k):
            live=caps+[k]
            return self.check(self.raw('extrema_'+('lt' if name=='min' else 'gt'),[k,'bestkey']),'String',live,lambda better:self.truth(better,'String',live,[self.call(loop,'root','cb','it','item',k)],[self.call(loop,'root','cb','it','best','bestkey')]))
        got=self.fn('String',[('bad','Bool',False),*caps],['match bad:','  case True{}:','    '+self.pure('String','item'),'  case False{}:',*self.indent(self.check(self.call(key,'root','cb','item'),'String',caps,keyed),4)])
        choose=self.fn('String',[('end','Bool',False),*caps],['match end:','  case True{}:','    '+self.pure('String','best'),'  case False{}:','    '+self.call(got,'Service.is_error(item)',*caps)])
        self.fn('String',caps[:-1],self.do('String',[('item','String',next_item('it'))],[self.call(choose,'Service.is_end(item)',*caps)]),name=loop)
        first=['root','cb','it','item']
        empty=self.check(self.rawtext('text',name+'() arg is an empty sequence'),'String',[],lambda msg:[self.raw('error:ValueError',[msg])])
        first_good=self.fn('String',[('bad','Bool',False),*first],['match bad:','  case True{}:','    '+self.pure('String','item'),'  case False{}:',*self.indent(self.check(self.call(key,'root','cb','item'),'String',first,lambda k:[self.call(loop,'root','cb','it','item',k)]),4)])
        first_choose=self.fn('String',[('end','Bool',False),*first],['match end:','  case True{}:',*self.indent(empty,4),'  case False{}:','    '+self.call(first_good,'Service.is_error(item)',*first)])
        start=self.fn('String',first[:-1],self.do('String',[('item','String',next_item('it'))],[self.call(first_choose,'Service.is_end(item)',*first)]))
        return self.fn('String',['frame'],self.eval_nodes([n.args[0],n.keywords[0].value],sc,'String',['frame'],lambda v:self.check(self.raw('iter',[v[0]]),'String',['frame',*v],lambda it:self.check(self.raw('module',['frame']),'String',[v[1],it],lambda root:[self.call(start,root,v[1],it)]))))

    def sort_call(self,n,sc,*,inplace):
        self.sort_runtime=True;self.callback_calls.add(1)
        params=['key','reverse'] if inplace else ['iterable','key','reverse']
        nodes,order=self.bind_call(n,params,{'key':None,'reverse':False},posonly=[] if inplace else ['iterable'],kwonly=['key','reverse'],sc=sc)
        if inplace:nodes=[n.func.value,*nodes]
        def run(v):
            seq,key,rev=([v[0],*[v[j+1] for j in order]] if inplace else [v[j] for j in order])
            return self.check(self.raw('true' if inplace else 'false'),'String',['frame',seq,key,rev],lambda flag:self.check(self.raw('module',['frame']),'String',[seq,key,rev,flag],lambda module:[self.call('SOSort.run',module,seq,key,rev,flag)]))
        return self.fn('String',['frame'],self.eval_nodes(nodes,sc,'String',['frame'],run))

    def has_contextvar_domain(self):
        if not hasattr(self,'_contextvar_domain'):
            self._contextvar_domain=self.has_foreign_domain('contextvars') or any(isinstance(x,ast.ImportFrom) and x.module=='contextvars' or isinstance(x,ast.Import) and any(a.name=='contextvars' for a in x.names) for m in self.modules.values() for x in ast.walk(m.tree))
        return self._contextvar_domain
    def contextvar_method(self,n,sc,name):
        def fallback(v):
            cap=['frame',*v]
            yes=[self.raw('ctxvar_'+name,['frame',*v])]
            if name=='get' and len(v)>1:
                no=[self.raw('get',v)]
            elif name=='get':
                no=self.check(self.raw('true'),'String',cap,lambda flag:self.check(self.raw('none'),'String',cap+[flag],lambda nil:[self.raw('queue_get',[v[0],flag,nil])]))
            else:
                no=[self.raw('method_error:'+name,[v[0]])]
            return self.check(self.raw('ctxvar_is',[v[0]]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,no))
        return self.linked_method_call(n,sc,name,self.method_rows(name),native_fallback=fallback)
    def context_run(self,n,sc,target):
        owner=self.modules[target[1]];name=target[2];fn=owner.functions[name]
        if owner.value_library or fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs or len(n.args)-1!=len(fn.args.args)+len(fn.args.posonlyargs):
            self.fail(n,'Context.run requires fixed positional source callback and explicit arguments',sc.module)
        def dispatch(v):
            cap=['frame',*v]
            def entered(token):
                return self.check(self.raw('module',['frame']),'String',cap+[token],lambda module:self.check(self.call(self.label(owner,name),module,*v[1:]),'String',cap+[token],lambda result:self.check(self.raw('context_exit',['frame',token]),'String',[result],lambda _:[self.pure('String',result)]),allow_error=True))
            return self.check(self.raw('context_enter',['frame',v[0]]),'String',cap,entered)
        return self.fn('String',['frame'],self.eval_nodes([n.func.value,*n.args[1:]],sc,'String',['frame'],dispatch))

    def scoped_file_call(self,n,sc,receiver=None):
        parent=self.parents.get(n)
        if not isinstance(parent,ast.withitem) or parent.context_expr is not n:self.fail(n,'open requires an explicit context manager',sc.module)
        if receiver is None and 1<=len(n.args)<=2 and not n.keywords and (len(n.args)==1 or isinstance(n.args[1],ast.Constant) and n.args[1].value in ('r','rb')):
            return self.fn('String',['frame'],self.eval_nodes(n.args[:1],sc,'String',['frame'],lambda v:[self.raw('open_binary' if len(n.args)==2 and n.args[1].value=='rb' else 'open_text',v)]))
        if receiver is not None and len(n.args)==1 and isinstance(n.args[0],ast.Constant) and n.args[0].value in ('w','a','x') and len(n.keywords)==3:
            opts={k.arg:k.value for k in n.keywords}
            if set(opts)=={'encoding','errors','newline'} and all(isinstance(opts[k],ast.Constant) and opts[k].value==v for k,v in [('encoding','utf-8'),('errors','replace'),('newline','\n')]):
                n=copy.copy(n);n.keywords=[k for k in n.keywords if k.arg=='encoding']
        params=['mode','encoding'] if receiver is not None else ['file','mode','encoding']
        nodes,order=self.bind_call(n,params,{'mode':'r','encoding':None},kwonly=['encoding'],sc=sc)
        mode=nodes[order[-2]];encoding=nodes[order[-1]]
        if not isinstance(mode,ast.Constant) or mode.value not in ('r','rb','w','wb','a','ab','x','xb') or not isinstance(encoding,ast.Constant) or encoding.value not in (None,'utf-8','ascii') or mode.value.endswith('b') and encoding.value is not None:
            self.fail(n,'scoped regular-file mode/encoding outside reviewed domain',sc.module)
        prefix=[receiver] if receiver is not None else []
        return self.fn('String',['frame'],self.eval_nodes(prefix+nodes,sc,'String',['frame'],lambda v:[self.raw('path_open_mode' if prefix else 'open_mode',v[:1]+[v[i+len(prefix)] for i in order] if prefix else [v[i] for i in order])]))
    def call_expr(self,n,sc):
        if getattr(self,"contextmanager_declared",False):
            from .service_contextmanager import reject_call
            reject_call(self,n,sc)
        if isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Call) and isinstance(n.func.value.func,ast.Name) and n.func.value.func.id=='super':return self.super_call(n,sc)
        ref=self.lookup_binding(n.func,sc)
        if self.runtime_module_objects and not ref and not getattr(n,'_so_no_module_dispatch',False) and isinstance(n.func,ast.Attribute) and any(n.func.attr in m.functions for m in self.modules.values() if not m.deferred_module_hook and not m.value_library):
            from .service_dynamic_imports import module_call
            return module_call(self,n,sc)
        def E(body):return self.fn('String',['frame'],body)
        def primitive(cmd,nodes):return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw(cmd,v)]))
        if ref==('foreign','traceback','format_exc'):
            if n.args or n.keywords or not sc.active_error:
                self.fail(n,'traceback.format_exc requires a direct active handler and no arguments',sc.module)
            return E(self.do('String',[(err:=self.fresh('err'),'String',self.raw('get:'+sc.active_error,['frame']))],[self.raw('trace_format',[err])]))
        # A pure Windows path predicate is lexical, not a host filesystem operation.
        if isinstance(n.func,ast.Attribute) and n.func.attr=='is_absolute' and not n.args and not n.keywords and isinstance(n.func.value,ast.Call):
            receiver=n.func.value
            if self.lookup_binding(receiver.func,sc)==('foreign','pathlib','PureWindowsPath') and len(receiver.args)==1 and not receiver.keywords and not self.expanded_call(receiver):
                return primitive('windows_path_is_absolute',receiver.args)
        if hasattr(n,'_so_record_field_names'):
            if ref!=('builtin','set'):self.fail(n,'dataclass field-key projection requires builtin set',sc.module)
            return primitive('set',[const(k) for k in n._so_record_field_names])
        if isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name):
            owner=n.func.value.id
            if not sc.local(owner) and owner not in sc.module.bindings:
                if owner=='int' and n.func.attr=='from_bytes':
                    nodes,order=self.bind_call(n,['bytes','byteorder','signed'],{'byteorder':'big','signed':False},kwonly=['signed'],sc=sc)
                    return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('int_from_bytes',[v[i] for i in order])]))
                if owner=='bytes' and n.func.attr=='fromhex' and len(n.args)==1 and not n.keywords:return primitive('bytes_fromhex',n.args)
                if owner=='dict' and n.func.attr=='fromkeys' and 1<=len(n.args)<=2 and not n.keywords:return primitive('dict_fromkeys',n.args+[const(None)] if len(n.args)==1 else n.args)
        if isinstance(n.func,ast.Attribute) and n.func.attr=='__init__' and self.lookup_binding(n.func.value,sc)==('error','Exception'):
            if getattr(sc,'cls',None) not in sc.module.record_errors or getattr(sc,'method_name','')!='__post_init__' or len(n.args)!=2 or n.keywords or not isinstance(n.args[0],ast.Name) or n.args[0].id!='self':self.fail(n,'explicit exception initialization outside record post-init',sc.module)
            return primitive('record_exception_init',[*n.args,*[const(k) for k in getattr(n,'_so_error_text_fields',())]])
        if isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id=='object' and n.func.attr=='__setattr__':
            cls=getattr(sc,'cls',None)
            if sc.local('object') or 'object' in sc.module.bindings or len(n.args)!=3 or n.keywords:self.fail(n,'object.__setattr__ restricted to declared fields in record post-init',sc.module)
            if not cls:
                # A helper may participate in a post-init call but may not
                # mutate records later. The active native scope is checked
                # against the logical task, not just the source helper name.
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.raw('record_post_init_set',['frame',*v])]))
            if cls not in sc.module.frozen_records or getattr(sc,'method_name','')!='__post_init__' or not isinstance(n.args[0],ast.Name) or n.args[0].id!='self':self.fail(n,'object.__setattr__ restricted to declared fields in record post-init',sc.module)
            if isinstance(n.args[1],ast.Constant):
                if type(n.args[1].value) is not str or n.args[1].value not in sc.module.frozen_records[cls][0]:self.fail(n,'object.__setattr__ restricted to declared fields in record post-init',sc.module)
                return primitive('record_init_set:'+n.args[1].value,[n.args[0],n.args[2]])
            return primitive('record_init_set_dynamic',n.args)
        if ref==('foreign','os','environ.get') and len(n.args) in (1,2) and not n.keywords and not self.expanded_call(n):
            return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:self.check(self.raw('environment',[]),'String',v,lambda env:[self.raw('get',[env,*v])])))
        # Use the same reviewed scalar call-chain recognizer as the legacy
        # compiler. Alias resolution excludes local shadowing; no byte object
        # is synthesized or allowed to escape the immediate encode/digest chain.
        aliases={name:binding[1] for name,binding in {**sc.module.imports,**sc.local_imports}.items()
                 if binding[0]=='foreign' and binding[2] is None and not sc.local(name)}
        scalar=native_scalar.recognize(n,aliases)
        if scalar is not None:
            opcode,args=scalar
            # Explicit byte-object Base64/ASCII chains must use the binary
            # adapter so arbitrary payloads and exception classes survive.
            if opcode not in (6,7,8,9):return primitive('scalar:'+str(opcode),args)
        # Foreign type/algorithm descriptors are static bindings; no substitute
        # algorithm, no user-provided native symbol or unverified signature.
        def binding(node):return self.lookup_binding(node,sc)
        ec='cryptography.hazmat.primitives.asymmetric'
        prim='cryptography.hazmat.primitives'
        def zero_call(node,b):return isinstance(node,ast.Call) and not node.args and not node.keywords and binding(node.func)==b
        def ecdsa(node):return isinstance(node,ast.Call) and binding(node.func)==('foreign',ec,'ec.ECDSA') and len(node.args)==1 and not node.keywords and zero_call(node.args[0],('foreign',prim,'hashes.SHA256'))
        if isinstance(n.func,ast.Attribute) and n.func.attr=='digest' and not n.args and not n.keywords:
            inner=n.func.value
            if isinstance(inner,ast.Call) and binding(inner.func)==('foreign','hashlib','sha256') and len(inner.args)==1 and not inner.keywords:return primitive('crypto:sha256_bytes',inner.args)
            if isinstance(inner,ast.Call) and binding(inner.func)==('foreign','hashlib','sha1') and len(inner.args)==1 and not inner.keywords:return primitive('crypto:sha1_bytes',inner.args)
            if isinstance(inner,ast.Call) and binding(inner.func)==('foreign','hmac','new'):
                args=list(inner.args)
                if len(args)==3 and not inner.keywords:digest=args.pop()
                elif len(args)==2 and len(inner.keywords)==1 and inner.keywords[0].arg=='digestmod':digest=inner.keywords[0].value
                else:digest=None
                if digest is not None and (binding(digest)==('foreign','hashlib','sha256') or isinstance(digest,ast.Constant) and digest.value=='sha256'):
                    return primitive('crypto:hmac_sha256_bytes',args)

        if isinstance(n.func,ast.Attribute) and n.func.attr=='hexdigest' and not n.args and not n.keywords:
            inner=n.func.value
            if isinstance(inner,ast.Call) and binding(inner.func)==('foreign','hashlib','sha256') and len(inner.args)==1 and not inner.keywords:return primitive('crypto:sha',inner.args)
            if isinstance(inner,ast.Call) and binding(inner.func)==('foreign','hmac','new'):
                args=list(inner.args)
                if len(args)==3 and not inner.keywords:digest=args.pop()
                elif len(args)==2 and len(inner.keywords)==1 and inner.keywords[0].arg=='digestmod':digest=inner.keywords[0].value
                else:digest=None
                if digest is not None and (binding(digest)==('foreign','hashlib','sha256') or isinstance(digest,ast.Constant) and digest.value=='sha256'):
                    return primitive('crypto:hmac_sha256',args)
        if ref in (('foreign','gzip','compress'),('foreign','gzip','decompress')):
            if ref[2]=='decompress' and len(n.args)==1 and not n.keywords:return primitive('gzip_decompress',n.args)
            if ref[2]=='compress' and len(n.args)==1 and all(k.arg=='compresslevel' for k in n.keywords):
                lvl=n.keywords[0].value if n.keywords else const(9)
                return primitive('gzip_compress',[n.args[0],lvl])
            self.fail(n,'gzip call shape unsupported',sc.module)
        if ref==('foreign','hashlib','sha256') and len(n.args)<=1 and not n.keywords and not self.expanded_call(n):
            return primitive('sha256_state_new',n.args or [const(b'')])
        if isinstance(n.func,ast.Attribute) and n.func.attr in ('update','digest','hexdigest') and not n.keywords and not self.expanded_call(n):
            receiver=n.func.value
            def hash_ctor(expr):
                return isinstance(expr,ast.Call) and binding(expr.func)==('foreign','hashlib','sha256') and len(expr.args)<=1 and not expr.keywords and not self.expanded_call(expr)
            known=hash_ctor(receiver)
            if isinstance(receiver,ast.Name) and sc.local(receiver.id) and receiver.id not in sc.captures and receiver.id not in sc.nonlocals:
                fn=n
                while fn is not None and not isinstance(fn,ast.FunctionDef):fn=self.parents.get(fn)
                if fn is not None:
                    stores=[x for x in ast.walk(fn) if isinstance(x,ast.Name) and x.id==receiver.id and isinstance(x.ctx,(ast.Store,ast.Del))]
                    shadowed=any((isinstance(x,ast.arg) and x.arg==receiver.id) or (isinstance(x,(ast.ExceptHandler,ast.FunctionDef,ast.ClassDef)) and getattr(x,'name',None)==receiver.id) or (isinstance(x,ast.alias) and (x.asname or x.name.split('.')[0])==receiver.id) for x in ast.walk(fn))
                    if len(stores)==1 and not shadowed:
                        assignment=self.parents.get(stores[0])
                        known=isinstance(assignment,ast.Assign) and len(assignment.targets)==1 and assignment in fn.body and assignment.lineno<n.lineno and hash_ctor(assignment.value)
            if known:
                count=1 if n.func.attr=='update' else 0
                if len(n.args)!=count:self.fail(n,'invalid SHA-256 method arguments',sc.module)
                return primitive('sha256_state_'+n.func.attr,[receiver,*n.args])
        if ref==('foreign','wsgiref.simple_server','make_server'):
            if sc.init or self.expanded_call(n) or len(n.args) not in (3,4) or (n.keywords and (len(n.args)!=3 or len(n.keywords)!=1 or n.keywords[0].arg!='server_class')):
                self.fail(n,'WSGI make_server needs host, port, app and optional static server_class',sc.module)
            server=n.args[3] if len(n.args)==4 else n.keywords[0].value if n.keywords else next((mkname(cls) for cls in sc.module.classes if sc.module.http_kinds.get(cls)=='wsgi_server' and any(isinstance(d,ast.ClassDef) and d.name==cls and getattr(d,'_so_http_kind',None)=='wsgi_server' for d in sc.module.tree.body)),None)
            target=self.lookup_binding(server,sc) if server is not None else None
            if not target or target[0] not in ('class','local_export') or self.modules[target[1]].http_kinds.get(target[2])!='wsgi_server':
                self.fail(n,'WSGI server_class must resolve to a linked WSGIServer',sc.module)
            app=n.args[2]
            if isinstance(app,ast.Attribute) and self.method_rows(app.attr):app._so_callback_default=True
            call=ast.copy_location(ast.Call(func=server,args=[ast.Tuple(elts=n.args[:2],ctx=ast.Load()),app],keywords=[]),n)
            call._so_wsgi_factory_call=True
            return self.call_expr(call,sc)
        if ref==('foreign',ec,'ec.generate_private_key') and len(n.args)==1 and not n.keywords and zero_call(n.args[0],('foreign',ec,'ec.SECP256R1')):return primitive('crypto:generate',[])
        if ref==('foreign',prim,'serialization.load_pem_public_key') and len(n.args)==1 and not n.keywords:return primitive('crypto:load',n.args)
        if ref==('foreign',prim,'serialization.load_pem_private_key'):
            if len(n.args)==2 and not n.keywords and isinstance(n.args[1],ast.Constant) and n.args[1].value is None:return primitive('crypto:load_private',n.args[:1])
            if len(n.args)==1 and len(n.keywords)==1 and n.keywords[0].arg=='password' and isinstance(n.keywords[0].value,ast.Constant) and n.keywords[0].value.value is None:return primitive('crypto:load_private',n.args)
            self.fail(n,'only explicit password=None PEM loading admitted',sc.module)
        if ref==('foreign','cryptography.hazmat.primitives.ciphers.aead','AESGCM') and len(n.args)==1 and not n.keywords:return primitive('aead_new',n.args)
        if ref==('foreign','secrets','token_bytes') and len(n.args)==1 and not n.keywords:return primitive('secret_token_bytes',n.args)
        x509_member=(ref[2][5:] if ref and ref[:2]==('foreign','cryptography') and (ref[2] or '').startswith('x509.') else ref[2] if ref and ref[:2]==('foreign','cryptography.x509') else None)
        if x509_member:
            if x509_member=='NameAttribute' and len(n.args)==2 and not n.keywords and binding(n.args[0])==('foreign','cryptography.x509.oid','NameOID.COMMON_NAME'):return primitive('x509_name_attr',n.args[1:])
            if x509_member in ('Name','load_pem_x509_certificate') and len(n.args)==1 and not n.keywords:return primitive('x509_name' if x509_member=='Name' else 'x509_load',n.args)
            if x509_member in ('CertificateBuilder','random_serial_number') and not n.args and not n.keywords:return primitive('x509_builder' if x509_member=='CertificateBuilder' else 'x509_serial',[])
            if x509_member=='BasicConstraints':
                nodes,order=self.bind_call(n,['ca','path_length'],{},sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('x509_basic',[v[i] for i in order])]))
            self.fail(n,'X.509 operation outside reviewed leaf domain: '+x509_member,sc.module)

        if ref==('foreign','base64','b32encode') and len(n.args)==1 and not n.keywords:return primitive('b32encode',n.args)
        if ref==('foreign','base64','b32decode') and len(n.args)==1 and (not n.keywords or len(n.keywords)==1 and n.keywords[0].arg=='casefold' and isinstance(n.keywords[0].value,ast.Constant) and n.keywords[0].value.value is False):return primitive('b32decode',n.args)
        if ref==('foreign','base64','b64encode') and len(n.args)==1 and not n.keywords:return primitive('b64encode',n.args)
        if ref==('foreign','base64','b64decode') and len(n.args)==1 and len(n.keywords)==1 and n.keywords[0].arg=='validate' and isinstance(n.keywords[0].value,ast.Constant) and n.keywords[0].value.value is True:return primitive('b64decode_strict',n.args)
        if ref==('foreign','base64','urlsafe_b64encode') and len(n.args)==1 and not n.keywords:return primitive('b64urlencode',n.args)
        if ref==('foreign','base64','urlsafe_b64decode') and len(n.args)==1 and not n.keywords:return primitive('b64urldecode',n.args)
        if ref==('builtin','isinstance') and len(n.args)==2 and not n.keywords:
            target=binding(n.args[1]);obj=n.args[0]
            if target==('foreign',ec,'ec.EllipticCurvePrivateKey'):return primitive('crypto:isprivate',[obj])
            if target==('foreign',ec,'ec.EllipticCurvePublicKey'):return primitive('crypto:ispublic',[obj])
            if target==('foreign',ec,'ec.SECP256R1') and isinstance(obj,ast.Attribute) and obj.attr=='curve':return primitive('crypto:curve',[obj.value])
        if not ref and isinstance(n.func,ast.Attribute):
            name=n.func.attr;obj=n.func.value
            if name=='open' and isinstance(self.parents.get(n),ast.withitem) and self.parents[n].context_expr is n and not self.method_rows('open') and self.has_foreign_domain('pathlib'):
                return self.scoped_file_call(n,sc,obj)
            if isinstance(obj,ast.Call) and self.lookup_binding(obj.func,sc)==('foreign','logging','getLogger'):
                if name not in ('debug','info','warning','error','critical') or len(obj.args)!=1 or obj.keywords or not n.args or n.keywords or self.expanded_call(n):self.fail(n,'logging outside reviewed default named-logger domain',sc.module)
                # Direct named logger only; no escaping descriptor or handler configuration.
                return primitive('log_default:'+name,[obj.args[0],*n.args])
            if self.has_foreign_domain('cryptography.hazmat.primitives.ciphers.aead') and name in ('encrypt','decrypt') and not self.method_rows(name):
                nodes,order=self.bind_call(n,['nonce','data','associated_data'],{},sc=sc)
                return E(self.eval_nodes([obj,*nodes],sc,'String',['frame'],lambda v:[self.raw('aead_'+name,[v[0],*[v[i+1] for i in order]])]))
            if name=='private_bytes' and not self.method_rows(name) and len(n.args)==3 and not n.keywords and binding(n.args[0])==('foreign',prim,'serialization.Encoding.PEM') and binding(n.args[1])==('foreign',prim,'serialization.PrivateFormat.PKCS8') and zero_call(n.args[2],('foreign',prim,'serialization.NoEncryption')):return primitive('crypto:private_pem',[obj])
            if (self.has_foreign_domain('cryptography') or self.has_foreign_domain('cryptography.x509')) and not self.method_rows(name):
                fields={'subject_name':'subject','issuer_name':'issuer','public_key':'public','serial_number':'serial','not_valid_before':'before','not_valid_after':'after'}
                if name in fields and len(n.args)==1 and not n.keywords:return primitive('x509_set:'+fields[name],[obj,*n.args])
                if name=='add_extension':
                    nodes,order=self.bind_call(n,['extval','critical'],{},sc=sc)
                    return E(self.eval_nodes([obj,*nodes],sc,'String',['frame'],lambda v:[self.raw('x509_extension',[v[0],*[v[i+1] for i in order]])]))
                if name=='public_bytes' and len(n.args)==1 and not n.keywords:
                    fmt=binding(n.args[0]);fmts={('foreign',prim,'serialization.Encoding.PEM'):'pem',('foreign',prim,'serialization.Encoding.DER'):'der'}
                    if fmt in fmts:return primitive('x509_'+fmts[fmt],[obj])
            if name=='to_bytes' and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                nodes,order=self.bind_call(n,['length','byteorder','signed'],{'length':1,'byteorder':'big','signed':False},kwonly=['signed'],sc=sc)
                return E(self.eval_nodes([obj,*nodes],sc,'String',['frame'],lambda v:[self.raw('int_to_bytes',[v[0],*[v[i+1] for i in order]])]))
            # Crypto algorithm descriptors are statically recognized, not
            # first-class source values. Unrelated source sign/verify methods
            # must not block this reviewed native call shape. The native
            # adapters still validate actual receiver and operand kinds.
            def crypto_signature_call(cmd,args):
                if self.method_rows(name):
                    from .service_contextmanager import exact_receiver
                    if (isinstance(obj,ast.Name) and obj.id=='self' and getattr(sc,'cls',None)) or exact_receiver(self,obj,sc) is not None:
                        self.fail(n,'native algorithm descriptor cannot be passed to a source receiver',sc.module)
                return primitive(cmd,[obj,*args])
            if name=='sign' and len(n.args)==2 and not n.keywords and zero_call(n.args[1],('foreign',prim,'hashes.SHA256')) and (self.has_foreign_domain('cryptography') or self.has_foreign_domain('cryptography.x509')):
                return crypto_signature_call('x509_sign',n.args[:1])
            if name in ('sign','verify') and not n.keywords and len(n.args)==(2 if name=='sign' else 3) and ecdsa(n.args[-1]):
                return crypto_signature_call('crypto:'+name,n.args[:-1])
            if name in ('encode','decode','rstrip','public_key','public_bytes') and any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'native byte/key adapter conflicts with source method',sc.module)
            if name in ('encode','decode') and len(n.args)<=1 and not n.keywords and (not n.args or isinstance(n.args[0],ast.Constant) and n.args[0].value in ('ascii','utf-8','utf8')):return primitive(name+'_ascii' if n.args and n.args[0].value=='ascii' else name,[obj])
            if name=='decode' and len(n.args)==1 and isinstance(n.args[0],ast.Constant) and n.args[0].value in ('ascii','utf-8') and len(n.keywords)==1 and n.keywords[0].arg=='errors' and isinstance(n.keywords[0].value,ast.Constant) and n.keywords[0].value.value=='ignore':return primitive('decode_ascii_ignore' if n.args[0].value=='ascii' else 'decode_utf8_ignore',[obj])
            if name=='decode' and len(n.args)==1 and isinstance(n.args[0],ast.Constant) and n.args[0].value=='utf-8' and len(n.keywords)==1 and n.keywords[0].arg=='errors' and isinstance(n.keywords[0].value,ast.Constant) and n.keywords[0].value.value=='replace':return primitive('decode_utf8_replace',[obj])
            if name=='encode' and len(n.args)==2 and not n.keywords and all(isinstance(k,ast.Constant) for k in n.args) and [k.value for k in n.args] in (['utf-8','surrogatepass'],['utf8','surrogatepass']):return primitive('encode',[obj])
            if name=='encode' and len(n.args)==2 and not n.keywords and all(isinstance(k,ast.Constant) for k in n.args) and [k.value for k in n.args]==['latin1','replace']:return primitive('encode_latin1_replace',[obj])
            if name in ('lstrip','rstrip') and len(n.args)<=1 and not n.keywords and not self.method_rows(name):return primitive(name,[obj,*n.args])
            if name=='decode' and len(n.args)==1 and isinstance(n.args[0],ast.Constant) and n.args[0].value in ('latin-1','latin1','iso-8859-1') and (not n.keywords or len(n.keywords)==1 and n.keywords[0].arg=='errors' and isinstance(n.keywords[0].value,ast.Constant) and n.keywords[0].value.value in ('strict','replace')):return primitive('decode_latin1',[obj])
            if name=='public_key' and not n.args and not n.keywords:return primitive('crypto:public',[obj])
            if name=='public_bytes' and len(n.args)==2 and not n.keywords and binding(n.args[1])==('foreign',prim,'serialization.PublicFormat.SubjectPublicKeyInfo'):
                fmt=binding(n.args[0]);fmts={('foreign',prim,'serialization.Encoding.PEM'):'pem',('foreign',prim,'serialization.Encoding.DER'):'der'}
                if fmt in fmts:return primitive('crypto:'+fmts[fmt],[obj])
        source_error=self.source_error_ref(n.func,sc)
        if source_error:return self.error_construction(n,sc,*source_error,as_value=True)
        if ref and ref[0]=='local_export':
            mod=self.modules[ref[1]];name=ref[2]
            if name in mod.functions:
                if sc.init and not self.safe_initializer_call(n,sc,mod,mod.functions[name]):self.fail(n,'initializer calling a source function needs declaration-order runtime',sc.module)
                if mod.value_library is not None:return self.value_call(n,sc,mod,name)
                return self.user_call(n,sc,mod,name,mod.functions[name])
            if name in mod.classes:ref=('class',mod.name,name)
            else:self.fail(n,'non-callable local export',sc.module)
        if ref and ref[0]=='classmethod':
            mod=self.modules[ref[1]];cls,name=ref[2:]
            if sc.init:self.fail(n,'initializer classmethod call needs declaration-order runtime',sc.module)
            return self.user_call(n,sc,mod,cls+'.@classmethod:'+name,mod.classmethods[cls][name])
        if ref and ref[0]=='staticmethod':
            mod=self.modules[ref[1]];cls,name=ref[2:]
            if sc.init:self.fail(n,'initializer staticmethod call needs declaration-order runtime',sc.module)
            return self.user_call(n,sc,mod,cls+'.@staticmethod:'+name,mod.static_methods[cls][name])
        if ref and ref[0]=='class':
            mod=self.modules[ref[1]];name=ref[2];methods=mod.classes[name];ctor_owner=self.method_owner(mod,name,'__init__');ctor=ctor_owner[2] if ctor_owner else None
            if mod.abstract_methods.get(name):self.fail(n,'cannot construct abstract class: '+name,sc.module)
            if mod.http_kinds.get(name)=='wsgi_server' and not getattr(n,'_so_wsgi_factory_call',False):
                self.fail(n,'direct WSGIServer constructor not linked; use make_server',sc.module)
            if name in mod.enum_members:
                if len(n.args)!=1 or n.keywords or isinstance(n.args[0],ast.Starred):self.fail(n,'enum conversion requires one value',sc.module)
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:self.check(self.raw('enum_type_get:'+mod.name+'.'+name,['frame']),'String',v,lambda t:[self.raw('enum_convert',[t,*v])])))
            if name in mod.frozen_records:
                if sc.init and '__post_init__' in methods:self.fail(n,'post-init record in module initializer needs declaration-order linkage',sc.module)
                fields,defaults=mod.frozen_records[name]
                parameters=mod.record_init_params.get(name,fields)
                initvars=mod.record_initvars.get(name,[])
                if sc.init:
                    # Container literals evaluate their elements at the same
                    # declaration-order position as a direct assignment.
                    parent=self.parents.get(n)
                    while isinstance(parent,(ast.List,ast.Tuple,ast.Set,ast.Dict)):
                        parent=self.parents.get(parent)
                    declaration=next(x for x in mod.tree.body if isinstance(x,ast.ClassDef) and x.name==name)
                    if mod is not sc.module or not isinstance(parent,(ast.Assign,ast.AnnAssign)) or parent not in mod.tree.body or parent.lineno<=declaration.lineno:
                        self.fail(n,'frozen record initializer needs prior local declaration',sc.module)
                if self.dynamic_record_constructors():return self.callback_call(n,sc,n.func)
                if self.expanded_call(n):
                    if sc.init:self.fail(n,'expanded record module initializer not linked',sc.module)
                    # Packed calls bind arguments before evaluating omitted factories.
                    default_count=len(defaults)
                    if parameters[len(parameters)-default_count:]!=list(defaults):self.fail(n,'record default ordering unavailable',sc.module)
                    fn=ast.FunctionDef(name='record_init',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=k) for k in parameters],vararg=None,kwonlyargs=[],kw_defaults=[],kwarg=None,defaults=list(defaults.values())),body=[],decorator_list=[])
                    def make(pos,kw,caps):
                        def bound(values):
                            return self.eval_nodes([const(k) for k in fields],sc,'String',list(dict.fromkeys(caps+values)),lambda names:self.finish_record(self.raw(self.record_opcode(mod,name)+mod.name+'.'+name,[v for k,f in zip(names,fields) for v in (k,values[parameters.index(f)])]),mod,name,[values[parameters.index(f)] for f in initvars]))
                        return self.bind_packed_record(sc,fn,pos,kw,caps,bound)
                    return E(self.pack_call(n,sc,['frame'],None,make))
                nodes,order=self.bind_call(n,parameters,defaults,sc=sc)
                # Native record construction is a field-only primitive; field
                # values are evaluated in Python argument order before allocation.
                names=[const(f) for f in fields]
                return E(self.eval_nodes([*nodes,*names],sc,'String',['frame'],lambda vs:self.finish_record(self.raw(self.record_opcode(mod,name)+mod.name+'.'+name,[v for i,f in enumerate(fields) for v in (vs[len(nodes)+i],vs[order[parameters.index(f)]])]),mod,name,[vs[order[parameters.index(f)]] for f in initvars])))
            if sc.init and not self.safe_mapping_initializer(n,sc,mod,name):self.fail(n,'initializer class call needs declaration-order runtime',sc.module)
            self.http_ctor_args(n,sc,mod,name)
            if ctor and (ctor.args.kwarg or ctor.args.vararg):self.fail(n,'variadic constructor not linked',sc.module)
            params,defaults,pos,kw=self.params(ctor,1) if ctor else ([],{},[],[])
            nodes,order=self.bind_call(n,params,defaults,posonly=pos,kwonly=kw,sc=sc)
            def make(vs):
                return self.check(self.object_action(mod,name),'String',['frame',*vs],lambda obj:self.check(self.raw('module',['frame']),'String',['frame',obj,*vs],lambda m:self.check(self.call(self.label(ctor_owner[0],ctor_owner[1]+'.__init__'),m,obj,*[vs[i] for i in order]),'String',[obj],lambda result:[self.pure('String',obj)]) if ctor else [self.pure('String',obj)]))
            return E(self.eval_nodes(nodes,sc,'String',['frame'],make))
        if ref and ref[0]=='builtin':
            name=ref[1]
            if name=='type' and len(n.args)==1 and not n.keywords:
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.raw('type_of',['frame',*v])]))
            if name in ('bytes','bytearray') and len(n.args)<=1 and not n.keywords:
                if n.args and isinstance(n.args[0],ast.GeneratorExp):
                    g=n.args[0]
                    if any(isinstance(x,(ast.GeneratorExp,ast.ListComp,ast.DictComp,ast.SetComp,ast.NamedExpr,ast.Lambda)) for x in ast.walk(g) if x is not g):self.fail(n,'nested binary generator requires separate lexical frame',sc.module)
                    if binding(mkname('bytearray'))!=('builtin','bytearray') or binding(mkname('bytes'))!=('builtin','bytes'):self.fail(n,'binary generator requires unshadowed binary constructors',sc.module)
                    return self.comprehension(g,sc,binary_result=name)
                return primitive('bytes_construct' if name=='bytes' else 'bytearray_construct',n.args)
            if name=='reversed' and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('sequence_reversed',n.args)
            if name=='zip' and not n.keywords and not self.expanded_call(n):return primitive('sequence_zip',n.args)
            if name=='pow' and len(n.args)==3 and not n.keywords:return primitive('pow_mod_positive',n.args)
            if name=='object' and not n.args and not n.keywords:return primitive('object:builtins.object',[])
            if name=='map' and len(n.args)==2 and not n.keywords and binding(n.args[0])==('builtin','str'):
                parent=self.parents.get(n)
                if isinstance(parent,ast.Starred) and isinstance(self.parents.get(parent),(ast.List,ast.Tuple)):
                    item='__so_'+self.fresh('mapitem');gen=ast.comprehension(target=mkname(item,True),iter=n.args[1],ifs=[],is_async=0)
                    comp=ast.copy_location(ast.ListComp(elt=ast.Call(func=n.args[0],args=[mkname(item)],keywords=[]),generators=[gen]),n)
                    self.parents[n.args[1]]=gen
                    return self.comprehension(comp,sc)
            if name=='map' and len(n.args)==2 and not n.keywords and isinstance(n.args[1],(ast.Tuple,ast.List)) and not any(isinstance(x,ast.Starred) for x in n.args[1].elts):
                # Fixed-size immediate unpack has no observable map-object lifetime.
                # All source arguments are evaluated first, then the immutable
                # static callable is invoked once per element, before assignment.
                parent=self.parents.get(n)
                targets=parent.targets if isinstance(parent,ast.Assign) else [parent.target] if isinstance(parent,ast.AnnAssign) else []
                target=binding(n.args[0])
                if len(targets)==1 and isinstance(targets[0],(ast.Tuple,ast.List)) and self.simple_unpack_target(targets[0]) and len(targets[0].elts)==len(n.args[1].elts) and target and target[0]=='local_export' and target[2] in self.modules[target[1]].functions:
                    item='__so_'+self.fresh('mapitem')
                    comp=ast.ListComp(elt=ast.Call(func=n.args[0],args=[mkname(item)],keywords=[]),generators=[ast.comprehension(target=mkname(item,True),iter=n.args[1],ifs=[],is_async=0)])
                    return self.comprehension(comp,sc)
                self.fail(n,'map requires fixed-size immediate unpack and immutable source callable',sc.module)
            if name=='ord' and len(n.args)==1 and not n.keywords:return primitive('ord',n.args)
            if name=='abs' and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('abs',n.args)
            if name=='hex' and len(n.args)==1 and not n.keywords:return primitive('int_hex',n.args)
            if name=='round' and len(n.args)==2 and not n.keywords and isinstance(n.args[1],ast.Constant) and type(n.args[1].value) is int and 0<=n.args[1].value<=15:return primitive('round_digits',n.args)
            if name=='dict' and n.keywords and not self.expanded_call(n) and len(n.args)<=1:
                return E(self.pack_call(n,sc,['frame'],None,lambda pos,kw,caps:[self.raw('dict_construct_packed',[pos,kw])]))
            if name=='divmod' and len(n.args)==2 and not n.keywords:
                # Operands evaluated once. Use the existing exact signed integer
                # operations and propagate division errors before computing mod.
                def divide(v):
                    cap=['frame',*v]
                    def quotient():
                        return self.check(self.raw('floordiv',v),'String',cap,lambda q:self.check(self.raw('mod',v),'String',[*cap,q],lambda r:[self.raw('tuple',[q,r])]))
                    def wrong():
                        return self.check(self.rawtext('text','divmod requires native integer operands'),'String',cap,lambda msg:[self.raw('error:TypeError',[msg])])
                    return self.check(self.raw('intpair',v),'String',cap,lambda flag:self.truth(flag,'String',cap,quotient(),wrong()))
                return E(self.eval_nodes(n.args,sc,'String',['frame'],divide))
            if name=='open':return self.scoped_file_call(n,sc)
            if name=='len' and len(n.args)==1 and not n.keywords and binding(n.args[0])==('foreign','os','environ'):return primitive('envlen',[])
            # Immediate CSV materialization is a reviewed foreign adapter,
            # not a first-class generator. Resolve it before generic consumers.
            if name=='list' and len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Call) and binding(n.args[0].func)==('foreign','csv','reader'):
                reader=n.args[0]
                if len(reader.args)!=1 or reader.keywords or self.expanded_call(reader):self.fail(reader,'CSV reader requires default dialect and one materialized input',sc.module)
                return primitive('common_csv',reader.args)
            if name=='set' and len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Call):
                mapped=n.args[0]
                if binding(mapped.func)==('builtin','map') and len(mapped.args)==2 and not mapped.keywords and not self.expanded_call(mapped) and binding(mapped.args[0])==('builtin','str'):
                    # The map iterator cannot escape its immediate set consumer.
                    # Convert and insert each element in iteration order, not
                    # through a separately materialized list.
                    item='__so_'+self.fresh('mapitem')
                    gen=ast.comprehension(target=mkname(item,True),iter=mapped.args[1],ifs=[],is_async=0)
                    comp=ast.copy_location(ast.SetComp(elt=ast.Call(func=mapped.args[0],args=[mkname(item)],keywords=[]),generators=[gen]),n)
                    self.parents[mapped.args[1]]=gen
                    return self.comprehension(comp,sc)
            if self.generator_runtime and name in ('iter','next','all','any','sum','list','tuple','set','dict','sorted') and n.args and not n.keywords:
                from .service_generators import consumer
                result=consumer(self,n,sc,name)
                if result is not None:return result
            if name in ('all','any'):
                if len(n.args)!=1 or n.keywords or not isinstance(n.args[0],ast.GeneratorExp):self.fail(n,name+' requires one immediate synchronous generator',sc.module)
                gen=n.args[0]
                if len(gen.generators)!=1 or gen.generators[0].is_async or not self.simple_unpack_target(gen.generators[0].target) or any(isinstance(x,(ast.GeneratorExp,ast.ListComp,ast.DictComp,ast.SetComp,ast.NamedExpr)) for x in ast.walk(gen) if x is not gen):self.fail(n,'quantifier generator outside single lexical target domain',sc.module)
                return self.comprehension(gen,sc,quantifier=name)
            if name=='sum':
                if len(n.args) not in (1,2) or n.keywords or not isinstance(n.args[0],ast.GeneratorExp) or len(n.args)==2 and not (isinstance(n.args[1],ast.Constant) and type(n.args[1].value) is int):
                    self.fail(n,'sum requires a closed synchronous generator and optional literal integer start',sc.module)
                gen=n.args[0]
                if len(gen.generators)!=1 or gen.generators[0].is_async or not self.simple_unpack_target(gen.generators[0].target):self.fail(n,'sum generator needs one ordinary local target',sc.module)
                if any(isinstance(x,(ast.GeneratorExp,ast.ListComp,ast.DictComp,ast.SetComp,ast.NamedExpr)) for x in ast.walk(gen) if x is not gen):
                    self.fail(n,'nested generator binding requires a separate lexical frame',sc.module)
                return self.comprehension(gen,sc,sum_start=n.args[1] if len(n.args)==2 else const(0))
            if name in ('hasattr','getattr','setattr') and len(n.args) in (2,3) and not n.keywords and not isinstance(n.args[1],ast.Constant):
                from .service_contextmanager import exact_receiver
                exact=exact_receiver(self,n.args[0],sc)
                if exact:
                    owner,cls=exact
                    # Dynamic names are safe in the closed ordinary-field
                    # domain. Descriptor-bearing classes require a dynamic
                    # descriptor dispatcher, not an instance-only lookup.
                    if cls not in owner.base_classes and cls not in owner.http_kinds and not owner.class_constants.get(cls) and not owner.properties.get(cls) and not owner.classmethods.get(cls) and not (set(owner.classes[cls])-{'__init__'}):
                        if name=='hasattr' and len(n.args)==2:return primitive('object_field_has',n.args)
                        if name=='getattr':return primitive('object_field_get_default' if len(n.args)==3 else 'object_field_get',n.args)
                        if name=='setattr' and len(n.args)==3:return primitive('object_field_set',n.args)
            if name=='getattr' and len(n.args)==3 and not n.keywords and binding(n.args[0])==('foreign','stat',None) and isinstance(n.args[1],ast.Constant) and n.args[1].value=='FILE_ATTRIBUTE_REPARSE_POINT':
                # stat exports this Windows bit value on all supported Python hosts.
                return E(self.eval_nodes([n.args[2]],sc,'String',['frame'],lambda v:[self.rawtext('integer','1024')]))
            if name=='getattr' and len(n.args)==3 and not n.keywords and binding(n.args[0])==('foreign','os',None) and isinstance(n.args[1],ast.Constant) and n.args[1].value in OS_CONSTANTS['os']:
                return E(self.eval_nodes([n.args[2]],sc,'String',['frame'],lambda v:[self.raw('os_const:'+n.args[1].value)]))
            if name=='hasattr' and len(n.args)==2 and not n.keywords and binding(n.args[0])==('foreign','os',None) and isinstance(n.args[1],ast.Constant) and n.args[1].value in OS_CONSTANTS['os']:
                return E([self.raw('true')]) # Linux target headers provide these constants.
            if name=='hasattr':
                if len(n.args)!=2 or n.keywords or not isinstance(n.args[1],ast.Constant) or type(n.args[1].value) is not str or not n.args[1].value.isascii() or not n.args[1].value.isidentifier() or n.args[1].value.startswith('__'):
                    self.fail(n,'attribute requires literal ordinary attribute name',sc.module)
                attr=n.args[1].value
                # Source classes have closed descriptors. For any other receiver,
                # unsupported native descriptor reflection must fail explicitly.
                rows=[(m,c) for m in self.modules.values() for c in m.classes]
                def reflect(v):
                    caps=['frame',*v];receiver=v[0]
                    def branch(i):
                        if i==len(rows):return self.check(self.rawtext('text','hasattr requires a linked source instance'),'String',caps,lambda msg:[self.raw('error:TypeError',[msg])])
                        m,c=rows[i]
                        if self.method_owner(m,c,attr) and not self.method_owner(m,c,attr,property_=True) or attr in m.classmethods.get(c,{}):yes=[self.raw('true')]
                        else:
                            def checked(result):
                                err=self.fn('String',[('bad','Bool',False),result],['match bad:','  case True{}:',*self.indent(self.check(self.raw('erris:AttributeError',[result]),'String',[result],lambda flag:self.truth(flag,'String',[result],[self.raw('false')],[self.pure('String',result)])),4),'  case False{}:','    '+self.raw('true')])
                                return [self.call(err,'Service.is_error('+result+')',result)]
                            action=self.fn('String',caps,self.read_attribute(attr,receiver,caps))
                            yes=self.check(self.call(action,*caps),'String',caps,checked,allow_error=True)
                        return self.check(self.raw('isclass:'+m.name+'.'+c,[receiver]),'String',caps,lambda flag:self.truth(flag,'String',caps,yes,branch(i+1)))
                    return branch(0)
                return E(self.eval_nodes(n.args[:1],sc,'String',['frame'],reflect))
            if name=='getattr' and len(n.args)==3 and not n.keywords and isinstance(n.args[1],ast.Constant) and type(n.args[1].value) is str and n.args[1].value.isascii() and n.args[1].value.isidentifier() and not n.args[1].value.startswith('__'):
                attr=n.args[1].value
                if self.property_candidates(attr):
                    def reflect(v):
                        caps=['frame',*v]
                        def fallback(i,rows):
                            if i==len(rows):return self.class_constant_read(attr,v[0],caps,[self.contextual_attribute('getattr_default',v)])
                            mod,cls=rows[i];owner,oc,_=self.method_owner(mod,cls,attr,property_=True)
                            result=self.fresh('property')
                            def read(root):
                                action=self.call(self.label(owner,oc+'.@property:'+attr),root,v[0])
                                def decide(r):
                                    bad=self.fn('String',[('bad','Bool',False),r,v[2]],['match bad:','  case True{}:',*self.indent(self.check(self.raw('erris:AttributeError',[r]),'String',[r,v[2]],lambda flag:self.truth(flag,'String',[r,v[2]],[self.pure('String',v[2])],[self.pure('String',r)])),4),'  case False{}:','    '+self.pure('String',r)])
                                    return [self.call(bad,'Service.is_error('+r+')',r,v[2])]
                                return self.check(action,'String',caps,decide,allow_error=True)
                            yes=self.check(self.raw('module',['frame']),'String',caps,read)
                            return self.check(self.raw('isclass:'+mod.name+'.'+cls,[v[0]]),'String',caps,lambda flag:self.truth(flag,'String',caps,yes,fallback(i+1,rows)))
                        return fallback(0,self.property_candidates(attr))
                    return E(self.eval_nodes(n.args,sc,'String',['frame'],reflect))
                rows=self.method_rows(attr)
                if rows:
                    if any(attr in owner.static_methods.get(oc,{}) for _,_,owner,oc,_ in rows):self.fail(n,'staticmethod reflection needs descriptor identity',sc.module)
                    if self.class_constant_candidates(attr):self.fail(n,'mixed class constant and method reflection not linked',sc.module)
                    return self.bound_method_reflection(n,sc,attr,rows)
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:self.class_constant_read(attr,v[0],['frame',*v],[self.contextual_attribute('getattr_default',v)])))
            if name=='getattr' and len(n.args)==2 and not n.keywords and not isinstance(n.args[1],ast.Constant) and any(m.frozen_records for m in self.modules.values()):
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.raw('record_getattr_dynamic_context',['frame',*v])])) if any(m.class_constants for m in self.modules.values()) else primitive('record_getattr_dynamic',n.args)
            if name=='getattr' and len(n.args)==3 and not n.keywords and self.has_websocket_domain():
                # Dynamic protocol close-field inspection is deliberately narrow.
                # Native dispatch rejects every other dynamic attribute name.
                return primitive('getattr_close_field',n.args)
            if name in ('getattr','setattr'):
                if len(n.args)!=(2 if name=='getattr' else 3) or n.keywords or not isinstance(n.args[1],ast.Constant) or type(n.args[1].value) is not str or not n.args[1].value.isascii() or not n.args[1].value.isidentifier() or n.args[1].value.startswith('__'):
                    self.fail(n,'attribute reflection needs a literal ordinary attribute name',sc.module)
                if any(n.args[1].value in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'attribute reflection of source methods requires descriptor protocol',sc.module)
                if name=='getattr':return E(self.eval_nodes([n.args[0]],sc,'String',['frame'],lambda v:self.read_attribute(n.args[1].value,v[0],['frame',*v])))
                self.reject_class_mutation(n.args[0],sc)
                if self.property_candidates(n.args[1].value):self.fail(n,'property setter protocol not lowered',sc.module)
                return E(self.eval_nodes([n.args[0],n.args[2]],sc,'String',['frame'],lambda v:[self.contextual_attribute('attrset:'+n.args[1].value,v)]))
            if name=='print':
                # Closed stream selection. Values, sep/end and flush are evaluated in source order.
                if len(n.args)!=1 or any(k.arg not in ('file','flush') for k in n.keywords):self.fail(n,'print supports one value and explicit standard stream',sc.module)
                stream='stdout';flush=const(False)
                for k in n.keywords:
                    if k.arg=='file':
                        binding=self.lookup_binding(k.value,sc)
                        if binding not in (('foreign','sys','stdout'),('foreign','sys','stderr')):self.fail(k,'print file must be a reviewed standard stream',sc.module)
                        stream=binding[2]
                    else:flush=k.value
                return primitive('print:'+stream,[n.args[0],flush])
            if name=='sorted' and n.keywords:return self.sort_call(n,sc,inplace=False)
            if name in ('min','max') and len(n.args)==1 and len(n.keywords)==1 and n.keywords[0].arg=='key' and not self.expanded_call(n):return self.keyed_extrema(n,sc,name)
            if n.keywords and name!='enumerate':self.fail(n,'builtin keyword call not lowered',sc.module)
            if name=='issubclass' and len(n.args)==2 and not n.keywords:
                if binding(n.args[1])==('foreign','enum','Enum'):
                    key=self.enum_type_key(binding(n.args[0]))
                    if key:return primitive('enum_subclass',[n.args[0]])
                    key=self.reflected_type_key(binding(n.args[0]))
                    if key:return E([self.raw('false')])
                    return primitive('enum_subclass',[n.args[0]])
                self.fail(n,'issubclass outside linked enum domain',sc.module)
            if name=='isinstance' and len(n.args)==2 and not n.keywords:
                term=n.args[1]
                target=binding(term)
                enum=self.enum_type_key(target)
                if enum:
                    if enum=='enum.Enum':return primitive('isinstance:Enum',[n.args[0]])
                    return E(self.eval_nodes([n.args[0],term],sc,'String',['frame'],lambda v:[self.raw('type_instance',v)]))
                if target==('builtin','type'):return primitive('isinstance:type',[n.args[0]])
                if target in (('foreign','typing','Mapping'),('foreign','typing','Sequence'),('foreign','collections.abc','Mapping'),('foreign','collections.abc','Sequence')):
                    return primitive('isinstance:'+target[2],[n.args[0]])
                if target==('foreign','os','PathLike'):return primitive('isinstance:PathLike',[n.args[0]])
                if target==('foreign','ssl','SSLContext'):return primitive('isinstance:SSLContext',[n.args[0]])
                if target==('foreign','websockets.exceptions','InvalidHandshake'):return primitive('exception_is:InvalidHandshake',[n.args[0]])
                if target==('foreign','websockets.exceptions','ConnectionClosed'):return primitive('exception_is:ConnectionClosed,ConnectionClosedOK,ConnectionClosedError',[n.args[0]])
                if target in (('error','Exception'),('error','BaseException')) and any(m.record_errors for m in self.modules.values()):return primitive('exception_base_is:'+target[1],[n.args[0]])
                source=self.source_error_ref(term,sc)
                if source or target and target[0]=='error' and target[1] in ERRORS:
                    owner,kind=source or (sc.module,target[1])
                    # Include the source-defined subclasses by name; the object
                    # store represents caught exceptions separately from raised errors.
                    kinds=[kind]
                    for m in self.modules.values():
                        for k,base in m.errors.items():
                            seen=set()
                            while base and base not in seen:
                                if base==kind:kinds.append(k);break
                                seen.add(base);base=m.errors.get(base)
                    return primitive('exception_is:'+','.join(dict.fromkeys(kinds)),[n.args[0]])
                if isinstance(term,ast.Tuple) and all((binding(t)==('builtin',t.id) and t.id in ('str','dict','list','tuple','bool','int','bytes','bytearray','float','complex','set','frozenset')) or (t.id=='memoryview' and not sc.local(t.id) and t.id not in sc.module.bindings and t.id not in sc.module.imports and binding(t) is None) for t in term.elts if isinstance(t,ast.Name)) and all(isinstance(t,ast.Name) for t in term.elts):
                    return primitive('isinstance_any:'+','.join(t.id for t in term.elts),[n.args[0]])
                if target and target[0] in ('class','local_export') and target[2] in self.modules[target[1]].classes:
                    rows=self.class_family(self.modules[target[1]],target[2])
                    def test(v):
                        cap=['frame',*v]
                        def branch(i):
                            if i==len(rows):return [self.raw('false')]
                            m,c=rows[i]
                            return self.check(self.raw('isclass:'+m.name+'.'+c,v),'String',cap,lambda flag:self.truth(flag,'String',cap,[self.raw('true')],branch(i+1)))
                        return branch(0)
                    return E(self.eval_nodes([n.args[0]],sc,'String',['frame'],test))
            if name=='isinstance' and len(n.args)==2 and not n.keywords and binding(n.args[1]) is None and (self.dynamic_record_constructors() or isinstance(n.args[1],ast.Call) and binding(n.args[1].func)==('builtin','type')):
                return primitive('type_instance',n.args)
            if name=='isinstance' and len(n.args)==2 and isinstance(n.args[1],ast.Name) and n.args[1].id in ('str','dict','list','tuple','bool','int','Path','bytes','bytearray','float','complex','set','frozenset'):
                return primitive('isinstance:'+n.args[1].id,[n.args[0]])
            if name=='callable' and len(n.args)==1:return primitive('callable',n.args)
            if name in ('repr','str','hash') and len(n.args)==1 and not n.keywords:
                method='__hash__' if name=='hash' else '__repr__'
                rows=self.method_rows(method)
                if rows:
                    # Evaluate once, resolve the real class, and check the
                    # Python protocol result before exposing it to the caller.
                    def dispatch(v):
                        cap=['frame',*v]; receiver=v[0]
                        body=[self.raw(name,v)]
                        for owner,cls,defmod,defcls,fn in reversed(rows):
                            yes=self.check(self.raw('module',['frame']),'String',cap,lambda root:self.check(self.call(self.label(defmod,defcls+'.'+method),root,receiver),'String',[],lambda result:[self.raw('protocol_hash_result' if name=='hash' else 'protocol_repr_result',[result])]))
                            body=self.check(self.raw('isclass:'+owner.name+'.'+cls,v),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,body))
                        return body
                    return E(self.eval_nodes(n.args,sc,'String',['frame'],dispatch))
                if name=='hash':return primitive('hash',n.args)
            if name in ('str','repr','bool','len','sorted') and len(n.args)==1 and not isinstance(n.args[0],ast.GeneratorExp):return primitive('truth' if name=='bool' else name,n.args)
            if name in ('max','min') and len(n.args)>=2 and not n.keywords and not self.expanded_call(n):
                if len(n.args)==2:return primitive(name,n.args)
                # Evaluate every argument before comparisons. Keep the first
                # operand on ties, using the same reviewed numeric ordering.
                def extrema(v):
                    def reduce(current,index):
                        if index==len(v)-1:return [self.raw(name,[current,v[index]])]
                        return self.check(self.raw(name,[current,v[index]]),'String',v[index+1:],lambda selected:reduce(selected,index+1))
                    return reduce(v[0],1)
                return E(self.eval_nodes(n.args,sc,'String',['frame'],extrema))
            if name in ('range','enumerate'):
                parent=self.parents.get(n)
                if not (isinstance(parent,(ast.For,ast.comprehension)) and parent.iter is n) and not (self.generator_runtime and name=='range'):self.fail(n,'iterator escape outside reviewed immediate iteration',sc.module)
                if name=='range' and 1<=len(n.args)<=3:return primitive('range',n.args)
                if name=='enumerate':
                    nodes,order=self.bind_call(n,['iterable','start'],{'start':0},sc=sc)
                    return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('enumerate',[v[i] for i in order])]))
                self.fail(n,'invalid iterator arguments',sc.module)
            if name=='int' and len(n.args)==1:return primitive('int',n.args)
            if name=='int' and len(n.args)==2:return primitive('int_base',n.args)
            if name=='format' and self.stateful_decimal and len(n.args)==2 and isinstance(n.args[1],ast.Constant) and n.args[1].value=='f':return primitive('decimal_fixed',[n.args[0]])
            if name=='float' and len(n.args)==1:return primitive('float_convert',n.args)
            if name in ('list','tuple','set','dict','sorted') and len(n.args)==1 and isinstance(n.args[0],ast.GeneratorExp):
                gen=n.args[0]
                if any(isinstance(x,(ast.GeneratorExp,ast.ListComp,ast.DictComp,ast.SetComp,ast.NamedExpr)) for x in ast.walk(gen) if x is not gen):self.fail(n,'nested generator binding requires a separate lexical frame',sc.module)
                return E(self.evals([self.call(self.comprehension(gen,sc),'frame')],'String',['frame'],lambda v:[self.raw({'list':'list_from','tuple':'tuple_from','set':'set_from','dict':'dictcopy','sorted':'sorted'}[name],v)]))
            if name=='dict' and len(n.args)<=1:return primitive('dictcopy' if n.args else 'dict',n.args)
            if name=='list' and len(n.args)==1 and isinstance(n.args[0],ast.Call) and isinstance(n.args[0].func,ast.Attribute) and n.args[0].func.attr=='get_range' and self.has_fdb_domain() and not any('get_range' in methods for m in self.modules.values() for methods in m.classes.values()):
                # The scoped FDB range operation returns a fresh materialized list.
                return self.expr(n.args[0],sc)
            if name=='frozenset' and len(n.args)<=1 and not self.expanded_call(n):
                if n.args and isinstance(n.args[0],ast.GeneratorExp):
                    gen=n.args[0]
                    if any(isinstance(x,(ast.GeneratorExp,ast.ListComp,ast.DictComp,ast.SetComp,ast.NamedExpr)) for x in ast.walk(gen) if x is not gen):self.fail(n,'nested generator binding requires a separate lexical frame',sc.module)
                    return E(self.evals([self.call(self.comprehension(gen,sc),'frame')],'String',['frame'],lambda v:[self.raw('frozenset_from',v)]))
                return primitive('frozenset_from' if n.args else 'frozenset',n.args)
            if name in ('list','tuple','set') and len(n.args)<=1:return primitive(name+'_from' if n.args else name,n.args)
            if name=='id' and len(n.args)==1:return primitive('identity',n.args)
            self.fail(n,'builtin call outside reviewed domain: '+name,sc.module)
        if ref and ref[0]=='foreign':
            mod,mem=ref[1:]
            if mod=='typing' and mem in ('get_origin','get_args','get_type_hints','TypeVar'):
                if len(n.args)!=1 or n.keywords or isinstance(n.args[0],ast.Starred):self.fail(n,'restricted annotation reflection expects one argument',sc.module)
                if mem=='get_type_hints':return self.type_hints_expr(n.args[0],sc)
                if mem=='TypeVar':return primitive('annotation_typevar',n.args)
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.raw('annotation_origin' if mem=='get_origin' else 'annotation_args',['frame',*v])]))
            if (mod,mem)==('http','HTTPStatus') and len(n.args)==1 and not n.keywords:
                from http import HTTPStatus
                return primitive('status_enum_value',[n.args[0],ast.Tuple(elts=[const(int(status)) for status in HTTPStatus],ctx=ast.Load())])
            if (mod,mem)==('ssl','SSLContext') and len(n.args)==1 and not n.keywords:return primitive('tls_context',n.args)
            if (mod,mem)==('ssl','create_default_context') and not n.args and not n.keywords:return primitive('tls_default_context',[])
            if (mod,mem)==('ssl','PEM_cert_to_DER_cert') and len(n.args)==1 and not n.keywords:return primitive('tls_pem_der',n.args)
            if (mod,mem)==('socket','create_connection'):
                nodes,order=self.bind_call(n,['address','timeout'],{},sc=sc);self.wait_runtime=True
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:self.check(self.raw('tcp_start',[v[i] for i in order]),'String',[],lambda conn:[self.call('SOAsync.poll',text('tcp_connect_poll'),conn)])))
            if (mod,mem)==('sqlite3','connect'):return service_sqlite.connection(self,n,sc)
            if (mod,mem)==('uuid','uuid4') and not n.args and not n.keywords:return primitive('uuid4',[])
            if mod=='math' and mem in ('ceil','floor','isfinite','fsum') and len(n.args)==1 and not n.keywords:return primitive('common_math_'+mem,n.args)
            if (mod,mem)==('html','escape'):
                nodes,order=self.bind_call(n,['s','quote'],{'quote':True},sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('common_html',[v[i] for i in order])]))
            if (mod,mem)==('shlex','quote') and len(n.args)==1 and not n.keywords:return primitive('common_quote',n.args)
            if (mod,mem)==('shlex','split'):
                nodes,order=self.bind_call(n,['s','comments','posix'],{'comments':False,'posix':True},sc=sc)
                if not isinstance(nodes[order[1]],ast.Constant) or nodes[order[1]].value is not False:self.fail(n,'shlex.split comments not supported',sc.module)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('common_split',[v[order[0]],v[order[2]]])]))
            if mod=='struct' and mem in ('pack','unpack') and len(n.args)==2 and not n.keywords and isinstance(n.args[0],ast.Constant) and n.args[0].value in ('>I','>Q'):
                return primitive('common_struct_'+mem+('4' if n.args[0].value=='>I' else '8'),n.args[1:])
            if mod=='binascii' and mem in ('hexlify','unhexlify','b2a_hex','a2b_hex') and len(n.args)==1 and not n.keywords:return primitive('common_unhex' if mem in ('unhexlify','a2b_hex') else 'common_hex',n.args)
            if mod=='re' and mem in ('match','search') and len(n.args)==2 and not n.keywords and isinstance(n.args[0],ast.Constant):
                if reviewed_search_regex(n.args[0].value):return primitive('common_regex_'+mem,n.args)
                alternatives=reviewed_prefix_alternatives(n.args[0].value) if mem=='match' else None
                if alternatives:return primitive('regex_first_match',[ast.List(elts=[const(a) for a in alternatives],ctx=ast.Load()),n.args[1]])
            # Dynamic expressions are checked against a bounded native grammar.
            if mod=='re' and mem=='match' and len(n.args)==2 and not n.keywords and not isinstance(n.args[0],ast.Constant):
                return primitive('regex_named_segments_match',n.args)
            # The two Mother redaction patterns have fixed replacement semantics.
            # Do not accept arbitrary case-insensitive regex or callbacks.
            if mod=='re' and mem=='sub' and len(n.args)==3 and not n.keywords and all(isinstance(a,ast.Constant) for a in n.args[:2]):
                pair=(n.args[0].value,n.args[1].value)
                if pair==(r'(?i)\b(password|passwd|secret|token|api[_-]?key|private[_-]?key|credential)\s*[:=]\s*([^\s,;]+)',r'\g<1>=[REDACTED]'):
                    return primitive('regex_redact_assignment',n.args[2:])
                if pair==(r'(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+','Bearer [REDACTED]'):
                    return primitive('regex_redact_bearer',n.args[2:])
            if mod=='re' and mem=='sub' and len(n.args)==3 and not n.keywords and isinstance(n.args[0],ast.Constant) and n.args[0].value in (r'[\s]+',r'\s+',r'[^A-Z0-9]+') and isinstance(n.args[1],ast.Constant) and type(n.args[1].value) is str and '\\' not in n.args[1].value:
                return primitive('regex_sub_space_run' if n.args[0].value in (r'[\s]+',r'\s+') else 'regex_sub_non_upper_alnum',[n.args[1],n.args[2]])
            if mod=='re' and mem=='sub' and len(n.args)==3 and not n.keywords and all(isinstance(a,ast.Constant) for a in n.args[:2]) and n.args[0].value==r'\{([a-z]+)\}' and n.args[1].value==r'(?P<\1>[^/]+)':
                return primitive('regex_named_segments_sub',n.args[2:])
            if mod=='re' and mem=='sub' and len(n.args)==3 and not n.keywords and isinstance(n.args[0],ast.Constant) and isinstance(n.args[0].value,str) and n.args[0].value and n.args[0].value.isascii() and not any(c in n.args[0].value for c in '.[]{}()*+?^$|\\') and isinstance(n.args[1],ast.Constant) and isinstance(n.args[1].value,str) and '\\' not in n.args[1].value:return primitive('common_regex_sub',n.args)

            if (mod,mem)==('importlib','import_module'):
                from .service_dynamic_imports import expression
                return expression(self,n,sc)
            if (mod,mem)==('decimal','Decimal') and len(n.args)<=1 and not n.keywords:
                return E(self.eval_nodes(n.args or [const(0)],sc,'String',['frame'],lambda v:[self.call('SODec.construct',*v)]))
            if mod==PRIVATE_MODULE and mem=='open_route':
                if sc.module.path!='main_computer/hub_private_https.py' or len(n.args)!=3 or n.keywords:self.fail(n,'private HTTPS wire binding is restricted to the reviewed adapter',sc.module)
                self.wait_runtime=True
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:self.check(self.raw('url_start_private',v),'String',[],lambda ticket:[self.call('SOAsync.poll',text('url_poll'),ticket)])))
            if (mod,mem)==('ipaddress','ip_address') and len(n.args)==1 and not n.keywords:
                return primitive('ip_address',n.args)
            if (mod,mem)==('http.client','HTTPResponse'):
                nodes,order=self.bind_call(n,['sock','method'],{'method':None},kwonly=['method'],sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('http_response_new',[v[i] for i in order])]))
            if mod=='http.client' and mem in ('HTTPConnection','HTTPSConnection'):
                tls=mem=='HTTPSConnection'
                params=['host','port','timeout']+(['context'] if tls else [])
                defaults={'port':None,'context':None} if tls else {'port':None}
                nodes,order=self.bind_call(n,params,defaults,kwonly=['context'] if tls else [],sc=sc)
                return E(self.eval_nodes([*nodes,const(tls),*([] if tls else [const(None)])],sc,'String',['frame'],lambda v:[self.raw('http_client_new',[*[v[i] for i in order[:3]],v[len(nodes)],v[order[3]] if tls else v[-1]])]))
            if mod=="urllib.request" and mem=="Request":
                nodes,order=self.bind_call(n,["url","data","headers","method"],{"data":None,"headers":ast.Dict(keys=[],values=[]),"method":None},kwonly=["method"],sc=sc)
                return E(self.eval_nodes(nodes,sc,"String",["frame"],lambda v:[self.raw("url_request",[v[i] for i in order])]))
            if mod=="urllib.request" and mem=="urlopen":
                nodes,order=self.bind_call(n,["url","timeout"],{},kwonly=["timeout"],sc=sc)
                self.wait_runtime=True
                return E(self.eval_nodes(nodes,sc,"String",["frame"],lambda v:self.check(self.raw("url_start",[v[i] for i in order]),"String",[],lambda ticket:[self.call("SOAsync.poll",text("url_poll"),ticket)])))
            if mod=="urllib.parse":
                if mem in ("urlparse","urlsplit","unquote","unquote_plus","urlencode") and len(n.args)==1 and not n.keywords:
                    return primitive({"urlparse":"url_parse","urlsplit":"url_split","unquote":"url_unquote","unquote_plus":"url_unquote_plus","urlencode":"url_encode_query"}[mem],n.args)
                if mem in ("quote","quote_plus","parse_qs"):
                    params=["qs","keep_blank_values"] if mem=="parse_qs" else ["string","safe"]
                    defaults={"keep_blank_values":False} if mem=="parse_qs" else {"safe":"/" if mem=="quote" else ""}
                    nodes,order=self.bind_call(n,params,defaults,sc=sc)
                    return E(self.eval_nodes(nodes,sc,"String",["frame"],lambda v:[self.raw({"parse_qs":"url_query","quote":"url_quote","quote_plus":"url_quote_plus"}[mem],[v[i] for i in order])]))
                self.fail(n,"urllib parsing option outside reviewed subset",sc.module)
            if mod==WIRE_MODULE and mem in WIRE:
                arity,cmd=WIRE[mem]
                if len(n.args)!=arity or n.keywords:self.fail(n,'HTTP wire ABI arity',sc.module)
                self.http_runtime=True;self.ws_runtime=True;self.callback_calls.update((1,2))
                if mem in ('listen','linked_listen','linked_listen_policy','raw_listen_policy'):
                    if mem!='listen':self.http_linked_runtime=True
                    callback_indices=(2,3) if mem!='listen' else (2,)
                    exprs=[self.websocket_callback(a,sc,2) if i in callback_indices else self.expr(a,sc) for i,a in enumerate(n.args)]
                    return E(self.evals([self.call(x,'frame') for x in exprs],'String',['frame'],lambda v:[self.raw(cmd,v)]))
                if mem=='linked_serve':
                    self.http_linked_runtime=True
                    return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:self.check(self.raw('module',['frame']),'String',v,lambda context:[self.call('SOHttpLinked.accept_loop',v[0],context)])))
                if mem=='spawn':
                    self.http_linked_runtime=True
                    return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.call('SOHttpLinked.spawn',v[0])]))
                if mem=='serve':return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.call('SOWs.accept_loop',v[0])]))
                if cmd.endswith('_poll'):return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.call('SOWs.poll',text(cmd),' ++ "," ++ '.join(v))]))
                return primitive(cmd,n.args)
            if (mod,mem)==('websockets.sync.server','serve'):return self.websocket_ctor(n,sc)
            if (mod,mem)==('websockets.sync.client','connect'):
                params=['uri','open_timeout','max_size','max_queue','compression']
                nodes,order=self.bind_call(n,params,{'open_timeout':10,'max_size':1048576,'max_queue':16,'compression':'deflate'},kwonly=params[1:],sc=sc)
                compression=nodes[order[4]]
                if not isinstance(compression,ast.Constant) or compression.value is not None:self.fail(n,'native WebSocket client requires compression=None',sc.module)
                self.ws_runtime=True;self.callback_calls.update((1,2))
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:self.check(self.raw('ws_open_start',[v[i] for i in order]),'String',[],lambda ticket:[self.call('SOWs.open_client',ticket)])))
            if (mod,mem)==('fdb','api_version') and len(n.args)==1 and not n.keywords:return primitive('fdb_api_version',n.args)
            if (mod,mem)==('fdb','open'):
                nodes,order=self.bind_call(n,['cluster_file'],{},sc=sc)
                return primitive('fdb_open',nodes)
            if (mod,mem) in (('fdb','tuple.pack'),('fdb','tuple.range'),('fdb.tuple','pack'),('fdb.tuple','range')) and len(n.args)==1 and not n.keywords:
                return primitive('fdb_tuple_'+mem.split('.')[-1],n.args)

            if (mod,mem)==('datetime','datetime.now'):
                nodes,order=self.bind_call(n,['tz'],{},sc=sc)
                return primitive('datetime_now',nodes)
            if (mod,mem)==('datetime','datetime.fromisoformat') and len(n.args)==1 and not n.keywords:return primitive('datetime_parse',n.args)
            if (mod,mem)==('datetime','timedelta'):
                params=['days','seconds','microseconds','milliseconds','minutes','hours','weeks']
                nodes,order=self.bind_call(n,params,dict.fromkeys(params,0),sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('timedelta',[v[i] for i in order])]))
            if (mod,mem)==('dataclasses','is_dataclass') and len(n.args)==1 and not n.keywords:
                target=self.lookup_binding(n.args[0],sc)
                if target and target[0] in ('class','local_export') and target[2] in self.modules[target[1]].classes:return E([self.raw('true' if target[2] in self.modules[target[1]].frozen_records else 'false')])
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.raw('is_dataclass_reflected',['frame',*v])]))
            if (mod,mem)==('dataclasses','fields'):
                nodes,order=self.bind_call(n,['class_or_instance'],{},sc=sc)
                target=self.lookup_binding(nodes[0],sc)
                if target and target[0] in ('class','local_export') and target[2] in self.modules[target[1]].classes:
                    if sc.init:self.fail(n,'dataclass class reflection during initialization not linked',sc.module)
                    owner=self.modules[target[1]];cls=target[2]
                    if cls not in owner.frozen_records:self.fail(n,'fields requires a linked dataclass',sc.module)
                    # Use the actual schema, not constructor parameters (InitVar
                    # must be excluded). Runtime shares descriptor identities
                    # between statically known class and instance queries.
                    return E(self.eval_nodes([const(k) for k in owner.frozen_records[cls][0]],sc,'String',['frame'],lambda v:[self.raw('record_fields_schema:'+owner.name+'.'+cls,['frame',*v])]))
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('record_fields_instance',['frame',v[0]])]))
            if (mod,mem)==('dataclasses','asdict') and len(n.args)==1 and not n.keywords:return primitive('record_asdict',n.args)
            if (mod,mem)==('dataclasses','replace'):
                if len(n.args)!=1 or isinstance(n.args[0],ast.Starred):self.fail(n,'replace requires explicit record and keyword fields',sc.module)
                if self.dynamic_record_constructors():return self.dynamic_replace_record(n,sc)
                if any(m.record_initvars for m in self.modules.values()):self.fail(n,'replace with InitVar records needs constructor argument linkage',sc.module)
                if any(m.record_errors for m in self.modules.values()):self.fail(n,'replace with exception records needs constructor argument linkage',sc.module)
                if any(k.arg is None for k in n.keywords):
                    return E(self.pack_call(n,sc,['frame'],None,lambda pos,kw,caps:self.record_replace_result(n,sc,self.raw('record_replace_map',[pos,kw]))))
                if len({k.arg for k in n.keywords})!=len(n.keywords):self.fail(n,'duplicate replace fields',sc.module)
                return self.replace_record(n,sc,[n.args[0],*[v for k in n.keywords for v in (const(k.arg),k.value)]])
            if (mod,mem)==('eth_account','Account.from_key') and len(n.args)==1 and not n.keywords:return primitive('eth_account_from_key',n.args)
            if (mod,mem)==('eth_account','Account.sign_transaction') and len(n.args)==2 and not n.keywords:return primitive('eth_account_sign_legacy',n.args)
            if (mod,mem)==('eth_utils','keccak'):
                if len(n.args)==1 and not n.keywords:return primitive('eth_keccak_bytes',n.args)
                if not n.args and len(n.keywords)==1 and n.keywords[0].arg=='text':return primitive('eth_keccak_text',[n.keywords[0].value])
                self.fail(n,'keccak requires bytes or explicit text',sc.module)
            if (mod,mem)==('eth_utils','to_checksum_address') and len(n.args)==1 and not n.keywords:return primitive('eth_checksum',n.args)
            if (mod,mem)==('tempfile','gettempdir') and not n.args and not n.keywords:
                return primitive('tempfile_gettempdir',[])
            if (mod,mem)==('fcntl','flock') and len(n.args)==2 and not n.keywords:
                mode=binding(n.args[1])
                if mode==('foreign','fcntl','LOCK_EX'):
                    self.wait_runtime=True
                    return E(self.eval_nodes(n.args[:1],sc,'String',['frame'],lambda v:[self.call('SOAsync.poll',text('file_flock_ex_poll'),v[0])]))
                if mode==('foreign','fcntl','LOCK_UN'):
                    return primitive('file_flock_unlock',n.args[:1])
                self.fail(n,'flock requires explicit LOCK_EX or LOCK_UN',sc.module)
            if (mod,mem)==('tempfile','mkstemp'):
                # Explicit directory; no guessed global temporary-directory policy.
                nodes,order=self.bind_call(n,['suffix','prefix','dir'],{'suffix':'','prefix':'tmp'},sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('os_mkstemp',[v[order[i]] for i in (2,1,0)])]))
            if (mod,mem)==('tempfile','NamedTemporaryFile'):
                parent=self.parents.get(n)
                if not isinstance(parent,ast.withitem) or parent.context_expr is not n:self.fail(n,'temporary file requires an explicit context manager',sc.module)
                if len(n.args)==1 and isinstance(n.args[0],ast.Constant) and n.args[0].value=='w' and {k.arg for k in n.keywords}=={'dir','prefix','delete','suffix','encoding'} and len(n.keywords)==5:
                    # First argument is a literal; moving it to the equivalent
                    # keyword position cannot change observable evaluation order.
                    n=copy.copy(n);n.keywords=[ast.keyword(arg='mode',value=n.args[0]),*n.keywords];n.args=[]
                if not n.args and {k.arg for k in n.keywords}=={'dir','prefix','delete','suffix','mode','encoding'} and len(n.keywords)==6:
                    opts={k.arg:k.value for k in n.keywords}
                    if not all(isinstance(opts[k],ast.Constant) and opts[k].value==v for k,v in [('delete',False),('mode','w')]) or not isinstance(opts['encoding'],ast.Constant) or opts['encoding'].value not in ('utf-8','ascii'):self.fail(n,'temporary text mode requires w, utf-8 or ascii, delete=False',sc.module)
                    params=['dir','prefix','suffix','mode','encoding','delete'];nodes,order=self.bind_call(n,params,{},kwonly=params,sc=sc)
                    return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('tempfile_ascii' if opts['encoding'].value=='ascii' else 'tempfile_text',[v[order[i]] for i in range(3)])]))
                if n.args or len(n.keywords)!=3 or {k.arg for k in n.keywords}!={'dir','prefix','delete'} or not any(k.arg=='delete' and isinstance(k.value,ast.Constant) and k.value.value is False for k in n.keywords):self.fail(n,'only NamedTemporaryFile(dir=...,prefix=...,delete=False) is reviewed',sc.module)
                nodes,order=self.bind_call(n,['dir','prefix','delete'],{},kwonly=['dir','prefix','delete'],sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('tempfile',[v[order[0]],v[order[1]]])]))
            if (mod,mem)==('subprocess','Popen'):
                nodes,order=self.bind_call(n,['args','stdout','stderr'],{'stdout':None,'stderr':None},kwonly=['stdout','stderr'],sc=sc)
                return primitive('popen_new',[nodes[i] for i in order])
            if (mod,mem)==('subprocess','run'):
                params=['args','capture_output','stdout','stderr','stdin','text','encoding','errors','check','timeout','cwd','shell']
                defaults={'capture_output':False,'stdout':None,'stderr':None,'stdin':None,'text':False,'encoding':None,'errors':None,'check':False,'timeout':None,'cwd':None,'shell':False}
                nodes,order=self.bind_call(n,params,defaults,kwonly=params[1:],sc=sc)
                self.wait_runtime=True
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:self.check(self.raw('process_run_start',[v[i] for i in order]),'String',[],lambda ticket:[self.call('SOAsync.poll',text('process_run_poll'),ticket)])))
            if mod=='os' and mem=='mkdir' and len(n.args)==1 and not n.keywords:return primitive('os_mkdir_one',n.args)
            if mod=='os' and mem=='link' and len(n.args)==2 and not n.keywords:return primitive('os_link',n.args)
            if mod=='os' and mem=='open':
                nodes,order=self.bind_call(n,['path','flags','mode'],{'mode':0o777},sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('os_open',[v[i] for i in order])]))
            if mod=='os' and mem=='fdopen':
                parent=self.parents.get(n)
                if not isinstance(parent,ast.withitem) or parent.context_expr is not n:self.fail(n,'fdopen requires an explicit context manager',sc.module)
                nodes,order=self.bind_call(n,['fd','mode','encoding'],{'mode':'r','encoding':None},kwonly=['encoding'],sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('os_fdopen',[v[i] for i in order])]))
            if mod=='os' and mem in ('close','fchmod','stat','lstat','unlink','path.exists','path.lexists','path.getsize') and len(n.args)==(2 if mem=='fchmod' else 1) and not n.keywords:
                return primitive('os_'+mem.rsplit('.',1)[-1],n.args)
            if mod=='stat' and mem in ('S_ISDIR','S_ISREG','S_ISLNK','S_IMODE') and len(n.args)==1 and not n.keywords:return primitive('stat_'+mem,n.args)
            if (mod,mem)==('psutil','pid_exists') and len(n.args)==1 and not n.keywords:return primitive('os_pid_exists',n.args)
            if (mod,mem)==('psutil','Process'):
                nodes,order=self.bind_call(n,['pid'],{},sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('os_process_identity',[v[order[0]]])]))
            if mod=='os' and mem in ('getpid','geteuid') and not n.args and not n.keywords:return primitive('os_'+mem,[])
            if (mod,mem)==('os','chmod') and len(n.args)==2 and not n.keywords:return primitive('os_chmod',n.args)
            if mod in ('secrets','hmac') and mem=='compare_digest' and len(n.args)==2 and not n.keywords and not self.expanded_call(n):return primitive('secret_compare_digest',n.args)
            if (mod,mem)==('os','urandom') and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('os_urandom',n.args)
            if (mod,mem)==('secrets','randbelow') and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('secret_randbelow',n.args)
            if (mod,mem)==('secrets','choice') and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('secret_choice',n.args)
            if (mod,mem)==('types','MappingProxyType') and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('mappingproxy_new',n.args)
            if (mod,mem)==('copy','deepcopy') and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('deepcopy_builtin',n.args)
            if (mod,mem)==('secrets','token_hex') and len(n.args)==1 and not n.keywords:return primitive('secret_token_hex',n.args)
            if (mod,mem)==('os','replace') and len(n.args)==2 and not n.keywords:return primitive('os_replace',n.args)
            if (mod,mem)==('os','fsync') and len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Call) and isinstance(n.args[0].func,ast.Attribute) and n.args[0].func.attr=='fileno' and not n.args[0].args and not n.args[0].keywords:
                if any('fileno' in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'source fileno method needs descriptor dispatch',sc.module)
                return primitive('file_fsync',[n.args[0].func.value])
            if (mod,mem)==('os','fsync') and len(n.args)==1 and not n.keywords:return primitive('os_fsync',n.args)
            if (mod,mem)==('re','compile') and len(n.args)==1 and not n.keywords:
                # Dynamic construction still uses the same runtime grammar
                # validator. Unsupported literal patterns remain compile errors.
                if not isinstance(n.args[0],ast.Constant) or reviewed_regex(n.args[0].value) or reviewed_capture_regex(n.args[0].value):
                    return primitive('regex_compile',n.args)
            if (mod,mem)==('re','findall') and len(n.args)==2 and not n.keywords and isinstance(n.args[0],ast.Constant) and type(n.args[0].value) is str:
                import re
                if len(n.args[0].value)>80 or not re.fullmatch(r'[A-Za-z0-9_]+\+?',n.args[0].value):self.fail(n,'regex findall outside nonempty ASCII literal-run subset',sc.module)
                return primitive('findall',n.args)
            if (mod,mem)==('argparse','ArgumentParser'):
                nodes,order=self.bind_call(n,['description','add_help','allow_abbrev'],{'description':None,'add_help':True,'allow_abbrev':True},kwonly=['description','add_help','allow_abbrev'],sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('argparser',[v[i] for i in order])]))
            if (mod,mem)==('queue','Queue'):
                nodes,order=self.bind_call(n,['maxsize'],{'maxsize':0},sc=sc)
                return primitive('queue',nodes)
            if (mod,mem)==('shutil','rmtree'):
                nodes,order=self.bind_call(n,['path','ignore_errors'],{'ignore_errors':False},sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('shutil_rmtree',[v[i] for i in order])]))
            if (mod,mem)==('collections','defaultdict'):
                if n.keywords or len(n.args)>1 or self.expanded_call(n):self.fail(n,'defaultdict requires a reviewed zero-argument builtin factory',sc.module)
                if not n.args or isinstance(n.args[0],ast.Constant) and n.args[0].value is None:return primitive('defaultdict_new',[const('none')])
                factory=self.lookup_binding(n.args[0],sc)
                if factory and factory[0]=='builtin' and factory[1] in ('int','list','dict','set','str','tuple','bool','float'):
                    return primitive('defaultdict_new',[const(factory[1])])
                self.fail(n,'defaultdict factory needs linked missing-key callback dispatch',sc.module)
            if (mod,mem)==('collections','Counter'):
                if n.keywords or len(n.args)>1:self.fail(n,'Counter takes at most one iterable',sc.module)
                return primitive('counter_new',n.args or [const(None)])
            if (mod,mem)==('collections','deque'):
                nodes,order=self.bind_call(n,['maxlen'],{},kwonly=['maxlen'],sc=sc)
                return primitive('deque',nodes)
            if (mod,mem)==('os','getenv') and len(n.args) in (1,2) and not n.keywords:
                return primitive('scalar:1',n.args if len(n.args)==2 else [*n.args,const(None)])
            if mod=='pathlib' and mem in ('Path.cwd','Path.home') and not n.args and not n.keywords:return primitive('path_'+mem.split('.')[-1],[])
            if (mod,mem)==('random','Random') and len(n.args)<=1 and not n.keywords:return primitive('random_seed',n.args or [const(None)])
            if (mod,mem)==('random','SystemRandom') and not n.args and not n.keywords:return primitive('random_system',[])
            if (mod,mem)==('platform','machine') and not n.args and not n.keywords:return primitive('platform_machine',[])
            if mod=='pathlib' and mem in ('Path','PurePosixPath') and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('path' if mem=='Path' else 'pure_posix_path',n.args)
            if (mod,mem)==('time','time') and not n.args and not n.keywords:return primitive('wall_seconds',[])
            if (mod,mem)==('os','path.normcase') and len(n.args)==1 and not n.keywords:return primitive('posix_normcase',n.args)
            if (mod,mem)==('os','path.normpath') and len(n.args)==1 and not n.keywords:return primitive('posix_normpath',n.args)
            if mod=='time' and mem in ('monotonic','perf_counter') and not n.args and not n.keywords:return primitive('monotonic_seconds',[])
            if (mod,mem)==('weakref','WeakValueDictionary') and not n.args and not n.keywords:return primitive('weakvalue_new',[])
            if (mod,mem)==('weakref','ref') and len(n.args)==1 and not n.keywords and not self.expanded_call(n):return primitive('weakref_new',n.args)
            if (mod,mem)==('contextvars','ContextVar') and len(n.args)==1 and (not n.keywords or len(n.keywords)==1 and n.keywords[0].arg=='default'):
                return primitive('ctxvar_new',[*n.args,*(k.value for k in n.keywords)])
            if (mod,mem)==('contextvars','Context') and not n.args and not n.keywords:return primitive('context_new',[])
            if (mod,mem)==('contextvars','copy_context') and not n.args and not n.keywords:return E([self.raw('context_copy',['frame'])])
            if (mod,mem)==('signal','signal'):
                # Service lifecycle subset; previous handler must be discarded.
                if len(n.args)!=2 or n.keywords or self.expanded_call(n) or not isinstance(self.parents.get(n),ast.Expr):
                    self.fail(n,'signal registration requires two positional arguments and discarded previous handler',sc.module)
                if self.lookup_binding(n.args[0],sc) not in (('foreign','signal','SIGINT'),('foreign','signal','SIGTERM')):
                    self.fail(n,'signal registration supports SIGINT and SIGTERM only',sc.module)
                if not isinstance(n.args[1],ast.Name) or not sc.local(n.args[1].id):
                    self.fail(n,'signal registration requires a lexical callback',sc.module)
                self.signal_runtime=True;self.callback_calls.add(2)
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda v:[self.raw('signal_register',['frame',*v])]))
            if mod=='threading' and mem in ('get_ident','current_thread','main_thread') and not n.args and not n.keywords:return E([self.raw({'get_ident':'task_identity','current_thread':'thread_current','main_thread':'thread_main'}[mem],['frame'])])
            if (mod,mem)==('threading','local') and not n.args and not n.keywords:return primitive('task_local',[])
            if (mod,mem)==('threading','BoundedSemaphore'):
                nodes,order=self.bind_call(n,['value'],{'value':1},sc=sc)
                return primitive('bounded_semaphore',nodes)
            if (mod,mem)==('threading','Lock') and not n.args and not n.keywords:return primitive('lock',[])
            if (mod,mem)==('threading','Event') and not n.args and not n.keywords:return primitive('event',[])
            if (mod,mem)==('threading','Condition'):
                nodes,order=self.bind_call(n,['lock'],{'lock':None},sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('condition',[v[order[0]]])]))
            if (mod,mem)==('threading','RLock') and not n.args and not n.keywords:return primitive('rlock',[])
            if (mod,mem)==('threading','Thread'):return self.thread_ctor(n,sc)
            if (mod,mem)==('threading','Timer'):
                if len(n.args)!=2 or any(k.arg!='args' for k in n.keywords) or len(n.keywords)>1:self.fail(n,'Timer requires explicit interval, source target and optional args tuple',sc.module)
                thread=ast.Call(func=n.func,args=[],keywords=[ast.keyword(arg='target',value=n.args[1]),*n.keywords,ast.keyword(arg='daemon',value=const(True))])
                make=self.thread_ctor(thread,sc)
                return E(self.evals([self.call(self.expr(n.args[0],sc),'frame'),self.call(make,'frame')],'String',['frame'],lambda vs:[self.raw('timer_configure',[vs[1],vs[0]])]))
            if (mod,mem)==('time','sleep') and len(n.args)==1 and not n.keywords:
                self.wait_runtime=True
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda vs:self.check(self.raw('duration_deadline',vs),'String',[],lambda deadline:[self.call('SOAsync.poll',text('sleep_poll'),deadline)])))
            if (mod,mem)==('unicodedata','normalize'):
                if len(n.args)!=2 or n.keywords or self.expanded_call(n) or not isinstance(n.args[0],ast.Constant) or n.args[0].value!='NFC':self.fail(n,'Unicode normalization supports explicit NFC only',sc.module)
                return primitive('unicode_nfc',[n.args[1]])
            if (mod,mem)==('yaml','safe_load') and len(n.args)==1 and not n.keywords:return primitive('yaml_safe_load',n.args)
            if (mod,mem)==('json','loads') and len(n.args)==1 and not n.keywords:return primitive('jsonloads',n.args)
            if mod=='json' and mem in ('dumps','dump'):
                is_dump=mem=='dump'
                if self.expanded_call(n) or len(n.args)!=(2 if is_dump else 1) or any(k.arg not in ('indent','sort_keys','separators','ensure_ascii','allow_nan','default') for k in n.keywords):self.fail(n,'JSON options not lowered',sc.module)
                indent=const(0);sort=const(False);compact=const(False);nodes=list(n.args);positions={'data':0};ascii_=True;default_str=False
                for k in n.keywords:
                    if k.arg in ('ensure_ascii','allow_nan'):
                        if not isinstance(k.value,ast.Constant) or type(k.value.value) is not bool or k.arg=='allow_nan' and k.value.value:self.fail(k,'JSON options outside ASCII finite value domain',sc.module)
                        if k.arg=='ensure_ascii':ascii_=k.value.value
                        continue
                    if k.arg=='default':
                        if binding(k.value)!=('builtin','str'):self.fail(k,'only static default=str JSON adapter reviewed',sc.module)
                        default_str=True;continue
                    if k.arg=='separators':
                        if not isinstance(k.value,ast.Tuple) or len(k.value.elts)!=2 or not all(isinstance(x,ast.Constant) for x in k.value.elts) or [x.value for x in k.value.elts]!=[',',':']:self.fail(k,'only compact separators reviewed',sc.module)
                        value=const(True)
                    else:
                        if k.arg=='indent' and not (isinstance(k.value,ast.Constant) and type(k.value.value) is int and 1<=k.value.value<=8):self.fail(k,'explicit JSON indent requires positive bounded literal',sc.module)
                        value=k.value
                    positions[k.arg]=len(nodes);nodes.append(value)
                for key,value in [('indent',indent),('sort_keys',sort),('separators',compact)]:
                    if key not in positions:positions[key]=len(nodes);nodes.append(value)
                cmd='jsondumps' if ascii_ and not default_str else 'jsondumps_opts:'+('a' if ascii_ else 'u')+('s' if default_str else 'n')
                def serialize(v):
                    args=[v[positions[k]] for k in ('data','indent','sort_keys','separators')]
                    if not is_dump:return [self.raw(cmd,args)]
                    return [self.raw('jsondump_file:'+('a' if ascii_ else 'u')+('s' if default_str else 'n'),[v[1],*args])]
                return E(self.eval_nodes(nodes,sc,'String',['frame'],serialize))
            if (mod,mem)==('re','split') and len(n.args)==2 and not n.keywords and isinstance(n.args[0],ast.Constant) and n.args[0].value==r'[,;\s]+':return primitive('regex_split_comma_semicolon_space',[n.args[1]])
            if (mod,mem)==('re','fullmatch') and len(n.args)==2 and not n.keywords and isinstance(n.args[0],ast.Constant):
                if n.args[0].value==r'[Oo](\d+)':return primitive('regex_decimal_capture',[const('Oo'),n.args[1]])
                if n.args[0].value==r'[\*\x95\u2022Xx]{4,}':return primitive('regex_class_run',[const('*\x95\u2022Xx'),const(4),n.args[1]])
                if reviewed_fullmatch_regex(n.args[0].value):return primitive('regex_fullmatch',n.args)
                arms=reviewed_optional_fullmatch(n.args[0].value)
                if arms:return primitive('regex_optional_fullmatch',[ast.List(elts=[const(a) for a in arms],ctx=ast.Load()),n.args[1]])
            self.fail(n,'foreign call not lowered: '+mod+'.'+str(mem),sc.module)
        if not ref and (isinstance(n.func,ast.Name) and sc.local(n.func.id) or isinstance(n.func,(ast.Lambda,ast.Subscript,ast.IfExp,ast.Call))):return self.callback_call(n,sc,n.func)
        if isinstance(n.func,ast.Attribute) and not ref:
            name=n.func.attr
            if name=='wrap_socket' and self.has_foreign_domain('ssl') and not self.method_rows(name):
                nodes,order=self.bind_call(n,['sock','server_side','do_handshake_on_connect','suppress_ragged_eofs','server_hostname','session'],{'server_side':False,'do_handshake_on_connect':True,'suppress_ragged_eofs':True,'server_hostname':None,'session':None},sc=sc)
                server_side=nodes[order[1]]
                if isinstance(server_side,ast.Constant) and server_side.value is True:
                    for index,expected in ((2,False),(4,None),(5,None)):
                        node=nodes[order[index]]
                        if not isinstance(node,ast.Constant) or node.value is not expected:self.fail(n,'server TLS requires explicit delayed handshake and no hostname/session',sc.module)
                    if isinstance(self.parents.get(n),ast.withitem):self.fail(n,'server TLS context manager not linked',sc.module)
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('tls_server_wrap',[v[0],v[order[0]+1],v[order[3]+1]])]))
                for index,expected in ((1,False),(2,True),(5,None)):
                    node=nodes[order[index]]
                    if not isinstance(node,ast.Constant) or node.value is not expected:self.fail(n,'only immediate client TLS handshake is admitted',sc.module)
                self.wait_runtime=True
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:self.check(self.raw('tls_wrap_socket',[v[0],v[order[0]+1],v[order[4]+1],v[order[3]+1]]),'String',[],lambda sock:[self.call('SOAsync.poll',text('tls_wrap_poll'),sock)])))
            if name=='do_handshake' and self.has_foreign_domain('ssl') and not self.method_rows(name) and not n.args and not n.keywords:
                self.wait_runtime=True
                return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:[self.call('SOAsync.poll',text('tls_server_handshake_poll'),v[0])]))
            if (name in ('request','getresponse','getheader','getheaders','connect','getpeercert','begin') and self.has_foreign_domain('http.client')) or name=='getpeercert' and self.has_foreign_domain('ssl'):
                return self.http_client_method(n,sc,name)
            if self.has_contextvar_domain() and not n.keywords and not self.expanded_call(n):
                if name=='get' and len(n.args)<=1 or name in ('set','reset') and len(n.args)==1:
                    return self.contextvar_method(n,sc,name)
                if name=='run' and n.args:
                    target=self.lookup_binding(n.args[0],sc)
                    if target and target[0]=='local_export' and target[2] in self.modules[target[1]].functions:return self.context_run(n,sc,target)
            if self.has_foreign_domain('ssl') and name=='load_cert_chain' and not self.method_rows(name):
                nodes,order=self.bind_call(n,['certfile','keyfile'],{},sc=sc)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('tls_load_chain',[v[0],*[v[i+1] for i in order]])]))
            if name in ('acquire','release') and self.has_foreign_domain('threading') and not self.expanded_call(n):
                # Use the same logical-task ownership as with lock, including
                # RLock recursion. Preserve source methods named release.
                blocking=True
                simple=not n.args and not n.keywords
                if name=='acquire':
                    option=n.args[0] if len(n.args)==1 and not n.keywords else n.keywords[0].value if not n.args and len(n.keywords)==1 and n.keywords[0].arg=='blocking' else None
                    if isinstance(option,ast.Constant) and type(option.value) is bool:simple=True;blocking=option.value
                if simple:
                    def native_lock(v):
                        if name=='release':return [self.raw('task_lock_release',[v[0],'frame'])]
                        if not blocking:return [self.raw('task_lock_try',[v[0],'frame'])]
                        self.wait_runtime=True
                        return self.check(self.call('SOAsync.poll',text('lock_poll'),v[0]+' ++ "," ++ frame'),'String',[],lambda _:[self.raw('true')])
                    rows=self.method_rows(name)
                    if rows:return self.linked_method_call(n,sc,name,rows,native_fallback=native_lock)
                    return E(self.eval_nodes([n.func.value,*n.args,*(k.value for k in n.keywords)],sc,'String',['frame'],native_lock))
            if self.has_foreign_domain('psutil') and name in ('create_time','is_running','cmdline','status','ppid') and not n.args and not n.keywords:
                rows=self.method_rows(name)
                if rows:return self.linked_method_call(n,sc,name,rows,native_fallback=lambda v:[self.raw('os_process_'+name,[v[0]])])
                return primitive('os_process_'+name,[n.func.value])
            if self.has_foreign_domain('sqlite3') and name in service_sqlite.METHODS:return service_sqlite.method(self,n,sc,name)
            if name=='mkdir' and (any(k.arg=='mode' for k in n.keywords) or n.args) and not self.method_rows(name):
                nodes,order=self.bind_call(n,['mode','parents','exist_ok'],{'mode':0o777,'parents':False,'exist_ok':False},sc=sc)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('os_mkdir_mode',[v[0],*[v[order[i]+1] for i in (1,2,0)]])]))
            if name in ('is_symlink','is_dir','stat','lstat','fileno') and not n.args and not n.keywords and not self.method_rows(name):
                return primitive('file_fileno' if name=='fileno' else 'os_'+name,[n.func.value])
            if name=='chmod' and len(n.args)==1 and not n.keywords and not self.method_rows(name):return primitive('os_chmod',[n.func.value,*n.args])
            if name=='absolute' and not n.args and not n.keywords and not self.method_rows(name) and self.has_foreign_domain('pathlib'):return primitive('path_absolute',[n.func.value])
            if name in ('resolve','expanduser') and not self.method_rows(name):
                if name=='expanduser' and not n.args and not n.keywords:return primitive('path_expanduser',[n.func.value])
                if name=='resolve':
                    nodes,order=self.bind_call(n,['strict'],{'strict':False},sc=sc)
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('path_resolve',[v[0],v[order[0]+1]])]))
            if name=='sort' and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return self.sort_call(n,sc,inplace=True)
            if self.stateful_decimal and name in ('quantize','normalize','to_integral_value','is_finite') and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                if name=='to_integral_value':
                    nodes,order=self.bind_call(n,['rounding'],{'rounding':'ROUND_HALF_EVEN'},sc=sc)
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.call('SODec.integral',v[0],v[order[0]+1])]))
                if n.keywords or len(n.args)!=(1 if name=='quantize' else 0):self.fail(n,'unsupported Decimal method arguments',sc.module)
                return E(self.eval_nodes([n.func.value,*n.args],sc,'String',['frame'],lambda v:[self.call('SODec.'+('finite' if name=='is_finite' else name),*v)]))
            if isinstance(n.func.value,ast.Name) and n.func.value.id=='self' and name in sc.module.callback_fields.get(getattr(sc,'cls',None),set()):return self.callback_call(n,sc,n.func)
            stream=self.lookup_binding(n.func.value,sc)
            if stream in (('foreign','sys','stdout'),('foreign','sys','stderr')):
                if name=='write' and len(n.args)==1 and not n.keywords:return primitive('write:'+stream[2],n.args)
                if name=='flush' and not n.args and not n.keywords:return primitive('flush:'+stream[2],[])
                self.fail(n,'unsupported stream operation',sc.module)
            if name=='sub' and len(n.args)==2 and not n.keywords and not self.expanded_call(n) and not self.method_rows(name) and self.has_foreign_domain('re') and isinstance(n.args[0],ast.Constant) and type(n.args[0].value) is str and '\\' not in n.args[0].value:
                return primitive('regex_sub_compiled',[n.func.value,*n.args])
            if name in ('fullmatch','match') and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                return primitive('regex_'+name+'_compiled',[n.func.value,*n.args])
            if name=='partition' and len(n.args)==1 and not n.keywords and not self.expanded_call(n) and not self.method_rows(name):return primitive('str_partition',[n.func.value,*n.args])
            if name in ('rjust','ljust') and 1<=len(n.args)<=2 and not n.keywords and not self.method_rows(name):
                return primitive('str_'+name,[n.func.value,*n.args,*([const(' ')] if len(n.args)==1 else [])])
            if name=='copy' and not n.args and not n.keywords:
                rows=self.method_rows(name)
                if rows:return self.linked_method_call(n,sc,name,rows,native_fallback=lambda v:[self.raw('container_copy',v)])
                return primitive('container_copy',[n.func.value])
            if name=='intersection' and len(n.args)==1 and not n.keywords and not self.method_rows(name):return primitive('set_intersection',[n.func.value,*n.args])
            if name=='insert' and len(n.args)==2 and not n.keywords and not self.expanded_call(n) and not self.method_rows(name):return primitive('list_insert',[n.func.value,*n.args])
            if name=='relative_to' and len(n.args)==1 and not n.keywords and not self.expanded_call(n) and not self.method_rows(name) and self.has_foreign_domain('pathlib'):return primitive('path_relative_to',[n.func.value,*n.args])
            if name=='as_posix' and not n.args and not n.keywords and not self.method_rows(name):return primitive('path_as_posix',[n.func.value])
            if name=='extend' and len(n.args)==1 and not n.keywords and not self.method_rows(name):return primitive('list_extend',[n.func.value,*n.args])
            if name in ('isascii','isspace') and not n.args and not n.keywords and not self.method_rows(name):return primitive(name,[n.func.value])
            if name in ('removeprefix','removesuffix') and len(n.args)==1 and not n.keywords and not self.method_rows(name):return primitive(name,[n.func.value,*n.args])
            if name=='with_suffix' and len(n.args)==1 and not n.keywords and not self.method_rows(name) and self.has_foreign_domain('pathlib'):return primitive('path_with_suffix',[n.func.value,*n.args])
            if name in ('rmdir','iterdir') and not n.args and not n.keywords and not self.method_rows(name) and self.has_foreign_domain('pathlib'):return primitive('path_'+name,[n.func.value])
            if name=='rglob' and len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Constant) and n.args[0].value=='*' and not self.method_rows(name):return primitive('path_rglob_all',[n.func.value])
            if name=='glob' and len(n.args)==1 and not n.keywords and not self.method_rows(name):return primitive('path_glob_scoped',[n.func.value,*n.args])
            if name=='groups' and not n.args and not n.keywords and not self.method_rows(name) and self.has_foreign_domain('re'):
                return primitive('regex_groups',[n.func.value])
            if name=='groupdict' and not n.args and not n.keywords and not self.method_rows(name) and self.has_foreign_domain('re'):
                return primitive('regex_groupdict',[n.func.value])
            if name=='group' and not self.method_rows(name) and len(n.args)<=1 and not n.keywords:return primitive('regex_group',[n.func.value,*n.args,*([const(0)] if not n.args else [])])
            _upd_compat=name=='update' and len(n.args)==1 and not n.keywords and isinstance(n.args[0],(ast.Dict,ast.DictComp)) and not any(len([a for a in f.args.args[1:]])-len(f.args.defaults)<=1<=len(f.args.args)-1 and not f.args.kwonlyargs for m in self.modules.values() for methods in m.classes.values() for f in [methods.get('update')] if f)
            if _upd_compat:return primitive('dict_update',[n.func.value,*n.args])
            if name in ('splitlines','setdefault','update','hex') and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                if name=='splitlines':
                    nodes,order=self.bind_call(n,['keepends'],{'keepends':False},sc=sc)
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('splitlines',[v[0],v[order[0]+1]])]))
                if name=='setdefault' and 1<=len(n.args)<=2 and not n.keywords:return primitive('dict_setdefault',[n.func.value,*n.args,*([const(None)] if len(n.args)==1 else [])])
                if name=='update' and len(n.args)==1 and not n.keywords:
                    if isinstance(n.args[0],ast.GeneratorExp):
                        recv='__so_'+self.fresh('update_receiver'); pair='__so_'+self.fresh('update_pair')
                        sc.locals.update((recv,pair))
                        # Generator creation follows receiver evaluation; each
                        # pair is applied before requesting the next element.
                        work=[ast.Assign(targets=[mkname(recv,True)],value=n.func.value),ast.Expr(value=ast.Call(func=ast.Attribute(value=mkname(recv),attr='update',ctx=ast.Load()),args=[ast.List(elts=[],ctx=ast.Load())],keywords=[])),ast.For(target=mkname(pair,True),iter=n.args[0],body=[ast.Expr(value=ast.Call(func=ast.Attribute(value=mkname(recv),attr='update',ctx=ast.Load()),args=[ast.List(elts=[mkname(pair)],ctx=ast.Load())],keywords=[]))],orelse=[]),ast.Return(value=const(None))]
                        block=self.block(work,sc)
                        return E(self.do('String',[(flow:=self.fresh('flow'),'ServiceFlow',self.call(block,'frame'))],['Service.finish('+flow+')']))
                    return primitive('dict_update',[n.func.value,*n.args])
                if name=='update' and not n.args and n.keywords and not self.expanded_call(n):
                    return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda recv:self.pack_call(n,sc,['frame',*recv],None,lambda pos,kw,caps:[self.raw('dict_update',[recv[0],kw])])))
                if name=='hex' and not n.args and not n.keywords:return primitive('bytes_hex',[n.func.value])
            if name=='replace' and len(n.args)==2 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('str_replace',[n.func.value,*n.args])
            if name=='replace' and not n.args and len(n.keywords)==1 and n.keywords[0].arg=='tzinfo':return primitive('datetime_replace_tz',[n.func.value,n.keywords[0].value])
            if name=='isoformat' and not n.args and len(n.keywords)==1 and n.keywords[0].arg=='timespec' and isinstance(n.keywords[0].value,ast.Constant) and n.keywords[0].value.value=='seconds' and not self.method_rows(name):return primitive('isoformat_seconds',[n.func.value])
            if name in ('isoformat','total_seconds') and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive(name,[n.func.value])
            if name=='astimezone' and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive(name,[n.func.value,*n.args])
            if name=='utcoffset' and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                if not n.args:return primitive(name,[n.func.value])
                if len(n.args)==1 and self.lookup_binding(n.func.value,sc)==('foreign','datetime','timezone.utc'):return primitive(name,[n.func.value,*n.args])
            if name in ('close','shutdown','recv','sendall','settimeout','gettimeout','getsockname') and self.has_tcp_domain():return self.transport_method(n,sc,name)
            if name=="get_all" and self.method_rows(name):
                def header_fallback(v):
                    explicit=[*n.args,*(k.value for k in n.keywords)]
                    try:nodes,order=self.bind_call(n,["name","failobj"],{"failobj":None},sc=sc)
                    except TranslationError:return self.check(self.rawtext('text','invalid get_all arguments'),'String',["frame",*v],lambda msg:[self.raw('error:TypeError',[msg])])
                    return self.eval_nodes(nodes[len(explicit):],sc,"String",["frame",*v],lambda extra:[self.raw("url_get_all",[v[0],*[(*v[1:],*extra)[i] for i in order]])])
                return self.linked_method_call(n,sc,name,self.method_rows(name),native_fallback=header_fallback)
            if (self.has_url_domain() or name=="get_all" or name=="close" and self.has_foreign_domain("sqlite3")) and name in ("read","close","getcode","geturl","get_all") and not (name=="close" and self.has_websocket_domain()):
                # Only overload admitted native response methods; source methods
                # retain dynamic class resolution, never use a URL handle as a file.
                rows=self.method_rows(name)
                if name=="get_all" and not rows:
                    nodes,order=self.bind_call(n,["name","failobj"],{"failobj":None},sc=sc)
                    return E(self.eval_nodes([n.func.value,*nodes],sc,"String",["frame"],lambda v:[self.raw("url_get_all",[v[0],*[v[i+1] for i in order]])]))
                if name in ("read","close","getcode","geturl"):
                    return self.url_response_call(n,sc,name,rows)
            if name in ('send','close','respond','getsockname','shutdown','serve_forever','recv','start') and self.has_websocket_domain():
                return self.transport_method(n,sc,name)
            # A stored SDK module (including a method-local import) is a
            # native identity token, not a callable Python module. Dynamic
            # module methods require that token at the effect boundary.
            fdb_domain=self.has_fdb_domain()
            if fdb_domain and name in ('api_version','open','pack','range') and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                # `open` and `range` may belong to other source types. Admit
                # only proven local module imports or the tuple namespace;
                # the runtime independently checks the receiver kind.
                receiver=n.func.value
                direct=isinstance(receiver,ast.Name) and receiver.id in sc.fdb_imports
                tuple_ns=isinstance(receiver,ast.Attribute) and receiver.attr=='tuple'
                if direct and name in ('api_version','open') or tuple_ns and name in ('pack','range'):
                    params={'api_version':['version'],'open':['cluster_file'],'pack':['value'],'range':['value']}[name]
                    nodes,order=self.bind_call(n,params,{},sc=sc)
                    return E(self.eval_nodes([receiver,*nodes],sc,'String',['frame'],lambda v:[self.raw('fdb_module_'+name,[v[0],*[v[i+1] for i in order]])]))
            # Timed wait is distinct from the argumentless FDB future wait.
            # Native wait tokens release the entire recursive lock and restore
            # its depth only after notification/timeout and reacquisition.
            if name in ('wait','notify_all') and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                if name=='notify_all' and not n.args and not n.keywords:
                    return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:[self.raw('condition_notify_all',[v[0],'frame'])]))
                if name=='wait' and (n.args or n.keywords or not fdb_domain):
                    nodes,order=self.bind_call(n,['timeout'],{'timeout':None},sc=sc);self.wait_runtime=True
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:self.check(self.raw('sync_wait_begin',[v[0],'frame',v[order[0]+1]]),'String',[],lambda ticket:[self.call('SOAsync.poll',text('sync_wait_poll'),ticket)])))
            # Direct FDB SDK calls in a statically imported FDB domain. The
            # lexical transactional decorator uses the separate callback driver.
            if name in ('create_transaction','commit','on_error','wait','get_range','set_timeout','set_retry_limit') and self.has_fdb_domain():
                if any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'FDB method collides with source descriptor; dynamic dispatch required',sc.module)
                specs={'create_transaction':('fdb_transaction',[],{}),'commit':('fdb_commit',[],{}),'on_error':('fdb_on_error',['error'],{}),'wait':('fdb_future_poll',[],{}),'get_range':('fdb_range',['begin','end','limit'],{'limit':0}),'set_timeout':('fdb_timeout',['value'],{}),'set_retry_limit':('fdb_retry_limit',['value'],{})}
                cmd,params,defaults=specs[name];nodes,order=self.bind_call(n,params,defaults,sc=sc)
                if name in ('wait','get_range'):
                    self.fdb_runtime=True
                    if name=='wait':return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:[self.call('SOFdb.wait',v[0])]))
                    parent=self.parents.get(n)
                    if not (isinstance(parent,ast.Call) and self.lookup_binding(parent.func,sc)==('builtin','list') or isinstance(parent,ast.For) and parent.iter is n):self.fail(n,'FDB range needs immediate bounded materialization',sc.module)
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:self.check(self.raw(cmd,[v[0],*[v[i+1] for i in order]]),'String',[],lambda future:[self.call('SOFdb.wait',future)])))
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw(cmd,[v[0],*[v[i+1] for i in order]])]))
            if name=='flush' and not n.args and not n.keywords:
                rows=self.method_rows(name)
                if rows:return self.linked_method_call(n,sc,name,rows)
            # Scoped file handles share the object store. Do not steal methods
            # from known source classes; descriptor dispatch remains authoritative.
            if name in ('read','write','flush','close') and len(n.args)==(1 if name=='write' else 0) and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                return primitive('file_'+name,[n.func.value,*n.args])
            # Calls on statically known self are direct, including recursion.
            cls=getattr(sc,'cls',None)
            if isinstance(n.func.value,ast.Name) and n.func.value.id=='self' and cls:
                owner=self.method_owner(sc.module,cls,name)
                if owner is not None:
                    family=self.class_family(sc.module,cls) if self.linked_inheritance() else [(sc.module,cls)]
                    if len(family)>1:return self.linked_method_call(n,sc,name,self.method_rows(name,family=family))
                    om,oc,fn=owner
                    return self.user_call(n,sc,om,oc+'.'+name,fn,receiver=n.func.value)
            if name in ('start','is_alive','is_set','set','clear') and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                if name=='start':
                    self.thread_runtime=True
                    return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:[self.call('SOThread.start',v[0])]))
                return primitive(name,[n.func.value])
            if name=='cancel' and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('timer_cancel',[n.func.value])
            if name=='join' and isinstance(n.func.value,ast.Constant) and type(n.func.value.value) in (str,bytes) and len(n.args)==1 and not n.keywords:
                # A literal binary separator is a sequence join, never a thread join.
                cmd='bytes_join' if type(n.func.value.value) is bytes else 'str_join'
                item=n.args[0]
                if self.generator_runtime:
                    return E(self.eval_nodes([n.func.value,item],sc,'String',['frame'],lambda v:self.check(self.raw('needs_iter_consume',[v[1]]),'String',v,lambda flag:self.truth(flag,'String',v,self.check(self.call('SOGenerator.materialize',v[1]),'String',[v[0]],lambda material:[self.raw(cmd,[v[0],material])]),[self.raw(cmd,v)]))))
                if isinstance(item,ast.GeneratorExp):
                    if len(item.generators)!=1 or item.generators[0].is_async or not isinstance(item.generators[0].target,ast.Name) or any(isinstance(x,(ast.GeneratorExp,ast.ListComp,ast.DictComp,ast.SetComp,ast.NamedExpr)) for x in ast.walk(item) if x is not item):self.fail(n,'join generator outside single lexical target domain',sc.module)
                    gen=self.comprehension(item,sc)
                    return E(self.evals([self.call(self.expr(n.func.value,sc),'frame'),self.call(gen,'frame')],'String',['frame'],lambda v:[self.raw(cmd,v)]))
                return primitive(cmd,[n.func.value,item])
            if name in ('isalnum','isdigit','isalpha','isdecimal') and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive(name,[n.func.value])
            if name=='strip' and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('strip_chars',[n.func.value,*n.args])
            if name=='join' and (n.args or n.keywords) and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                nodes,order=self.bind_call(n,['timeout'],{},sc=sc);self.wait_runtime=True
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda vs:self.check(self.raw('thread_join_check',['frame',vs[0]]),'String',vs,lambda _:self.check(self.raw('thread_join_deadline',[vs[1]]),'String',[vs[0]],lambda deadline:[self.call('SOAsync.poll',text('thread_join_until'),vs[0]+' ++ "," ++ '+deadline)]))))
            if name=='join' and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                self.join_runtime=True
                return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:self.check(self.raw('thread_join_check',['frame',v[0]]),'String',v,lambda _:[self.call('SOJoin.wait',v[0])])))
            adapter_names={'add_argument','parse_args','put_nowait','get_nowait','qsize','empty','full','task_done','appendleft','popleft','pop'}
            if name in adapter_names and any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'native adapter method conflicts with source class dispatch',sc.module)
            if name=='add_argument':
                # Fixed-arity positional arguments and strict long options
                # share the native scanner. Converters are linked, not callbacks.
                import re
                if len(n.args)!=1 or not isinstance(n.args[0],ast.Constant) or type(n.args[0].value) is not str or not re.fullmatch(r'(?:--)?[A-Za-z][A-Za-z0-9_-]*',n.args[0].value):self.fail(n,'only literal positional names or long argument flags',sc.module)
                positional=not n.args[0].value.startswith('--')
                if not isinstance(self.parents.get(n),ast.Expr):self.fail(n,'argument Action object cannot escape',sc.module)
                kws=[]
                action=next((k.value for k in n.keywords if k.arg=='action'),const('store'))
                if not isinstance(action,ast.Constant) or action.value not in ('store','store_true'):self.fail(n,'only store/store_true argument actions',sc.module)
                if positional and (action.value!='store' or any(k.arg=='required' for k in n.keywords)):self.fail(n,'positional argument requires one value without required keyword',sc.module)
                if action.value=='store_true' and any(k.arg in ('type','choices') for k in n.keywords):self.fail(n,'store_true does not accept a type converter or choices',sc.module)
                for k in n.keywords:
                    if k.arg=='type':
                        binding=self.lookup_binding(k.value,sc)
                        if binding in (('builtin','int'),('builtin','str'),('builtin','float')):converter=binding[1]
                        elif binding==('foreign','pathlib','Path'):converter='Path'
                        else:self.fail(k,'only linked int/str/float/Path argument converters',sc.module)
                        kws.append(ast.keyword(arg='type',value=const(converter)))
                    else:kws.append(k)
                call=ast.Call(func=n.func,args=n.args,keywords=kws)
                params=['flag','type','default','required','action','help','choices']
                nodes,order=self.bind_call(call,params,{'type':'str','default':False if action.value=='store_true' else None,'required':False,'action':'store','help':None,'choices':None},kwonly=params[1:],sc=sc)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('argadd',[v[0],*[v[i+1] for i in order]])]))
            if name=='error' and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                return primitive('argparse_error',[n.func.value,*n.args])
            if name=='parse_args':
                nodes,order=self.bind_call(n,['args'],{'args':None},sc=sc)
                return primitive('argparse',[n.func.value,*nodes])
            if name in ('put','join') or name=='get' and (not n.args and not n.keywords or any(k.arg in ('block','timeout') for k in n.keywords)):
                if any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                    kws={k.arg for k in n.keywords}
                    conflicts=[methods[name] for m in self.modules.values() for methods in m.classes.values() if name in methods]
                    # A timed get with explicit timeout cannot bind a source get without that keyword.
                    if name!='get' or not kws or None in kws or any(f.args.kwarg or kws <= {a.arg for a in [*f.args.args,*f.args.kwonlyargs]} for f in conflicts):self.fail(n,'queue adapter conflicts with source method',sc.module)
                params=['item','block','timeout'] if name=='put' else ['block','timeout'] if name=='get' else []
                nodes,order=self.bind_call(n,params,{'block':True,'timeout':None},sc=sc)
                if name!='join':
                    idx=order[params.index('timeout')];t=nodes[idx]
                    if isinstance(t,ast.Constant) and type(t.value) in (int,float):
                        from decimal import Decimal
                        ms=Decimal(str(t.value))*1000
                        if ms!=ms.to_integral_value() or not -86400000<=ms<=86400000:self.fail(t,'queue timeout needs exact bounded milliseconds',sc.module)
                        nodes[idx]=const(int(ms))
                    elif not isinstance(t,ast.Constant) or t.value is not None:self.fail(t,'dynamic queue timeout requires numeric duration adapter',sc.module)
                if name=='get' and isinstance(nodes[order[0]],ast.Constant) and nodes[order[0]].value is True and isinstance(nodes[order[1]],ast.Constant) and type(nodes[order[1]].value) is int and nodes[order[1]].value>=0:
                    self.queue_poll_runtime=True
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.call('SOQueue.wait',v[0],v[order[1]+1])]))
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('queue_'+name,[v[0],*[v[i+1] for i in order]])]))
            if name=='issubset' and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('set_issubset',[n.func.value,*n.args])
            if name=='choice' and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('random_choice',[n.func.value,*n.args])
            if name=='pop' and n.args and not n.keywords and len(n.args)<=2 and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('dict_pop',[n.func.value,*n.args])
            if name in ('put_nowait','get_nowait','qsize','empty','full','task_done','appendleft','popleft','pop'):
                params=['item'] if name in ('put_nowait','appendleft') else []
                nodes,order=self.bind_call(n,params,{},sc=sc)
                return primitive(name,[n.func.value,*nodes])
            if name in METHODS:
                if name in ('add','lower','upper','startswith','endswith') and any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'native method conflicts with source dispatch',sc.module)
                params,defaults=METHODS[name];nodes,order=self.bind_call(n,params,defaults,sc=sc)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('setadd' if name=='add' else 'list_index' if name=='index' else 'list_count' if name=='count' else 'popen_'+name if name in ('poll','kill','wait') else name,[v[0],*[v[i+1] for i in order]])]))
            # General method dispatch with known class methods. Different
            # signatures are rejected instead of speculatively binding.
            if self.linked_inheritance():
                rows=self.method_rows(name)
                if rows:return self.linked_method_call(n,sc,name,rows)
            cm=[(m,c,methods[name]) for m in self.modules.values() for c,methods in getattr(m,'classmethods',{}).items() if name in methods]
            if cm and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                sigs=[self.params(f,0) for _,_,f in cm]
                params,defaults,pos,kw=sigs[0]
                if all((pp,list(dd),po,k)==(params,list(defaults),pos,kw) for pp,dd,po,k in sigs):
                    nodes,order=self.bind_call(n,params,defaults,posonly=pos,kwonly=kw,sc=sc)
                    def dispatch_cm(v):
                        args=[v[i] for i in order]
                        def branch(i):
                            if i==len(cm):return self.check(self.rawtext('text','unknown class method'),'String',[],lambda msg:[self.raw('error:AttributeError',[msg])])
                            m,c,_=cm[i];caps=['frame',*v];yes=self.check(self.raw('module',['frame']),'String',caps,lambda root:[self.call(self.label(m,c+'.@classmethod:'+name),root,*args)])
                            return self.check(self.raw('isclass:'+m.name+'.'+c,[v[0]]),'String',caps,lambda b:self.truth(b,'String',caps,yes,branch(i+1))) if False else yes
                        return branch(0)
                    return E(self.eval_nodes(nodes,sc,'String',['frame'],dispatch_cm))
            candidates=[(m,c,methods[name]) for m in self.modules.values() for c,methods in m.classes.items() if name in methods]
            if candidates:
                if self.expanded_call(n) or any(f.args.kwarg or f.args.vararg for _,_,f in candidates):return self.linked_method_call(n,sc,name,self.method_rows(name))
                sigs=[self.params(f,1) for _,_,f in candidates]
                params,defaults,pos,kw=sigs[0]
                if any((p,list(d),po,k)!=(params,list(defaults),pos,kw) or any(ast.dump(d[x])!=ast.dump(defaults[x]) for x in d) for p,d,po,k in sigs):return self.linked_method_call(n,sc,name,self.method_rows(name))
                nodes,order=self.bind_call(n,params,defaults,posonly=pos,kwonly=kw,sc=sc)
                def dispatch(v):
                    args=[v[i+1] for i in order]
                    def branch(i):
                        if i==len(candidates):
                            fail=[self.raw('method_error:'+name,[v[0]])]
                            if name in ('read','write','flush','close') and len(n.args)==(1 if name=='write' else 0) and not n.keywords:
                                return self.check(self.raw('is_file_handle',[v[0]]),'String',['frame',*v],lambda flag:self.truth(flag,'String',['frame',*v],[self.raw('file_'+name,[v[0],*args])],fail))
                            return fail
                        m,c,_=candidates[i];caps=['frame',*v];yes=self.check(self.raw('module',['frame']),'String',caps,lambda root:[self.call(self.label(m,c+'.'+name),root,v[0],*args)])
                        return self.check(self.raw('isclass:'+m.name+'.'+c,[v[0]]),'String',caps,lambda b:self.truth(b,'String',caps,yes,branch(i+1)))
                    return branch(0)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],dispatch))
            # Callable-valued fields have the same callback ABI whether the
            # receiver is self, an argument, or a nested ordinary attribute.
            # Source/native methods above retain precedence. Reflection reads
            # the actual field and the callback binder validates its value.
            if not self.method_rows(name) and any(name in fields for m in self.modules.values() for fields in m.callback_fields.values()):
                return self.callback_call(n,sc,n.func)
            # Injected dependency whose class is outside this service closure:
            # dispatch over known rows (possibly none -> AttributeError at
            # runtime, matching an absent optional dependency).
            if isinstance(n.func.value,ast.Attribute):
                return self.linked_method_call(n,sc,name,self.method_rows(name))
        self.fail(n,'call target not lowered: '+ast.unparse(n.func),sc.module)
    def flow_action(self,action,cap=('frame',)):
        return self.check(action,'ServiceFlow',list(cap),lambda _:[self.pure('ServiceFlow','SFNormal{}')])
    def flow_then(self,action,cap,normal,*,continue_=None,break_=None):
        f=self.fresh('flow')
        cases=['match '+f+':','  case SFNormal{}:',*self.indent(normal,4)]
        if continue_ is not None:cases+=['  case SFContinue{}:',*self.indent(continue_,4)]
        if break_ is not None:cases+=['  case SFBreak{}:',*self.indent(break_,4)]
        cases+=['  case other:','    '+self.pure('ServiceFlow','other')]
        k=self.fn('ServiceFlow',[(f,'ServiceFlow',False),*cap],cases)
        return self.do('ServiceFlow',[(f,'ServiceFlow',action)],[self.call(k,f,*cap)])
    def block(self,body,sc):
        if not body:return self.fn('ServiceFlow',['frame'],[self.pure('ServiceFlow','SFNormal{}')])
        # Emit statements in source order (scope analysis can mutate sc), then
        # link their control-flow continuations in reverse without host recursion.
        stmts=[self.trace_statement(node,sc,self.stmt(node,sc)) for node in body]
        rest=stmts[-1]
        for first in reversed(stmts[:-1]):
            rest=self.fn('ServiceFlow',['frame'],self.flow_then(self.call(first,'frame'),['frame'],[self.call(rest,'frame')]))
        return rest
    def trace_statement(self,node,sc,statement):
        # Source locations are retained only on errors, without retaining
        # the execution frame itself. Synthetic statements have no location.
        if not self.has_traceback_domain() or not getattr(node,'lineno',None):return statement
        location=f'{sc.module.path}:{node.lineno} in {getattr(sc,"trace_name","<module>")}'
        f=self.fresh('traceflow');e=self.fresh('traced')
        choose=self.fn('ServiceFlow',[(f,'ServiceFlow',False),'frame'],[
            'match '+f+':','  case SFError{err}:',
            *self.indent(self.do('ServiceFlow',[(e,'String',self.raw('trace_at:'+location,['err','frame']))],[self.pure('ServiceFlow','SFError{'+e+'}')]),4),
            '  case other:','    '+self.pure('ServiceFlow','other')])
        return self.fn('ServiceFlow',['frame'],self.do('ServiceFlow',[(f,'ServiceFlow',self.call(statement,'frame'))],[self.call(choose,f,'frame')]))

    def reject_class_mutation(self,receiver,sc):
        ref=self.lookup_binding(receiver,sc)
        if ref and ref[0] in ('class','local_export') and ref[2] in self.modules[ref[1]].classes:
            self.fail(receiver,'static callable/import escapes as class mutation; class namespace storage not linked',sc.module)

    def assign(self,target,value,sc,cap):
        if isinstance(target,ast.Name):return self.flow_action(self.raw(self.put(sc,target.id),['frame',value]),cap)
        if isinstance(target,ast.Attribute):
            self.reject_class_mutation(target.value,sc)
            candidates=self.property_candidates(target.attr)
            if candidates:
                def dispatch(v):
                    caps=list(dict.fromkeys([*cap,*v]));receiver=v[0]
                    def branch(i):
                        if i==len(candidates):return self.flow_action(self.contextual_attribute('attrset:'+target.attr,[receiver,value]),caps)
                        m,c=candidates[i]
                        msg="property '"+target.attr+"' of '"+c+"' object has no setter"
                        yes=self.check(self.rawtext('text',msg),'ServiceFlow',caps,lambda text_:self.flow_action(self.raw('error:AttributeError',[text_]),caps))
                        return self.check(self.raw('isclass:'+m.name+'.'+c,[receiver]),'ServiceFlow',caps,lambda flag:self.truth(flag,'ServiceFlow',caps,yes,branch(i+1)))
                    return branch(0)
                return self.eval_nodes([target.value],sc,'ServiceFlow',cap,dispatch)
            return self.eval_nodes([target.value],sc,'ServiceFlow',cap,lambda v:self.flow_action(self.contextual_attribute('attrset:'+target.attr,[v[0],value]),[*cap,*v]))
        if isinstance(target,ast.Subscript) and isinstance(target.slice,ast.Slice) and target.slice.step is None:
            return self.eval_nodes([target.value,target.slice.lower or const(None),target.slice.upper or const(None)],sc,'ServiceFlow',cap,lambda v:self.flow_action(self.raw('bytearray_slice_set',[*v,value]),[*cap,*v]))
        if isinstance(target,ast.Subscript) and not isinstance(target.slice,ast.Slice):return self.eval_nodes([target.value,target.slice],sc,'ServiceFlow',cap,lambda v:self.flow_action(self.raw('itemset',[*v,value]),[*cap,*v]))
        if isinstance(target,(ast.Tuple,ast.List)):
            stars=[i for i,x in enumerate(target.elts) if isinstance(x,ast.Starred)]
            if stars:
                if len(stars)!=1:self.fail(target,'multiple starred assignment targets',sc.module)
                i=stars[0]
                plain=ast.Tuple(elts=[x.value if isinstance(x,ast.Starred) else x for x in target.elts],ctx=ast.Store())
                return self.check(self.rawtext('integer',str(i)),'ServiceFlow',cap,lambda a:self.check(self.rawtext('integer',str(len(target.elts)-i-1)),'ServiceFlow',[*cap,a],lambda b:self.check(self.raw('unpack_star',[value,a,b]),'ServiceFlow',cap,lambda snapshot:self.assign(plain,snapshot,sc,[*cap,snapshot]))))
            def step(i):
                if i==len(target.elts):return [self.pure('ServiceFlow','SFNormal{}')]
                return self.check(self.rawtext('integer',str(i)),'ServiceFlow',cap,lambda idx:self.check(self.raw('index',[value,idx]),'ServiceFlow',cap,lambda v:self.flow_then(self.call(self.fn('ServiceFlow',['frame',v],self.assign(target.elts[i],v,sc,['frame',v])),'frame',v),cap,step(i+1))))
            return self.check(self.rawtext('integer',str(len(target.elts))),'ServiceFlow',cap,lambda count:self.check(self.raw('unpack',[value,count]),'ServiceFlow',cap,lambda _:step(0)))
        self.fail(target,'assignment target not lowered',sc.module)
    def stmt(self,n,sc):
        manager=getattr(sc,"contextmanager_yield",None)
        if manager and n is manager[0]:return manager[1]()
        self.current=sc.module
        def S(body):return self.fn('ServiceFlow',['frame'],body)
        if isinstance(n,ast.FunctionDef):
            if n not in self.callbacks:self.fail(n,'nested function declaration not registered',sc.module)
            label=self.callbacks[n]
            def create():
                def store(cb):return self.flow_action(self.raw(self.put(sc,n.name),['frame',cb]),['frame',cb])
                if n not in self.wraps_decorators:
                    if not self.has_foreign_domain('functools'):
                        return self.check(self.raw('callback:'+label,['frame']),'ServiceFlow',['frame'],store)
                    def metadata(cb):
                        action=self.fn('String',['frame',cb],self.callback_metadata(cb,n,sc.module,['frame',cb]))
                        return self.check(self.call(action,'frame',cb),'ServiceFlow',['frame',cb],store)
                    return self.check(self.raw('callback:'+label,['frame']),'ServiceFlow',['frame'],metadata)
                # Evaluate the decorator operand before creating/binding the new
                # function. Retain the actual wrapper and its lexical frame; do
                # not substitute the wrapped callable for the wrapper body.
                return self.eval_nodes([self.wraps_decorators[n]],sc,'ServiceFlow',['frame'],lambda vs:self.check(self.raw('callback:'+label,['frame']),'ServiceFlow',['frame',*vs],lambda cb:self.check(self.raw('callback_wraps',[cb,vs[0]]),'ServiceFlow',['frame',cb],store)))
            if n in self.fdb_decorator_receivers:
                receiver=self.fdb_decorator_receivers[n]
                return S(self.eval_nodes([receiver],sc,'ServiceFlow',['frame'],lambda v:self.check(self.raw('fdb_require_module',v),'ServiceFlow',['frame'],lambda _:create())))
            return S(create())
        if isinstance(n,ast.Import) and len(n.names)==1 and n.names[0].name in ('fdb','fdb.tuple') and (n.names[0].asname or 'fdb') in sc.fdb_imports:
            alias=n.names[0].asname or 'fdb';return S(self.check(self.raw('fdb_module'),'ServiceFlow',['frame'],lambda v:self.flow_action(self.raw(self.put(sc,alias),['frame',v]))))
        if isinstance(n,ast.ImportFrom) and n.module in ('websockets.sync.server','websockets.sync.client') and (n.names[0].asname or n.names[0].name) in sc.local_imports:return S([self.pure('ServiceFlow','SFNormal{}')])
        if n in self.runtime_import_nodes:
            from .service_dynamic_imports import statement
            return statement(self,n,sc)
        if isinstance(n,(ast.Pass,ast.Global,ast.Nonlocal)) or isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and type(n.value.value) is str:return S([self.pure('ServiceFlow','SFNormal{}')])
        if isinstance(n,ast.Expr):return S(self.flow_action(self.call(self.expr(n.value,sc),'frame')))
        if isinstance(n,(ast.Assign,ast.AnnAssign)):
            targets=n.targets if isinstance(n,ast.Assign) else [n.target]
            if n.value is None:self.fail(n,'annotation-only local unsupported',sc.module)
            if len(targets)>1:
                # Evaluate RHS once; preserve the exact object identity for
                # each target, in Python's left-to-right assignment order.
                pass # chained targets via assign()
                def assign_all(value,i):
                    if i==len(targets):return [self.pure('ServiceFlow','SFNormal{}')]
                    cap=['frame',value]
                    f=self.fn('ServiceFlow',cap,self.assign(targets[i],value,sc,cap))
                    return self.flow_then(self.call(f,*cap),cap,assign_all(value,i+1))
                return S(self.eval_nodes([n.value],sc,'ServiceFlow',['frame'],lambda v:assign_all(v[0],0)))
            return S(self.eval_nodes([n.value],sc,'ServiceFlow',['frame'],lambda v:self.assign(targets[0],v[0],sc,['frame',v[0]])))
        if isinstance(n,ast.AugAssign) and type(n.op) in BINOPS:
            t=n.target;op=BINOPS[type(n.op)]
            if isinstance(t,ast.Name):
                return S(self.eval_nodes([mkname(t.id),n.value],sc,'ServiceFlow',['frame'],lambda vs:self.check(self.raw(op,vs),'ServiceFlow',['frame'],lambda v:self.assign(t,v,sc,['frame',v]))))
            if isinstance(t,ast.Attribute):
                self.reject_class_mutation(t.value,sc)
                if self.property_candidates(t.attr):self.fail(t,'property setter protocol not lowered',sc.module)
                return S(self.eval_nodes([t.value],sc,'ServiceFlow',['frame'],lambda vs:self.check(self.contextual_attribute('attr:'+t.attr,vs),'ServiceFlow',['frame',*vs],lambda old:self.eval_nodes([n.value],sc,'ServiceFlow',['frame',*vs,old],lambda rhs:self.check(self.raw(op,[old,rhs[0]]),'ServiceFlow',['frame',*vs],lambda val:self.flow_action(self.contextual_attribute('attrset:'+t.attr,[vs[0],val]),['frame',*vs,val]))))))
            if isinstance(t,ast.Subscript) and not isinstance(t.slice,ast.Slice):
                # Python evaluates the receiver and index once, then reads,
                # evaluates RHS and updates that same target.
                return S(self.eval_nodes([t.value,t.slice],sc,'ServiceFlow',['frame'],lambda vs:self.check(self.raw('index',vs),'ServiceFlow',['frame',*vs],lambda old:self.eval_nodes([n.value],sc,'ServiceFlow',['frame',*vs,old],lambda rhs:self.check(self.raw(op,[old,rhs[0]]),'ServiceFlow',['frame',*vs],lambda val:self.flow_action(self.raw('itemset',[*vs,val]),['frame',*vs,val]))))))
            self.fail(n,'augmented target not lowered',sc.module)
        if isinstance(n,ast.Delete) and n.targets and all(isinstance(t,ast.Name) and sc.local(t.id) and t.id not in sc.nonlocals and t.id not in sc.captures for t in n.targets):
            # Strict explicit deletion is separate from idempotent handler cleanup.
            def remove(i):
                if i==len(n.targets):return [self.pure('ServiceFlow','SFNormal{}')]
                return self.check(self.raw('delete_local:'+n.targets[i].id,['frame']),'ServiceFlow',['frame'],lambda _:remove(i+1))
            return S(remove(0))
        if isinstance(n,ast.Delete) and len(n.targets)==1 and isinstance(n.targets[0],ast.Subscript):
            target=n.targets[0]
            if isinstance(target.slice,ast.Slice):
                sl=target.slice
                return S(self.eval_nodes([target.value,sl.lower or const(None),sl.upper or const(None),sl.step or const(None)],sc,'ServiceFlow',['frame'],lambda v:self.flow_action(self.raw('list_slice_delete',v),['frame',*v])))
            return S(self.eval_nodes([target.value,target.slice],sc,'ServiceFlow',['frame'],lambda v:self.flow_action(self.raw('itemdel',v),['frame',*v])))
        if isinstance(n,ast.Return):return S(self.eval_nodes([n.value or const(None)],sc,'ServiceFlow',['frame'],lambda v:[self.pure('ServiceFlow','SFReturn{'+v[0]+'}')]))
        if isinstance(n,ast.If):
            yes=self.block(n.body,sc);no=self.block(n.orelse,sc)
            return S(self.eval_nodes([n.test],sc,'ServiceFlow',['frame'],lambda v:self.truth(v[0],'ServiceFlow',['frame'],[self.call(yes,'frame')],[self.call(no,'frame')])))
        if isinstance(n,ast.Match):
            from .normalization import NormalizationPass
            normalizer=NormalizationPass(sc.module.path)
            normalizer.reserved={x.id for x in ast.walk(sc.module.tree) if isinstance(x,ast.Name)}|sc.locals|sc.globals|sc.module.bindings
            normalized=normalizer._match(copy.deepcopy(n));sc.locals.add(normalized[0].targets[0].id)
            return self.block(normalized,sc)
        if isinstance(n,ast.Assert):
            if n.msg is not None:self.fail(n,'assert message object protocol not lowered',sc.module)
            bad=self.check(self.rawtext('text',''),'ServiceFlow',['frame'],lambda msg:self.do('ServiceFlow',[(e:=self.fresh('err'),'String',self.raw('error:AssertionError',[msg]))],[self.failed('ServiceFlow',e)]))
            return S(self.eval_nodes([n.test],sc,'ServiceFlow',['frame'],lambda v:self.truth(v[0],'ServiceFlow',['frame'],[self.pure('ServiceFlow','SFNormal{}')],bad)))
        if isinstance(n,ast.Break):
            if not sc.loop:self.fail(n,'break outside loop',sc.module)
            return S([self.pure('ServiceFlow','SFBreak{}')])
        if isinstance(n,ast.Continue):
            if not sc.loop:self.fail(n,'continue outside loop',sc.module)
            return S([self.pure('ServiceFlow','SFContinue{}')])
        if isinstance(n,ast.For):return self.for_stmt(n,sc)
        if isinstance(n,ast.While):return self.while_stmt(n,sc)
        if isinstance(n,ast.With):return self.with_stmt(n,sc)
        if isinstance(n,ast.Try):return self.try_stmt(n,sc)
        if isinstance(n,ast.Raise):
            if n.exc is None and sc.active_error:
                return S(self.do('ServiceFlow',[(r:=self.fresh('err'),'String',self.raw('get:'+sc.active_error,['frame']))],[self.pure('ServiceFlow','SFError{'+r+'}')]))
            if n.cause is not None and not (isinstance(n.cause,ast.Constant) and n.cause.value is None or isinstance(n.cause,ast.Name) and sc.local(n.cause.id) or isinstance(n.cause,ast.Subscript) and isinstance(n.cause.value,ast.Name) and sc.local(n.cause.value.id)):self.fail(n,'exception cause identity not lowered',sc.module)
            if self.lookup_binding(n.exc,sc)==('error','ValueError') or (isinstance(n.exc,ast.Call) and self.lookup_binding(n.exc.func,sc)==('error','ValueError') and not n.exc.args and not n.exc.keywords):
                # An empty ValueError has an empty argument tuple, not a
                # single empty string argument. Reuse the named error fields.
                cause=isinstance(n.cause,(ast.Name,ast.Subscript))
                nodes=[const(''),const('args'),ast.Tuple(elts=[],ctx=ast.Load()),*([n.cause] if cause else [])]
                return S(self.eval_nodes(nodes,sc,'ServiceFlow',['frame'],lambda v:self.do('ServiceFlow',[(r:=self.fresh('err'),'String',self.raw(('source_error_from:' if cause else 'source_error:')+'ValueError',v))],[self.pure('ServiceFlow','SFError{'+r+'}')])) )
            if self.lookup_binding(n.exc,sc)==('foreign','decimal','InvalidOperation') or isinstance(n.exc,ast.Call) and self.lookup_binding(n.exc.func,sc)==('foreign','decimal','InvalidOperation') and not n.exc.args and not n.exc.keywords:
                cause=isinstance(n.cause,(ast.Name,ast.Subscript))
                return S(self.eval_nodes([const(''),*([n.cause] if cause else [])],sc,'ServiceFlow',['frame'],lambda v:self.do('ServiceFlow',[(r:=self.fresh('err'),'String',self.raw(('error_from:' if cause else 'error:')+'InvalidOperation',v))],[self.pure('ServiceFlow','SFError{'+r+'}')])))
            if isinstance(n.exc,ast.Call):
                ref=self.lookup_binding(n.exc.func,sc)
                if ref and ref[0] in ('class','local_export') and ref[2] in self.modules[ref[1]].record_errors:
                    cause=isinstance(n.cause,(ast.Name,ast.Subscript))
                    return S(self.eval_nodes([n.exc,*([n.cause] if cause else [])],sc,'ServiceFlow',['frame'],lambda v:self.do('ServiceFlow',[(r:=self.fresh('err'),'String',self.raw('record_exception_raise',v))],[self.pure('ServiceFlow','SFError{'+r+'}')])) )
                source=self.source_error_ref(n.exc.func,sc)
                if source and (source[0] is not sc.module or source[1] in source[0].error_ctors):
                    return self.error_construction(n.exc,sc,*source,cause=n.cause if isinstance(n.cause,(ast.Name,ast.Subscript)) else None)
            # Factory-produced exception records and previously caught exceptions
            # are values, not syntactic constructor invocations. Evaluate once;
            # the native carrier rejects any non-exception value.
            factory=self.lookup_binding(n.exc.func,sc) if isinstance(n.exc,ast.Call) else None
            if (factory and factory[0]=='local_export' and factory[2] in self.modules[factory[1]].functions or isinstance(n.exc,ast.Call) and factory is None and isinstance(n.exc.func,ast.Attribute) and self.method_rows(n.exc.func.attr) or isinstance(n.exc,ast.Name) and sc.local(n.exc.id) or isinstance(n.exc,ast.Subscript) and isinstance(n.exc.value,ast.Name) and sc.local(n.exc.value.id)):
                nodes=[n.exc]+([n.cause] if n.cause is not None else [])
                return S(self.eval_nodes(nodes,sc,'ServiceFlow',['frame'],lambda v:self.do('ServiceFlow',[(r:=self.fresh('err'),'String',self.raw('raise_exception_value',v))],[self.pure('ServiceFlow','SFError{'+r+'}')])) )
            if not isinstance(n.exc,ast.Call) or not isinstance(n.exc.func,ast.Name) or (n.exc.func.id not in ERRORS|set(sc.module.errors) and self.lookup_binding(n.exc.func,sc)!=('foreign','urllib.error','URLError')) or len(n.exc.args)!=1 or n.exc.keywords:self.fail(n,'raise needs reviewed exception constructor and message',sc.module)
            cause=isinstance(n.cause,(ast.Name,ast.Subscript))
            kind='URLError' if self.lookup_binding(n.exc.func,sc)==('foreign','urllib.error','URLError') else n.exc.func.id
            return S(self.eval_nodes([*n.exc.args,*([n.cause] if cause else [])],sc,'ServiceFlow',['frame'],lambda v:self.do('ServiceFlow',[(r:=self.fresh('err'),'String',self.raw(('error_from:' if cause else 'error:')+kind,v))],[self.pure('ServiceFlow','SFError{'+r+'}')])) )
        self.fail(n,'statement not lowered: '+type(n).__name__,sc.module)
    def for_stmt(self,n,sc):
        if self.has_websocket_domain():self.ws_runtime=True;self.callback_calls.update((1,2))
        sc.loop+=1
        try:body=self.block(n.body,sc)
        finally:sc.loop-=1
        otherwise=self.block(n.orelse,sc);loop='SOG.'+self.fresh('loop')
        normal=[self.call(loop,'frame','it')]
        assign_fn=self.fn('ServiceFlow',['frame','item'],self.assign(n.target,'item',sc,['frame','item']))
        runbody=self.flow_then(self.call(body,'frame'),['frame','it'],normal,continue_=normal,break_=[self.pure('ServiceFlow','SFNormal{}')])
        start=self.flow_then(self.call(assign_fn,'frame','item'),['frame','it'],runbody)
        good=self.fn('ServiceFlow',[('bad','Bool',False),'frame','it','item'],['match bad:','  case True{}:','    '+self.failed('ServiceFlow','item'),'  case False{}:',*self.indent(start,4)])
        choose=self.fn('ServiceFlow',[('end','Bool',False),'frame','it','item'],['match end:','  case True{}:','    '+self.call(otherwise,'frame'),'  case False{}:','    '+self.call(good,'Service.is_error(item)','frame','it','item')])
        self.fn('ServiceFlow',['frame','it'],self.do('ServiceFlow',[('item','String',self.call('SOGenerator.next','it') if self.generator_runtime else self.call('SOWs.iter_next','it') if self.has_websocket_domain() else self.raw('next',['it']))],[self.call(choose,'Service.is_end(item)','frame','it','item')]),name=loop)
        return self.fn('ServiceFlow',['frame'],self.eval_nodes([n.iter],sc,'ServiceFlow',['frame'],lambda v:self.check(self.raw('iter',v),'ServiceFlow',['frame'],lambda it:[self.call(loop,'frame',it)])))
    def while_stmt(self,n,sc):
        sc.loop+=1
        try:body=self.block(n.body,sc)
        finally:sc.loop-=1
        otherwise=self.block(n.orelse,sc);loop='SOG.'+self.fresh('loop');normal=[self.call(loop,'frame')]
        yes=self.flow_then(self.call(body,'frame'),['frame'],normal,continue_=normal,break_=[self.pure('ServiceFlow','SFNormal{}')])
        return self.fn('ServiceFlow',['frame'],self.eval_nodes([n.test],sc,'ServiceFlow',['frame'],lambda v:self.truth(v[0],'ServiceFlow',['frame'],yes,[self.call(otherwise,'frame')])),name=loop)
    def with_stmt(self,n,sc):
        # Python defines a multi-item with as nested single-item withs.
        if len(n.items)>1:
            inner=ast.copy_location(ast.With(items=n.items[1:],body=n.body,type_comment=None),n)
            return self.with_stmt(ast.copy_location(ast.With(items=n.items[:1],body=[inner],type_comment=None),n),sc)
        if getattr(self,'contextmanager_declared',False) and len(n.items)==1:
            from .service_contextmanager import resolve, emit, dynamic_rows, emit_dynamic
            target=resolve(self,n.items[0].context_expr,sc)
            if target:return emit(self,n,sc,target)
            candidates=dynamic_rows(self,n.items[0].context_expr,sc)
            if candidates:return emit_dynamic(self,n,sc,candidates)
        if len(n.items)==1:
            item=n.items[0];ctx=item.context_expr
            ref=self.lookup_binding(ctx.func,sc) if isinstance(ctx,ast.Call) else None
            private=bool(ref and ref[0]=='local_export' and getattr(self.modules[ref[1]].functions.get(ref[2]),'_so_private_https',False))
            redirect_response=bool(getattr(ctx,'_so_redirect_response',False))
            path_open=bool(isinstance(ctx,ast.Call) and isinstance(ctx.func,ast.Attribute) and ctx.func.attr=='open' and not ref and not self.method_rows('open') and self.has_foreign_domain('pathlib'))
            tls_wrap=bool(isinstance(ctx,ast.Call) and isinstance(ctx.func,ast.Attribute) and ctx.func.attr=='wrap_socket' and not ref and self.has_foreign_domain('ssl') and not self.method_rows('wrap_socket'))
            if private or redirect_response or path_open or tls_wrap or ref in (('builtin','open'),('foreign','os','fdopen'),('foreign','tempfile','NamedTemporaryFile'),('foreign','websockets.sync.server','serve'),('foreign','urllib.request','urlopen'),('foreign','socket','create_connection')):
                cleanup='tcp_close' if tls_wrap else 'url_close' if private or redirect_response else {'serve':'ws_shutdown','urlopen':'url_close','create_connection':'tcp_close'}.get(ref[-1] if ref else None,'file_close')
                body=self.block(n.body,sc)
                def entered(file):
                    # The file owns its handle even if assignment or body
                    # returns/raises/breaks. Close failure supersedes the flow.
                    work=body
                    if item.optional_vars is not None:
                        work=self.fn('ServiceFlow',['frame',file],self.flow_then(self.call(self.fn('ServiceFlow',['frame',file],self.assign(item.optional_vars,file,sc,['frame',file])),'frame',file),['frame',file],[self.call(body,'frame')]))
                    flow=self.fresh('flow');rel=self.fresh('closed')
                    k=self.fn('ServiceFlow',[('bad','Bool',False),rel,(flow,'ServiceFlow',False)],['match bad:','  case True{}:','    '+self.failed('ServiceFlow',rel),'  case False{}:','    '+self.pure('ServiceFlow',flow)])
                    return self.do('ServiceFlow',[(flow,'ServiceFlow',self.call(work,'frame',file) if item.optional_vars is not None else self.call(work,'frame')),(rel,'String',self.raw(cleanup,[file]))],[self.call(k,'Service.is_error('+rel+')',rel,flow)])
                return self.fn('ServiceFlow',['frame'],self.eval_nodes([ctx],sc,'ServiceFlow',['frame'],lambda v:entered(v[0])))
            if isinstance(ctx,ast.Call) and self.lookup_binding(ctx.func,sc)==('foreign','contextlib','nullcontext'):
                nodes,order=self.bind_call(ctx,['enter_result'],{'enter_result':None},sc=sc)
                body=self.block(n.body,sc)
                def enter(v):
                    if item.optional_vars is None:return [self.call(body,'frame')]
                    return self.flow_then(self.call(self.fn('ServiceFlow',['frame',v[0]],self.assign(item.optional_vars,v[0],sc,['frame',v[0]])),'frame',v[0]),['frame'],[self.call(body,'frame')])
                return self.fn('ServiceFlow',['frame'],self.eval_nodes(nodes,sc,'ServiceFlow',['frame'],enter))
        body=self.block(n.body,sc)
        return self.fn('ServiceFlow',['frame'],self.eval_nodes([n.items[0].context_expr],sc,'ServiceFlow',['frame'],lambda v:self.enter_context(n,sc,v[0],body)))
    def enter_context(self,n,sc,receiver,body):
        sqlite_domain=self.has_foreign_domain('sqlite3')
        from .service_object_context import context_rows, dispatch_context
        rows=context_rows(self)
        if len(n.items)!=1 or n.items[0].optional_vars is not None and not sqlite_domain and not rows:self.fail(n,'only native lock context without as binding',sc.module)
        def locked(lock):
            if n.items[0].optional_vars is not None:
                return self.check(self.rawtext('text','unsupported context receiver with as binding'),'ServiceFlow',['frame',lock],lambda msg:self.flow_action(self.raw('error:TypeError',[msg])))
            flow=self.fresh('flow');rel=self.fresh('release')
            k=self.fn('ServiceFlow',[('bad','Bool',False),rel,(flow,'ServiceFlow',False)],['match bad:','  case True{}:','    '+self.failed('ServiceFlow',rel),'  case False{}:','    '+self.pure('ServiceFlow',flow)])
            self.wait_runtime=True
            return self.check(self.call('SOAsync.poll',text('lock_poll'),lock+' ++ "," ++ frame'),'ServiceFlow',['frame',lock],lambda _:self.do('ServiceFlow',[(flow,'ServiceFlow',self.call(body,'frame')),(rel,'String',self.raw('task_lock_release',[lock,'frame']))],[self.call(k,'Service.is_error('+rel+')',rel,flow)]))
        def native_entered(receiver):
            if not sqlite_domain:return locked(receiver)
            cap=['frame',receiver]
            return self.check(self.raw('sqlite_is_connection',[receiver]),'ServiceFlow',cap,lambda flag:self.truth(flag,'ServiceFlow',cap,service_sqlite.transaction(self,n,sc,receiver,body),locked(receiver)))
        def entered(receiver):
            return dispatch_context(self,n,sc,receiver,body,rows,lambda:native_entered(receiver)) if rows else native_entered(receiver)
        return entered(receiver)
    def try_stmt(self,n,sc):
        body=self.block(n.body,sc);otherwise=self.block(n.orelse,sc);final=self.block(n.finalbody,sc) if n.finalbody else None
        def handler(i):
            if i==len(n.handlers):return [self.pure('ServiceFlow','SFError{err}')]
            h=n.handlers[i]
            if h.type is None:kinds=['BaseException']
            else:
                terms=h.type.elts if isinstance(h.type,ast.Tuple) else [h.type];kinds=[]
                for t in terms:
                    if isinstance(t,ast.Name) and t.id in ERRORS|set(sc.module.errors):kinds.append(t.id)
                    elif (ref:=self.lookup_binding(t,sc)) and ref[0] in ('class','local_export') and ref[2] in self.modules[ref[1]].record_errors:kinds.append(ref[2])
                    elif self.source_error_ref(t,sc):kinds.append(self.source_error_ref(t,sc)[1])
                    elif (binding:=self.lookup_binding(t,sc)) and binding[:2]==('foreign','sqlite3') and binding[2] in service_sqlite.ERRORS:kinds.append('SQLite'+binding[2])
                    elif self.lookup_binding(t,sc)==('foreign','decimal','InvalidOperation'):kinds.append('InvalidOperation')
                    elif self.lookup_binding(t,sc)==('foreign','ssl','SSLError'):kinds.append('SSLError')
                    elif self.lookup_binding(t,sc)==('foreign','http.client','HTTPException'):kinds.append('HTTPException')
                    elif self.lookup_binding(t,sc)==('foreign','socket','timeout'):kinds.append('TimeoutError')
                    elif self.lookup_binding(t,sc)==('foreign','json','JSONDecodeError'):kinds.append('JSONDecodeError')
                    elif self.lookup_binding(t,sc)==('foreign','yaml','YAMLError'):kinds.append('YAMLError')
                    elif self.lookup_binding(t,sc) in (('foreign','urllib.error','HTTPError'),('foreign','urllib.error','URLError')):kinds.append(self.lookup_binding(t,sc)[2])
                    elif self.lookup_binding(t,sc) in (('foreign','queue','Empty'),('foreign','queue','Full'),('foreign','cryptography.exceptions','InvalidSignature'),('foreign','cryptography.exceptions','InvalidTag'),('foreign','dataclasses','FrozenInstanceError'),('foreign','fdb','FDBError')):kinds.append(self.lookup_binding(t,sc)[2])
                    elif self.lookup_binding(t,sc) in (('foreign','base64','binascii.Error'),('foreign','binascii','Error')):kinds.append('BinasciiError')
                    elif self.lookup_binding(t,sc)==('foreign','csv','Error'):kinds.append('CSVError')
                    elif self.lookup_binding(t,sc)==('foreign','struct','error'):kinds.append('StructError')
                    elif (binding:=self.lookup_binding(t,sc)) and binding[:2]==('foreign','subprocess') and binding[2] in PROCESS_ERRORS:kinds.append(binding[2])
                    elif (binding:=self.lookup_binding(t,sc)) and binding[:2]==('foreign','psutil') and binding[2] in PSUTIL_ERRORS:kinds.append(binding[2])
                    elif self.lookup_binding(t,sc)==('foreign','websockets.exceptions','ConnectionClosed'):kinds.extend(['ConnectionClosed','ConnectionClosedOK','ConnectionClosedError'])
                    elif self.lookup_binding(t,sc)==('foreign','websockets.exceptions','InvalidHandshake'):kinds.append('InvalidHandshake')
                    else:self.fail(t,'except type not lowered',sc.module)
            expanded=list(kinds)
            # Preserve the legacy generated order for existing single-module
            # programs, and include cross-module subclasses when linked.
            all_errors=dict(sc.module.errors)
            for m in self.modules.values():
                if m is not sc.module:all_errors.update(m.errors)
            for name in all_errors:
                base=all_errors[name]
                while base is not None:
                    if base in kinds or base=='ConnectionError' and 'OSError' in kinds:
                        if name not in expanded:expanded.append(name)
                        break
                    base=all_errors.get(base)
            if self.value_library:
                value_errors=self.value_library[0].value_library.errors
                for name in value_errors:
                    base=value_errors[name]
                    while base is not None:
                        if base in kinds:
                            if name not in expanded:expanded.append(name)
                            break
                        base=value_errors.get(base)
            # Retain the original error handle through a direct bare raise.
            # Distinct handler keys preserve nested exception identity.
            reraises=any(isinstance(st,ast.Raise) and st.exc is None for st in ast.walk(h))
            previous=sc.active_error
            key='__so_active_error_'+self.fresh('exc') if reraises or self.has_traceback_domain() else None
            sc.active_error=key
            try:hbody=self.block(h.body,sc)
            finally:sc.active_error=previous
            if h.name:
                yes=self.check(self.raw('catch',['err']),'ServiceFlow',['frame'],lambda v:self.check(self.raw(self.put(sc,h.name),['frame',v]),'ServiceFlow',['frame'],lambda _:[self.call(hbody,'frame')]))
                # Delete the alias on every handler exit. A subsequent read
                # raises UnboundLocalError through the frame ABI, whereas an
                # independently bound same-name alias in finally is valid.
                flow=self.fresh('flow');delname=('del:' if sc.local(h.name) else 'delg:')+(h.name if sc.local(h.name) else sc.module.name+'.'+h.name)
                yes_fn=self.fn('ServiceFlow',['frame','err'],yes)
                yes=self.do('ServiceFlow',[(flow,'ServiceFlow',self.call(yes_fn,'frame','err')),(d:=self.fresh('deleted'),'String',self.raw(delname,['frame']))],[self.pure('ServiceFlow',flow)])
            else:yes=[self.call(hbody,'frame')]
            if key:
                body_fn=self.fn('ServiceFlow',['frame','err'],yes)
                flow=self.fresh('flow');d=self.fresh('deleted')
                yes=self.check(self.raw('put:'+key,['frame','err']),'ServiceFlow',['frame','err'],lambda _:self.do('ServiceFlow',[(flow,'ServiceFlow',self.call(body_fn,'frame','err')),(d,'String',self.raw('del:'+key,['frame']))],[self.pure('ServiceFlow',flow)]))
            no=handler(i+1)
            for k in reversed(expanded):
                no=self.check(self.raw('erris:'+k,['err']),'ServiceFlow',['frame','err'],lambda v,no=no:self.truth(v,'ServiceFlow',['frame','err'],yes,no))
            return no
        hfn=self.fn('ServiceFlow',['frame','err'],handler(0));f=self.fresh('flow')
        choose=self.fn('ServiceFlow',[(f,'ServiceFlow',False),'frame'],['match '+f+':','  case SFNormal{}:','    '+self.call(otherwise,'frame'),'  case SFError{err}:','    '+self.call(hfn,'frame','err'),'  case other:','    '+self.pure('ServiceFlow','other')])
        if not final:return self.fn('ServiceFlow',['frame'],self.do('ServiceFlow',[(f,'ServiceFlow',self.call(body,'frame'))],[self.call(choose,f,'frame')]))
        prior=self.fresh('prior');last=self.fresh('last');k=self.fn('ServiceFlow',[(last,'ServiceFlow',False),(prior,'ServiceFlow',False)],['match '+last+':','  case SFNormal{}:','    '+self.pure('ServiceFlow',prior),'  case other:','    '+self.pure('ServiceFlow','other')])
        return self.fn('ServiceFlow',['frame'],self.do('ServiceFlow',[(f,'ServiceFlow',self.call(body,'frame')),(prior,'ServiceFlow',self.call(choose,f,'frame')),(last,'ServiceFlow',self.call(final,'frame'))],[self.call(k,last,prior)]))
    @staticmethod
    def simple_unpack_target(target):
        if isinstance(target,ast.Name):return True
        return isinstance(target,(ast.Tuple,ast.List)) and bool(target.elts) and all(isinstance(t,ast.Name) for t in target.elts) and len({t.id for t in target.elts})==len(target.elts)

    def comprehension(self,n,sc,*,sum_start=None,quantifier=None,binary_result=None):
        if not n.generators or any(g.is_async for g in n.generators) or len(n.generators)>1 and any(not self.simple_unpack_target(g.target) for g in n.generators):self.fail(n,'comprehension needs synchronous simple local targets',sc.module)
        if len(n.generators)>1 and any(isinstance(x,(ast.Lambda,ast.NamedExpr,ast.ListComp,ast.SetComp,ast.DictComp,ast.GeneratorExp)) for x in ast.walk(n) if x is not n):
            self.fail(n,'nested lexical constructs in multi-clause comprehension require separate frames',sc.module)
        if any(isinstance(x,ast.Lambda) for part in [*n.generators[0].ifs,*([n.key,n.value] if isinstance(n,ast.DictComp) else [n.elt])] for x in ast.walk(part)):
            self.fail(n,'lambda capture inside comprehension requires lexical comprehension frame',sc.module)
        g=n.generators[0];mapping={t.id:'__so_'+self.fresh('comp') for gen in n.generators for t in ast.walk(gen.target) if isinstance(t,ast.Name)}
        class Rename(ast.NodeTransformer):
            def visit_Name(self,x):
                if x.id in mapping:x.id=mapping[x.id]
                return x
        def rewrite(x):return Rename().visit(copy.deepcopy(x))
        result='__so_'+self.fresh('result');sc.locals.update([result,*mapping.values()]);isdict=isinstance(n,ast.DictComp);isset=isinstance(n,ast.SetComp)
        if quantifier is not None:
            test=rewrite(n.elt)
            if quantifier=='all':test=ast.UnaryOp(op=ast.Not(),operand=test)
            work=[ast.If(test=test,body=[ast.Return(value=const(quantifier=='any'))],orelse=[])]
        elif sum_start is not None:
            work=[ast.AugAssign(target=mkname(result,True),op=ast.Add(),value=rewrite(n.elt))]
        elif isdict:
            k='__so_'+self.fresh('key');v='__so_'+self.fresh('value');sc.locals.update([k,v]);work=[ast.Assign(targets=[mkname(k,True)],value=rewrite(n.key)),ast.Assign(targets=[mkname(v,True)],value=rewrite(n.value)),ast.Assign(targets=[ast.Subscript(value=mkname(result),slice=mkname(k),ctx=ast.Store())],value=mkname(v))]
        else:work=[ast.Expr(value=ast.Call(func=ast.Attribute(value=mkname(result),attr='add' if isset else 'append',ctx=ast.Load()),args=[rewrite(n.elt)],keywords=[]))]
        init=ast.Assign(targets=[mkname(result,True)],value=ast.Call(func=mkname('bytearray'),args=[],keywords=[]) if binary_result else sum_start if sum_start is not None else ast.Dict(keys=[],values=[]) if isdict else ast.Call(func=mkname('set'),args=[],keywords=[]) if isset else ast.List(elts=[],ctx=ast.Load()))
        for i,gen in reversed(list(enumerate(n.generators))):
            for cond in reversed(gen.ifs):work=[ast.If(test=rewrite(cond),body=work,orelse=[])]
            work=[ast.For(target=rewrite(gen.target),iter=gen.iter if i==0 else rewrite(gen.iter),body=work,orelse=[])]
        loop=work[0]
        body=self.block([loop,ast.Return(value=const(quantifier=='all'))] if quantifier is not None else [init,loop,ast.Return(value=ast.Call(func=mkname('bytes'),args=[mkname(result)],keywords=[]) if binary_result=='bytes' else mkname(result))],sc)
        return self.fn('String',['frame'],self.do('String',[(f:=self.fresh('flow'),'ServiceFlow',self.call(body,'frame'))],['Service.finish('+f+')']))
    def prepare_callback_signature(self,fn,sc):
        # Declaration-time defaults are admitted only when immutable and
        # independent of any dynamic lexical frame. Never evaluate them at
        # call time under the caller's local names.
        for value in [*fn.args.defaults,*fn.args.kw_defaults]:
            if value is not None and any(isinstance(x,ast.Name) for x in ast.walk(value)):
                self.fail(value,'callback default captures dynamic lexical value',sc.module)
        self.signature(fn,sc.module)

    def register_callback(self,label,fn,sc,*,fdb_decorated=False):
        a=fn.args
        dynamic=bool(a.defaults or a.kwonlyargs or a.vararg or a.kwarg)
        self.callback_targets[label]=-1 if dynamic else len(a.posonlyargs)+len(a.args)
        if not fdb_decorated:self.callback_signatures[label]=(fn,sc)
        if dynamic:self.callback_packed=True

    def lambda_expr(self,n,sc):
        if sc.top:self.fail(n,'module-level lambda requires declaration-order callable storage',sc.module)
        # Comprehension scopes need separate per-comprehension frames. Avoid
        # admitting a lambda whose lexical capture would be renamed by the
        # current comprehension rewrite.
        ancestor=self.parents.get(n)
        while ancestor is not None and not isinstance(ancestor,(ast.FunctionDef,ast.Lambda)):
            if isinstance(ancestor,(ast.ListComp,ast.DictComp,ast.SetComp,ast.GeneratorExp)) and not any(n in ast.walk(g.iter) for g in ancestor.generators):
                self.fail(n,'lambda capture inside comprehension requires lexical comprehension frame',sc.module)
            ancestor=self.parents.get(ancestor)
        fn=ast.copy_location(ast.FunctionDef(name='_lambda',args=copy.deepcopy(n.args),body=[ast.copy_location(ast.Return(value=n.body),n)],decorator_list=[],returns=None),n)
        ast.fix_missing_locations(fn)
        self.parents[fn.body[0]]=fn
        self.parents[n.body]=fn.body[0]
        self.prepare_callback_signature(fn,sc)
        label=self.label(sc.module,'@lambda:'+self.fresh('lambda'))
        self.register_callback(label,fn,sc)
        self.compile_function(sc.module,'@lambda',fn,outer=sc,label=label)
        return self.fn('String',['frame'],[self.raw('callback:'+label,['frame'])])

    def compile_function(self,mod,name,fn,cls=None,*,outer=None,label=None):
        if getattr(fn,'_so_contextmanager_yield',None):
            # Direct with sites emit the structured body in a fresh lexical
            # frame. No first-class generator/context-manager is manufactured.
            # Keep an explicit closed failure for unlinked indirect uses.
            params,_,_,_=self.params(fn)
            self.fn('String',['module',*['arg'+str(i) for i in range(len(params))]],['IO.die(String,1,"contextmanager requires a direct with invocation")'],name=label or self.label(mod,name))
            return
        sc=self.scope_for(mod,fn,outer);sc.cls=cls;sc.method_name=name.rsplit(".",1)[-1];sc.trace_name=name
        children=[n for n in self.own_nodes(fn) if isinstance(n,ast.FunctionDef)]
        for child in children:
            # A statically resolved SDK decorator is admitted only for a
            # closed, single-transaction lexical callback. Never interpret an
            # arbitrary object named transactional as the FDB decorator.
            decorator=child.decorator_list[0] if len(child.decorator_list)==1 else None
            fdb_decorated=decorator is not None and self.lookup_binding(decorator,sc)==('foreign','fdb','transactional')
            if not fdb_decorated and isinstance(decorator,ast.Attribute) and decorator.attr=='transactional' and self.has_fdb_domain() and self.lookup_binding(decorator,sc) is None:
                # This includes the production store's self._fdb field. Its
                # receiver is evaluated at declaration time and must be the
                # native FDB module; an arbitrary decorator is never invoked.
                if any('transactional' in methods or 'transactional' in m.properties.get(c,{}) for m in self.modules.values() for c,methods in m.classes.items()):self.fail(child,'transactional descriptor conflicts with native SDK',mod)
                fdb_decorated=True;self.fdb_decorator_receivers[child]=decorator.value
            annotations=child.returns is not None or any(a.annotation is not None for a in child.args.args)
            postponed=any(isinstance(x,ast.ImportFrom) and x.module=='__future__' and any(a.name=='annotations' for a in x.names) for x in mod.tree.body)
            wraps_decorated=(isinstance(decorator,ast.Call) and self.lookup_binding(decorator.func,sc)==('foreign','functools','wraps'))
            if wraps_decorated:
                if len(decorator.args)!=1 or decorator.keywords or isinstance(decorator.args[0],ast.Starred):self.fail(child,'wraps requires one explicit source callable',mod)
                self.wraps_decorators[child]=decorator.args[0]
            if child.decorator_list and not (fdb_decorated or wraps_decorated) or annotations and not postponed:
                self.fail(child,'callback requires undecorated source signature or reviewed FDB/wraps decorator',mod)
            if fdb_decorated and (child.args.defaults or child.args.kwonlyargs or child.args.posonlyargs or child.args.vararg or child.args.kwarg):self.fail(child,'FDB callback requires fixed positional signature',mod)
            if not fdb_decorated:
                if wraps_decorated:
                    original_decorators=child.decorator_list;child.decorator_list=[]
                    try:self.prepare_callback_signature(child,sc)
                    finally:child.decorator_list=original_decorators
                else:self.prepare_callback_signature(child,sc)
            if fdb_decorated:
                if len(child.args.args) not in (1,2):self.fail(child,'FDB transactional callback requires transaction and at most one extra positional argument',mod)
                # Prevent using the raw callback descriptor as a first-class
                # decorated function, or calling it through an untracked alias.
                own=set(self.own_nodes(fn))
                for x in ast.walk(fn):
                    if isinstance(x,ast.Name) and x.id==child.name:
                        parent=self.parents.get(x)
                        if not (isinstance(x.ctx,ast.Load) and isinstance(parent,ast.Call) and parent.func is x and x in own):
                            self.fail(x,'FDB transactional callback may only be called directly in its declaring scope',mod)
                    if x is not child and isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) and x.name==child.name:self.fail(x,'FDB transactional callback rebound',mod)
                    if isinstance(x,ast.arg) and x.arg==child.name or isinstance(x,ast.ExceptHandler) and x.name==child.name:self.fail(x,'FDB transactional callback rebound',mod)
                sc.fdb_callbacks[child.name]=len(child.args.args);self.fdb_runtime=True;self.fdb_transaction_runtime=True;self.callback_calls.update((1,len(child.args.args)))
            if child.name in sc.globals:self.fail(child,'global callback rebinding not lowered',mod)
            target=self.label(mod,name+'.@callback:'+child.name+':'+str(child.lineno)+':'+str(child.col_offset))
            self.callbacks[child]=target;self.register_callback(target,child,sc,fdb_decorated=fdb_decorated)
            self.compile_function(mod,name+'.@callback:'+child.name,child,outer=sc,label=target)
        from .service_generators import generator_nodes, compile_body
        gen=compile_body(self,fn,sc) if generator_nodes(self,fn) else None
        body=None if gen else self.block(fn.body,sc);params,_,_,_=self.params(fn);args=[self.fresh('a') for _ in params]
        def init(i):
            if i==len(params):
                if gen:return [self.raw('gen_new:'+gen,['frame'])]
                return self.do('String',[(f:=self.fresh('flow'),'ServiceFlow',self.call(body,'frame'))],['Service.finish('+f+')'])
            return self.check(self.raw('put:'+params[i],['frame',args[i]]),'String',['frame',*args],lambda _:init(i+1))
        captures=['parent'] if outer is not None else []
        def make(frame):
            inner=init(0)
            if outer is not None:inner=self.check(self.raw('put:__so_parent',['frame','parent']),'String',['frame',*args],lambda _:inner)
            return self.do('String',[('frame','String',self.pure('String',frame))],inner)
        self.fn('String',['module',*captures,*args],self.check(self.raw('frame',['module']),'String',['module',*captures,*args],make),name=label or self.label(mod,name))
    def record_initializer(self,mod,cls):
        fields,defaults=mod.frozen_records[cls];params=mod.record_init_params.get(cls,fields)
        initvars=mod.record_initvars.get(cls,[])
        if params[len(params)-len(defaults):]!=list(defaults):self.fail(mod.tree,'dynamic record default ordering unavailable',mod)
        label=self.label(mod,cls+'.@record_init')
        sig=ast.parse('def __init__(subject,*positions,**keywords): pass').body[0]
        scope=Scope(mod,top=True)
        self.register_callback(label,sig,scope)
        fn=ast.FunctionDef(name='record_init',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=k) for k in params],vararg=None,kwonlyargs=[],kw_defaults=[],kwarg=None,defaults=list(defaults.values())),body=[],decorator_list=[])
        def bind(pos):
            cap=['frame','subject','keywords',pos]
            def make(values):
                live=list(dict.fromkeys(cap+values))
                def populate(names):
                    pairs=[v for k,f in zip(names,fields) for v in (k,values[params.index(f)])]
                    def done(_):
                        if '__post_init__' not in mod.classes[cls]:return [self.raw('none')]
                        args=[values[params.index(f)] for f in initvars]
                        return self.check(self.call(self.fn('String',['frame','subject',*args],self.invoke_post_init(mod,cls,'subject',['frame','subject',*args],args)),'frame','subject',*args),'String',[],lambda _:[self.raw('none')])
                    return self.check(self.raw('record_initialize:'+mod.name+'.'+cls,['frame','subject',*pairs]),'String',list(dict.fromkeys(['frame','subject',*values])),done)
                return self.eval_nodes([const(f) for f in fields],scope,'String',live,populate)
            return self.bind_packed_record(scope,fn,pos,'keywords',cap,make)
        self.fn('String',['frame','parent','subject','positions','keywords'],self.check(self.raw('list_from',['positions']),'String',['frame','subject','keywords'],bind),name=label)
        return label

    def compile_module(self,mod):
        if mod.name in self.compiled:return
        self.compiled.add(mod.name)
        self.phase("LOWER_MODULE", module=mod.name, modules_started=len(self.compiled), declarations=len(self.defs))
        if mod.value_library is None:
            for name,fn in mod.functions.items():
                if name=='__getattr__' and mod.deferred_module_hook:continue
                self.compile_function(mod,name,fn)
        for name,fn in mod.error_validators.items():self.compile_function(mod,name+'.@error_validate',fn)
        for name,fn in mod.error_field_helpers.items():self.compile_function(mod,name+'.@error_fields',fn)
        for cls,methods in mod.classes.items():
            for name,fn in methods.items():self.compile_function(mod,cls+'.'+name,fn,cls)
        for cls,methods in mod.classmethods.items():
            for name,fn in methods.items():self.compile_function(mod,cls+'.@classmethod:'+name,fn)
        for cls,methods in mod.static_methods.items():
            for name,fn in methods.items():self.compile_function(mod,cls+'.@staticmethod:'+name,fn)
        for cls,props in mod.properties.items():
            for name,fn in props.items():self.compile_function(mod,cls+'.@property:'+name,fn,cls)
        sc=Scope(mod,top=True,init=True)
        stmts=[];parents=[]
        for parent in mod.parents:
            dep=self.modules[parent];self.compile_module(dep)
            (parents if mod.name in self.early_parents else stmts).append(self.fn('ServiceFlow',['frame'],[self.call(self.label(dep,'@init'),'frame')]))
        for kind,node,_ in mod.initializers:
            if kind=='import':
                dep=self.modules[node];self.compile_module(dep)
                # Module init runs at the source import location, once.
                stmts.append(self.fn('ServiceFlow',['frame'],self.do('ServiceFlow',[(f:=self.fresh('init'),'ServiceFlow',self.call(self.label(dep,'@init'),'frame'))],[self.pure('ServiceFlow',f)])))
            elif kind=='enum_declare':
                cls,members=node
                nodes=[x for k,v in members.items() for x in (const(k),v)]
                stmts.append(self.fn('ServiceFlow',['frame'],self.eval_nodes(nodes,sc,'ServiceFlow',['frame'],lambda v:self.flow_action(self.raw('enum_declare:'+mod.name+'.'+cls,['frame',*v]),['frame',*v]))))
            elif kind=='class_constant':
                cls,name,value=node;expr=self.expr(value,sc);key=self.class_constant_key(mod,cls,name)
                stmts.append(self.fn('ServiceFlow',['frame'],self.check(self.call(expr,'frame'),'ServiceFlow',['frame'],lambda ref:self.flow_action(self.raw('putg:'+key,['frame',ref]),['frame',ref]))))
            elif kind=='record_field_metadata':
                cls,fields,defaults,factories,annotations=node
                # Build the field table in declaration order. Values are the
                # captured default references, not re-evaluated expressions.
                def missing():
                    n=const(None);n._so_dataclass_missing=True;return n
                nodes=[]
                for name in fields:
                    factory=factories.get(name)
                    default=defaults.get(name)
                    nodes.extend([const(name),default if default is not None and factory is None else missing()])
                    if factory is None:nodes.append(missing())
                    else:
                        ref=self.lookup_binding(factory,sc)
                        if self.static_callable_spec(ref) is not None:
                            factory._so_static_callable_ref=ref;nodes.append(factory)
                        else:
                            # Use the already lowered factory expression as a
                            # zero-argument callback, not a second implementation
                            # of construction. Named factories share identity;
                            # each lambda declaration owns a distinct callback.
                            marker=const(None)
                            marker._so_record_factory_descriptor=(mod.name,cls,name,factory,default)
                            nodes.append(marker)
                    nodes.append(const(annotations[name]))
                action=self.eval_nodes(nodes,sc,'ServiceFlow',['frame'],lambda v:self.flow_action(self.raw('record_fields_declare:'+mod.name+'.'+cls,['frame',*v]),['frame',*v]))
                stmts.append(self.fn('ServiceFlow',['frame'],action))
                if self.dynamic_record_constructors():
                    label=self.record_initializer(mod,cls)
                    flags=(2 if cls in mod.mutable_records else 1)+(4 if cls in mod.slotted_records else 0)+(8 if cls in mod.record_errors else 0)+(16 if cls in mod.record_initvars else 0)
                    def declare(cb):
                        cap=['frame',cb]
                        nodes=[const('__init__'),const(cls+'.__init__'),const(mod.name),const(None)]
                        return self.eval_nodes(nodes,sc,'ServiceFlow',cap,lambda vs:self.check(self.raw('callback_metadata',[cb,*vs]),'ServiceFlow',cap,lambda init:self.flow_action(self.raw('record_type_declare:'+str(flags)+':'+mod.name+'.'+cls,['frame',init]),['frame',init])))
                    stmts.append(self.fn('ServiceFlow',['frame'],self.check(self.raw('callback:'+label,['frame']),'ServiceFlow',['frame'],declare)))
            elif kind=='record_default':
                key,value=node
                expr=self.expr(value,sc)
                stmts.append(self.fn('ServiceFlow',['frame'],self.check(self.call(expr,'frame'),'ServiceFlow',['frame'],lambda ref:self.check(self.raw('record_default',[ref]),'ServiceFlow',['frame'],lambda val:self.flow_action(self.raw('putg:'+mod.name+'.'+key,['frame',val]),['frame',val])))))
            elif kind=='snapshot':
                dep,member,alias=node
                stmts.append(self.fn('ServiceFlow',['frame'],self.check(self.raw('getg:'+dep+'.'+member,['frame']),'ServiceFlow',['frame'],lambda value:self.flow_action(self.raw('putg:'+mod.name+'.'+alias,['frame',value]),['frame',value]))))
            else:stmts.append(self.stmt(node,sc))
        chain=[self.pure('ServiceFlow','SFNormal{}')]
        for stmt in reversed(stmts):
            chain=self.flow_then(self.call(stmt,'frame'),['frame'],chain)
        body=self.fn('ServiceFlow',['frame'],chain)
        from .service_dynamic_imports import initializer
        init=self.check(self.raw('init:'+mod.name,['frame']),'ServiceFlow',['frame'],lambda flag:self.truth(flag,'ServiceFlow',['frame'],initializer(self,mod,body),[self.pure('ServiceFlow','SFNormal{}')]))
        for parent in reversed(parents):
            init=self.flow_then(self.call(parent,'frame'),['frame'],init)
        self.fn('ServiceFlow',['frame'],init,name=self.label(mod,'@init'))
    def compile(self,*,cases=(),probe_source=None,entry=False,service_entry=False):
        if self.named_module_probe and (entry or service_entry or cases or probe_source is not None):
            raise ValueError("named module probe cannot be executed as an entry or fixture")
        if service_entry and (entry or cases or probe_source is not None):
            raise ValueError("service entry cannot be combined with probes")
        self.service_entry=service_entry
        if self.without_temporal and not service_entry:raise ValueError('Temporal exclusion only for service entry')
        mod=self.module
        if probe_source is not None:
            # A test module with explicit fixture functions. Its production
            # dependencies are the original declarations in the same module.
            tree=ast.parse(probe_source)
            self.parents.update({c:n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)})
            for n in tree.body:
                if not isinstance(n,ast.FunctionDef) or n.name in mod.bindings:self.fail(n,'invalid probe declaration',mod)
                self.signature(n,mod);mod.functions[n.name]=n;mod.bindings.add(n.name)
        from .service_dynamic_imports import prelink, emit as emit_imports
        self.phase("PRELINK_BEGIN", modules=len(self.modules))
        prelink(self)
        self.phase("PRELINK_END", modules=len(self.modules))
        # Existing exception wire tags are unqualified. Never conflate two
        # distinct source classes with the same name across a linked closure.
        errors={}
        for m in self.modules.values():
            for name in m.errors:
                if name in errors:self.fail(m.tree,'duplicate source exception identity '+name,m)
                errors[name]=m.errors[name]
        from .service_generators import enabled, emit_runtime
        self.generator_runtime=enabled(self)
        self.compile_module(mod)
        for name in sorted(self.lazy_modules):self.compile_module(self.modules[name])
        actions=[];sc=Scope(mod,top=True)
        for case in cases:
            name,args=case[:2];kwargs=case[2] if len(case)==3 else {}
            n=ast.Call(func=mkname(name),args=[literal_ast(v) for v in args],keywords=[ast.keyword(arg=k,value=literal_ast(v)) for k,v in kwargs.items()]);actions.append(self.expr(n,sc))
        if entry or service_entry:
            if 'main' not in mod.functions:self.fail(mod.tree,'entry main not defined',mod)
            actions.append(self.expr(ast.Call(func=mkname('main'),args=[],keywords=[]),sc))
        self.phase("RUNTIME_EMIT_BEGIN", declarations=len(self.defs))
        emit_runtime(self)
        emit_imports(self)
        self.emit_callback_runtime()
        self.emit_signal_runtime()
        if getattr(self,'sort_runtime',False):self.defs.append(Path(__file__).with_name('service_sort.bend').read_text(encoding='utf8'))
        self.emit_thread_runtime()
        if self.join_runtime:self.defs.append(JOIN_RUNTIME)
        if self.queue_poll_runtime:self.defs.append(QUEUE_POLL_RUNTIME)
        if self.ws_runtime:
            self.defs.append(WS_RUNTIME.replace("def SOWs.connection(+conn:","def SOWs.websocket_connection(+conn:") if self.http_runtime else WS_RUNTIME)
        if self.http_runtime:
            http=Path(__file__).with_name("service_http.bend").read_text(encoding="utf8")
            if self.http_linked_runtime:
                http=http.replace("      SOHttp.connection(conn)","      SOHttpLinked.route(conn)",1)
                linked=Path(__file__).with_name("service_http_linked.bend").read_text(encoding="utf8")
                if getattr(self,'signal_runtime',False):
                    linked=linked.replace('SOWs.poll("ws_accept_poll",server)','SOSignal.accept_poll(server,context)',1)
                self.defs.append(linked)
            self.defs.append(http)
        if self.fdb_runtime:self.defs.append(FDB_RUNTIME)
        if self.fdb_transaction_runtime:
            self.defs.append(Path(__file__).with_name("service_fdb_transaction.bend").read_text(encoding="utf8"))
            if 2 in self.callback_calls:self.defs.append(Path(__file__).with_name("service_fdb_transaction2.bend").read_text(encoding="utf8"))
        if self.wait_runtime:self.defs.append(WAIT_RUNTIME)
        lines=['do IO<Unit>:','  +frame : String <- Service.raw("frame","")','  init : ServiceFlow <- '+self.call(self.label(mod,'@init'),'frame'),'  Service.finish_init(init)']
        if service_entry:
            self.defs.append(SERVICE_ENTRY_RUNTIME)
            if self.without_temporal:
                lines[1:1]=['  guard : String <- Service.raw("temporal_disabled_guard","")','  Service.finish_entry(guard)']
            if getattr(mod,'system_exit_guard',False):
                lines.extend(['  result : String <- '+self.call(actions[0],'frame'),'  status : String <- Service.raw("script_exit",result)','  Service.finish_entry(status)'])
            else:lines.extend(['  result : String <- '+self.call(actions[0],'frame'),'  Service.finish_entry(result)'])
        else:
            for action in actions:
                v=self.fresh('probe');lines.extend(['  +'+v+' : String <- '+self.call(action,'frame'),'  Service.probe('+v+')','  '+self.fresh('collected')+' : String <- Service.raw("collect_quiescent",frame)'])
            lines.append('  IO.pure(Unit,Unit{})')
        self.defs.append('def main() -> IO(Unit):\n'+'\n'.join('  '+s for s in lines))
        extra=''
        if self.integer_runtime:
            from .integers import BIGINT_BEND
            from .production_integer import RUNTIME as INT_RUNTIME
            # Reuse the certified parser and exact signed arithmetic, not a new numeric implementation.
            parse=INT_RUNTIME[INT_RUNTIME.index('def ProdInt.digit('):INT_RUNTIME.index('def ProdInt.environment(')]
            # Widen only the service copy; standalone production integer ABI remains certified at 128 digits.
            limit = 'Nat.is_le(String.length(text),128n)'
            if parse.count(limit) != 1:
                raise RuntimeError('service integer parser domain anchor changed')
            parse = parse.replace(limit, f'Nat.is_le(String.length(text),{SERVICE_MAX_INT_DIGITS}n)')
            bridge=Path(__file__).with_name('service_integer.bend').read_text(encoding='utf8')
            integer=BIGINT_BEND
            if self.stateful_decimal and not self.value_library:
                from .service_value_link import decimal_declarations
                integer=decimal_declarations()
                bridge+='\n'+Path(__file__).with_name('service_value_link.bend').read_text(encoding='utf8')
            if self.value_library:
                from .service_value_link import library_declarations
                _,value_code=self.value_library
                integer=library_declarations(value_code)
                bridge+='\n'+Path(__file__).with_name('service_value_link.bend').read_text(encoding='utf8')
            if self.stateful_decimal:
                bridge=bridge.replace('    case SCon{Chr{115},SNil{}}:', '    case SCon{Chr{100},SNil{}}:\n      SODec.read_parts(ref)\n    case SCon{Chr{115},SNil{}}:',1)
                bridge=bridge.replace('    case DStr{s}:\n      Service.raw("text",s)', '    case DDecimal{c,e}:\n      SODec.write_parts(c,e)\n    case DStr{s}:\n      Service.raw("text",s)',1)
                bridge+='\n'+Path(__file__).with_name('service_decimal_link.bend').read_text(encoding='utf8')
            if getattr(self,'power_runtime',False):bridge+='\n'+Path(__file__).with_name('service_power.bend').read_text(encoding='utf8')
            extra=integer+'\n'+parse+'\n'+bridge
        code=RUNTIME+'\n'+extra+'\n'+'\n\n'.join(self.defs)+'\n'
        self.phase('LOWER_END', declarations=len(self.defs), characters=len(code))
        if service_entry and (self.ws_runtime and not self.fdb_runtime or self.fdb_transaction_runtime):
            from .service_continuation_gc import instrument
            self.phase('GC_ANALYSIS_BEGIN', characters=len(code))
            code=instrument(code)
            self.phase('GC_ANALYSIS_END', characters=len(code))
        self.phase('DECLARATION_ORDER_BEGIN', characters=len(code))
        code=reorder_bend_declarations(code)
        self.phase('DECLARATION_ORDER_END', characters=len(code))
        if self.share_helpers:
            from .continuation_interning import intern
            self.phase('CONTINUATION_INTERN_BEGIN', characters=len(code))
            code,self.helper_sharing=intern(code)
            self.phase('CONTINUATION_INTERN_END', **self.helper_sharing)
        return code


def translate_module(source,filename,*,cases=(),probe_source=None):return Compiler(source,filename).compile(cases=cases,probe_source=probe_source)
