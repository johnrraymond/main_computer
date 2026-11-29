# Operational proof frontend

The `proof operations` command extends the existing scalar proof pipeline with a
restricted symbolic lowering of *complete local operations*. It does not invoke
SEH or Stable Hub, and does not change their source, deployment, proof inventories
or existing mutation benchmarks.

## Verify

```powershell
python -m tools.python3_to_bend2 proof operations --wsl --timeout 600
python -m tools.python3_to_bend2 proof audit --entry main_computer/stable_hub.py
```

The first command generates 12 independent cases (1 positive, 8 falsified laws,
3 unsupported-source refusals) with a running progress counter. It uses the
existing `--verdict` and compiled Bend differential gate, not a substitute for
Lean. A passing operational gate establishes only the local operation subset.
The second command is a static dependency and syntax census, not a proof or
runtime deployment closure. Both commands write reports under `runtime/reports`.

To check another restricted source file:

```powershell
python -m tools.python3_to_bend2 proof check --source path/to/program.py --wsl --timeout 600
```

Mark the operations using `from tools.python3_to_bend2.proof_operations import
operation` and `@operation`; import `Nat, theorem, assume, prove` from the existing
proof API. Use `@theorem` laws exactly as before. `operation` is an identity
decorator in Python; it does not change the function's behavior. The operational
book uses the same scalar IR, emitter, independent kernel and native executable
runner as the previous proof system. It also regenerates the source, lowering,
IR, operational mapping, finite correspondence and native execution bundles
for integrity checks. Existing `proof verify --bundle ...` works unchanged.

## Supported subset

- Scalar `Nat` and `bool` parameters and results; local sequential assignments,
  arithmetic `+`, `*`, comparisons and conditional control flow.
- Non-escaping local lists and dictionaries containing scalar values, including
  aliasing, independent shallow copies, lookup, static-key updates and deletion,
  `append`, `pop`, `len`, dictionary membership and `get` with explicit default.
- Statically bounded nonnegative `range` loops (at most 16 iterations), including
  `break`, `continue`, `else` and early return. Local collections have a 32-entry
  bound; indexes and dictionary keys are statically known on each path.
- Explicit `ValueError()` and `RuntimeError()` paths, named handlers,
  `try/except/else/finally`, including cleanup on return and loop control.
  Every reachable symbolic path must return a scalar. Arbitrary implicit
  exceptions, exception objects, escaping exceptions and effectful callees
  are not supported. Potential missing keys/indexes are refused, not silently
  modeled as successful operations.
- Calls to preceding proven-subset functions; no general recursion, global heap,
  mutable arguments, objects crossing function boundaries, arbitrary modules,
  dynamic dispatch, I/O, task scheduling, persistent transactions or FFI.

The lowerer tracks local object identity, symbolic scalars and control outcomes
through paths, then emits pure functions. A bound violation or unsupported
construct refuses compilation. It does not truncate a computation. The original
Python is independently compared against the lowered Python and IR before
kernel verification, on every Boolean input combination and sampled Nat inputs.
The scalar proof checker can establish quantified Nat laws when its proof
strategy succeeds. The translation pass itself is not formally proven; neither
is compiler/runtime correctness. Generated finite correspondence laws are exact
for all-Boolean function inputs, not for arbitrary Nat inputs or general Python.

## Stable Hub readiness

Use `proof audit --entry` for any Python entry point. It inventories local files
reachable through syntactically visible imports, includes package initializers,
records hashes and source locations, and lists imports without a local file.
It never imports or executes application modules. Conditional imports can
overapproximate the runtime closure; dynamic imports and external contracts
are not resolved. The census is not proof coverage or native translation.
FoundationDB transactions, Temporal, networking, threading, cryptography and
other effects remain important independent obligations for Stable Hub.

The SEH proof and mutation inventories are frozen; `proof seh-systematic`
remains the existing acceptance benchmark. The short `proof operations`
command is deliberately separate from the previous `proof complete` campaign
so a compiler change need not rerun hundreds of SEH mutations during development.
