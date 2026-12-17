#!/bin/bash
# One-time setup over a password login (relaptop access). stdin: line 1 = account password, line 2 = public key.
#  - adds the key to ~/.ssh/authorized_keys
#  - passwordless sudo for this account (/etc/sudoers.d/relaptop, checked with visudo)
#  - no system sleep while on power (the display still turns off)
set -euo pipefail
source "$(dirname "$0")/lib.sh"

IFS= read -r PW || true
IFS= read -r KEY || true
[[ -n "$KEY" ]] || die "no public key on stdin"
[[ $EUID -ne 0 ]] || die "run as a normal (administrator) account, not root"
ME="$(id -un)"
as_root() { printf '%s\n' "$PW" | sudo -S -p '' "$@"; }

log "SSH key"
mkdir -p ~/.ssh && chmod 700 ~/.ssh
touch ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys
if grep -qxF "$KEY" ~/.ssh/authorized_keys; then ok "already in ~/.ssh/authorized_keys"
else echo "$KEY" >> ~/.ssh/authorized_keys; ok "added to ~/.ssh/authorized_keys"; fi

log "Passwordless sudo for ${ME}"
if sudo -n true 2>/dev/null; then
  ok "already passwordless"
else
  as_root true 2>/dev/null || die "the password was not accepted by sudo (is ${ME} an administrator?)"
  TMP="$(mktemp)"
  echo "${ME} ALL=(ALL) NOPASSWD: ALL" > "$TMP"
  as_root visudo -cf "$TMP" >/dev/null || { rm -f "$TMP"; die "sudoers syntax check failed, nothing written"; }
  as_root install -m 0440 -o root -g wheel "$TMP" /etc/sudoers.d/relaptop
  rm -f "$TMP"
  sudo -n true && ok "/etc/sudoers.d/relaptop (undo: relaptop sudo disable)"
fi

log "No sleep on power"
sudo -n pmset -a sleep 0 disksleep 0 disablesleep 1
ok "done"
