# Three-Stage Relay & Verification Contract

Schema and verification rules connecting **Relay 1 (`landmark-modeling`)**, **Phase 1.5 (blockout sync + clearance)**, **Relay 2 (`street-level-lookdev`)**, and **Relay 3 (optional visual `critic`)**.

## 0. Fidelity Tiers ("Model Only What Is Visible")

| Tier | Typical Role | Triangle Budget | Viewpoints | Default Weather Presets | Translucency Split |
| :---: | :--- | :---: | :---: | :--- | :--- |
| **P0** | Core hero buildings & plaza focal structures | `<= 200,000` | `8` | `clear_afternoon`, `dusk`, `rain_night` | Allowed for photo-verified glazed entries/colonnades |
| **P1** | Midground buildings visible over lower roofs | `<= 80,000` | `6` | `clear_afternoon`, `rain_night` | Only on visible primary elevations if needed |
| **P2** | Background skyline / backdrop massing | `<= 25,000` | `4` | `clear_afternoon`, `rain_night` | Forbidden; solid visible-face massing only |

## 1. Relay 1 Output (`landmark-modeling`, Offline)

| Field | Type | Requirement |
| --- | --- | --- |
| `asset_id` | `string` | Target asset ID (e.g. `lm_north_hall`) |
| `asset_category` | `string` | Object class (e.g. `academic_hero`, `commercial_tower`, `cultural_historic`, `plaza_structure`) |
| `manifest_path` | `string` | Relative path to `Art/Source/<kind>/<asset_id>/asset.json` |
| `clearance_pass` | `boolean` | Must be `true`; re-verified deterministically by the coordinator in Phase 1.5 |
| `clearance_summary` | `string` | Measured nearest walkway, roadway, and neighbor clearances |
| `facade_module` | `string` | Isolated generator script path (`Tools/blender/<slug>_facade.py`) |
| `fbx_path` | `string` | Exported FBX path matching `asset.json` |
| `openings_and_slots` | `string` | Cut cavities (if P0/P1) and material slot list |
| `placement` | `object` | Optional placement record (`replaces_buildings`, `anchor_xy`, `heading_deg`, `clearance_pads_local`) registered serially by the coordinator |
| `summary` | `string` | Silhouette, grid, and structural baseline summary |

## 2. Relay 2 Output (`street-level-lookdev`, Single Engine Writer)

On-disk receipts for every attempt live under `Game/Saved/Setup/landmark_reviews/<asset_id>/<run_id>/` (`import.json`, `review.json`, and `<preset>.jpg`).

| Field | Type | Requirement |
| --- | --- | --- |
| `asset_id` | `string` | Target asset ID |
| `identity_brief` | `string` | Per-building Visual Identity Brief derived from reference photos |
| `shared_textures` | `array<string>` | Reused shared PBR texture assets |
| `atlas_script` | `string` | Texture generation script if added/extended, else `"N/A"` |
| `material_script` | `string` | Idempotent lookdev replay script (`Tools/unreal/setup_<slug>_lookdev.py`) |
| `clearance_pass` | `boolean` | Must be `true` |
| `walk_surface_pass` | `boolean` | Circulation probe sweep `100%` pass (`0` failed samples) |
| `dirty_packages` | `integer` | Must be `0` (`dirty_content + dirty_maps == 0`) |
| `in_pie` | `boolean` | Must be `false` |
| `fbx_sha256` | `string` | Must match on-disk FBX digest and `import.json` |
| `verts` | `integer` | Must match LOD0 vertex readback in `import.json` |
| `day_sheet` | `string` | Path to `clear_afternoon.jpg` matching SHA-256 in `review.json` |
| `dusk_sheet` | `string` | Required when tier presets include `dusk` |
| `night_sheet` | `string` | Path to `rain_night.jpg` (or active night preset) matching SHA-256 in `review.json` |
| `changes_summary` | `string` | Summary of materials, lights, and visual inspection findings |

## 3. Relay 3 Output (`critic`, Optional)

Evaluates all rendered contact sheets in a fresh context against `identity_brief`, tier visibility rules, and the 6 LookDev red lines:

| Field | Type | Meaning |
| --- | --- | --- |
| `approved` | `boolean` | `true` only with zero hard red-line violations |
| `failed_red_lines` | `array<string>` | Triggered red-line IDs/names (`[]` when approved) |
| `issues` | `array<string>` | Specific defects referenced by sheet and panel index |
| `must_fix_actions` | `array<string>` | Targeted rework steps handed back to Relay 2 |
