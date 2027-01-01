#!/bin/bash
# Install a per-user Git cache timer on a trusted Linux development machine.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")"; pwd)
config=$HOME/.config/linuxutilities/forge.json
units=$HOME/.config/systemd/user
target=$HOME/.local/lib/linuxutilities
mkdir -p "$units" "$target" "$(dirname "$config")"
if [[ ! -e $config ]]; then
    echo "Create $config using docs/_pages/portable.html#forge-sync and enroll the device SSH key first." >&2
    exit 1
fi
install -m 700 "$root/forge_sync.py" "$target/forge_sync.py"
cat >"$units/linuxutilities-forge.service" <<'UNIT'
[Unit]
Description=Refresh private Git caches over WireGuard
[Service]
Type=oneshot
UMask=0077
TimeoutStartSec=2h
Nice=10
ExecStart=%h/.local/lib/linuxutilities/forge_sync.py %h/.config/linuxutilities/forge.json
UNIT
cat >"$units/linuxutilities-forge.timer" <<'UNIT'
[Unit]
Description=Catch up private Git caches after reconnecting
[Timer]
OnStartupSec=45s
OnUnitInactiveSec=3min
AccuracySec=10s
[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable --now linuxutilities-forge.timer
systemctl --user start linuxutilities-forge.service
