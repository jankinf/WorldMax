"""ffmpeg helpers: frame extraction, contact sheets, clip normalisation, concatenation.

Every clip is the same size and rate by contract, so joining is a stream copy.
Audio is the one thing that can differ: local H3 clips carry generated sound, an
API clip may carry none or another layout. ``concat`` copies when every clip
agrees and otherwise brings every clip onto one layout first, so the film never
loses sync or audio halfway through.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from .config import FFMPEG, FFPROBE, FPS, FRAMES, HEIGHT, WIDTH, check_video, probe

AUDIO_RATE, AUDIO_CHANNELS = 48000, 2


def _run(command: list[str], *, what: str, cwd: Path | None = None) -> None:
    proc = subprocess.run(command, capture_output=True, cwd=cwd)
    if proc.returncode != 0:
        raise RuntimeError(f"{what} failed: {proc.stderr.decode('utf-8', 'replace')[-800:]}")


def first_frame(clip: str | Path, output: str | Path) -> Path:
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [FFMPEG, "-v", "error", "-y", "-i", str(clip), "-frames:v", "1", str(output)],
        what="first-frame extraction",
    )
    return output


def last_frame(clip: str | Path, output: str | Path) -> Path:
    """The final *video* frame of ``clip``, by frame index.

    Seeking with ``-sseof -0.2`` is wrong when the audio track outlasts the
    picture (H3's generated sound can): the seek lands in the audio tail, ffmpeg
    writes no frame but still exits 0, and the caller silently continues from a
    missing reference — which is how a multi-window shot replayed its opening.
    Counting frames and selecting the last index is exact for any container.
    """
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    stream = next(s for s in probe(clip)["streams"] if s["codec_type"] == "video")
    frames = int(stream.get("nb_read_frames") or 0)
    if frames < 1:
        raise ValueError(f"{clip} has no video frames to take a last frame from")
    _run(
        [
            FFMPEG,
            "-v",
            "error",
            "-y",
            "-i",
            str(clip),
            "-vf",
            f"select='eq(n\\,{frames - 1})'",
            "-frames:v",
            "1",
            "-update",
            "1",
            str(output),
        ],
        what="last-frame extraction",
    )
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f"last-frame extraction wrote nothing for {clip}")
    return output


def contact_sheet(clip: str | Path, output: str | Path, count: int = 5) -> Path:
    """One strip of ``count`` frames spread evenly across the clip."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    frames = max(
        1,
        int(
            next(s for s in probe(clip)["streams"] if s["codec_type"] == "video").get("nb_read_frames")
            or FRAMES
        ),
    )
    step = max(1, (frames - 1) // max(1, count - 1))
    _run(
        [
            FFMPEG,
            "-v",
            "error",
            "-y",
            "-i",
            str(clip),
            "-vf",
            f"select='not(mod(n\\,{step}))',scale={WIDTH // 4}:-2,tile={count}x1",
            "-frames:v",
            "1",
            "-update",
            "1",
            str(output),
        ],
        what="contact sheet",
    )
    return output


def _audio_signature(path: Path):
    streams = [s for s in probe(path)["streams"] if s["codec_type"] == "audio"]
    if not streams:
        return None
    s = streams[0]
    return (s.get("codec_name"), int(s.get("sample_rate") or 0), int(s.get("channels") or 0))


def _signature(path: Path) -> dict:
    """What two clips must agree on to be joined without re-encoding."""
    frames = [s for s in probe(path)["streams"] if s["codec_type"] == "video"]
    stream = frames[0] if frames else {}
    return {
        "width": stream.get("width"),
        "height": stream.get("height"),
        "rate": str(stream.get("avg_frame_rate")),
        "codec": stream.get("codec_name"),
        "pix_fmt": stream.get("pix_fmt"),
        "audio": _audio_signature(Path(path)),
        "frames": int(stream.get("nb_read_frames") or 0),
    }


def keep_frames(clip: str | Path, output: str | Path, frames: int) -> Path:
    """The first ``frames`` frames of ``clip``, video re-encoded and audio kept."""
    clip, output = Path(clip), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    audio = any(s["codec_type"] == "audio" for s in probe(clip)["streams"])
    command = [FFMPEG, "-v", "error", "-y", "-i", str(clip), "-map", "0:v:0"]
    if audio:
        command += ["-map", "0:a:0", "-c:a", "copy"]
    command += ["-frames:v", str(frames), "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(output)]
    _run(command, what=f"keeping the first {frames} frames")
    check_video(output, frames=frames)
    return output


def slice_frames(clip: str | Path, output: str | Path, start: int, count: int) -> Path:
    """Frames ``[start, start+count)`` of ``clip`` as a standalone clip at the same rate."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            FFMPEG,
            "-v",
            "error",
            "-y",
            "-i",
            str(clip),
            "-vf",
            f"select='between(n\\,{start}\\,{start + count - 1})',setpts=N/FRAME_RATE/TB",
            "-frames:v",
            str(count),
            "-fps_mode",
            "passthrough",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-ar",
            str(AUDIO_RATE),
            "-ac",
            str(AUDIO_CHANNELS),
            str(output),
        ],
        what=f"frame slice {start}..{start + count - 1}",
    )
    return output


def uniform(clip: str | Path, output: str | Path, *, frames: int | None = None) -> Path:
    """``clip`` at the contract size/rate with AAC stereo audio (silence when it had none).

    ``frames`` defaults to the clip's own length: this is also how a model window is
    brought onto the contract, and stretching a 121-frame window to a 242-frame shot
    would duplicate its last frame 121 times.
    """
    clip, output = Path(clip), Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if frames is None:
        frames = max(
            1,
            int(
                next(s for s in probe(clip)["streams"] if s["codec_type"] == "video").get("nb_read_frames")
                or FRAMES
            ),
        )
    seconds = frames / FPS
    has_audio = _audio_signature(clip) is not None
    command = [FFMPEG, "-v", "error", "-y", "-i", str(clip)]
    if not has_audio:
        command += ["-f", "lavfi", "-t", f"{seconds:.6f}", "-i", f"anullsrc=r={AUDIO_RATE}:cl=stereo"]
    command += [
        "-map",
        "0:v:0",
        "-map",
        "0:a:0" if has_audio else "1:a:0",
        "-vf",
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},fps={FPS}",
        "-frames:v",
        str(frames),
        "-t",
        f"{seconds:.6f}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-ar",
        str(AUDIO_RATE),
        "-ac",
        str(AUDIO_CHANNELS),
        str(output),
    ]
    _run(command, what="clip normalisation")
    got = int(
        next(s for s in probe(output)["streams"] if s["codec_type"] == "video").get("nb_read_frames") or 0
    )
    if 0 < got < frames:
        # A gateway clip often comes back a couple of frames short of the contract
        # (240 for a 10 s request at 24 fps). Hold its last frame for the missing
        # ones: a padded tail is invisible, a wrong frame count breaks the join.
        # Done as a second pass on the encoded file, so no filter-graph timing is
        # involved (tpad inside the first pass silently shortened the clip).
        padded = output.with_suffix(".pad.mp4")
        _run(
            [
                FFMPEG,
                "-v",
                "error",
                "-y",
                "-i",
                str(output),
                "-vf",
                f"tpad=stop_mode=clone:stop={frames - got}",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "copy",
                str(padded),
            ],
            what="padding the tail",
        )
        padded.replace(output)
    check_video(output, frames=frames, audio=True)
    return output


def concat(
    clips: Sequence[str | Path],
    output: str | Path,
    *,
    report=None,
    expected_frames: int | None = None,
    sheet: Path | None = None,
) -> Path:
    """Join the clips in order into ``output``."""
    if not clips:
        raise ValueError("no clips to join")
    say = report or (lambda message: None)
    paths = [Path(clip) for clip in clips]
    for index, clip in enumerate(paths):
        if not clip.is_file():
            raise FileNotFoundError(f"clip {index} is missing: {clip}")
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="worldmax-concat-") as scratch:
        # Agreement with the *first* clip is what matters; a clip may be any length.
        target = _signature(paths[0])
        conforming = all(_signature(clip) == target for clip in paths)
        signatures = {_audio_signature(clip) for clip in paths}
        prepared = paths
        if not conforming or len(signatures) != 1:
            say("clips differ in format or audio; normalising every clip before joining")
            prepared = [
                uniform(clip, Path(scratch) / f"clip_{index:04d}.mp4") for index, clip in enumerate(paths)
            ]
        listing = Path(scratch) / "clips.txt"
        listing.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in prepared), encoding="utf-8")
        # Stream copy is exact frame-for-frame *within* a clip, but the concat demuxer
        # can repeat one frame at a boundary. Count afterwards and, if the join is
        # long or short, re-encode to exactly the summed length: a film whose frame
        # count drifts cannot be checked against the contract.
        temporary = output.with_suffix(".partial.mp4")
        _run(
            [
                FFMPEG,
                "-v",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listing),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(temporary),
            ],
            what="concatenation",
        )
        total = sum(int(_signature(clip).get("frames") or 0) for clip in prepared)
        actual = int(_signature(temporary).get("frames") or 0)
        if actual != total:
            say(f"join produced {actual} frames, expected {total}; re-encoding to the exact length")
            fixed = output.with_suffix(".exact.mp4")
            _run(
                [
                    FFMPEG,
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    str(temporary),
                    "-vf",
                    f"fps={FPS}",
                    "-fps_mode",
                    "cfr",
                    "-frames:v",
                    str(total),
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "17",
                    "-c:a",
                    "aac",
                    "-ar",
                    str(AUDIO_RATE),
                    "-ac",
                    str(AUDIO_CHANNELS),
                    "-movflags",
                    "+faststart",
                    str(fixed),
                ],
                what="exact-length join",
            )
            fixed.replace(temporary)
        if expected_frames is not None:
            check_video(temporary, frames=expected_frames)
        if sheet is not None:
            preview = contact_sheet(temporary, sheet.with_suffix(".partial.png"), count=8)
            preview.replace(sheet)
        temporary.replace(output)
    say(f"joined {len(clips)} clips -> {output} ({total} frames, {total / FPS:.2f}s)")
    return output


def burn_subtitles(video: Path, subtitles: Path, output: Path) -> None:
    # Keep user paths out of the filter expression, including quotes and drive letters.
    shutil.copyfile(subtitles, output.parent / "final.srt")
    command = [FFMPEG, "-v", "error", "-i", str(video), "-vf", "subtitles=final.srt"]
    _run(
        [*command, "-c:v", "libx264", "-c:a", "copy", str(output)],
        cwd=output.parent,
        what="subtitle export",
    )


def version() -> str:
    """``ffmpeg -version``'s first line, or '' when it cannot be run."""
    try:
        return (
            subprocess.check_output([FFMPEG, "-version"], stderr=subprocess.STDOUT)
            .decode("utf-8", "replace")
            .splitlines()[0]
        )
    except (OSError, subprocess.CalledProcessError, IndexError):
        return ""


def available() -> bool:
    return bool(version()) and shutil.which(FFPROBE) is not None


def major_version() -> int:
    """The major version of the configured ffmpeg; 0 when unknown."""
    import re

    match = re.search(r"version\s+n?(\d+)", version())
    return int(match.group(1)) if match else 0


__all__ = [
    "available",
    "burn_subtitles",
    "check_video",
    "concat",
    "contact_sheet",
    "first_frame",
    "keep_frames",
    "last_frame",
    "probe",
    "slice_frames",
    "uniform",
]
