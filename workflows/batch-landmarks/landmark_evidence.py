"""On-disk evidence & registration contract between asset import, viewport capture, and batch_landmarks."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


PRESETS = ("clear_afternoon", "rain_night")
ALLOWED_PRESETS = ("clear_afternoon", "golden_hour", "dusk", "night", "rain_night")
PRESET_RESULT_FIELDS = {
    "clear_afternoon": "day_sheet",
    "dusk": "dusk_sheet",
    "golden_hour": "golden_sheet",
    "night": "clear_night_sheet",
    "rain_night": "night_sheet",
}

# Fidelity-tier verification defaults (P0 Core Hero / P1 Midground / P2 Background Horizon).
TIER_CONTRACTS = {
    "P0": {"expected_views": 8, "presets": ("clear_afternoon", "dusk", "rain_night"), "tri_limit": 200_000},
    "P1": {"expected_views": 6, "presets": ("clear_afternoon", "rain_night"), "tri_limit": 80_000},
    "P2": {"expected_views": 4, "presets": ("clear_afternoon", "rain_night"), "tri_limit": 25_000},
}


def digest(path):
    with Path(path).open("rb") as source:
        sha = hashlib.sha256()
        for data in iter(lambda: source.read(1024 * 1024), b""):
            sha.update(data)
        return sha.hexdigest()


def review_dir(root, asset_id, run_id):
    if not re.fullmatch(r"[a-z][a-z0-9_]*", asset_id) or not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Invalid review asset or run ID")
    return Path(root) / "Game/Saved/Setup/landmark_reviews" / asset_id / run_id


def write_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        name = Path(temp.name)
        temp.write(data)
    try:
        name.replace(path)
    finally:
        name.unlink(missing_ok=True)


def save_json(path, data):
    write_atomic(path, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def read_json(path):
    return json.loads(Path(path).read_bytes())


def normalize_presets(presets=None):
    """Validate and normalize a review weather-preset tuple (requires daylight + at least one twilight/night)."""
    seq = tuple(presets) if presets else PRESETS
    if len(seq) < 2 or len(set(seq)) != len(seq):
        raise ValueError(f"Review requires at least two distinct weather presets, got {seq!r}")
    if "clear_afternoon" not in seq:
        raise ValueError(f"Review presets must include 'clear_afternoon', got {seq!r}")
    if not any(p in ("rain_night", "night", "dusk") for p in seq):
        raise ValueError(f"Review presets must include a twilight/night preset, got {seq!r}")
    unknown = [p for p in seq if p not in ALLOWED_PRESETS]
    if unknown:
        raise ValueError(f"Unknown review weather preset(s): {unknown}")
    return seq


def register_landmark(
    root,
    district,
    asset_id,
    manifest_rel,
    replaces_buildings,
    instances,
    clearance_pads_local=None,
    basis="map",
    evidence_note="",
):
    """Atomically register or update a landmark entry in Data/City/normalized/<district>/landmarks.json."""
    path = Path(root) / "Data" / "City" / "normalized" / district / "landmarks.json"
    data = read_json(path) if path.is_file() else {"kinds": {}, "suppress": [], "ground": []}
    kinds = data.setdefault("kinds", {})
    entry = {
        "asset": str(manifest_rel).replace("\\", "/"),
        "replaces_buildings": list(replaces_buildings),
        "instances": [list(row) for row in instances],
        "basis": basis,
        "evidence": evidence_note,
    }
    if clearance_pads_local:
        entry["clearance_pads_local"] = [[float(v) for v in pad] for pad in clearance_pads_local]
    changed = kinds.get(asset_id) != entry
    kinds[asset_id] = entry
    if changed or not path.is_file():
        save_json(path, data)
    return changed, path


def validate(root, manifest, district, run_id, result, *, expected_views=None, presets=None):
    """Fail closed when a producer, artifact, or paired camera no longer matches."""
    root = Path(root)
    aid = manifest["asset_id"]
    folder = review_dir(root, aid, run_id)
    imported = read_json(folder / "import.json")
    capture = read_json(folder / "review.json")

    def require(condition, detail):
        if not condition:
            raise ValueError(f"{aid}: {detail}")

    req_presets = normalize_presets(presets or capture.get("presets") or PRESETS)
    req_views = int(expected_views if expected_views is not None else capture.get("expected_views", 8))
    require(req_views in (4, 6, 8), f"unsupported expected_views={req_views}")

    fbx = (root / manifest["export"]["file"]).resolve(strict=True)
    asset_name = manifest["ue"]["asset_name"]
    ue_path = f"{manifest['ue']['content_path']}/{asset_name}.{asset_name}"
    for record in (imported, capture):
        require(record["asset_id"] == aid and record["run_id"] == run_id, "foreign receipt")
    require(result["asset_id"] == aid and imported["asset"] == ue_path, "unexpected asset")
    require((root / imported["source"]).resolve() == fbx, "wrong FBX source")
    require(digest(fbx) == imported["fbx_sha256"] == result["fbx_sha256"], "FBX hash changed")
    require(capture["import_digest"] == digest(folder / "import.json"), "reimported after capture")
    require(
        imported["verts"] > 0 and imported["verts"] == result["verts"] and imported["render_sections"] > 0,
        "invalid LOD0 readback",
    )
    script = root / "Tools/unreal" / ("setup_" + re.sub(r"^(lm_|str_)", "", aid) + "_lookdev.py")
    require((root / result["material_script"]).resolve() == script.resolve(), "wrong replay script")
    require(capture["script_digest"] == digest(script), "LookDev script changed after capture")
    compile(script.read_bytes(), str(script), "exec")

    surface_check = capture.get("walk_surface") or capture["ride"]
    collision = capture["collision"]
    require(capture["district"] == district and surface_check["district"] == district, "district mismatch")
    require(
        surface_check["status"] == "passed" and surface_check["failed"] == 0 and surface_check["samples"] > 0,
        "ground collision failed",
    )
    require(
        collision["status"] == "passed" and collision["asset_id"] == aid and collision["district"] == district,
        "asset collision failed",
    )
    require(collision["offline_clearance_status"] == "pass", "delivered geometry intrudes on walkway/street")
    if manifest["ue"].get("split_translucency"):
        pixels = capture["render_parts"]["depth_pixels"]
        require(pixels["nanite_on"] > 0 and pixels["nanite_off"] == 0, "body is using Nanite fallback")
    require(
        capture["in_pie"] is False
        and capture["dirty_packages"] == []
        and capture["restored_preset"] == "clear_afternoon",
        "editor closeout failed",
    )
    surface_ok = result["walk_surface_pass"] if "walk_surface_pass" in result else result.get("ride_surface_pass")
    require(
        result["clearance_pass"] and surface_ok and not result["in_pie"] and result["dirty_packages"] == 0,
        "director reported failed checks",
    )
    require(set(capture["sheets"]) == set(req_presets), f"required weather presets {req_presets} missing or mismatched")

    camera_sets = []
    image_sets = []
    sheet_hashes = set()
    for preset in req_presets:
        field = PRESET_RESULT_FIELDS[preset]
        sheet = capture["sheets"][preset]
        path = folder / (preset + ".jpg")
        require(field in result and result[field], f"missing result field {field!r} for preset {preset!r}")
        require((root / result[field]).resolve() == path.resolve(strict=True), "wrong sheet path")
        require(digest(path) == sheet["sha256"] and sheet["preset"] == preset, "sheet mismatch")
        sheet_hashes.add(sheet["sha256"])
        views = sheet["views"]
        poses = [json.dumps(v["transform"], sort_keys=True) for v in views]
        ids = [v["id"] for v in views]
        raw = [v["sha256"] for v in views]
        require(
            len(views) == len(set(poses)) == len(set(ids)) == len(set(raw)) == req_views,
            f"{req_views} distinct cameras and rendered panels required",
        )
        camera_sets.append(list(zip(ids, poses)))
        image_sets.append(raw)

    for idx in range(1, len(camera_sets)):
        require(camera_sets[0] == camera_sets[idx], "weather preset viewpoints differ")
    require(len(sheet_hashes) == len(req_presets), "repeated sheet across weather presets")
    for i in range(len(image_sets)):
        for j in range(i + 1, len(image_sets)):
            require(
                all(a != b for a, b in zip(image_sets[i], image_sets[j])),
                "repeated image between weather presets",
            )


def update_row(path, item, expected, status, details=None):
    """Replace only the target markdown table row while preserving other rows and line endings."""
    path = Path(path)
    raw = path.read_bytes()
    lines = raw.decode("utf-8").splitlines(keepends=True)
    matches = []
    for i, line in enumerate(lines):
        cells = line.split("|")
        if len(cells) >= 11 and cells[4].strip(" `") == item["asset_id"]:
            matches.append((i, cells))
    if len(matches) != 1:
        raise ValueError(f"Missing or duplicate queue row for {item['asset_id']}")
    i, cells = matches[0]
    if cells[3].strip(" `") != expected or expected == "done":
        raise ValueError(f"Queue state changed for {item['asset_id']}")
    cells[3] = f" `{status}` "
    for column, value in (details or {}).items():
        cells[column] = " " + " ".join(str(value).splitlines()).replace("|", "/") + " "
    lines[i] = "|".join(cells)
    if raw != path.read_bytes():
        raise RuntimeError("Queue changed during update; retry with the latest file")
    write_atomic(path, "".join(lines).encode("utf-8"))


@contextmanager
def batch_lock(root):
    """Exclusive OS file lock released automatically on process exit or cancellation."""
    path = Path(root) / "Game/Saved/Setup/landmark_reviews/batch.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as fd:
        if fd.tell() == 0:
            fd.write(b"0")
            fd.flush()
        fd.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fd.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("A landmark batch is already using this project") from exc
        yield
