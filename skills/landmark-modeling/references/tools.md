# Offline Verification Tools

Standalone Python utilities in `scripts/` (Python 3.10+) for checking facade geometry, openings, camera projection alignment, and material color matching offline.

## Included Scripts

### `scripts/build_facades.py`
Builds measured planar facade sections with cut openings as meter-scale, Z-up Wavefront OBJ files from a JSON frontage specification.

```bash
python scripts/build_facades.py frontage.json --out-dir build
```

### `scripts/check_sections.py`
Checks clear opening boxes and ordered sightlines against exported triangulated, meter-scale Z-up OBJ meshes. Fails when framing or backing walls obstruct a registered doorway or sightline.

```bash
python scripts/check_sections.py probes.json build/frontage.obj
```

### `scripts/check_projection.py`
Measures 3D-to-2D reprojection residuals (in pixels) for control points and held-out check points against a registered pinhole camera without silently refitting camera pose.

```bash
python scripts/check_projection.py view.json
```

### `scripts/sample_materials.py`
Compares named RGB median patches between a reference photograph and aligned renders (requires `Pillow`). Useful for calibrating brick, stone, and stucco base colors against daylight photos.

```bash
python scripts/sample_materials.py patches.json photo.jpg render.png
```

## Headless Blender Build Pattern

Each building lives in an isolated module (`<slug>_facade.py`) invoked through a single project dispatcher from `asset.json`:

```bash
blender --background --python make_building.py -- --manifest Art/Source/landmarks/<asset_id>/asset.json
blender --background --python export_asset.py -- --manifest Art/Source/landmarks/<asset_id>/asset.json
```

Pair export with a deterministic 2D ground-slice clearance check (e.g. `shapely`) against local roads, walkways, and adjacent building polygons before handing off to `street-level-lookdev`.
