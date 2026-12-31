import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import "Model.js" as TiledModel

// Background Omarchy shell service plugin: keeps the managed Hyprland Lua
// toggle in ~/.local/state/omarchy/toggles/hypr/ synced while enabled and
// cleanly removes it when the plugin is disabled or removed.
// Zero polling, zero bar clutter, and native zero-latency Hyprland Lua speed.
Item {
  id: root

  property var shell: null
  property var manifest: null
  property var pluginRegistry: null
  property var settings: ({})

  readonly property string pluginId: TiledModel.PLUGIN_ID
  readonly property string pluginDir: TiledModel.trimTrailingSlashes(TiledModel.fileUrlToPath(Qt.resolvedUrl(".")))
  readonly property string luaSourcePath: TiledModel.fileUrlToPath(Qt.resolvedUrl("hypr/tiled-fullscreen.lua"))
  readonly property string syncScriptPath: TiledModel.fileUrlToPath(Qt.resolvedUrl("bin/sync-hypr-toggle"))
  readonly property string homeDir: Quickshell.env("HOME") || ""
  readonly property string toggleTargetPath: TiledModel.toggleFilePath(Quickshell.env("XDG_STATE_HOME"), homeDir)
  readonly property string shellConfigPath: TiledModel.shellConfigPath(Quickshell.env("XDG_CONFIG_HOME"), homeDir)
  readonly property string lockFilePath: TiledModel.lockFilePath(Quickshell.env("XDG_RUNTIME_DIR"))

  property bool active: false
  property bool inSync: false
  property string lastAction: ""
  property string lastError: ""

  function syncToggle() {
    if (syncProcess.running) return
    syncProcess.command = ["bash", root.syncScriptPath, "sync", root.luaSourcePath]
    syncProcess.running = true
  }

  function refreshStatus() {
    if (statusProcess.running) return
    statusProcess.command = ["bash", root.syncScriptPath, "status", root.luaSourcePath]
    statusProcess.running = true
  }

  Process {
    id: syncProcess
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        root.lastAction = String(text || "").trim()
      }
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        root.lastError = String(text || "").trim()
      }
    }
    onExited: function(exitCode) {
      if (exitCode === 0) {
        root.active = true
        root.inSync = true
        root.lastError = ""
      } else {
        console.warn("ironsidexxvi.tiled-fullscreen: sync failed (" + exitCode + "): " + root.lastError)
      }
      root.refreshStatus()
    }
  }

  Process {
    id: statusProcess
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var parsed = TiledModel.parseStatusOutput(text)
        root.active = parsed.active
        root.inSync = parsed.inSync
      }
    }
  }

  ShellIpc {
    target: "tiled-fullscreen"

    function status(): string {
      return JSON.stringify({
        pluginId: root.pluginId,
        active: root.active,
        inSync: root.inSync,
        lastAction: root.lastAction,
        targetPath: root.toggleTargetPath
      })
    }

    function sync(): string {
      root.syncToggle()
      return "syncing"
    }

    function toggle(): string {
      Quickshell.execDetached([
        "hyprctl",
        "eval",
        "if o and o.toggle_system_fullscreen then o.toggle_system_fullscreen() end"
      ])
      return "ok"
    }
  }

  Component.onCompleted: {
    root.syncToggle()
  }

  Component.onDestruction: {
    Quickshell.execDetached([
      "bash",
      "-c",
      TiledModel.buildCleanupShellCommand(),
      "ironsidexxvi-tiled-fullscreen-cleanup",
      root.pluginId,
      root.pluginDir,
      root.shellConfigPath,
      root.toggleTargetPath,
      root.lockFilePath
    ])
  }
}
