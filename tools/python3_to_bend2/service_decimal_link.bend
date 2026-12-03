# Service Decimal objects share the existing exact, finite DC arithmetic.
# Coefficient and exponent cross the ABI as exact integer handles. No floats.
def SODec.read_parts(+ref: String) -> IO(DValue):
  do IO<DValue>:
    cr : String <- Service.raw("decimal_coefficient",ref)
    er : String <- Service.raw("decimal_exponent",ref)
    c : PyInt <- SOInt.read(cr)
    e : PyInt <- SOInt.read(er)
    IO.pure(DValue,DDecimal{c,e})

def SODec.write_parts(c: PyInt,e: PyInt) -> IO(String):
  do IO<String>:
    cr : String <- SOInt.write(c)
    er : String <- SOInt.write(e)
    Service.raw("decimal_new",cr ++ "," ++ er)

def SODec.construct_checked(bad: Bool,ref: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,ref)
    case False{}:
      do IO<String>:
        v : DValue <- SOValue.read(ref)
        SOValue.finish(DC.construct(v))

def SODec.construct(ref: String) -> IO(String):
  do IO<String>:
    +checked : String <- Service.raw("decimal_input",ref)
    SODec.construct_checked(Service.is_error(checked),checked)

# Compare only when either operand is a Decimal. Preserve the legacy exact
# integer implementation for all other operands (including container methods).
def SODec.compare_do(decimal: Bool,op: U32,cmd: String,a: String,b: String) -> IO(String):
  match decimal:
    case True{}:
      do IO<String>:
        av : DValue <- SOValue.read(a)
        bv : DValue <- SOValue.read(b)
        SOValue.finish(DC.compare(op,av,bv))
    case False{}:
      SODec.compare_fallback(op,cmd,a,b)

def SODec.compare_fallback(op: U32,cmd: String,a: String,b: String) -> IO(String):
  match op:
    case 0:
      SOInt.binary(5,cmd,a,b)
    case 1:
      SOInt.binary(6,cmd,a,b)
    case 2:
      SOInt.binary(7,cmd,a,b)
    case 3:
      SOInt.binary(8,cmd,a,b)
    case _:
      Service.raw(cmd,a ++ "," ++ b)

def SODec.compare(op: U32,cmd: String,+a: String,+b: String) -> IO(String):
  do IO<String>:
    f : String <- Service.raw("decimal_pair",a ++ "," ++ b)
    yes : Bool <- Service.flag(f)
    SODec.compare_do(yes,op,cmd,a,b)

def SODec.integral(ref: String,rounding: String) -> IO(String):
  do IO<String>:
    v : DValue <- SOValue.read(ref)
    r : DValue <- SOValue.read(rounding)
    SOValue.finish(SODec.integral_value(v,r))

def SODec.integral_nonnegative(nonnegative: Bool,c: PyInt,+e: PyInt,r: DValue) -> DResult:
  match nonnegative:
    case False{}:
      DErr{"NativeDomainError","signed-zero rounding not linked"}
    case True{}:
      SODec.integral_exponent(PyInt.is_ge(e,PyPos{[]}),c,e,r)

def SODec.integral_exponent(positive: Bool,c: PyInt,e: PyInt,r: DValue) -> DResult:
  match positive:
    case True{}:
      DOk{DDecimal{c,e}}
    case False{}:
      DC.integral(DDecimal{c,e},r)

def SODec.integral_value(v: DValue,r: DValue) -> DResult:
  match v:
    case DDecimal{+c,e}:
      SODec.integral_nonnegative(PyInt.is_ge(c,PyPos{[]}),c,e,r)
    case _:
      DErr{"TypeError","integral conversion requires finite Decimal"}

def SODec.checked_quantize(too_large: Bool,coefficient: PyInt,exponent: PyInt) -> DResult:
  match too_large:
    case True{}:
      DErr{"InvalidOperation","quantize exceeds default context precision"}
    case False{}:
      DC.make(coefficient,exponent)

def SODec.quantize_coefficient(+c: PyInt,+e: PyInt) -> DResult:
  SODec.checked_quantize(PyInt.is_gt(PyInt.positive(PyMag.from_nat(String.length(PyInt.show(DC.abs(c))))),PyPos{[8,2]}),c,e)

def SODec.quantize_nonnegative(nonnegative: Bool,c: PyInt,e: PyInt,+f: PyInt) -> DResult:
  match nonnegative:
    case False{}:
      DErr{"NativeDomainError","signed-zero rounding not linked"}
    case True{}:
      SODec.quantize_coefficient(DC.integral_coeff(c,PyInt.sub(e,f),0),f)

def SODec.quantize_value(a: DValue,b: DValue) -> DResult:
  match a b:
    case DDecimal{+c,e} DDecimal{d,f}:
      SODec.quantize_nonnegative(PyInt.is_ge(c,PyPos{[]}),c,e,f)
    case _ _:
      DErr{"TypeError","quantize requires finite Decimal operands"}

def SODec.quantize(a: String,b: String) -> IO(String):
  do IO<String>:
    av : DValue <- SOValue.read(a)
    bv : DValue <- SOValue.read(b)
    SOValue.finish(SODec.quantize_value(av,bv))

@unsafe def SODec.normalize_nonzero(+c: PyInt,e: PyInt) -> DResult:
  SODec.normalize_remainder(PyInt.is_eq(PyInt.mod(c,PyPos{[0,1]}),PyPos{[]}),c,e)

@unsafe def SODec.normalize_remainder(trailing: Bool,c: PyInt,e: PyInt) -> DResult:
  match trailing:
    case True{}:
      SODec.normalize_nonzero(PyInt.floordiv(c,PyPos{[0,1]}),PyInt.add(e,PyPos{[1]}))
    case False{}:
      DC.make(c,e)

def SODec.normalize_zero(zero: Bool,c: PyInt,e: PyInt) -> DResult:
  match zero:
    case True{}:
      DOk{DDecimal{PyPos{[]},PyPos{[]}}}
    case False{}:
      SODec.normalize_nonzero(c,e)

def SODec.normalize_rounded(r: DResult) -> DResult:
  match r:
    case DOk{DDecimal{+c,e}}:
      SODec.normalize_zero(PyInt.is_eq(c,PyPos{[]}),c,e)
    case other:
      other

def SODec.normalize_value(v: DValue) -> DResult:
  match v:
    case DDecimal{c,e}:
      SODec.normalize_rounded(DC.precision(c,e))
    case _:
      DErr{"TypeError","normalize requires finite Decimal"}

def SODec.normalize(ref: String) -> IO(String):
  do IO<String>:
    v : DValue <- SOValue.read(ref)
    SOValue.finish(SODec.normalize_value(v))

def SODec.finite(ref: String) -> IO(String):
  do IO<String>:
    v : DValue <- SOValue.read(ref)
    SOValue.finish(DC.finite(v))

def SODec.int_do(decimal: Bool,ref: String) -> IO(String):
  match decimal:
    case True{}:
      do IO<String>:
        v : DValue <- SOValue.read(ref)
        SOValue.finish(DC.int(v))
    case False{}:
      Service.raw("int",ref)

def SODec.int(+ref: String) -> IO(String):
  do IO<String>:
    f : String <- Service.raw("decimal_pair",ref)
    yes : Bool <- Service.flag(f)
    SODec.int_do(yes,ref)
