# Omarchy Tiled Fullscreen

A lightweight [Omarchy](https://omarchy.org) shell `service` plugin (`ironsidexxvi.tiled-fullscreen`) that decouples **app fullscreen** from **tile fullscreen**:

- **Click fullscreen on a video** (YouTube, Kick, Twitch, VLC, mpv, etc.) → it fills **only its current tile**, so you can keep watching full-bleed inside your split layout.
- **Press `Super + F` or 4-finger swipe down** → expands that tile to **true monitor fullscreen** and back, independently:
  - If the video was **already fullscreen inside its tile** before you pressed `Super + F`, pressing `Super + F` again returns it to **fullscreen inside the tile** instead of kicking the video out of fullscreen.
  - If the window was **not** fullscreen inside its tile before you pressed `Super + F`, pressing `Super + F` again exits both — identical to stock Omarchy `Super + F`.

Zero bar clutter, zero polling, zero manual edits to `~/.config/hypr/hyprland.lua`, and cleanly reversible with `omarchy plugin disable` or `omarchy plugin remove`.

## Install

```bash
omarchy plugin add https://github.com/IronsideXXVI/omarchy-tiled-fullscreen.git --enable
```

That's it — it activates immediately with no logout or config edits required.

## How It Works

Omarchy's Hyprland Lua config automatically loads every regular `*.lua` module in `~/.local/state/omarchy/toggles/hypr/` via `default.hypr.toggles`.

When enabled, `Service.qml` atomically installs `hypr/tiled-fullscreen.lua` there and reloads Hyprland (only when installed or updated — never on routine shell restarts). Inside Hyprland's native Lua engine:

1. Sets `o.window(".*", { sync_fullscreen = false })` so app-initiated fullscreen requests stay inside the current tile.
2. Rebinds `Super + F` (and the 4-finger swipe down gesture, unless `omarchy_default_gestures = false`) to `o.toggle_system_fullscreen()`, which tracks whether the app was already fullscreen in its tile before entering monitor fullscreen.
3. Registers `o.bind_expressions` so the `Super + K` keybindings menu continues to display and trigger `Full screen` cleanly.
4. Works alongside Omarchy's built-in `Super + Ctrl + F` ("Tiled full screen") shortcut.

When you disable or remove the plugin, it automatically removes its managed toggle file and reloads Hyprland so stock `Super + F`, 4-finger swipe down, and `sync_fullscreen` behavior are immediately restored.

## Manage

```bash
omarchy plugin update ironsidexxvi.tiled-fullscreen
omarchy plugin disable ironsidexxvi.tiled-fullscreen
omarchy plugin enable ironsidexxvi.tiled-fullscreen
omarchy plugin remove ironsidexxvi.tiled-fullscreen
```

Inspect status or trigger a sync via `omarchy-shell`:

```bash
omarchy-shell tiled-fullscreen status
omarchy-shell tiled-fullscreen sync
```

## Optional Customization

Because `~/.config/hypr/bindings.lua` loads before `default.hypr.toggles`, you can optionally override the keybind or gesture in `~/.config/hypr/bindings.lua`:

```lua
-- Use a different keybind (default: "SUPER + F"), or set to false to keep your own SUPER + F bind:
omarchy_tiled_fullscreen_keybind = "SUPER + SHIFT + F"

-- Keep the stock 4-finger swipe down gesture untouched:
omarchy_tiled_fullscreen_gesture = false
```

## Development & Tests

```bash
omarchy plugin validate .
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
