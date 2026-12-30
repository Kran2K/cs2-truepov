from __future__ import annotations

import unittest
from pathlib import Path

from tools import generate_openapi

ROOT = Path(__file__).resolve().parent.parent


class OpenApiTests(unittest.TestCase):
    def test_emit_yaml_empty_collections_not_quoted(self):
        dumped = generate_openapi.dump_yaml(
            {
                "empty_list": [],
                "empty_dict": {},
                "security": [{"BearerAuth": []}, {"TokenHeaderAuth": []}],
                "nested": [[], {}],
            }
        )
        self.assertIn("empty_list: []\n", dumped)
        self.assertIn("empty_dict: {}\n", dumped)
        self.assertIn("  - BearerAuth: []\n", dumped)
        self.assertIn("  - TokenHeaderAuth: []\n", dumped)
        self.assertIn("  - []\n", dumped)
        self.assertIn("  - {}\n", dumped)
        self.assertNotIn('"[]"', dumped)
        self.assertNotIn('"{}"', dumped)

        special = generate_openapi.dump_yaml(
            {
                "nan": ".nan",
                "inf": ".inf",
                "ninf": "-.inf",
                "dots": "...",
                "indented": "  leading\nsecond",
            }
        )
        self.assertIn('nan: ".nan"\n', special)
        self.assertIn('inf: ".inf"\n', special)
        self.assertIn('ninf: "-.inf"\n', special)
        self.assertIn('dots: "..."\n', special)
        self.assertIn("indented: |-2\n    leading\n  second\n", special)

    def test_openapi_spec_structure_and_refs(self):
        spec = generate_openapi.build_openapi_spec()
        self.assertEqual(spec["openapi"], "3.0.3")
        sec = spec["security"]
        self.assertIsInstance(sec, list)
        self.assertTrue(sec)
        for item in sec:
            self.assertIsInstance(item, dict)
            for v in item.values():
                self.assertIsInstance(v, list)

        def check_refs(obj):
            if isinstance(obj, dict):
                ref = obj.get("$ref")
                if isinstance(ref, str) and ref.startswith("#/"):
                    cur = spec
                    for part in ref[2:].split("/"):
                        self.assertIn(part, cur, f"Broken $ref: {ref}")
                        cur = cur[part]
                for val in obj.values():
                    check_refs(val)
            elif isinstance(obj, list):
                for val in obj:
                    check_refs(val)

        check_refs(spec)

        apply_schema = spec["paths"]["/presets/{name}/apply"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(apply_schema, {"$ref": "#/components/schemas/PresetApplyResponse"})
        self.assertIn("name", spec["components"]["schemas"]["PresetApplyResponse"]["required"])

        ctl_props = spec["components"]["schemas"]["ControlRequest"]["properties"]
        for key in ("death_delay", "round_lead", "save_skip", "mode", "mute", "clear_mixer"):
            self.assertIn(key, ctl_props)

        for path_key, method in (
            ("/settings", "post"),
            ("/settings/reset", "post"),
            ("/presets", "post"),
            ("/control", "post"),
        ):
            self.assertIn("413", spec["paths"][path_key][method]["responses"])

    def test_generated_openapi_matches_committed_file(self):
        spec = generate_openapi.build_openapi_spec()
        generated = generate_openapi.dump_yaml(spec)
        on_disk = (ROOT / "openapi.yaml").read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual(on_disk, generated)


if __name__ == "__main__":
    unittest.main()
