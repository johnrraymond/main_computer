# Closed finite decimal subset, default context precision=28, half-even.
# Exponents restricted to [-1000,1000] on construction; unsupported values
# produce a distinguishable NativeDomainError. No binary floating point.
def DC.abs(n: PyInt) -> PyInt:
  match n:
    case PyNeg{ds}:
      PyPos{ds}
    case PyPos{ds}:
      PyPos{ds}

def DC.negative(n: PyInt) -> Bool:
  match n:
    case PyNeg{ds}:
      True{}
    case _:
      False{}

def DC.signed(neg: Bool,n: PyInt) -> PyInt:
  match neg:
    case True{}:
      PyInt.neg(n)
    case False{}:
      n

@unsafe def DC.pow10(+n: PyInt,acc: PyInt) -> PyInt:
  match PyInt.is_le(n,PyPos{[]}):
    case True{}:
      acc
    case False{}:
      DC.pow10(PyInt.sub(n,PyPos{[1]}),PyInt.mul(acc,PyPos{[0,1]}))

def DC.ten(n: PyInt) -> PyInt:
  DC.pow10(n,PyPos{[1]})

def DC.make(c: PyInt,+e: PyInt) -> DResult:
  match PyInt.is_gt(DC.abs(e),PyPos{[0,0,0,1]}):
    case True{}:
      DErr{"NativeDomainError","decimal exponent exceeds reviewed bound"}
    case False{}:
      DOk{DDecimal{c,e}}

@unsafe def DC.remove_underscores(s: String) -> String:
  match s:
    case SNil{}:
      SNil{}
    case SCon{Chr{95},rest}:
      DC.remove_underscores(rest)
    case SCon{c,rest}:
      SCon{c,DC.remove_underscores(rest)}

@unsafe def DC.lower_ascii(s: String) -> String:
  match s:
    case SNil{}:
      SNil{}
    case SCon{Chr{+c},rest}:
      match Bool.and(U32.is_ge(c,65),U32.is_le(c,90)):
        case True{}:
          SCon{Chr{(c + 32 : U32)},DC.lower_ascii(rest)}
        case False{}:
          SCon{Chr{c},DC.lower_ascii(rest)}

def DC.construct(v: DValue) -> DResult:
  match v:
    case DInt{n}:
      DOk{DDecimal{n,PyPos{[]}}}
    case DBool{b}:
      DOk{DDecimal{D.bool_int(b),PyPos{[]}}}
    case DDecimal{c,e}:
      DOk{DDecimal{c,e}}
    case DDecimalSpecial{}:
      DOk{DDecimalSpecial{}}
    case DStr{s}:
      DC.parse(DC.lower_ascii(DC.remove_underscores(DN.trim(s))))
    case _:
      DErr{"NativeDomainError","Decimal constructor operand outside reviewed domain"}

def DC.parse(s: String) -> DResult:
  match s:
    case SCon{Chr{43},rest}:
      DC.unsigned(rest,False{})
    case SCon{Chr{45},rest}:
      DC.unsigned(rest,True{})
    case other:
      DC.unsigned(other,False{})

def DC.unsigned(+s: String,neg: Bool) -> DResult:
  match Bool.or(Bool.or(D.string_eq(s,"nan"),D.string_eq(s,"snan")),Bool.or(D.string_eq(s,"inf"),D.string_eq(s,"infinity"))):
    case True{}:
      DOk{DDecimalSpecial{}}
    case False{}:
      match Bool.or(String.starts_with(s,"nan"),String.starts_with(s,"snan")):
        case True{}:
          DErr{"NativeDomainError","Decimal NaN payload not lowered"}
        case False{}:
          DC.mantissa(s,neg,False{},[],PyPos{[]})

@unsafe def DC.mantissa(s: String,neg: Bool,+dot: Bool,ds: List<&2,U32>,frac: PyInt) -> DResult:
  match s:
    case SNil{}:
      DC.finish_parse(ds,neg,frac,PyPos{[]})
    case SCon{Chr{46},rest}:
      match dot:
        case True{}:
          DErr{"InvalidOperation","invalid decimal"}
        case False{}:
          DC.mantissa(rest,neg,True{},ds,frac)
    case SCon{Chr{101},rest}:
      DC.exponent(DN.parse_sign(rest),ds,neg,frac)
    case SCon{Chr{+c},rest}:
      match Bool.and(U32.is_ge(c,48),U32.is_le(c,57)):
        case True{}:
          DC.mantissa(rest,neg,dot,(c - 48 : U32) <> ds,DC.fraction(dot,frac))
        case False{}:
          match U32.is_gt(c,127):
            case True{}:
              DErr{"NativeDomainError","non-ASCII Decimal digits not lowered"}
            case False{}:
              DErr{"InvalidOperation","invalid decimal"}

def DC.fraction(dot: Bool,n: PyInt) -> PyInt:
  match dot:
    case False{}:
      n
    case True{}:
      PyInt.add(n,PyPos{[1]})

def DC.exponent(r: DResult,ds: List<&2,U32>,neg: Bool,frac: PyInt) -> DResult:
  match r:
    case DOk{DInt{n}}:
      DC.finish_parse(ds,neg,frac,n)
    case DErr{+k,m}:
      match D.string_eq(k,"NativeDomainError"):
        case True{}:
          DErr{k,m}
        case False{}:
          DErr{"InvalidOperation","invalid decimal exponent"}
    case _:
      DErr{"NativeDomainError","invalid exponent parser result"}

def DC.finish_parse(ds: List<&2,U32>,neg: Bool,frac: PyInt,e: PyInt) -> DResult:
  match ds:
    case Nil{}:
      DErr{"InvalidOperation","decimal needs digits"}
    case Con{d,rest}:
      DC.coefficient(neg,d <> rest,PyInt.sub(e,frac))

def DC.finite(v: DValue) -> DResult:
  match v:
    case DDecimal{c,e}:
      DOk{DBool{True{}}}
    case DDecimalSpecial{}:
      DOk{DBool{False{}}}
    case _:
      DErr{"AttributeError","is_finite requires Decimal"}

# Exact comparisons align exponents before comparing signed integers.
def DC.cmp(+c: PyInt,+e: PyInt,+d: PyInt,+f: PyInt) -> Cmp:
  match PyInt.is_ge(e,f):
    case True{}:
      PyInt.cmp(PyInt.mul(c,DC.ten(PyInt.sub(e,f))),d)
    case False{}:
      PyInt.cmp(c,PyInt.mul(d,DC.ten(PyInt.sub(f,e))))

def DC.cmp_result(op: U32,+cmp: Cmp) -> DResult:
  match op:
    case 0:
      DOk{DBool{Cmp.is_lt(cmp)}}
    case 1:
      DOk{DBool{Cmp.is_le(cmp)}}
    case 2:
      DOk{DBool{Cmp.is_gt(cmp)}}
    case 3:
      DOk{DBool{Cmp.is_ge(cmp)}}
    case 4:
      DOk{DBool{Cmp.is_eq(cmp)}}
    case _:
      DOk{DBool{Bool.not(Cmp.is_eq(cmp))}}

def DC.compare(+op: U32,a: DValue,b: DValue) -> DResult:
  match a b:
    case DDecimal{c,e} DDecimal{d,f}:
      DC.cmp_result(op,DC.cmp(c,e,d,f))
    case DDecimal{c,e} DInt{d}:
      DC.cmp_result(op,DC.cmp(c,e,d,PyPos{[]}))
    case DInt{c} DDecimal{d,f}:
      DC.cmp_result(op,DC.cmp(c,PyPos{[]},d,f))
    case DDecimal{c,e} DBool{x}:
      DC.cmp_result(op,DC.cmp(c,e,D.bool_int(x),PyPos{[]}))
    case DBool{x} DDecimal{d,f}:
      DC.cmp_result(op,DC.cmp(D.bool_int(x),PyPos{[]},d,f))
    case DDecimalSpecial{} _:
      DErr{"NativeDomainError","nonfinite decimal comparison outside reviewed domain"}
    case _ DDecimalSpecial{}:
      DErr{"NativeDomainError","nonfinite decimal comparison outside reviewed domain"}
    case DDecimal{c,e} _:
      DErr{"NativeDomainError","decimal comparison operand outside reviewed domain"}
    case _ DDecimal{c,e}:
      DErr{"NativeDomainError","decimal comparison operand outside reviewed domain"}
    case x y:
      DC.other_compare(op,x,y)

def DC.other_compare(op: U32,a: DValue,b: DValue) -> DResult:
  match op:
    case 4:
      DOk{DBool{D.eq(a,b)}}
    case 5:
      DOk{DBool{Bool.not(D.eq(a,b))}}
    case n:
      D.compare(n,a,b)

# Rounding an absolute coefficient divided by a positive factor: mode 0
# half-even, mode 1 ceiling (positive only), mode 2 truncation.
def DC.round_abs(+n: PyInt,+factor: PyInt,mode: U32) -> PyInt:
  DC.round_parts(PyInt.floordiv(n,factor),PyInt.mod(n,factor),factor,mode)

def DC.round_parts(mode_q: PyInt,+r: PyInt,factor: PyInt,mode: U32) -> PyInt:
  match mode:
    case 0:
      DC.half_even(PyInt.cmp(PyInt.mul(r,PyPos{[2]}),factor),mode_q)
    case 1:
      DC.increment(Bool.not(PyInt.is_eq(r,PyPos{[]})),mode_q)
    case _:
      mode_q

def DC.increment(up: Bool,q: PyInt) -> PyInt:
  match up:
    case True{}:
      PyInt.add(q,PyPos{[1]})
    case False{}:
      q

def DC.half_even(cmp: Cmp,+q: PyInt) -> PyInt:
  match cmp:
    case LT{}:
      q
    case GT{}:
      PyInt.add(q,PyPos{[1]})
    case EQ{}:
      DC.increment(PyInt.is_eq(PyInt.mod(q,PyPos{[2]}),PyPos{[1]}),q)

def DC.precision(+n: PyInt,e: PyInt) -> DResult:
  DC.precision_shift(n,e,PyInt.sub(PyInt.positive(PyMag.from_nat(String.length(PyInt.show(DC.abs(n))))),PyPos{[8,2]}))

def DC.precision_shift(+n: PyInt,+e: PyInt,+shift: PyInt) -> DResult:
  match PyInt.is_gt(shift,PyPos{[]}):
    case True{}:
      DC.make(DC.signed(DC.negative(n),DC.round_abs(DC.abs(n),DC.ten(shift),0)),PyInt.add(e,shift))
    case False{}:
      DC.make(n,e)

def DC.multiply(c: PyInt,e: PyInt,d: PyInt,f: PyInt) -> DResult:
  DC.precision(PyInt.mul(c,d),PyInt.add(e,f))

def DC.binary(+op: U32,a: DValue,b: DValue) -> DResult:
  match a b:
    case DDecimal{c,e} DDecimal{d,f}:
      DC.decimal_op(op,c,e,d,f)
    case DDecimal{c,e} DInt{d}:
      DC.decimal_op(op,c,e,d,PyPos{[]})
    case DInt{c} DDecimal{d,f}:
      DC.decimal_op(op,c,PyPos{[]},d,f)
    case DDecimal{c,e} DBool{x}:
      DC.decimal_op(op,c,e,D.bool_int(x),PyPos{[]})
    case DBool{x} DDecimal{d,f}:
      DC.decimal_op(op,D.bool_int(x),PyPos{[]},d,f)
    case DDecimalSpecial{} _:
      DErr{"NativeDomainError","nonfinite decimal arithmetic not lowered"}
    case _ DDecimalSpecial{}:
      DErr{"NativeDomainError","nonfinite decimal arithmetic not lowered"}
    case x y:
      DN.binary(op,x,y)

def DC.decimal_op(op: U32,c: PyInt,e: PyInt,d: PyInt,f: PyInt) -> DResult:
  match op:
    case 2:
      DC.multiply(c,e,d,f)
    case _:
      DErr{"NativeDomainError","decimal operation not lowered"}

# Convert to an integral coefficient, preserving the sign. Ceiling of a
# negative value is truncation toward zero, not away from zero.
def DC.integral_coeff(+c: PyInt,+e: PyInt,mode: U32) -> PyInt:
  match PyInt.is_ge(e,PyPos{[]}):
    case True{}:
      PyInt.mul(c,DC.ten(e))
    case False{}:
      DC.signed(DC.negative(c),DC.round_abs(DC.abs(c),DC.ten(PyInt.neg(e)),DC.round_mode(mode,DC.negative(c))))

def DC.round_mode(mode: U32,neg: Bool) -> U32:
  match mode neg:
    case 1 True{}:
      2
    case n _:
      n

def DC.integral(v: DValue,rounding: DValue) -> DResult:
  match v rounding:
    case DDecimal{c,e} DStr{+r}:
      match D.string_eq(r,"ROUND_HALF_EVEN"):
        case True{}:
          DOk{DDecimal{DC.integral_coeff(c,e,0),PyPos{[]}}}
        case False{}:
          match D.string_eq(r,"ROUND_CEILING"):
            case True{}:
              DOk{DDecimal{DC.integral_coeff(c,e,1),PyPos{[]}}}
            case False{}:
              DErr{"NativeDomainError","decimal rounding mode not lowered"}
    case _ _:
      DErr{"NativeDomainError","integral conversion requires finite Decimal"}

def DC.int(v: DValue) -> DResult:
  match v:
    case DDecimal{c,e}:
      DOk{DInt{DC.integral_coeff(c,e,2)}}
    case DDecimalSpecial{}:
      DErr{"NativeDomainError","nonfinite Decimal conversion not lowered"}
    case other:
      DN.int(other)

def DC.coefficient(neg: Bool,+ds: List<&2,U32>,e: PyInt) -> DResult:
  match Nat.is_lt(1000n,List.length(&2,U32,ds)):
    case True{}:
      DErr{"NativeDomainError","decimal coefficient exceeds reviewed digit bound"}
    case False{}:
      DC.make(PyInt.sign_mag(neg,ds),e)

def DC.choose(op: U32,+a: DValue,+b: DValue) -> DResult:
  match DC.compare(op,b,a):
    case DOk{DBool{True{}}}:
      DOk{b}
    case DOk{DBool{False{}}}:
      DOk{a}
    case DErr{k,m}:
      DErr{k,m}
    case _:
      DErr{"NativeDomainError","invalid Decimal comparison result"}

def DC.max(a: DValue,b: DValue) -> DResult:
  DC.choose(2,a,b)

def DC.min(a: DValue,b: DValue) -> DResult:
  DC.choose(0,a,b)
