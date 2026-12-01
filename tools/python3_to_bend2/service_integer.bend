# Shared object handles remain in native store; exact integer work uses PyInt.
# Noninteger operations are delegated to the original object primitive.
def SOInt.read(+ref: String) -> IO(PyInt):
  do IO<PyInt>:
    s : String <- Service.raw("inttext",ref)
    ProdInt.required(ProdInt.parse(s))

def SOInt.write(n: PyInt) -> IO(String):
  Service.raw("integer",PyInt.show(n))

def SOInt.boolean(flag: Bool) -> IO(String):
  match flag:
    case True{}:
      Service.raw("true","")
    case False{}:
      Service.raw("false","")

def SOInt.neg_do(flag: Bool,+ref: String) -> IO(String):
  match flag:
    case True{}:
      do IO<String>:
        n : PyInt <- SOInt.read(ref)
        SOInt.write(PyInt.neg(n))
    case False{}:
      Service.raw("neg",ref)

def SOInt.neg(+ref: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("intpair",ref)
    b : Bool <- Service.flag(flag)
    SOInt.neg_do(b,ref)

def SOInt.div_checked(zero: Bool,op: U32,a: PyInt,b: PyInt) -> IO(String):
  match zero op:
    case True{} _:
      do IO<String>:
        msg : String <- Service.raw("text","integer division or modulo by zero")
        Service.raw("error:ZeroDivisionError",msg)
    case False{} 3:
      SOInt.write(PyInt.floordiv(a,b))
    case False{} _:
      SOInt.write(PyInt.mod(a,b))

def SOInt.choose(flag: Bool,a: String,b: String) -> IO(String):
  match flag:
    case True{}:
      IO.pure(String,a)
    case False{}:
      IO.pure(String,b)

def SOInt.operation(op: U32,+a: PyInt,+b: PyInt,ar: String,br: String) -> IO(String):
  match op:
    case 0:
      SOInt.write(PyInt.add(a,b))
    case 1:
      SOInt.write(PyInt.sub(a,b))
    case 2:
      SOInt.write(PyInt.mul(a,b))
    case 3:
      SOInt.div_checked(PyInt.is_eq(b,PyPos{[]}),3,a,b)
    case 4:
      SOInt.div_checked(PyInt.is_eq(b,PyPos{[]}),4,a,b)
    case 5:
      SOInt.boolean(PyInt.is_lt(a,b))
    case 6:
      SOInt.boolean(PyInt.is_le(a,b))
    case 7:
      SOInt.boolean(PyInt.is_gt(a,b))
    case 8:
      SOInt.boolean(PyInt.is_ge(a,b))
    case 9:
      SOInt.choose(PyInt.is_ge(a,b),ar,br)
    case _:
      SOInt.choose(PyInt.is_le(a,b),ar,br)

def SOInt.binary_do(flag: Bool,op: U32,+cmd: String,+a: String,+b: String) -> IO(String):
  match flag:
    case True{}:
      do IO<String>:
        x : PyInt <- SOInt.read(a)
        y : PyInt <- SOInt.read(b)
        SOInt.operation(op,x,y,a,b)
    case False{}:
      Service.raw(cmd,a ++ "," ++ b)

def SOInt.binary(op: U32,+cmd: String,+a: String,+b: String) -> IO(String):
  do IO<String>:
    f : String <- Service.raw("intpair",a ++ "," ++ b)
    yes : Bool <- Service.flag(f)
    SOInt.binary_do(yes,op,cmd,a,b)
