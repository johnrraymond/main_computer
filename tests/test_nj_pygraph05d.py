import struct, unittest
import numpy as np
from tools.nj_pygraph.ple import auto_validate, adapt_contract, SUPPORTED_OPS

def contract(producer_params=True):
    eps = struct.unpack("<I", struct.pack("<f", 1e-6))[0]
    ops = [
        {"index":0,"name":"n0","op":"MUL_MAT","type":0,"shape":[2048,1,1,1],
         "strides":[4,8192,8192,8192],"params":[0]*16,"placement":"CUDA_Host",
         "sources":[{"kind":"weight","ref":"blk.1.ple_value.weight"},
                    {"kind":"input","ref":"ple_embd"}]},
        {"index":1,"name":"n1","op":"MUL","type":0,"shape":[2048,4,1,1],
         "strides":[4,8192,32768,32768],"params":[0]*16,"placement":"CUDA_Host",
         "sources":[{"kind":"input","ref":"node_160"},
                    {"kind":"weight","ref":"blk.1.ple_norm_query.weight"}]},
        {"index":2,"name":"n2","op":"TRANSPOSE","type":0,"shape":[1,8192,1,1],
         "strides":[32768,4,32768,32768],"params":[0]*16,"placement":"CUDA_Host",
         "sources":[{"kind":"region","ref":1}]},
        {"index":3,"name":"n3","op":"CONV_2D_DW","type":0,"shape":[1,1,8192,1],
         "strides":[4,4,4,32768],"params":[1,1,0,0,3,1]+[0]*10,
         "placement":"CUDA_Host",
         "sources":[{"kind":"weight","ref":"blk.1.ple_conv1d.weight"},
                    {"kind":"input","ref":"node_179 (reshaped)"}]},
        {"index":4,"name":"n4","op":"SQRT","type":0,"shape":[2048,4,1,1],
         "strides":[4,8192,32768,32768],"params":[0]*16,"placement":"CUDA_Host",
         "sources":[{"kind":"region","ref":1}]},
    ]
    return {"schema":"NJ_PYGRAPH05C-PLE-CONTRACT-1","layer":1,
        "op_sequence_consistent":True,
        "weights":{"blk.1.ple_value.weight":{},
                   "blk.1.ple_norm_query.weight":{},
                   "blk.1.ple_conv1d.weight":{}},
        "inputs":{
            "ple_embd":{"shape":[2048,1,1,1],"producer_op":"RESHAPE"},
            "node_160":{"shape":[2048,4,1,1],"producer_op":"RMS_NORM",
                        "producer_params":[eps]+[0]*15 if producer_params else None},
            "node_179 (reshaped)":{"shape":[10,1,8192,1],
                                   "producer_op":"RESHAPE"}},
        "ops":ops,
        "outputs":[
            {"region_index":2,"consumer_op":"CONCAT",
             "consumer_shape":[10,8192,1,1]},
            {"region_index":4,"consumer_op":"ADD",
             "consumer_shape":[2048,4,1,1]}],
        "insertion_point":None,"combine":None,"input_semantics":None,
        "state_semantics":None,"axis2_layout":None}

class Ple05dTests(unittest.TestCase):
    def test_supported_ops(self):
        self.assertTrue({"CONV_2D_DW","SQRT"} <= SUPPORTED_OPS)
    def test_auto_validate_from_evidence(self):
        c = auto_validate(contract())
        self.assertEqual(c["insertion_point"], "post_block")
        self.assertEqual(c["combine"], "add")
        self.assertAlmostEqual(c["query_eps"], 1e-6, places=9)
    def test_missing_producer_params_fail_closed(self):
        with self.assertRaises(RuntimeError):
            auto_validate(contract(producer_params=False))
    def test_wrong_consumer_structure_fail_closed(self):
        c = contract(); c["outputs"][1]["consumer_op"] = "MUL"
        with self.assertRaises(RuntimeError):
            auto_validate(c)
    def test_adapt_candidate_inputs_only(self):
        a = adapt_contract(contract())
        self.assertEqual(set(a["inputs"]),
                         {"ple_embd","residual","conv_history"})
        ops = [o["op"] for o in a["ops"]]
        self.assertIn("RMS_NORM", ops); self.assertIn("CONCAT", ops)
        self.assertIn("CONV_2D_DW", ops)
        # topological: every region ref points backward
        for o in a["ops"]:
            for s in o["sources"]:
                if s["kind"] == "region":
                    self.assertLess(s["ref"], o["index"])
        self.assertEqual(a["ops"][a["aux_output_index"]]["op"],
                         "TRANSPOSE")
if __name__ == "__main__":
    unittest.main()
