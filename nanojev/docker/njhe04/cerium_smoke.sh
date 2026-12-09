#!/usr/bin/env bash
# Isolated upstream compiler/runtime smoke. Never declares Qwen success based on a tutorial.
set -euo pipefail
report_dir="${1:?report directory}"
revision="${2:-main}"
seconds="${3:-1800}"
threads="${4:-2}"
memory="${5:-18g}"
no_build="${6:-0}"
mkdir -p "$report_dir"
report_dir="$(cd "$report_dir" && pwd)"
workspace="${HOME}/.cache/nanojev-njhe04/cerium"
mkdir -p "$(dirname "$workspace")"
stamp="$(date -u +%Y%m%d%H%M%S)-$$"
container="nanojev-njhe04-cerium-$stamp"
status='RUNNING'; stage='initialization'; commit=''; image=''; passed=0; bootstrap_pass=false; bootstrap_error=null; bootstrap_ms=null
write_report() {
    # All report fields are controlled identifiers, no untrusted text interpolation.
    printf '{\n  "schema": "nanojev.he04.cerium.v1",\n  "status": "%s",\n  "stage": "%s",\n  "source_commit": "%s",\n  "image": "%s",\n  "verified_gpu_examples": %s,\n  "gpu_bootstrap_pass": %s,\n  "bootstrap_max_abs_error": %s,\n  "bootstrap_average_ms": %s,\n  "cuda_architecture": 86,\n  "security_audit": "NOT_PERFORMED",\n  "target": "Qwen/Qwen3-0.6B",\n  "encrypted_full_backbone_pass": false,\n  "automatic_qwen_importer": "NOT_ESTABLISHED",\n  "production_modified": false\n}\n' "$status" "$stage" "$commit" "$image" "$passed" "$bootstrap_pass" "$bootstrap_error" "$bootstrap_ms" > "$report_dir/report.json.tmp"
    mv "$report_dir/report.json.tmp" "$report_dir/report.json"
}
cleanup() { docker rm -f "$container" >/dev/null 2>&1 || true; }
finish() { local code=$?; if [[ "$status" == RUNNING ]]; then status='FRONTIER_STAGE_FAIL'; fi; write_report; cleanup; echo "NJHE04 CERIUM $status stage=$stage exit=$code report=$report_dir"; }
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
run() {
    stage="$1"; shift; write_report
    echo "NJHE04 CERIUM $stage"
    local start=$SECONDS code=0
    timeout --signal=TERM --kill-after=15 "$seconds" "$@" > "$report_dir/$stage.log" 2>&1 || code=$?
    printf '%s\t%s\t%s\n' "$stage" "$code" "$((SECONDS-start))" >> "$report_dir/timing.tsv"
    if ((code != 0)); then
        tail -n 35 "$report_dir/$stage.log" >&2 || true
        if ((code == 124 || code == 137)); then status='FRONTIER_TIME_OR_MEMORY_LIMIT'; else status='FRONTIER_STAGE_FAIL'; fi
        return "$code"
    fi
}
write_report
run docker_engine docker info --format '{{.OSType}}'
grep -qx linux "$report_dir/docker_engine.log" || { status='BLOCKED_LINUX_DOCKER'; exit 1; }
# Clone in WSL's Linux filesystem, not in the repository or Windows filesystem.
if [[ ! -d "$workspace/.git" ]]; then
    run clone git clone --no-checkout https://github.com/CMU-CAOS/Cerium.git "$workspace"
    run checkout git -C "$workspace" checkout --detach "$revision"
else
    # No silently switching or overwriting source; keep the exact cached commit.
    if [[ "$revision" != main ]]; then
        actual="$(git -C "$workspace" rev-parse HEAD)"
        wanted="$(git -C "$workspace" rev-parse "$revision" 2>/dev/null || true)"
        [[ "$wanted" == "$actual" ]] || { status='BLOCKED_CACHED_COMMIT_MISMATCH'; exit 1; }
    fi
fi
commit="$(git -C "$workspace" rev-parse HEAD)"
image="nanojev-njhe04-cerium:${commit:0:12}"
run submodules git -C "$workspace" submodule update --init --recursive
# Save evidence of the available DSL/frontends. A grep hit is not evidence of an importer.
git -C "$workspace" grep -n -E 'torch[.]export|torch_mlir|import_onnx|from_onnx|from_torch|Qwen3|qwen3' -- cerium benchmarks examples > "$report_dir/frontend-candidates.txt" || true
if [[ "$no_build" != 1 ]]; then
    run image_build docker build -t "$image" "$workspace/docker"
fi
run gpu_visibility docker run --rm --name "$container" --gpus device=0 --network none "$image" nvidia-smi --query-gpu=name,memory.total,memory.free,driver_version --format=csv
# All runtime containers use a consistent absolute Linux path. Only this disposable container name is cleaned up.
base=(docker run --rm --init --name "$container" --memory "$memory" --memory-swap "$memory" -v "$workspace:/cerium" -w /cerium)
libs=(-e PYTHONPATH=/cerium:/cerium/build/cerium/python -e LD_LIBRARY_PATH=/cerium/build/cerium/runtime)
if [[ "$no_build" != 1 ]]; then
    # Mirror upstream's two Python builds; bound build parallelism on this laptop.
    run native_build "${base[@]}" "$image" bash -euc '
        for py in 3.10 3.12; do
            cmake -S /cerium -B /cerium/build -DCMAKE_BUILD_TYPE=Release -DPython3_EXECUTABLE=/usr/bin/python${py} -DPython3_LIBRARY=/usr/lib/python${py} -DCERIUM_DEBUG_EXEC=OFF -DCERIUM_DEBUG_COMPILER=OFF -DCMAKE_CUDA_ARCHITECTURES=86
            cmake --build /cerium/build --target all --parallel "$1"
        done
        CERIUM_IN_CONTAINER=1 bash ./activate_cerium_venv.sh
    ' bash "$threads"
fi
# Build generated kernels for the actual laptop GPU, not the upstream
# Makefiles' default 80/90/100 architectures. Bound make parallelism as well.
for example in addition rotation relinearization rescale; do
    run "compile_$example" "${base[@]}" "${libs[@]}" "$image" bash -euc '
        cd /cerium/examples
        /cerium/venv_cerium/bin/python3 -m "examples.$1.program" --gpus 1
        shopt -s nullglob
        root="$1/outputs/$1"
        dirs=("$root"/*_1gpus)
        ((${#dirs[@]} > 0))
        for dir in "${dirs[@]}"; do
            name="${dir##*/}"
            make -j1 build_dir output_dir "FNAME=$name" "DIRNAME=$root" CUDA_ARCHITECTURES=86
            make -j"$2" all "FNAME=$name" "DIRNAME=$root" CUDA_ARCHITECTURES=86
            mkdir -p "$root/compiled/$name"
            cp -a "$dir/output/." "$root/compiled/$name/"
        done
    ' bash "$example" "$threads"
    run "evaluate_$example" "${base[@]}" --gpus device=0 --network none "${libs[@]}" "$image" bash -euc 'cd /cerium/examples; /cerium/venv_cerium/bin/python3 -m "examples.$1.runner" --gpus 1' bash "$example"
    # Upstream asserts numerical equivalence. Reject missing numerical evidence.
    grep -Eq 'maximum absolute error: [0-9]' "$report_dir/evaluate_$example.log" || { status='FAIL_MISSING_NUMERICAL_EVIDENCE'; exit 1; }
    passed=$((passed+1)); write_report
done
# Run the actual upstream 32K-slot / 33-level bootstrapping program, but only
# compile the one-GPU variant. Do not start upstream's persistent Docker builder
# or generate artifacts for 2/4/8 GPUs on a single-GPU laptop.
run compile_bootstrap "${base[@]}" "${libs[@]}" "$image" bash -euc '
    cd /cerium/benchmarks/bootstrap_32K
    /cerium/venv_cerium/bin/python3 bootstrap.py --gpus 1
    name=bootstrap_32Kslots_33levels_1gpus
    make -j1 build_dir output_dir "FNAME=$name" DIRNAME=outputs CUDA_ARCHITECTURES=86
    make -j"$1" all "FNAME=$name" DIRNAME=outputs CUDA_ARCHITECTURES=86
    mkdir -p "outputs/compiled/$name"
    cp -a "outputs/$name/output/." "outputs/compiled/$name/"
' bash "$threads"
run evaluate_bootstrap "${base[@]}" --gpus device=0 --network none "${libs[@]}" -e CERIUM_RUNTIME_NUM_ITERS=3 "$image" bash -euc '
    cd /cerium/benchmarks/bootstrap_32K
    /cerium/venv_cerium/bin/python3 -u bootstrap_runner.py --gpus 1
'
# The upstream bootstrap runner prints error but does not assert a bound.
# Require finite, nonnegative error <= 1e-3 on the unit-magnitude input,
# and a positive runtime measurement. JSON numeric syntax is normalized by awk.
stage=verify_bootstrap; write_report
bootstrap_error=$(awk '/^Max Absolute Error: / {v=$4; sub(/,$/,"",v); last=v} END {if(last ~ /^[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$/) printf "%.12g",last+0; else print "null"}' "$report_dir/evaluate_bootstrap.log")
bootstrap_ms=$(awk '/Average Execution Time =/ {sub(/^.*Average Execution Time = */ , ""); sub(/ milliseconds.*$/, ""); if ($0 ~ /^[0-9]+([.][0-9]+)?([eE][+-]?[0-9]+)?$/) last=$0} END {if(last != "") printf "%.12g",last+0; else print "null"}' "$report_dir/evaluate_bootstrap.log")
if [[ "$bootstrap_error" == null || "$bootstrap_ms" == null ]]; then
    status='FAIL_MISSING_BOOTSTRAP_EVIDENCE'; exit 1
fi
if ! awk -v e="$bootstrap_error" -v t="$bootstrap_ms" 'BEGIN {exit !(e >= 0 && e <= 0.001 && t > 0 && t < 1e12)}'; then
    status='FRONTIER_BOOTSTRAP_ACCURACY_OR_TIMING'; exit 1
fi
bootstrap_pass=true; write_report
stage='full_qwen_import'
status='PASS_GPU_QUALIFICATION_QWEN_IMPORTER_UNESTABLISHED'
write_report
printf '%s\n' 'Four encrypted GPU controls and the upstream 32K-slot bootstrap benchmark passed. No automatic Qwen3 PyTorch importer or full encrypted backbone has been demonstrated.' > "$report_dir/full_qwen_import.log"
exit 0
