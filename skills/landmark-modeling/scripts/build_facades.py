"""Build measured planar façade sections as metre-scale, Z-up Wavefront OBJ files."""
import argparse
import json
import math
import re
import sys
import tempfile
from pathlib import Path


def token(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError(f"expected an ASCII identifier, got {value!r}")
    return value


def number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError(f"expected a finite number in metres, got {value!r}")
    return float(value)


def pair(values):
    a, b = values
    return number(a), number(b)


def interval(values, lower, upper):
    a, b = pair(values)
    # A surveyed diagonal may differ from its tabulated length by round-off.
    if abs(a - lower) < 1e-8:
        a = lower
    if abs(b - upper) < 1e-8:
        b = upper
    if not lower <= a < b <= upper:
        raise ValueError(f"span {values} does not fit between {lower} and {upper}")
    return a, b


class Obj:
    def __init__(self):
        self.vertices = {}
        self.uvs = {}
        self.groups = {}

    def quad(self, group, xyz, uv):
        corners = []
        for p, tex in zip(xyz, uv):
            vertex = self.vertices.setdefault(p, len(self.vertices) + 1)
            mapped = self.uvs.setdefault(tex, len(self.uvs) + 1)
            corners.append(f"{vertex}/{mapped}")
        a, b, c, d = corners
        self.groups.setdefault(group, []).extend((f"f {a} {b} {c}", f"f {a} {c} {d}"))

    def lines(self):
        yield "# Metres, right-handed Z-up. Object names identify surfaces for material assignment."
        for xyz in self.vertices:
            yield "v " + " ".join(format(n, ".15g") for n in xyz)
        for uv in self.uvs:
            yield "vt " + " ".join(format(n, ".15g") for n in uv)
        for (section, surface), triangles in self.groups.items():
            yield f"o {section}.{surface}"
            yield f"usemtl {surface}"
            yield from triangles


def build_section(mesh, spec):
    section = token(spec["id"])
    ax, ay = pair(spec["start_xy_m"])
    bx, by = pair(spec["end_xy_m"])
    length = math.hypot(bx - ax, by - ay)
    bottom, top = pair(spec["z_m"])
    depth = number(spec["thickness_m"])
    if length <= 0 or top <= bottom or depth <= 0:
        raise ValueError(f"{section}: wall needs a positive length, height and thickness")
    tx, ty = (bx - ax) / length, (by - ay) / length
    wall, trim = token(spec["wall_slot"]), token(spec["reveal_slot"])

    def emit(slot, points, uv_axes):
        xyz = [(ax + s * tx - d * ty, ay + s * ty + d * tx, z) for s, d, z in points]
        uv = [(p[uv_axes[0]], p[uv_axes[1]]) for p in points]
        mesh.quad((section, slot), xyz, uv)

    def face(slot, x0, x1, z0, z1, d, reverse=False):
        pts = [(x0, d, z0), (x1, d, z0), (x1, d, z1), (x0, d, z1)]
        emit(slot, list(reversed(pts)) if reverse else pts, (0, 2))

    # Keep measured stations and floor levels. A window group expands only over
    # the explicitly supplied spans and levels; leftover wall stays solid.
    xs, zs = {0.0, length}, {bottom, top}
    openings = []
    group_names = set()
    for row in spec.get("openings", []):
        name, kind = token(row["id"]), row["kind"]
        if name in group_names:
            raise ValueError(f"{section}: duplicate opening group {name}")
        group_names.add(name)
        if kind not in ("window", "passage", "recess"):
            raise ValueError(f"{section}/{name}: unknown opening kind {kind!r}")
        if not isinstance(row["basis"], str) or not row["basis"].strip():
            raise ValueError(f"{section}/{name}: give the basis for this opening")
        inset, surface = depth, None
        if kind == "passage":
            if "inset_m" in row or "surface_slot" in row:
                raise ValueError(f"{section}/{name}: a through-passage has no backing or inset")
        else:
            inset, surface = number(row["inset_m"]), token(row["surface_slot"])
            if not 0 <= inset <= depth or (kind == "recess" and not 0 < inset < depth):
                raise ValueError(f"{section}/{name}: inset outside wall thickness")
        spans = [interval(span, 0, length) for span in row["spans_m"]]
        levels = [interval(level, bottom, top) for level in row["levels_m"]]
        if not spans or not levels:
            raise ValueError(f"{section}/{name}: missing widths or levels")
        for x0, x1 in spans:
            xs.update((x0, x1))
            for z0, z1 in levels:
                zs.update((z0, z1))
                openings.append((x0, x1, z0, z1, kind, inset, surface, name))

    xs, zs = sorted(xs), sorted(zs)
    xi = {x: i for i, x in enumerate(xs)}
    zi = {z: i for i, z in enumerate(zs)}
    cells = {}
    for x0, x1, z0, z1, kind, inset, surface, name in openings:
        for i in range(xi[x0], xi[x1]):
            for j in range(zi[z0], zi[z1]):
                if (i, j) in cells:
                    raise ValueError(f"{section}/{name}: overlapping openings at {(xs[i], zs[j])}")
                cells[i, j] = (inset, surface) if kind == "recess" else (depth, None)
        if kind == "window":
            face(surface, x0, x1, z0, z1, inset)

    def start_depth(i, j):
        if 0 <= i < len(xs) - 1 and 0 <= j < len(zs) - 1:
            return cells.get((i, j), (0.0, wall))[0]
        return depth

    for i, (x0, x1) in enumerate(zip(xs, xs[1:])):
        for j, (z0, z1) in enumerate(zip(zs, zs[1:])):
            front, slot = cells.get((i, j), (0.0, wall))
            if front == depth:
                continue
            face(slot, x0, x1, z0, z1, front)
            face(wall, x0, x1, z0, z1, depth, reverse=True)
            # Emit only the exposed depth difference along each shared edge.
            for dx, dz in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                end = start_depth(i + dx, j + dz)
                if end <= front:
                    continue
                if dx:
                    x = x1 if dx == 1 else x0
                    strip = [(x, front, z0), (x, end, z0), (x, end, z1), (x, front, z1)]
                    axes = (1, 2)
                else:
                    z = z1 if dz == 1 else z0
                    strip = [(x0, front, z), (x1, front, z), (x1, end, z), (x0, end, z)]
                    axes = (0, 1)
                emit(trim, strip if dx + dz == 1 else list(reversed(strip)), axes)


def build(file):
    data = json.loads(file.read_text(encoding="utf-8-sig"))
    mesh, seen = Obj(), set()
    for section in data["sections"]:
        name = token(section["id"])
        if name in seen:
            raise ValueError(f"duplicate section {name}")
        seen.add(name)
        build_section(mesh, section)
    if not mesh.groups:
        raise ValueError("empty façade")
    return mesh


def publish(mesh, dest):
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", newline="\n",
                                         dir=dest.parent, delete=False) as stream:
            tmp = Path(stream.name)
            for line in mesh.lines():
                stream.write(line + "\n")
        tmp.replace(dest)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipes", type=Path, nargs="+", help="one JSON recipe per building")
    parser.add_argument("--out-dir", type=Path, required=True, help="generated OBJ directory")
    args = parser.parse_args()
    if len({p.stem.casefold() for p in args.recipes}) != len(args.recipes):
        parser.error("input filenames must have distinct stems")
    if any(p.suffix.lower() != ".json" for p in args.recipes):
        parser.error("expected .json inputs")
    args.out_dir.mkdir(exist_ok=True, parents=True)
    results = []
    for recipe in args.recipes:
        try:
            mesh = build(recipe)
            output = args.out_dir / (recipe.stem + ".obj")
            publish(mesh, output)
            results.append(dict(input=str(recipe), output=str(output),
                                triangles=sum(map(len, mesh.groups.values()))))
        except (OSError, ValueError, TypeError, KeyError) as error:
            results.append(dict(input=str(recipe), error=str(error)))
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return int(any("error" in item for item in results))


if __name__ == "__main__":
    sys.exit(main())
