"""Run or resume one film under a job lock, using the stage order in core.workflow."""

from __future__ import annotations

import argparse
import json
import shlex
import signal
import sys
import time
from dataclasses import replace
from pathlib import Path

from worldmax.app import rebuild
from worldmax.app.doctor import tool_checks
import worldmax.agents.reference_assets as reference_assets
import worldmax.agents.script_writer as script_writer
import worldmax.agents.script_writer.intake as script_intake
import worldmax.agents.storyboard as storyboard
import worldmax.agents.video_producer as video_producer
import worldmax.agents.world_coder as world_coder
from worldmax.agents.reference_assets import asset_edit
from worldmax.core.config import (
    CODER_AUTH_MODES,
    CODER_BACKENDS,
    DEFAULT_SHOT_SECONDS,
    SHOT_SECONDS_CHOICES,
    VIDEO_BACKENDS,
    ROOT,
    Settings,
    shot_timing,
)
from worldmax.core import runlog
from worldmax.core.job import STAGES, Job
from worldmax.core.jsonutil import read_json
from worldmax.core.profiles import apply_profiles, load_profiles
from worldmax.core.workflow import DEFAULTS, shot_target

RESUME_HINT = "resume with: ./worldmax resume {job}"
REGENERATE_REQUEST = "assets/regenerate_request.json"


def preflight(settings: Settings, *, mode: str = "full") -> list[str]:
    """Check local dependencies and configuration for the requested operation."""
    problems = settings.gateway_problems(mode)
    for _, errors in tool_checks(settings, mode):
        problems.extend(errors)
    return problems


def _summary(job: Job, report) -> None:
    """The run's stage table: what ran, how long it took, what it produced."""
    stages = job.meta.get("stages") or {}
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
        with runlog.span("stage", stage=name):
            result = work()
    except BaseException as exc:
        job.stage_failed(name, runlog.redact(f"{type(exc).__name__}: {exc}"))
        raise
    elapsed = time.monotonic() - started
    report(f"[pipeline] {name} finished in {elapsed / 60:.1f} min")
    return result


def resolve_params(stored: dict | None, given: dict | None) -> dict:
    """Defaults, then what the job stored, then what was given now (``None`` = not given)."""
    params: dict = dict(DEFAULTS)
    params.update({k: v for k, v in (stored or {}).items() if k in DEFAULTS})
    params.update({k: v for k, v in (given or {}).items() if k in DEFAULTS and v is not None})
    if given and given.get("all_shots"):
        params["shots_limit"] = None
    if params["shots_limit"] is not None and params["shots_limit"] < 1:
        raise ValueError("--shots-limit must be at least 1")
    # Imports and validated edits store the actual beat count (possibly 1–2).
    # The three-beat minimum applies to new creative requests and overrides.
    existing_count = (stored or {}).get("plots")
    if params["plots"] < 1 or (params["plots"] < 3 and params["plots"] != existing_count):
        raise ValueError("--plots must be at least 3 (setup, turn, resolution)")
    if params["shots"] < params["plots"]:
        raise ValueError(f"--shots must be at least the number of beats ({params['plots']})")
    params["shot_seconds"] = int(params.get("shot_seconds") or DEFAULT_SHOT_SECONDS)
    if params["shot_seconds"] not in SHOT_SECONDS_CHOICES:
        raise ValueError("--shot-seconds must be 5, 10 or 15")
    return params


PROFILE_IDS = ("gateway_id", "agent_id", "video_id")


def _pin_defaults(params: dict, profiles: dict) -> None:
    for key in PROFILE_IDS:
        if params.get(key):
            continue
        default = profiles["defaults"].get(key)
        if key == "video_id" and default and params.get("video_backend"):
            # An explicit backend (e.g. --video-backend local) can opt out of a different default.
            if not any(
                v["id"] == default and v["backend"] == params["video_backend"] for v in profiles["videos"]
            ):
                continue
        params[key] = default or None


def resolve_run(
    settings: Settings,
    stored: dict | None,
    given: dict | None,
    *,
    coder_backend: str | None = None,
    coder_auth: str | None = None,
) -> tuple[Settings, dict]:
    params = resolve_params({"shot_seconds": settings.shot_seconds, **(stored or {})}, given)
    if stored is None or any(params.get(key) for key in PROFILE_IDS):
        profiles = load_profiles()
        if stored is None:
            _pin_defaults(params, profiles)
        selection = {key: params[key] for key in PROFILE_IDS}
        if any(selection.values()):
            settings = apply_profiles(settings, profiles, **selection).with_environment(ROOT)
    if params["video_id"]:
        # A pinned video service defines its own backend.
        params["video_backend"] = settings.video_backend
    else:
        params["video_backend"] = params["video_backend"] or settings.video_backend
    effective = replace(settings, video_backend=params["video_backend"])
    if coder_backend:
        effective.coder_backend = coder_backend
    if coder_auth:
        effective.coder_auth = coder_auth
    return effective, params


def create(idea: str, *, title: str = "", params: dict | None = None, outputs: Path | None = None) -> Job:
    resolved = resolve_params(None, params)
    _pin_defaults(resolved, load_profiles())
    return Job.create(idea, title=title, params=resolved, outputs=outputs or ROOT / "outputs")


def run(
    idea: str | None = None,
    *,
    job: Job | None = None,
    from_stage: str | None = None,
    settings: Settings | None = None,
    params: dict | None = None,
    title: str = "",
    outputs: Path | None = None,
    report=print,
    revise_world: Path | None = None,
    regenerate_asset: bool = False,
    allow_stale: bool = False,
    rebuild_request: dict | None = None,
    on_rebuilt=None,
    coder_backend: str | None = None,
    coder_auth: str | None = None,
) -> Path:
    settings = settings or Settings.load()
    edit_mode = bool(revise_world) or regenerate_asset

    if rebuild_request is not None and (job is None or edit_mode or from_stage):
        raise ValueError("Scoped rebuilds require an existing job and no other edit mode.")

    def prepare(stored):
        effective, resolved = resolve_run(
            settings, stored, params, coder_backend=coder_backend, coder_auth=coder_auth
        )
        problems = (
            preflight(effective, mode="world" if revise_world else "image")
            if edit_mode
            else preflight(effective)
        )
        if problems:
            raise RuntimeError("WorldMax cannot start:\n  " + "\n  ".join(problems))
        return effective, resolved

    new_job = job is None
    if job is None:
        if idea is None:
            raise ValueError("supply an idea or an existing job")
        if from_stage:
            raise ValueError("--from only applies to an existing job (resume DIR)")
        if edit_mode:
            raise ValueError("--revise-world / --regenerate-asset need an existing job (resume DIR)")
        effective, resolved = prepare(None)
        job = Job.create(idea, title=title, params=resolved, outputs=outputs)
        report(f"[pipeline] new job: {job}")
    operation = (
        "generate"
        if new_job
        else "revise_world"
        if revise_world
        else "regenerate_asset"
        if regenerate_asset
        else "rebuild"
        if from_stage or rebuild_request is not None
        else "resume"
    )
    with job.exclusive(), runlog.recording(job.root, operation, report=report, settings=settings) as report:
        if not new_job:
            report(f"[pipeline] resuming: {job}")
            with runlog.span("preflight"):
                effective, resolved = prepare(job.params)
            if rebuild_request is not None:
                selected = rebuild.execute(job, rebuild_request)
                runlog.event("rebuild", stages=selected["stages"], archived=bool(selected["archived"]))
                if on_rebuilt:
                    on_rebuilt(selected)
            stale = set(job.stale)
            if from_stage:
                stale.difference_update(STAGES[STAGES.index(from_stage) :])
                if from_stage == "script":
                    stale.discard("screenplay")
            if not edit_mode and stale and not allow_stale:
                stages = "、".join(sorted(stale))
                raise ValueError(
                    f"this job has edits that were not rebuilt yet ({stages}); "
                    f"run a rebuild from the web, or pass --allow-stale to ignore them"
                )
            if from_stage:
                moved = job.archive(from_stage)
                runlog.event("rebuild", stage=from_stage, archived=bool(moved))
                report(
                    f"[pipeline] redoing from {from_stage}; previous results moved to {moved}"
                    if moved
                    else f"[pipeline] redoing from {from_stage}; nothing to move"
                )
            # Resume overrides choose services for this execution, not subsequent runs.
            stored = job.params
            transient = (*PROFILE_IDS, "video_backend") if resolved["video_id"] else PROFILE_IDS
            persisted = {k: v for k, v in resolved.items() if k not in transient}
            persisted.update({k: stored[k] for k in transient if k in stored})
            job.update_params(persisted)
        runlog.event(
            "settings",
            video_backend=effective.video_backend,
            coder_backend=effective.coder_backend,
            coder_auth=effective.coder_auth,
            **{k: resolved[k] for k in ("plots", "shots", "shot_seconds", "shots_limit")},
        )
        return _execute(job, effective, report, revise_world, regenerate_asset)


def _execute(job: Job, settings: Settings, report, revise_world: Path | None, regenerate_asset: bool) -> Path:
    job.set_status(
        "running",
        stage="world" if revise_world else ("assets" if regenerate_asset else job.status.get("stage", "")),
    )

    def stop_on_signal(signum, frame):
        raise KeyboardInterrupt(f"signal {signum}")

    previous_term = signal.signal(signal.SIGTERM, stop_on_signal)
    try:
        if revise_world:
            instruction = Path(revise_world).read_text(encoding="utf-8")
            chain = script_writer.load_chain(job)
            world_coder.revise_world(job, chain, instruction, settings, report)
            job.set_status("done", stage="world", detail="world revised")
            return job.root
        if regenerate_asset:
            request_path = job.root / REGENERATE_REQUEST
            if not request_path.is_file():
                raise FileNotFoundError(f"{request_path} is missing; request a repaint from the web first")
            request = read_json(request_path)
            chain = script_writer.load_chain(job)
            lib = reference_assets.load_library(job)
            asset_edit.regenerate(settings, job, chain, lib, request, report)
            request_path.unlink(missing_ok=True)
            job.set_status("done", stage="assets", detail="asset repainted")
            return job.root
        final = _stages(job, settings, report)
        job.set_status("done", stage="final", detail=str(final))
        return final
    except KeyboardInterrupt:
        job.set_status(
            "interrupted", stage=job.status.get("stage", ""), detail="interrupted; finished work is kept"
        )
        raise
    except Exception as exc:
        # `_stage` recorded the failure; add the one thing the user needs next.
        stage = job.status.get("stage", "")
        job.set_status(
            "failed",
            stage=stage,
            detail=runlog.redact(f"{type(exc).__name__}: {exc}. ")
            + RESUME_HINT.format(job=shlex.quote(str(job.root))),
        )
        raise
    finally:
        signal.signal(signal.SIGTERM, previous_term)


def _stages(job: Job, settings: Settings, report) -> Path:
    p = job.params
    settings.shot_seconds = int(p.get("shot_seconds") or settings.shot_seconds)
    report(
        f"[pipeline] video={settings.video_backend} limit={p['shots_limit']} "
        f"({p['shots']} shots x {settings.shot_seconds} s = "
        f"{round(p['shots'] * shot_timing(settings.shot_seconds).duration)} s)"
    )

    def script_stage():
        # A job created from a script imports it first; the normal writer then
        # reuses the two artifacts and marks the stage.
        if (job.meta.get("intake") or {}).get("mode"):
            script_intake.run(job, settings, report)
        return script_writer.run(
            job,
            plot_count=p["plots"],
            keywords=p["keywords"],
            visual_style=p["style"],
            genre=p["genre"],
            protagonist_seed=p["protagonist"],
            extra_requirements=p["extra"],
            settings=settings,
            report=report,
        )

    chain, screenplay = _stage(job, "script", report, script_stage)
    # Intake / chain edits can change the beat count; keep the storyboard target legal.
    p = job.params
    target_shots = shot_target(len(chain.plots), int(p["shots"]))
    if target_shots != int(p["shots"]):
        report(f"[pipeline] storyboard target adjusted to {target_shots} shots for {len(chain.plots)} beats")
        job.update_params({**p, "shots": target_shots})
        p = job.params
    shot_list = _stage(
        job,
        "storyboard",
        report,
        lambda: storyboard.run(
            job, chain, screenplay, target_shots=target_shots, settings=settings, report=report
        ),
    )
    world = _stage(
        job, "world", report, lambda: world_coder.build_world(job, chain, settings, shot_list, report)
    )
    library = _stage(
        job, "assets", report, lambda: reference_assets.build_library(settings, job, chain, world, report)
    )
    _stage(
        job,
        "shots",
        report,
        lambda: world_coder.code_shots(
            job, chain, shot_list, settings, limit=p["shots_limit"], report=report
        ),
    )
    # Limit every consumer, including the final join, even when more clips exist.
    limit = p["shots_limit"]
    selected = replace(shot_list, shots=shot_list.shots[:limit]) if limit is not None else shot_list
    _stage(
        job,
        "references",
        report,
        lambda: reference_assets.run(settings, job, chain, selected, library, report=report, world=world),
    )
    _stage(job, "video", report, lambda: video_producer.run(settings, job, chain, selected, report=report))
    final = _stage(job, "final", report, lambda: video_producer.assemble(job, selected, report=report))
    _summary(job, report)
    report(f"[pipeline] done: {final}")
    if p["shots_limit"] is not None and p["shots_limit"] < len(shot_list.shots):
        report(
            f"[pipeline] trial complete ({p['shots_limit']}/{len(shot_list.shots)} shots). "
            f"Finish the film: ./worldmax resume {shlex.quote(str(job.root))} --all-shots"
        )
    return final


def _parse_args(argv) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    command = argv[0] if argv and argv[0] in ("generate", "resume") else None
    if command:
        argv = argv[1:]
    parser = argparse.ArgumentParser(
        prog=f"./worldmax {command}" if command else "python -m worldmax.app.pipeline",
        description=(
            "Continue a job with the saved shot limit. Use --all-shots to finish the film."
            if command == "resume"
            else "Generate a film from an idea. Generation may incur charges."
        ),
    )
    parser.set_defaults(
        idea=None,
        job=None,
        from_stage=None,
        create_only=False,
        title="",
        outputs=ROOT / "outputs",
        revise_world=None,
        regenerate_asset=False,
        allow_stale=False,
    )
    if command == "resume":
        parser.add_argument("job", type=Path, metavar="DIR", help="existing job directory")
    elif command == "generate":
        parser.add_argument("idea", metavar="IDEA", help="the film idea in one sentence")
    else:
        parser.add_argument("idea", nargs="?", help="the film idea in one sentence")
        parser.add_argument("--job", type=Path, metavar="DIR", help="resume an existing job directory")
    if command != "resume":
        parser.add_argument(
            "--create-only", action="store_true", help="create the job, print its directory as JSON, and stop"
        )
        parser.add_argument("--title", help="working title")
        parser.add_argument("--outputs", type=Path, help="where new jobs go")

    def default(key):
        if key == "shot_seconds" and command != "resume":
            return f"configured default or {DEFAULT_SHOT_SECONDS}"
        return "saved value" if command == "resume" else f"default {DEFAULTS[key]}"

    parser.add_argument(
        "--plots", type=int, metavar="N", help=f"beats in the plot chain ({default('plots')})"
    )
    parser.add_argument("--shots", type=int, metavar="N", help=f"target number of shots ({default('shots')})")
    parser.add_argument(
        "--shot-seconds",
        dest="shot_seconds",
        type=int,
        choices=SHOT_SECONDS_CHOICES,
        help=f"length of one shot in seconds ({default('shot_seconds')})",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument(
        "--shots-limit",
        type=int,
        metavar="N",
        help="only stage, render and join the first N shots (a cheap trial run)",
    )
    if command != "generate":
        scope.add_argument(
            "--all-shots", action="store_true", help="clear the saved limit and finish the film"
        )
    else:
        parser.set_defaults(all_shots=False)
    parser.add_argument("--genre")
    parser.add_argument("--style", dest="style")
    parser.add_argument("--keywords", help="comma-separated keywords for the script writer")
    parser.add_argument("--protagonist", help="who the protagonist is")
    parser.add_argument("--extra", help="extra requirements for the script writer")
    parser.add_argument(
        "--coder-backend", choices=CODER_BACKENDS, help="override WORLDMAX_CODER_BACKEND for this invocation"
    )
    parser.add_argument(
        "--coder-auth",
        choices=CODER_AUTH_MODES,
        help="use gateway API credentials or the coding CLI's local account for this invocation",
    )
    parser.add_argument(
        "--video-backend",
        choices=VIDEO_BACKENDS,
        help="override the video backend. Local requires a GPU and checkpoint.",
    )
    scope_help = "saved for new jobs; applies only to this run on resume"
    parser.add_argument("--gateway-id", help=f"gateway profile ID; {scope_help}")
    parser.add_argument("--agent-id", help=f"coding agent profile ID; {scope_help}")
    parser.add_argument("--video-id", help=f"video service ID (selects backend); {scope_help}")
    if command != "generate":
        parser.add_argument(
            "--from",
            dest="from_stage",
            choices=STAGES,
            help="redo this stage and everything after it (old results go to archive/)",
        )
        parser.add_argument(
            "--revise-world",
            type=Path,
            metavar="FILE",
            help="apply a natural-language revision to an existing world, then stop",
        )
        parser.add_argument(
            "--regenerate-asset",
            action="store_true",
            help="repaint the asset in assets/regenerate_request.json, then stop",
        )
        parser.add_argument(
            "--allow-stale", action="store_true", help="run even when web edits have not been rebuilt yet"
        )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="check the environment and print the resolved parameters, then stop",
    )
    args = parser.parse_args(argv)
    if (args.idea is None) == (args.job is None):
        parser.error("supply an idea to generate or a directory to resume")
    if args.revise_world and args.regenerate_asset:
        parser.error("--revise-world and --regenerate-asset are separate operations")
    if (args.revise_world or args.regenerate_asset) and not args.job:
        parser.error("--revise-world / --regenerate-asset need an existing job (resume DIR)")
    if (args.revise_world or args.regenerate_asset) and args.from_stage:
        parser.error("--revise-world / --regenerate-asset cannot be combined with --from")

    if args.create_only and not args.dry_run and args.job is not None:
        parser.error("--create-only requires a new idea")
    return parser, args


def main(argv=None) -> None:
    parser, args = _parse_args(sys.argv[1:] if argv is None else argv)
    given = {
        "plots": args.plots,
        "shots": args.shots,
        "genre": args.genre,
        "shots_limit": args.shots_limit,
        "all_shots": args.all_shots,
        "style": args.style,
        "extra": args.extra,
        "protagonist": args.protagonist,
        "video_backend": args.video_backend,
        "gateway_id": args.gateway_id,
        "agent_id": args.agent_id,
        "video_id": args.video_id,
        "shot_seconds": args.shot_seconds,
        "keywords": [k.strip() for k in args.keywords.replace("，", ",").split(",") if k.strip()]
        if args.keywords
        else None,
    }
    settings = None
    try:
        job = Job.open(args.job) if args.job else None
        settings = Settings.load()
        if args.dry_run or args.create_only:
            settings, resolved = resolve_run(
                settings,
                job.params if job else None,
                given,
                coder_backend=args.coder_backend,
                coder_auth=args.coder_auth,
            )
            mode = "world" if args.revise_world else "image" if args.regenerate_asset else "full"
            problems = preflight(settings, mode=mode)
            if args.dry_run:
                print(
                    json.dumps(
                        {
                            "params": resolved,
                            "video_backend": settings.video_backend,
                            "coder_backend": settings.coder_backend,
                            "coder_auth": settings.coder_auth,
                            "notes": ["Copilot checks access at runtime. Run 'copilot login' first."]
                            if mode != "image"
                            and settings.coder_backend == "copilot"
                            and settings.coder_auth == "subscription"
                            else [],
                            "problems": problems,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return
            if problems:
                raise RuntimeError("WorldMax cannot start:\n  " + "\n  ".join(problems))
            job = create(args.idea, title=args.title, params=resolved, outputs=args.outputs)
            print(json.dumps({"job": str(job.root)}, ensure_ascii=False))
            return
        run(
            args.idea,
            job=job,
            settings=settings,
            from_stage=args.from_stage,
            params=given,
            title=args.title,
            outputs=args.outputs,
            revise_world=args.revise_world,
            regenerate_asset=args.regenerate_asset,
            allow_stale=args.allow_stale,
            coder_backend=args.coder_backend,
            coder_auth=args.coder_auth,
        )
    except ValueError as exc:
        parser.error(runlog.redact(str(exc), settings))
    except KeyboardInterrupt:
        print("\ninterrupted; continue with ./worldmax resume DIR", file=sys.stderr)
        sys.exit(130)
    except Exception as exc:  # the job already recorded which stage failed
        print(
            f"\nWorldMax stopped: {type(exc).__name__}: {runlog.redact(str(exc), settings)}", file=sys.stderr
        )
        print("finished work is kept; resume with: ./worldmax resume DIR", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
