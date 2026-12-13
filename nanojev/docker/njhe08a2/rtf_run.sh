#!/bin/bash
set -euo pipefail
export GOMAXPROCS=4 GOMEMLIMIT=9GiB
export NJHE_PAYLOAD=/out/payload.bin
memfile() { for f in "$@"; do if [ -r "$f" ]; then cat "$f"; return; fi; done; echo -1; }
monitor() {
  while true; do
    printf 'NJHE_MEMORY %s %s\n' "$(memfile /sys/fs/cgroup/memory.current /sys/fs/cgroup/memory/memory.usage_in_bytes)" "$(memfile /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory/memory.max_usage_in_bytes)"
    sleep 2
  done
}
monitor & monitor_pid=$!
finish() { kill "$monitor_pid" 2>/dev/null || true; wait "$monitor_pid" 2>/dev/null || true; memfile /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory/memory.max_usage_in_bytes > /out/container-peak-bytes.txt; if [ -r /sys/fs/cgroup/memory.events ]; then cat /sys/fs/cgroup/memory.events; fi; }
trap finish EXIT
printf 'NJHE_STAGE build checkout\n'
cd /tmp
git clone --depth 1 https://github.com/KAIST-CryptLab/RtF-Transciphering.git rtf
cd rtf
test -n "$NJHE_REVISION"
if [ "$(git rev-parse HEAD)" != "$NJHE_REVISION" ]; then git fetch --depth 1 origin "$NJHE_REVISION"; git checkout --detach FETCH_HEAD; fi
test "$(git rev-parse HEAD)" = "$NJHE_REVISION"
git rev-parse HEAD > /out/upstream-commit.txt
sha256sum go.mod go.sum > /out/dependencies.sha256
cp /adapter/rtf_smoke_test.go ckks_fv/nanojev_smoke_test.go
printf 'NJHE_STAGE build compile\n'
go test -c -o /tmp/njhe-rtf.test ./ckks_fv
printf 'NJHE_STAGE setup launch\n'
/tmp/njhe-rtf.test -test.run '^TestNanoJevSmokeIngress$' -test.v -test.timeout "${NJHE_TEST_TIMEOUT}s"
