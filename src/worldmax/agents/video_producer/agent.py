"""The video stage: proxy + reference in, a photoreal clip out, then the film.

The worker keeps the backbone loaded across clips — loading the checkpoint costs
minutes, and a long film has dozens of clips. Clips are rendered in order; the
local backend owns the GPU, so parallelism here buys nothing but memory pressure.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextvars import copy_context
from html import escape
from pathlib import Path
from typing import Callable

from worldmax.backends import video
from worldmax.core import ffmpeg, runlog
from worldmax.core.config import CLIP_SECONDS, DEFAULT_SHOT_SECONDS, FPS, Settings, check_video, shot_timing
from worldmax.core.fingerprint import fingerprint, shot_inputs
from worldmax.core.jsonutil import read_json, write_json, write_text

from . import schedule

STAGE = "video"


def _backend_identity(settings: Settings):
    if settings.video_backend == "h3":
        return (
            "h3",
            settings.h3_endpoint,
            settings.h3_model,
            settings.h3_media,
            settings.h3_steps,
            settings.seed,
        )
    return (settings.video_backend, settings.video_reference)


class InvalidClipError(ValueError):
    """A paid clip exists but is unusable. Require an explicit recovery decision."""


class VideoWorker:
    """Renders clips one at a time, reusing the loaded backbone (local backend only)."""

    def __init__(self, settings: Settings, report: Callable[[str], None] = print):
        self.settings = settings
        self.report = report
        self.runner = None

    def __enter__(self) -> "VideoWorker":
        if self.settings.video_backend == "local":
            from worldmax.backends.video.backbone import H3

            self.report(
                f"[video] loading the backbone from {self.settings.model_root} "
                f"(text on {self.settings.text_device}, generation on "
                f"{self.settings.generation_device})"
            )
            self.runner = H3(self.settings.text_device, self.settings.generation_device)
            self.runner.load(self.settings.model_root)
            self.report(
                f"[video] backbone ready: transformer on {self.runner.transformer_device}, "
                f"text encoder on {self.runner.text_encoder_device}"
            )
        return self

    def __exit__(self, *exc) -> None:
        if self.runner is not None:
            self.runner.close()
            self.runner = None

    def render(
        self,
        job,
        shot: dict,
        style: str = "",
        film_prompt: str = "",
        anchor: Path | None = None,
        anchor_role: str = schedule.ANCHOR_REFERENCE,
    ) -> dict:
        """Render one shot's clip from its proxy and reference.

        ``anchor`` is the previous shot's generated last frame, passed when the
        scheduler ordered the two shots. ``anchor_role`` changes the prompt only:
        ``align`` (a serial cut) requires this shot's opening frame to continue the
        anchor; ``reference`` (an anchor cut) asks for appearance consistency while
        keeping this shot's own framing. Both attach the image the same way.
        """
        idx = shot["idx"]
        out = job.shot_dir(idx)
        proxy = out / "proxy.mp4"
        reference = out / "reference.png"
        clip = out / "video.mp4"

        def input_version(keyframes: bool, *, legacy=False) -> str:
            files = [proxy, reference]
            if keyframes:
                files.append(out / "reference_last.png")
            else:
                files.extend(_identity_images(out / "reference_record.json"))
                if anchor:
                    files.append(anchor)
            role = anchor_role if anchor and not keyframes else None
            inputs = [shot_inputs(shot), style, film_prompt, role]
            if legacy:
                return fingerprint(inputs, files)
            return "v2:" + fingerprint([*inputs, _backend_identity(self.settings)], files).split(":", 1)[1]

        if self.settings.video_backend != "api" and (out / "video.task.json").exists():
            raise video.SubmissionError("Resume the existing API task before switching video backends.")
        if self.settings.video_backend != "h3" and any((out / "video.h3windows").glob("clip_*.task.json")):
            raise video.SubmissionError("Resume the existing H3 task before switching video backends.")

        if clip.is_file():
            cached = read_json(out / "video.json") if (out / "video.json").is_file() else {"idx": idx}
            try:
                version = cached.get("inputVersion")
                if cached.get("backend", self.settings.video_backend) != self.settings.video_backend:
                    raise ValueError("Video backend changed")
                if version is not None:
                    legacy = version.startswith("v1:") if isinstance(version, str) else False
                    if legacy:
                        expected = (
                            self.settings.video_backend == "api"
                            and self.settings.video_reference == "keyframes"
                        )
                        if cached.get("backend") not in ("api", "local") or expected != cached["keyframes"]:
                            raise ValueError("Video backend or reference mode changed")
                    if version != input_version(cached["keyframes"], legacy=legacy):
                        raise ValueError("Video inputs changed")
                check_video(clip, frames=shot_timing(self.settings.shot_seconds).frames)
            except (ValueError, KeyError, TypeError, ZeroDivisionError, OSError) as exc:
                raise InvalidClipError(
                    f"Invalid cached shot {idx:03d} ({clip}). Restore a valid video.mp4 from backup "
                    "or explicitly rebuild this shot in the workspace. No automatic resubmission."
                ) from exc
            last = out / "last_frame.png"
            if (
                not last.is_file()
                or not last.stat().st_size
                or last.stat().st_mtime_ns < clip.stat().st_mtime_ns
            ):
                ffmpeg.last_frame(clip, last)
            runlog.event("clip.reused")
            self.report(f"[video] shot {idx:03d} kept")
            return cached
        if not proxy.is_file():
            raise FileNotFoundError(f"shot {idx} has no proxy.mp4; run the shots stage first")
        if not reference.is_file():
            raise FileNotFoundError(f"shot {idx} has no reference.png; run the references stage first")

        identity = _identity_images(out / "reference_record.json")
        identity_groups = _identity_sheets(out / "reference_record.json")
        if not identity:
            # Every window requires the appearance sheets from the reference stage.
            raise RuntimeError(
                f"shot {idx:03d}: reference_record.json carries no appearance sheets; "
                "re-run the references stage so the video model receives the library images"
            )
        # The prompt names the images, so it has to be built after they are known: the
        # API backend sends one call for the whole shot with every sheet attached, and a
        # legend that does not name them leaves the model guessing which picture is
        # which. The windowed prompts below reuse the same legend. The anchor, when
        # present, travels first; the role only changes what the legend asks of it.
        # The keyframe-only gateway endpoint takes no extra reference images, so an
        # anchor cannot be attached there; naming it would ask the model to match a
        # picture it never receives.
        prompt_anchor = anchor
        keyframes = self.settings.video_backend == "api" and self.settings.video_reference == "keyframes"
        if keyframes:
            prompt_anchor = None
        version = input_version(keyframes)
        prompt = prompt_for(
            shot, style, film_prompt, identity=identity_groups, anchor=prompt_anchor, anchor_role=anchor_role
        )
        # A shot longer than one model pass is rendered window by window; each pass
        # must read only its own beats, or the second pass replays the opening.
        timing = shot_timing(self.settings.shot_seconds)
        window_prompts = None
        if self.settings.video_backend in ("local", "h3") and timing.windows > 1:
            window_prompts = [
                prompt_for(
                    shot,
                    style,
                    film_prompt,
                    window=index,
                    window_start=index * CLIP_SECONDS,
                    window_seconds=CLIP_SECONDS,
                    window_count=timing.windows,
                    identity=identity_groups,
                    anchor=prompt_anchor,
                    anchor_role=anchor_role,
                )
                for index in range(timing.windows)
            ]
        attempts = self.settings.clip_retries + 1
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            runlog.event("clip.attempt", attempt=attempt)
            # Each H3 window owns its seed across polling, download and process restarts.
            seed = (
                self.settings.seed
                if self.settings.video_backend == "h3"
                else self.settings.seed + attempt - 1
            )
            self.report(
                f"[video] shot {idx:03d}: rendering ({attempt}/{attempts}) via "
                f"{self.settings.video_backend}, seed {seed}"
            )
            try:
                result = video.generate(
                    self.settings,
                    proxy=proxy,
                    reference=reference,
                    prompt=prompt,
                    output=clip,
                    seed=seed,
                    runner=self.runner,
                    window_prompts=window_prompts,
                    identity=identity,
                    anchor=anchor,
                )
            except video.SubmissionError:
                raise
            except video.RetryableError as exc:
                # A billed task is in flight or unrecoverable-but-alive: resuming it
                # costs nothing, so wait instead of paying for a new render.
                last = exc
                self.report(
                    f"[video] shot {idx:03d}: {type(exc).__name__}: {exc}; resuming the "
                    f"same task (no new render)"
                )
                continue
            except video.TaskFailedError as exc:
                # The provider itself reported the render failed; only here is a new
                # task justified, and the stale id must not be resumed.
                last = exc
                self.report(f"[video] shot {idx:03d}: the provider reported a failed render: {exc}")
                clip.with_suffix(".task.json").unlink(missing_ok=True)
                clip.unlink(missing_ok=True)
                continue
            except (RuntimeError, ValueError, TimeoutError) as exc:
                last = exc
                self.report(f"[video] shot {idx:03d}: {type(exc).__name__}: {exc}")
                clip.unlink(missing_ok=True)
                continue
            check_video(
                clip, frames=shot_timing(self.settings.shot_seconds).frames
            )  # length drift breaks the join
            record = {
                "inputVersion": version,
                "keyframes": keyframes,
                "idx": idx,
                "clip": str(clip),
                "backend": result.backend,
                "degraded": result.degraded,
                "detail": result.detail,
                "frames": shot_timing(self.settings.shot_seconds).frames,
                "fps": FPS,
                "seconds": shot_timing(self.settings.shot_seconds).duration,
                "prompt": prompt,
                "seed": seed,
                "attempts": attempt,
            }
            if anchor is not None:
                record["anchor"] = str(anchor)
                record["anchorRole"] = anchor_role
                # The keyframe-only endpoint accepts no extra image, so the prompt and
                # the attachment list must agree on whether the anchor is present.
                record["anchorAttached"] = prompt_anchor is not None
            if window_prompts:
                record["windowPrompts"] = window_prompts
            # The scheduler hands this frame to the next shot when the two show the
            # same things; it is the only generated pixel that crosses a shot boundary.
            ffmpeg.last_frame(clip, out / "last_frame.png")
            record["lastFrame"] = str(out / "last_frame.png")
            write_json(out / "video.json", record)
            ffmpeg.contact_sheet(clip, out / "video_preview.png")
            self.report(
                f"[video] shot {idx:03d}: done ({result.backend}"
                + (", degraded" if result.degraded else "")
                + ")"
            )
            return record
        raise RuntimeError(f"shot {idx:03d} failed after {attempts} attempts: {last}")


SHOT_SIZE_NAMES = {
    "extreme_wide": "extreme wide",
    "wide": "wide",
    "full": "full",
    "medium": "medium",
    "medium_close": "medium close",
    "close_up": "close-up",
    "extreme_close_up": "extreme close-up",
    "over_the_shoulder": "over-the-shoulder",
}


WINDOW_HEADER = (
    "这是一条 {count} 段连续长镜头中的第 {index} 段，本段 {seconds:.2f} 秒。"
    "它从上一段的最后一帧接续开始：从那一帧往下演，不要重新开场、重新入画，"
    "也不要重演已经发生过的动作。"
)
FIRST_WINDOW_HEADER = (
    "这是一条连续长镜头的第 1 段，共 {seconds:.2f} 秒。只呈现本段内发生的事；后面的情节此时还没有发生。"
)


def _window_beats(beats: list[dict], start: float, seconds: float) -> list[dict]:
    """The beats that fall inside ``[start, start + seconds)``, times rebased to zero."""
    end, out = start + seconds, []
    for beat in beats:
        t0, t1 = float(beat["t0"]), float(beat["t1"])
        lo, hi = max(t0, start), min(t1, end)
        if hi - lo <= 1e-6:
            continue
        out.append({**beat, "t0": round(lo - start, 3), "t1": round(hi - start, 3)})
    if out:
        return out
    # A window that covers no beat boundary still needs its action: take the last
    # beat that had started and show it across the whole window.
    earlier = [b for b in beats if float(b["t0"]) <= start]
    if earlier:
        return [{**earlier[-1], "t0": 0.0, "t1": round(seconds, 3)}]
    return [{**beats[0], "t0": 0.0, "t1": round(seconds, 3)}] if beats else []


def _window_dialogue(lines: list[dict], start: float, seconds: float) -> list[dict]:
    """The spoken lines inside ``[start, start + seconds)``, times rebased to zero.

    A line without timing is kept in every window: the storyboard could not say
    which part it belongs to, and dropping it would silently remove speech.
    """
    end, out = start + seconds, []
    for line in lines:
        if line.get("t0") is None or line.get("t1") is None:
            out.append(line)
            continue
        t0, t1 = float(line["t0"]), float(line["t1"])
        lo, hi = max(t0, start), min(t1, end)
        if hi - lo <= 1e-6:
            continue
        out.append({**line, "t0": round(lo - start, 3), "t1": round(hi - start, 3)})
    return out


def _identity_images(record_path: Path) -> list[Path]:
    """The appearance sheets to send with every window of this shot.

    The reference stage composes them — one contact sheet per kind, four subjects per
    sheet — because it is the stage that knows what each image shows. This only reads
    that decision. Without a record the list is empty and a window falls back to its
    boundary frame alone.
    """
    return [
        Path(sheet["sheet"])
        for sheet in _identity_sheets(record_path)
        if sheet.get("sheet") and Path(sheet["sheet"]).is_file()
    ]


def _identity_sheets(record_path: Path) -> list[dict]:
    """The composed contact sheets, for both the attachment list and the prompt legend."""
    try:
        record = read_json(record_path)
    except (OSError, ValueError):
        return []
    return [
        sheet
        for sheet in (record.get("identity") or [])
        if sheet.get("sheet") and Path(sheet["sheet"]).is_file()
    ]


# --------------------------------------------------------------------------- prompt template
#
# The clip brief is six sections, in the order a director would give them. The split
# follows the three-channel contract the whole system is built on, so every fact
# reaches the model through exactly one channel:
#
#   【全片设定】      who and where, once for the film        <- storyboard filmPrompt
#   【画面风格】      look and time of day                    <- script style + shot state
#   【本镜调度】      framing, cast, props — never movement   <- shot
#   【本段发生的事】  what happens, in story order, no timings <- shot beats
#   【配音与音效】    ambience and speech                     <- shot audio + dialogue
#   【素材使用规则】  the contract: which supplied medium is authoritative for what
#
# Movement is deliberately absent from the prose: camera path, subject path, speed and
# onset times are all carried by the proxy clip. Describing them here as well gives the
# model two authorities that can disagree, and the prose wins in practice — which is
# how a film ends up with the right plot and the wrong motion.
SECTION = {
    "film": "【全片设定】",
    "look": "【画面风格】",
    "staging": "【本镜调度】",
    "events": "【本段发生的事】",
    "sound": "【配音与音效】",
    "sources": "【素材使用规则】",
}
EVENTS_NOTE = (
    "（以下只说明剧情要点：谁做了什么、什么变了。走位、姿态、幅度与动作"
    "发生的时刻一律不由文字规定，以运动参考视频为准。）"
)


def prompt_for(
    shot: dict,
    style: str = "",
    film_prompt: str = "",
    *,
    window: int | None = None,
    window_start: float = 0.0,
    window_seconds: float | None = None,
    window_count: int = 1,
    identity: list[dict] | None = None,
    anchor: Path | None = None,
    anchor_role: str = schedule.ANCHOR_REFERENCE,
) -> str:
    """The one brief the video model reads for this clip.

    Everything the model needs is integrated here, in the order a director would
    give it: the film's own style and fixed constraints, this shot's setting and
    camera grammar, the timed action of the segment, its sound and dialogue, and
    then what each supplied medium is for (motion reference vs appearance
    reference). Nothing is left implicit in the caller.

    ``anchor_role`` changes only the legend: a serial cut requires the opening frame
    to continue the anchor, an anchor cut asks for appearance consistency while the
    shot keeps its own framing. The attachment order is the same for both.

    A shot longer than one model window is rendered window by window, and the model
    sees only one window per call. Pass ``window`` to get that window's brief: its
    beats are clipped to the window and their times rebased to zero, because a
    brief that lists the whole shot makes the second window replay the opening.
    """
    size = SHOT_SIZE_NAMES.get(shot.get("shotSize", ""), shot.get("shotSize", ""))
    beats = shot.get("beats") or []
    if window is not None and window_seconds:
        beats = _window_beats(beats, window_start, window_seconds)

    blocks: list[str] = []

    # 1. The film itself: style, cast, place and the rules that hold for every shot.
    if film_prompt:
        blocks.append(SECTION["film"] + "\n" + film_prompt.strip())
    style_lines = []
    if style:
        style_lines.append(f"视觉风格：{style}")
    if shot.get("timeOfDay") or shot.get("locationState"):
        style_lines.append(
            "场景状态：" + "；".join(p for p in (shot.get("timeOfDay"), shot.get("locationState")) if p)
        )
    if style_lines:
        blocks.append(SECTION["look"] + "\n" + "\n".join(style_lines))

    # 2. This shot's grammar. Movement is deliberately NOT described here: every
    #    kinematic fact — camera path, subject path, speed, when a move starts — is
    #    already carried by the proxy clip, and describing it a second time in prose
    #    gives the model two authorities that disagree. Prose is reserved for what the
    #    proxy cannot say: who is present, what the beat means, and what is said.
    camera = [f"景别：{size}"]
    if shot.get("lens"):
        camera.append(f"镜头：{shot['lens']}mm")
    if shot.get("cast"):
        camera.append(f"出场人物：{'、'.join(shot['cast'])}")
    if shot.get("props"):
        camera.append(f"关键道具：{'、'.join(shot['props'])}")
    camera.append("机位、运镜、人物走位与动作时刻：一律以运动参考视频为准")
    blocks.append(SECTION["staging"] + "\n" + "\n".join(camera))

    if window is not None and window_seconds:
        header = (FIRST_WINDOW_HEADER if window == 0 else WINDOW_HEADER).format(
            index=window + 1, count=window_count, seconds=window_seconds
        )
        blocks.append("【本段位置】\n" + header)

    # 3. What happens, in order — no timestamps and no camera directions. The proxy
    #    decides when and how; the prose only says what the beat is about, so it can
    #    never pull the motion away from the reference.
    beats_text = [beat["action"].strip() for beat in beats if beat.get("action")]
    if beats_text:
        blocks.append(
            SECTION["events"]
            + "\n"
            + EVENTS_NOTE
            + "\n"
            + "\n".join(f"{index}. {text}" for index, text in enumerate(beats_text, start=1))
        )
    elif shot.get("motionDesc"):
        blocks.append(SECTION["events"] + "\n" + EVENTS_NOTE + "\n" + shot["motionDesc"].strip())

    # 4. Sound and speech.
    sound = []
    if shot.get("audioDesc"):
        sound.append(f"环境声与音效：{shot['audioDesc']}")
    lines = shot.get("dialogue") or []
    if window is not None and window_seconds:
        # Lines the storyboard placed in this part of the shot; a line carried over
        # from the previous part is clipped and rebased like the beats.
        lines = _window_dialogue(lines, window_start, window_seconds)
    if lines:
        spoken = []
        for line in lines:
            if line.get("t0") is not None and line.get("t1") is not None:
                spoken.append(
                    f"{float(line['t0']):.2f}-{float(line['t1']):.2f}s｜{line['character']}：“{line['line']}”"
                )
            else:
                spoken.append(f"{line['character']}：“{line['line']}”")
        sound.append("对白：" + "；".join(spoken))
    if sound:
        blocks.append(SECTION["sound"] + "\n" + "\n".join(sound))

    # 5. The channel contract, stated once and stated as a rule of precedence. The
    #    reference clip is the only authority on motion: prose cannot win a conflict
    #    with it, because prose is written from the storyboard and the proxy is the
    #    rendered world. Naming the images by the order they are attached keeps the
    #    model from guessing which picture is which.
    rules = [
        "· 运动参考（随提示词附带的视频）是相机与人物运动的唯一依据：机位、推拉摇移的"
        "幅度与时刻、人物走位、转身与动作起止，全部逐帧跟随它。",
        "· 文字只说明这一段发生了什么，不规定怎么移动、走多远、第几秒开始；文字与视频冲突时，以视频为准。",
    ]
    if identity:
        # The attachment order is the legend order: [anchor], this shot's own first
        # frame, then the sheets. From window 1 on the anchor is not attached; the
        # first picture is the previous window's generated last frame.
        index = 1
        continued = window is not None and window > 0
        aligned = anchor is not None and anchor_role == schedule.ANCHOR_ALIGN
        if continued:
            rules.append(
                f"· Picture {index}（上一段的最后一帧）：本段从这一帧接续开始，"
                "不要重新开场或重演已经发生过的动作。"
            )
            index += 1
            if anchor is not None:
                rules.append(
                    f"· Picture {index}（本镜首帧参考，仅作外观）：只补充人物、服装、"
                    "道具与陈设的细节，不决定本段的构图与机位。"
                )
                index += 1
        elif anchor is not None:
            if aligned:
                rules.append(
                    f"· Picture {index}（上一镜的真实末帧）：本镜的第一个画面必须与"
                    "这一帧对齐、从它接续；人物、服装、道具、光线与构图都与它一致。"
                )
            else:
                rules.append(
                    f"· Picture {index}（上一镜的真实末帧，仅作外观参考）：两个镜头拍的"
                    "是同一批人和物，本镜里出现的人物、服装、道具与光线必须与它一致；"
                    "构图与机位仍以本镜首帧参考与运动参考为准，不要照搬它的画面。"
                )
            index += 1
            if aligned:
                rules.append(
                    f"· Picture {index}（本镜首帧参考，仅作外观）：只补充人物、服装、"
                    "道具与陈设的细节，不得改变第一个画面与 Picture 1 的对齐关系；"
                    "后续空间关系以运动参考为准。"
                )
            else:
                rules.append(
                    f"· Picture {index}（本镜首帧参考）：只决定第一个画面的构图、机位与"
                    "光线，后续帧的空间关系以运动参考为准。"
                )
            index += 1
        else:
            rules.append(
                f"· Picture {index}（本镜首帧参考）：只决定第一个画面的构图、机位与光线，"
                "后续帧的空间关系以运动参考为准。"
            )
            index += 1
        for sheet in identity:
            kind = {"location": "场景", "character": "人物", "prop": "道具"}.get(sheet.get("kind"), "参考")
            subjects = "、".join(sheet.get("subjects") or [])
            layout = {"location": "单张", "character": "每格一个人物", "prop": "每格一件道具"}.get(
                sheet.get("kind"), "每格一个主体"
            )
            rules.append(
                f"· Picture {index}（{kind}参考，{layout}）：{subjects}。"
                "各格只提供该主体的外观，不表示它们同框，也不提供机位。"
            )
            index += 1
        if continued:
            rules.append(
                "· 以上参考图只提供外观，不提供构图与左右布局；本段开头从 Picture 1 接续，"
                "其后构图以运动参考为准。"
            )
        elif aligned:
            rules.append(
                "· 以上参考图只提供外观，不提供构图与左右布局；第一个画面以 Picture 1 "
                "为准并对齐它，其后构图以运动参考为准。"
            )
        else:
            rules.append("· 以上参考图只提供外观，不提供构图与左右布局；构图一律以本镜首帧参考为准。")
    else:
        rules.append("· 外观参考（随提示词附带的图像）：人物面部、发型、服装、场景材质、陈设与光线以它为准。")
    rules.append("· 不得添加指令之外的人物、物体、字幕、水印或画面边框；不得出现分镜中没有的事件。")
    blocks.append(SECTION["sources"] + "\n" + "\n".join(rules))
    return "\n\n".join(block.rstrip() for block in blocks)


def run(
    settings: Settings, job, chain, shot_list, *, partial: bool = False, report: Callable[[str], None] = print
) -> list[dict]:
    """Render every shot that has a proxy and a reference; fail if any is left without a clip.

    Clips already on disk are kept, so resuming after a failure renders only the
    missing ones — and a shot that failed once is retried on its own.
    ``partial`` is a ``--shots-limit`` run: shots past the limit were never
    staged, so they are skipped rather than counted as failures.
    """
    style = chain.script.get("stylePrompt", "")
    total = len(shot_list.shots)
    records, failed = [], []
    ready = []
    for shot in shot_list.shots:
        out = job.shot_dir(shot["idx"])
        if not (out / "proxy.mp4").is_file() or not (out / "reference.png").is_file():
            if not partial:
                report(f"[video] shot {shot['idx']:03d} has no proxy/reference; skipped")
                failed.append(shot["idx"])
            else:
                report(f"[video] shot {shot['idx']:03d} was not staged (shots-limit); skipped")
            continue
        ready.append(shot)

    # Decide the order from what the world shows. Two shots that show the same people
    # and props are joined: the later one is rendered after the earlier one and receives
    # its generated last frame. The boundary's role then decides whether the prompt asks
    # for first-frame alignment or only appearance consistency. Shots that show different
    # things share a level and, on the API backend, are rendered at the same time.
    timing = shot_timing(settings.shot_seconds)
    sched = schedule.plan(ready, job, timing.duration, report=report)
    anchors: dict[int, dict] = {}
    for boundary in sched["boundaries"]:
        if boundary["mode"] in schedule.SERIAL_MODES:
            anchors[boundary["after"]] = boundary
    report(
        "[video] levels: "
        + " | ".join("[" + ", ".join(f"{idx:03d}" for idx in level) + "]" for level in sched["levels"])
    )

    with VideoWorker(settings, report) as worker:
        done = 0
        for level in sched["levels"]:
            shots = [shot for shot in ready if shot["idx"] in level]

            def render_one(shot: dict) -> dict | None:
                boundary = anchors.get(shot["idx"])
                anchor = None
                role = schedule.ANCHOR_REFERENCE
                if boundary is not None:
                    if boundary["before"] in failed:
                        report(f"[video] shot {shot['idx']:03d} waiting for failed predecessor")
                        return None
                    role = boundary["role"]
                    previous = job.shot_dir(boundary["before"]) / "last_frame.png"
                    if previous.is_file():
                        anchor = previous
                    else:
                        report(
                            f"[video] shot {shot['idx']:03d}: previous shot has no last frame; "
                            "rendering without the anchor"
                        )
                try:
                    with runlog.span("clip", shot=shot["idx"]):
                        return worker.render(
                            job,
                            shot,
                            style,
                            getattr(shot_list, "film_prompt", ""),
                            anchor=anchor,
                            anchor_role=role,
                        )
                except (video.SubmissionError, InvalidClipError):
                    # Preserve the actionable error in job.json and the web workspace.
                    raise
                except Exception as exc:
                    report(f"[video] shot {shot['idx']:03d} failed: {type(exc).__name__}: {exc}")
                    return None

            if settings.video_backend == "api" and len(shots) > 1:
                # Independent shots: submit them together and collect as each finishes.
                # Only the collector thread touches `done`, the record list and the job
                # ledger; workers return their result and nothing else. A worker that
                # called job.progress() would race the others, and every writer rewrites
                # the same job.json.
                with ThreadPoolExecutor(max_workers=min(len(shots), settings.video_workers)) as pool:
                    futures = {
                        pool.submit(copy_context().run, render_one, shot): shot["idx"] for shot in shots
                    }
                    for future in as_completed(futures):
                        idx = futures[future]
                        result = future.result()
                        done += 1
                        job.progress(STAGE, done, total, f"shot {idx:03d}: {done}/{total}")
                        if result is None:
                            failed.append(idx)
                        else:
                            records.append(result)
            else:
                for shot in shots:
                    result = render_one(shot)
                    done += 1
                    job.progress(STAGE, done, total, f"shot {shot['idx']:03d}: {done}/{total}")
                    if result is None:
                        failed.append(shot["idx"])
                    else:
                        records.append(result)
    job.progress(STAGE, total, total)
    schedule_record = {
        "levels": sched["levels"],
        "boundaries": [
            {k: b[k] for k in ("before", "after", "mode", "role", "score", "shared", "reason")}
            for b in sched["boundaries"]
        ],
    }
    if failed:
        raise RuntimeError(f"{len(failed)} shot(s) have no clip: {failed}; resume to render only these")
    job.mark(
        STAGE,
        done=len(records),
        total=total,
        backend=settings.video_backend,
        schedule=schedule_record,
        degraded=sum(bool(r.get("degraded")) for r in records),
    )
    return records


def _write_subtitles(film: Path, shots: list[dict], duration: float) -> None:
    """Use the same frame-based shot clock as the assembled film."""

    def stamp(seconds, separator):
        minutes, ms = divmod(round(seconds * 1000), 60000)
        return f"{minutes // 60:02}:{minutes % 60:02}:{ms // 1000:02}{separator}{ms % 1000:03}"

    cues = []
    for index, shot in enumerate(shots):
        offset = index * duration
        lines = shot.get("dialogue") or []
        cursor = 0.0
        for i, line in enumerate(lines):
            start, end = line.get("t0"), line.get("t1")
            if start is None or end is None:
                # Divide the gap up to the next timed line among untimed lines.
                stop = next(
                    (j for j in range(i + 1, len(lines)) if lines[j].get("t0") is not None), len(lines)
                )
                limit = lines[stop]["t0"] if stop < len(lines) else duration
                start, end = cursor, cursor + (limit - cursor) / (stop - i)
                if limit <= cursor:
                    start, end = i * duration / len(lines), (i + 1) * duration / len(lines)
            cursor = min(end, duration)
            if start < cursor:
                cues.append((offset + start, offset + cursor, " ".join(line["line"].splitlines())))

    cues.sort(key=lambda cue: cue[0])
    for suffix, separator in ((".srt", ","), (".vtt", ".")):
        path = film.with_suffix(suffix)
        if not cues:
            path.unlink(missing_ok=True)
            continue
        blocks = ["WEBVTT"] if suffix == ".vtt" else []
        for number, (start, end, text) in enumerate(cues, 1):
            times = f"{stamp(start, separator)} --> {stamp(end, separator)}"
            blocks.append(f"{number}\n{times}\n{escape(text, quote=False) if suffix == '.vtt' else text}")
        write_text(path, "\n\n".join(blocks) + "\n")


def assemble(job, shot_list, *, partial: bool = False, report: Callable[[str], None] = print) -> Path:
    """Concatenate the clips in shot order into ``final/final.mp4``.

    ``partial`` joins the leading run of finished clips (a ``--shots-limit`` run);
    otherwise every shot must have its clip.
    """
    clips, missing = [], []
    limit = job.params.get("shots_limit") if partial else None
    shots = shot_list.shots[:limit]
    for shot in shots:
        clip = job.shot_dir(shot["idx"]) / "video.mp4"
        if not clip.is_file():
            if partial and clips and not missing:
                break
            missing.append(shot["idx"])
            continue
        clips.append(clip)
    if missing:
        raise FileNotFoundError(f"no clip for shot(s) {missing}; render them first (resume the job)")
    report(f"[final] joining {len(clips)} of {len(shots)} clips")
    timing = shot_timing(int(job.params.get("shot_seconds") or DEFAULT_SHOT_SECONDS))
    final = ffmpeg.concat(
        clips,
        job.final_video_path,
        report=report,
        expected_frames=len(clips) * timing.frames,
        sheet=job.final_dir / "final.png",
    )
    _write_subtitles(final, shots[: len(clips)], timing.duration)
    job.mark(
        "final",
        clips=len(clips),
        total=len(shots),
        frames=len(clips) * timing.frames,
        seconds=round(len(clips) * timing.duration, 3),
        path=str(final),
    )
    return final


__all__ = ["STAGE", "VideoWorker", "assemble", "prompt_for", "run"]
