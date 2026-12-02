"""Offline regression tests for landmark_evidence and batch_landmarks queue/receipt contracts."""

import ast
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import uuid

import landmark_evidence as evidence

WORKFLOW_DIR = Path(__file__).resolve().parent


def load_batch_defs(workspace: Path, district: str = "plaza", extra_args: dict | None = None) -> dict:
    """Load helper functions from batch_landmarks.py without running the async relay loop."""
    source = WORKFLOW_DIR / "batch_landmarks.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    defs_body = [node for node in tree.body if not (isinstance(node, ast.If) and isinstance(node.test, ast.Compare))]
    module = ast.Module(body=defs_body, type_ignores=[])
    ns = {
        "__file__": str(source),
        "WORKSPACES": [str(workspace)],
        "args": {"district": district, **(extra_args or {})},
    }
    exec(compile(module, str(source), "exec"), ns)
    return ns


def write_valid_review(root: Path, asset_id: str, district: str, presets=("clear_afternoon", "rain_night"), views=6):
    """Build a minimal passing fixture with matching FBX, replay script, import, and capture receipts."""
    run_id = uuid.uuid4().hex
    slug = asset_id.removeprefix("lm_").removeprefix("str_")
    fbx = root / f"Art/Exports/landmarks/{asset_id}/{asset_id}.fbx"
    fbx.parent.mkdir(parents=True, exist_ok=True)
    fbx.write_bytes(b"FBX_TEST_BYTES_" * 1000)

    script = root / f"Tools/unreal/setup_{slug}_lookdev.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("RESULT = {'ok': True}\n", encoding="utf-8")

    manifest = {
        "asset_id": asset_id,
        "export": {"file": f"Art/Exports/landmarks/{asset_id}/{asset_id}.fbx"},
        "ue": {
            "content_path": f"/Game/World/Assets/landmarks/{asset_id}",
            "asset_name": f"SM_{slug}",
            "split_translucency": ["ClearGlass"],
        },
    }

    folder = evidence.review_dir(root, asset_id, run_id)
    folder.mkdir(parents=True, exist_ok=True)
    import_data = {
        "asset_id": asset_id,
        "run_id": run_id,
        "asset": f"/Game/World/Assets/landmarks/{asset_id}/SM_{slug}.SM_{slug}",
        "source": manifest["export"]["file"],
        "fbx_sha256": evidence.digest(fbx),
        "verts": 12400,
        "render_sections": 6,
    }
    evidence.save_json(folder / "import.json", import_data)

    sheets = {}
    result = {
        "asset_id": asset_id,
        "material_script": f"Tools/unreal/setup_{slug}_lookdev.py",
        "clearance_pass": True,
        "walk_surface_pass": True,
        "dirty_packages": 0,
        "in_pie": False,
        "fbx_sha256": import_data["fbx_sha256"],
        "verts": import_data["verts"],
    }
    for preset in presets:
        jpg = folder / f"{preset}.jpg"
        jpg.write_bytes(f"JPEG_{preset}_{run_id}".encode("utf-8"))
        field = evidence.PRESET_RESULT_FIELDS[preset]
        result[field] = str(jpg.relative_to(root)).replace("\\", "/")
        sheets[preset] = {
            "preset": preset,
            "sha256": evidence.digest(jpg),
            "views": [
                {
                    "id": f"cam_{i}",
                    "transform": {"x": i * 10.0, "y": 0.0, "z": 1.6, "yaw": i * 15.0},
                    "sha256": hashlib.sha256(f"{preset}:{i}".encode("utf-8")).hexdigest(),
                }
                for i in range(views)
            ],
        }

    capture_data = {
        "asset_id": asset_id,
        "run_id": run_id,
        "district": district,
        "presets": list(presets),
        "expected_views": views,
        "import_digest": evidence.digest(folder / "import.json"),
        "script_digest": evidence.digest(script),
        "walk_surface": {"district": district, "status": "passed", "failed": 0, "samples": 48},
        "collision": {"district": district, "asset_id": asset_id, "status": "passed", "offline_clearance_status": "pass"},
        "render_parts": {"depth_pixels": {"nanite_on": 96, "nanite_off": 0}},
        "in_pie": False,
        "dirty_packages": [],
        "restored_preset": "clear_afternoon",
        "sheets": sheets,
    }
    evidence.save_json(folder / "review.json", capture_data)
    return manifest, run_id, result, folder


class LandmarkEvidenceTests(unittest.TestCase):
    def test_valid_p0_receipt_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            presets = ("clear_afternoon", "dusk", "rain_night")
            manifest, run_id, result, _ = write_valid_review(root, "lm_north_hall", "plaza", presets=presets, views=8)
            evidence.validate(root, manifest, "plaza", run_id, result, expected_views=8, presets=presets)

    def test_rejects_modified_fbx_after_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, run_id, result, _ = write_valid_review(root, "lm_north_hall", "plaza")
            (root / manifest["export"]["file"]).write_bytes(b"TAMPERED_FBX")
            with self.assertRaisesRegex(ValueError, "FBX hash changed"):
                evidence.validate(root, manifest, "plaza", run_id, result, expected_views=6)

    def test_rejects_nanite_fallback_when_split_translucency_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, run_id, result, folder = write_valid_review(root, "lm_north_hall", "plaza")
            review = evidence.read_json(folder / "review.json")
            review["render_parts"]["depth_pixels"] = {"nanite_on": 0, "nanite_off": 42}
            evidence.save_json(folder / "review.json", review)
            with self.assertRaisesRegex(ValueError, "Nanite fallback"):
                evidence.validate(root, manifest, "plaza", run_id, result, expected_views=6)

    def test_rejects_mismatched_cameras_between_presets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, run_id, result, folder = write_valid_review(root, "lm_north_hall", "plaza")
            review = evidence.read_json(folder / "review.json")
            review["sheets"]["rain_night"]["views"][0]["transform"]["yaw"] = 99.0
            evidence.save_json(folder / "review.json", review)
            with self.assertRaisesRegex(ValueError, "viewpoints differ"):
                evidence.validate(root, manifest, "plaza", run_id, result, expected_views=6)

    def test_queue_selection_tiers_and_atomic_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            queue = root / "Docs/buildings/plaza-landmark-queue.md"
            queue.parent.mkdir(parents=True, exist_ok=True)
            queue.write_text(
                "| # | Priority | Status | Asset ID | Name | Clearance | Notes | Modules | Sheets |\n"
                "| - | - | - | - | - | - | - | - | - |\n"
                "| 1 | P0 | `done` | `lm_west_hall` | West Hall | pass | done | mod | sheets |\n"
                "| 2 | P1 | `todo` | `lm_east_hall` | East Hall | pending | - | - | - |\n",
                encoding="utf-8",
            )
            ns = load_batch_defs(root, district="plaza")
            picked = ns["parse_queue_todos"](queue, 2, [], resolve_manifests=True)
            self.assertEqual([p["asset_id"] for p in picked], ["lm_east_hall"])
            self.assertEqual(picked[0]["tier"]["expected_views"], 6)

            with self.assertRaisesRegex(ValueError, "already-approved"):
                ns["parse_queue_todos"](queue, 1, ["lm_west_hall"], resolve_manifests=False)

            evidence.update_row(queue, picked[0], "todo", "in_progress")
            evidence.update_row(queue, picked[0], "in_progress", "needs_review", {6: "pass (0.2m)"})
            rows = ns["parse_queue_rows"](queue)
            self.assertEqual(rows[1]["status"], "needs_review")
            self.assertEqual(rows[1]["clearance_status"], "pass (0.2m)")

    def test_register_landmark_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            changed_1, path = evidence.register_landmark(
                root, "plaza", "lm_east_hall", "Art/Source/landmarks/lm_east_hall/asset.json",
                ["bld.east"], [[12.0, -4.0, 28.1, 1.0, 0.0]],
            )
            changed_2, _ = evidence.register_landmark(
                root, "plaza", "lm_east_hall", "Art/Source/landmarks/lm_east_hall/asset.json",
                ["bld.east"], [[12.0, -4.0, 28.1, 1.0, 0.0]],
            )
            self.assertTrue(changed_1)
            self.assertFalse(changed_2)
            self.assertIn("lm_east_hall", json.loads(path.read_text(encoding="utf-8"))["kinds"])


if __name__ == "__main__":
    unittest.main()
