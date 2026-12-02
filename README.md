# World-Building Skills

[MIT](LICENSE)

Agent skills and a batch workflow for building real-time architectural environments from public maps and photos in Blender and Unreal Engine 5.9.

Used to reconstruct a street block in Hangzhou and [Epstein Family Engineering Plaza](https://thhong.games/work/epstein-family-engineering-plaza) at USC.

## Install

```bash
npx skills add Th-Hjj/world-building-skills
```

Or install one skill:

```bash
npx skills add Th-Hjj/world-building-skills --skill landmark-modeling
npx skills add Th-Hjj/world-building-skills --skill street-level-lookdev
```

## Contents

- [`skills/landmark-modeling`](skills/landmark-modeling/SKILL.md) — Builds real-world buildings and structures offline in Blender from maps and photos, stopping at a clean structural shell that clears footprint checks. Includes standalone Python geometry and photo-alignment scripts.
- [`skills/street-level-lookdev`](skills/street-level-lookdev/SKILL.md) — Runs in a fresh Unreal Engine 5.9 context to handle materials, clear glass depth, and day/night lighting with photo-based briefs and locked multi-weather captures.
- [`workflows/batch-landmarks`](workflows/batch-landmarks/README.md) — Chains both skills across a building queue: Blender runs in parallel offline, while Unreal runs one building at a time with automated clearance, collision, and capture checks before advancing.
