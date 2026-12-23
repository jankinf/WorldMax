"""Numeric checks for a shot proxy, for coding sessions that cannot view images.

Three commands, all read-only:

    python tools/probe.py project --camera X,Y,Z --target X,Y,Z --fov 48 \
        --points "head=0,1.65,-1.2;feet=0,0,-1.2;prop=0.3,0.8,-0.9"

    python tools/probe.py beats --file beats.json

        beats.json = [{"t": 0.0, "camera": [..], "target": [..], "fov": 48,
                       "points": {"head": [..], "feet": [..]}}, ...]

    python tools/probe.py video proxy.mp4

`project` prints each point's pixel position and whether it is on screen.
`beats` prints a table over the beats and flags points that leave the frame.
`video` prints frame-difference statistics: a spike is a pop, a run of zeros is a freeze.

Coordinates are world metres, in the same frame as the world and `camera_trajectory.json`.
FOV is the camera's vertical field of view in degrees, as set in the shot program.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import subprocess
import sys

WIDTH, HEIGHT = 960, 544


def _sub(a, b):
    return [a[i] - b[i] for i in range(3)]


def _dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _norm(a):
    n = math.sqrt(_dot(a, a)) or 1.0
    return [x / n for x in a]


def project(point, camera, target, fov, width=WIDTH, height=HEIGHT):
    """World point -> (x px, y px, on_screen, height_fraction_of_frame)."""
    f = _norm(_sub(target, camera))
    r = _norm(_cross(f, [0, 1, 0]))
    u = _cross(r, f)
    d = _sub(point, camera)
    z = _dot(d, f)
    if z <= 1e-6:
        return None, None, False, 0.0
    tan_half = math.tan(math.radians(fov) / 2)
    aspect = width / height
    x_ndc = (_dot(d, r) / z) / (tan_half * aspect)
    y_ndc = (_dot(d, u) / z) / tan_half
    x = (x_ndc * 0.5 + 0.5) * width
    y = (0.5 - y_ndc * 0.5) * height
    inside = 0 <= x <= width and 0 <= y <= height
    return x, y, inside, 0.0


def parse_points(text):
    out = {}
    for item in text.split(";"):
        item = item.strip()
        if not item:
            continue
        name, _, coords = item.partition("=")
        out[name.strip()] = [float(v) for v in coords.split(",")]
    return out


def cmd_project(a):
    camera = [float(v) for v in a.camera.split(",")]
    target = [float(v) for v in a.target.split(",")]
    points = parse_points(a.points)
    width, height = a.width, a.height
    print(f"{'point':14s} {'x':>7s} {'y':>7s}  {'':4s}")
    heads = {}
    for name, p in points.items():
        x, y, inside, _ = project(p, camera, target, a.fov, width, height)
        if x is None:
            print(f"{name:14s}   behind camera")
            continue
        heads[name] = (x, y)
        print(f"{name:14s} {x:7.1f} {y:7.1f}  {'ok' if inside else 'OUT OF FRAME'}")
    if "head" in heads and "feet" in heads:
        _, hy = heads["head"]
        _, fy = heads["feet"]
        print(f"figure height: {abs(fy - hy):.0f} px ({abs(fy - hy) / height:.0%} of frame)")
    if "head" in heads:
        top = heads["head"][1]
        if top < a.margin:
            print(f"head is {a.margin - top:.0f} px from the top edge")
    return 0


def cmd_beats(a):
    beats = json.loads(open(a.file, encoding="utf-8").read())
    names = []
    rows = []
    for beat in beats:
        res = {}
        for name, p in (beat.get("points") or {}).items():
            if name not in names:
                names.append(name)
            res[name] = project(p, beat["camera"], beat["target"], beat.get("fov", 48), a.width, a.height)
        rows.append((beat.get("t"), res))
    print("t      " + "  ".join(f"{n:>16s}" for n in names))
    bad = 0
    for t, res in rows:
        cells = []
        for n in names:
            x, y, inside, _ = res.get(n, (None, None, False, 0))
            if x is None:
                cells.append(f"{'behind':>16s}")
                bad += 1
            else:
                mark = " " if inside else "!"
                bad += 0 if inside else 1
                cells.append(f"{mark}{x:6.0f},{y:5.0f}{'':5s}")
        print(f"{t if t is not None else 0:<6} " + "  ".join(cells))
    if bad:
        print(f"\n{bad} point(s) out of frame at some beat (marked !)")
    else:
        print("\nevery point is inside the frame at every beat")
    return 0


def cmd_video(a):
    ffmpeg = os.environ.get("WORLDMAX_FFMPEG", "ffmpeg")
    width, height = 160, 90
    raw = subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            a.path,
            "-vf",
            f"scale={width}:{height}",
            "-pix_fmt",
            "gray",
            "-f",
            "rawvideo",
            "-",
        ],
        check=True,
        capture_output=True,
    ).stdout
    frame_bytes = width * height
    frames = len(raw) // frame_bytes
    if frames < 2:
        print("no frames")
        return 1
    # The agent may run this standalone tool outside the project environment.
    pixels = memoryview(raw)
    diffs = []
    for start in range(frame_bytes, frames * frame_bytes, frame_bytes):
        prev = pixels[start - frame_bytes : start]
        curr = pixels[start : start + frame_bytes]
        diffs.append(sum(abs(x - y) for x, y in zip(prev, curr)) / frame_bytes)
    med = statistics.median(diffs)
    spikes = [(i + 1, round(v, 2)) for i, v in enumerate(diffs) if v > max(8.0, med * 6)]
    zero = 0
    longest = 0
    for v in diffs:
        zero = zero + 1 if v < 0.02 else 0
        longest = max(longest, zero)
    peak = max(diffs)
    print(f"frames {frames}  mean diff {statistics.fmean(diffs):.2f}  median {med:.2f}")
    print(f"largest frame-to-frame change {peak:.2f} at frame {diffs.index(peak) + 1}")
    print(f"longest run of identical frames: {longest}")
    print("jump cuts (diff > max(8, 6x median)): " + (", ".join(f"{i}@{v}" for i, v in spikes) or "none"))
    return 0


def _join_negative_values(argv):
    """`--camera -1.0,1.6,2.0` looks like an option to argparse; rewrite it as `--camera=-1.0,...`."""
    out, i = [], 0
    while i < len(argv):
        item = argv[i]
        if item in ("--camera", "--target") and i + 1 < len(argv) and argv[i + 1].startswith("-"):
            out.append(f"{item}={argv[i + 1]}")
            i += 2
            continue
        out.append(item)
        i += 1
    return out


def main(argv=None):
    argv = _join_negative_values(list(sys.argv[1:] if argv is None else argv))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("project")
    p.add_argument(
        "--camera",
        required=True,
        help="x,y,z (quote values that start with a minus, or pass them after a space)",
    )
    p.add_argument("--target", required=True)
    p.add_argument("--fov", type=float, default=48)
    p.add_argument("--points", required=True)
    p.add_argument("--width", type=int, default=WIDTH)
    p.add_argument("--height", type=int, default=HEIGHT)
    p.add_argument("--margin", type=float, default=12.0)
    p.set_defaults(fn=cmd_project)

    b = sub.add_parser("beats")
    b.add_argument("--file", required=True)
    b.add_argument("--width", type=int, default=WIDTH)
    b.add_argument("--height", type=int, default=HEIGHT)
    b.set_defaults(fn=cmd_beats)

    v = sub.add_parser("video")
    v.add_argument("path")
    v.set_defaults(fn=cmd_video)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
