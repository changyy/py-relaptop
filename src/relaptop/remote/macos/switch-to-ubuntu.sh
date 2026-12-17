#!/bin/bash
# macOS -> Ubuntu: put Ubuntu first in the UEFI BootOrder and restart. Lasts until you switch back.
# Installed by relaptop as /usr/local/bin/switch-to-ubuntu (self-contained: does not need relaptop).
#   switch-to-ubuntu               # asks, then restarts
#   switch-to-ubuntu --yes         # no question
#   switch-to-ubuntu --no-reboot   # only change the boot order
# Needs `csrutil enable --without nvram` (set once in Recovery), or nvram cannot write BootOrder.
# Tested on MacBook Air 2014: once Ubuntu is in BootOrder the firmware follows BootOrder only;
# BootNext and Apple's efi-boot-next (bless --nextonly) are ignored.
set -euo pipefail

YES=false; REBOOT=true
for a in "$@"; do
  case "$a" in
    --yes|-y) YES=true ;;
    --no-reboot) REBOOT=false ;;
    *) echo "usage: switch-to-ubuntu [--yes] [--no-reboot]"; exit 1 ;;
  esac
done

G="8BE4DF61-93CA-11D2-AA0D-00E098032B8C"   # EFI global variable GUID
efivar_hex() {
  nvram -x "${G}:$1" 2>/dev/null | tr -d '\n\t ' \
    | sed -n 's|.*<data>\(.*\)</data>.*|\1|p' | base64 -D 2>/dev/null | xxd -p | tr -d '\n'
}
hex_to_entries() {
  local h="$1" out="" i
  for (( i=0; i<${#h}; i+=4 )); do out+="$(printf '%s%s' "${h:i+2:2}" "${h:i:2}" | tr a-f A-F) "; done
  echo "${out% }"
}
entries_to_nvram() { local e out=""; for e in $1; do out+="%${e:2:2}%${e:0:2}"; done; echo "$out"; }
as_root() { if [[ $EUID -eq 0 ]]; then "$@"; else sudo "$@"; fi; }   # no empty arrays: bash 3.2 + set -u

order="$(hex_to_entries "$(efivar_hex BootOrder)")"
cur="$(hex_to_entries "$(efivar_hex BootCurrent)")"
[[ -n "$order" && -n "$cur" ]] || { echo "✗ cannot read BootOrder / BootCurrent"; exit 1; }
new=""
for e in $order; do [[ "$e" == "$cur" ]] || new+="$e "; done
[[ -n "$new" ]] || { echo "✗ no Ubuntu entry in BootOrder (${order}); is Ubuntu installed?"; exit 1; }
new+="$cur"

if ! $YES && [[ -t 0 ]]; then
  read -r -p "Make Ubuntu the default system$($REBOOT && echo ' and restart now')? [y/N] " a
  [[ "$a" == [yY] ]] || { echo "cancelled"; exit 1; }
fi

as_root nvram "${G}:BootOrder=$(entries_to_nvram "$new")" \
  || { echo "✗ cannot write BootOrder (NVRAM protection on? csrutil enable --without nvram)"; exit 1; }
echo "✓ BootOrder: ${order// /,} -> $(hex_to_entries "$(efivar_hex BootOrder)" | tr ' ' ',') (macOS=Boot${cur})"

if $REBOOT; then
  echo "restarting..."
  as_root shutdown -r now
fi
