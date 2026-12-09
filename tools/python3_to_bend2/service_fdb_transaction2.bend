# Fixed two-positional-argument transactional callback ABI; extra is retained across retries.
@unsafe def SOFdb.transaction_run2(+context: String,+cb: String,+tr: String,+extra: String) -> IO(String):
  do IO<String>:
    +result : String <- SOCallback.call2(context,cb,tr,extra)
    SOFdb.callback_done2(Service.is_error(result),context,cb,tr,result,extra)

@unsafe def SOFdb.callback_done2(bad: Bool,+context: String,+cb: String,+tr: String,+result: String,+extra: String) -> IO(String):
  match bad:
    case True{}:
      SOFdb.retry2(context,cb,tr,result,extra)
    case False{}:
      do IO<String>:
        future : String <- Service.raw("fdb_commit",tr)
        +committed : String <- SOFdb.await(future)
        SOFdb.commit_done2(Service.is_error(committed),context,cb,tr,result,committed,extra)

@unsafe def SOFdb.commit_done2(bad: Bool,context: String,cb: String,tr: String,result: String,committed: String,+extra: String) -> IO(String):
  match bad:
    case True{}:
      SOFdb.retry2(context,cb,tr,committed,extra)
    case False{}:
      IO.pure(String,result)

@unsafe def SOFdb.retry2(+context: String,+cb: String,+tr: String,+error: String,+extra: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("is_fdb_error",error)
    yes : Bool <- Service.flag(flag)
    SOFdb.retry_decide2(yes,context,cb,tr,error,extra)

@unsafe def SOFdb.retry_decide2(retry: Bool,+context: String,+cb: String,+tr: String,+error: String,+extra: String) -> IO(String):
  match retry:
    case False{}:
      IO.pure(String,error)
    case True{}:
      do IO<String>:
        code : String <- Service.raw("fdb_error_code",error)
        future : String <- Service.raw("fdb_on_error",tr ++ "," ++ code)
        +ready : String <- SOFdb.await(future)
        SOFdb.retry_done2(Service.is_error(ready),context,cb,tr,ready,extra)

@unsafe def SOFdb.retry_done2(bad: Bool,context: String,cb: String,tr: String,ready: String,+extra: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,ready)
    case False{}:
      SOFdb.transaction_run2(context,cb,tr,extra)

@unsafe def SOFdb.transaction_start2(context: String,cb: String,+tr: String,+extra: String) -> IO(String):
  SOFdb.transaction_start_choose2(Service.is_error(tr),context,cb,tr,extra)

@unsafe def SOFdb.transaction_start_choose2(bad: Bool,context: String,cb: String,tr: String,+extra: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,tr)
    case False{}:
      SOFdb.transaction_run2(context,cb,tr,extra)

@unsafe def SOFdb.invoke_database2(context: String,cb: String,db: String,+extra: String) -> IO(String):
  do IO<String>:
    tr : String <- Service.raw("fdb_transaction",db)
    SOFdb.transaction_start2(context,cb,tr,extra)

# An explicitly supplied transaction joins the caller's transaction. Do not
# commit or retry it independently. The owner remains responsible for both.
@unsafe def SOFdb.invoke_choose2(database: Bool,context: String,cb: String,+receiver: String,+extra: String) -> IO(String):
  match database:
    case True{}:
      SOFdb.invoke_database2(context,cb,receiver,extra)
    case False{}:
      do IO<String>:
        +flag : String <- Service.raw("fdb_require_transaction",receiver)
        SOFdb.invoke_existing2(Service.is_error(flag),context,cb,receiver,flag,extra)

@unsafe def SOFdb.invoke_existing2(bad: Bool,context: String,cb: String,tr: String,flag: String,+extra: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,flag)
    case False{}:
      SOCallback.call2(context,cb,tr,extra)

@unsafe def SOFdb.invoke2(+context: String,+cb: String,+receiver: String,+extra: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("is_fdb_database",receiver)
    database : Bool <- Service.flag(flag)
    SOFdb.invoke_choose2(database,context,cb,receiver,extra)
