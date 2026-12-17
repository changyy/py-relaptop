#!/bin/bash
# Prepare the Ubuntu installation from macOS. Run by relaptop:
#   prep.sh status          partitions and boot settings
#   prep.sh partition       shrink APFS to MACOS_SIZE, add the FAT32 RELAPTOP partition (INST_SIZE), rest stays free
#   prep.sh fetch           download the Ubuntu Server ISO, verify it, unpack it onto RELAPTOP
#   prep.sh install         boot the installer once (bless --nextonly); relaptop restarts the Mac afterwards
#   prep.sh install-log     what the installer left on RELAPTOP
#   prep.sh boot-ubuntu     Ubuntu first in BootOrder (no restart)
#   prep.sh reset-ubuntu --yes   delete Ubuntu (partition 4 and EFI/ubuntu), keep macOS and RELAPTOP
set -euo pipefail
source "$(dirname "$0")/lib.sh"

WORK="$HOME/.relaptop/iso"

inst_dev() { diskutil list disk0 | awk -v l="$1" '$0 ~ " "l" " {print $NF}'; }

cmd_status() {
  log "Partitions"; diskutil list disk0
  log "Boot order"
  echo "    BootOrder=$(hex_to_entries "$(efivar_hex BootOrder)" | tr ' ' ',') BootCurrent=$(hex_to_entries "$(efivar_hex BootCurrent)")"
  [[ -z "$(installed_marker)" ]] || ok "Ubuntu installed: $(installed_marker)"
}

cmd_partition() {
  need_sudo
  log "Partitions: macOS ${MACOS_SIZE}, ${INST_LABEL} ${INST_SIZE}, the rest for Ubuntu"
  if [[ -n "$(inst_dev "$INST_LABEL")" ]]; then ok "${INST_LABEL} exists ($(inst_dev "$INST_LABEL")), nothing to do"; return; fi
  if [[ -n "$(inst_dev "$LEGACY_LABEL")" ]]; then
    sudo -n diskutil rename "$LEGACY_LABEL" "$INST_LABEL" >/dev/null
    ok "renamed ${LEGACY_LABEL} to ${INST_LABEL}"; return
  fi
  local parts
  parts="$(diskutil list disk0 | awk '$1 ~ /^[1-9][0-9]*:$/' | wc -l | tr -d ' ')"
  [[ "$parts" == 2 ]] || { diskutil list disk0; die "expected exactly EFI + APFS on disk0, found ${parts} partitions"; }
  sudo -n diskutil apfs resizeContainer "$APFS_PART" "$MACOS_SIZE"
  sudo -n diskutil addPartition "$APFS_PART" MS-DOS "$INST_LABEL" "$INST_SIZE"
  diskutil list disk0
  ok "done"
}

cmd_fetch() {
  log "Ubuntu ${UBUNTU_SERIES} Server ISO"
  [[ -d "$INST_MNT" ]] || die "${INST_MNT} not found (run the partition step first)"
  mkdir -p "$WORK"; cd "$WORK"
  local base="https://releases.ubuntu.com/${UBUNTU_SERIES}" iso
  curl -fsSL "$base/SHA256SUMS" -o SHA256SUMS
  iso="$(awk '/live-server-amd64\.iso$/ {sub(/^\*/,"",$2); print $2}' SHA256SUMS | sort -V | tail -1)"
  [[ -n "$iso" ]] || die "no live-server ISO listed in SHA256SUMS"
  echo "    ${iso}"
  if [[ "$(cat "${INST_MNT}/.relaptop-iso" 2>/dev/null)" == "$iso" && -f "${INST_MNT}/casper/vmlinuz" ]]; then
    ok "already unpacked on ${INST_LABEL}"; return
  fi
  if ! grep "$iso" SHA256SUMS | sed 's/ \*/  /' | shasum -a 256 -c --status 2>/dev/null; then
    curl -fL --progress-bar -C - "$base/$iso" -o "$iso"
    grep "$iso" SHA256SUMS | sed 's/ \*/  /' | shasum -a 256 -c - || die "checksum mismatch"
  fi
  ok "checksum OK"

  log "Unpack onto ${INST_MNT}"
  # hdiutil cannot attach Ubuntu's hybrid ISO; bsdtar can read it. FAT32 has no symlinks: those fail, harmless.
  find "$INST_MNT" -mindepth 1 -maxdepth 1 ! -name relaptop -exec rm -rf {} + 2>/dev/null || true
  bsdtar -xf "$iso" -C "$INST_MNT" 2>"$WORK/extract.err" || true
  local f
  for f in casper/vmlinuz casper/initrd EFI/BOOT/BOOTX64.EFI boot/grub/grub.cfg .disk/info; do
    [[ -f "${INST_MNT}/$f" ]] || { cat "$WORK/extract.err"; die "missing $f after unpacking"; }
  done
  chmod -R u+w "$INST_MNT" 2>/dev/null || true
  echo "$iso" > "${INST_MNT}/.relaptop-iso"
  rm -f "$iso"   # 2.6 GB; SHA256SUMS stays, the unpacked copy is what boots
  ok "done ($(du -sh "$INST_MNT" 2>/dev/null | cut -f1))"
}

cmd_freespace() {
  # A casper live boot without `nopersistent` creates an ext4 "writable" partition in free space.
  [[ -z "$(installed_marker)" ]] || die "Ubuntu is installed; refusing to touch partitions (relaptop reset-ubuntu first)"
  local parts p
  parts="$(diskutil list disk0 | awk '/Linux Filesystem/ {print $NF}')"
  [[ -n "$parts" ]] || return 0
  need_sudo
  ! ubuntu_on_esp || die "EFI/ubuntu exists on the EFI partition: Ubuntu looks installed; refusing (relaptop reset-ubuntu first)"
  for p in $parts; do
    [[ "$p" =~ ^disk0s[4-9]$ ]] || die "unexpected partition: $p"
    sudo -n diskutil eraseVolume "Free Space" %noformat% "$p" >/dev/null
    ok "freed leftover Linux partition ${p}"
  done
}

cmd_install() {
  need_sudo
  log "Boot the Ubuntu installer once"
  [[ -f "${INST_MNT}/relaptop/autoinstall.yaml" ]] || die "no ${INST_MNT}/relaptop/autoinstall.yaml (relaptop uploads it first)"
  [[ -f "${INST_MNT}/casper/vmlinuz" ]] || die "no Ubuntu files on ${INST_LABEL} (fetch step)"
  cmd_freespace
  local cfg="${INST_MNT}/boot/grub/grub.cfg"
  [[ -f "$cfg.orig" ]] || cp "$cfg" "$cfg.orig"
  cat > "$cfg" <<'EOF'
# relaptop: unattended Ubuntu installation into the free space after RELAPTOP
set timeout=5
set default=0
menuentry "relaptop autoinstall" {
  linux /casper/vmlinuz autoinstall nopersistent noprompt ---
  initrd /casper/initrd
}
menuentry "Ubuntu Server installer (original menu)" {
  configfile /boot/grub/grub.cfg.orig
}
EOF
  cp "${INST_MNT}/relaptop/autoinstall.yaml" "${INST_MNT}/autoinstall.yaml"
  rm -rf "${INST_MNT}/relaptop/install-log" "${INST_MNT}/.relaptop-installed"
  ok "grub.cfg and autoinstall.yaml written"
  sudo -n bless --mount "$INST_MNT" --file "${INST_MNT}/EFI/BOOT/BOOTX64.EFI" --setBoot --nextonly \
    || die "bless failed: NVRAM protection is on (Recovery -> csrutil enable --without nvram)"
  ok "the next boot starts the installer; afterwards the Mac returns to macOS"
}

cmd_install_log() {
  log "Installer log"
  if [[ -n "$(installed_marker)" ]]; then ok "installed: $(installed_marker)"
  else echo "    (not marked as installed)"; fi
  local d="${INST_MNT}/relaptop/install-log" f
  [[ -f "$d/ABORTED" ]] && echo "    ✗ safety check stopped the installer: $(cat "$d/ABORTED")"
  [[ -f "$d/ERROR" ]] && echo "    ✗ the installer failed at $(cat "$d/ERROR"); logs in $d/installer"
  for f in early.log late.log late-inner.log; do
    [[ -f "$d/$f" ]] || continue
    echo "--- ${f} (last 25 lines)"; tail -25 "$d/$f"
  done
}

cmd_boot_ubuntu() {
  need_sudo
  sudo -n bash "$HERE/switch-to-ubuntu.sh" --yes --no-reboot | sed 's/^/    /'
}

cmd_reset_ubuntu() {
  [[ "${1:-}" == --yes ]] || die "deletes Ubuntu and all its data; add --yes"
  need_sudo
  log "Delete Ubuntu (disk0s4, EFI/ubuntu)"
  local p4 esp cur
  p4="$(diskutil list disk0 | awk '$1=="4:" {print $NF}')"
  if [[ -n "$p4" ]]; then
    [[ "$p4" == disk0s4 ]] || die "unexpected partition: $p4"
    [[ "$(diskutil info disk0s4)" == *"Linux Filesystem"* ]] || die "disk0s4 is not a Linux partition; refusing"
    sudo -n diskutil eraseVolume "Free Space" %noformat% disk0s4 >/dev/null
    ok "deleted disk0s4"
  else
    ok "no disk0s4"
  fi
  sudo -n diskutil mount disk0s1 >/dev/null
  esp="$(diskutil info disk0s1 | awk -F': *' '/Mount Point/ {print $2}')"
  sudo -n rm -rf "$esp/EFI/ubuntu"
  sudo -n diskutil unmount disk0s1 >/dev/null || true
  ok "deleted EFI/ubuntu"
  rm -f "${INST_MNT}/.relaptop-installed" "${INST_MNT}/.mba-installed" "/Volumes/${LEGACY_LABEL}/.mba-installed"
  # Keep only macOS (this boot) in BootOrder, or the next installer boot (bless --nextonly) is ignored.
  cur="$(hex_to_entries "$(efivar_hex BootCurrent)")"
  [[ -z "$cur" ]] || { sudo -n nvram "${EFI_GLOBAL}:BootOrder=$(entries_to_nvram "$cur")" && ok "BootOrder: Boot${cur} (macOS) only"; }
  diskutil list disk0
}

[[ $EUID -ne 0 ]] || die "run as a normal account"
cmd="${1:-status}"; shift || true
case "$cmd" in
  status|partition|fetch|freespace|install) "cmd_$cmd" "$@" ;;
  install-log) cmd_install_log ;;
  boot-ubuntu) cmd_boot_ubuntu ;;
  reset-ubuntu) cmd_reset_ubuntu "$@" ;;
  *) die "usage: prep.sh status|partition|fetch|freespace|install|install-log|boot-ubuntu|reset-ubuntu --yes" ;;
esac
