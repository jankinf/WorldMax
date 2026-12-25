"""An interrupted run can be diagnosed without copying prompts or credentials."""
import json
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from unittest.mock import patch

import pytest

from worldmax.app import pipeline
from worldmax.core import runlog
from worldmax.core.config import Settings


def records(root):
    return [[json.loads(line) for line in file.read_text().splitlines()]
            for file in sorted((root / "logs").glob("*.jsonl"))]


def test_recording_without_console_callback(tmp_path):
    with runlog.recording(tmp_path, "run") as progress:
        progress("saved progress")
    assert "saved progress" in (tmp_path / "run.log").read_text()


def test_failure_resume_and_preflight(tmp_path):
    settings = Settings(api_key="private-key", video_api_key="video-secret", coder_api_key="coder-secret")
    job = pipeline.create("private-idea", outputs=tmp_path, params={"extra": "private-input"})
    private = "private-key video-secret coder-secret https://example.org/?token=hidden Bearer token-hidden"
    lines = []

    def fail(job, settings, report):
        report(private)
        def stop():
            raise RuntimeError(private)
        pipeline._stage(job, "video", report, stop)

    with patch.object(pipeline, "preflight", return_value=["missing"]):
        with pytest.raises(RuntimeError):
            pipeline.run(job=job, settings=settings, report=lines.append)
    with patch.object(pipeline, "preflight", return_value=[]):
        with patch.object(pipeline, "_stages", side_effect=fail), pytest.raises(RuntimeError):
            pipeline.run(job=job, settings=settings, report=lines.append)
        with patch.object(pipeline, "_stages", return_value=job.final_video_path):
            pipeline.run(job=job, settings=settings, report=lines.append)
    runs = records(job.root)
    assert [r[-1]["event"] for r in runs] == ["run.failed", "run.failed", "run.done"]
    assert len({r[0]["run_id"] for r in runs}) == 3
    assert runs[0][-2]["event"] == "preflight.failed"
    failure = runs[1][-2]
    assert failure["event"] == "stage.failed" and failure["stage"] == "video"
    assert failure["error"] == "RuntimeError" and failure["frames"][-1]["function"] == "stop"
    assert "private-" not in str(runs)
    for value in ("private-key", "video-secret", "coder-secret", "hidden"):
        assert value not in str(runs) + (job.root / "run.log").read_text() + str(lines) + str(job.meta)


def test_parallel_events_and_interrupt(tmp_path):
    def task(idx):
        with runlog.span("clip", shot=idx):
            runlog.event("task.resumed")

    with pytest.raises(KeyboardInterrupt), runlog.recording(tmp_path, "resume"):
        with runlog.span("stage", stage="video"), ThreadPoolExecutor(4) as pool:
            futures = [pool.submit(copy_context().run, task, i) for i in range(20)]
            for f in futures:
                f.result()
            raise KeyboardInterrupt()
    runlog.event("outside")
    events, = records(tmp_path)
    assert events[-1]["event"] == "run.interrupted"
    assert sorted(e["shot"] for e in events if e["event"] == "task.resumed" and e["stage"] == "video") == list(range(20))


def test_asset_failures_can_be_located_without_logging_labels(tmp_path):
    from worldmax.agents.reference_assets.library import AssetError, _parallel

    def fail():
        raise ValueError("private-image")

    with pytest.raises(AssetError), runlog.recording(tmp_path, "resume"):
        _parallel([("private-name", fail), ("another", lambda: None)], 2, lambda _: None)
    events, = records(tmp_path)
    failure, = [row for row in events if row["event"] == "asset.failed"]
    assert failure["item"] == 0 and failure["error"] == "ValueError"
    assert "private-" not in str(events)
    assert any(f["file"] == "agents/reference_assets/library.py" for f in failure["frames"])


def test_diagnostics_read_previous_runs_and_incomplete_logs(tmp_path, capsys):
    from worldmax.cli import main

    with runlog.recording(tmp_path, "edit"):
        runlog.event("asset.reused")
    with pytest.raises(ValueError), runlog.recording(tmp_path, "resume"):
        with runlog.span("stage", stage="video", shot=2):
            runlog.event("task.poll_retry")
            raise ValueError("private")
    latest = sorted((tmp_path / "logs").glob("*.jsonl"))[-1]
    with latest.open("ab") as stream:
        stream.write(b'{"unfinished":')
    assert main(["inspect", str(tmp_path)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["first_error"]["shot"] == 2
    assert summary["counts"]["task.poll_retry"] == 1
    assert summary["stage_ms"]["video"] >= 0
    assert "private" not in str(summary)
    main(["logs", str(tmp_path), "--level", "error"])
    output = capsys.readouterr().out
    assert "stage.failed" in output and "retry" not in output and "private" not in output
    main(["inspect", str(tmp_path), "--all"])
    history = json.loads(capsys.readouterr().out)
    assert [item["status"] for item in history] == ["done", "failed"]
    main(["logs", str(tmp_path), "--all"])
    assert "asset.reused" in capsys.readouterr().out
