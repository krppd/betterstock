#!/usr/bin/env bash
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."

version="${BETTERSTOCK_VERSION:-}"
if [[ ! "$version" =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    version="$(python -c 'import config; print(config.APP_VERSION)')"
fi
version="${version#v}"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
[[ "$(dpkg --print-architecture)" == amd64 ]]
dist_dir="$(realpath "${1:-dist}")"
test -x "$dist_dir/BetterStock/BetterStock"

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
install -d -m 0755 "$stage/DEBIAN" "$stage/opt/betterstock" "$stage/usr/bin" \
    "$stage/usr/share/applications" "$stage/usr/share/pixmaps" \
    "$stage/usr/share/doc/betterstock"
chmod 0755 "$stage"
cp -a "$dist_dir/BetterStock/." "$stage/opt/betterstock/"
ln -s /opt/betterstock/BetterStock "$stage/usr/bin/betterstock"
install -m 0644 Recursos/logo_u.png "$stage/usr/share/pixmaps/betterstock.png"
install -m 0644 LICENSE "$stage/usr/share/doc/betterstock/copyright"
cat > "$stage/usr/share/applications/betterstock.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=BetterStock
Exec=betterstock
Icon=betterstock
Terminal=false
Categories=Office;Finance;
DESKTOP
size="$(du -sk "$stage" | cut -f1)"
cat > "$stage/DEBIAN/control" <<CONTROL
Package: betterstock
Version: $version
Architecture: amd64
Maintainer: BetterStock <krppd@users.noreply.github.com>
Section: office
Priority: optional
Installed-Size: $size
Depends: libc6 (>= 2.35), libgl1, libegl1, libdbus-1-3, libfontconfig1, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-xfixes0, libxcb-xinerama0, libx11-xcb1, libxcb-shm0, libxcb-sync1, libxcb-xkb1, libxrender1, libxext6, libsm6, libice6
Recommends: cups
Homepage: https://betterstock.tech
Description: Inventory and point of sale management
 BetterStock Free manages stock, sales, cash, customers and receipts locally.
CONTROL
package="$dist_dir/betterstock_${version}_amd64.deb"
dpkg-deb -Zxz -z3 --root-owner-group --build "$stage" "$package"
dpkg-deb --info "$package"
(cd "$dist_dir" && sha256sum "betterstock_${version}_amd64.deb" > SHA256-linux.txt)
