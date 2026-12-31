#!/bin/bash
# Run on the hub with sudo. The existing wg-quick configuration stays in place.
set -euo pipefail
[[ $EUID == 0 && $# == 5 ]] || { echo 'Usage: sudo install_vpn_directory.sh INTERFACE HUB_IP SUBNET HUB_NAME ADMIN_IP'; exit 2; }
cd "$(dirname "$(realpath "$0")")"
dev=$1
hub=$2
[[ $dev =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,14}$ && $hub =~ ^[0-9.]+$ ]]
test -f "/etc/wireguard/$dev.conf"
ip -4 -o address show dev "$dev" | awk '{print $4}' | cut -d/ -f1 |grep -Fxq "$hub"
/usr/bin/python3 -I - "$@" <<'PY'
import ipaddress,json,sys,re,os
dev,hub,network,name,admin=sys.argv[1:]
net=ipaddress.IPv4Network(network)
if not re.fullmatch('[A-Za-z0-9_-]{1,32}',name) or any(ipaddress.IPv4Address(x) not in net for x in [hub,admin]):
    sys.exit('Invalid directory profile')
os.umask(0o077)
with open('/etc/wireguard/linuxutilities-directory.json','w') as f:
    json.dump(dict(interface=dev,hub=hub,network=network,name=name,protected=[admin]),f)
PY
bin=/usr/local/libexec/linuxutilities-vpn-directory
install -Dm755 vpn_directory.py "$bin"
"$bin" snapshot
unit=/etc/systemd/system/linuxutilities-vpn
cat >"$unit-snapshot.service" <<UNIT
[Unit]
After=wg-quick@$dev.service
[Service]
Type=oneshot
ExecStart=$bin snapshot
ProtectSystem=strict
ReadWritePaths=/run
ProtectHome=yes
PrivateTmp=yes
NoNewPrivileges=yes
CapabilityBoundingSet=CAP_NET_ADMIN
UNIT
cat >"$unit-snapshot.timer" <<UNIT
[Timer]
OnBootSec=15s
OnUnitActiveSec=30s
AccuracySec=3s
[Install]
WantedBy=timers.target
UNIT
cat >"$unit-directory.service" <<UNIT
[Unit]
After=wg-quick@$dev.service linuxutilities-vpn-snapshot.service
Wants=linuxutilities-vpn-snapshot.service
[Service]
DynamicUser=yes
ExecStart=$bin serve $dev $hub
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
NoNewPrivileges=yes
CapabilityBoundingSet=
Restart=on-failure
RestartSec=10s
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now linuxutilities-vpn-snapshot.timer linuxutilities-vpn-directory.service
systemctl restart linuxutilities-vpn-directory.service
sleep 1
systemctl is-active linuxutilities-vpn-directory.service
