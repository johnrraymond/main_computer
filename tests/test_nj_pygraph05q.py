import struct, tempfile, unittest, os
from tools.nj_pygraph.gguf import (WeightMap, metadata_highlights,
    metadata_constants)
from tools.nj_pygraph.ple import (PLE_PROBE_SEQUENCES,
    discriminate_ngram_formula, ngram_formula_indices)
B=10000224; ROWS=16; TOTAL=B*ROWS
def group(start,end,window,seed_base=0,**kw):
    d={"kind":"ngram_hash","start":start,"end":end,"window":window,
       "padding":"minus1","seed_base":seed_base,"family":"mult_xor",
       "prime":0x9E3779B97F4A7C15,"init":"const_i","reverse":False,
       "after":"xor_i","final":"murmur_finalizer","modulus":B,
       "reduction":"mod","offset_per_i":B}
    d.update(kw); return d
def obs_for(spec):
    return [{"sequence":list(s),
             "ids":[ngram_formula_indices(spec,list(s)[:p+1],ROWS,TOTAL)
                    for p in range(len(s))]}
            for s in PLE_PROBE_SEQUENCES]
def gguf_bytes():
    def string(x): b=x.encode(); return struct.pack("<Q",len(b))+b
    meta=[("general.architecture",8,string("qwen4exp")),
          ("general.alignment",4,struct.pack("<I",32)),
          ("qwen4exp.ple_hash_seed",10,struct.pack("<Q",424242)),
          ("qwen4exp.ngram_table_size",4,struct.pack("<I",10000224)),
          ("qwen4exp.ple_primes",9,struct.pack("<IQ",4,2)+
           struct.pack("<II",1000003,999999937)),
          ("tokenizer.ggml.tokens",9,struct.pack("<IQ",8,3)+
           b"".join(string(t) for t in ("a","bb","ccc"))),
          ("qwen4exp.context_length",4,struct.pack("<I",262144))]
    out=b"GGUF"+struct.pack("<IQQ",3,1,len(meta))
    for k,t,v in meta: out+=string(k)+struct.pack("<I",t)+v
    out+=string("token_embd.weight")+struct.pack("<I",2)
    out+=struct.pack("<QQ",4,2)+struct.pack("<IQ",0,0)
    out+=b"\0"*((-len(out))%32)+b"\0"*32
    return out
class T(unittest.TestCase):
    def test_metadata_parse_highlights_constants(self):
        with tempfile.NamedTemporaryFile(suffix=".gguf",
                                         delete=False) as f:
            f.write(gguf_bytes()); path=f.name
        try:
            wm=WeightMap(path)
            self.assertEqual(wm.metadata["qwen4exp.ple_hash_seed"],
                             424242)
            self.assertEqual(wm.metadata["general.architecture"],
                             "qwen4exp")
            self.assertEqual(wm.metadata["tokenizer.ggml.tokens"]
                             ["len"],3)
            hi=metadata_highlights(wm.metadata)
            self.assertIn("qwen4exp.ple_hash_seed",hi)
            self.assertIn("qwen4exp.ngram_table_size",hi)
            consts=metadata_constants(wm.metadata,cap=8,
                                      highlighted_only=True)
            self.assertIn(424242,consts)
            self.assertIn(10000224,consts)
            self.assertNotIn(262144,consts)
            wm.close()
        finally: os.unlink(path)
    def test_token_plus1_vocab_plus1_padding_exact(self):
        spec={"kind":"ngram_hash_split","groups":[
            group(0,8,2,padding="vocab_plus1",token_offset=1),
            group(8,16,3,seed_base=8,padding="vocab_plus1",
                  token_offset=1,family="weighted_sum",
                  prime=1000003,final="splitmix64")]}
        found,d=discriminate_ngram_formula(obs_for(spec),ROWS,TOTAL)
        self.assertIsNotNone(found)
        for o in obs_for(spec):
            for p in range(len(o["sequence"])):
                self.assertEqual(ngram_formula_indices(
                    found,o["sequence"][:p+1],ROWS,TOTAL),o["ids"][p])
    def test_metadata_prime_exact(self):
        # prime only reachable via extra_consts (metadata harvest)
        spec={"kind":"ngram_hash_split","groups":[
            group(0,8,2,prime=999999937),
            group(8,16,3,seed_base=8,prime=999999937,
                  family="weighted_sum",final="splitmix64")]}
        found,d=discriminate_ngram_formula(
            obs_for(spec),ROWS,TOTAL,extra_consts=[999999937])
        self.assertIsNotNone(found)
    def test_no_false_with_metadata_consts(self):
        obs=[{"sequence":list(s),
              "ids":[[i*B+999+i for i in range(ROWS)] for _ in s]}
             for s in PLE_PROBE_SEQUENCES]
        spec,d=discriminate_ngram_formula(
            obs,ROWS,TOTAL,extra_consts=[424242])
        self.assertIsNone(spec)
if __name__=="__main__": unittest.main()
