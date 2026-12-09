# BIN0405F — Native extrema compatibility

Scope: compiler primitive correction, not service certification. Published safe-1 remains immutable. Source baseline: main_computer_test-py2bend-20261206-142852.zip and main_computer_test-20261207-121329.zip (application sources). Verify current header bytes before replacing; do not overwrite intervening compiler changes.

Baseline SHA-256:
- tools/python3_to_bend2/service_objects.h: d31fe55b1b40d09f5f7603cdfc7f6d09f96215356bd7bc5470fc648b01f4867b
- tools/python3_to_bend2/service_datetime.h: 2fbe6de8c9ccdaa9c44e12f826f1661b10da6d0d44b17089dc2d33c4cc92aaec

Observed managed trace: command=max, objects=4934/65536, bytes=1610877/67108864. Native integer branch accepts integer inputs; the noninteger fallback accepted only small integers. The application's ordinary startup clamps use finite floats, including MainComputerConfig.from_env. Source review of the conservative 27-module Stable Hub deployment closure found 92 direct calls (68 max, 24 min), all with two positional arguments. The MSK lifetime path also selects between two datetimes. This lexical census is not dynamic reachability or type proof.

Correct the common two-argument primitive, not the service code: finite binary64 and exact integers (including bool and admitted bigint); preserve selected input handles, first argument on ties, signed zero and exact integer/float ordering without narrowing the integer through double. Also support two admitted datetimes with existing UTC microsecond ordering and refuse mixed naive/aware comparison. Other orderable Python types, nonfinite values, key and iterable forms remain outside this patch's scope. No runtime limits changed. No temporal changes. No changes to the published artifact or installer.

Validation in local Linux: unmodified runtime reproduced a refusal in the new differential test. Patched runtime passed six selected C-backed pytest tests (three new and three existing) in 57.74 seconds; 72 deselected. The new cases use the actual native object runtime, CPython selection oracles, source-derived startup clamp literals, exact mixed-number boundary cases and MSK-style datetime expiry. This is not full translated Bend startup or service acceptance. Windows host pytest skips the native C fixture; run with the existing certified Linux compiler image.

PowerShell from repository root:

```powershell
$root = (Get-Location).Path
$reports = Join-Path $root 'runtime\reports'
docker run --rm --pull=never --network none `
    --mount "type=bind,source=$root,target=/workspace,readonly" `
    --mount "type=bind,source=$reports,target=/workspace/runtime/reports" `
    --workdir /workspace --entrypoint python `
    main-computer/py2bend:2.0.40-lean4.34.0 `
    -m pytest -q -p no:cacheprovider --confcutdir=tests `
    tests/test_python3_to_bend2_slh_extrema.py `
    tests/test_python3_to_bend2_service_objects.py `
    -k 'extrema or startup_clamps or datetime_native_primitives or binary64_complex_exact_bits or exact_integer_storage' `
    --junitxml=runtime/reports/native-managed/BIN0405F-primitives.xml
```

Require six passes and zero skips. Before a full compilation, audit the remaining reachable startup primitive domains and determine which retained component build recipes are unchanged. Any object compiled with modified runtime bytes must be rebuilt; never relabel a stale ELF. Test a newly linked local candidate under managed isolation before publishing another release; the receiver pinned to safe-1 cannot validate that candidate without explicit candidate-lane support. No production promotion.
