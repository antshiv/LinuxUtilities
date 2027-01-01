#!/usr/bin/env bash
# Called by install-desktop --build-deb in a Git checkout.
set -euo pipefail
cd "$(dirname "$(realpath "$0")")/.."
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
root=$tmp/root
app=$root/usr/lib/linuxutilities
mkdir -p "$root"/{DEBIAN,usr/bin,usr/share/applications} "$app/build/bin"
# Use only versioned runtime files. Never package a home directory or the build tree.
./build_agent.sh "$app/build/bin/linuxutilities-api"
ln -s ../lib/linuxutilities/build/bin/linuxutilities-api "$root/usr/bin/linuxutilities-api"
git ls-files -z -- scripts linuxutils assets icons config packaging/voice terminator_plugins \
    rc.lua install-desktop install-voice linuxutilities voice docs/workday.md docs/guides/SHORTCUTS_CHEATSHEET.md docs/guides/MICROPHONE_HELP.md \
    webapps ':(top,glob)launch*.sh' ':(top,glob)presenter*.sh' \
    import_screenshots.sh install_gromit_profile.sh manim_tools.sh workspace_browse.sh | \
    tar -cf - --null --no-recursion -T - | tar -xf - -C "$app"
python3 scripts/android_release.py "$app/assets/android/AntshivNetwork.apk"
install -m755 build/bin/linux_control_center "$app/build/bin/"
strip --strip-debug "$app/build/bin/linux_control_center"
ln -s ../lib/linuxutilities/linuxutilities "$root/usr/bin/linuxutilities"
arch=$(dpkg --print-architecture)
version="1.0~$(git show -s --format=%ct HEAD).$(git rev-parse --short HEAD)"
dependencies=$(printf '%s, ' "$@")
cat >"$root/DEBIAN/control" <<CONTROL
Package: linuxutilities
Version: $version
Architecture: $arch
Section: x11
Priority: optional
Maintainer: LinuxUtilities contributors <antshiv@users.noreply.github.com>
Homepage: https://github.com/antshiv/LinuxUtilities
Depends: ${dependencies}libgtk-4-1 (>= 4.12), libxrandr2, libx11-6, python3 (>= 3.11)
Description: LinuxUtilities Control Center and AwesomeWM enhancements
 Includes Day Notes, the calendar, printer controls and workspace editor.
 Run linuxutilities setup as a desktop user to enable Awesome and voice.
CONTROL
cat >"$root/usr/share/applications/linuxutilities.desktop" <<'ENTRY'
[Desktop Entry]
Type=Application
Name=LinuxUtilities
Exec=/usr/bin/linuxutilities
Icon=preferences-system
Categories=Settings;DesktopSettings;
ENTRY
cat >"$root/usr/share/applications/linuxutilities-android.desktop" <<'ENTRY'
[Desktop Entry]
Type=Application
Name=Install on Android
Exec=/usr/bin/linuxutilities android-qr
Icon=/usr/lib/linuxutilities/assets/antshiv/antshiv-robotics-icon-on-dark.svg
Categories=Utility;
ENTRY
chmod -R go-w "$root"
dpkg-deb --root-owner-group --build "$root" "build/linuxutilities_${version}_${arch}.deb"
