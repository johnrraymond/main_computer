# Materialize views only for immediate iteration in the immutable domain.
@unsafe def DI.pairs(items: List<&2,DValue>) -> List<&2,DValue>:
  match items:
    case Con{k,Con{v,rest}}:
      DTuple{[k,v]} <> DI.pairs(rest)
    case _:
      []

@unsafe def DI.values(items: List<&2,DValue>) -> List<&2,DValue>:
  match items:
    case Con{k,Con{v,rest}}:
      v <> DI.values(rest)
    case _:
      []

def DI.view(op: U32,v: DValue) -> DResult:
  match v:
    case DDict{items}:
      DI.view_items(op,items)
    case _:
      DErr{"AttributeError","mapping view requires dict"}

def DI.view_items(op: U32,items: List<&2,DValue>) -> DResult:
  match op:
    case 0:
      DOk{DList{DI.pairs(items)}}
    case 1:
      DOk{DList{D.keys(items)}}
    case _:
      DOk{DList{DI.values(items)}}

def DI.dict_add(acc: List<&2,DValue>,key: DValue,v: DValue) -> DResult:
  match key:
    case DStr{s}:
      DOk{DDict{D.put(acc,DStr{s},v)}}
    case _:
      DErr{"NativeDomainError","dict comprehension requires string keys"}

def DI.set_add(acc: List<&2,DValue>,+v: DValue) -> DResult:
  match D.hashable(v):
    case True{}:
      DOk{DSet{D.unique(List.append(&2,DValue,acc,[v]),[])}}
    case False{}:
      DErr{"TypeError","unhashable set element"}
