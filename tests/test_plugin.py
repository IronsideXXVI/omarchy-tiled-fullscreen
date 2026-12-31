import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "manifest.json"
LUA_SOURCE = ROOT / "hypr" / "tiled-fullscreen.lua"
SYNC_SCRIPT = ROOT / "bin" / "sync-hypr-toggle"
MODEL_JS = ROOT / "Model.js"


def load_model_js_via_node(expr: str):
    source = MODEL_JS.read_text(encoding="utf-8")
    # Strip QML `.pragma library` directive for Node evaluation.
    cleaned = "\n".join(
        line for line in source.splitlines() if not line.strip().startswith(".pragma")
    )
    script = f"{cleaned}\nconsole.log(JSON.stringify(({expr})));\n"
    proc = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


class ManifestAndLayoutTests(unittest.TestCase):
    def test_omarchy_plugin_validate_passes(self):
        if shutil.which("omarchy-plugin-validate") is None:
            self.skipTest("omarchy-plugin-validate not installed")
        proc = subprocess.run(
            ["omarchy-plugin-validate", str(ROOT)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_manifest_fields(self):
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(manifest["schemaVersion"], 1)
        self.assertEqual(manifest["id"], "ironsidexxvi.tiled-fullscreen")
        self.assertEqual(manifest["kinds"], ["service"])
        self.assertEqual(manifest["entryPoints"]["service"], "Service.qml")
        self.assertTrue((ROOT / manifest["entryPoints"]["service"]).is_file())

    def test_no_symlinks_in_plugin_tree(self):
        for dirpath, dirnames, filenames in os.walk(ROOT):
            if ".git" in dirnames:
                dirnames.remove(".git")
            for name in dirnames + filenames:
                p = Path(dirpath) / name
                self.assertFalse(p.is_symlink(), f"Unexpected symlink: {p}")

    def test_sync_script_is_executable(self):
        mode = SYNC_SCRIPT.stat().st_mode
        self.assertTrue(bool(mode & stat.S_IXUSR), "bin/sync-hypr-toggle must be executable")


class ModelJsTests(unittest.TestCase):
    def setUp(self):
        if shutil.which("node") is None:
            self.skipTest("node not installed")

    def test_path_helpers(self):
        self.assertEqual(
            load_model_js_via_node("fileUrlToPath('file:///home/user/my%20plugin/Service.qml')"),
            "/home/user/my plugin/Service.qml",
        )
        self.assertEqual(
            load_model_js_via_node("toggleFilePath('', '/home/alice')"),
            "/home/alice/.local/state/omarchy/toggles/hypr/ironsidexxvi-tiled-fullscreen.lua",
        )
        self.assertEqual(
            load_model_js_via_node("toggleFilePath('/custom/state/', '/home/alice')"),
            "/custom/state/omarchy/toggles/hypr/ironsidexxvi-tiled-fullscreen.lua",
        )
        self.assertEqual(
            load_model_js_via_node("shellConfigPath('', '/home/alice')"),
            "/home/alice/.config/omarchy/shell.json",
        )
        self.assertEqual(
            load_model_js_via_node("lockFilePath('/run/user/1000/')"),
            "/run/user/1000/ironsidexxvi-tiled-fullscreen.lock",
        )

    def test_enablement_helper(self):
        self.assertTrue(
            load_model_js_via_node(
                "isPluginEnabledInShellConfig({plugins: [{id: 'ironsidexxvi.tiled-fullscreen'}]}, 'ironsidexxvi.tiled-fullscreen')"
            )
        )
        self.assertFalse(
            load_model_js_via_node(
                "isPluginEnabledInShellConfig({plugins: [{id: 'other.plugin'}]}, 'ironsidexxvi.tiled-fullscreen')"
            )
        )
        self.assertFalse(
            load_model_js_via_node(
                "isPluginEnabledInShellConfig({plugins: [{id: 'ironsidexxvi.tiled-fullscreen'}], disabledPlugins: ['ironsidexxvi.tiled-fullscreen']}, 'ironsidexxvi.tiled-fullscreen')"
            )
        )

    def test_parse_status_output(self):
        parsed = load_model_js_via_node(
            "parseStatusOutput('{\"active\":true,\"inSync\":true,\"targetPath\":\"/a\",\"sourcePath\":\"/b\"}')"
        )
        self.assertEqual(parsed, {"active": True, "inSync": True, "targetPath": "/a", "sourcePath": "/b"})
        bad = load_model_js_via_node("parseStatusOutput('not-json')")
        self.assertEqual(bad, {"active": False, "inSync": False, "targetPath": "", "sourcePath": ""})


class LuaBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.lua_bin = shutil.which("lua") or shutil.which("luajit") or shutil.which("lua5.4") or shutil.which("lua5.3")
        if self.lua_bin is None:
            self.skipTest("no lua interpreter installed")

    def run_lua_harness(self, scenario_code: str):
        harness = f"""
local window_rules = {{}}
local rebinds = {{}}
local gestures = {{}}
local events = {{}}
local active_window = nil
local dispatches = {{}}

o = {{
  bind_expressions = {{}},
  window = function(match, rules)
    table.insert(window_rules, {{ match = match, rules = rules }})
  end,
  rebind = function(keys, desc, fn)
    table.insert(rebinds, {{ keys = keys, desc = desc, fn = fn }})
  end,
}}

hl = {{
  on = function(name, cb)
    events[name] = cb
  end,
  get_active_window = function()
    return active_window
  end,
  gesture = function(spec)
    table.insert(gestures, spec)
  end,
  dsp = {{
    window = {{
      set_prop = function(args)
        return {{ kind = "set_prop", prop = args.prop, value = args.value, address = args.window.address }}
      end,
      fullscreen = function(args)
        return {{ kind = "fullscreen", mode = args.mode, address = args.window.address }}
      end,
    }},
  }},
  dispatch = function(cmd)
    table.insert(dispatches, cmd)
    if cmd.kind == "set_prop" and cmd.prop == "sync_fullscreen" then
      active_window._sync = (cmd.value == "true")
    elseif cmd.kind == "fullscreen" and cmd.mode == "fullscreen" then
      local next_internal = (active_window.fullscreen == 2) and 0 or 2
      active_window.fullscreen = next_internal
      if active_window._sync then
        active_window.fullscreen_client = next_internal
      end
    end
  end,
}}

local function reset_dispatches()
  dispatches = {{}}
end

local function load_module()
  dofile({json.dumps(str(LUA_SOURCE))})
end

{scenario_code}
"""
        proc = subprocess.run(
            [self.lua_bin, "-e", harness],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=f"Lua failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")

    def test_stock_and_tiled_fullscreen_transitions(self):
        self.run_lua_harness(
            """
load_module()

-- Verify window rule, keybind, bind_expressions, and gesture registration.
assert(#window_rules == 1, "expected 1 window rule")
assert(window_rules[1].match == ".*")
assert(window_rules[1].rules.sync_fullscreen == false)
assert(#rebinds == 1 and rebinds[1].keys == "SUPER + F" and rebinds[1].desc == "Full screen")
assert(o.bind_expressions[o.toggle_system_fullscreen] == "o.toggle_system_fullscreen()")
assert(#gestures == 2 and gestures[1].action == "unset" and gestures[2].action == o.toggle_system_fullscreen)

-- Idempotency guard: loading a second time in the same Lua VM is a no-op.
load_module()
assert(#window_rules == 1, "double load should be ignored")
assert(#rebinds == 1, "double load should not rebind again")

-- Case 1: Normal window (internal=0, client=0) -> Super+F -> Super+F exits both.
active_window = { address = "0x1", fullscreen = 0, fullscreen_client = 0, _sync = false }
o.toggle_system_fullscreen()
assert(active_window.fullscreen == 2 and active_window.fullscreen_client == 2)
assert(active_window._sync == false, "sync_fullscreen must be unset after enter")

o.toggle_system_fullscreen()
assert(active_window.fullscreen == 0 and active_window.fullscreen_client == 0)
assert(active_window._sync == false, "sync_fullscreen must be unset after exit")

-- Case 2: Video fullscreen inside tile (internal=0, client=2) -> Super+F -> Super+F preserves client=2!
active_window = { address = "0x2", fullscreen = 0, fullscreen_client = 2, _sync = false }
o.toggle_system_fullscreen()
assert(active_window.fullscreen == 2 and active_window.fullscreen_client == 2)
reset_dispatches()
o.toggle_system_fullscreen()
assert(active_window.fullscreen == 0, "should leave system fullscreen")
assert(active_window.fullscreen_client == 2, "video must stay fullscreen inside tile")
assert(#dispatches == 1 and dispatches[1].kind == "fullscreen", "should not set sync_fullscreen when keeping client fullscreen")

-- Case 3: Video was fullscreen in tile -> Super+F -> user exits video fullscreen inside app (client=0) -> Super+F exits cleanly.
active_window = { address = "0x3", fullscreen = 0, fullscreen_client = 2, _sync = false }
o.toggle_system_fullscreen()
assert(active_window.fullscreen == 2 and active_window.fullscreen_client == 2)
active_window.fullscreen_client = 0
o.toggle_system_fullscreen()
assert(active_window.fullscreen == 0 and active_window.fullscreen_client == 0)

-- Case 4: window.close clears remembered state for that address.
active_window = { address = "0x4", fullscreen = 0, fullscreen_client = 2, _sync = false }
o.toggle_system_fullscreen()
events["window.close"]({ address = "0x4" })
o.toggle_system_fullscreen()
assert(active_window.fullscreen == 0 and active_window.fullscreen_client == 0, "closed address should not retain stale keep_client state")
"""
        )

    def test_custom_keybind_and_gesture_opt_outs(self):
        self.run_lua_harness(
            """
_G.omarchy_tiled_fullscreen_keybind = "SUPER + SHIFT + F"
_G.omarchy_tiled_fullscreen_gesture = false
load_module()
assert(#rebinds == 1 and rebinds[1].keys == "SUPER + SHIFT + F")
assert(#gestures == 0, "gesture should be skipped when opted out")
"""
        )
        self.run_lua_harness(
            """
_G.omarchy_tiled_fullscreen_keybind = false
_G.omarchy_default_gestures = false
load_module()
assert(#rebinds == 0, "keybind should be skipped when false")
assert(#gestures == 0, "gesture should be skipped when default gestures are false")
"""
        )


class SyncAndCleanupLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="omarchy-tiled-fs-test-"))
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)

        self.home = self.tmpdir / "home"
        self.state_home = self.tmpdir / "state"
        self.config_home = self.tmpdir / "config"
        self.runtime_dir = self.tmpdir / "runtime"
        self.fake_bin = self.tmpdir / "fake-bin"
        self.reload_log = self.tmpdir / "reloads.log"
        self.guard_paused_file = self.tmpdir / "guard-paused"

        for d in (self.home, self.state_home, self.config_home, self.runtime_dir, self.fake_bin):
            d.mkdir(parents=True, exist_ok=True)

        # Fake omarchy-restart-hyprctl that logs invocations instead of touching live Hyprland.
        restart_stub = self.fake_bin / "omarchy-restart-hyprctl"
        restart_stub.write_text(
            f"#!/bin/bash\necho \"reload skip=${{OMARCHY_RELOAD_SKIP_REPLACED:-0}}\" >> {json.dumps(str(self.reload_log))}\n",
            encoding="utf-8",
        )
        restart_stub.chmod(0o755)

        guard_stub = self.fake_bin / "omarchy-hyprland-reload-guard"
        guard_stub.write_text(
            f"#!/bin/bash\nif [[ \"$1\" == \"paused\" && -f {json.dumps(str(self.guard_paused_file))} ]]; then exit 0; fi\nexit 1\n",
            encoding="utf-8",
        )
        guard_stub.chmod(0o755)

        self.env = os.environ.copy()
        self.env.update(
            {
                "HOME": str(self.home),
                "XDG_STATE_HOME": str(self.state_home),
                "XDG_CONFIG_HOME": str(self.config_home),
                "XDG_RUNTIME_DIR": str(self.runtime_dir),
                "PATH": f"{self.fake_bin}:{self.env.get('PATH', '')}",
            }
        )
        self.env.pop("OMARCHY_TILED_FULLSCREEN_NO_RELOAD", None)

        self.target = self.state_home / "omarchy" / "toggles" / "hypr" / "ironsidexxvi-tiled-fullscreen.lua"
        self.shell_config = self.config_home / "omarchy" / "shell.json"
        self.shell_config.parent.mkdir(parents=True, exist_ok=True)
        self.lock_file = self.runtime_dir / "ironsidexxvi-tiled-fullscreen.lock"

    def reload_count(self) -> int:
        if not self.reload_log.exists():
            return 0
        return len([line for line in self.reload_log.read_text(encoding="utf-8").splitlines() if line.strip()])

    def run_sync(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", str(SYNC_SCRIPT), *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )

    def test_sync_idempotency_updates_symlinks_and_remove(self):
        # Initial status: absent
        st0 = json.loads(self.run_sync("status", str(LUA_SOURCE)).stdout)
        self.assertFalse(st0["active"])
        self.assertFalse(st0["inSync"])

        # First sync installs regular file and triggers exactly 1 reload.
        r1 = self.run_sync("sync", str(LUA_SOURCE))
        self.assertEqual(r1.stdout.strip(), "installed")
        self.assertTrue(self.target.is_file())
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_bytes(), LUA_SOURCE.read_bytes())
        self.assertEqual(self.reload_count(), 1)

        # Second sync is unchanged and triggers 0 additional reloads.
        r2 = self.run_sync("sync", str(LUA_SOURCE))
        self.assertEqual(r2.stdout.strip(), "unchanged")
        self.assertEqual(self.reload_count(), 1)

        st1 = json.loads(self.run_sync("status", str(LUA_SOURCE)).stdout)
        self.assertTrue(st1["active"])
        self.assertTrue(st1["inSync"])

        # Replacing target with a symlink must be repaired into a regular file.
        self.target.unlink()
        self.target.symlink_to(LUA_SOURCE)
        st_sym = json.loads(self.run_sync("status", str(LUA_SOURCE)).stdout)
        self.assertFalse(st_sym["active"])
        r3 = self.run_sync("sync", str(LUA_SOURCE))
        self.assertEqual(r3.stdout.strip(), "updated")
        self.assertTrue(self.target.is_file())
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.reload_count(), 2)

        # Reload guard paused skips reload while still updating content.
        self.target.write_text("-- stale\n", encoding="utf-8")
        self.guard_paused_file.write_text("1", encoding="utf-8")
        r4 = self.run_sync("sync", str(LUA_SOURCE))
        self.assertEqual(r4.stdout.strip(), "updated")
        self.assertEqual(self.target.read_bytes(), LUA_SOURCE.read_bytes())
        self.assertEqual(self.reload_count(), 2)
        self.guard_paused_file.unlink()

        # Remove deletes toggle and reloads once; second remove is a no-op.
        r5 = self.run_sync("remove")
        self.assertEqual(r5.stdout.strip(), "removed")
        self.assertFalse(self.target.exists())
        self.assertEqual(self.reload_count(), 3)

        r6 = self.run_sync("remove")
        self.assertEqual(r6.stdout.strip(), "absent")
        self.assertEqual(self.reload_count(), 3)

    def run_cleanup_script(self, plugin_dir: Path):
        if shutil.which("node") is None:
            self.skipTest("node not installed")
        script = load_model_js_via_node("buildCleanupShellCommand()")
        return subprocess.run(
            [
                "bash",
                "-c",
                script,
                "ironsidexxvi-tiled-fullscreen-cleanup",
                "ironsidexxvi.tiled-fullscreen",
                str(plugin_dir),
                str(self.shell_config),
                str(self.target),
                str(self.lock_file),
            ],
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )

    def test_cleanup_preserves_toggle_during_shell_reload_or_restart(self):
        plugin_dir = self.tmpdir / "installed-plugin"
        plugin_dir.mkdir()
        (plugin_dir / "manifest.json").write_text('{"id":"ironsidexxvi.tiled-fullscreen"}\n', encoding="utf-8")
        self.shell_config.write_text(
            json.dumps({"version": 1, "plugins": [{"id": "ironsidexxvi.tiled-fullscreen"}]}),
            encoding="utf-8",
        )
        self.run_sync("sync", str(LUA_SOURCE))
        self.assertEqual(self.reload_count(), 1)

        self.run_cleanup_script(plugin_dir)
        self.assertTrue(self.target.exists(), "Toggle must survive reload/restart while plugin stays enabled")
        self.assertEqual(self.reload_count(), 1)

    def test_cleanup_removes_toggle_after_async_shell_json_disable(self):
        plugin_dir = self.tmpdir / "installed-plugin"
        plugin_dir.mkdir()
        (plugin_dir / "manifest.json").write_text('{"id":"ironsidexxvi.tiled-fullscreen"}\n', encoding="utf-8")
        self.shell_config.write_text(
            json.dumps({"version": 1, "plugins": [{"id": "ironsidexxvi.tiled-fullscreen"}]}),
            encoding="utf-8",
        )
        self.run_sync("sync", str(LUA_SOURCE))
        self.assertEqual(self.reload_count(), 1)

        # Simulate Quickshell's async FileView.setText() flushing shell.json 120ms later.
        def delayed_disable():
            time.sleep(0.12)
            self.shell_config.write_text(json.dumps({"version": 1, "plugins": []}), encoding="utf-8")

        t = threading.Thread(target=delayed_disable)
        t.start()
        self.run_cleanup_script(plugin_dir)
        t.join()

        self.assertFalse(self.target.exists(), "Toggle must be removed once shell.json disables the plugin")
        self.assertEqual(self.reload_count(), 2)

    def test_cleanup_removes_toggle_when_plugin_directory_deleted(self):
        missing_plugin_dir = self.tmpdir / "removed-plugin"
        self.shell_config.write_text(
            json.dumps({"version": 1, "plugins": [{"id": "ironsidexxvi.tiled-fullscreen"}]}),
            encoding="utf-8",
        )
        self.run_sync("sync", str(LUA_SOURCE))
        self.assertEqual(self.reload_count(), 1)

        self.run_cleanup_script(missing_plugin_dir)
        self.assertFalse(self.target.exists(), "Toggle must be removed if plugin directory no longer exists")
        self.assertEqual(self.reload_count(), 2)

    def test_cleanup_ignores_corrupted_shell_json(self):
        plugin_dir = self.tmpdir / "installed-plugin"
        plugin_dir.mkdir()
        (plugin_dir / "manifest.json").write_text('{"id":"ironsidexxvi.tiled-fullscreen"}\n', encoding="utf-8")
        self.shell_config.write_text("{corrupt json", encoding="utf-8")
        self.run_sync("sync", str(LUA_SOURCE))
        self.assertEqual(self.reload_count(), 1)

        self.run_cleanup_script(plugin_dir)
        self.assertTrue(self.target.exists(), "Corrupted shell.json must not erroneously delete the toggle")
        self.assertEqual(self.reload_count(), 1)


if __name__ == "__main__":
    unittest.main()
