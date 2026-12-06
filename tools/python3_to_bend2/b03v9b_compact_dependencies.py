"""Compact monotone-fact dependency storage for the pinned B03V8 emitter.
Only negative observations can invalidate a unit. Intern their strings once,
store unique numeric IDs in typed arrays, and never construct trace rows.
The original fact operations, emission order and graph closure are unchanged.
"""
from . import b03v8_selective_emission as v8
from . import b03v7_bend_perf_smoke as v7

TRACKER = r'''
let v8Reads: Set<number> | null = null;
let v8Memo = new WeakMap<Unit, Uint32Array>();
const v8KeyIds = new Map<string, number>();
const v8Keys: string[] = [];
let v8Skipped = 0, v8PassSkipped = 0, v8PassDirty = 0;
let v8PassCold = 0, v8PassWarm = 0, v8PassReads = 0;
let v8PassMissing = 0, v8PassBytes = 0, v8LiveBytes = 0;
let v8EmittedSinceGC = 0;
function v8Collect(force: boolean): void {
  // Only a resource-management change; never modify compiler state.
  const runtime = (globalThis as any).Bun;
  if (runtime && typeof runtime.gc === "function" &&
      (force || (globalThis as any).process.memoryUsage().rss > 8 * 1073741824)) {
    runtime.gc(true);
  }
}
function v8Has(key: string): boolean {
  const present = FL.facts.has(key);
  if (v8Reads !== null) {
    v8PassReads++;
    if (!present) {
      let id = v8KeyIds.get(key);
      if (id === undefined) {
        id = v8Keys.length;
        if (id >= 0xffffffff) throw new Error("B03V9B fact ID capacity exceeded");
        v8KeyIds.set(key, id);
        v8Keys.push(key);
      }
      v8Reads.add(id);
    }
  }
  return present;
}
function v8Emit(u: Unit): void {
  const previous = v8Memo.get(u);
  let dirty = false;
  if (previous !== undefined) {
    for (const id of previous) {
      if (FL.facts.has(v8Keys[id])) { dirty = true; break; }
    }
  }
  if (previous === undefined) v8PassCold++;
  else if (dirty) v8PassDirty++;
  else if (v7Pass <= V8_WARMUP) v8PassWarm++;
  else { v8PassSkipped++; v8Skipped++; return; }
  if (previous !== undefined) {
    v8LiveBytes -= previous.byteLength;
    v8Memo.delete(u);
  }
  const reads = new Set<number>();
  if (v8Reads !== null) throw new Error("B03V9B unexpected nested unit emission");
  v8Reads = reads;
  try { unit_emit(u); }
  finally { v8Reads = null; }
  const missing = Uint32Array.from(reads);
  reads.clear();
  v8Memo.set(u, missing);
  v8PassMissing += missing.length;
  v8PassBytes += missing.byteLength;
  v8LiveBytes += missing.byteLength;
  if (++v8EmittedSinceGC >= 128) { v8EmittedSinceGC = 0; v8Collect(false); }
}
'''


def compact(comp, warmup=1):
    # First apply the exact V8 transformation; replace only the tracking
    # implementation and trace allocations. All anchors fail closed.
    s = v8.selective(comp, warmup)
    s = v7.once(s, v8.TRACKER, TRACKER)
    s = v7.once(s, '    v8TraceRows = []; v8StartFacts = new Set(FL.facts);',
                '    v8PassMissing = v8PassBytes = 0;')
    start = '    const v8TracePath = process.env.B03V8_TRACE_PATH;'
    end = '    v7("PASS_END", {pass: v7Pass,'
    if s.count(start) != 1 or s.count(end) != 1:
        raise ValueError('B03V9B trace anchor drift')
    a,b=s.index(start),s.index(end)
    if a>=b:raise ValueError('B03V9B trace anchor order drift')
    s=s[:a]+'''    v8Collect(true);
    v7("COMPACT_DEPENDENCIES", {pass: v7Pass, interned_keys: v8Keys.length,
      unique_missing_observations: v8PassMissing, newly_stored_bytes: v8PassBytes,
      tracked_array_bytes_upper_bound: v8LiveBytes});
'''+s[b:]
    return s
