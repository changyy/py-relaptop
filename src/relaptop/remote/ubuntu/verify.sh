#!/bin/bash
# State of Ubuntu after `relaptop setup`. Exit 1 if any check fails.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$HERE/relaptop.env"

FAIL=0
check() {
  local label="$1" out; shift
  if out="$("$@" 2>/dev/null)"; then printf '  ✓ %-20s %s\n' "$label" "$out"
  else printf '  ✗ %-20s %s\n' "$label" "$out"; FAIL=1; fi
}
c_sudo()  { sudo -n true && echo OK; }
c_wl()    { lsmod | awk '$1=="wl"{f=1} END{exit !f}' && echo "wl loaded"; }
c_wifi()  { local i; i="$(ip -br addr | awk '$1 ~ /^wl/ {print $1" "$3; exit}')"; echo "$i"; [[ "$i" == *.*.*.* ]]; }
c_mdns()  { systemctl is-active avahi-daemon >/dev/null && echo "$(hostname).local"; }
c_sleep() { [[ "$(systemctl is-enabled suspend.target 2>/dev/null)" == masked ]] && echo "suspend masked"; }
c_lid()   { grep -rhs '^HandleLidSwitch=' /etc/systemd/logind.conf.d/ | head -1; }
c_node()  { [[ -z "${NODE_VERSION:-}" ]] && { echo "not requested"; return 0; }
            export NVM_DIR="$HOME/.nvm"; set +u; . "$NVM_DIR/nvm.sh" >/dev/null 2>&1; set -u
            local v; v="$(node -v)" || return 1; echo "$v"; [[ "$v" == v${NODE_VERSION}.* ]]; }
c_desk()  { [[ "$DESKTOP" == none ]] && { echo "not requested"; return 0; }
            dpkg -s xubuntu-core >/dev/null 2>&1 && echo "xfce / $(systemctl get-default)"; }
c_ime()   { [[ "$DESKTOP" == none || "$INPUT_METHOD" == none ]] && { echo "not requested"; return 0; }
            grep -q '^Name=chewing$' "$HOME/.config/fcitx5/profile" && echo "fcitx5 + Chewing"; }
c_vnc()   { [[ "$VNC" != true || "$DESKTOP" == none ]] && { echo "not requested"; return 0; }
            systemctl is-active x11vnc >/dev/null && [[ "$(ss -ltn)" == *":5900 "* ]] && echo "vnc://$(hostname).local:5900"; }
c_sw()    { command -v switch-to-macos >/dev/null && echo "switch-to-macos"; }
c_order() { sudo -n efibootmgr | awk -F': ' '/^BootOrder/{print "BootOrder="$2}'; }
c_disk()  { df -h / | awk 'NR==2{print $4" free of "$2}'; }
c_mem()   { free -h | awk '/Mem:/{print $7" available of "$2}'; }

. /etc/os-release
echo "Ubuntu on $(hostname) (${PRETTY_NAME}, $(uname -r))"
check "passwordless sudo" c_sudo
check "Wi-Fi driver"      c_wl
check "Wi-Fi"             c_wifi
check "mDNS"              c_mdns
check "no sleep"          c_sleep
check "lid"               c_lid
check "Node.js"           c_node
check "desktop"           c_desk
check "input method"      c_ime
check "VNC"               c_vnc
check "switch command"    c_sw
check "boot order"        c_order
check "disk"              c_disk
check "memory"            c_mem
exit $FAIL
