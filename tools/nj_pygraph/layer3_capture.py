"""NJ_PYGRAPH05A layer-3 graph-metadata capture (metadata only).

Extracts operation names/params, source relationships, shapes, strides,
types, weight identities, RoPE/indexer/KV/placement clues from the installed
worker via the existing cb_eval callback machinery. Tensor DATA is never read
in scheduler ask callbacks; only header metadata is recorded, and no captured
intermediate activation becomes a candidate graph input. Output is a contract
candidate JSON for human/audit validation, not arithmetic qualification.
"""
import json, os
from pathlib import Path
from .gguf import require

INTEREST = ("blk.3.", "attn", "rope", "indexer", "k_cache", "v_cache",
            "cache_k", "cache_v", "q-3", "k-3", "v-3")

def is_layer3(name, sources=()):
    blob = name + " " + " ".join(sources)
    return any(k in blob for k in INTEREST)

def summarize(records):
    """Pure: derive contract clues + missing fields from metadata records."""
    ops = sorted({r["op"] for r in records})
    weights = sorted({s for r in records for s in r.get("sources", [])
                      if s.startswith("blk.3.")})
    rope = [r for r in records if "ROPE" in r["op"].upper()]
    indexer = [r for r in records if "index" in (r["name"] + r["op"]).lower()
               or r["op"].upper() in ("ARGSORT", "TOP_K", "GET_ROWS")]
    kv = [r for r in records if "cache" in r["name"].lower()]
    return {"records": len(records), "ops": ops, "weights": weights,
            "rope_records": rope, "indexer_records": indexer,
            "kv_records": kv,
            "placements": sorted({r.get("placement", "") for r in records}),
            "arithmetic_status": "BLOCKED: capture is metadata only",
            "formal_qualification_status": "BLOCKED"}

def main():
    """Live capture via reusable capture_api (NJ_PYGRAPH05B)."""
    from .capture_api import run_layer3_capture
    return run_layer3_capture()
