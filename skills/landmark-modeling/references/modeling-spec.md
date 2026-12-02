# Modeling Spec

Structural geometry, facade grids, clearance, and base material rules for `landmark-modeling`. Ground-level dressing and day/night lighting belong to `street-level-lookdev`.

## 1. Structural Handoff Summary

Record four baseline items before handing off to lookdev:

| Field | Content |
| --- | --- |
| Asset & category | Asset ID, category (A/B/C/D), local anchor, units, and primary facing |
| Recognition anchors | What identifies the asset at far (`60–300 m`), mid (`8–60 m`), and close (`0–8 m`) range, backed by photos |
| Setbacks & grounding | Initial clearance result, applied setbacks, post-setback ground-slice clearance, and any exposed ground strips to verify in-engine |
| Grid & openings | Shared arc-length/bay spacing, floor elevations, cut openings, cavity depths, and translucent slot names |

## 2. Silhouette and Geometry Baselines

Use frontal photos or elevations for bay rhythms and floor bands; use oblique photos for overhangs, transfer floors, and occlusion. Never trace a building footprint directly from a high roof in oblique aerial imagery (roof parallax shifts the footprint).

Before adding facade detail, pass two geometry checks:

1. **Footprint clearance**: Run the ground-slice clearance checker against local roads, walkways, and adjacent building footprints. Fix setback violations before building exterior fins, stairs, or canopies.
2. **Grid continuity, corner safety, and anti-aliasing**:
   - Coplanar or adjacent segments share one global arc-length coordinate `s`, bay module, and floor elevation table so 3D ribs, window frames, and UV tiles never drift out of phase.
   - Avoid dense sub-pixel fins/louvers that shimmer into moiré at mid-distance; keep section widths solid (`>= 4–6 cm` for dark shadow trims).
   - Cap all folded edges and overhangs cleanly. At acute or non-90° corners with recessed ground-floor openings, enforce `x_safe <= L - d_recess / tan(theta)` plus margin and close with a shallow solid return pier (`d ≈ -0.45 m`) so neighboring walls never slice diagonally into a clear-glass lobby.
   - Ground all columns, plinths, and door frames solidly to `z = 0.0` unless photos explicitly show a cantilever or bridge span.

## 3. Distance Priorities and Topology

- **Skyline (`60–300 m`)**: Lock overall massing, podium-to-tower ratio, roof crowns, and mechanical penthouses.
- **Mid-range (`8–60 m`)**: Model overhangs, deep brise-soleil grilles, soffit ribs, and curved shells with sufficient segmentation and smooth normals wherever side-views show real depth or cast visible shadows.
- **Street level (`0–8 m`)**:
  - Model entries, canopies, steps, ramps, colonnades (columns aligned to bay lines, never blocking doors), and stair treads at true scale.
  - Cut cleanly through floor slabs and backing walls for any visible lobby or storefront, leaving `2.4–7.5 m` of real cavity depth behind **single-sheet glass quads** (no 6-sided glass boxes).
  - Never place dead-end staircases colliding into flat ceilings or solid walls inside shallow ground-floor cavities. Only model stairs or escalators when a real upper opening exists.
  - If a generator uses portal clipping volumes (`mesh.portals`), temporarily suspend and restore them (`try / finally`) when inserting recessed interior curtain walls, ceilings, or railings inside the cut opening.
- **Normals and zero Z-fighting**:
  - Keep outward normals right-handed (`out = (u.y, -u.x, 0)`, CCW from above) on all slabs, glass panes, sign quads, and shells.
  - Offset overlapping panels, cheek walls, and interior linings by at least `2 cm` (and `4–6 cm` behind clear glass) so same-facing polygons never occupy the same plane.

## 4. Base Physical Materials and Slot Separation

Assign material slots by real architectural identity rather than reusing one generic stone/metal template across every building. Split slots so downstream lookdev can assign distinct PBR textures, Substrate masters, and night luminance budgets:

- Name slots clearly by material and role (e.g. `SoldierBrick`, `PrecastConcrete`, `AnodizedMullion`, `ClearGlass`, `LobbyGlow`, `SignMetal`).
- Starting roughness baselines: rough brick/concrete/stucco `0.65–0.85`, matte stone/paving `0.50–0.65`, interior diffuse walls/ceilings `0.70–0.82`, satin metal in shadow `0.38–0.48` (`Metallic 0.25–0.45`).
- Keep metric UV scaling explicit on brick, tile, and window-grid faces so shared engine textures tile without per-building guesswork.
