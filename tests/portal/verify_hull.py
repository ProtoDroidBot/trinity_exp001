"""Compare native shots with otherwise identical frames in which only the hull is hidden."""
import argparse
import json
from itertools import product
from pathlib import Path

from verify_follow import png_rows, project, transfer


def check_frame(root, meta, index):
    pose = meta["frames"][index]
    a = png_rows(root / pose["filename"])
    b = png_rows(root / "controls" / f"frame-{index:04d}-no-ship.png")
    w, h, channels = next(a)[:3]
    if next(b)[:3] != (w, h, channels):
        raise ValueError("Mismatched hull control dimensions")
    center = pose["ship"]
    if pose["cameraSide"] != pose["shipSide"]:
        ends = meta["apertures"]
        center = transfer(center, ends[pose["shipSide"]], ends[pose["cameraSide"]])
    # Capture normalizes the actual bounding box to 1.82 on its longest axis.
    # This cube encloses all orientations of the centered hull (sqrt(3)*0.91).
    projected = [project([center[i]+offset[i] for i in range(3)], pose["eye"], pose["at"],
                         pose["up"], w, h, meta["verticalFovDegrees"])
                 for offset in product((-1.6, 1.6), repeat=3)]
    xs, ys = zip(*projected)
    bound = min(xs)-2, min(ys)-2, max(xs)+2, max(ys)+2
    n = outside = 0
    x0, y0, x1, y1 = w, h, -1, -1
    for y, (on, off) in enumerate(zip(a, b, strict=True)):
        if on == off:
            continue
        for x, k in enumerate(range(0, len(on), channels)):
            if max(abs(on[k+c]-off[k+c]) for c in (0, 1, 2)) <= 18:
                continue
            n += 1
            outside += not (bound[0] <= x+.5 <= bound[2] and bound[1] <= y+.5 <= bound[3])
            x0, y0, x1, y1 = min(x0,x), min(y0,y), max(x1,x), max(y1,y)
    return dict(index=index, shipSide=pose["shipSide"], cameraSide=pose["cameraSide"],
                changedPixels=n, changedOutsideProjectedHull=outside,
                changedBounds=[x0,y0,x1,y1] if n else None,
                passed=n >= 40 and outside == 0)


def verify(root):
    meta = json.loads((root / "trajectory.json").read_text(encoding="utf-8"))
    s, c = (meta[key] for key in ("shipCrossing", "cameraCrossing"))
    indices = sorted({0, s["beforeFrame"], s["afterFrame"], (s["afterFrame"]+c["beforeFrame"])//2,
                      c["beforeFrame"], c["afterFrame"], len(meta["frames"])-1})
    records = [check_frame(root, meta, i) for i in indices]
    report = dict(passed=all(r["passed"] for r in records), frames=records)
    (root / "hull-visibility.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Hull-visible pixel counts:", [(r["index"], r["changedPixels"]) for r in records])
    return report["passed"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    raise SystemExit(0 if verify(parser.parse_args().capture) else 1)
