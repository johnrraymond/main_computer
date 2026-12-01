# Scalar-only boundary. Decimal and other immutable intermediate values stay
# inside the existing value compiler's generated definitions.
def SOValue.read_kind(kind: String,+ref: String) -> IO(DValue):
  match kind:
    case SCon{Chr{110},SNil{}}:
      IO.pure(DValue,DNone{})
    case SCon{Chr{98},SNil{}}:
      do IO<DValue>:
        b : Bool <- Service.flag(ref)
        IO.pure(DValue,DBool{b})
    case SCon{Chr{105},SNil{}}:
      do IO<DValue>:
        n : PyInt <- SOInt.read(ref)
        IO.pure(DValue,DInt{n})
    case SCon{Chr{115},SNil{}}:
      do IO<DValue>:
        s : String <- Service.raw("scalar_text",ref)
        IO.pure(DValue,DStr{s})
    case _:
      IO.die(DValue,1,"invalid scalar library ABI kind")

def SOValue.read(+ref: String) -> IO(DValue):
  do IO<DValue>:
    k : String <- Service.raw("scalar_kind",ref)
    SOValue.read_kind(k,ref)

def SOValue.write(v: DValue) -> IO(String):
  match v:
    case DNone{}:
      Service.raw("none","")
    case DInt{n}:
      SOInt.write(n)
    case DBool{b}:
      SOInt.boolean(b)
    case DStr{s}:
      Service.raw("text",s)
    case _:
      IO.die(String,1,"value library returned outside scalar ABI")

def SOValue.error(domain: Bool,kind: String,message: String) -> IO(String):
  match domain:
    case True{}:
      IO.die(String,1,message)
    case False{}:
      do IO<String>:
        m : String <- Service.raw("text",message)
        Service.raw("error:" ++ kind,m)

def SOValue.finish(r: DResult) -> IO(String):
  match r:
    case DOk{v}:
      SOValue.write(v)
    case DErr{+kind,message}:
      SOValue.error(String.eq(kind,"NativeDomainError"),kind,message)
