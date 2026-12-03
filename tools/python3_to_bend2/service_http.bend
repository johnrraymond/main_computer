def SOHttp.route(is_http: Bool,conn: String) -> IO(String):
  match is_http:
    case True{}:
      SOHttp.connection(conn)
    case False{}:
      SOWs.websocket_connection(conn)

def SOWs.connection(+conn: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("http_mode",conn)
    is_http : Bool <- Service.flag(flag)
    SOHttp.route(is_http,conn)

def SOHttp.connection(+conn: String) -> IO(String):
  do IO<String>:
    +request : String <- SOWs.poll("http_request_poll",conn)
    SOHttp.request_ready(Service.is_error(request),conn,request)

def SOHttp.request_ready(bad: Bool,+conn: String,request: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,request)
    case False{}:
      do IO<String>:
        cb : String <- Service.raw("ws_http_handler",conn)
        context : String <- Service.raw("ws_context",conn)
        +reply : String <- SOCallback.call2(context,cb,conn,request)
        SOHttp.finish(Service.is_error(reply),conn,reply)

def SOHttp.finish(bad: Bool,+conn: String,+reply: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,reply)
    case False{}:
      do IO<String>:
        +next : String <- Service.raw("http_finish",conn ++ "," ++ reply)
        SOHttp.next(Service.is_error(next),conn,next)

def SOHttp.next(bad: Bool,+conn: String,+next: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,next)
    case False{}:
      do IO<String>:
        flag : Bool <- Service.flag(next)
        SOHttp.repeat(flag,conn)

def SOHttp.repeat(keep: Bool,conn: String) -> IO(String):
  match keep:
    case True{}:
      SOHttp.connection(conn)
    case False{}:
      Service.raw("none","")
