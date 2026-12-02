# World-Building Skills

[MIT](LICENSE)

Agent skills and a relay workflow for building real-time architectural environments from public maps and photos (Blender + Unreal Engine 5.9).

Used to reconstruct a commercial street block in Hangzhou and [Epstein Family Engineering Plaza](https://thhong.games/work/epstein-family-engineering-plaza) at USC.

## Install

```bash
npx skills add Th-Hjj/world-building-skills
```

Or install a single skill:

```bash
npx skills add Th-Hjj/world-building-skills --skill landmark-modeling
npx skills add Th-Hjj/world-building-skills --skill street-level-lookdev
```

## Contents

- [`skills/landmark-modeling`](skills/landmark-modeling/SKILL.md) — Offline structural modeling in Blender from maps and photo references. Enforces footprint/walkway clearance, shared facade grids, clean open cavities behind clear glass, and zero coplanar Z-fighting before FBX export. Includes standalone Python geometry and photo-alignment checks.
- [`skills/street-level-lookdev`](skills/street-level-lookdev/SKILL.md) — Fresh-context UE 5.9 material and lighting pass (Lumen HWRT, Substrate, Nanite, MegaLights). Enforces per-building visual identity, physical materials under real lights, night luminance budgets, and paired day/night viewport verification.
- [`workflows/batch-landmarks`](workflows/batch-landmarks/README.md) — Relay orchestrator that runs `landmark-modeling` offline in parallel, syncs the blockout and clearance gates serially, then hands each asset to a fresh-context `street-level-lookdev` pass with fail-closed receipt verification.

## Why split modeling and lookdev

Keeping structural modeling and engine lookdev in separate agent contexts prevents long-session drift and conflicting responsibilities:

1. **Modeling (offline, parallelizable)** touches only Blender generators, asset manifests, and deterministic clearance checks. It never opens the engine editor.
2. **LookDev (serial, single engine writer)** starts with a clean context, imports verified FBX output, assigns PBR/Substrate materials and physical lights, and produces paired multi-weather contact sheets backed by on-disk SHA-256 receipts.
