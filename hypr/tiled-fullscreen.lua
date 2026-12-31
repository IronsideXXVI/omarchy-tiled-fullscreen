-- Managed by the ironsidexxvi.tiled-fullscreen Omarchy plugin.
-- Keep app-initiated fullscreen inside the current tile while preserving
-- independent system fullscreen behavior for Super+F and 4-finger swipe down.

if _G.omarchy_tiled_fullscreen_loaded then
  return
end
_G.omarchy_tiled_fullscreen_loaded = true

o.window(".*", { sync_fullscreen = false })

local client_fs_before_system_fs = {}

hl.on("window.close", function(window)
  if window then
    client_fs_before_system_fs[window.address] = nil
  end
end)

local function toggle_system_fullscreen()
  local window = hl.get_active_window()
  if not window then
    return
  end

  local addr = window.address
  local internal = window.fullscreen or 0
  local client = window.fullscreen_client or 0

  if internal ~= 2 then
    -- Entering system fullscreen: remember whether the app was already
    -- fullscreen inside its tile so exiting can preserve that state.
    client_fs_before_system_fs[addr] = (client == 2) or nil
    hl.dispatch(hl.dsp.window.set_prop({ prop = "sync_fullscreen", value = "true", window = window }))
    hl.dispatch(hl.dsp.window.fullscreen({ mode = "fullscreen", window = window }))
    hl.dispatch(hl.dsp.window.set_prop({ prop = "sync_fullscreen", value = "unset", window = window }))
  else
    -- Leaving system fullscreen: if the app was already fullscreen in its tile
    -- beforehand, restore only the tile; otherwise exit both just like stock Super+F.
    local keep_client = client_fs_before_system_fs[addr] and client == 2
    client_fs_before_system_fs[addr] = nil

    if keep_client then
      hl.dispatch(hl.dsp.window.fullscreen({ mode = "fullscreen", window = window }))
    else
      hl.dispatch(hl.dsp.window.set_prop({ prop = "sync_fullscreen", value = "true", window = window }))
      hl.dispatch(hl.dsp.window.fullscreen({ mode = "fullscreen", window = window }))
      hl.dispatch(hl.dsp.window.set_prop({ prop = "sync_fullscreen", value = "unset", window = window }))
    end
  end
end

o.toggle_system_fullscreen = toggle_system_fullscreen
if o.bind_expressions then
  o.bind_expressions[toggle_system_fullscreen] = "o.toggle_system_fullscreen()"
end

if _G.omarchy_tiled_fullscreen_keybind ~= false then
  local keybind = type(_G.omarchy_tiled_fullscreen_keybind) == "string"
    and _G.omarchy_tiled_fullscreen_keybind ~= ""
    and _G.omarchy_tiled_fullscreen_keybind
    or "SUPER + F"
  o.rebind(keybind, "Full screen", toggle_system_fullscreen)
end

if _G.omarchy_default_gestures ~= false and _G.omarchy_tiled_fullscreen_gesture ~= false then
  hl.gesture({ fingers = 4, direction = "down", action = "unset" })
  hl.gesture({ fingers = 4, direction = "down", action = toggle_system_fullscreen })
end
