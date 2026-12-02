# UE 5.9 & Lumen HWRT LookDev Checklist

Material standards and common rendering pitfalls for real-time architectural environments running Unreal Engine 5.9 with Lumen Hardware Ray Tracing (Hit Lighting), Substrate, Nanite, and MegaLights.

## 1. Master Material Library (`/Game/<Project>/Materials/Arch/`)

Enable MegaLights (`r.MegaLights.EnableForProject=True`), Substrate Adaptive GBuffer, `RoughDiffuse`, and Nanite + VSM in `DefaultEngine.ini`.

| Master Material | Use Case | Key Rules |
| --- | --- | --- |
| `M_Arch_GlassClean` | Glazed entries, storefronts, glass railings | Use `SubstrateSlabBSDF` + `SubstrateWeight` with Schlick Fresnel coverage (never wire bare `SlabBSDF` to `MP_OPACITY`, which turns dark/opaque under UE 5.9 Substrate). Single-sheet geometry only; split onto a non-Nanite component. |
| `M_Arch_InteriorRoom` / `M_Arch_InteriorRoomGrid` | Non-enterable upper curtain walls | 3D ray-box parallax rooms with `MullionWidth = 0` when 3D mullions exist. Match `RoomWidth` / `RoomHeight` to the `FacadeGrid`. Only apply to flat or gently curved walls wide enough to hold a room — use dark glazed `M_Arch_PBRSurface` on tight curved cylinders or narrow facets. |
| `M_Arch_PBRSurface` | Stone, precast concrete, stucco, satin metal | `Emissive = 0` (no fake wall wash). Subtle multi-frequency albedo/roughness variation + tangent micro-normal under `RoughDiffuse`. |
| `M_Arch_TexturedPBR` | Brick bonds, tile, wood, carved stone, weathered metal | External `BaseColor`, `Normal`, and `ORM` (`R=AO, G=Roughness, B=Metallic`) maps with `MPC_Weather` wetness darkening and specular response. |
| `M_Arch_FixtureGlow` | Light coves, ceiling fixtures, backlit signage | Weather-driven `DayNits / NightNits / RainNits` feeding real Lumen GI into adjacent physical surfaces. |
| `<asset_id>/M_Arch_<SlotName>` | Bespoke optical surfaces | Custom Substrate masters for glazed ceramic, double-coat lacquer, perforated aluminum, or brushed architectural signage. |

## 2. Clear Glass Transparency (Four Requirements)

1. **Single-sheet quads**: Never model clear glass as a 6-sided closed thick box (causes ray-traced double-refraction noise and milky haze). Model perimeter frames as separate opaque geometry.
2. **No hidden occlusion**: Cut slabs and backing walls out of visible lobbies; confirm glass does not cast opaque shadows that darken interior rooms.
3. **Real cavity depth**: Preserve `2.4–7.5 m` interior depth with clean architectural surfaces and grounded interior fixtures.
4. **Restrained interior GI**: Drive interior visibility with warm `2800–3000K` ceiling coves and soft `RectLight` fills rather than blowing out wall emissives.

## 3. Preventing Specular Fireflies in Deep Shadows

- Avoid thin `< 4 cm` high-metallic, low-roughness trims (`Metallic > 0.7`, `Roughness < 0.3`) under deep arcades or canopies where sub-pixel edges create Lumen specular fireflies.
- Use satin finishes in recessed shadows (`Metallic 0.25–0.40`, `Roughness 0.40–0.48`) and matte ground/interior surfaces (`Roughness 0.50–0.80`) to keep Lumen GI stable.

## 4. Physical Architectural Lighting & Night Budgets

- **IES & LightFunctions**:
  - Use smooth single-lobe beams (`narrow_wash`, `90Degree_IES`, `180Degree_IES`) with `source_radius ≈ 16–18 cm`. Avoid `NarrowComplex_IES` near smooth walls or columns (creates concentric onion-ring bands).
  - Bind exterior wall washers and canopy downlights to a night-only light function (`M_WF_NightWashFunction`) so they stay `0%` off in daylight. Place ground uplights near grade (`z ≈ 0.15–0.20 m`) so gradients rise naturally from the base.
  - With MegaLights enabled, use `MegaLightsShadowMethod.RAY_TRACING` for soft contact shadows without pressuring the VSM non-Nanite queue. Keep attenuation radii tight (`8–22 m`).
- **Night luminance budget**:
  - Large glazed areas: `LitShare × LightNits <= 8` (`<= 12` for continuously lit lobbies/atriums).
  - Hero accent: at most one focal signature per building (`<= 2%` of facade area, `60–120 nits`).
  - Secondary fixtures: `20–40 nits`.
  - Enclosed passages (underpasses, garages, recessed stairwells): separate fixture glow slot (`NightNits ≈ 18`, `RainNits ≈ 8.5`) + interior light function to avoid blown-out steps.

## 5. Multi-Weather Capture & Safe Reimport

- **Exposure convergence across `100,000 lux` → `< 1 lux` jumps**: When switching directly from daylight to night or rain-night for automated captures, temporarily force Lumen cache convergence (`r.LumenScene.SurfaceCache.Reset 1`, `r.Lumen.ScreenProbeGather.RadianceCache 0`, `TimeSlice 0`) for one frame so stale blue daylight cache never lingers on wet paving, then restore all CVars in a `finally` block.
- **Reimport sequence**:
  1. Stop PIE and run `collect_garbage()` if needed before Interchange reimport.
  2. Reimport with the active `run_id` and record FBX SHA-256, LOD0 vertex count, and render sections.
  3. Run the idempotent `setup_<slug>_lookdev.py` script and verify all material slots, Nanite/translucency split (`nanite_on > 0, nanite_off == 0` on opaque body), and collision.
  4. Verify zero dirty content/map packages and restored default daylight preset before closing the pass.
