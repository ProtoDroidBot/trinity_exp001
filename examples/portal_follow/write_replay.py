"""Package the measured native PNGs into a frame-accurate, offline replay."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import struct


def write_replay(folder):
    source = (folder / "trajectory.json").read_bytes()
    trajectory = json.loads(source)
    report = json.loads((folder / "verification.json").read_text(encoding="utf-8"))
    if (not report["passed"] or hashlib.sha256(source).hexdigest() != report["trajectorySha256"] or
            len(report["frames"]) != len(trajectory["frames"])):
        raise ValueError("Replay requires a complete, passing verification of this capture")
    width, height, fps = (trajectory[key] for key in ("width", "height", "fps"))
    frames = []
    for i, (pose, check) in enumerate(zip(trajectory["frames"], report["frames"])):
        if (pose["index"], check["index"]) != (i, i):
            raise ValueError(f"Trajectory and measurements disagree at frame {i}")
        png = (folder / "frames" / f"frame-{i:04d}.png").read_bytes()
        if (png[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II", png[16:24]) != (width, height) or
                hashlib.sha256(png).hexdigest() != check["sha256"]):
            raise ValueError(f"Invalid render target at frame {i}")
        frames.append([pose["t"], pose["shipSide"], pose["cameraSide"], check["expected"],
                       check["measured"], check["errorPixels"], base64.b64encode(png).decode("ascii")])
    events = [report[key]["afterFrame"] for key in ("shipCrossing", "cameraCrossing")]
    if not (0 < events[0] < events[1] < len(frames)):
        raise ValueError("Expected the ship to cross first and the trailing camera later")
    data = dict(width=width, height=height, fps=fps, frames=frames, events=events)
    html = Path(__file__).with_name("replay-template.html").read_text(encoding="utf-8")
    (folder / "replay.html").write_text(html.replace("/*NATIVE_CAPTURE*/null",
        json.dumps(data, separators=(",", ":"), allow_nan=False)), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    write_replay(parser.parse_args().folder)
