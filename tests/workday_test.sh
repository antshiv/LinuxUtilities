#!/bin/bash
# Run real Terminator and Awesome in a private X and D-Bus session.
set -eu
cd "$(dirname "$0")/.."
base=$(mktemp -d)
trap 'rm -r -- "$base"' EXIT
export HOME=$base PATH=$base/bin:/usr/bin:/bin SHELL=/bin/bash
export XDG_CONFIG_HOME=$base/config XDG_RUNTIME_DIR=$base/run XDG_STATE_HOME=$base/state
export XDG_DATA_HOME=$base/data XDG_CACHE_HOME=$base/cache
mkdir -p "$base"/{config/awesome,config/linuxutilities,bin,run,Programs/bin,project}
chmod 700 "$base/run"
cat >"$base/config/linuxutilities/workday.json" <<'JSON'
{"login":true,"tags":{
 "1":{"Project":{"folder":"~/project","copilot":true}},
 "2":{"One":{"ssh":"test.invalid"},"Two":{"ssh":"test.invalid"},
      "Three":{"ssh":"test.invalid"},"Four":{"ssh":"test.invalid"}},
 "3":{"Local":{"folder":"~"},"Utilities":{"folder":"~"},"Voice":{"folder":"~"}},
 "4":"firefox","5":"utilities"}}
JSON
printf '#!/bin/sh\necho "$PWD $0 $*" >>"$HOME/started"\nexec sleep 80\n' >"$base/bin/ssh"
cp "$base/bin/ssh" "$base/bin/copilot"
printf '#!/bin/sh\nexec xterm -class firefox\n' >"$base/bin/firefox"
printf '#!/bin/sh\nexec xterm -class linux_control_center\n' >"$base/Programs/bin/linux_control_center"
chmod +x "$base"/bin/* "$base"/Programs/bin/*
cat >"$base/config/awesome/rc.lua" <<'LUA'
local awful=require("awful")
awful.screen.connect_for_each_screen(function(s) awful.tag({"1","2","3","4","5"},s,awful.layout.suit.floating) end)
LUA
xvfb-run -a dbus-run-session -- bash -eu <<'CHECK'
awesome -c "$XDG_CONFIG_HOME/awesome/rc.lua" >"$HOME/awlog" 2>&1 &
sleep .6
scripts/workday.py --login
scripts/workday.py --login
scripts/workday.py
PYTHONPATH=scripts /usr/bin/python3 - <<'PY'
from collections import Counter
from pathlib import Path
from workday import windows
from voice_terminator_targets import discover_terminals, workday_label
panes = discover_terminals()
assert Counter(p[2].split(" · ")[0] for p in panes) == {"Desk 1":1,"Desk 2":4,"Desk 3":3}
assert {workday_label(p[1]) for p in panes} == {"One","Two","Three","Four","Project","Local","Utilities","Voice"}
for tag, kind in enumerate(["terminator"]*3+["firefox","linux_control_center"],1):
    assert [row[2] for row in windows(tag) if row[1]=="1"] == [kind]
log = (Path.home()/"started").read_text()
assert log.count("/bin/ssh ") == 4 and log.count("/bin/copilot ") == 1
assert f"{Path.home()}/project {Path.home()}/bin/copilot" in log
print("Workday passed")
PY
CHECK
