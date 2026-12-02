---
name: street-level-lookdev
description: Fresh-context UE 5.9 ground-level lookdev, PBR/Substrate materials, clear-glass depth, and day/night lighting director (Lumen HWRT + MegaLights) for architectural landmarks and plazas. Takes verified FBX shells from landmark-modeling and verifies them with paired multi-weather viewport captures.
---

# Street-Level LookDev

## Core Principles

This skill runs in a **fresh agent context** after `landmark-modeling` finishes the structural shell. It focuses exclusively on in-engine material response, ground-level (`0–8 m`) visual identity, real physical lighting, and paired multi-weather verification in Unreal Engine 5.9 (Lumen Hardware Ray Tracing, Substrate, Nanite, MegaLights).

1. **Per-building visual identity (never template every building)**
   - Before editing materials or lights, write a short **Visual Identity Brief** from reference photos:
     1. Base material palette (brick bond, limestone, precast concrete, stucco, wood, metal, glass).
     2. Color temperature range and primary/secondary contrast ratio.
     3. Night lighting focus (interior transparency, facade wall wash, architectural edge/crown accent, or restrained campus uplight).
     4. Explicit list of elements *not* to copy from neighboring buildings.
   - Match richness to building typology: academic halls, civic monuments, and residential streets should never be forced into commercial storefront or luxury-hotel templates.

2. **Real physical materials under real lights (never paint light onto walls)**
   - Never paint fake emissive `WashNits` onto exterior stone/brick facades, overlay procedural shader mullions on top of 3D window frames, or use binary checkerboard emissive windows.
   - Use a small shared master material library under `/Game/<Project>/Materials/Arch/` (or custom per-asset Substrate masters when needed):
     - **`M_Arch_GlassClean`**: Single-sheet Substrate glass (`SubstrateSlabBSDF` + Schlick Fresnel `SubstrateWeight` coverage, optional rain streaks), zero fake lines, split onto a non-Nanite mesh component so the main body stays on Nanite.
     - **`M_Arch_InteriorRoom` / `M_Arch_InteriorRoomGrid`**: World-space or facade-grid 3D ray-box parallax rooms with `MullionWidth = 0` so shader lines never fight 3D mullions. Keep occupancy and luminance within the night budget.
     - **`M_Arch_PBRSurface`**: Procedural stone, concrete, or satin metal (`Emissive = 0`), paired with `RoughDiffuse` under real sun/sky and architectural lights.
     - **`M_Arch_TexturedPBR`**: External PBR texture sets (`BaseColor`, `Normal`, `ORM`) with weather wetness response (`MPC_Weather`) for brick, tile, wood, carved stone, and weathered metal.
     - **`M_Arch_FixtureGlow`**: Emissive slots reserved strictly for actual fixtures, light coves, and backlit signs.
   - Use physical architectural lights (`arch_lighting`) with smooth single-lobe profiles (`narrow_wash`, `90Degree_IES`, `180Degree_IES`), night-only light functions (`M_WF_NightWashFunction`) so exterior wall washers stay 0% off in daylight, and MegaLights ray-traced soft shadows. Never use high-frequency concentric IES profiles (`NarrowComplex_IES`) near smooth walls or columns (causes floating "onion-ring" artifacts).

3. **Respect the night luminance budget**
   - Large emissive areas must stay dim; only small focal areas may run bright.
   - Keep `LitShare × LightNits <= 8` across large window facades (or `<= 12` for continuously lit glazing).
   - Pick at most **one** nighttime focal feature per building (`<= 2%` of facade area, `60–120 nits`); keep secondary accents in `20–40 nits`.
   - Differentiate buildings through color temperature, lighting placement, and rhythm rather than escalating brightness.

## Six Hard Red Lines

Reject and rework the pass if any red line fails:

1. **Cookie-cutter styling or painted lighting**: Copying another building's palette against photo evidence, double mullions (shader + 3D), binary checkerboard windows, fake `WashNits` on walls, onion-ring IES artifacts, or exterior wall lights glowing in daylight.
2. **Placeholder street-level finish**: Untextured plastic masonry, repeating low-res fake storefront strips, or ungrounded site details around entries and stairs.
3. **Opaque or black clear glass**: Glazed lobbies, storefronts, or glass railings turning dark/milky instead of showing clean depth and interior framing.
4. **Flat, blown-out, or off-character night renders**: Washed-out gray night skies, dead-black hero faces, mismatched lighting mood, or overexposed enclosed portals/underpasses.
5. **Interior defects or rendering regressions**: Dead-end stairs visible through glass, diagonal corner walls cutting into lobbies, coplanar Z-fighting, blurry unpinned close-up textures (`never_stream = False`), double-layer glass noise, or translucent materials leaking into the Nanite body component.
6. **Skipped verification or dirty editor state**: Missing paired multi-weather contact sheets, failed walk/ride clearance probes, active PIE left running, or non-zero dirty content/map packages.

## Three-Stage Execution Loop (Single Engine Writer)

### Stage 1: Visual Identity Brief & Ground-Level Materials
- Inspect reference photos and lock the `identity_brief`.
- Reuse shared project PBR textures where material matches (verifying tile scale, wrap addressing, and `never_stream = True` on crisp decals/signage). Author custom textures or Substrate masters only when photos require a distinct surface.
- If physical geometry fixes are needed behind glass, loop back through headless Blender rebuild, ground-slice clearance check, and engine reimport.

### Stage 2: Photo-Driven Day/Night Lighting
- Tune materials under daylight first (`clear_afternoon`) to verify albedo, roughness, and zero daytime fixture bleed.
- Build an idempotent per-asset lookdev script (`setup_<slug>_lookdev.py`) that binds material instances and spawns tagged architectural lights (`night_only=True` for exterior washes; interior fill bound to interior light functions).
- Verify exposure separation between daylight (`EV100 ≈ 13.5`) and dusk/night (`EV100 ≈ 4–8`), plus clean shadow contact and zero VSM queue overflow.

### Stage 3: Safe Reimport, Paired Contact Sheets & Clean Closeout
1. Stop PIE, run `import_asset` with the current `run_id`, and verify FBX SHA-256, LOD0 vertex count, render sections, and Nanite/translucency split.
2. Run the idempotent `setup_<slug>_lookdev.py` script and verify collision and placement.
3. Run the circulation probe check (walkway or ride-surface clearance + eye-level headroom).
4. Capture paired multi-weather contact sheets (`clear_afternoon` + `dusk` / `night` / `rain_night` per tier) using identical locked cameras, forcing Lumen surface/radiance cache convergence on large exposure jumps.
5. Inspect every panel at full resolution, fix defects, then restore the default daylight preset, reset any capture CVars, stop PIE (`in_pie = false`), and save all packages (`dirty_packages == 0`).

See [UE 5.9 / Lumen Checklist](references/ue5-lumen-checklist.md) and [Review Contract](references/review-contract.md) for shader specifics and machine-checked receipts.
