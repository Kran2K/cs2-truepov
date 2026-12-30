from __future__ import annotations

import ast
import builtins
import subprocess
import sys
import unittest
from pathlib import Path

from truepov import config, http_server, i18n, launcher_core, models, netcon

ROOT_DIR = Path(__file__).resolve().parent.parent
_BUILTIN_NAMES = set(dir(builtins)) | {
    "__name__",
    "__file__",
    "__doc__",
    "__package__",
    "__spec__",
    "__annotations__",
}


def _find_undefined_names(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    mod_bindings = set(_BUILTIN_NAMES)

    def collect_stmt_bindings(stmts, target_set):
        for node in stmts:
            if isinstance(node, ast.Import):
                for a in node.names:
                    target_set.add(a.asname or a.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    target_set.add(a.asname or a.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                target_set.add(node.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    for sub in ast.walk(t):
                        if isinstance(sub, ast.Name):
                            target_set.add(sub.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target_set.add(node.target.id)
            elif isinstance(node, ast.If):
                collect_stmt_bindings(node.body, target_set)
                collect_stmt_bindings(node.orelse, target_set)

    collect_stmt_bindings(tree.body, mod_bindings)
    undefined: set[tuple[int, str]] = set()

    def visit_scope(node, parent_bindings):
        local_bindings = set(parent_bindings)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            for arg in (
                list(node.args.posonlyargs)
                + list(node.args.args)
                + list(node.args.kwonlyargs)
                + ([node.args.vararg] if node.args.vararg else [])
                + ([node.args.kwarg] if node.args.kwarg else [])
            ):
                local_bindings.add(arg.arg)
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for gen in node.generators:
                for sub in ast.walk(gen.target):
                    if isinstance(sub, ast.Name):
                        local_bindings.add(sub.id)

        def collect_locals(n):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not node:
                local_bindings.add(n.name)
                return
            if isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) and n is not node:
                return
            if isinstance(n, ast.Import):
                for a in n.names:
                    local_bindings.add(a.asname or a.name.split(".")[0])
            elif isinstance(n, ast.ImportFrom):
                for a in n.names:
                    local_bindings.add(a.asname or a.name)
            elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
                local_bindings.add(n.id)
            elif isinstance(n, ast.ExceptHandler) and n.name:
                local_bindings.add(n.name)
            elif isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name:
                local_bindings.add(n.name)
            elif isinstance(n, ast.MatchMapping) and n.rest:
                local_bindings.add(n.rest)
            for child in ast.iter_child_nodes(n):
                collect_locals(child)

        if node is not tree:
            collect_locals(node)

        def check_loads(n):
            if (
                isinstance(
                    n,
                    (
                        ast.FunctionDef,
                        ast.AsyncFunctionDef,
                        ast.ClassDef,
                        ast.Lambda,
                        ast.ListComp,
                        ast.SetComp,
                        ast.DictComp,
                        ast.GeneratorExp,
                    ),
                )
                and n is not node
            ):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for dec in n.decorator_list:
                        check_loads(dec)
                    for d in list(n.args.defaults) + [x for x in n.args.kw_defaults if x is not None]:
                        check_loads(d)
                elif isinstance(n, ast.ClassDef):
                    for dec in n.decorator_list:
                        check_loads(dec)
                    for b in n.bases:
                        check_loads(b)
                visit_scope(n, local_bindings)
                return
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                if n.id not in local_bindings:
                    undefined.add((n.lineno, n.id))
            for child in ast.iter_child_nodes(n):
                if isinstance(n, ast.AnnAssign) and child is n.annotation:
                    continue
                if isinstance(n, ast.arg) and child is n.annotation:
                    continue
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and child is n.returns:
                    continue
                check_loads(child)

        check_loads(node)

    visit_scope(tree, mod_bindings)
    return sorted(undefined)


class HeadlessCoreIsolationTests(unittest.TestCase):
    def test_core_modules_import_without_pyside6_or_win32(self):
        probe = """
import sys

class _BlockGuiAndWin32:
    def find_spec(self, fullname, path, target=None):
        blocked = ("PySide6", "winreg", "ctypes.wintypes", "pyarrow", "lz4", "vpk", "demoparser2")
        if any(fullname == b or fullname.startswith(b + ".") for b in blocked):
            raise ImportError(f"Blocked non-core import: {fullname}")
        return None

sys.meta_path.insert(0, _BlockGuiAndWin32())

import truepov.config
import truepov.i18n
import truepov.models
import truepov.netcon
import truepov.http_server
import truepov.launcher_core
import truepov.lock_engine
import truepov.sync_engine
import truepov.hud_data
import tools.web_overlay_server
import tools.truepov_client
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

    def test_overlay_config_auto_migration_and_rename_hints(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "overlay_config.json"
            legacy_data = {
                "flash_enabled": False,
                "flash_scale": 1.25,
                "next_round_enabled": False,
                "next_round_rel_x": 0.42,
                "nade_chat_enabled": False,
                "utility_chat_enabled": True,  # canonical key takes precedence
                "nade_chat_scale": 1.4,
            }
            cfg_path.write_text(json.dumps(legacy_data), encoding="utf-8")

            loaded = config.load_overlay_cfg_file(cfg_path)
            self.assertFalse(loaded["utility_hit_enabled"])
            self.assertEqual(loaded["utility_hit_scale"], 1.25)
            self.assertFalse(loaded["skip_banner_enabled"])
            self.assertEqual(loaded["skip_banner_rel_x"], 0.42)
            self.assertTrue(loaded["utility_chat_enabled"])
            self.assertEqual(loaded["utility_chat_scale"], 1.4)

            persisted = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertNotIn("flash_enabled", persisted)
            self.assertNotIn("next_round_enabled", persisted)
            self.assertNotIn("nade_chat_enabled", persisted)
            self.assertEqual(persisted["utility_hit_scale"], 1.25)
            self.assertTrue(persisted["utility_chat_enabled"])

        clean, errs = config.validate_overlay_cfg_updates(
            {"flash_enabled": False, "next_round_scale": 1.1, "nade_chat_rel_x": 0.1}
        )
        self.assertEqual(clean, {})
        self.assertEqual(len(errs), 3)
        self.assertIn("Setting 'flash_enabled' was renamed to 'utility_hit_enabled'.", errs)
        self.assertIn("Setting 'next_round_scale' was renamed to 'skip_banner_scale'.", errs)
        self.assertIn("Setting 'nade_chat_rel_x' was renamed to 'utility_chat_rel_x'.", errs)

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
        from truepov import overlay

        self.assertIs(shim.TruePovOverlay, overlay.TruePovOverlay)
        self.assertIs(shim.main, overlay.main)

    def test_i18n_catalogs_and_localization_helpers(self):
        import string
        from tools import web_overlay_server as wos

        self.assertEqual(i18n.DEFAULT_LANGUAGE, "en")
        self.assertEqual(len(i18n.SUPPORTED_LANGUAGES), 13)

        def _placeholders(text: str) -> set[str]:
            return {
                field_name
                for _, field_name, _, _ in string.Formatter().parse(text)
                if field_name is not None
            }

        en_catalog = i18n.load_catalog("en")
        self.assertTrue(len(en_catalog) > 200)
        en_keys = set(en_catalog.keys())

        import re

        used_keys: set[str] = set()
        t_call_re = re.compile(r"""\bt\(\s*["']([a-zA-Z0-9_.]+)["']""")
        py_sources = (
            [ROOT_DIR / "truepov_launcher.py", ROOT_DIR / "truepov_overlay.py"]
            + sorted((ROOT_DIR / "truepov").rglob("*.py"))
            + sorted((ROOT_DIR / "tools").glob("*.py"))
        )
        for src in py_sources:
            used_keys.update(t_call_re.findall(src.read_text(encoding="utf-8")))
        self.assertEqual(sorted(used_keys - en_keys), [], msg="Missing i18n keys referenced via t(...)")

        lit_keys: set[str] = set()
        dyn_prefixes: set[str] = set()
        for src in py_sources:
            tree = ast.parse(src.read_text(encoding="utf-8"), filename=str(src))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if node.value in en_keys:
                        lit_keys.add(node.value)
                elif (
                    isinstance(node, ast.JoinedStr)
                    and node.values
                    and isinstance(node.values[0], ast.Constant)
                    and isinstance(node.values[0].value, str)
                    and "." in node.values[0].value
                ):
                    dyn_prefixes.add(node.values[0].value)
        orphaned_keys = sorted(
            k for k in en_keys if k not in lit_keys and not any(k.startswith(p) for p in dyn_prefixes)
        )
        self.assertEqual(orphaned_keys, [], msg="Orphaned i18n keys in locales/en.json")

        for code, _native_name in i18n.SUPPORTED_LANGUAGES:
            self.assertTrue(i18n.is_supported_language(code))
            cat = i18n.load_catalog(code)
            self.assertEqual(set(cat.keys()), en_keys, msg=f"Key mismatch in locale '{code}'")
            for k, val in cat.items():
                self.assertIsInstance(val, str, msg=f"{code}.{k} must be str")
                self.assertTrue(val.strip(), msg=f"{code}.{k} must be non-empty")
                self.assertEqual(
                    _placeholders(val),
                    _placeholders(en_catalog[k]),
                    msg=f"Placeholder mismatch in {code}.{k}",
                )

            self.assertTrue(i18n.ui_font_families(code))
            self.assertTrue(i18n.hud_font_families(code))

            html_doc = wos.render_web_overlay_setup_html(code).decode("utf-8")
            self.assertIn(f'<html lang="{code}">', html_doc)
            self.assertNotIn("__PAGE_TITLE__", html_doc)
            self.assertNotIn("__LAYER_DEFS__", html_doc)

        # Alias normalization and unknown fallback
        self.assertEqual(i18n.normalize_language("ko_KR"), "ko")
        self.assertEqual(i18n.normalize_language("zh-Hans"), "zh-CN")
        self.assertEqual(i18n.normalize_language("zh_TW"), "zh-TW")
        self.assertEqual(i18n.normalize_language("pt-br"), "pt-BR")
        self.assertEqual(i18n.normalize_language("ua"), "uk")
        self.assertEqual(i18n.normalize_language("jp"), "ja")
        self.assertEqual(i18n.normalize_language("xx-invalid"), "en")

        # Formatting & unknown key fallback
        self.assertEqual(i18n.t("launcher.update_available", lang="en", tag="v2.0"), "Update available: v2.0")
        self.assertEqual(i18n.t("nonexistent.key", lang="ko"), "nonexistent.key")

        # Settings API payload validation for language
        for code in i18n.LANGUAGE_CODES:
            l_upd, o_upd, err = launcher_core.validate_settings_payload({"launcher": {"language": code}})
            self.assertIsNone(err)
            self.assertEqual(l_upd, {"language": code})
            self.assertEqual(o_upd, {})

        l_upd, o_upd, err = launcher_core.validate_settings_payload({"language": "ko"})
        self.assertIsNone(err)
        self.assertEqual(l_upd, {"language": "ko"})
        self.assertEqual(o_upd, {})

        _, _, bad_err = launcher_core.validate_settings_payload({"launcher": {"language": "klingon"}})
        self.assertIsNotNone(bad_err)
        self.assertEqual(bad_err[0], 400)
        _, _, bad_type_err = launcher_core.validate_settings_payload({"launcher": {"language": 123}})
        self.assertIsNotNone(bad_type_err)
        self.assertEqual(bad_type_err[0], 400)

    def test_no_undefined_names_across_repository(self):
        py_files = (
            sorted((ROOT_DIR / "truepov").rglob("*.py"))
            + sorted((ROOT_DIR / "tools").glob("*.py"))
            + [ROOT_DIR / "truepov_overlay.py", ROOT_DIR / "truepov_launcher.py"]
        )
        failures = {}
        for f in py_files:
            undef = _find_undefined_names(f)
            if undef:
                failures[f.relative_to(ROOT_DIR).as_posix()] = undef
        self.assertEqual(failures, {})


if __name__ == "__main__":
    unittest.main()
