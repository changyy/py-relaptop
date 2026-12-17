#!/bin/bash
# Set up Ubuntu after the unattended installation. Idempotent; run by `relaptop setup [STEP...]`.
# Steps: cleanup base node desktop vnc switcher (default: all; node/desktop/vnc follow relaptop.toml)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$HERE/relaptop.env"

log()  { printf '\n==> %s\n' "$*"; }
ok()   { printf '    ✓ %s\n' "$*"; }
skip() { printf '    - %s\n' "$*"; }
die()  { printf '    ✗ %s\n' "$*" >&2; exit 1; }
add_line() { touch "$1"; grep -qxF "$2" "$1" || echo "$2" >> "$1"; }
apt_install() { sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -q "$@"; }

step_cleanup() {
  log "Remove secrets from the installer partition"
  local dev mnt=/mnt/relaptop-installer
  dev="$(blkid -L RELAPTOP 2>/dev/null || blkid -L UBUNTUINST 2>/dev/null || true)"
  if [[ -n "$dev" ]]; then
    sudo -n mkdir -p "$mnt"
    mountpoint -q "$mnt" || sudo -n mount "$dev" "$mnt"
    # Wi-Fi password (60-wifi.yaml), password hash (autoinstall.yaml), installer logs (contain both)
    sudo -n rm -rf "$mnt/autoinstall.yaml" "$mnt/relaptop/autoinstall.yaml" "$mnt/relaptop/60-wifi.yaml" \
      "$mnt/relaptop/install-log" "$mnt/mba/autoinstall.yaml" "$mnt/mba/60-wifi.yaml" "$mnt/mba/install-log"
    # Original boot menu: booting the installer by mistake must not start an installation.
    if [[ -f "$mnt/boot/grub/grub.cfg.orig" ]]; then sudo -n cp "$mnt/boot/grub/grub.cfg.orig" "$mnt/boot/grub/grub.cfg"; fi
    sudo -n umount "$mnt"
    ok "done"
  else
    skip "installer partition not found"
  fi
  # cloud-init was needed only to create the account on first boot.
  if [[ ! -f /etc/cloud/cloud-init.disabled ]]; then sudo -n touch /etc/cloud/cloud-init.disabled; ok "cloud-init disabled"; fi
}

step_base() {
  log "Updates and basic tools"
  sudo -n apt-get update -q
  sudo -n DEBIAN_FRONTEND=noninteractive apt-get upgrade -y -q
  apt_install git curl ca-certificates build-essential unattended-upgrades efibootmgr
  # Security updates install by themselves, but never restart the machine.
  echo 'Unattended-Upgrade::Automatic-Reboot "false";' | sudo -n tee /etc/apt/apt.conf.d/52relaptop-no-reboot >/dev/null
  ok "done"
}

step_node() {
  [[ -n "${NODE_VERSION:-}" ]] || { log "Node.js"; skip "not requested ([ubuntu] node)"; return; }
  log "nvm ${NVM_VERSION} + Node.js ${NODE_VERSION}"
  local NVM_DIR="$HOME/.nvm"
  [[ -d "$NVM_DIR/.git" ]] || git clone --quiet https://github.com/nvm-sh/nvm.git "$NVM_DIR"
  if [[ "$(git -C "$NVM_DIR" describe --tags --exact-match 2>/dev/null || true)" != "$NVM_VERSION" ]]; then
    git -C "$NVM_DIR" fetch --quiet --tags origin
    git -C "$NVM_DIR" -c advice.detachedHead=false checkout --quiet "$NVM_VERSION"
  fi
  add_line ~/.bashrc 'export NVM_DIR="$HOME/.nvm"'
  add_line ~/.bashrc '[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh"'
  export NVM_DIR
  set +u; . "$NVM_DIR/nvm.sh"
  nvm install "$NODE_VERSION" >/dev/null 2>&1
  nvm alias default "$NODE_VERSION" >/dev/null
  nvm use default >/dev/null; set -u
  ok "node $(node -v) / npm $(npm -v)"
}

setup_chewing() {
  # fcitx5: English keyboard + Chewing (Zhuyin); Ctrl+Space switches.
  local prof="$HOME/.config/fcitx5/profile"
  if grep -q '^Name=chewing$' "$prof" 2>/dev/null; then ok "Chewing already configured"; return; fi
  # fcitx5 rewrites its profile from memory when it exits: stop it first.
  local running=false
  if pgrep -u "$(id -u)" -x fcitx5 >/dev/null; then running=true; pkill -u "$(id -u)" -x fcitx5; sleep 1; fi
  mkdir -p "$(dirname "$prof")"
  cat > "$prof" <<'EOF'
[Groups/0]
Name=Default
Default Layout=us
DefaultIM=chewing

[Groups/0/Items/0]
Name=keyboard-us
Layout=

[Groups/0/Items/1]
Name=chewing
Layout=

[GroupOrder]
0=Default
EOF
  ok "Chewing added to fcitx5 (Ctrl+Space switches)"
  if $running; then echo "    fcitx5 was stopped; log in again to use it"; fi
}

step_desktop() {
  log "Desktop: ${DESKTOP}"
  [[ "$DESKTOP" != none ]] || { skip "not requested ([ubuntu] desktop = \"none\")"; return; }
  [[ "$DESKTOP" == xfce ]] || die "unsupported desktop: ${DESKTOP}"
  local pkgs=(xubuntu-core lightdm-gtk-greeter xfce4-terminal xfce4-whiskermenu-plugin mousepad
              xfce4-taskmanager ristretto fonts-noto-cjk firefox)
  [[ "$INPUT_METHOD" != chewing ]] || pkgs+=(fcitx5 fcitx5-chewing fcitx5-frontend-gtk3 im-config)
  apt_install --no-install-recommends "${pkgs[@]}"
  if [[ "$INPUT_METHOD" == chewing ]]; then
    im-config -n fcitx5 >/dev/null 2>&1 || true
    setup_chewing
  fi
  sudo -n systemctl set-default graphical.target >/dev/null
  ok "boots into: $(systemctl get-default)"
  local conf=/etc/lightdm/lightdm.conf.d/50-relaptop-autologin.conf
  if [[ "$DESKTOP_AUTOLOGIN" == true ]]; then
    printf '[Seat:*]\nautologin-user=%s\nautologin-user-timeout=0\n' "$(id -un)" | sudo -n tee "$conf" >/dev/null
    ok "automatic login: on"
  else
    sudo -n rm -f "$conf"; ok "automatic login: off"
  fi
  # Sleep targets are masked since installation: power management in the desktop cannot suspend.
  [[ "$(systemctl is-enabled suspend.target 2>/dev/null)" == masked ]] \
    || sudo -n systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
  ok "sleep disabled (systemd mask)"
}

step_vnc() {
  # x11vnc shares the physical display :0, login screen included. VNC is not encrypted: local network only.
  log "VNC (x11vnc, port 5900)"
  [[ "$VNC" == true && "$DESKTOP" != none ]] || { skip "not requested, or no desktop"; return; }
  apt_install x11vnc
  if [[ -n "${VNC_PASSWORD:-}" ]]; then
    sudo -n x11vnc -storepasswd "$VNC_PASSWORD" /etc/x11vnc.pass >/dev/null 2>&1
    sudo -n chmod 600 /etc/x11vnc.pass
  fi
  sudo -n test -s /etc/x11vnc.pass || die "no VNC password (VNC_PASSWORD in secrets.env)"
  sudo -n tee /etc/systemd/system/x11vnc.service >/dev/null <<'EOF'
[Unit]
Description=x11vnc (share the physical display :0)
After=display-manager.service
Requires=display-manager.service

[Service]
ExecStart=/usr/bin/x11vnc -display :0 -auth guess -forever -loop -shared -noxdamage -repeat \
  -rfbauth /etc/x11vnc.pass -rfbport 5900 -o /var/log/x11vnc.log
Restart=on-failure
RestartSec=3

[Install]
WantedBy=graphical.target
EOF
  sudo -n systemctl daemon-reload
  sudo -n systemctl enable x11vnc >/dev/null 2>&1
  sudo -n systemctl restart x11vnc
  sleep 3
  systemctl is-active x11vnc >/dev/null || die "x11vnc did not start (see /var/log/x11vnc.log)"
  ok "vnc://$(hostname).local:5900"
}

step_switcher() {
  log "Switch command: switch-to-macos, menu entry and desktop icon"
  sudo -n install -m 755 "$HERE/switch-to-macos.sh" /usr/local/bin/switch-to-macos
  ok "/usr/local/bin/switch-to-macos"
  [[ "$DESKTOP" != none ]] || return 0
  sudo -n tee /usr/share/applications/switch-to-macos.desktop >/dev/null <<'EOF'
[Desktop Entry]
Type=Application
Name=Switch to macOS
Comment=Make macOS the default system and restart
Exec=xfce4-terminal --title="Switch to macOS" --hide-menubar -x /usr/local/bin/switch-to-macos
Icon=system-reboot
Terminal=false
Categories=System;
EOF
  ok "menu: Applications -> System -> Switch to macOS"
  # Xfce 4.18 trusts a desktop launcher only if it is executable and its checksum is recorded.
  local desk bus
  desk="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
  mkdir -p "$desk"
  install -m 755 /usr/share/applications/switch-to-macos.desktop "$desk/switch-to-macos.desktop"
  bus="/run/user/$(id -u)/bus"
  if [[ -S "$bus" ]] && DBUS_SESSION_BUS_ADDRESS="unix:path=$bus" gio set -t string "$desk/switch-to-macos.desktop" \
       metadata::xfce-exe-checksum "$(sha256sum "$desk/switch-to-macos.desktop" | cut -d' ' -f1)" 2>/dev/null; then
    ok "desktop icon (trusted)"
  else
    ok "desktop icon (first click: choose \"Mark Executable\")"
  fi
}

main() {
  # Secrets come on stdin (KEY=VALUE lines), never on the command line.
  if [[ "${RELAPTOP_SECRETS_STDIN:-}" == 1 ]]; then
    while IFS='=' read -r k v; do [[ "$k" == VNC_PASSWORD ]] && VNC_PASSWORD="$v"; done
  fi
  [[ "$(uname)" == Linux ]] || die "not Linux"
  [[ $EUID -ne 0 ]] || die "run as a normal account"
  sudo -n true 2>/dev/null || die "passwordless sudo is missing"
  . /etc/os-release
  ok "${PRETTY_NAME} / $(uname -r) / $(id -un)"
  local steps=("$@") s
  [[ $# -gt 0 ]] || steps=(cleanup base node desktop vnc switcher)
  for s in "${steps[@]}"; do
    declare -F "step_$s" >/dev/null || die "unknown step: $s"
    "step_$s"
  done
}
main "$@"
