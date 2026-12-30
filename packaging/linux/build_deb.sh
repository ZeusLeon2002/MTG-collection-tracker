#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
version="$(cd "$root" && PYTHONPATH="$root/src" python3 -c 'from app_version import VERSION; print(VERSION)')"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Invalid version."; exit 1; }
glibc_version="$(getconf GNU_LIBC_VERSION | awk '{print $2}')"
[[ "$glibc_version" =~ ^[0-9]+\.[0-9]+$ ]] || { echo "Could not determine the build system's glibc version." >&2; exit 1; }
binary="$root/dist/MTG Collection Tracker"
[[ -x "$binary" ]] || { echo "Linux executable is missing."; exit 1; }
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
install -d "$stage/DEBIAN" "$stage/opt/mtg-collection-tracker" \
  "$stage/usr/share/applications" "$stage/usr/share/icons/hicolor/256x256/apps" "$root/release/linux"
install -m 755 "$binary" "$stage/opt/mtg-collection-tracker/mtg-collection-tracker"
install -m 644 "$root/assets/app_icon.png" "$stage/usr/share/icons/hicolor/256x256/apps/mtg-collection-tracker.png"
cat > "$stage/DEBIAN/control" <<CONTROL
Package: mtg-collection-tracker
Version: $version
Section: games
Priority: optional
Architecture: amd64
Maintainer: MTG Collection Tracker contributors
Depends: libc6 (>= $glibc_version), libx11-6, libxcb-cursor0, libxkbcommon-x11-0, libegl1, libgl1
Recommends: tesseract-ocr, tesseract-ocr-eng, policykit-1
Description: Magic: The Gathering collection and deck tracker
 Desktop app for card inventory, decks, and webcam card scanning.
CONTROL
cat > "$stage/usr/share/applications/mtg-collection-tracker.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=MTG Collection Tracker
Comment=Magic: The Gathering collection and deck tracker
Exec=/opt/mtg-collection-tracker/mtg-collection-tracker
Icon=mtg-collection-tracker
Terminal=false
Categories=Game;Utility;
DESKTOP
dpkg-deb --root-owner-group --build "$stage" "$root/release/linux/mtg-collection-tracker_amd64.deb"
