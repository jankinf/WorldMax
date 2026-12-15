"""WorldMax pipeline: one idea in, a long film out.

    script_writer      idea → plot chain (the world's cast list) → screenplay
    storyboard         the film cut into shots, each divided into two-second beats
    world_coder        one persistent Three.js world built to serve that shot list
    reference_assets   canon library photographed from the world, repainted photoreal
    world_coder        every shot staged in the world, in order → proxy.mp4
    reference_assets   each shot's photoreal first frame from its proxy + the library
    video_producer     render each shot via API or a local model → final.mp4

A job's parameters (beats, shots, genre, style, …) are stored in its ``job.json``
when it is created, so resuming needs nothing but ``--job``; a parameter given
again on the command line overrides the stored one from then on. Every artifact
on disk is reused. ``--from STAGE`` moves that stage's artifacts and everything
downstream to ``archive/`` (nothing is deleted) and redoes them.

    python -m agents.pipeline "一艘星际飞船在太空中漂流，船长决定独自登上未知星球" --plots 6 --shots 10
    python -m agents.pipeline --job outputs/20261030-154200-xxx
    python -m agents.pipeline --job outputs/20261030-154200-xxx --from storyboard
"""

from __future__ import annotations

import argparse
import json
import shlex
import signal
import sys
import time
from dataclasses import replace
from pathlib import Path

import agents.reference_assets as reference_assets
import agents.script_writer as script_writer
import agents.script_writer.intake as script_intake
import agents.storyboard as storyboard
import agents.video_producer as video_producer
import agents.world_coder as world_coder
from agents.reference_assets import asset_edit
from core.config import CHROMIUM, CODER_AUTH_MODES, CODER_BACKENDS, ROOT, Settings, shot_timing
from core.job import STAGES, Job
from core.jsonutil import read_json

RESUME_HINT = "resume with: python -m agents.pipeline --job {job}"
REGENERATE_REQUEST = "assets/regenerate_request.json"


def preflight(settings: Settings, *, mode: str = "full") -> list[str]:
    """Everything that would fail a run *after* it has already spent money.

    Checked once, before a job is created: a missing ffmpeg, browser, coding
    agent or checkpoint is a configuration error, not a mid-film accident.
    ``mode="image"`` only checks the image gateway settings (a repaint needs no GPU);
    ``mode="world"`` checks the coding tools but not the video backend.
    """
    from core import ffmpeg
    from agents.world_coder import session

    problems = settings.gateway_problems(mode)
    if mode == "image":
        return problems

    if not ffmpeg.available():
        problems.append("ffmpeg/ffprobe are not usable (the renderer encodes every clip with them); "
                        "set WORLDMAX_FFMPEG / WORLDMAX_FFPROBE")
    elif ffmpeg.major_version() < 6:
        problems.append(f"ffmpeg is too old ({ffmpeg.version()}); WorldMax needs ffmpeg >= 6 — "
                        f"point WORLDMAX_FFMPEG at a newer build")
    try:
        from playwright.sync_api import Error as PlaywrightError, sync_playwright
    except ImportError:
        problems.append("playwright is not installed (python -m uv sync --locked)")
    else:
        try:
            with sync_playwright() as playwright:
                playwright.chromium.launch(executable_path=CHROMIUM).close()
        except PlaywrightError as exc:
            detail = next(iter(str(exc).splitlines()), type(exc).__name__)
            problems.append(f"Playwright Chromium could not start ({detail}). "
                            "Install it with python -m playwright install chromium")
    if problem := session.readiness_problem(settings):
        problems.append(problem)
    if mode == "full" and settings.video_backend == "local":
        if not settings.model_root.is_dir():
            problems.append(f"video_backend is local but the MiniMax-H3 checkpoint is missing: "
                            f"{settings.model_root} (set WORLDMAX_MODEL_ROOT, or use --video-backend api)")
        try:
            import torch  # noqa: F401
            import diffusers
            if not hasattr(diffusers, "ComponentsManager"):
                problems.append(
                    f"this interpreter's diffusers ({diffusers.__version__}) has no ComponentsManager; "
                    f"run WorldMax with the Python that has the H3 environment "
                    f"(set WORLDMAX_PYTHON, e.g. the conda env 'cvm')")
        except ImportError as exc:
            problems.append(f"video_backend is local but {exc.name} is not installed in "
                            f"{sys.executable}; run with the H3 environment (WORLDMAX_PYTHON)")
    return problems


def _summary(job: Job, report) -> None:
    """The run's stage table: what ran, how long it took, what it produced."""
    stages = (job.meta.get("stages") or {})
    if not stages:
        return
    report("[pipeline] summary")
    for name in STAGES:
        entry = stages.get(name)
        if not entry:
            continue
        if entry.get("finished"):
            report(f"  {name:<12} done    {entry['finished']}")
        elif entry.get("error"):
            report(f"  {name:<12} FAILED  {entry['error']}")
        else:
            report(f"  {name:<12} started {entry.get('started', '')}")


def _stage(job: Job, name: str, report, work):
    """Run one stage with a ledger entry: started, then finished or failed.

    A failure is recorded against the stage and re-raised. Everything the stage
    wrote stays on disk, so resuming picks up at the first unfinished stage; the
    work inside the stage (a world repair round, an individual shot) is itself
    resumable, so a failed run does not restart from the beginning.
    """
    # A finished stage keeps its mark: clearing it first would make every resume
    # re-verify work that is already done (the world re-renders all its stills).
    # The stage function itself decides, from the files on disk, whether to redo
    # anything; with the mark intact it returns its cached result immediately.
    if not job.done(name):
        job.stage_begin(name)
    started = time.monotonic()
    try:
        result = work()
    except BaseException as exc:
        job.stage_failed(name, f"{type(exc).__name__}: {exc}")
        raise
    elapsed = time.monotonic() - started
    report(f"[pipeline] {name} finished in {elapsed / 60:.1f} min")
    return result


DEFAULTS = {
    "plots": 8, "shots": 16, "shots_limit": None, "genre": "modern_urban",
    "style": "cinematic_realism", "extra": "", "keywords": [], "protagonist": "",
    "video_backend": None, "shot_seconds": 10,
}


def resolve_params(stored: dict | None, given: dict | None) -> dict:
    """Defaults, then what the job stored, then what was given now (``None`` = not given)."""
    params = dict(DEFAULTS)
    params.update({k: v for k, v in (stored or {}).items() if k in DEFAULTS})
    params.update({k: v for k, v in (given or {}).items() if k in DEFAULTS and v is not None})
    if given and given.get("all_shots"):
        params["shots_limit"] = None
    if params["shots_limit"] is not None and params["shots_limit"] < 1:
        raise ValueError("--shots-limit must be at least 1")
    if params["plots"] < 3:
        raise ValueError("--plots must be at least 3 (setup, turn, resolution)")
    if params["shots"] < params["plots"]:
        raise ValueError(f"--shots must be at least the number of beats ({params['plots']})")
    params["shot_seconds"] = int(params.get("shot_seconds") or 10)
    if params["shot_seconds"] not in (5, 10, 15):
        raise ValueError("--shot-seconds must be 5, 10 or 15")
    return params


def _resolve_run(settings: Settings, stored: dict | None, given: dict | None) -> tuple[Settings, dict]:
    params = resolve_params(stored, given)
    params["video_backend"] = params["video_backend"] or settings.video_backend
    return replace(settings, video_backend=params["video_backend"]), params


def create(idea: str, *, title: str = "", params: dict | None = None,
           outputs: Path | None = None) -> Job:
    return Job.create(idea, title=title, params=resolve_params(None, params), outputs=outputs or ROOT / "outputs")


def run(idea: str | None = None, *, job: Job | None = None, from_stage: str | None = None,
        settings: Settings | None = None, params: dict | None = None, title: str = "",
        outputs: Path | None = None, report=print, revise_world: Path | None = None,
        regenerate_asset: bool = False, allow_stale: bool = False) -> Path:
    settings = settings or Settings.load()
    edit_mode = bool(revise_world) or regenerate_asset

    def prepare(stored):
        effective, resolved = _resolve_run(settings, stored, params)
        problems = (preflight(effective, mode="world" if revise_world else "image")
                    if edit_mode else preflight(effective))
        if problems:
            raise RuntimeError("WorldMax cannot start:\n  " + "\n  ".join(problems))
        return effective, resolved

    new_job = job is None
    if job is None:
        if idea is None:
            raise ValueError("supply an idea or an existing job")
        if from_stage:
            raise ValueError("--from only applies to an existing job (--job DIR)")
        if edit_mode:
            raise ValueError("--revise-world / --regenerate-asset need --job DIR")
        effective, resolved = prepare(None)
        job = create(idea, title=title, params=resolved, outputs=outputs)
        report(f"[pipeline] new job: {job}")
    with job.exclusive():
        if not new_job:
            report(f"[pipeline] resuming: {job}")
            effective, resolved = prepare(job.params)
            stale = set(job.stale)
            if from_stage:
                stale.difference_update(STAGES[STAGES.index(from_stage):])
                if from_stage == "script":
                    stale.discard("screenplay")
            if not edit_mode and stale and not allow_stale:
                stages = "、".join(sorted(stale))
                raise ValueError(
                    f"this job has edits that were not rebuilt yet ({stages}); "
                    f"run a rebuild from the web, or pass --allow-stale to ignore them")
            if from_stage:
                moved = job.archive(from_stage)
                report(f"[pipeline] redoing from {from_stage}; previous results moved to {moved}"
                       if moved else f"[pipeline] redoing from {from_stage}; nothing to move")
            job.update_params(resolved)
        return _execute(job, effective, report, revise_world, regenerate_asset)


def _execute(job: Job, settings: Settings, report, revise_world: Path | None,
             regenerate_asset: bool) -> Path:
    job.set_status("running", stage="world" if revise_world else ("assets" if regenerate_asset
                   else job.status.get("stage", "")))
    history = (job.root / "run.log").open("a", encoding="utf-8")

    def tee(line, _report=report, _history=history):
        # Every progress line also lands in the job directory: the web tails this
        # file for runs it did not start itself. `_report` already prints, so do
        # not print here as well.
        _history.write(line + "\n")
        _history.flush()
        _report(line)

    def stop_on_signal(signum, frame):
        raise KeyboardInterrupt(f"signal {signum}")

    previous_term = signal.signal(signal.SIGTERM, stop_on_signal)
    try:
        if revise_world:
            instruction = Path(revise_world).read_text(encoding="utf-8")
            chain = script_writer.load_chain(job)
            world_coder.revise_world(job, chain, instruction, settings, tee)
            job.set_status("done", stage="world", detail="world revised")
            return job.root
        if regenerate_asset:
            request_path = job.root / REGENERATE_REQUEST
            if not request_path.is_file():
                raise FileNotFoundError(f"{request_path} is missing; request a repaint from the web first")
            request = read_json(request_path)
            chain = script_writer.load_chain(job)
            lib = reference_assets.load_library(job)
            asset_edit.regenerate(settings, job, chain, lib, request, tee)
            request_path.unlink(missing_ok=True)
            job.set_status("done", stage="assets", detail="asset repainted")
            return job.root
        final = _stages(job, settings, tee)
        job.set_status("done", stage="final", detail=str(final))
        return final
    except KeyboardInterrupt:
        job.set_status("interrupted", stage=job.status.get("stage", ""),
                       detail="interrupted; finished work is kept")
        raise
    except Exception as exc:
        # `_stage` recorded the failure; add the one thing the user needs next.
        stage = job.status.get("stage", "")
        job.set_status("failed", stage=stage,
                       detail=f"{type(exc).__name__}: {exc}. " + RESUME_HINT.format(job=job.root))
        raise
    finally:
        signal.signal(signal.SIGTERM, previous_term)
        history.close()


def _stages(job: Job, settings: Settings, report) -> Path:
    p = job.params
    settings.shot_seconds = int(p.get("shot_seconds") or settings.shot_seconds)
    report(f"[pipeline] params: {json.dumps(p, ensure_ascii=False)} "
           f"({p['shots']} shots x {settings.shot_seconds} s = "
           f"{round(p['shots'] * shot_timing(settings.shot_seconds).duration)} s)")

    def script_stage():
        # A job created from a script imports it first; the normal writer then
        # reuses the two artifacts and marks the stage.
        if (job.meta.get("intake") or {}).get("mode"):
            script_intake.run(job, settings, report)
        return script_writer.run(
            job, plot_count=p["plots"], keywords=p["keywords"], visual_style=p["style"], genre=p["genre"],
            protagonist_seed=p["protagonist"], extra_requirements=p["extra"], settings=settings,
            report=report)

    chain, screenplay = _stage(job, "script", report, script_stage)
    # Intake / chain edits can change the beat count; keep the storyboard target legal.
    p = job.params
    target_shots = max(int(p["shots"]), len(chain.plots))
    target_shots = min(target_shots, 4 * len(chain.plots))
    if target_shots != int(p["shots"]):
        report(f"[pipeline] storyboard target adjusted to {target_shots} shots for {len(chain.plots)} beats")
        job.update_params({**p, "shots": target_shots})
        p = job.params
    shot_list = _stage(job, "storyboard", report, lambda: storyboard.run(
        job, chain, screenplay, target_shots=target_shots, settings=settings, report=report))
    world = _stage(job, "world", report, lambda: world_coder.build_world(
        job, chain, settings, shot_list, report))
    library = _stage(job, "assets", report, lambda: reference_assets.build_library(
        settings, job, chain, world, report))
    _stage(job, "shots", report, lambda: world_coder.code_shots(
        job, chain, shot_list, settings, limit=p["shots_limit"], report=report))
    # An older run may already have proxies and clips beyond the trial limit.
    # Pass the same explicit range to every consumer, including the final join.
    limit = p["shots_limit"]
    selected = replace(shot_list, shots=shot_list.shots[:limit]) if limit is not None else shot_list
    _stage(job, "references", report, lambda: reference_assets.run(
        settings, job, chain, selected, library, report=report, world=world))
    _stage(job, "video", report, lambda: video_producer.run(
        settings, job, chain, selected, report=report))
    final = _stage(job, "final", report, lambda: video_producer.assemble(
        job, selected, report=report))
    _summary(job, report)
    report(f"[pipeline] done: {final}")
    if p["shots_limit"] is not None and p["shots_limit"] < len(shot_list.shots):
        report(f"[pipeline] trial complete ({p['shots_limit']}/{len(shot_list.shots)} shots). "
               f"Finish the film: ./worldmax --job {shlex.quote(str(job.root))} --all-shots")
    return final


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="python -m agents.pipeline",
                                     description="WorldMax: one idea -> a long film, shot inside one coded world.")
    parser.add_argument("idea", nargs="?", help="the film idea in one sentence")
    parser.add_argument("--job", type=Path, metavar="DIR", help="resume an existing job directory")
    parser.add_argument("--from", dest="from_stage", choices=STAGES,
                        help="redo this stage and everything after it (old results go to archive/)")
    parser.add_argument("--create-only", action="store_true",
                        help="create the job, print its directory as JSON, and stop")
    parser.add_argument("--title", default="", help="working title")
    parser.add_argument("--plots", type=int, metavar="N", help=f"beats in the plot chain (default {DEFAULTS['plots']})")
    parser.add_argument("--shots", type=int, metavar="N",
                        help=f"target number of shots (default {DEFAULTS['shots']})")
    parser.add_argument("--shot-seconds", dest="shot_seconds", type=int, choices=(5, 10, 15),
                        help="length of one shot in seconds: 5, 10 (default) or 15")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--shots-limit", type=int, metavar="N",
                        help="only stage, render and join the first N shots (a cheap trial run)")
    scope.add_argument("--all-shots", action="store_true", help="clear a stored --shots-limit")
    parser.add_argument("--genre")
    parser.add_argument("--style", dest="style")
    parser.add_argument("--keywords", help="comma-separated keywords for the script writer")
    parser.add_argument("--protagonist", help="who the protagonist is")
    parser.add_argument("--extra", help="extra requirements for the script writer")
    parser.add_argument("--coder-backend", choices=CODER_BACKENDS,
                        help="override WORLDMAX_CODER_BACKEND for this invocation")
    parser.add_argument("--coder-auth", choices=CODER_AUTH_MODES,
                        help="use gateway API credentials or the coding CLI's local account for this invocation")
    parser.add_argument("--video-backend", choices=("api", "local"),
                        help="video rendering backend. API is the default. Local requires a GPU and checkpoint.")
    parser.add_argument("--revise-world", type=Path, metavar="FILE",
                        help="apply a natural-language revision to an existing world, then stop")
    parser.add_argument("--regenerate-asset", action="store_true",
                        help="repaint the asset in assets/regenerate_request.json, then stop")
    parser.add_argument("--allow-stale", action="store_true",
                        help="run even when web edits have not been rebuilt yet")
    parser.add_argument("--outputs", type=Path, default=ROOT / "outputs", help="where new jobs go")
    parser.add_argument("--dry-run", action="store_true",
                        help="check the environment and print the resolved parameters, then stop")
    args = parser.parse_args(argv)
    if (args.idea is None) == (args.job is None):
        parser.error("supply either an idea or --job DIR")
    if args.revise_world and args.regenerate_asset:
        parser.error("--revise-world and --regenerate-asset are separate operations")
    if (args.revise_world or args.regenerate_asset) and not args.job:
        parser.error("--revise-world / --regenerate-asset need --job DIR")
    if (args.revise_world or args.regenerate_asset) and args.from_stage:
        parser.error("--revise-world / --regenerate-asset cannot be combined with --from")

    given = {
        "plots": args.plots, "shots": args.shots, "genre": args.genre,
        "shots_limit": args.shots_limit, "all_shots": args.all_shots,
        "style": args.style, "extra": args.extra, "protagonist": args.protagonist,
        "video_backend": args.video_backend, "shot_seconds": args.shot_seconds,
        "keywords": [k.strip() for k in args.keywords.replace("，", ",").split(",") if k.strip()]
        if args.keywords else None,
    }
    try:
        job = Job.open(args.job) if args.job else None
        settings = Settings.load()
        if args.coder_backend:
            settings.coder_backend = args.coder_backend
        if args.coder_auth:
            settings.coder_auth = args.coder_auth
        if args.dry_run or args.create_only:
            if args.create_only and not args.dry_run and job is not None:
                parser.error("--create-only needs an idea, not --job")
            settings, resolved = _resolve_run(settings, job.params if job else None, given)
            mode = "world" if args.revise_world else "image" if args.regenerate_asset else "full"
            problems = preflight(settings, mode=mode)
            if args.dry_run:
                print(json.dumps({"params": resolved,
                                  "video_backend": settings.video_backend,
                                  "coder_backend": settings.coder_backend,
                                  "coder_auth": settings.coder_auth,
                                  "notes": ["Copilot checks access at runtime. Run 'copilot login' first."]
                                  if mode != "image" and settings.coder_backend == "copilot"
                                  and settings.coder_auth == "subscription" else [],
                                  "problems": problems}, ensure_ascii=False, indent=2))
                return
            if problems:
                raise RuntimeError("WorldMax cannot start:\n  " + "\n  ".join(problems))
            job = create(args.idea, title=args.title, params=resolved, outputs=args.outputs)
            print(json.dumps({"job": str(job.root)}, ensure_ascii=False))
            return
        run(args.idea, job=job, settings=settings, from_stage=args.from_stage, params=given, title=args.title,
            outputs=args.outputs, revise_world=args.revise_world,
            regenerate_asset=args.regenerate_asset, allow_stale=args.allow_stale)
    except ValueError as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        print("\ninterrupted; run again with --job to resume", file=sys.stderr)
        sys.exit(130)
    except Exception as exc:  # the job already recorded which stage failed
        print(f"\nWorldMax stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("finished work is kept; resume with: python -m agents.pipeline --job <job dir>",
              file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
