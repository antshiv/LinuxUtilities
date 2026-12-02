-- Render the waveform of a saved summary using mpv's actual playback clock.
local options = {peaks = ""}
require("mp.options").read_options(options, "summary_player")
local bars = {"·", "▁", "▂", "▃", "▄", "▅", "▆", "█"}

local function clock(seconds)
    seconds = math.floor(seconds)
    return string.format("%d:%02d", math.floor(seconds / 60), seconds % 60)
end

local function display()
    local duration = mp.get_property_number("duration", 0)
    if duration <= 0 then return end
    local ended = mp.get_property_bool("eof-reached", false)
    local pos = ended and duration or mp.get_property_number("time-pos", 0)
    local column = math.min(#options.peaks, 1 + math.floor(#options.peaks * pos / duration))
    local plot = {}
    for i = 1, #options.peaks do
        plot[i] = i == column and "│" or bars[1 + tonumber(options.peaks:sub(i, i))]
    end
    local state = ended and "END" or (mp.get_property_bool("pause") and "PAUSE" or "PLAY")
    local status = string.format("%s %s/%s  %.2fx  %s", state, clock(pos), clock(duration),
                                 mp.get_property_number("speed", 1), table.concat(plot))
    mp.set_property("term-status-msg", status)
end

local function seek(value, mode)
    local ended = mp.get_property_bool("eof-reached", false)
    mp.commandv("seek", value, mode .. "+exact")
    if ended then mp.set_property_bool("pause", false) end
end

local function change_speed(delta)
    local speed = mp.get_property_number("speed", 1)
    mp.set_property_number("speed", math.max(0.5, math.min(3, speed + delta)))
end

mp.add_forced_key_binding("SPACE", "toggle-summary", function()
    if mp.get_property_bool("eof-reached", false) then seek(0, "absolute")
    else mp.commandv("cycle", "pause") end
end)
mp.add_forced_key_binding("LEFT", "back", function() seek(-5, "relative") end)
mp.add_forced_key_binding("RIGHT", "forward", function() seek(5, "relative") end)
mp.add_forced_key_binding("HOME", "restart", function() seek(0, "absolute"); mp.set_property_bool("pause", false) end)
mp.add_forced_key_binding("[", "slower", function() change_speed(-0.25) end)
mp.add_forced_key_binding("]", "faster", function() change_speed(0.25) end)
mp.add_forced_key_binding("0", "normal-speed", function() mp.set_property_number("speed", 1) end)
mp.add_forced_key_binding("UP", "louder", function() mp.commandv("add", "volume", 5) end)
mp.add_forced_key_binding("DOWN", "quieter", function() mp.commandv("add", "volume", -5) end)
mp.add_forced_key_binding("m", "mute", function() mp.commandv("cycle", "mute") end)
mp.add_forced_key_binding("q", "close-player", function() mp.commandv("quit", 0) end)
mp.add_periodic_timer(0.15, display)
