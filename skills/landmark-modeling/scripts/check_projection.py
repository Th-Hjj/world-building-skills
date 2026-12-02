"""Measure landmark reprojection errors for a registered pinhole camera (no pose fitting)."""
import argparse
import json
import math
import sys
from pathlib import Path


def scalar(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"expected a finite number, got {value!r}")
    return float(value)


def vector(values, size):
    if not isinstance(values, list) or len(values) != size:
        raise ValueError(f"expected a {size}-component vector")
    return tuple(scalar(v) for v in values)


def projector(camera, width, height):
    origin = vector(camera["xyz_m"], 3)
    cx, cy = vector(camera.get("principal_point_fraction", [0.5, 0.5]), 2)
    angle = scalar(camera["horizontal_fov_deg"])
    if not 0 < angle < 180:
        raise ValueError("horizontal field of view must be between 0 and 180 degrees")
    focal = width / (2 * math.tan(math.radians(angle / 2)))
    yaw, pitch, roll = (math.radians(scalar(a)) for a in (
        camera["heading_deg"], camera["pitch_deg"], camera.get("roll_deg", 0)))
    sh, ch, sp, cp = math.sin(yaw), math.cos(yaw), math.sin(pitch), math.cos(pitch)
    sr, cr = math.sin(roll), math.cos(roll)

    def project(point):
        x, y, z = (a - b for a, b in zip(point, origin))
        forward = x * sh + y * ch
        depth = cp * forward + sp * z
        if depth <= 0:
            raise ValueError("control is on or behind the camera plane")
        right, up = ch * x - sh * y, cp * z - sp * forward
        u = width * cx + focal * (cr * right - sr * up) / depth
        v = height * cy - focal * (sr * right + cr * up) / depth
        return (u, v)

    return project


def measure(spec):
    width, height = spec["size_px"]
    if any(type(v) is not int or v <= 0 for v in (width, height)):
        raise ValueError("size_px must contain positive integer pixel dimensions")
    project = projector(spec["camera"], width, height)
    rows, distances, ids, locations = [], {"fit": [], "check": []}, set(), set()
    for point in spec["controls"]:
        name, role = point["id"], point["role"]
        world = vector(point["xyz_m"], 3)
        if not isinstance(name, str) or not name or name in ids or world in locations:
            raise ValueError(f"empty or duplicated control ID/location: {name!r}")
        if role not in distances:
            raise ValueError(f"{name}: role must be fit or check")
        x, y = vector(point["observed_px"], 2)
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"{name}: observed point outside the reference frame")
        try:
            u, v = project(world)
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
        error_px = math.hypot(u - x, v - y)
        ids.add(name)
        locations.add(world)
        distances[role].append(error_px)
        rows.append(dict(id=name, role=role, projected_px=[round(u, 3), round(v, 3)],
                         delta_px=[round(u - x, 3), round(v - y, 3)],
                         distance_px=round(error_px, 3)))
    if not rows:
        raise ValueError("no observed controls")
    summary = {}
    for role, values in distances.items():
        if values:
            rms = math.sqrt(sum(d * d for d in values) / len(values))
            summary[role] = dict(count=len(values), radial_rms_px=round(rms, 3),
                                 max_px=round(max(values), 3),
                                 max_pct_width=round(100 * max(values) / width, 4))
    budget = spec.get("max_check_px")
    status = "measured" if distances["check"] else "no_independent_check"
    if budget is not None:
        if scalar(budget) < 0:
            raise ValueError("max_check_px must be nonnegative")
        if distances["check"]:
            status = "within_budget" if max(distances["check"]) <= budget else "outside_budget"
    return dict(view=spec["view_id"], size_px=[width, height], status=status,
                max_check_px=budget, summary=summary, controls=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("views", type=Path, nargs="+", help="one registered view per JSON file")
    args = parser.parse_args()
    reports = []
    for file in args.views:
        try:
            report = measure(json.loads(file.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError, TypeError, KeyError) as error:
            report = dict(status="invalid", error=str(error))
        reports.append(dict(input=str(file), **report))
    print(json.dumps(reports, ensure_ascii=False, indent=2))
    return int(any(r["status"] in ("invalid", "outside_budget", "no_independent_check")
                   for r in reports))


if __name__ == "__main__":
    sys.exit(main())
