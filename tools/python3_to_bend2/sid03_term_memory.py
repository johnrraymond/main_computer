"""SID03C experimental term-key lifetime policy for pinned Bend 2.0.40.

Only object-key memo tables whose consumers use get/set are weakened. A
reachable key always preserves its exact value, including pre-opened binders.
Do not clear identity-bearing tables or change folding, checking, ownership,
fixed-point termination, constants, probe indices, or the output graph.
Counts are cumulative operations, not a live-entry or per-cache byte estimate.
"""
from . import b03v7_bend_perf_smoke as v7

POLICY = 'weak-term-keys-v1'
WEAK_VALUE_POLICY = 'weak-term-keys+weak-memo-values-v1'
# Recomputable pure memo tables; opens excluded (binder identity load-bearing).
WEAK_VALUE_TABLES = ('teles', 'uses', 'spines', 'ground')
# Match only the property declarations; the pinned source digest is independently
# verified by Scope.prepare before these exact, fail-closed changes are applied.
TABLES = ('teles', 'opens', 'uses', 'spines', 'ground')

SUPPORT = r'''
const sid03MemoCounts: Record<string, {reads: number, hits: number, writes: number}> = Object.create(null);
class Sid03Memo<K extends object, V> extends WeakMap<K, V> {
  private readonly stats: {reads: number, hits: number, writes: number};
  constructor(name: string) {
    super();
    this.stats = sid03MemoCounts[name] = {reads: 0, hits: 0, writes: 0};
  }
  override get(key: K): V | undefined {
    const value = super.get(key);
    this.stats.reads++;
    if (value !== undefined) this.stats.hits++;
    return value;
  }
  override set(key: K, value: V): this {
    this.stats.writes++;
    return super.set(key, value);
  }
}
class Sid03WeakValueMemo<K extends object, V> extends Sid03Memo<K, any> {
  override get(key: K): V | undefined {
    const stored = super.get(key);
    if (stored instanceof WeakRef) return stored.deref();
    return stored;
  }
  override set(key: K, value: V): this {
    const stored = (value !== null && (typeof value === "object" || typeof value === "function"))
      ? new WeakRef(value as object) : value;
    return super.set(key, stored);
  }
}
function sid03Memory(force: boolean): void {
  const runtime = (globalThis as any).Bun;
  const before = process.memoryUsage();
  const collect = force || before.rss >= 4 * 1073741824;
  if (collect) {
    if (!runtime || typeof runtime.gc !== "function") throw new Error("SID03C Bun GC unavailable");
    runtime.gc(true);
  }
  const after = process.memoryUsage();
  v7("TERM_MEMORY", {pass: v7Pass, units_emitted: v7Units,
    gc_requested: collect, rss_before: before.rss, rss_after: after.rss,
    heap_before: before.heapUsed, heap_after: after.heapUsed,
    memo_operations: sid03MemoCounts, probe_count: PROBES.length,
    literal_steps: FL.steps.size, constant_layouts: FL.consts.size,
    facts: FL.facts.size, units: FL.units.size});
}
'''


def transform(comp, *, weak_values=False):
    # Capture only a single-line property declaration. No blanket Map rewrite.
    import re
    for name in TABLES:
        pattern = re.compile(r'^    '+name+r': new Map(<[^\n]+>)\(\),$', re.M)
        hits = list(pattern.finditer(comp))
        if len(hits) != 1:
            raise ValueError('SID03C term cache declaration drift: '+name)
        # Refuse any additional form of access. Direct .set is needed by opens;
        # the other four caches are read/written by the existing memo helper.
        direct = list(re.finditer(r'\bFL\.'+name+r'\b', comp))
        def allowed(m):
            return (comp[m.start()-5:m.start()] == 'memo(' and comp[m.end():m.end()+1] == ',') or (
                name == 'opens' and comp[m.end():m.end()+5] == '.set(')
        if not direct or not all(allowed(m) for m in direct):
            raise ValueError('SID03C term cache access drift: '+name)
        old = hits[0].group(0)
        cls = 'Sid03WeakValueMemo' if weak_values and name in WEAK_VALUE_TABLES else 'Sid03Memo'
        comp = v7.once(comp, old, old.replace('new Map', 'new '+cls, 1).replace('(),', '("'+name+'"),'))
    comp = v7.once(comp, 'let v8Reads: Set<number> | null = null;', SUPPORT+'\nlet v8Reads: Set<number> | null = null;')
    # Keep the same explicit collection points at pass boundaries; add earlier
    # collection opportunities inside a pass and report every sampled boundary.
    start = comp.index('function v8Collect(force: boolean): void {')
    end = comp.index('\nfunction v8Has(', start)
    old = comp[start:end]
    if old.count('runtime.gc(true);') != 1 or old.count('8 * 1073741824') != 1:
        raise ValueError('SID03C compact GC anchor drift')
    comp = v7.once(comp, old, 'function v8Collect(force: boolean): void {\n  sid03Memory(force);\n}')
    comp = v7.once(comp, '++v8EmittedSinceGC >= 128', '++v8EmittedSinceGC >= 64')
    return comp
