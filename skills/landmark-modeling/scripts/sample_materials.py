"""Compare named RGB patches across a reference and aligned renders. Requires Pillow."""
import argparse
import json
import sys
from pathlib import Path
from PIL import Image, ImageOps, ImageStat


def sample(path, size, patches, radius):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
    # The crop to the lens/shift of the reference must already have been made.
    # Allow one pixel of crop rounding at the smaller sampling resolution.
    w, h = size
    iw, ih = image.size
    if abs(iw * h - ih * w) > max(w, h, iw, ih):
        raise ValueError(f"{path}: aspect ratio differs from reference; align/crop first")
    frame = image.resize(size, Image.Resampling.BICUBIC)
    result = {}
    for name, (x, y) in patches.items():
        if any(type(v) is not int for v in (x, y)):
            raise ValueError(f"{name}: sample centres must be integer native pixels")
        if not (radius <= x < w - radius and radius <= y < h - radius):
            raise ValueError(f"{name}: patch outside reference frame")
        patch = frame.crop((x - radius, y - radius, x + radius + 1, y + radius + 1))
        result[name] = ImageStat.Stat(patch).median
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", type=Path, help="native size, patch radius and named centres")
    parser.add_argument("photo", type=Path, help="display-oriented original reference")
    parser.add_argument("renders", type=Path, nargs="+", help="aligned renders without captions")
    args = parser.parse_args()
    try:
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        w, h = spec["size_px"]
        patches, radius = spec["centres_px"], spec["radius_px"]
        if (any(type(n) is not int or n <= 0 for n in (w, h)) or
                type(radius) is not int or radius < 0 or not isinstance(patches, dict) or not patches):
            raise ValueError("invalid native dimensions, radius or patch table")
        with Image.open(args.photo) as photo:
            if ImageOps.exif_transpose(photo).size != (w, h):
                raise ValueError("size_px must match the oriented original photograph")
        reference = sample(args.photo, (w, h), patches, radius)
        reports = []
        for path in args.renders:
            measured = sample(path, (w, h), patches, radius)
            delta = {k: [a - b for a, b in zip(rgb, reference[k])] for k, rgb in measured.items()}
            reports.append(dict(render=str(path), median_rgb=measured, delta_rgb=delta))
        print(json.dumps(dict(photo=str(args.photo), reference=reference, renders=reports),
                         ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    sys.exit(main())
