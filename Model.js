.pragma library

// Pure helper logic for ironsidexxvi.tiled-fullscreen so path resolution,
// status parsing, shell.json enablement checks, and cleanup script generation
// stay unit-testable outside Quickshell.

var PLUGIN_ID = "ironsidexxvi.tiled-fullscreen"
var TOGGLE_FILENAME = "ironsidexxvi-tiled-fullscreen.lua"

function trimTrailingSlashes(path) {
  var s = String(path || "")
  while (s.length > 1 && s.charAt(s.length - 1) === "/") {
    s = s.slice(0, -1)
  }
  return s
}

function fileUrlToPath(url) {
  var s = String(url || "")
  if (s.indexOf("file://") === 0) {
    s = s.slice(7)
  }
  try {
    return decodeURIComponent(s)
  } catch (e) {
    return s
  }
}

function resolveStateHome(xdgStateHome, homeDir) {
  var state = trimTrailingSlashes(xdgStateHome)
  if (state) return state
  var home = trimTrailingSlashes(homeDir)
  return home ? (home + "/.local/state") : ".local/state"
}

function resolveConfigHome(xdgConfigHome, homeDir) {
  var cfg = trimTrailingSlashes(xdgConfigHome)
  if (cfg) return cfg
  var home = trimTrailingSlashes(homeDir)
  return home ? (home + "/.config") : ".config"
}

function toggleFilePath(xdgStateHome, homeDir) {
  return resolveStateHome(xdgStateHome, homeDir) + "/omarchy/toggles/hypr/" + TOGGLE_FILENAME
}

function shellConfigPath(xdgConfigHome, homeDir) {
  return resolveConfigHome(xdgConfigHome, homeDir) + "/omarchy/shell.json"
}

function lockFilePath(xdgRuntimeDir) {
  var runtime = trimTrailingSlashes(xdgRuntimeDir)
  var base = runtime ? runtime : "/tmp"
  return base + "/ironsidexxvi-tiled-fullscreen.lock"
}

function entryMatchesId(entry, pluginId) {
  if (typeof entry === "string") {
    return entry === pluginId
  }
  return !!(entry && typeof entry === "object" && String(entry.id || "") === pluginId)
}

function isPluginEnabledInShellConfig(config, pluginId) {
  if (!config || typeof config !== "object") return false
  var id = String(pluginId || PLUGIN_ID)

  if (Array.isArray(config.disabledPlugins) && config.disabledPlugins.indexOf(id) !== -1) {
    return false
  }

  if (Array.isArray(config.plugins)) {
    for (var i = 0; i < config.plugins.length; i++) {
      if (entryMatchesId(config.plugins[i], id)) return true
    }
  }

  if (config.bar && typeof config.bar === "object" && config.bar.layout && typeof config.bar.layout === "object") {
    var sections = Object.keys(config.bar.layout)
    for (var s = 0; s < sections.length; s++) {
      var list = config.bar.layout[sections[s]]
      if (!Array.isArray(list)) continue
      for (var j = 0; j < list.length; j++) {
        if (entryMatchesId(list[j], id)) return true
      }
    }
  }

  return false
}

function parseStatusOutput(rawText) {
  var fallback = {
    active: false,
    inSync: false,
    targetPath: "",
    sourcePath: ""
  }
  var text = String(rawText || "").trim()
  if (!text) return fallback

  try {
    var parsed = JSON.parse(text)
    if (!parsed || typeof parsed !== "object") return fallback
    return {
      active: parsed.active === true,
      inSync: parsed.inSync === true,
      targetPath: String(parsed.targetPath || ""),
      sourcePath: String(parsed.sourcePath || "")
    }
  } catch (e) {
    return fallback
  }
}

// Self-contained cleanup script executed detached in Component.onDestruction.
// It receives all paths as positional arguments ($1..$5) so nothing is ever
// shell-interpolated and cleanup still succeeds even if `omarchy plugin remove`
// deletes the plugin directory moments after disabling it.
function buildCleanupShellCommand() {
  return [
    "set -euo pipefail",
    "plugin_id=\"$1\"",
    "plugin_dir=\"$2\"",
    "shell_config=\"$3\"",
    "target=\"$4\"",
    "lock_file=\"$5\"",
    "",
    "should_remove() {",
    "  if [[ ! -f \"$plugin_dir/manifest.json\" ]]; then",
    "    return 0",
    "  fi",
    "  if [[ ! -f \"$shell_config\" ]]; then",
    "    return 0",
    "  fi",
    "  local state",
    "  state=$(jq -r --arg id \"$plugin_id\" '",
    "    def matches: (if type == \"string\" then . else .id? end) == $id;",
    "    if type != \"object\" then \"invalid\"",
    "    elif ((.disabledPlugins // []) | index($id)) != null then \"disabled\"",
    "    elif ((.plugins // []) | type == \"array\" and any(matches)) then \"enabled\"",
    "    elif ((.bar.layout // {}) | type == \"object\" and (to_entries | any(.value | type == \"array\" and any(matches)))) then \"enabled\"",
    "    else \"disabled\"",
    "    end",
    "  ' \"$shell_config\" 2>/dev/null || echo \"invalid\")",
    "  [[ \"$state\" == \"disabled\" ]]",
    "}",
    "",
    "remove_now=0",
    "for delay in 0 0.05 0.1 0.15 0.25; do",
    "  if [[ \"$delay\" != \"0\" ]]; then",
    "    sleep \"$delay\"",
    "  fi",
    "  if should_remove; then",
    "    remove_now=1",
    "    break",
    "  fi",
    "done",
    "",
    "(( remove_now )) || exit 0",
    "",
    "mkdir -p \"$(dirname \"$lock_file\")\"",
    "exec 9>\"$lock_file\"",
    "flock 9",
    "",
    "if ! should_remove; then",
    "  exit 0",
    "fi",
    "",
    "if [[ -e \"$target\" || -L \"$target\" ]]; then",
    "  rm -f \"$target\"",
    "  if [[ \"${OMARCHY_TILED_FULLSCREEN_NO_RELOAD:-0}\" != \"1\" ]]; then",
    "    if command -v omarchy-hyprland-reload-guard >/dev/null 2>&1 && omarchy-hyprland-reload-guard paused >/dev/null 2>&1; then",
    "      exit 0",
    "    fi",
    "    if command -v omarchy-restart-hyprctl >/dev/null 2>&1; then",
    "      OMARCHY_RELOAD_SKIP_REPLACED=1 omarchy-restart-hyprctl >/dev/null 2>&1 || true",
    "    elif command -v hyprctl >/dev/null 2>&1; then",
    "      hyprctl reload >/dev/null 2>&1 || true",
    "    fi",
    "  fi",
    "fi"
  ].join("\n")
}
