from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

from truepov import config, http_server, models, netcon

ROOT_DIR = Path(__file__).resolve().parent.parent


class HeadlessCoreIsolationTests(unittest.TestCase):
    def test_core_modules_import_without_pyside6_or_win32(self):
        probe = """
import sys

class _BlockGuiAndWin32:
    def find_spec(self, fullname, path, target=None):
        if fullname == "PySide6" or fullname.startswith("PySide6."):
            raise ImportError(f"Blocked Qt import: {fullname}")
        if fullname in ("winreg", "ctypes.wintypes"):
            raise ImportError(f"Blocked Win32 import: {fullname}")
        return None

sys.meta_path.insert(0, _BlockGuiAndWin32())

import truepov.config
import truepov.models
import truepov.netcon
import truepov.http_server
import tools.web_overlay_server
import tools.generate_openapi

assert "PySide6" not in sys.modules
spec = tools.generate_openapi.build_openapi_spec()
assert spec["openapi"] == "3.0.3"
"""
        proc = subprocess.run(
            [sys.executable, "-c", probe],
            cwd=str(ROOT_DIR),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

    def test_config_and_netcon_core_helpers(self):
        self.assertEqual(netcon.sanitize_spec_name('abc"; quit\\'), "abc quit")
        cmds = netcon.build_spec_commands(
            "76561198000000001",
            "Alice",
            {"76561198000000001": 2},
            {},
            attempt=1,
            lock_accid=42,
        )
        self.assertEqual(
            cmds,
            [
                "spec_autodirector 0",
                "spec_lock_to_accountid 42",
                "spec_player 2",
                "spec_mode 2",
            ],
        )

        cfg = config.normalize_overlay_cfg({"hud_color": 999, "radar_scale": 9.9, "key_enemies": "A"})
        self.assertEqual(cfg["hud_color"], 1)
        self.assertEqual(cfg["radar_scale"], 1.0)
        self.assertEqual(cfg["key_enemies"], config.DEFAULT_OVERLAY_CFG["key_enemies"])

    def test_models_math_and_broadcaster(self):
        self.assertAlmostEqual(models.lerp(10.0, 20.0, 0.25), 12.5)
        self.assertAlmostEqual(models.lerp_angle(350.0, 10.0, 0.5) % 360.0, 0.0, places=5)

        bus = http_server.EventBroadcaster(maxlen=4)
        seq = bus.publish("tick", {"v": 1})
        self.assertEqual(seq, 1)
        events, closed = bus.wait_next(0, timeout=0.1)
        self.assertFalse(closed)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][1], "tick")
        bus.close()

    def test_root_shim_exports_same_core_objects(self):
        if sys.platform != "win32":
            return
        import truepov_overlay as shim
        from truepov import overlay, win32

        self.assertIs(shim.TruePovOverlay, overlay.TruePovOverlay)
        self.assertIs(shim.SyncState, models.SyncState)
        self.assertIs(shim.NetconWorker, netcon.NetconWorker)
        self.assertIs(shim.GSIHandler, http_server.GSIHandler)
        self.assertIs(shim.EventBroadcaster, http_server.EventBroadcaster)
        self.assertIs(shim.user32, win32.user32)
        self.assertIs(shim.lerp, models.lerp)
        self.assertIs(shim.lerp_angle, models.lerp_angle)


if __name__ == "__main__":
    unittest.main()
