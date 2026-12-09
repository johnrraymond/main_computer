# Source callbacks compute keys exactly once, in source iteration order.
# Native sorting operates on key handles only and always restores the target.
@unsafe def SOSort.collect(+module: String,+cb: String,+iterator: String,+keys: String) -> IO(String):
  do IO<String>:
    +item : String <- Service.raw("next",iterator)
    SOSort.next_item(Service.is_end(item),Service.is_error(item),module,cb,iterator,keys,item)

@unsafe def SOSort.next_item(done: Bool,bad: Bool,module: String,cb: String,iterator: String,keys: String,item: String) -> IO(String):
  match done bad:
    case True{} _:
      IO.pure(String,keys)
    case False{} True{}:
      IO.pure(String,item)
    case False{} False{}:
      do IO<String>:
        +key : String <- SOCallback.call1(module,cb,item)
        SOSort.got_key(Service.is_error(key),module,cb,iterator,keys,key)

@unsafe def SOSort.got_key(bad: Bool,module: String,cb: String,iterator: String,+keys: String,key: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,key)
    case False{}:
      do IO<String>:
        +result : String <- Service.raw("append",keys ++ "," ++ key)
        SOSort.appended(Service.is_error(result),module,cb,iterator,keys,result)

@unsafe def SOSort.appended(bad: Bool,module: String,cb: String,iterator: String,keys: String,result: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,result)
    case False{}:
      SOSort.collect(module,cb,iterator,keys)

def SOSort.keys(no_key: Bool,module: String,cb: String,snapshot: String) -> IO(String):
  match no_key:
    case True{}:
      IO.pure(String,snapshot)
    case False{}:
      do IO<String>:
        iterator : String <- Service.raw("iter",snapshot)
        keys : String <- Service.raw("list","")
        SOSort.collect(module,cb,iterator,keys)

def SOSort.started(bad: Bool,module: String,seq: String,+cb: String,reverse: String,inplace: String,+snapshot: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,snapshot)
    case False{}:
      do IO<String>:
        flag : String <- Service.raw("isnone",cb)
        no_key : Bool <- Service.flag(flag)
        keys : String <- SOSort.keys(no_key,module,cb,snapshot)
        Service.raw("sort_finish",seq ++ "," ++ snapshot ++ "," ++ keys ++ "," ++ reverse ++ "," ++ inplace)

def SOSort.run(module: String,+seq: String,cb: String,+reverse: String,+inplace: String) -> IO(String):
  do IO<String>:
    +snapshot : String <- Service.raw("sort_begin",seq ++ "," ++ reverse ++ "," ++ inplace)
    SOSort.started(Service.is_error(snapshot),module,seq,cb,reverse,inplace,snapshot)
