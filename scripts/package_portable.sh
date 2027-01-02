#!/usr/bin/env bash
# Portable channel. The larger AwesomeWM bundle remains a separate, higher-versioned build.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
root=$stage/root
app=$root/usr/lib/linuxutilities
mkdir -p "$root"/{DEBIAN,usr/bin,usr/share/applications} "$app" build/portable
./build_agent.sh "$app/build/bin/linuxutilities-api"
ln -s ../lib/linuxutilities/build/bin/linuxutilities-api "$root/usr/bin/linuxutilities-api"
git ls-files -z -- scripts webapps launch_presenter_canvas.sh launch_presenter_storyboard.sh launch_teleprompter.sh assets/antshiv assets/clock assets/model-icons assets/examples linuxutilities voice import_screenshots.sh docs/guides/MICROPHONE_HELP.md |
    tar -cf - --null --no-recursion -T - | tar -xf - -C "$app"
ln -s ../lib/linuxutilities/scripts/portable-launcher "$root/usr/bin/linuxutilities"
arch=$(dpkg --print-architecture)
version="0.1.$(git show -s --format=%ct HEAD)"
export SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD)
cat >"$root/DEBIAN/control" <<CONTROL
Package: linuxutilities
Version: $version
Architecture: $arch
Section: utils
Priority: optional
Maintainer: Antshiv Robotics <124465119+antshiv@users.noreply.github.com>
Homepage: https://antshiv.github.io/LinuxUtilities/portable.html
Depends: bash, python3 (>= 3.11), python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, librsvg2-common, libfontconfig1, git, ca-certificates, openssh-client, iproute2
Recommends: x-terminal-emulator, python3-numpy, python3-pil, python3-qrcode, wireguard-tools, nftables, v4l-utils, wl-clipboard, xclip
Suggests: python3-venv, build-essential, gir1.2-gtksource-4, pipewire-bin, wireplumber, tesseract-ocr, espeak-ng
Description: LinuxUtilities portable AI, notes and compute desktop
 Launch LinuxUtilities from Applications to set up local models,
 inspect compute nodes and configure keyboard shortcuts.
 C-Kernel-Engine and model files are fetched per user on first use.
CONTROL
cat >"$root/usr/share/applications/linuxutilities.desktop" <<'ENTRY'
[Desktop Entry]
Type=Application
Name=LinuxUtilities
Comment=Local AI, compute nodes, network and notes
Exec=/usr/bin/linuxutilities
Icon=/usr/lib/linuxutilities/assets/antshiv/launcher.svg
Categories=Utility;
Keywords=AI;Compute;WireGuard;OCR;Speech;Notes;
Actions=Engines;Compute;Notes;

[Desktop Action Engines]
Name=AI Engines
Exec=/usr/bin/linuxutilities engines

[Desktop Action Compute]
Name=Compute
Exec=/usr/bin/linuxutilities compute

[Desktop Action Notes]
Name=Day Notes
Exec=/usr/bin/linuxutilities notes
ENTRY
chmod -R a+rX,go-w "$root"
dpkg-deb --root-owner-group --build "$root" "build/portable/linuxutilities_${version}_${arch}.deb"
