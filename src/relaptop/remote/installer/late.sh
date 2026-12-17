#!/bin/bash
# Runs inside the new system (chroot): Wi-Fi driver, network, mDNS, SSH key, sudo, power settings.
set -euxo pipefail
M=/root/relaptop
exec > >(tee "$M/late-inner.log") 2>&1
# shellcheck source=/dev/null
source "$M/vars.env"          # UBUNTU_USER
KVER="$(ls /lib/modules | sort -V | tail -1)"
echo "kernel: $KVER, user: $UBUNTU_USER"

# --- Offline package repository: the Mac has no wired network and Wi-Fi needs this driver first
LIST=/etc/apt/relaptop-local.list
echo "deb [trusted=yes] file:$M/debs ./" > "$LIST"
APT=(-o Dir::Etc::sourcelist="$LIST" -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0)

if [[ ! -e "/lib/modules/$KVER/build/Makefile" ]]; then
  dpkg -i "$M"/headers/*.deb
fi
ls -d "/lib/modules/$KVER/build"

apt-get "${APT[@]}" update
DEBIAN_FRONTEND=noninteractive apt-get "${APT[@]}" install -y --no-install-recommends \
  broadcom-sta-dkms wpasupplicant avahi-daemon libnss-mdns

# --- Wi-Fi driver (BCM4360 / BCM4331 -> Broadcom wl), built for the installed kernel
dkms status
modinfo -k "$KVER" wl >/dev/null 2>&1 || dkms autoinstall -k "$KVER"
modinfo -k "$KVER" wl | head -3
cat > /etc/modprobe.d/relaptop-wl.conf <<'EOF'
# Broadcom BCM4360 / BCM4331: use the wl driver
blacklist b43
blacklist b43legacy
blacklist bcma
blacklist ssb
blacklist brcmsmac
blacklist brcmfmac
EOF
echo wl > /etc/modules-load.d/wl.conf
update-initramfs -u -k "$KVER"

# --- Network. No wired network: do not let boot wait for one.
wifi_iface() {  # systemd's predictable name of the PCI Wi-Fi card (class 0x0280): 0000:03:00.0 -> wlp3s0
  local d addr name
  for d in /sys/bus/pci/devices/*; do
    [[ "$(cat "$d/class" 2>/dev/null)" == 0x0280* ]] || continue
    addr="${d##*/}"                                   # DDDD:BB:SS.F
    name="wlp$((16#${addr:5:2}))s$((16#${addr:8:2}))"
    [[ "${addr:11:1}" != 0 ]] && name+="f${addr:11:1}"
    [[ "${addr:0:4}" != 0000 ]] && name="wlP$((16#${addr:0:4}))${name#wl}"
    echo "$name"; return 0
  done
  return 1
}
if grep -q RELAPTOP_WIFI_IFACE "$M/60-wifi.yaml"; then
  IFACE="$(wifi_iface)" || { echo "no PCI Wi-Fi card found"; exit 1; }
  echo "Wi-Fi interface: $IFACE"
  sed -i "s/RELAPTOP_WIFI_IFACE/$IFACE/" "$M/60-wifi.yaml"
fi
install -m 600 "$M/60-wifi.yaml" /etc/netplan/60-wifi.yaml
mkdir -p /etc/systemd/system/systemd-networkd-wait-online.service.d
cat > /etc/systemd/system/systemd-networkd-wait-online.service.d/relaptop.conf <<'EOF'
[Service]
ExecStart=
ExecStart=/lib/systemd/systemd-networkd-wait-online --any --timeout=30
EOF
systemctl enable avahi-daemon

# --- SSH key in /etc/ssh/authorized_keys/<user>: works even if cloud-init fails on first boot
install -d -m 755 /etc/ssh/authorized_keys
install -m 644 "$M/authorized_keys" "/etc/ssh/authorized_keys/$UBUNTU_USER"
cat > /etc/ssh/sshd_config.d/50-relaptop.conf <<'EOF'
AuthorizedKeysFile .ssh/authorized_keys /etc/ssh/authorized_keys/%u
PasswordAuthentication no
EOF

# --- Passwordless sudo, as on macOS (undo: relaptop sudo disable)
echo "$UBUNTU_USER ALL=(ALL) NOPASSWD: ALL" > /etc/sudoers.d/relaptop
chmod 440 /etc/sudoers.d/relaptop
visudo -cf /etc/sudoers.d/relaptop

# --- Power: closing the lid does nothing, no sleep or hibernation, console blanks after 60 s
mkdir -p /etc/systemd/logind.conf.d
cat > /etc/systemd/logind.conf.d/relaptop.conf <<'EOF'
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
EOF
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT="consoleblank=60"/' /etc/default/grub
sed -i 's/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=3/' /etc/default/grub
update-grub

# --- Clean up
rm -f "$LIST"
rm -rf "$M/debs" "$M/headers" "$M/60-wifi.yaml" /var/lib/apt/lists/_root_relaptop_debs_*
echo "late.sh OK"
