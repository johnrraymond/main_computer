# The Python transactional decorator is a source callback plus an SDK retry
# protocol, not an independent accounting implementation. Keep the same FDB
# transaction across on_error; publish the callback result only after commit.
def SOFdb.await(+future: String) -> IO(String):
  SOFdb.await_choose(Service.is_error(future),future)

def SOFdb.await_choose(bad: Bool,future: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,future)
    case False{}:
      SOFdb.wait(future)

@unsafe def SOFdb.transaction_run(+context: String,+cb: String,+tr: String) -> IO(String):
  do IO<String>:
    +result : String <- SOCallback.call1(context,cb,tr)
    SOFdb.callback_done(Service.is_error(result),context,cb,tr,result)

@unsafe def SOFdb.callback_done(bad: Bool,+context: String,+cb: String,+tr: String,+result: String) -> IO(String):
  match bad:
    case True{}:
      SOFdb.retry(context,cb,tr,result)
    case False{}:
      do IO<String>:
        future : String <- Service.raw("fdb_commit",tr)
        +committed : String <- SOFdb.await(future)
        SOFdb.commit_done(Service.is_error(committed),context,cb,tr,result,committed)

@unsafe def SOFdb.commit_done(bad: Bool,context: String,cb: String,tr: String,result: String,committed: String) -> IO(String):
  match bad:
    case True{}:
      SOFdb.retry(context,cb,tr,committed)
    case False{}:
      IO.pure(String,result)

@unsafe def SOFdb.retry(+context: String,+cb: String,+tr: String,+error: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("is_fdb_error",error)
    yes : Bool <- Service.flag(flag)
    SOFdb.retry_decide(yes,context,cb,tr,error)

@unsafe def SOFdb.retry_decide(retry: Bool,+context: String,+cb: String,+tr: String,+error: String) -> IO(String):
  match retry:
    case False{}:
      IO.pure(String,error)
    case True{}:
      do IO<String>:
        code : String <- Service.raw("fdb_error_code",error)
        future : String <- Service.raw("fdb_on_error",tr ++ "," ++ code)
        +ready : String <- SOFdb.await(future)
        SOFdb.retry_done(Service.is_error(ready),context,cb,tr,ready)

@unsafe def SOFdb.retry_done(bad: Bool,context: String,cb: String,tr: String,ready: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,ready)
    case False{}:
      SOFdb.transaction_run(context,cb,tr)

@unsafe def SOFdb.transaction_start(context: String,cb: String,+tr: String) -> IO(String):
  SOFdb.transaction_start_choose(Service.is_error(tr),context,cb,tr)

@unsafe def SOFdb.transaction_start_choose(bad: Bool,context: String,cb: String,tr: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,tr)
    case False{}:
      SOFdb.transaction_run(context,cb,tr)

@unsafe def SOFdb.invoke_database(context: String,cb: String,db: String) -> IO(String):
  do IO<String>:
    tr : String <- Service.raw("fdb_transaction",db)
    SOFdb.transaction_start(context,cb,tr)

# An explicitly supplied transaction joins the caller's transaction. Do not
# commit or retry it independently. The owner remains responsible for both.
@unsafe def SOFdb.invoke_choose(database: Bool,context: String,cb: String,+receiver: String) -> IO(String):
  match database:
    case True{}:
      SOFdb.invoke_database(context,cb,receiver)
    case False{}:
      do IO<String>:
        +flag : String <- Service.raw("fdb_require_transaction",receiver)
        SOFdb.invoke_existing(Service.is_error(flag),context,cb,receiver,flag)

@unsafe def SOFdb.invoke_existing(bad: Bool,context: String,cb: String,tr: String,flag: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,flag)
    case False{}:
      SOCallback.call1(context,cb,tr)

@unsafe def SOFdb.invoke(+context: String,+cb: String,+receiver: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("is_fdb_database",receiver)
    database : Bool <- Service.flag(flag)
    SOFdb.invoke_choose(database,context,cb,receiver)
