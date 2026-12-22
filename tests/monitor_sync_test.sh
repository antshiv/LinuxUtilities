#!/usr/bin/env bash
# Exercise both directions without touching the active X server.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export XDG_RUNTIME_DIR="$tmp" PATH="$tmp:$PATH"
cat > "$tmp/xrandr" <<'SH'
#!/bin/bash
if [[ $1 == --query ]]; then
    echo "eDP-1 connected primary 1920x1200+0+0"
    echo "HDMI-1 $STATUS 1920x1080+1920+0"
else
    echo "$*" >> "$XDG_RUNTIME_DIR/actions"
fi
SH
cat > "$tmp/awesome-client" <<'SH'
#!/bin/bash
lua "$XDG_RUNTIME_DIR/check.lua" "$1"
SH
chmod +x "$tmp/xrandr" "$tmp/awesome-client"
cat > "$tmp/check.lua" <<'LUA'
local function display(output)
    local s={outputs={[output]=true},tags={},all_clients={}}
    for i=1,9 do
        s.tags[i]={index=i,view_only=function(t) s.selected_tag=t end}
    end
    s.selected_tag=s.tags[4]
    return s
end
local panel,hdmi=display("eDP-1"),display("HDMI-1")
function screen(_,prev)
    if not prev then return panel elseif prev==panel then return hdmi end
end
awesome={register_xproperty=function() end}
package.loaded.awful={screen={focus=function(s) assert(s==panel) end}}
local merge=os.getenv("STATUS")=="disconnected"
local src,dst=hdmi,panel
if not merge then src,dst=panel,hdmi end
dst.selected_tag=dst.tags[1]
local c={screen=src,mark=merge and "" or "4",list={src.tags[2],src.tags[3]}}
function c:get_xproperty() return self.mark end
function c:set_xproperty(_,v) self.mark=v end
function c:tags(tags)
    if tags then self.list=tags; src.all_clients={} end
    return self.list
end
local native={screen=panel,get_xproperty=function() return "" end}
src.all_clients=merge and {c} or {native,c}
local result=assert(load(arg[1]))()
assert(result=="OK "..(merge and "merge" or "restore").." 1")
assert(c.screen==dst and native.screen==panel)
assert(c.list[1]==dst.tags[2] and c.list[2]==dst.tags[3])
assert(c.mark==(merge and "4" or ""))
assert(dst.selected_tag==dst.tags[merge and 1 or 4])
print('string "'..result..'"')
LUA
STATUS=disconnected ./scripts/monitor-sync
STATUS=connected ./scripts/monitor-sync
grep -q 'HDMI-1 --off' "$tmp/actions"
grep -q -- '--right-of eDP-1' "$tmp/actions"
