#!/bin/bash
# Authorize the active local desktop session for this one USB product.
set -eu
exec sudo /bin/sh -ec '
rule=/etc/udev/rules.d/70-linuxutilities-atem-be83.rules
line="SUBSYSTEM==\"usb\", ENV{DEVTYPE}==\"usb_device\", ATTR{idVendor}==\"1edb\", ATTR{idProduct}==\"be83\", TAG+=\"uaccess\""
if [ -e "$rule" ]; then
    [ "$(cat "$rule")" = "$line" ] || { echo "Existing custom rule preserved" >&2; exit 1; }
else
    umask 022
    printf "%s\n" "$line" >"$rule"
fi
udevadm control --reload-rules
udevadm trigger --action=change --subsystem-match=usb --attr-match=idVendor=1edb --attr-match=idProduct=be83 --settle
'
