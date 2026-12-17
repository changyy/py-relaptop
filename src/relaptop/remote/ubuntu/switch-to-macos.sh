#!/bin/bash
# Ubuntu -> macOS: put macOS first in the UEFI BootOrder and restart. Lasts until you switch back.
# Installed by relaptop as /usr/local/bin/switch-to-macos (self-contained: does not need relaptop).
#   switch-to-macos               # asks, then restarts
#   switch-to-macos --yes         # no question
#   switch-to-macos --no-reboot   # only change the boot order
# Tested on MacBook Air 2014: the firmware follows BootOrder only (BootNext and efi-boot-next are ignored).
# If the macOS entry cannot boot, the firmware falls back to the next entry (Ubuntu).
set -euo pipefail

YES=false; REBOOT=true
for a in "$@"; do
  case "$a" in
    --yes|-y) YES=true ;;
    --no-reboot) REBOOT=false ;;
    *) echo "usage: switch-to-macos [--yes] [--no-reboot]"; exit 1 ;;
  esac
done

as_root() { if [[ $EUID -eq 0 ]]; then "$@"; else sudo "$@"; fi; }
command -v efibootmgr >/dev/null || as_root apt-get install -y -q efibootmgr

ORDER="$(as_root efibootmgr | awk -F': ' '/^BootOrder/ {print $2}')"
# The entry labelled "Mac OS X" that points at boot.efi on partition 2 (APFS); prefer one in BootOrder.
MAC=""
for n in ${ORDER//,/ } $(as_root efibootmgr | sed -n 's/^Boot\([0-9A-F]\{4\}\)\*.*/\1/p'); do
  line="$(as_root efibootmgr -v | grep "^Boot${n}\*" || true)"
  if [[ "$line" == *"Mac OS X"* && "$line" == *"HD(2,GPT"* && "$line" == *"boot.efi"* ]]; then MAC="$n"; break; fi
done
[[ -n "$MAC" ]] || { echo "✗ no macOS boot entry found"; as_root efibootmgr; exit 1; }

if ! $YES && [[ -t 0 ]]; then
  read -r -p "Make macOS the default system$($REBOOT && echo ' and restart now')? [y/N] " a
  [[ "$a" == [yY] ]] || { echo "cancelled"; exit 1; }
fi

NEW="$MAC"
for n in ${ORDER//,/ }; do [[ "$n" == "$MAC" ]] || NEW="$NEW,$n"; done
as_root efibootmgr -o "$NEW" >/dev/null
echo "✓ BootOrder=$(as_root efibootmgr | awk -F': ' '/^BootOrder/ {print $2}') (macOS=Boot${MAC} first)"

if $REBOOT; then
  echo "restarting..."
  as_root systemctl reboot -i   # -i: systemctl refuses to reboot while users are logged in
fi
