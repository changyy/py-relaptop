#!/bin/bash
# Runs inside an amd64 ubuntu:<series> container (relaptop build). Downloads the packages the new system needs
# before it has a network: the BCM4360 driver (broadcom-sta-dkms + compiler), wpasupplicant, avahi (.local names).
# All recursive dependencies are downloaded, not just what the container lacks, so apt can resolve them offline.
# Output: /out/*.deb + /out/Packages (a flat repository: deb [trusted=yes] file:/path ./)
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
PKGS="broadcom-sta-dkms build-essential wpasupplicant avahi-daemon libnss-mdns"
sed -i "s/^Components: .*/Components: main restricted universe multiverse/" /etc/apt/sources.list.d/ubuntu.sources
apt-get update -qq
apt-cache show $PKGS >/dev/null
cd /out
apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts \
    --no-breaks --no-replaces --no-enhances $PKGS \
  | grep -E "^[a-z0-9]" | sort -u \
  | xargs -n1 apt-get download -qq 2>/dev/null || true
apt-get install -y -qq --no-install-recommends dpkg-dev >/dev/null
dpkg-scanpackages --multiversion . /dev/null > Packages 2>/dev/null
for p in broadcom-sta-dkms dkms wpasupplicant avahi-daemon libnss-mdns; do
  ls ${p}_*.deb >/dev/null 2>&1 || { echo "missing package: $p"; exit 1; }
done
chown -R "$OWNER" /out
echo "$(ls *.deb | wc -l) packages"
