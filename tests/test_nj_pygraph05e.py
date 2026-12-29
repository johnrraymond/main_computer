import unittest
from tools.nj_pygraph.gguf import WeightMap, canonical_weight_name

class ViewSuffixTests(unittest.TestCase):
    def test_strips_each_suffix(self):
        base = "blk.1.ple_conv1d.weight"
        for suffix in (" (reshaped)", " (transposed)", " (cont)"):
            self.assertEqual(canonical_weight_name(base + suffix), base)
    def test_strips_stacked_suffixes(self):
        self.assertEqual(
            canonical_weight_name(
                "blk.1.ple_conv1d.weight (reshaped) (transposed) (cont)"),
            "blk.1.ple_conv1d.weight")
    def test_clean_name_unchanged(self):
        self.assertEqual(canonical_weight_name("token_embd.weight"),
                         "token_embd.weight")
    def test_item_resolves_view_name(self):
        wm = object.__new__(WeightMap)
        wm.index = {"blk.1.ple_conv1d.weight": ((4, 8192, 1, 1), 1, 0)}
        wm.align = 32; wm.start = 0
        wm.m = bytes(4 * 8192 * 2)
        item = wm.item("blk.1.ple_conv1d.weight (reshaped)")
        self.assertEqual(item["name"], "blk.1.ple_conv1d.weight")
        self.assertEqual(item["shape"], (4, 8192, 1, 1))
    def test_unknown_weight_named_not_keyerror(self):
        wm = object.__new__(WeightMap); wm.index = {}
        with self.assertRaisesRegex(RuntimeError, "Unknown GGUF weight"):
            wm.item("blk.9.nope.weight (reshaped)")
if __name__ == "__main__":
    unittest.main()

from tests.test_nj_pygraph05d import contract as ple_contract
from tools.nj_pygraph.ple import adapt_contract
class ReshapedWeightWiringTests(unittest.TestCase):
    def test_conv_consumes_reshaped_region_not_base_weight(self):
        c = ple_contract()
        # insert RESHAPE of conv weight before CONV_2D_DW, as captured
        c["ops"].insert(3, {"index":3,"name":"blk.1.ple_conv1d.weight (reshaped)",
            "op":"RESHAPE","type":1,"shape":[4,1,1,8192],
            "strides":[2,8,8,8],"params":[0]*16,"placement":"CPU_Mapped",
            "sources":[{"kind":"weight","ref":"blk.1.ple_conv1d.weight"}]})
        for i,o in enumerate(c["ops"]): o["index"]=i
        c["ops"][4]["sources"][0]={"kind":"weight",
            "ref":"blk.1.ple_conv1d.weight (reshaped)"}
        c["weights"]["blk.1.ple_conv1d.weight (reshaped)"]={}
        pass  # hist region index unchanged by insert after it
        a = adapt_contract(c)
        self.assertNotIn("blk.1.ple_conv1d.weight (reshaped)", a["weights"])
        conv=[o for o in a["ops"] if o["op"]=="CONV_2D_DW"][0]
        self.assertEqual(conv["sources"][0]["kind"],"region")
        src=a["ops"][conv["sources"][0]["ref"]]
        self.assertEqual(src["op"],"RESHAPE")
        self.assertEqual(src["shape"],[4,1,1,8192])
