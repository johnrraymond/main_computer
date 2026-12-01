# Closed immutable values. The compiler rejects mutation and reflection.
type DRange is Data:
  DRange{lo: U32, hi: U32}

type DPart is Data:
  DPart{ranges: List<&2,DRange>, min_count: Nat, max_count: Nat}

type DValue is Data:
  DNone{}
  DBool{value: Bool}
  DInt{value: PyInt}
  DStr{value: String}
  DList{values: List<&2,DValue>}
  DTuple{values: List<&2,DValue>}
  DSet{values: List<&2,DValue>}
  DDict{items: List<&2,DValue>}
  DPattern{parts: List<&2,DPart>}
  DMatch{value: String}

type DResult is Data:
  DOk{value: DValue}
  DErr{kind: String, message: String}

type DFlow is Data:
  DFNormal{env: List<&2,DValue>}
  DFReturn{value: DValue}
  DFError{kind: String, message: String}

def D.int_nat(n: Nat) -> DValue:
  DInt{PyInt.positive(PyMag.from_nat(n))}

def D.string_eq(a: String,b: String) -> Bool:
  match a b:
    case SNil{} SNil{}:
      True{}
    case SCon{Chr{x},xs} SCon{Chr{y},ys}:
      Bool.and(U32.is_eq(x,y),D.string_eq(xs,ys))
    case _ _:
      False{}

def D.truth(v: DValue) -> Bool:
  match v:
    case DNone{}:
      False{}
    case DBool{x}:
      x
    case DInt{x}:
      PyInt.is_ne(x,PyPos{Nil{}})
    case DStr{x}:
      Nat.is_ne(String.length(x),0n)
    case DList{x}:
      Bool.not(List.is_empty(&2,DValue,x))
    case DTuple{x}:
      Bool.not(List.is_empty(&2,DValue,x))
    case DSet{x}:
      Bool.not(List.is_empty(&2,DValue,x))
    case DDict{x}:
      Bool.not(List.is_empty(&2,DValue,x))
    case _:
      True{}

def D.not(v: DValue) -> DResult:
  DOk{DBool{Bool.not(D.truth(v))}}

def D.bool_int(v: Bool) -> PyInt:
  match v:
    case True{}:
      PyPos{[1]}
    case False{}:
      PyPos{Nil{}}

@unsafe def D.eq(a: DValue,b: DValue) -> Bool:
  match a b:
    case DNone{} DNone{}:
      True{}
    case DBool{x} DBool{y}:
      Cmp.is_eq(Bool.cmp(x,y))
    case DInt{x} DInt{y}:
      PyInt.is_eq(x,y)
    case DBool{x} DInt{y}:
      PyInt.is_eq(D.bool_int(x),y)
    case DInt{x} DBool{y}:
      PyInt.is_eq(x,D.bool_int(y))
    case DStr{x} DStr{y}:
      D.string_eq(x,y)
    case DList{x} DList{y}:
      D.seq_eq(x,y)
    case DTuple{x} DTuple{y}:
      D.seq_eq(x,y)
    case DSet{+x} DSet{+y}:
      Bool.and(D.subset(x,y),D.subset(y,x))
    case DDict{+x} DDict{+y}:
      Bool.and(Nat.is_eq(List.length(&2,DValue,x),List.length(&2,DValue,y)),D.dict_eq(x,y))
    case _ _:
      False{}

@unsafe def D.seq_eq(a: List<&2,DValue>,b: List<&2,DValue>) -> Bool:
  match a b:
    case Nil{} Nil{}:
      True{}
    case Con{x,xs} Con{y,ys}:
      Bool.and(D.eq(x,y),D.seq_eq(xs,ys))
    case _ _:
      False{}

@unsafe def D.contains_list(xs: List<&2,DValue>,+v: DValue) -> Bool:
  match xs:
    case Nil{}:
      False{}
    case Con{x,tail}:
      Bool.or(D.eq(x,v),D.contains_list(tail,v))

@unsafe def D.subset(xs: List<&2,DValue>,+ys: List<&2,DValue>) -> Bool:
  match xs:
    case Nil{}:
      True{}
    case Con{x,tail}:
      Bool.and(D.contains_list(ys,x),D.subset(tail,ys))

@unsafe def D.lookup(items: List<&2,DValue>,+key: DValue) -> Maybe<&2,DValue>:
  match items:
    case Con{k,Con{v,rest}}:
      match D.eq(k,key):
        case True{}:
          Some{v}
        case False{}:
          D.lookup(rest,key)
    case _:
      None{}

@unsafe def D.dict_eq(a: List<&2,DValue>,+b: List<&2,DValue>) -> Bool:
  match a:
    case Nil{}:
      True{}
    case Con{k,Con{v,rest}}:
      match D.lookup(b,k):
        case None{}:
          False{}
        case Some{other}:
          Bool.and(D.eq(v,other),D.dict_eq(rest,b))
    case _:
      False{}

@unsafe def D.put(items: List<&2,DValue>,+key: DValue,+value: DValue) -> List<&2,DValue>:
  match items:
    case Nil{}:
      [key,value]
    case Con{+k,Con{old,rest}}:
      match D.eq(k,key):
        case True{}:
          k <> (value <> rest)
        case False{}:
          k <> (old <> D.put(rest,key,value))
    case _:
      []

def D.env_get(env: List<&2,DValue>,+name: String) -> DResult:
  match D.lookup(env,DStr{name}):
    case Some{v}:
      DOk{v}
    case None{}:
      DErr{"UnboundLocalError",name}

@unsafe def D.keys(items: List<&2,DValue>) -> List<&2,DValue>:
  match items:
    case Con{k,Con{v,rest}}:
      k <> D.keys(rest)
    case _:
      []

@unsafe def D.chars(text: String) -> List<&2,DValue>:
  match text:
    case SNil{}:
      []
    case SCon{c,rest}:
      DStr{SCon{c,SNil{}}} <> D.chars(rest)

def D.iter(v: DValue) -> DResult:
  match v:
    case DList{xs}:
      DOk{DList{xs}}
    case DTuple{xs}:
      DOk{DList{xs}}
    case DSet{xs}:
      DErr{"NativeDomainError","set iteration order not supported"}
    case DDict{xs}:
      DOk{DList{D.keys(xs)}}
    case DStr{s}:
      DOk{DList{D.chars(s)}}
    case _:
      DErr{"TypeError","object is not iterable"}

@unsafe def D.hashable(v: DValue) -> Bool:
  match v:
    case DNone{}:
      True{}
    case DBool{x}:
      True{}
    case DInt{x}:
      True{}
    case DStr{x}:
      True{}
    case DTuple{xs}:
      D.hashable_list(xs)
    case _:
      False{}

@unsafe def D.hashable_list(xs: List<&2,DValue>) -> Bool:
  match xs:
    case Nil{}:
      True{}
    case Con{x,tail}:
      Bool.and(D.hashable(x),D.hashable_list(tail))

@unsafe def D.unique(xs: List<&2,DValue>,+seen: List<&2,DValue>) -> List<&2,DValue>:
  match xs:
    case Nil{}:
      seen
    case Con{+x,rest}:
      match D.contains_list(seen,x):
        case True{}:
          D.unique(rest,seen)
        case False{}:
          D.unique(rest,List.append(&2,DValue,seen,[x]))

@unsafe def D.fromkeys(xs: List<&2,DValue>,+items: List<&2,DValue>) -> DResult:
  match xs:
    case Nil{}:
      DOk{DDict{items}}
    case Con{+x,rest}:
      match D.hashable(x):
        case True{}:
          D.fromkeys(rest,D.put(items,x,DNone{}))
        case False{}:
          DErr{"TypeError","unhashable key"}

def D.convert_iter(op: U32,value: DValue) -> DResult:
  match D.iter(value):
    case DErr{k,m}:
      DErr{k,m}
    case DOk{DList{+xs}}:
      match op:
        case 0:
          DOk{DList{xs}}
        case 1:
          DOk{DTuple{xs}}
        case 2:
          match D.hashable_list(xs):
            case True{}:
              DOk{DSet{D.unique(xs,[])}}
            case False{}:
              DErr{"TypeError","unhashable set element"}
        case _:
          D.fromkeys(xs,[])
    case _:
      DErr{"TypeError","invalid iterable"}

def D.len(v: DValue) -> DResult:
  match v:
    case DStr{s}:
      DOk{D.int_nat(String.length(s))}
    case DList{xs}:
      DOk{D.int_nat(List.length(&2,DValue,xs))}
    case DTuple{xs}:
      DOk{D.int_nat(List.length(&2,DValue,xs))}
    case DSet{xs}:
      DOk{D.int_nat(List.length(&2,DValue,xs))}
    case DDict{xs}:
      DOk{D.int_nat(List.length(&2,DValue,D.keys(xs)))}
    case _:
      DErr{"TypeError","object has no length"}

def D.is_type(v: DValue,+kind: U32) -> DResult:
  match v:
    case DStr{x}:
      DOk{DBool{U32.is_eq(kind,0)}}
    case DDict{x}:
      DOk{DBool{U32.is_eq(kind,1)}}
    case DList{x}:
      DOk{DBool{U32.is_eq(kind,2)}}
    case DTuple{x}:
      DOk{DBool{U32.is_eq(kind,3)}}
    case DSet{x}:
      DOk{DBool{U32.is_eq(kind,4)}}
    case DInt{x}:
      DOk{DBool{U32.is_eq(kind,5)}}
    case DBool{x}:
      DOk{DBool{Bool.or(U32.is_eq(kind,5),U32.is_eq(kind,6))}}
    case DNone{}:
      DOk{DBool{U32.is_eq(kind,7)}}
    case _:
      DOk{DBool{False{}}}

def D.get(receiver: DValue,+key: DValue,default: DValue) -> DResult:
  match receiver:
    case DDict{items}:
      match D.hashable(key):
        case True{}:
          match D.lookup(items,key):
            case Some{v}:
              DOk{v}
            case None{}:
              DOk{default}
        case False{}:
          DErr{"TypeError","unhashable key"}
    case _:
      DErr{"AttributeError","get requires a dict"}

@unsafe def D.index(xs: List<&2,DValue>,+n: PyInt) -> DResult:
  match xs:
    case Nil{}:
      DErr{"IndexError","index out of range"}
    case Con{x,rest}:
      match PyInt.is_eq(n,PyPos{Nil{}}):
        case True{}:
          DOk{x}
        case False{}:
          D.index(rest,PyInt.sub(n,PyPos{[1]}))

def D.index_normal(+xs: List<&2,DValue>,+n: PyInt) -> DResult:
  match PyInt.is_lt(n,PyPos{Nil{}}):
    case True{}:
      D.index(xs,PyInt.add(n,PyInt.positive(PyMag.from_nat(List.length(&2,DValue,xs)))))
    case False{}:
      D.index(xs,n)

def D.seq_item(xs: List<&2,DValue>,key: DValue) -> DResult:
  match key:
    case DInt{n}:
      D.index_normal(xs,n)
    case DBool{b}:
      D.index_normal(xs,D.bool_int(b))
    case _:
      DErr{"TypeError","sequence index must be integer"}

def D.item(receiver: DValue,+key: DValue) -> DResult:
  match receiver:
    case DList{xs}:
      D.seq_item(xs,key)
    case DTuple{xs}:
      D.seq_item(xs,key)
    case DStr{s}:
      D.seq_item(D.chars(s),key)
    case DDict{items}:
      match D.hashable(key):
        case True{}:
          match D.lookup(items,key):
            case Some{v}:
              DOk{v}
            case None{}:
              DErr{"KeyError","key not found"}
        case False{}:
          DErr{"TypeError","unhashable key"}
    case _:
      DErr{"TypeError","object is not subscriptable"}

@unsafe def D.str_contains(+text: String,+part: String) -> Bool:
  match String.starts_with(text,part):
    case True{}:
      True{}
    case False{}:
      match text:
        case SNil{}:
          False{}
        case SCon{c,rest}:
          D.str_contains(rest,part)

def D.member(+value: DValue,receiver: DValue) -> DResult:
  match receiver:
    case DStr{s}:
      match value:
        case DStr{part}:
          DOk{DBool{D.str_contains(s,part)}}
        case _:
          DErr{"TypeError","string membership requires string"}
    case DList{xs}:
      DOk{DBool{D.contains_list(xs,value)}}
    case DTuple{xs}:
      DOk{DBool{D.contains_list(xs,value)}}
    case DSet{xs}:
      match D.hashable(value):
        case True{}:
          DOk{DBool{D.contains_list(xs,value)}}
        case False{}:
          DErr{"TypeError","unhashable set element"}
    case DDict{xs}:
      match D.hashable(value):
        case True{}:
          DOk{DBool{D.contains_list(D.keys(xs),value)}}
        case False{}:
          DErr{"TypeError","unhashable key"}
    case _:
      DErr{"TypeError","object is not iterable"}

def D.is_subset(receiver: DValue,other: DValue) -> DResult:
  match receiver:
    case DSet{xs}:
      match D.iter(other):
        case DOk{DList{+ys}}:
          match D.hashable_list(ys):
            case True{}:
              DOk{DBool{D.subset(xs,ys)}}
            case False{}:
              DErr{"TypeError","unhashable set element"}
        case DErr{k,m}:
          DErr{k,m}
        case _:
          DErr{"TypeError","invalid iterable"}
    case _:
      DErr{"AttributeError","issubset requires a set"}

def D.identity(a: DValue,b: DValue) -> Bool:
  match a b:
    case DNone{} DNone{}:
      True{}
    case DBool{x} DBool{y}:
      Cmp.is_eq(Bool.cmp(x,y))
    case _ _:
      False{}

def D.int_compare(op: U32,a: PyInt,b: PyInt) -> DResult:
  match op:
    case 0:
      DOk{DBool{PyInt.is_lt(a,b)}}
    case 1:
      DOk{DBool{PyInt.is_le(a,b)}}
    case 2:
      DOk{DBool{PyInt.is_gt(a,b)}}
    case _:
      DOk{DBool{PyInt.is_ge(a,b)}}

def D.compare(op: U32,a: DValue,b: DValue) -> DResult:
  match a b:
    case DInt{x} DInt{y}:
      D.int_compare(op,x,y)
    case DBool{x} DInt{y}:
      D.int_compare(op,D.bool_int(x),y)
    case DInt{x} DBool{y}:
      D.int_compare(op,x,D.bool_int(y))
    case DBool{x} DBool{y}:
      D.int_compare(op,D.bool_int(x),D.bool_int(y))
    case _ _:
      DErr{"TypeError","unsupported ordered comparison"}

def D.string(v: DValue) -> DResult:
  match v:
    case DStr{s}:
      DOk{DStr{s}}
    case DNone{}:
      DOk{DStr{"None"}}
    case DBool{True{}}:
      DOk{DStr{"True"}}
    case DBool{False{}}:
      DOk{DStr{"False"}}
    case DInt{n}:
      DOk{DStr{PyInt.show(n)}}
    case _:
      DErr{"NativeDomainError","container repr is outside immutable value domain"}

@unsafe def D.range_has(ranges: List<&2,DRange>,+code: U32) -> Bool:
  match ranges:
    case Nil{}:
      False{}
    case Con{DRange{lo,hi},rest}:
      Bool.or(Bool.and(U32.is_ge(code,lo),U32.is_le(code,hi)),D.range_has(rest,code))

@unsafe def D.regex(parts: List<&2,DPart>,text: String) -> Bool:
  match parts:
    case Nil{}:
      String.eq(text,"")
    case Con{DPart{ranges,lo,hi},rest}:
      D.regex_repeat(ranges,lo,hi,0n,rest,text)

@unsafe def D.regex_repeat(+ranges: List<&2,DRange>,+lo: Nat,+hi: Nat,+count: Nat,+rest: List<&2,DPart>,+text: String) -> Bool:
  match Nat.is_le(lo,count):
    case True{}:
      match D.regex(rest,text):
        case True{}:
          True{}
        case False{}:
          D.regex_more(ranges,lo,hi,count,rest,text)
    case False{}:
      D.regex_more(ranges,lo,hi,count,rest,text)

@unsafe def D.regex_more(+ranges: List<&2,DRange>,lo: Nat,+hi: Nat,+count: Nat,rest: List<&2,DPart>,text: String) -> Bool:
  match Nat.is_lt(count,hi):
    case False{}:
      False{}
    case True{}:
      match text:
        case SNil{}:
          False{}
        case SCon{Chr{code},tail}:
          match D.range_has(ranges,code):
            case False{}:
              False{}
            case True{}:
              D.regex_repeat(ranges,lo,hi,Nat.add(count,1n),rest,tail)

def D.fullmatch(pattern: DValue,value: DValue) -> DResult:
  match pattern value:
    case DPattern{parts} DStr{+text}:
      match D.regex(parts,text):
        case True{}:
          DOk{DMatch{text}}
        case False{}:
          DOk{DNone{}}
    case _ _:
      DErr{"TypeError","fullmatch requires string pattern and text"}

def D.flow_return(result: DResult) -> DFlow:
  match result:
    case DOk{v}:
      DFReturn{v}
    case DErr{k,m}:
      DFError{k,m}

def D.finish(flow: DFlow) -> DResult:
  match flow:
    case DFReturn{v}:
      DOk{v}
    case DFNormal{env}:
      DOk{DNone{}}
    case DFError{k,m}:
      DErr{k,m}

def D.negate_result(result: DResult) -> DResult:
  match result:
    case DOk{v}:
      D.not(v)
    case DErr{k,m}:
      DErr{k,m}

def D.prepend_sequence(prefix: List<&2,DValue>,result: DResult) -> DResult:
  match result:
    case DOk{DList{xs}}:
      DOk{DList{List.append(&2,DValue,prefix,xs)}}
    case DOk{DTuple{xs}}:
      DOk{DTuple{List.append(&2,DValue,prefix,xs)}}
    case DErr{k,m}:
      DErr{k,m}
    case _:
      DErr{"NativeDomainError","invalid sequence result"}

# Probe wire format is length-delimited, not a Python repr approximation.
# No escaping ambiguity; the differential runner compares the exact text.
@unsafe def D.probe_values(values: List<&2,DValue>) -> String:
  match values:
    case Nil{}:
      ""
    case Con{v,rest}:
      D.probe_value(v) ++ D.probe_values(rest)

@unsafe def D.probe_value(v: DValue) -> String:
  match v:
    case DNone{}:
      "N;"
    case DBool{True{}}:
      "B1;"
    case DBool{False{}}:
      "B0;"
    case DInt{n}:
      "I" ++ PyInt.show(n) ++ ";"
    case DStr{+s}:
      "S" ++ PyInt.show(PyInt.positive(PyMag.from_nat(String.length(s)))) ++ ":" ++ s
    case DList{xs}:
      "L[" ++ D.probe_values(xs) ++ "]"
    case DTuple{xs}:
      "T[" ++ D.probe_values(xs) ++ "]"
    case DDict{xs}:
      "D[" ++ D.probe_values(xs) ++ "]"
    case _:
      "UNSUPPORTED_RESULT"

def D.probe(result: DResult) -> String:
  match result:
    case DOk{v}:
      "OK:" ++ D.probe_value(v)
    case DErr{k,m}:
      "ERR:" ++ k ++ ":" ++ m
