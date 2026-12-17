#!/bin/sh
# autoinstall late-commands (installer environment; the new system is mounted on /target)
set -eu
LOG=/cdrom/relaptop/install-log
mount -o remount,rw /cdrom 2>/dev/null || true
mkdir -p "$LOG"
exec >"$LOG/late.log" 2>&1
set -x
date -u

M=/target/root/relaptop
rm -rf "$M"; mkdir -p "$M/headers"
cp -R /cdrom/relaptop/debs "$M/"
cp /cdrom/relaptop/late.sh /cdrom/relaptop/vars.env /cdrom/relaptop/60-wifi.yaml /cdrom/relaptop/authorized_keys "$M/"
# Kernel headers from the ISO pool, used by late.sh only if the installed kernel has none.
find /cdrom/pool -name 'linux-headers-6.*' -name '*.deb' -exec cp {} "$M/headers/" \;
ls "$M/headers"

curtin in-target --target=/target -- bash /root/relaptop/late.sh

cp "$M/late-inner.log" "$LOG/" 2>/dev/null || true
date -u > /cdrom/.relaptop-installed
echo "late OK"
sync
