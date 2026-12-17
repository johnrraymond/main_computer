# Source-owned socketserver lifecycle; native wire only owns resource ceiling.
# Admission runs in the accept task. The stdlib superclass is the only path
# that starts the connection task. The existing worker retirement owns GC.
def SOHttpLinked.accept_loop(+server: String,+context: String) -> IO(String):
  do IO<String>:
    +conn : String <- SOWs.poll("ws_accept_poll",server)
    SOHttpLinked.accept_ready(Service.is_error(conn),server,context,conn)

def SOHttpLinked.accept_ready(bad: Bool,+server: String,+context: String,+conn: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,conn)
    case False{}:
      do IO<String>:
        absent : String <- Service.raw("isnone",conn)
        stop : Bool <- Service.flag(absent)
        SOHttpLinked.accept_dispatch(stop,server,context,conn)

def SOHttpLinked.accept_dispatch(stop: Bool,+server: String,+context: String,+conn: String) -> IO(String):
  match stop:
    case True{}:
      do IO<String>:
        flag : String <- Service.raw("http_raw_mode",server)
        raw : Bool <- Service.flag(flag)
        SOHttpLinked.drain(raw,server)
    case False{}:
      do IO<String>:
        cb : String <- Service.raw("ws_handler",conn)
        peer : String <- Service.raw("http_peer",conn)
        +result : String <- SOCallback.call2(context,cb,conn,peer)
        +finished : String <- SOHttpLinked.admit_finish(Service.is_error(result),conn)
        SOHttpLinked.accept_continue(Service.is_error(finished),server,context,finished)

def SOHttpLinked.accept_continue(bad: Bool,server: String,context: String,finished: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,finished)
    case False{}:
      SOHttpLinked.accept_loop(server,context)

def SOHttpLinked.admit_finish(bad: Bool,conn: String) -> IO(String):
  match bad:
    case True{}:
      Service.raw("http_socket_close",conn)
    case False{}:
      Service.raw("http_admission_finish",conn)

@unsafe def SOHttpLinked.spawn(+conn: String) -> IO(String):
  do IO<String>:
    +active : String <- Service.raw("ws_task_begin",conn)
    SOHttpLinked.spawn_ready(Service.is_error(active),conn,active)

@unsafe def SOHttpLinked.spawn_ready(bad: Bool,conn: String,active: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,active)
    case False{}:
      do IO<String>:
        IO.spawn(Unit,SOWs.connection_task(conn))
        Service.raw("none","")

def SOHttpLinked.route(+conn: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("http_linked_mode",conn)
    linked : Bool <- Service.flag(flag)
    SOHttpLinked.route_kind(linked,conn)

def SOHttpLinked.route_kind(linked: Bool,+conn: String) -> IO(String):
  match linked:
    case True{}:
      do IO<String>:
        cb : String <- Service.raw("ws_http_handler",conn)
        context : String <- Service.raw("ws_context",conn)
        peer : String <- Service.raw("http_peer",conn)
        SOCallback.call2(context,cb,conn,peer)
    case False{}:
      SOHttp.connection(conn)


def SOHttpLinked.drain(raw: Bool,server: String) -> IO(String):
  match raw:
    case True{}:
      Service.raw("none","")
    case False{}:
      SOWs.poll("ws_drain_poll",server)
