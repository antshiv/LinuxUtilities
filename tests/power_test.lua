local power=require("linuxutils.power")
local state,hits={},{}
for _,pct in ipairs({30,20,18,20,10,8,5,2}) do
    power.update(state,{status="Discharging",percent=pct,time=""},function(level) table.insert(hits,level) end)
end
assert(table.concat(hits)=="123")
assert(power.update(state,{status="Charging",percent=2},error):find("2%%"))
assert(state.level==0)
power.update(state,{status="Discharging",percent=4},function(level) assert(level==3) end)
assert(state.level==3)
print("Battery alert thresholds and reset passed")
