"""Check clear openings and sight lines against exported triangulated, metre-scale Z-up OBJ meshes."""
import argparse
import json
import math
import sys
from pathlib import Path


def vec(values):
    if len(values) != 3 or any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
        raise ValueError("expected three finite metre coordinates")
    return tuple(values)


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return (y*w - z*v, z*u - x*w, x*v - y*u)


def bounds(points):
    return tuple((min(axis), max(axis)) for axis in zip(*points))


def read_mesh(path):
    vertices, triangles = [], []
    name = path.stem
    with path.open(encoding="utf-8-sig") as stream:
        for n, line in enumerate(stream, 1):
            fields = line.partition("#")[0].split()
            if not fields:
                continue
            tag, args = fields[0], fields[1:]
            if tag == "v":
                vertices.append(vec(tuple(map(float, args[:3]))))
            elif tag == "o":
                name = " ".join(args)
            elif tag == "f":
                if len(args) != 3:
                    raise ValueError(f"{path}:{n}: triangulate before checking the export")
                points = []
                for item in args:
                    raw = int(item.split("/")[0])
                    index = raw - 1 if raw > 0 else len(vertices) + raw
                    if raw == 0 or not 0 <= index < len(vertices):
                        raise ValueError(f"{path}:{n}: invalid OBJ vertex {raw}")
                    points.append(vertices[index])
                if not any(cross(sub(points[1], points[0]), sub(points[2], points[0]))):
                    raise ValueError(f"{path}:{n}: zero-area face")
                triangles.append((name, points, bounds(points)))
    if not triangles:
        raise ValueError(f"{path}: no triangle faces")
    return triangles


def candidates(mesh, box):
    for name, points, span in mesh:
        if all(hi >= lo2 and lo <= hi2 for (lo, hi), (lo2, hi2) in zip(span, box)):
            yield name, points


def ray_distance(start, direction, points):
    # Two-sided Möller–Trumbore, including panel edges.
    a, b, c = points
    ab, ac = sub(b, a), sub(c, a)
    h = cross(direction, ac)
    det = dot(ab, h)
    if abs(det) <= 1e-12 * math.sqrt(dot(ab, ab) * dot(ac, ac)):
        return None
    offset = sub(start, a)
    u = dot(offset, h) / det
    q = cross(offset, ab)
    v = dot(direction, q) / det
    if min(u, v) < -1e-10 or u + v > 1 + 1e-10:
        return None
    return dot(ac, q) / det


def inspect_ray(probe, mesh):
    start, end = vec(probe["from_m"]), vec(probe["to_m"])
    length = math.dist(start, end)
    if length <= 0:
        raise ValueError("ray endpoints coincide")
    direction = tuple(t / length for t in sub(end, start))
    distances = {}
    for name, points in candidates(mesh, bounds([start, end])):
        d = ray_distance(start, direction, points)
        if d is not None and 0 <= d <= length:
            distances.setdefault(name, []).append(d)
    hits = []
    for name, ds in distances.items():
        previous = None
        for d in sorted(ds):
            if previous is None or d - previous > 1e-7:
                hits.append((d, name))
                previous = d
    hits.sort()
    expected = probe["expect"]
    if not isinstance(expected, list):
        raise ValueError("ray expect must be a list")
    passed = len(expected) == len(hits)
    for i, event in enumerate(expected):
        lo, hi = event["distance_m"]
        if not 0 <= lo <= hi <= length or not event["object"]:
            raise ValueError("invalid expected object or distance interval")
        if i < len(hits):
            d, name = hits[i]
            passed = passed and name == event["object"] and lo <= d <= hi
    return dict(id=probe["id"], passed=passed,
                hits=[dict(object=name, distance_m=round(d, 6)) for d, name in hits])


def touches_box(points, half):
    # Clip the triangle to all six half-spaces. This also finds an entire thin
    # trim piece inside the opening, between sample rays.
    polygon = points
    for axis in range(3):
        for sign in (-1, 1):
            clipped = []
            a = polygon[-1]
            da = half[axis] - sign * a[axis]
            for b in polygon:
                db = half[axis] - sign * b[axis]
                if (da < 0) != (db < 0):
                    t = da / (da - db)
                    clipped.append(tuple(x + t*(y-x) for x, y in zip(a, b)))
                if db >= 0:
                    clipped.append(b)
                a, da = b, db
            if not clipped:
                return False
            polygon = clipped
    return True


def inspect_clearance(probe, mesh):
    centre = vec(probe["centre_m"])
    width, depth, height = vec(probe["size_m"])
    heading = math.radians(probe["heading_deg"])
    if not math.isfinite(heading) or min(width, depth, height) <= 0:
        raise ValueError("invalid clearance heading or dimensions")
    s, c = math.sin(heading), math.cos(heading)
    half = (width/2, depth/2, height/2)
    world_half = (abs(c)*half[0] + abs(s)*half[1], abs(s)*half[0] + abs(c)*half[1], half[2])
    box = [(v-r, v+r) for v, r in zip(centre, world_half)]
    counts = {}
    for name, points in candidates(mesh, box):
        local = []
        for point in points:
            x, y, z = sub(point, centre)
            local.append((c*x - s*y, s*x + c*y, z))
        if touches_box(local, half):
            counts[name] = counts.get(name, 0) + 1
    return dict(id=probe["id"], passed=not counts, intersecting_triangles=counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path)
    parser.add_argument("meshes", type=Path, nargs="+", help="OBJ files already in a shared frame")
    args = parser.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        mesh = [t for file in args.meshes for t in read_mesh(file)]
        rays = [inspect_ray(p, mesh) for p in spec.get("rays", [])]
        clearances = [inspect_clearance(p, mesh) for p in spec.get("clearances", [])]
        probes = rays + clearances
        if not probes or len({row["id"] for row in probes}) != len(probes):
            raise ValueError("provide at least one probe and distinct probe IDs")
        print(json.dumps(dict(rays=rays, clearances=clearances), ensure_ascii=False, indent=2))
        return int(any(not p["passed"] for p in probes))
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    sys.exit(main())
