-- Read the laptop battery directly so Bluetooth devices cannot replace it.
local M = {}
local function read(path)
    local file = io.open(path, "r")
    if not file then return end
    local value = file:read("*l")
    file:close()
    return value
end

function M.sample(root)
    root = root or "/sys/class/power_supply"
    for i = 0, 9 do
        local base = root .. "/BAT" .. i .. "/"
        local pct = tonumber(read(base .. "capacity") or "")
        if pct and pct >= 0 and pct <= 100 then
            local status = read(base .. "status") or "Unknown"
            local energy = tonumber(read(base .. "energy_now") or "")
            local power = tonumber(read(base .. "power_now") or "")
            local full = tonumber(read(base .. "energy_full") or "")
            local minutes
            if energy and power and power > 0 then
                if status == "Discharging" then minutes = 60 * energy / power
                elseif full and status == "Charging" then minutes = 60 * (full - energy) / power end
            end
            local remaining = ""
            if minutes and minutes > 0 and minutes < 1440 then
                remaining = string.format("~%dh %02dm %s",math.floor(minutes/60),math.floor(minutes%60),
                    status == "Charging" and "to full" or "remaining")
            end
            return {percent=pct, status=status, time=remaining}
        end
    end
end

function M.update(state, sample, notify)
    if not sample then return " BAT — " end
    local pct = sample.percent
    local draining = sample.status == "Discharging"
    local level = draining and (pct <= 5 and 3 or pct <= 10 and 2 or pct <= 20 and 1 or 0) or 0
    if not draining and sample.status ~= "Unknown" or pct > 22 then state.level = 0 end
    if level > (state.level or 0) then
        state.level = level
        notify(level, pct, sample.time)
    end
    local color = level >= 2 and "#ff857f" or level == 1 and "#ffce71" or "#86ead0"
    local icon = sample.status == "Charging" and "⚡" or level > 0 and "LOW" or "BAT"
    return string.format(" <span foreground='%s'><b>%s %d%%</b></span> ",color,icon,pct)
end

function M.monitor(gears, render)
    local state, alert = {}, nil
    local function refresh()
        local sample = M.sample()
        if alert and sample and (sample.status == "Charging" or sample.status == "Full") then
            require("naughty").destroy(alert)
            alert = nil
        end
        local markup = M.update(state,sample,function(level,pct,time)
            local naughty = require("naughty")
            if alert then naughty.destroy(alert) end
            alert = naughty.notify({
                title = "Laptop battery at " .. pct .. "%",
                text = "Plug in power and save your work." .. (time ~= "" and ("\n"..time) or ""),
                preset = level >= 2 and naughty.config.presets.critical or nil,
                timeout = level >= 2 and 0 or 15,
                destroy = function() alert = nil end,
            })
        end)
        render(markup,sample)
        return true
    end
    local timer=gears.timer.start_new(15,refresh)
    refresh()
    return refresh,timer
end
return M
