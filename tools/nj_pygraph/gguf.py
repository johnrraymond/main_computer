"""Read-only GGUF storage and explicit hyperconnection reshape contract."""
import mmap, struct, math, re
import numpy as np

def require(ok, message):
    if not ok: raise RuntimeError(message)

VIEW_SUFFIXES = (" (reshaped)", " (transposed)", " (cont)")

def canonical_weight_name(name):
    """Strip GGML view suffixes captured from runtime tensor names.

    A reshaped/transposed/cont view of a weight carries the base GGUF
    name plus one suffix per view operation, e.g.
    'blk.1.ple_conv1d.weight (reshaped)'. The GGUF index holds only
    the base name, so resolution must strip every trailing suffix.
    """
    require(isinstance(name, str) and name, "Weight name must be text")
    changed = True
    while changed:
        changed = False
        for suffix in VIEW_SUFFIXES:
            if name.endswith(suffix):
                name = name[:-len(suffix)]; changed = True
    return name

class WeightMap:
    TYPES = {0:(1,4),1:(1,2),2:(32,18),3:(32,20),6:(32,22),
             7:(32,24),8:(32,34),10:(256,84),11:(256,110),
             12:(256,144),13:(256,176),14:(256,210),15:(256,292),30:(1,2)}
    def __init__(self,path):
        self.f = open(path,"rb")
        self.m = mmap.mmap(self.f.fileno(),0,access=mmap.ACCESS_READ)
        self.p = 0; self.index = {}; self.align = 32
        self.metadata = {}  # NJ_PYGRAPH05Q: parsed KV (bounded)
        require(self.take(4)==b"GGUF","Bad GGUF magic")
        require(self.num("I") in (2,3),"Bad GGUF version")
        nt,nm = self.num("Q"),self.num("Q")
        require(nt < 1000000 and nm < 1000000,"Invalid counts")
        for _ in range(nm):
            k=self.string(); t=self.num("I")
            if k=="general.alignment":
                require(t==4,"Alignment type")
                self.align=self.num("I")
                self.metadata[k]=self.align
            else: self.metadata[k]=self.read_value(t)
        for _ in range(nt):
            k=self.string(); nd=self.num("I")
            require(1<=nd<=4,"Invalid dimensions")
            dims=tuple(self.num("Q") for _ in range(nd))
            typ,off=self.num("I"),self.num("Q")
            require(k not in self.index,"Duplicate weight")
            self.index[k]=(dims+(1,)*(4-nd),typ,off)
        require(self.align>0 and self.align&(self.align-1)==0,"Invalid alignment")
        self.start=(self.p+self.align-1)//self.align*self.align
    def skip(self,n):
        require(0<=n<=len(self.m)-self.p,"GGUF extent")
        self.p+=n
    def take(self,n):
        p=self.p;self.skip(n);return self.m[p:self.p]
    def num(self,f): return struct.unpack("<"+f,self.take(struct.calcsize("<"+f)))[0]
    def string(self):
        n=self.num("Q");require(n<16*2**20,"String length")
        return self.take(n).decode()
    # NJ_PYGRAPH05Q: metadata values are evidence (PLE/ngram hash
    # seeds, primes, table sizes may live here). Parse bounded:
    # scalars whole, strings truncated, large arrays summarized.
    _SCALAR_FMT={0:"B",1:"b",2:"H",3:"h",4:"I",5:"i",6:"f",
                 7:"B",10:"Q",11:"q",12:"d"}
    def read_value(self,t):
        if t in self._SCALAR_FMT:
            v=self.num(self._SCALAR_FMT[t])
            return bool(v) if t==7 else v
        if t==8:
            v=self.string()
            return v if len(v)<=200 else {
                "string_len":len(v),"head":v[:200]}
        if t==9:
            at,n=self.num("I"),self.num("Q")
            require(n<100000000,"Array extent")
            if at in self._SCALAR_FMT:
                vals=[self.read_value(at) for _ in range(n)] \
                    if n<=4096 else None
                if vals is None:
                    self.skip(n*struct.calcsize(
                        "<"+self._SCALAR_FMT[at]))
                    return {"array_type":at,"len":int(n)}
                return vals if n<=64 else {
                    "array_type":at,"len":int(n),"head":vals[:8]}
            if at==8:
                vals=[self.string() for _ in range(n)] \
                    if n<=4096 else None
                if vals is None:
                    for _ in range(n): self.skip(self.num("Q"))
                    return {"array_type":at,"len":int(n)}
                return {"array_type":at,"len":int(n),
                        "head":[v[:80] for v in vals[:4]]}
            for _ in range(n): self.read_value(at)
            return {"array_type":at,"len":int(n)}
        raise RuntimeError("Unknown metadata type "+str(t))
    def skip_value(self,t):
        sizes={0:1,1:1,2:2,3:2,4:4,5:4,6:4,7:1,10:8,11:8,12:8}
        if t in sizes: self.skip(sizes[t])
        elif t==8: self.skip(self.num("Q"))
        elif t==9:
            at,n=self.num("I"),self.num("Q")
            require(n<100000000,"Array extent")
            if at in sizes: self.skip(n*sizes[at])
            else:
                for _ in range(n): self.skip_value(at)
        else: raise RuntimeError("Unknown metadata type "+str(t))
    def item(self,k):
        k=canonical_weight_name(k)
        require(k in self.index, "Unknown GGUF weight: "+k)
        dims,typ,off=self.index[k]
        block,bsize=self.TYPES[typ]
        require(dims[0]%block==0 and all(x>0 for x in dims),"Bad row")
        nb=(bsize,dims[0]//block*bsize,0,0)
        nb=(nb[0],nb[1],nb[1]*dims[1],nb[1]*dims[1]*dims[2])
        size=nb[3]*dims[3]; start=self.start+off
        require(off%self.align==0 and start+size<=len(self.m),"Bad weight extent")
        return dict(type=typ,shape=dims,strides=nb,name=k,
                    raw=np.frombuffer(self.m,dtype=np.uint8,count=size,offset=start))
    def close(self): self.m.close(); self.f.close()

# The pinned Qwen4Exp loader declares TENSOR_ALLOW_RESHAPE for these
# two normalization weights, then recomputes canonical GGML strides.
# Preserve the original GGUF bytes, and reject every other shape change.
HC_RESHAPE_NAMES = {
    "blk.0.hc_attn_norm.weight",
    "blk.0.hc_ffn_norm.weight",
}

def canonical_layout(typ,dims):
    require(len(dims)==4 and all(d>0 for d in dims),"Invalid tensor dimensions")
    block,bsize=WeightMap.TYPES[typ]
    require(dims[0]%block==0,"Invalid quantized row width")
    row=dims[0]//block*bsize
    return (bsize,row,row*dims[1],row*dims[1]*dims[2])

def adapt_hc_shape(item,target_shape):
    target_shape=tuple(target_shape)
    if item["shape"]==target_shape:
        return item
    require((item["name"] in HC_RESHAPE_NAMES or item["name"]=="output_hc_norm.weight" or re.fullmatch(r"blk\.\d+\.hc_(attn|ffn)_norm\.weight",item["name"])),
            "Reshape is not authorized: "+item["name"])
    require(target_shape==(2048,4,1,1),
            "Unexpected runtime HC norm dimensions")
    require(math.prod(item["shape"])==math.prod(target_shape),
            "HC reshape changes element count")
    require(item["strides"]==canonical_layout(item["type"],item["shape"]),
            "Noncanonical source layout")
    nb=canonical_layout(item["type"],target_shape)
    require(nb[3]*target_shape[3]==item["raw"].nbytes,
            "HC reshape changes quantized storage length")
    print("HC WEIGHT RESHAPE",item["name"],item["shape"],"->",target_shape,
          "type",item["type"],"bytes",item["raw"].nbytes,flush=True)
    return dict(item,shape=target_shape,strides=nb)

def qualify_mapped_weight(key,mapped,runtime):
    print("WEIGHT CONTRACT",key,
          "GGUF",mapped["shape"],mapped["type"],mapped["strides"],
          "RUNTIME",runtime["shape"],runtime["type"],runtime["strides"],flush=True)
    require(mapped["type"]==runtime["type"],"GGUF weight type mismatch: "+key)
    mapped=adapt_hc_shape(mapped,runtime["shape"])
    require(mapped["strides"]==runtime["strides"],
            "GGUF weight stride mismatch: "+key)
    require(np.array_equal(mapped["raw"],runtime["raw"]),
            "GGUF/runtime weight bytes differ: "+key)
    return mapped




# NJ_PYGRAPH05Q: highlight + harvest numeric constants from metadata.
_METADATA_INTEREST = re.compile(
    r"ple|ngram|n_gram|hash|seed|prime|table|bucket|engram|"
    r"per_layer|vocab|embedding|embd", re.IGNORECASE)
def metadata_highlights(metadata):
    """Pure: {key: value} for ple/ngram/hash-related KV."""
    return {k: v for k, v in metadata.items()
            if _METADATA_INTEREST.search(k)}
def metadata_constants(metadata, cap=24, highlighted_only=False):
    """Pure: numeric constants usable as hash seed/prime/modulus
    candidates. Highlighted keys first, then any scalar/small-array
    ints. Bounded, deduplicated, ints only (floats excluded: a hash
    seed is integral; float KV stays visible in the dump)."""
    out, seen = [], set()
    def add(v):
        if isinstance(v, bool) or not isinstance(v, int): return
        for x in (v, v & ((1 << 64) - 1)):
            if x > 1 and x not in seen:
                seen.add(x); out.append(int(x))
    def harvest(v):
        if isinstance(v, (list, tuple)):
            for x in v: add(x)
        elif isinstance(v, dict):
            for x in v.get("head", []): add(x)
            add(v.get("len"))
        else: add(v)
    keys = [k for k in metadata if not highlighted_only
            or _METADATA_INTEREST.search(k)]
    for k in sorted(keys, key=lambda k: (
            not _METADATA_INTEREST.search(k), k)):
        harvest(metadata[k])
        if len(out) >= cap: break
    return out[:cap]
