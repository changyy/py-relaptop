#!/bin/bash
# State of macOS after `relaptop macos`. Exit 1 if any check fails.
set -uo pipefail
source "$(dirname "$0")/lib.sh"

FAIL=0
check() { # check LABEL FUNCTION
  local label="$1" out; shift
  if out="$("$@" 2>/dev/null)"; then printf '  ✓ %-20s %s\n' "$label" "$out"
  else printf '  ✗ %-20s %s\n' "$label" "$out"; FAIL=1; fi
}
c_sudo()  { sudo -n true && echo "OK"; }
c_host()  { local n; n="$(scutil --get LocalHostName)"; echo "${n}.local"; [[ "$n" == "$MAC_HOSTNAME" ]]; }
c_sleep() { local s d; s="$(pmset -g | awk '$1=="sleep"{print $2}')"; d="$(pmset -g | awk '$1=="SleepDisabled"{print $2}')"
            echo "sleep=${s} SleepDisabled=${d:-?}"; [[ "$s" == 0 && "$d" == 1 ]]; }
c_hib()   { local h; h="$(pmset -g | awk '$1=="hibernatemode"{print $2}')"; echo "hibernatemode=${h}"; [[ "$h" == 0 ]]; }
c_upd()   { local v; v="$(defaults read /Library/Preferences/com.apple.SoftwareUpdate AutomaticallyInstallMacOSUpdates 2>/dev/null)"
            echo "auto install=${v:-unset}"; [[ "$v" == 0 ]]; }
c_nvram() { local s; s="$(csrutil status 2>/dev/null)"; [[ "$s" == *"NVRAM Protections: disabled"* || "$s" == *"status: disabled"* ]] && echo "writable"; }
c_order() { local o; o="$(hex_to_entries "$(efivar_hex BootOrder)")"; echo "BootOrder=${o// /,} BootCurrent=$(hex_to_entries "$(efivar_hex BootCurrent)")"; [[ -n "$o" ]]; }
c_sw()    { [[ -x /usr/local/bin/switch-to-ubuntu && -d "/Applications/Switch to Ubuntu.app" ]] && echo "switch-to-ubuntu, Switch to Ubuntu.app"; }
c_disk()  { df -h / | awk 'NR==2{print $4" free of "$2}'; }

echo "macOS on $(scutil --get ComputerName) ($(sysctl -n hw.model), macOS $(sw_vers -productVersion))"
check "passwordless sudo" c_sudo
check "host name"         c_host
check "no sleep"          c_sleep
check "no hibernation"    c_hib
check "no auto updates"   c_upd
check "NVRAM"             c_nvram
check "boot order"        c_order
check "switch command"    c_sw
check "disk"              c_disk
exit $FAIL
