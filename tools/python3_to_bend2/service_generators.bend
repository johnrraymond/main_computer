def SOGenerator.release(end: Bool,gen: String,result: String) -> IO(String):
  match end:
    case True{}:
      Service.raw("gen_end",gen)
    case False{}:
      Service.raw("gen_leave",gen ++ "," ++ result)

def SOGenerator.next_value(it: String,default: String,has_default: Bool) -> IO(String):
  do IO<String>:
    +item : String <- SOGenerator.next(it)
    SOGenerator.next_result(Service.is_end(item),item,default,has_default)

def SOGenerator.next_result(end: Bool,item: String,default: String,has_default: Bool) -> IO(String):
  match end:
    case False{}:
      IO.pure(String,item)
    case True{}:
      match has_default:
        case True{}:
          IO.pure(String,default)
        case False{}:
          do IO<String>:
            msg : String <- Service.raw("text","")
            Service.raw("error:StopIteration",msg)

def SOGenerator.collect(+it: String,+out: String) -> IO(String):
  do IO<String>:
    +item : String <- SOGenerator.next(it)
    SOGenerator.collect_end(Service.is_end(item),it,out,item)

def SOGenerator.collect_end(end: Bool,it: String,out: String,+item: String) -> IO(String):
  match end:
    case True{}:
      IO.pure(String,out)
    case False{}:
      SOGenerator.collect_item(Service.is_error(item),it,out,item)

def SOGenerator.collect_item(bad: Bool,+it: String,+out: String,item: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,item)
    case False{}:
      do IO<String>:
        +r : String <- Service.raw("append",out ++ "," ++ item)
        SOGenerator.collect_added(Service.is_error(r),it,out,r)

def SOGenerator.collect_added(bad: Bool,it: String,out: String,r: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,r)
    case False{}:
      SOGenerator.collect(it,out)

def SOGenerator.materialize_iter(+it: String) -> IO(String):
  do IO<String>:
    out : String <- Service.raw("list","")
    SOGenerator.collect(it,out)

def SOGenerator.materialize_decide(bad: Bool,it: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,it)
    case False{}:
      SOGenerator.materialize_iter(it)

def SOGenerator.materialize(value: String) -> IO(String):
  do IO<String>:
    +it : String <- Service.raw("iter",value)
    SOGenerator.materialize_decide(Service.is_error(it),it)

def SOGenerator.sum_loop(+it: String,+total: String) -> IO(String):
  do IO<String>:
    +item : String <- SOGenerator.next(it)
    SOGenerator.sum_end(Service.is_end(item),it,total,item)

def SOGenerator.sum_end(end: Bool,it: String,total: String,+item: String) -> IO(String):
  match end:
    case True{}:
      IO.pure(String,total)
    case False{}:
      SOGenerator.sum_item(Service.is_error(item),it,total,item)

def SOGenerator.sum_item(bad: Bool,+it: String,total: String,item: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,item)
    case False{}:
      do IO<String>:
        +r : String <- SOGenerator.add(total,item)
        SOGenerator.sum_added(Service.is_error(r),it,r)

def SOGenerator.sum_added(bad: Bool,it: String,r: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,r)
    case False{}:
      SOGenerator.sum_loop(it,r)

def SOGenerator.quantify(+it: String,+all: Bool) -> IO(String):
  do IO<String>:
    +item : String <- SOGenerator.next(it)
    SOGenerator.quant_end(Service.is_end(item),it,all,item)

def SOGenerator.quant_end(end: Bool,it: String,all: Bool,+item: String) -> IO(String):
  match end:
    case True{}:
      SOGenerator.boolean(all)
    case False{}:
      SOGenerator.quant_item(Service.is_error(item),it,all,item)

def SOGenerator.quant_item(bad: Bool,+it: String,+all: Bool,item: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,item)
    case False{}:
      do IO<String>:
        yes : Bool <- Service.truth(item)
        SOGenerator.quant_test(yes,all,it)

def SOGenerator.quant_test(yes: Bool,all: Bool,it: String) -> IO(String):
  match yes:
    case True{}:
      match all:
        case True{}:
          SOGenerator.quantify(it,True{})
        case False{}:
          Service.raw("true","")
    case False{}:
      match all:
        case True{}:
          Service.raw("false","")
        case False{}:
          SOGenerator.quantify(it,False{})

def SOGenerator.boolean(value: Bool) -> IO(String):
  match value:
    case True{}:
      Service.raw("true","")
    case False{}:
      Service.raw("false","")
