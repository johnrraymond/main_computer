# Bounded integer exponentiation using the existing exact integer runtime.
@unsafe def SOInt.pow_go(+a: PyInt,+b: PyInt) -> PyInt:
  SOInt.pow_step(PyInt.is_eq(b,PyPos{[]}),a,b)

@unsafe def SOInt.pow_step(zero: Bool,+a: PyInt,b: PyInt) -> PyInt:
  match zero:
    case True{}:
      PyPos{[1]}
    case False{}:
      PyInt.mul(a,SOInt.pow_go(a,PyInt.sub(b,PyPos{[1]})))

def SOInt.pow_checked(bad: Bool,a: String,+b: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,b)
    case False{}:
      do IO<String>:
        x : PyInt <- SOInt.read(a)
        y : PyInt <- SOInt.read(b)
        SOInt.write(SOInt.pow_go(x,y))

def SOInt.power(+a: String,b: String) -> IO(String):
  do IO<String>:
    +checked : String <- Service.raw("pow_domain",a ++ "," ++ b)
    SOInt.pow_checked(Service.is_error(checked),a,checked)
