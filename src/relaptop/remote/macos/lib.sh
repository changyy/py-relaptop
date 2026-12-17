#!/bin/bash
# shellcheck disable=SC2034  # variables here are used by the scripts that source this file
# Shared helpers for the macOS scripts (sourced, not run). macOS ships bash 3.2: always write ${var}
# next to non-ASCII text, and never expand an empty array under `set -u`.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
[[ -f "$HERE/relaptop.env" ]] && source "$HERE/relaptop.env"

log()  { printf '\n==> %s\n' "$*"; }
ok()   { printf '    ✓ %s\n' "$*"; }
skip() { printf '    - %s\n' "$*"; }
warn() { printf '    ! %s\n' "$*"; }
die()  { printf '    ✗ %s\n' "$*" >&2; exit 1; }

INST_LABEL="RELAPTOP"                 # FAT32 partition holding the Ubuntu installer
LEGACY_LABEL="UBUNTUINST"             # name used by the scripts relaptop grew out of
INST_MNT="/Volumes/${INST_LABEL}"
APFS_PART="disk0s2"

installed_marker() { # date Ubuntu was installed, from the marker on the installer partition (legacy names too)
  cat "${INST_MNT}/.relaptop-installed" "${INST_MNT}/.mba-installed" "/Volumes/${LEGACY_LABEL}/.mba-installed" 2>/dev/null | head -1
}
ubuntu_on_esp() { # Ubuntu's boot loader on the EFI partition: installed, whatever the markers say (needs sudo)
  local mp found=1 mounted=false
  mp="$(diskutil info disk0s1 2>/dev/null | awk -F': *' '/Mount Point/ {print $2}')"
  if [[ -z "$mp" ]]; then sudo -n diskutil mount disk0s1 >/dev/null 2>&1 && mounted=true
    mp="$(diskutil info disk0s1 2>/dev/null | awk -F': *' '/Mount Point/ {print $2}')"; fi
  [[ -n "$mp" && -d "$mp/EFI/ubuntu" ]] && found=0
  if $mounted; then sudo -n diskutil unmount disk0s1 >/dev/null 2>&1 || true; fi
  return $found
}

need_sudo() { sudo -n true 2>/dev/null || die "passwordless sudo is not set up (run: relaptop access)"; }

# --- UEFI global variables (BootOrder / BootCurrent). Writing needs: csrutil enable --without nvram
EFI_GLOBAL="8BE4DF61-93CA-11D2-AA0D-00E098032B8C"
efivar_hex() { # efivar_hex NAME -> lowercase hex without separators, empty if missing
  nvram -x "${EFI_GLOBAL}:$1" 2>/dev/null | tr -d '\n\t ' \
    | sed -n 's|.*<data>\(.*\)</data>.*|\1|p' | base64 -D 2>/dev/null | xxd -p | tr -d '\n'
}
hex_to_entries() { # "00008000" -> "0000 0080" (2 bytes per entry, little-endian)
  local h="$1" out="" i
  for (( i=0; i<${#h}; i+=4 )); do out+="$(printf '%s%s' "${h:i+2:2}" "${h:i:2}" | tr a-f A-F) "; done
  echo "${out% }"
}
entries_to_nvram() { local e out=""; for e in $1; do out+="%${e:2:2}%${e:0:2}"; done; echo "$out"; }
