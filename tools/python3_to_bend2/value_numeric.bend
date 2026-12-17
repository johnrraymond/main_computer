# Pure immutable-value numeric operations. PyInt uses arbitrary-size decimal limbs.
def DN.binary(+op: U32,a: DValue,b: DValue) -> DResult:
  match a b:
    case DInt{x} DInt{y}:
      DN.int_binary(op,x,y)
    case DBool{x} DInt{y}:
      DN.int_binary(op,D.bool_int(x),y)
    case DInt{x} DBool{y}:
      DN.int_binary(op,x,D.bool_int(y))
    case DBool{x} DBool{y}:
      DN.int_binary(op,D.bool_int(x),D.bool_int(y))
    case DStr{x} DStr{y}:
      DN.string_binary(op,x,y)
    case _ _:
      DErr{"NativeDomainError","numeric operand types outside reviewed domain"}

def DN.string_binary(op: U32,a: String,b: String) -> DResult:
  match op:
    case 0:
      DOk{DStr{a ++ b}}
    case _:
      DErr{"NativeDomainError","unsupported string arithmetic"}

def DN.int_binary(op: U32,+a: PyInt,+b: PyInt) -> DResult:
  match op:
    case 0:
      DOk{DInt{PyInt.add(a,b)}}
    case 1:
      DOk{DInt{PyInt.sub(a,b)}}
    case 2:
      DOk{DInt{PyInt.mul(a,b)}}
    case 3:
      DN.divide(3,a,b)
    case 4:
      DN.divide(4,a,b)
    case _:
      DN.divide(5,a,b)

def DN.divide(op: U32,a: PyInt,+b: PyInt) -> DResult:
  match PyInt.is_eq(b,PyPos{[]}):
    case True{}:
      DErr{"ZeroDivisionError","integer division or modulo by zero"}
    case False{}:
      DN.divide_nonzero(op,a,b)

def DN.divide_nonzero(op: U32,+a: PyInt,+b: PyInt) -> DResult:
  match op:
    case 3:
      DOk{DInt{PyInt.floordiv(a,b)}}
    case 4:
      DOk{DInt{PyInt.mod(a,b)}}
    case _:
      DOk{DTuple{[DInt{PyInt.floordiv(a,b)},DInt{PyInt.mod(a,b)}]}}

def DN.divmod(a: DValue,b: DValue) -> DResult:
  DN.binary(5,a,b)

def DN.choose(op: U32,+a: DValue,+b: DValue) -> DResult:
  match D.compare(op,b,a):
    case DOk{DBool{True{}}}:
      DOk{b}
    case DOk{DBool{False{}}}:
      DOk{a}
    case DErr{k,m}:
      DErr{k,m}
    case _:
      DErr{"NativeDomainError","invalid comparison result"}

def DN.max(a: DValue,b: DValue) -> DResult:
  DN.choose(2,a,b)

def DN.min(a: DValue,b: DValue) -> DResult:
  DN.choose(0,a,b)

# Exact Python whitespace for str.strip, independent of host locale.
def DN.space(code: U32) -> Bool:
  D.range_has([DRange{9,13},DRange{28,32},DRange{133,133},DRange{160,160},DRange{5760,5760},DRange{8192,8202},DRange{8232,8233},DRange{8239,8239},DRange{8287,8287},DRange{12288,12288}],code)

@unsafe def DN.reverse(s: String,acc: String) -> String:
  match s:
    case SNil{}:
      acc
    case SCon{c,rest}:
      DN.reverse(rest,SCon{c,acc})

@unsafe def DN.trim_left(s: String) -> String:
  match s:
    case SNil{}:
      SNil{}
    case SCon{Chr{+c},+rest}:
      match DN.space(c):
        case True{}:
          DN.trim_left(rest)
        case False{}:
          SCon{Chr{c},rest}

def DN.trim(s: String) -> String:
  DN.reverse(DN.trim_left(DN.reverse(DN.trim_left(s),"")),"")

def DN.strip(v: DValue) -> DResult:
  match v:
    case DStr{s}:
      DOk{DStr{DN.trim(s)}}
    case _:
      DErr{"AttributeError","strip requires str"}

@unsafe def DN.trim_chars(s: String,+chars: String) -> String:
  match s:
    case SNil{}:
      SNil{}
    case SCon{+c,+rest}:
      match D.str_contains(chars,SCon{c,SNil{}}):
        case True{}:
          DN.trim_chars(rest,chars)
        case False{}:
          SCon{c,rest}

def DN.rstrip(v: DValue,chars: DValue) -> DResult:
  match v chars:
    case DStr{s} DStr{c}:
      DOk{DStr{DN.reverse(DN.trim_chars(DN.reverse(s,""),c),"")}}
    case _ _:
      DErr{"NativeDomainError","rstrip requires string arguments"}

@unsafe def DN.pad(+s: String,+c: Char,+n: PyInt) -> String:
  match PyInt.is_le(n,PyPos{[]}):
    case True{}:
      s
    case False{}:
      SCon{c,DN.pad(s,c,PyInt.sub(n,PyPos{[1]}))}

def DN.pad_bound(s: String,c: Char,+n: PyInt) -> DResult:
  match PyInt.is_gt(n,PyPos{[0,0,0,0,1]}):
    case True{}:
      DErr{"NativeDomainError","padding exceeds reviewed 10000 character bound"}
    case False{}:
      DOk{DStr{DN.pad(s,c,n)}}

def DN.rjust(v: DValue,width: DValue,fill: DValue) -> DResult:
  match v width fill:
    case DStr{+s} DInt{n} DStr{SCon{c,SNil{}}}:
      DN.pad_bound(s,c,PyInt.sub(n,PyInt.positive(PyMag.from_nat(String.length(s)))))
    case _ _ _:
      DErr{"NativeDomainError","rjust argument domain"}

# Right padding uses the same reviewed bound as left padding.
def DN.ljust(v: DValue,width: DValue,fill: DValue) -> DResult:
  match v width fill:
    case DStr{+s} DInt{n} DStr{SCon{c,SNil{}}}:
      DN.lpad_bound(s,c,PyInt.sub(n,PyInt.positive(PyMag.from_nat(String.length(s)))))
    case DStr{+s} DBool{b} DStr{SCon{c,SNil{}}}:
      DN.lpad_bound(s,c,PyInt.sub(D.bool_int(b),PyInt.positive(PyMag.from_nat(String.length(s)))))
    case _ _ _:
      DErr{"TypeError","ljust requires str, integer width and one-character fill"}

def DN.lpad_bound(s: String,c: Char,+n: PyInt) -> DResult:
  match PyInt.is_gt(n,PyPos{[0,0,0,0,1]}):
    case True{}:
      DErr{"NativeDomainError","padding exceeds reviewed 10000 character bound"}
    case False{}:
      DOk{DStr{s ++ DN.pad("",c,n)}}

# Python partition returns the original string and two empty strings when
# the separator does not occur. Search by codepoint, at the first match.
def DN.partition(v: DValue,sep: DValue) -> DResult:
  match v sep:
    case DStr{s} DStr{+p}:
      match p:
        case SNil{}:
          DErr{"ValueError","empty separator"}
        case SCon{c,tail}:
          DN.partition_find(s,SCon{c,tail},"")
    case _ _:
      DErr{"TypeError","partition requires string arguments"}

@unsafe def DN.partition_find(+s: String,+p: String,+prefix: String) -> DResult:
  match String.starts_with(s,p):
    case True{}:
      DOk{DTuple{[DStr{DN.reverse(prefix,"")},DStr{p},DStr{String.drop(s,String.length(p))}]}}
    case False{}:
      match s:
        case SNil{}:
          DOk{DTuple{[DStr{DN.reverse(prefix,"")},DStr{""},DStr{""}]}}
        case SCon{c,rest}:
          DN.partition_find(rest,p,SCon{c,prefix})

# Evaluate the subject once, testing two complete literal regex alternatives.
def DN.fullmatch_either(first: DValue,second: DValue,+v: DValue) -> DResult:
  match D.fullmatch(first,v):
    case DOk{DNone{}}:
      D.fullmatch(second,v)
    case other:
      other

# ASCII decimal parser; non-ASCII numeric input fails closed, not ValueError.
def DN.int(v: DValue) -> DResult:
  match v:
    case DInt{n}:
      DOk{DInt{n}}
    case DBool{b}:
      DOk{DInt{D.bool_int(b)}}
    case DStr{s}:
      DN.parse_sign(DN.trim_numeric(s))
    case _:
      DErr{"TypeError","int requires an integer or string"}

def DN.parse_sign(s: String) -> DResult:
  match s:
    case SCon{Chr{43},rest}:
      DN.digit_first(rest,False{},[])
    case SCon{Chr{45},rest}:
      DN.digit_first(rest,True{},[])
    case SCon{c,rest}:
      DN.digit_first(SCon{c,rest},False{},[])
    case SNil{}:
      DErr{"ValueError","invalid integer"}

@unsafe def DN.digit_first(s: String,neg: Bool,acc: List<&2,U32>) -> DResult:
  match s:
    case SNil{}:
      DErr{"ValueError","invalid integer"}
    case SCon{Chr{+c},rest}:
      match Bool.and(U32.is_ge(c,48),U32.is_le(c,57)):
        case True{}:
          DN.digit_rest(rest,neg,(c - 48 : U32) <> acc)
        case False{}:
          DN.bad_digit(c)

def DN.bad_digit(code: U32) -> DResult:
  match U32.is_gt(code,127):
    case True{}:
      DErr{"NativeDomainError","non-ASCII numeric text requires Unicode digit lowering"}
    case False{}:
      DErr{"ValueError","invalid integer"}

@unsafe def DN.digit_rest(s: String,neg: Bool,acc: List<&2,U32>) -> DResult:
  match s:
    case SNil{}:
      DN.finish_int(neg,acc)
    case SCon{Chr{95},rest}:
      DN.digit_first(rest,neg,acc)
    case SCon{c,rest}:
      DN.digit_first(SCon{c,rest},neg,acc)

# Restricted repr: scalar values and ASCII printable strings. Fail closed
# on control/unicode text rather than invent Python's representation.
def DN.repr(v: DValue) -> DResult:
  match v:
    case DStr{+s}:
      match D.str_contains(s,"'"):
        case True{}:
          match D.str_contains(s,SCon{Chr{34},SNil{}}):
            case True{}:
              DN.repr_quote(s,39)
            case False{}:
              DN.repr_quote(s,34)
        case False{}:
          DN.repr_quote(s,39)
    case other:
      D.string(other)

def DN.repr_quote(s: String,+q: U32) -> DResult:
  match DN.escape(s,q):
    case DOk{DStr{body}}:
      DOk{DStr{SCon{Chr{q},body} ++ SCon{Chr{q},SNil{}}}}
    case DErr{k,m}:
      DErr{k,m}
    case _:
      DErr{"NativeDomainError","repr result"}

@unsafe def DN.escape(s: String,+q: U32) -> DResult:
  match s:
    case SNil{}:
      DOk{DStr{""}}
    case SCon{Chr{+c},rest}:
      match Bool.and(U32.is_ge(c,32),U32.is_le(c,126)):
        case False{}:
          DErr{"NativeDomainError","repr of nonprintable or Unicode string not lowered"}
        case True{}:
          match Bool.or(U32.is_eq(c,q),U32.is_eq(c,92)):
            case True{}:
              DN.prefix(SCon{Chr{92},SCon{Chr{c},SNil{}}},DN.escape(rest,q))
            case False{}:
              DN.prefix(SCon{Chr{c},SNil{}},DN.escape(rest,q))

def DN.prefix(s: String,result: DResult) -> DResult:
  match result:
    case DOk{DStr{tail}}:
      DOk{DStr{s ++ tail}}
    case DErr{k,m}:
      DErr{k,m}
    case _:
      DErr{"NativeDomainError","expected string result"}

@unsafe def DN.join(xs: List<&2,DValue>) -> DResult:
  match xs:
    case Nil{}:
      DOk{DStr{""}}
    case Con{DStr{s},rest}:
      DN.prefix(s,DN.join(rest))
    case _:
      DErr{"NativeDomainError","expected string components"}

# int() accepts Python's Unicode whitespace except ASCII separators 28..31.
def DN.numeric_space(code: U32) -> Bool:
  D.range_has([DRange{9,13},DRange{32,32},DRange{133,133},DRange{160,160},DRange{5760,5760},DRange{8192,8202},DRange{8232,8233},DRange{8239,8239},DRange{8287,8287},DRange{12288,12288}],code)

@unsafe def DN.numeric_left(s: String) -> String:
  match s:
    case SNil{}:
      SNil{}
    case SCon{Chr{+c},+rest}:
      match DN.numeric_space(c):
        case True{}:
          DN.numeric_left(rest)
        case False{}:
          SCon{Chr{c},rest}

def DN.trim_numeric(s: String) -> String:
  DN.reverse(DN.numeric_left(DN.reverse(DN.numeric_left(s),"")),"")

def DN.finish_int(neg: Bool,+ds: List<&2,U32>) -> DResult:
  match Nat.is_lt(4300n,List.length(&2,U32,ds)):
    case True{}:
      DErr{"NativeDomainError","integer text exceeds reviewed CPython digit limit"}
    case False{}:
      DOk{DInt{PyInt.sign_mag(neg,ds)}}
