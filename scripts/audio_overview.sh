#!/usr/bin/env bash
# Read-only snapshot for the three device cards and the detailed report.
export LC_ALL=C
cd "$(dirname "$0")" || exit 1
sink=$(pactl get-default-sink)
pactl list sinks | awk -v sink="$sink" '
    $1=="Name:" {current=($2==sink)}
    current && $1=="Description:" {sub(/^[[:space:]]*Description: /,"");print "OUTPUT " $0}
    current && $1=="Mute:" {print "MUTED " $2}
    current && $1=="Volume:" {print "LEVEL " $5}'
pactl get-source-mute @DEFAULT_SOURCE@ | awk '{print "MICMUTE " $2}'
timeout 4 ./audio_bt_profile.sh gui-summary
printf '\nINPUT ROUTING\n'
timeout 4 ./audio_source_route.sh gui-summary
printf '\n'
/usr/bin/python3 ./audio_devices.py
