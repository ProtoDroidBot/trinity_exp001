"""Measure the green exit landmark in native follow captures with standard Python.

Run verify_follow.py <capture directory> [--manifest trajectory.json]. The PNG
search covers the whole image. The camera reference uses the recorded camera,
apertures and landmark dimensions, never the producer's predicted pixel.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path
import struct
import sys
import zlib


def sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def unit(v):
    length = math.sqrt(dot(v, v))
    if length <= 1.e-10:
        raise ValueError("camera has a degenerate basis")
    return tuple(x/length for x in v)


def transfer(p, source, destination):
    return (destination[0]-(p[0]-source[0]), destination[1]+(p[1]-source[1]),
            destination[2]-(p[2]-source[2]))


def project(p, eye, at, up, width, height, fov):
    forward = unit(sub(at, eye))
    right = unit(cross(forward, up))
    camera_up = cross(right, forward)
    d = sub(p, eye)
    z = dot(d, forward)
    if z <= 0:
        raise ValueError("landmark behind reference camera")
    focal = height / (2*math.tan(math.radians(fov)/2))
    return (width/2 + focal*dot(d, right)/z, height/2 - focal*dot(d, camera_up)/z)


def png_rows(path):
    """Read the lossless 8-bit, noninterlaced RGB/RGBA output of Tr2HostBitmap."""
    buf = path.read_bytes()
    if buf[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"not a PNG: {path}")
    pos, compressed = 8, bytearray()
    while pos < len(buf):
        n, tag = struct.unpack_from(">I4s", buf, pos)
        data = buf[pos+8:pos+8+n]
        crc = struct.unpack_from(">I", buf, pos+8+n)[0]
        if crc != zlib.crc32(data, zlib.crc32(tag)):
            raise ValueError(f"bad PNG checksum in {path}")
        pos += n+12
        if tag == b"IHDR":
            width, height, bits, mode, compression, filtering, interlace = struct.unpack(">IIBBBBB", data)
            if bits != 8 or mode not in (2, 6) or compression or filtering or interlace:
                raise ValueError(f"unsupported PNG encoding in {path}")
            channels = 3 if mode == 2 else 4
        elif tag == b"IDAT":
            compressed.extend(data)
        elif tag == b"IEND":
            break
    raw = zlib.decompress(compressed)
    stride = width*channels
    if len(raw) != height*(stride+1):
        raise ValueError(f"unexpected PNG dimensions in {path}")
    yield width, height, channels, sha256(buf).hexdigest()
    prev = bytearray(stride)
    for y in range(height):
        start = y*(stride+1)
        kind = raw[start]
        row = bytearray(raw[start+1:start+1+stride])
        if kind == 1:
            for i in range(channels, stride):
                row[i] = (row[i] + row[i-channels]) & 255
        elif kind == 2:
            row = bytearray((x+y) & 255 for x, y in zip(row, prev))
        elif kind == 3 or kind == 4:
            for i in range(stride):
                a = row[i-channels] if i >= channels else 0
                b = prev[i]
                if kind == 3:
                    value = (a+b)//2
                else:
                    c = prev[i-channels] if i >= channels else 0
                    # Paeth predictor. Repeated neighbors are common in the room.
                    if b == c:
                        value = a
                    elif a == c:
                        value = b
                    else:
                        da, db, dc = abs(b-c), abs(a-c), abs(a+b-2*c)
                        value = a if da <= db and da <= dc else b if db <= dc else c
                row[i] = (row[i]+value) & 255
        elif kind != 0:
            raise ValueError(f"invalid PNG filter in {path}")
        yield row
        prev = row


def find_green(path):
    rows = png_rows(path)
    width, height, ch, digest = next(rows)
    mask = set()
    for y, row in enumerate(rows):
        # A minimum green value and a large color margin exclude the gray ship,
        # the white grid and low-amplitude differences introduced by tonemapping.
        for x, g in enumerate(row[1::ch]):
            i = x*ch
            if g >= 80 and g-row[i] >= 64 and g-row[i+2] >= 64:
                mask.add((x, y))
    total = len(mask)
    if not total:
        return width, height, None, None, 0, 0, digest
    largest = []
    while mask:
        piece = [mask.pop()]
        for x, y in piece:
            for dx, dy in ((0,1), (0,-1), (1,0), (-1,0), (1,1), (-1,1), (1,-1), (-1,-1)):
                q = (x+dx, y+dy)
                if q in mask:
                    mask.remove(q)
                    piece.append(q)
        if len(piece) > len(largest):
            largest = piece
    xs, ys = zip(*largest)
    center = [sum(xs)/len(xs)+0.5, sum(ys)/len(ys)+0.5]
    size = [max(xs)-min(xs)+1, max(ys)-min(ys)+1]
    return width, height, center, size, len(xs), total, digest


def reference(frame, meta):
    pts = meta["apertures"]
    landmark = meta["landmark"]
    x, y, z = landmark["position"]
    sx, sy, sz = landmark["size"]
    p = (x, y, z)
    corners = [(x+i*sx/2, y+j*sy/2, z+k*sz/2) for i, j, k in product((-1, 1), repeat=3)]
    aperture_margin = None
    if frame["cameraSide"] == "A":
        p = transfer(p, pts["B"], pts["A"])
        corners = [transfer(q, pts["B"], pts["A"]) for q in corners]
        # The projected landmark is physically visible from A through the
        # opening only if this ray crosses the disk before reaching the image.
        eye = frame["eye"]
        dz = p[2] - eye[2]
        t = (pts["A"][2]-eye[2])/dz if dz else -1
        if 0 <= t <= 1:
            hit = [eye[i] + t*(p[i]-eye[i]) for i in (0,1)]
            aperture_margin = pts["radius"] - math.dist(hit, pts["A"][:2])
    args = (frame["eye"], frame["at"], frame["up"], meta["width"], meta["height"], meta["verticalFovDegrees"])
    center = project(p, *args)
    xcorners, ycorners = zip(*(project(q, *args) for q in corners))
    return center, [max(xcorners)-min(xcorners), max(ycorners)-min(ycorners)], aperture_margin


def verify(root, meta, workers):
    data = meta["frames"]
    files = [(root / f["filename"]).resolve() for f in data]
    if len(set(files)) != len(files) or any(not p.is_relative_to(root.resolve()) for p in files):
        raise ValueError("frame filenames must be unique and inside the capture directory")
    if len(data) < 7:
        raise ValueError("sequence too short to verify both sides")
    if workers == 1:
        images = list(map(find_green, files))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            images = list(pool.map(find_green, files))

    limits = dict(centerErrorPx=1.5, sizeErrorPx=2.0, stepResidualPx=1.8,
                  minimumGreenPixels=4, minimumComponentFraction=0.95,
                  maxSizeStepResidualPx=2.0)
    checks, records = {}, []
    checks["dimensions"] = all(im[:2] == (meta["width"], meta["height"]) for im in images)
    checks["frameOrder"] = all(f["index"] == i for i, f in enumerate(data))
    checks["frameCadence"] = all(abs((b["t"]-a["t"])*meta["fps"]-1) < 0.002 for a,b in zip(data, data[1:]))
    checks["validSides"] = all(f[k] in ("A","B") for f in data for k in ("cameraSide","shipSide"))
    last = None
    for frame, (_, _, measured, measured_size, n, total, digest) in zip(data, images):
        expected, size, margin = reference(frame, meta)
        r = {k:frame[k] for k in ("index", "t", "filename", "shipSide", "cameraSide")}
        r.update(sha256=digest, expected=list(expected), measured=measured, expectedSize=size, measuredSize=measured_size,
                 greenPixels=n, allGreenPixels=total, errorPixels=None, sizeErrorPixels=None,
                 stepResidualPixels=None, sizeStepResidualPixels=None, entryRayClearance=margin)
        if measured:
            r["errorPixels"] = math.dist(expected, measured)
            r["sizeErrorPixels"] = max(abs(a-b) for a,b in zip(size, measured_size))
        if last and measured and last["measured"]:
            r["stepResidualPixels"] = math.dist(sub(measured,last["measured"]), sub(expected,last["expected"]))
            delta = sub(sub(measured_size,last["measuredSize"]), sub(size,last["expectedSize"]))
            r["sizeStepResidualPixels"] = max(map(abs,delta))
        records.append(r)
        last = r
    checks["oneVisibleLandmarkInEveryFrame"] = all(r["greenPixels"] >= limits["minimumGreenPixels"] and
        r["greenPixels"] >= r["allGreenPixels"]*limits["minimumComponentFraction"] for r in records)
    linked = [r for r in records if r["cameraSide"] == "A"]
    checks["linkedSightlinesPassThroughEntry"] = bool(linked) and all(r["entryRayClearance"] is not None and
        r["entryRayClearance"] >= -1.e-5 for r in linked)
    maxima = {}
    for key, limit, field in (("errorPixels", "centerErrorPx", "maxErrorPixels"), ("sizeErrorPixels", "sizeErrorPx", "maxSizeErrorPixels"),
                             ("stepResidualPixels", "stepResidualPx", "maxStepResidualPixels"),
                             ("sizeStepResidualPixels", "maxSizeStepResidualPx", "maxSizeStepResidualPixels")):
        vals = [r[key] for r in records if r[key] is not None]
        maxima[field] = max(vals) if vals else None
        checks[key] = bool(vals) and maxima[field] <= limits[limit]

    apertures = meta["apertures"]
    summaries = {}
    for who, point in (("ship", "ship"), ("camera", "eye")):
        side = who+"Side"
        flips = [i for i in range(1, len(data)) if data[i][side] != data[i-1][side]]
        key = who+"Crossing"
        # Independently compare the physical coordinate jump with the continuous
        # trajectory obtained by unfolding the destination position into A's space.
        unfolded = [transfer(f[point], apertures["B"], apertures["A"]) if f[side]=="B" else f[point] for f in data]
        checks[key+"Brackets"] = False
        checks[key+"Trajectory"] = False
        if len(flips) != 1 or not 2 <= flips[0] < len(data)-2:
            summaries[key] = {"observedTransitions": flips}
            continue
        j = flips[0]
        announced = meta[key]
        checks[key+"Brackets"] = (data[j-1][side]=="A" and data[j][side]=="B" and
                                   announced["beforeFrame"]==j-1 and announced["afterFrame"]==j)
        local_jump = math.dist(unfolded[j-1], unfolded[j])
        neighbor = max(math.dist(unfolded[j-2],unfolded[j-1]), math.dist(unfolded[j],unfolded[j+1]))
        world_jump = math.dist(data[j-1][point], data[j][point])
        before_z = unfolded[j-1][2] - apertures["A"][2]
        after_z = unfolded[j][2] - apertures["A"][2]
        checks[key+"Trajectory"] = (world_jump > .5*math.dist(apertures["A"],apertures["B"]) and
                                    before_z >= -1.e-4 and after_z <= 1.e-4 and local_jump <= 2*neighbor+1.e-4)
        summaries[key] = dict(beforeFrame=j-1, afterFrame=j, beforeTime=data[j-1]["t"], afterTime=data[j]["t"],
                              rawJump=world_jump, unfoldedStep=local_jump, neighboringStep=neighbor,
                              measuredStepPixels=math.dist(records[j]["measured"],records[j-1]["measured"])
                                  if records[j]["measured"] and records[j-1]["measured"] else None,
                              expectedStepPixels=math.dist(records[j]["expected"],records[j-1]["expected"]),
                              stepResidualPixels=records[j]["stepResidualPixels"], sizeStepResidualPixels=records[j]["sizeStepResidualPixels"])
    checks["cameraFollowsShipAcross"] = any(f["cameraSide"]=="A" and f["shipSide"]=="B" for f in data)
    return dict(passed=all(checks.values()), frameCount=len(records), linkedFrames=len(linked),
                directFrames=len(records)-len(linked), checks=checks, limits=limits,
                **maxima, **summaries, frames=records)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture_directory", type=Path)
    p.add_argument("--manifest", default="trajectory.json")
    p.add_argument("--report", default="verification.json")
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    root = args.capture_directory
    manifest_bytes = (root / args.manifest).read_bytes()
    report = verify(root, json.loads(manifest_bytes.decode("utf-8-sig")), args.workers)
    report["trajectorySha256"] = sha256(manifest_bytes).hexdigest()
    dest = root / args.report
    dest.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(f"{len(report['frames'])} frames; max center error {report['maxErrorPixels']} pixels; {dest}")
    for key, result in report["checks"].items():
        if not result:
            print(f"FAILED {key}", file=sys.stderr)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
