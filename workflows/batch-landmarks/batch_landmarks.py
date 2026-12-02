"""2/3-stage relay workflow orchestrator for real-time architectural landmarks.

Architecture:
1. Fidelity tiers (P0 / P1 / P2) driven directly from the district markdown queue:
   - P0 (core hero buildings & plaza structures): <= 200k tris, 8 views, clear_afternoon + dusk + rain_night.
   - P1 (midground buildings): <= 80k tris, 6 views, clear_afternoon + rain_night.
   - P2 (background skyline massing): <= 25k tris, 4 views, clear_afternoon + rain_night, no translucent foyers.
2. Relay 1 (`landmark-modeling`, offline & optionally parallel):
   - Authors isolated `Tools/blender/<slug>_facade.py` + `asset.json`, builds `.blend`, exports `.fbx`.
3. Phase 1.5 (serial coordinator):
   - Registers new placements atomically into `Data/City/normalized/<district>/landmarks.json`, rebuilds
     district blockout if configured, and deterministically verifies triangle budget, FBX, and clearance.
4. Relay 2 (`street-level-lookdev`, strictly serial, single UE 5.9 editor writer):
   - Fresh context imports verified FBX, authors idempotent `Tools/unreal/setup_<slug>_lookdev.py`, runs
     circulation probes, captures paired multi-weather sheets, and passes `landmark_evidence.validate()`.
5. Relay 3 (optional independent `critic`, default off).

Optional Args (passed via workflow runner `args` dict):
- district (str): default "district"
- queue_path (str): default "Docs/buildings/<district>-landmark-queue.md"
- content_root (str): UE material root, default "/Game/World/Materials/Arch"
- mcp_port (int): Unreal MCP port, default 8000
- blockout_script (str): optional blockout generator script to rerun when landmarks.json changes
- blockout_manifest (str): optional blockout asset manifest to rebuild/export after blockout_script
- count (int): default 2
- asset_ids (list[str]): optional explicit subset (never allows `done` landmarks)
- presets (list[str]): optional override of tier weather presets
- parallel_offline (bool): default True
- enable_critic (bool): default False
- max_rework (int): default 1
- record_timelog (bool): default False
- modeling_model / lookdev_model / critic_model (str): default "inherit"
"""

import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import time
import uuid

ROOT = Path(WORKSPACES[0]) if "WORKSPACES" in globals() and WORKSPACES else Path.cwd()
ROOT = ROOT.resolve()
_HERE = Path(__file__).resolve().parent if "__file__" in globals() else ROOT / "Tools/workflows"
evidence = runpy.run_path(str(_HERE / "landmark_evidence.py"))

_ARGS = args if "args" in globals() else {}
DISTRICT = str(_ARGS.get("district", "district")).strip()
QUEUE_REL = str(_ARGS.get("queue_path") or f"Docs/buildings/{DISTRICT}-landmark-queue.md")
QUEUE_PATH = ROOT / QUEUE_REL
CONTENT_ROOT = str(_ARGS.get("content_root", "/Game/World/Materials/Arch")).rstrip("/")
MCP_PORT = int(_ARGS.get("mcp_port", 8000))
BLOCKOUT_SCRIPT = str(_ARGS.get("blockout_script", "")).strip()
BLOCKOUT_MANIFEST = str(_ARGS.get("blockout_manifest", "")).strip()
COUNT = int(_ARGS.get("count", 2))
EXPLICIT_IDS = _ARGS.get("asset_ids") or []
PRESETS_OVERRIDE = tuple(_ARGS["presets"]) if _ARGS.get("presets") else None
PARALLEL_OFFLINE = bool(_ARGS.get("parallel_offline", True))
ENABLE_CRITIC = bool(_ARGS.get("enable_critic", False))
MAX_REWORK = int(_ARGS.get("max_rework", 1))
RECORD_TIMELOG = bool(_ARGS.get("record_timelog", False))
if MAX_REWORK < 0 or COUNT < 1:
    raise ValueError("Invalid retry or batch count")
MODELING_MODEL = _ARGS.get("modeling_model", _ARGS.get("builder_model", "inherit"))
LOOKDEV_MODEL = _ARGS.get("lookdev_model", _ARGS.get("builder_model", "inherit"))
CRITIC_MODEL = _ARGS.get("critic_model", "inherit")

TIER_CONTRACTS = evidence["TIER_CONTRACTS"]

MODELING_SCHEMA = {
    "type": "object",
    "properties": {
        "asset_id": {"type": "string"},
        "asset_category": {
            "type": "string",
            "enum": [
                "hero_building",
                "midground_building",
                "background_building",
                "plaza_structure",
                "commercial_tower",
                "cultural_historic",
                "bridge_transit",
            ],
        },
        "manifest_path": {"type": "string"},
        "clearance_pass": {"type": "boolean"},
        "clearance_summary": {"type": "string"},
        "facade_module": {"type": "string"},
        "fbx_path": {"type": "string"},
        "openings_and_slots": {"type": "string"},
        "placement": {
            "type": "object",
            "properties": {
                "replaces_buildings": {"type": "array", "items": {"type": "string"}},
                "anchor_xy": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                "heading_deg": {"type": "number"},
                "scale": {"type": "number"},
                "z_m": {"type": "number"},
                "clearance_pads_local": {
                    "type": "array",
                    "items": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
                },
                "basis": {"type": "string"},
                "evidence": {"type": "string"},
            },
        },
        "summary": {"type": "string"},
    },
    "required": [
        "asset_id",
        "asset_category",
        "manifest_path",
        "clearance_pass",
        "clearance_summary",
        "facade_module",
        "fbx_path",
        "openings_and_slots",
        "summary",
    ],
}

LOOKDEV_SCHEMA = {
    "type": "object",
    "properties": {
        "asset_id": {"type": "string"},
        "identity_brief": {"type": "string"},
        "shared_textures": {"type": "array", "items": {"type": "string"}},
        "atlas_script": {"type": "string"},
        "material_script": {"type": "string"},
        "clearance_pass": {"type": "boolean"},
        "walk_surface_pass": {"type": "boolean"},
        "dirty_packages": {"type": "integer"},
        "in_pie": {"type": "boolean"},
        "fbx_sha256": {"type": "string"},
        "verts": {"type": "integer"},
        "day_sheet": {"type": "string"},
        "dusk_sheet": {"type": "string"},
        "night_sheet": {"type": "string"},
        "changes_summary": {"type": "string"},
    },
    "required": [
        "asset_id",
        "identity_brief",
        "material_script",
        "clearance_pass",
        "walk_surface_pass",
        "dirty_packages",
        "in_pie",
        "fbx_sha256",
        "verts",
        "day_sheet",
        "night_sheet",
        "changes_summary",
    ],
}

CRITIC_SCHEMA = {
    "type": "object",
    "properties": {
        "approved": {"type": "boolean"},
        "failed_red_lines": {"type": "array", "items": {"type": "string"}},
        "issues": {"type": "array", "items": {"type": "string"}},
        "must_fix_actions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["approved", "failed_red_lines", "issues", "must_fix_actions"],
}


def tier_for(priority: str) -> dict:
    """Resolve fidelity tier contract from queue priority (P0 / P1 / P2)."""
    key = (priority or "P0").strip().upper()
    base = dict(TIER_CONTRACTS.get(key, TIER_CONTRACTS["P0"]))
    base["tier"] = key if key in TIER_CONTRACTS else "P0"
    if PRESETS_OVERRIDE is not None:
        base["presets"] = evidence["normalize_presets"](PRESETS_OVERRIDE)
    return base


def resolve_manifest_info(asset_id: str, *, allow_missing: bool = True) -> dict:
    """Locate Art/Source/<kind>/<asset_id>/asset.json, or return the canonical scaffold path."""
    candidates = [
        ROOT / f"Art/Source/landmarks/{asset_id}/asset.json",
        ROOT / f"Art/Source/structures/{asset_id}/asset.json",
    ]
    manifest = next((p for p in candidates if p.is_file()), None)
    if manifest is None and (ROOT / "Art/Source").is_dir():
        found = list((ROOT / "Art/Source").rglob(f"{asset_id}/asset.json"))
        manifest = found[0] if found else None
    if manifest is None:
        if not allow_missing:
            raise FileNotFoundError(f"Could not locate asset.json for {asset_id} under Art/Source/")
        kind_dir = "structures" if asset_id.startswith("str_") else "landmarks"
        manifest = ROOT / f"Art/Source/{kind_dir}/{asset_id}/asset.json"
        return {
            "manifest_path": manifest,
            "manifest_rel": f"Art/Source/{kind_dir}/{asset_id}/asset.json",
            "generator": "Tools/blender/make_building.py",
            "kind": "structure" if asset_id.startswith("str_") else "landmark",
            "exists": False,
        }
    data = json.loads(manifest.read_text(encoding="utf-8"))
    generator = data.get("source", {}).get("generator", "Tools/blender/make_building.py")
    rel_manifest = str(manifest.relative_to(ROOT)).replace("\\", "/")
    return {
        "manifest_path": manifest,
        "manifest_rel": rel_manifest,
        "generator": generator,
        "kind": data.get("kind", "landmark"),
        "exists": True,
    }


def parse_queue_rows(md_path: Path) -> list[dict]:
    """Parse numbered 9-column markdown rows from a district landmark queue."""
    rows = []
    for line in md_path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 9 or not cells[0].isdigit():
            continue
        rows.append(
            {
                "order": int(cells[0]),
                "priority": cells[1],
                "status": cells[2].strip("` "),
                "asset_id": cells[3].strip("` "),
                "name": cells[4],
                "clearance_status": cells[5],
                "notes": cells[6],
                "modules": cells[7],
                "sheets": cells[8],
            }
        )
    return rows


def parse_queue_todos(
    md_path: Path,
    count: int,
    explicit_ids: list[str],
    *,
    resolve_manifests: bool = True,
    allow_missing_manifests: bool = True,
) -> list[dict]:
    rows = parse_queue_rows(md_path)
    if len({r["asset_id"] for r in rows}) != len(rows):
        raise ValueError(f"Duplicate asset IDs in {md_path}")
    active = [r for r in rows if r["status"] == "in_progress"]
    if len(active) > 1:
        raise ValueError(f"Multiple active landmark rows in {md_path}")
    if active and explicit_ids and explicit_ids[0] != active[0]["asset_id"]:
        raise ValueError(f"Resume {active[0]['asset_id']} before claiming another landmark")
    if explicit_ids:
        by_id = {r["asset_id"]: r for r in rows}
        selected = []
        for aid in dict.fromkeys(explicit_ids):
            if aid not in by_id:
                raise ValueError(f"Asset {aid} not found in {md_path}")
            if by_id[aid]["status"] == "done":
                raise ValueError(f"Refusing to modify already-approved `done` landmark: {aid}")
            selected.append(by_id[aid])
    else:
        selected = (active + [r for r in rows if r["status"] == "todo"])[:count]

    for item in selected:
        item["tier"] = tier_for(item["priority"])
        if resolve_manifests:
            item["meta"] = resolve_manifest_info(item["asset_id"], allow_missing=allow_missing_manifests)
    return selected


def make_modeling_prompt(item: dict) -> str:
    aid = item["asset_id"]
    slug = re.sub(r"^(lm_|str_)", "", aid)
    meta = item["meta"]
    tier = item["tier"]
    local_json_rel = f"Data/City/build/{DISTRICT}/local.json"
    tier_rules = {
        "P0": (
            f"P0 Hero (`<= {tier['tri_limit']:,}` tris): detail all primary elevations visible from reachable "
            "viewpoints; cut open cavities with single-sheet clear glass (`split_translucency`) only where "
            "reference photos confirm transparent entries or colonnades."
        ),
        "P1": (
            f"P1 Midground (`<= {tier['tri_limit']:,}` tris): detail only elevations and roof signatures visible "
            "above foreground structures; close unseen back faces cleanly."
        ),
        "P2": (
            f"P2 Background (`<= {tier['tri_limit']:,}` tris): build solid visible-face massing and skyline "
            "rhythm only; do not cut translucent foyers or unseen rear details."
        ),
    }[tier["tier"]]

    scaffold_note = (
        f"Create `{meta['manifest_rel']}` and return `placement` fields so the coordinator registers "
        f"`Data/City/normalized/{DISTRICT}/landmarks.json` serially (never edit landmarks.json directly)."
        if not meta["exists"]
        else f"Read `{meta['manifest_rel']}` and declare any updated placement pads in the returned JSON."
    )

    return f"""Relay 1 — Offline structural modeling (`landmark-modeling`, no engine editor access): {aid} ({item['name']} | {tier['tier']})

Read project conventions, `skills/landmark-modeling/SKILL.md`, `references/modeling-spec.md`, local map data (`{local_json_rel}`), and reference photos for `{aid}`.

Tier rule:
{tier_rules}

Steps:
1. {scaffold_note}
2. Author isolated Blender module `Tools/blender/{slug}_facade.py` exporting `build_asset(mesh, asset)`:
   - Drive regular facade elements from a shared `FacadeGrid`; offset overlapping faces by >= 2 cm; keep right-handed outward normals; keep `"nanite": true`.
3. Rebuild `.blend` and export `.fbx` headlessly via `{meta['generator']}` and `Tools/blender/export_asset.py`.
4. Verify triangle count <= `{tier['tri_limit']:,}` and ground-slice clearance against `{local_json_rel}`. Return the structured Modeling JSON.
"""


def sync_landmarks_and_blockout(targets: list[dict], modeling_results: list[dict]) -> bool:
    """Phase 1.5 (Serial Coordinator): register placements and optionally rebuild district blockout."""
    any_changed = False
    for item, res in zip(targets, modeling_results):
        aid = item["asset_id"]
        item["meta"] = resolve_manifest_info(aid, allow_missing=False)
        placement = res.get("placement")
        if placement and placement.get("anchor_xy") is not None and placement.get("heading_deg") is not None:
            ax, ay = placement["anchor_xy"]
            hdg = float(placement["heading_deg"])
            sc = float(placement.get("scale", 1.0))
            zm = float(placement.get("z_m", 0.0))
            changed, _ = evidence["register_landmark"](
                ROOT,
                DISTRICT,
                aid,
                item["meta"]["manifest_rel"],
                placement.get("replaces_buildings", []),
                [[ax, ay, hdg, sc, zm]],
                clearance_pads_local=placement.get("clearance_pads_local"),
                basis=placement.get("basis", "map"),
                evidence_note=placement.get("evidence", f"Registered by batch_landmarks Relay 1 for {aid}"),
            )
            any_changed = any_changed or changed

    if any_changed and BLOCKOUT_SCRIPT and BLOCKOUT_MANIFEST:
        blender = os.environ.get("BLENDER_EXE", "blender")
        cmds = [
            ["python", str(ROOT / BLOCKOUT_SCRIPT)],
            [blender, "--background", "--python", str(ROOT / "Tools/blender/make_blockout.py"),
             "--", "--manifest", BLOCKOUT_MANIFEST],
            [blender, "--background", "--python", str(ROOT / "Tools/blender/export_asset.py"),
             "--", "--manifest", BLOCKOUT_MANIFEST],
        ]
        for cmd in cmds:
            proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
            if proc.returncode:
                raise RuntimeError(f"Blockout sync failed ({cmd[0]}): {proc.stdout} {proc.stderr}")
    return any_changed


def verify_modeling_deterministically(item: dict, modeling: dict):
    aid = item["asset_id"]
    meta = item["meta"]
    tier = item["tier"]
    if modeling["asset_id"] != aid:
        raise ValueError(f"Expected modeling output for {aid}")
    manifest = json.loads(meta["manifest_path"].read_text(encoding="utf-8"))
    tri_count = (manifest.get("source", {}).get("mesh_statistics") or {}).get("triangles")
    if tri_count is not None and int(tri_count) > tier["tri_limit"]:
        raise ValueError(f"{aid} ({tier['tier']}) exceeds triangle budget: {tri_count} > {tier['tri_limit']}")
    checker = ROOT / "Tools/city/check_asset_clearance.py"
    proc = subprocess.run(
        ["uv", "run", "--with", "shapely>=2.1", "python", "-X", "utf8", str(checker),
         str(meta["manifest_path"]), str(ROOT / f"Data/City/build/{DISTRICT}/local.json"), "--ground-slice"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode:
        raise RuntimeError(f"Clearance failed for {aid}: {proc.stdout} {proc.stderr}")
    fbx = (ROOT / modeling["fbx_path"]).resolve(strict=True)
    if fbx != (ROOT / manifest["export"]["file"]).resolve() or fbx.stat().st_size < 10_000:
        raise ValueError(f"Unexpected FBX for {aid}: {fbx}")


def verify_lookdev_deterministically(item, lookdev, run_id):
    manifest = json.loads(item["meta"]["manifest_path"].read_text(encoding="utf-8"))
    tier = item["tier"]
    evidence["validate"](
        ROOT,
        manifest,
        DISTRICT,
        run_id,
        lookdev,
        expected_views=tier["expected_views"],
        presets=tier["presets"],
    )


def make_lookdev_prompt(item: dict, modeling: dict, *, refresh_blockout: bool = False) -> str:
    aid = item["asset_id"]
    slug = re.sub(r"^(lm_|str_)", "", aid)
    meta = item["meta"]
    tier = item["tier"]
    presets_str = ", ".join(f"`{p}`" for p in tier["presets"])
    n_views = tier["expected_views"]
    blk_step = (
        f"0. Refresh blockout (`{BLOCKOUT_MANIFEST}`) in the running editor before importing this asset.\n"
        if refresh_blockout and BLOCKOUT_MANIFEST
        else ""
    )

    return f"""Relay 2 — UE 5.9 LookDev (`street-level-lookdev`, fresh context, single UE writer on MCP port {MCP_PORT}): {aid} ({item['name']} | {tier['tier']})

Relay 1 handoff:
- `asset_category`: `{modeling['asset_category']}`
- `manifest`: `{meta['manifest_rel']}`
- `facade_module`: `{modeling['facade_module']}`
- `fbx_path`: `{modeling['fbx_path']}`
- `clearance_summary`: {modeling['clearance_summary']}
- `openings_and_slots`: {modeling['openings_and_slots']}

Read `skills/street-level-lookdev/SKILL.md`, `references/ue5-lumen-checklist.md`, and `references/review-contract.md`.

Steps:
{blk_step}1. Author a photo-grounded `identity_brief` tailored to this building (never copy another building's template).
2. Assign master materials under `{CONTENT_ROOT}/` (`M_Arch_TexturedPBR`, `M_Arch_PBRSurface`, `M_Arch_InteriorRoomGrid`, `M_Arch_GlassClean`, `M_Arch_FixtureGlow`) and enforce the night luminance budget (`LitShare * LightNits <= 8`).
3. Author idempotent `Tools/unreal/setup_{slug}_lookdev.py`, reimport FBX with `review_run=<run_id>`, and verify placement/collision.
4. Run circulation probes (`Tools/unreal/check_walk_surface.py`) and capture {n_views} paired views across {presets_str}.
5. Inspect every rendered panel, restore `clear_afternoon`, stop PIE, save all packages (`dirty_packages == 0`), and return the LookDev JSON.
"""


def make_critic_prompt(item: dict, lookdev: dict) -> str:
    aid = item["asset_id"]
    tier = item["tier"]
    sheets_lines = [f"- Daylight (`clear_afternoon`): `{lookdev['day_sheet']}`"]
    if lookdev.get("dusk_sheet"):
        sheets_lines.append(f"- Dusk (`dusk`): `{lookdev['dusk_sheet']}`")
    sheets_lines.append(f"- Night (`rain_night`): `{lookdev['night_sheet']}`")
    sheets_block = "\n".join(sheets_lines)
    return f"""Relay 3 — Independent Visual Critic: {aid} ({item['name']} | {tier['tier']})

Evaluate the contact sheets below strictly against the asset's `identity_brief`, tier `{tier['tier']}`, and the six LookDev red lines:

> {lookdev['identity_brief']}

{sheets_block}

Return structured Critic JSON.
"""


def record_batch_timelog(asset_ids: list[str], elapsed_min: int):
    if not RECORD_TIMELOG or elapsed_min < 1:
        return
    note = f"batch_landmarks ({DISTRICT}): {', '.join(asset_ids)}"
    subprocess.run(
        ["python", str(ROOT / "Tools/timelog.py"), "add", "--who", "agent", "--kind", "ai",
         "--minutes", str(elapsed_min), "--phase", "building", "--note", note],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


if "phase" in globals():
    with evidence["batch_lock"](ROOT):
        batch_t0 = time.monotonic()
        phase("Select Landmarks")
        targets = parse_queue_todos(QUEUE_PATH, COUNT, EXPLICIT_IDS)
        if not targets:
            log("No eligible `todo` landmarks found in queue.")
            print("No landmarks to process.")
        else:
            log(f"Selected {len(targets)} asset(s) in district={DISTRICT}: "
                f"{[(t['asset_id'], t['tier']['tier']) for t in targets]}")

            phase("Relay 1 — landmark-modeling (Offline Tiered Shell)")
            runner = parallel if (PARALLEL_OFFLINE and len(targets) > 1) else pipeline
            modeling_results = await runner(
                targets,
                lambda item: agent(
                    make_modeling_prompt(item),
                    schema=MODELING_SCHEMA,
                    role=f"Relay 1 Modeling ({item['tier']['tier']}): {item['asset_id']}",
                    type_name="self",
                    model=MODELING_MODEL,
                ),
            )
            if len(modeling_results) != len(targets):
                raise RuntimeError("Missing modeling results; refusing to start UE work")

            phase("Phase 1.5 — Sync Landmarks & Blockout + Deterministic Clearance")
            blockout_rebuilt = sync_landmarks_and_blockout(targets, modeling_results)
            for item, res in zip(targets, modeling_results):
                if not res["clearance_pass"]:
                    raise RuntimeError(f"Relay 1 failed clearance gate for {res['asset_id']}: {res['clearance_summary']}")
                verify_modeling_deterministically(item, res)

            phase(f"Relay 2 (& Optional 3) — street-level-lookdev (Serial UE Port {MCP_PORT})")
            ue_blockout_pending = [blockout_rebuilt]

            async def run_lookdev_and_critic(pair):
                item, modeling = pair
                aid = item["asset_id"]
                tier = item["tier"]
                asset_t0 = time.monotonic()
                director = agent(
                    role=f"Relay 2 LookDev ({tier['tier']}): {aid}",
                    type_name="self",
                    model=LOOKDEV_MODEL,
                )
                try:
                    evidence["update_row"](QUEUE_PATH, item, item["status"], "in_progress")
                    prompt = make_lookdev_prompt(item, modeling, refresh_blockout=ue_blockout_pending[0])
                    for attempt in range(MAX_REWORK + 1):
                        run_id = uuid.uuid4().hex
                        instructions = (
                            f"Active run_id={run_id}. Reimport via import_asset(..., review_run={run_id!r}) and "
                            f"capture_sheets(..., asset_id={aid!r}, presets={tier['presets']!r}, "
                            f"expected_views={tier['expected_views']}, review_run={run_id!r}, district={DISTRICT!r})."
                        )
                        lookdev = await director(prompt + "\n" + instructions, schema=LOOKDEV_SCHEMA)
                        try:
                            verify_lookdev_deterministically(item, lookdev, run_id)
                            verify_modeling_deterministically(item, modeling)
                        except (OSError, ValueError, TypeError, KeyError, SyntaxError, RuntimeError) as exc:
                            evidence["save_json"](
                                evidence["review_dir"](ROOT, aid, run_id) / "rejection.json",
                                {"asset_id": aid, "run_id": run_id, "verification_error": str(exc)},
                            )
                            if attempt == MAX_REWORK:
                                raise RuntimeError(f"{aid} failed verification: {exc}") from exc
                            prompt = f"Fix verification failure, reimport, and recapture: {exc}"
                            continue

                        critic = None
                        if ENABLE_CRITIC:
                            critic = await agent(
                                make_critic_prompt(item, lookdev),
                                schema=CRITIC_SCHEMA,
                                role=f"Relay 3 Critic ({tier['tier']}): {aid}",
                                type_name="self",
                                model=CRITIC_MODEL,
                            )
                            if not critic["approved"] or critic["failed_red_lines"]:
                                evidence["save_json"](
                                    evidence["review_dir"](ROOT, aid, run_id) / "rejection.json",
                                    {"asset_id": aid, "run_id": run_id, "critic": critic},
                                )
                                if attempt == MAX_REWORK:
                                    raise RuntimeError(f"{aid} rejected by critic: {critic}")
                                prompt = f"Fix visual review issues and recapture: {critic['issues']} {critic['must_fix_actions']}"
                                continue

                        sheet_list = [lookdev["day_sheet"]]
                        if lookdev.get("dusk_sheet"):
                            sheet_list.append(lookdev["dusk_sheet"])
                        sheet_list.append(lookdev["night_sheet"])
                        evidence["update_row"](
                            QUEUE_PATH,
                            item,
                            "in_progress",
                            "needs_review",
                            {
                                6: modeling["clearance_summary"],
                                7: lookdev["changes_summary"],
                                8: f"`{modeling['facade_module']}` + `{lookdev['material_script']}`",
                                9: " + ".join(sheet_list),
                            },
                        )
                        ue_blockout_pending[0] = False
                        break
                    return {
                        "asset_id": aid,
                        "name": item["name"],
                        "tier": tier["tier"],
                        "elapsed_min": round((time.monotonic() - asset_t0) / 60.0, 2),
                        "modeling": modeling,
                        "lookdev": lookdev,
                        "critic": critic,
                    }
                finally:
                    del director

            final_results = await pipeline(list(zip(targets, modeling_results)), run_lookdev_and_critic)
            phase("Summary")
            total_min = max(1, round((time.monotonic() - batch_t0) / 60.0))
            record_batch_timelog([r["asset_id"] for r in final_results], total_min)
            print(json.dumps({"district": DISTRICT, "elapsed_min": total_min, "results": final_results},
                             ensure_ascii=False, indent=2))
