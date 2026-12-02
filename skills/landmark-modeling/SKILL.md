---
name: landmark-modeling
description: Offline procedural modeling and review for real-world architectural landmarks and civic structures (buildings, arcades, bridges, fountains, plazas) from map data and reference photos. Produces clean, clearance-checked Blender geometry, shared facade grids, open glass cavities, and Nanite-ready FBX exports for downstream lookdev.
---

# Landmark Modeling

## Scope and Handoff Boundary

This skill covers **offline structural geometry and base material slots**: silhouette proportions across viewing distances, footprint and walkway clearance, facade grid alignment, clean openings with real depth cavities, right-handed outward normals, and reproducible FBX export.

Do not decorate interior shelves, place fake placeholder stairs behind clear glass, or tune engine night lighting here. Those belong to the downstream `street-level-lookdev` pass in a fresh context.

## Asset Categories

All assets must hold up across three viewing bands: ground level (`0–8 m`), street elevation (`8–60 m`), and skyline (`60–300 m`). Apply the matching clearance and cavity rules by category:

| Category | Examples | Clearance Gate | Opening / Cavity Rule |
| --- | --- | --- | --- |
| **A. Commercial / Academic / Office** | Campus halls, towers, retail podiums | Ground-slice footprint passes with `0` violations against roads, walkways, and neighboring footprints | Cut through original shells/slabs for visible lobbies or storefronts; leave clean `2.4–7.5 m` cavities with single-sheet glass; no fake dead-end stairs |
| **B. Cultural / Historic / Civic** | Exhibition halls, heritage buildings, pavilions | Same ground-slice check for plinths, stairs, and colonnades | Match roof eaves, colonnades, and recessed entries from photos; never invent retail bays on non-commercial buildings |
| **C. Bridges / Footbridges / Transit** | Pedestrian bridges, overpasses, transit entries | Check only piers, ramps, and grounded supports against ground footprints; verify under-bridge headroom (`>= 4.5 m` roadway, `>= 2.6 m` walkway) | Use single-sheet glass railings; keep deck and stair sections unobstructed |
| **D. Plazas / Fountains / Sculptures** | Stepped fountains, monuments, planters | Verify basin/plinth boundaries stay clear of circulation paths | Prioritize silhouette, smooth normals, and clean grounding; do not force window-grid templates |

## Four Hard Gates

Every asset must pass all four gates before handoff to `street-level-lookdev`:

1. **Clearance and headroom pass (`0` violations)**
   - Run the project's ground-slice clearance check against local street, walkway, and neighboring building footprints (plus bridge headroom where applicable).
   - For assets paired with trees or planters, check **3D canopy radius** against adjacent walls and windows, not only trunk radius.

2. **Shared facade grids, anti-aliasing, and zero coplanar Z-fighting**
   - Drive mullions, floor bands, window grids, and wall UVs on regular facades from a single shared `FacadeGrid` table (`grid.lines()`, `grid.floors()`) instead of independent per-element spacing math. Snap surveyed strips to the nearest grid line when alignment matters more than centimeter scatter.
   - Avoid overly fine sub-pixel louvers at mid/far distance; favor clean sections (`~0.8–1.0 m` pitch where appropriate).
   - At non-90° corners with recessed ground-floor openings, keep recesses within `x_safe <= L - d_recess / tan(theta)` with margin and close the corner with a shallow solid return pier (`d ≈ -0.45 m`) so adjacent walls never cut diagonally into a glazed lobby.
   - **Never place two coplanar surfaces facing the same direction at the same coordinate.** Offset overlapping faces by at least `2 cm` (`4–6 cm` behind clear glass shells so exterior brick never bleeds through interior linings when the camera moves).
   - **Simplify rather than ship seams.** If a trim, louver return, or corner junction cannot close cleanly without gaps or overlap, remove or simplify it into a clean solid.

3. **Real cavities, right-handed normals, and right tool per asset type**
   - Visible lobbies, storefronts, and glass railings must cut through slabs and backing walls and use **single-sheet glass quads** (never 6-sided thick glass boxes, which trigger refraction noise in real-time ray tracing).
   - Under clear glass, leave clean architectural cavities; never place dead-end staircases colliding into solid walls or slabs.
   - Ensure right-handed outward normals (CCW top-down) on all extruded shells and quads.
   - Use Blender Python for hard-surface architecture and street furniture; leave foreground trees/shrubs to engine foliage systems (e.g. Nanite vegetation) and dynamic fountain jets/spray to GPU particles (e.g. Niagara) rather than sculpting solid water-column meshes.

4. **Isolated generator module, Nanite config, and reproducible FBX**
   - Author an isolated generator module per asset (e.g. `<slug>_facade.py`) referenced from `asset.json` (`source.generator`) rather than editing a shared routing file, so multiple buildings can be modeled in parallel without merge conflicts.
   - Keep `"nanite": true` in `asset.json`. For assets with true translucent glass slots, declare `ue.split_translucency` with the exact translucent slot names so the opaque body stays on Nanite while glass splits into a separate mesh component.
   - Rebuild `.blend` and export `.fbx` headlessly, verifying the exported file is non-empty and its material slots match `asset.json`.

## Execution Loop (Offline Only — Never Open the Engine Editor)

1. **Lock scope and visual anchors.** Read project conventions, `asset.json`, site research, and reference photos. Classify the asset (A/B/C/D) and note the features that make it recognizable at far, mid, and close range. Model only faces visible from reachable viewpoints; close unseen backs cleanly.
2. **Verify footprint and grounding.** Check footprint clearance before detailing. Pull back violating faces first and ground all piers, plinths, and column bases to `z = 0.0` (or documented grade).
3. **Build the isolated generator and material slots.** Follow [Modeling Spec](references/modeling-spec.md). Split emissive slots by nighttime role (large ambient windows, secondary linear accents, and at most one hero focal feature) so downstream lookdev can apply luminance budgets cleanly.
4. **Headless build, export, and verify.** Rebuild `.blend` and export `.fbx` from the command line, run clearance and triangle-budget checks, and inspect offline renders if needed for coplanar artifacts or flipped text/normals before handing off to `street-level-lookdev`.

See [Modeling Spec](references/modeling-spec.md) and [Offline Tools](references/tools.md) for geometry details and standalone verification scripts.
