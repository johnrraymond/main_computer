#!/bin/sh
# BA07B1 guest init: virtio-serial bridge is the fixture protocol channel.
set -eu
export PATH=/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
finish() { sync; poweroff -f || halt -f || reboot -f; }
trap finish EXIT
mkdir -p /proc /sys /dev /tmp
mount -t proc proc /proc 2>/dev/null || true
mount -t sysfs sysfs /sys 2>/dev/null || true
mount -t devtmpfs devtmpfs /dev 2>/dev/null || true
for module in virtio_pci virtio_blk virtio_console; do
    modprobe "$module" 2>/dev/null || true
done
port=''
i=0
while [ "$i" -lt 100 ]; do
    for entry in /sys/class/virtio-ports/*; do
        if [ -f "$entry/name" ] && [ "$(cat "$entry/name")" = 'mc.agent.bridge' ]; then
            candidate="/dev/$(basename "$entry")"
            if [ -c "$candidate" ]; then port="$candidate"; break; fi
        fi
    done
    [ -n "$port" ] && break
    i=$((i+1)); sleep 0.1
done
if [ -z "$port" ]; then echo 'BA07B1 FATAL: missing guest bridge port' >&2; exit 1; fi
exec 3<> "$port"
/usr/local/bin/bastion-checkpoint-fixture <&3 >&3
