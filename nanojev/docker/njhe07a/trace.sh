#!/bin/bash
# Optional installed Nsight only. No installation or host privilege changes.
set -euo pipefail
if ! command -v nsys >/dev/null; then
  echo NJHE07A_TRACE_UNAVAILABLE
  exit 3
fi
export NJHE07A_KERNEL_TRACE=1
nsys profile --capture-range=cudaProfilerApi --capture-range-end=stop --trace=cuda --sample=none --cpuctxsw=none --force-overwrite=true --output=/work/njhe07a-trace "$@"
nsys stats --report cuda_gpu_kern_sum --format csv /work/njhe07a-trace.nsys-rep | tee /work/kernel-summary.csv
grep -q 'Instances' /work/kernel-summary.csv
grep -Eq '^"?[0-9]+(\.[0-9]+)?"?,' /work/kernel-summary.csv
nsys stats --report cuda_gpu_mem_time_sum,cuda_api_sum --format csv /work/njhe07a-trace.nsys-rep
printf '\nNJHE07A_TRACE_STATS_PASS\n'
