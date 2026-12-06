"""Compare two real follow captures on matching timestamps and camera/ship poses.

Run with the same Pillow/PyAV environment as encode_follow.py. The top row shows
complete source images. The bottom row enlarges the same ship region on each side.
"""

import argparse
import json
import math
import tempfile
from fractions import Fraction
from pathlib import Path

import av
from PIL import Image, ImageChops, ImageDraw, ImageStat
from encode_follow import face


def vec_sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def unit(v):
    k = math.sqrt(dot(v, v))
    return tuple(x / k for x in v)


def crop_box(frame, meta):
    # Transform into the observer's world before projecting. The recorded
    # sourceShip already unfolds a crossing back onto A for the chase camera.
    loc = frame["sourceShip"] if frame["cameraSide"] == "A" else frame["ship"]
    forward = unit(vec_sub(frame["at"], frame["eye"]))
    right = unit(cross(forward, frame["up"]))
    up = unit(cross(right, forward))
    d = vec_sub(loc, frame["eye"])
    depth = dot(d, forward)
    if depth <= 0:
        raise ValueError("Ship origin is behind the comparison camera")
    w, h = meta["width"], meta["height"]
    focal = h / (2 * math.tan(math.radians(meta["verticalFovDegrees"]) / 2))
    x = w / 2 + focal * dot(d, right) / depth
    y = h / 2 - focal * dot(d, up) / depth
    # Preserve native pixel geometry inside a generous crop around the sampled ship.
    sw, sh = min(w, 178), min(h, 88)
    x0 = max(0, min(w - sw, round(x - sw / 2)))
    y0 = max(0, min(h - sh, round(y - sh / 2)))
    return (x0, y0, x0 + sw, y0 + sh)


def compare(before, after, out, first=None, last=None):
    old = json.loads((before / "trajectory.json").read_text(encoding="utf-8-sig"))
    new = json.loads((after / "trajectory.json").read_text(encoding="utf-8-sig"))
    for key in ("width", "height", "fps", "verticalFovDegrees", "shipCrossing"):
        if old[key] != new[key]:
            raise ValueError(f"Mismatched capture setting {key}")
    for j, (a, b) in enumerate(zip(old["frames"], new["frames"], strict=True)):
        for key in ("index", "t", "shipSide", "cameraSide"):
            if a[key] != b[key]:
                raise ValueError(f"Frame {j} differs for {key}")
        for key in ("eye", "at", "up", "ship"):
            if math.dist(a[key], b[key]) > 1e-6:
                raise ValueError(f"Frame {j} differs for {key}")
    k = new["shipCrossing"]["afterFrame"]
    first = max(0, k - 7) if first is None else first
    last = min(len(new["frames"]) - 1, k + 11) if last is None else last
    if not 0 <= first < last < len(new["frames"]):
        raise ValueError("Invalid frame interval")
    indices = list(range(first, last + 1))
    # 10 fps from 30 fps input presents each unique sample three times longer.
    fps = Fraction(int(new["fps"]), 3)
    if fps.denominator != 1 or not 1 <= fps <= 30:
        raise ValueError("Unsupported comparison frame rate")
    hold = max(1, round(float(fps) * 0.4))
    sequence = [first] * hold + indices + [last] * hold
    out.mkdir(parents=True, exist_ok=True)
    if out.resolve() in (before.resolve(), after.resolve()):
        raise ValueError("Choose an independent output directory")
    panel = 480
    scene_h = round(panel * new["height"] / new["width"])
    detail_h = round(panel * 88 / 178)
    size = (panel * 2 + 4, 66 + scene_h + 26 + detail_h + 41)
    size = (size[0], size[1] + size[1] % 2)
    fontTitle = face(22, True)
    fontSmall = face(14, True)
    fontFoot = face(15)
    cache = {}
    stats = []
    for i in indices:
        frame = new["frames"][i]
        canvas = Image.new("RGB", size, "#101824")
        d = ImageDraw.Draw(canvas)
        box = crop_box(frame, new)
        stem = f"frame-{i:04d}.png"
        raws = []
        for origin in (before, after):
            with Image.open(origin / "frames" / stem) as image:
                if image.size != (new["width"], new["height"]):
                    raise ValueError(f"Wrong native frame size {origin}/{stem}")
                raws.append(image.convert("RGB"))
        for side, (raw, title, desc, accent) in enumerate(
            zip(
                raws,
                ("BEFORE", "AFTER"),
                (
                    "Whole hull moves when its center crosses",
                    "Hull is clipped at both portal openings",
                ),
                ("#e5b27c", "#83d3db"),
            )
        ):
            x = side * (panel + 4)
            d.text((x + 13, 4), title, font=fontTitle, fill=accent)
            d.text((x + 14, 35), desc, font=fontFoot, fill="#ecf2f5")
            canvas.paste(
                raw.resize((panel, scene_h), Image.Resampling.LANCZOS), (x, 66)
            )
            d.text(
                (x + 14, 66 + scene_h + 3), "SHIP DETAIL", font=fontSmall, fill=accent
            )
            canvas.paste(
                raw.crop(box).resize((panel, detail_h), Image.Resampling.NEAREST),
                (x, 66 + scene_h + 26),
            )
        y = size[1] - 35
        d.text(
            (14, y),
            f"Frame {i}    {frame['t']:.2f} s    |    Ship {frame['shipSide']}   Camera {frame['cameraSide']}",
            font=fontFoot,
            fill="#ecf2f5",
        )
        d.text(
            (size[0] - 12, y),
            "Matched camera   /   one-third speed",
            anchor="ra",
            font=fontFoot,
            fill="#b4c5d5",
        )
        diff = ImageChops.difference(raws[0].crop(box), raws[1].crop(box))
        stats.append(
            {
                "frame": i,
                "timestamp": frame["t"],
                "crop": box,
                "meanAbsRGB": sum(ImageStat.Stat(diff).mean) / 3,
            }
        )
        cache[i] = canvas
    with tempfile.TemporaryDirectory(prefix="comparison-", dir=out) as td:
        td = Path(td)
        mp4 = td / "portal-crossing-comparison.mp4"
        gif = td / "portal-crossing-comparison.gif"
        with av.open(str(mp4), "w", options={"movflags": "+faststart"}) as video:
            s = video.add_stream("libx264", rate=fps)
            s.width, s.height = size
            s.pix_fmt = "yuv420p"
            s.options = {"preset": "medium", "crf": "17"}
            for time, i in enumerate(sequence):
                f = av.VideoFrame.from_image(cache[i])
                f.pts = time
                f.time_base = 1 / fps
                for packet in s.encode(f):
                    video.mux(packet)
            for packet in s.encode():
                video.mux(packet)
        thumb = [
            cache[i].resize(
                (720, round(size[1] * 720 / size[0])), Image.Resampling.LANCZOS
            )
            for i in indices
        ]
        atlas = Image.new("RGB", (144, 100 * len(thumb)))
        for i, image in enumerate(thumb):
            atlas.paste(image.resize((144, 100), Image.Resampling.BOX), (0, 100 * i))
        palette = atlas.quantize(colors=256)
        gifframes = [
            f.quantize(palette=palette, dither=Image.Dither.NONE) for f in thumb
        ]
        durations = [
            round(
                1000 / float(fps) * (hold + 1 if j in (0, len(indices) - 1) else 1) / 10
            )
            * 10
            for j in range(len(indices))
        ]
        gifframes[0].save(
            gif,
            save_all=True,
            append_images=gifframes[1:],
            duration=durations,
            loop=0,
            disposal=1,
            optimize=False,
        )
        with av.open(str(mp4)) as video:
            stream = video.streams.video[0]
            if [f.pts * f.time_base for f in video.decode(stream)] != [
                i / fps for i in range(len(sequence))
            ]:
                raise ValueError("MP4 timing or frame count did not verify")
        with Image.open(gif) as preview:
            if preview.n_frames != len(indices) or preview.info.get("loop") != 0:
                raise ValueError("GIF loop/frame count failed")
            for j, delay in enumerate(durations):
                preview.seek(j)
                preview.load()
                if preview.info["duration"] != delay:
                    raise ValueError("GIF duration failed")
        # The most changed crop is useful for controls. It does not establish
        # physical correctness; that is measured by the separate native tests.
        peak = max(stats, key=lambda row: row["meanAbsRGB"])["frame"]
        still = td / "portal-crossing-comparison.png"
        cache[peak].save(still)
        for path in (mp4, gif, still):
            path.replace(out / path.name)
        report = dict(
            before=str(before.resolve()),
            after=str(after.resolve()),
            firstFrame=first,
            lastFrame=last,
            shipCenterTransfer=k,
            selectedStill=peak,
            displayFps=float(fps),
            durationSeconds=float(len(sequence) / fps),
            decodedMP4Frames=len(sequence),
            decodedGIFFrames=len(indices),
            scenePixelsUnmodifiedInSources=True,
            panelSize=list(size),
            frames=stats,
        )
        (out / "comparison.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        print(
            f"Compared frames {first}–{last}. Decoded {len(sequence)} MP4 frames and {len(indices)} GIF frames. Saved to {out}"
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("before", "after"):
        p.add_argument(arg, type=Path)
    p.add_argument("output", type=Path, nargs="?")
    p.add_argument("-o", "--output-directory", type=Path, dest="target")
    p.add_argument("--first", type=int)
    p.add_argument("--last", type=int)
    args = p.parse_args()
    if (args.output is None) == (args.target is None):
        p.error("Specify one output folder, positionally or with --output-directory")
    compare(args.before, args.after, args.target or args.output, args.first, args.last)
