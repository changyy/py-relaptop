#!/bin/sh
# autoinstall early-commands (Ubuntu installer environment, disks untouched so far)
# 1. Safety: the disk must look exactly like relaptop left it, or the installation stops.
# 2. Write the real partition sizes into /autoinstall.yaml (subiquity reloads it after early-commands).
set -eu
D=/dev/sda
LOG=/cdrom/relaptop/install-log
mount -o remount,rw /cdrom 2>/dev/null || true
mkdir -p "$LOG"
exec >"$LOG/early.log" 2>&1
set -x
date -u

lsblk -b -o NAME,SIZE,FSTYPE,LABEL,PARTTYPE "$D"
fail() { echo "ABORT: $*"; echo "$*" > "$LOG/ABORTED"; sync; exit 1; }   # error-commands save logs and reboot

[ "$(lsblk -no PARTTYPE ${D}1)" = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b" ] || fail "sda1 is not the EFI partition"
[ "$(lsblk -no FSTYPE ${D}2)" = "apfs" ]       || fail "sda2 is not APFS (macOS)"
[ "$(lsblk -no LABEL ${D}3)" = "RELAPTOP" ]    || fail "sda3 is not RELAPTOP"
[ ! -b "${D}4" ]                               || fail "sda4 exists already"

for n in 1 2 3; do
  s="$(blockdev --getsize64 ${D}$n)"
  sed -i "s/SIZE_P${n},/${s},/" /autoinstall.yaml
done

# p4 (Ubuntu root): after sda3 to the end of the disk, start aligned to 1 MiB, minus the backup GPT
# (34 sectors) and 1 MiB of slack. /sys reports start and size in 512-byte sectors.
P3_END=$(( $(cat /sys/block/sda/sda3/start) + $(cat /sys/block/sda/sda3/size) ))
P4_START=$(( (P3_END + 2047) / 2048 * 2048 ))
DISK_END=$(( $(cat /sys/block/sda/size) - 34 ))
P4_SECTORS=$(( (DISK_END - P4_START) / 2048 * 2048 - 2048 ))
[ "$P4_SECTORS" -gt $(( 20 * 1024 * 1024 * 2 )) ] || fail "less than 20 GiB free for Ubuntu (${P4_SECTORS} sectors)"
sed -i "s/SIZE_P4,/$(( P4_SECTORS * 512 )),/" /autoinstall.yaml
grep -n 'size:' /autoinstall.yaml
! grep -q "size: SIZE_P[0-9]" /autoinstall.yaml || fail "could not fill in partition sizes"
echo "early OK"
sync
