#!/bin/bash
# Facts for `relaptop doctor`, as KEY=VALUE lines (and raw blocks between ---BEGIN x--- / ---END x---).
# Read-only, except `sudo -n true`.
set -uo pipefail
source "$(dirname "$0")/lib.sh"

kv() { printf '%s=%s\n' "$1" "$2"; }
block() { echo "---BEGIN $1---"; shift; "$@" 2>&1; echo "---END---"; }

kv model "$(sysctl -n hw.model 2>/dev/null)"
kv macos "$(sw_vers -productVersion 2>/dev/null)"
kv arch "$(uname -m)"
kv user "$(id -un)"
kv admin "$([[ " $(id -Gn) " == *" admin "* ]] && echo yes || echo no)"
kv sudo "$(sudo -n true 2>/dev/null && echo yes || echo no)"
kv hostname "$(scutil --get LocalHostName 2>/dev/null)"
kv filevault "$(fdesetup status 2>/dev/null | head -1)"
kv power "$(pmset -g batt 2>/dev/null | head -1 | sed "s/.*'\(.*\)'.*/\1/")"
kv battery "$(pmset -g batt 2>/dev/null | grep -o '[0-9]*%' | head -1)"
kv sleep "$(pmset -g 2>/dev/null | awk '$1=="sleep"{print $2}')"
kv sleep_disabled "$(pmset -g 2>/dev/null | awk '$1=="SleepDisabled"{print $2}')"
kv wifi_vendor "$(ioreg -r -n ARPT -l 2>/dev/null | awk -F'[<>]' '/"vendor-id"/{print $2; exit}')"
kv wifi_device "$(ioreg -r -n ARPT -l 2>/dev/null | awk -F'[<>]' '/"device-id"/{print $2; exit}')"
kv cpu "$(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
kv ram "$(sysctl -n hw.memsize 2>/dev/null)"
kv gpu "$(system_profiler SPDisplaysDataType 2>/dev/null | awk -F': ' '/Chipset Model/ {printf "%s%s", sep, $2; sep=", "}')"
kv firmware "$(system_profiler SPHardwareDataType 2>/dev/null | awk -F': ' '/Boot ROM Version|System Firmware Version/ {print $2; exit}')"
kv disk_protocol "$(diskutil info disk0 2>/dev/null | awk -F': *' '/Protocol/ {print $2; exit}')"
kv disk_ssd "$(diskutil info disk0 2>/dev/null | awk -F': *' '/Solid State/ {print $2; exit}')"
kv disk_bytes "$(diskutil info disk0 2>/dev/null | sed -n 's/.*Disk Size:.*(\([0-9]*\) Bytes).*/\1/p' | head -1)"
kv boot_order "$(hex_to_entries "$(efivar_hex BootOrder)")"
kv boot_current "$(hex_to_entries "$(efivar_hex BootCurrent)")"
kv installer_mounted "$([[ -f "${INST_MNT}/casper/vmlinuz" ]] && echo yes || echo no)"
kv installed_marker "$(installed_marker)"
kv ubuntu_on_esp "$(sudo -n true 2>/dev/null && { ubuntu_on_esp && echo yes || echo no; } || echo unknown)"
block csrutil csrutil status
block disk0 diskutil list disk0
block rootinfo diskutil info /
