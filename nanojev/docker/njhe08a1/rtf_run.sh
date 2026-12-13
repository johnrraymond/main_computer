#!/bin/bash
set -euo pipefail
peak() { for f in /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory/memory.max_usage_in_bytes; do if [ -r "$f" ]; then cat "$f" > /out/container-peak-bytes.txt; break; fi; done; }
trap peak EXIT
cd /tmp
git clone --depth 1 https://github.com/KAIST-CryptLab/RtF-Transciphering.git rtf
cd rtf
if [ -n "${NJHE_REVISION:-}" ]; then git fetch --depth 1 origin "$NJHE_REVISION"; git checkout --detach FETCH_HEAD; test "$(git rev-parse HEAD)" = "$NJHE_REVISION"; fi
git rev-parse HEAD > /out/upstream-commit.txt
cp /adapter/rtf_smoke_test.go ckks_fv/nanojev_smoke_test.go
sha256sum go.mod go.sum > /out/dependencies.sha256
export GOMAXPROCS=4
export NJHE_PAYLOAD=/out/payload.bin
# Only the named adapter test; never execute upstream synthetic benchmarks.
go test ./ckks_fv -run '^TestNanoJevSmokeIngress$' -count=1 -v -timeout "${NJHE_TEST_TIMEOUT}s"
