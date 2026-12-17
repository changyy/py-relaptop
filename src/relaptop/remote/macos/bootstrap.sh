#!/bin/bash
# Prepare macOS as the backup system. Idempotent; run by `relaptop macos [STEP...]`.
# Steps: hostname power updates switcher (default: all)
set -euo pipefail
source "$(dirname "$0")/lib.sh"

step_hostname() {
  log "Host name: ${MAC_HOSTNAME}"
  local k
  for k in ComputerName LocalHostName HostName; do
    if [[ "$(scutil --get $k 2>/dev/null || true)" == "$MAC_HOSTNAME" ]]; then ok "$k=${MAC_HOSTNAME}"
    else sudo -n scutil --set $k "$MAC_HOSTNAME"; ok "$k -> ${MAC_HOSTNAME}"; fi
  done
  ok "reachable as ${MAC_HOSTNAME}.local"
}

step_power() {
  log "Power: no sleep, no hibernation (the display still turns off)"
  sudo -n pmset -a sleep 0 disksleep 0 standby 0 autopoweroff 0 powernap 0 \
    hibernatemode 0 womp 1 displaysleep 3
  sudo -n pmset -a disablesleep 1
  if [[ -f /var/vm/sleepimage ]]; then sudo -n rm -f /var/vm/sleepimage; ok "removed sleepimage"; fi
  ok "$(pmset -g | awk '$1=="sleep"||$1=="SleepDisabled"||$1=="hibernatemode"{printf "%s=%s ",$1,$2}')"
}

step_updates() {
  log "Software Update: keep checking, never install or restart by itself"
  local P=/Library/Preferences/com.apple.SoftwareUpdate
  sudo -n defaults write $P AutomaticCheckEnabled -bool true
  sudo -n defaults write $P AutomaticDownload -bool false
  sudo -n defaults write $P AutomaticallyInstallMacOSUpdates -bool false
  sudo -n defaults write /Library/Preferences/com.apple.commerce AutoUpdate -bool false
  ok "done"
}

step_switcher() {
  log "Switch command: switch-to-ubuntu, /Applications/Switch to Ubuntu.app"
  sudo -n mkdir -p /usr/local/bin
  sudo -n install -m 755 "$HERE/switch-to-ubuntu.sh" /usr/local/bin/switch-to-ubuntu
  ok "/usr/local/bin/switch-to-ubuntu"

  # An app found by Spotlight / Launchpad; asks before restarting.
  local app="/Applications/Switch to Ubuntu.app" tmp
  tmp="$(mktemp -d)"
  cat > "$tmp/s.applescript" <<'EOF'
display dialog "Make Ubuntu the default system and restart now?" & return & return & "To come back: run switch-to-macos in Ubuntu, or hold Option while the Mac starts." buttons {"Cancel", "Switch to Ubuntu"} default button "Switch to Ubuntu" cancel button "Cancel" with title "Switch to Ubuntu" with icon caution
do shell script "sudo -n /usr/local/bin/switch-to-ubuntu --yes --no-reboot && sudo -n /sbin/shutdown -r now"
EOF
  sudo -n rm -rf "$app"
  sudo -n osacompile -o "$app" "$tmp/s.applescript"
  rm -rf "$tmp"
  ok "${app}"

  # macOS privacy protection (TCC) may block SSH from the Desktop; the app above is the reliable entry point.
  local cmd="$HOME/Desktop/Switch to Ubuntu.command"
  if printf '#!/bin/bash\n/usr/local/bin/switch-to-ubuntu\n' > "$cmd" 2>/dev/null; then
    chmod 755 "$cmd" 2>/dev/null || true; ok "Desktop shortcut: ${cmd}"
  else
    skip "Desktop not writable over SSH (privacy settings); use the app"
  fi
}

main() {
  [[ "$(uname)" == Darwin ]] || die "not macOS"
  [[ $EUID -ne 0 ]] || die "run as a normal account"
  need_sudo
  ok "macOS $(sw_vers -productVersion) / $(sysctl -n hw.model) / $(id -un)"
  local steps=("$@")
  [[ $# -gt 0 ]] || steps=(hostname power updates switcher)
  local s
  for s in "${steps[@]}"; do
    declare -F "step_$s" >/dev/null || die "unknown step: $s"
    "step_$s"
  done
}
main "$@"
