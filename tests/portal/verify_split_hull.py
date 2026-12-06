"""Verify the actual hull silhouettes against full, unclipped native control renders."""
import argparse
import json
import math
from pathlib import Path

from verify_follow import png_rows

try:
    from PIL import Image, ImageChops
except ImportError:
    Image = None


def visible_pixels(on, off, threshold=18):
    # The control differs only by the displayed hull(s). Search the whole
    # image, including any unexpected second ship or incorrectly aligned copy.
    if Image:
        with Image.open(on) as image, Image.open(off) as blank:
            if image.size != blank.size:
                raise ValueError("Mismatched capture dimensions")
            diff = ImageChops.difference(image.convert("RGB"), blank.convert("RGB"))
            r, g, b = diff.split()
            data = ImageChops.lighter(ImageChops.lighter(r, g), b).tobytes()
            return {i for i, v in enumerate(data) if v > threshold}
    a, b = png_rows(on), png_rows(off)
    w,h,c = next(a)[:3]
    if next(b)[:3] != (w,h,c):
        raise ValueError("Mismatched capture dimensions")
    out = set()
    for y, (row, bg) in enumerate(zip(a, b, strict=True)):
        if row != bg:
            out.update(y*w+x for x, i in enumerate(range(0, len(row), c))
                       if any(abs(row[i+k]-bg[i+k]) > threshold for k in range(3)))
    return out


def expanded(points, width):
    # The fixture is well inside the frame. Guard the image sides nonetheless.
    return {p + dx + dy*width for p in points for dy in (-1,0,1) for dx in (-1,0,1)
            if 0 <= (p % width)+dx < width}


def movie_overlap(meta):
    """Select frames independently of the renderer's split-active flag.

    This chase has one authorized ship and its entire section clears the rim.
    Project its *oriented* native bounding box onto the plane normal.
    """
    lo,hi=meta["hull"]["nativeBounds"]
    scale=meta["hull"]["scale"]
    local=[scale*(high-low)/2 for low, high in zip(lo, hi)]
    found=set()
    for f in meta["frames"]:
        p=f["ship"]
        plane=meta["apertures"][f["shipSide"]]
        x,y,z,w=f["rotation"]
        # Z row of the local-to-world quaternion rotation.
        normal=(2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y))
        radius=sum(abs(n*s) for n,s in zip(normal,local))
        if abs(p[2]-plane[2])<radius and math.hypot(p[0]-plane[0],p[1]-plane[1])+max(local)<meta["apertures"]["radius"]:
            found.add(f["index"])
    return found


def compare(mask, target, width):
    common = mask & target
    return dict(pixels=len(mask), referencePixels=len(target), missed=len(target-mask),
                extra=len(mask-target), iou=len(common)/max(1,len(mask | target)),
                interiorMissing=len(target-expanded(mask,width)),
                distantExtra=len(mask-expanded(target,width)))


def assertions(records, width):
    frame = [r for r in records if r["kind"]=="frame"]
    fine = sorted([r for r in records if r["kind"]=="center"], key=lambda r:r["t"])
    if not frame or len(fine) < 2:
        raise ValueError("No overlap frames or sub-frame crossing brackets")
    changes = [(x,y) for x,y in zip(fine,fine[1:]) if x["shipSide"] != y["shipSide"]]
    if len(changes)!=1:
        raise ValueError("Center controls do not bracket a single native side change")
    a,b = changes[0]
    dt = b["t"]-a["t"]
    actual = compare(a["_beauty"],b["_beauty"],width)
    ref = compare(a["_ref"],b["_ref"],width)
    handoff = dict(before=a["key"], after=b["key"], seconds=dt,
                   actualAdjacentIoU=actual["iou"], referenceAdjacentIoU=ref["iou"],
                   beforePixels=actual["pixels"], afterPixels=actual["referencePixels"])
    checks = {
        "referenceShowsShip": all(r["beauty"]["referencePixels"]>=300 for r in records),
        "shipInFinalImageMatchesUncutShape": all(r["beauty"]["iou"]>=.985 and
            r["beauty"]["interiorMissing"]<=2 and r["beauty"]["distantExtra"]<=2 for r in records),
        "isolatedHalvesReconstructWholeHull": all(r["isolatedUnion"]["iou"]>=.995 and
            r["isolatedUnion"]["interiorMissing"]<=2 and r["isolatedUnion"]["distantExtra"]<=2 for r in records),
        "sourceAndExitAreEachClipped": all(any(40 < r[name] < .96*r["beauty"]["referencePixels"]
            for r in records) for name in ("isolatedSourcePixels","isolatedExitPixels")),
        "bothSidesContributeToFinalPicture": all(any(r[name]>=40 for r in records) for name
            in ("visibleOnlyWithSource","visibleOnlyWithExit")),
        "nativeCenterBracket": 0 < dt <= .001001 and a["cameraSide"]==b["cameraSide"]=="A",
        "noJumpAtShipCenter": actual["iou"]>=.985 and abs(actual["iou"]-ref["iou"])<=.01,
    }
    return checks, handoff


def verify(folder, legacy=None):
    meta=json.loads((folder/"trajectory.json").read_text(encoding="utf-8"))
    width=meta["width"]
    records=[]
    old_meta=json.loads((legacy/"trajectory.json").read_text(encoding="utf-8")) if legacy else None
    for s in meta["splitControls"]:
        paths={k:folder/v for k,v in s["images"].items()}
        def mask(on,off):
            return visible_pixels(paths[on],paths[off])
        beauty=mask("beauty","noHull")
        target=mask("referenceFull","referenceEmpty")
        first=mask("isolatedA","referenceEmpty")
        second=mask("isolatedB","isolatedEmptyB")
        # Excluding one copy establishes that both actual draws contribute to
        # the production scene. Projected silhouettes of the halves can overlap.
        r={k:s[k] for k in ("key","kind","t","index","shipSide","cameraSide")}
        r.update(beauty=compare(beauty,target,width),isolatedUnion=compare(first|second,target,width),
                 isolatedSourcePixels=len(first),isolatedExitPixels=len(second),
                 visibleOnlyWithSource=len(beauty-mask("destOnly","noHull")),
                 visibleOnlyWithExit=len(beauty-mask("sourceOnly","noHull")),
                 _beauty=beauty,_ref=target)
        if old_meta and r["kind"]=="frame":
            n=r["index"]
            old=old_meta["frames"][n]
            new=meta["frames"][n]
            if any(math.dist(old[k],new[k])>1.e-7 for k in ("eye","ship","rotation","at","up")):
                raise ValueError("Legacy control uses a different camera or ship pose")
            off=legacy/"controls"/f"frame-{n:04d}-no-ship.png"
            if off.is_file():
                r["previousWholeMesh"]=compare(visible_pixels(legacy/old["filename"],off),target,width)
        records.append(r)
    checks,handoff=assertions(records,width)
    expected=movie_overlap(meta)
    checked={r["index"] for r in records if r["kind"]=="frame"}
    checks["allOverlappingMovieFramesMeasured"]=bool(expected) and checked==expected
    for r in records:
        del r["_beauty"],r["_ref"]
    report=dict(passed=all(checks.values()), checks=checks, centerHandoff=handoff,
                expectedMovieFrames=sorted(expected),
                minBeautyIoU=min(r["beauty"]["iou"] for r in records),
                minIsolatedUnionIoU=min(r["isolatedUnion"]["iou"] for r in records),
                samples=records)
    (folder/"split-silhouette.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(f"Native silhouette checks: {len(records)} samples, minimum IoU {report['minBeautyIoU']:.5f}")
    for k,v in checks.items():
        if not v:
            print("FAILED",k)
    return report["passed"]


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    parser.add_argument("--legacy",type=Path,help="Optional previous capture with matching hull-hidden controls")
    args=parser.parse_args()
    raise SystemExit(0 if verify(args.folder,args.legacy) else 1)
