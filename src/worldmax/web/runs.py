"""Single-event-loop registry for workspace-owned workers and SSE clients."""

import asyncio
import json
import os
import signal
import sys
from collections import deque
from contextlib import contextmanager

from fastapi import HTTPException

from worldmax.core.config import ROOT, Settings
from worldmax.core.runlog import redact


ACK_TIMEOUT = 120
STOP_GRACE = 10


def terminate(child, *, force=False):
    try:
        if os.name == "posix":
            # Workers run in private sessions, separate from the server and CLI jobs.
            os.killpg(child.pid, signal.SIGKILL if force else signal.SIGTERM)
        elif force:
            child.kill()
        else:
            child.terminate()
    except ProcessLookupError:
        pass


async def stop_group(child):
    """Wait for the private process group, including descendants that close their pipes."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + STOP_GRACE
    while loop.time() < deadline:
        if os.name == "posix":
            try:
                os.killpg(child.pid, 0)
            except ProcessLookupError:
                return
        elif child.returncode is not None:
            return
        await asyncio.sleep(min(0.05, max(0, deadline - loop.time())))
    terminate(child, force=True)


class Runs:
    def __init__(self):
        self.active = {}
        self.lines = {}
        self.errors = {}
        self.busy = set()
        self.subscribers = set()
        self.watchers = set()
        self.stopping = {}
        self.closing = False

    def send(self, kind="jobs_changed", **fields):
        data = json.dumps(dict(type=kind, **fields))
        for queue in self.subscribers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(data)

    async def events(self):
        queue = asyncio.Queue(maxsize=256)
        self.subscribers.add(queue)
        try:
            yield 'data: {"type":"hello","jobs":[]}\n\n'
            while True:
                try:
                    yield "data: " + await asyncio.wait_for(queue.get(), 15) + "\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            self.subscribers.remove(queue)

    def state(self, job):
        name = job.root.name
        active = name in self.active
        external = not active and bool(job.running_pid)
        return dict(
            running=active or external, external=external, error="" if external else self.errors.get(name, "")
        )

    def logs(self, job):
        return list(self.lines.get(job.root.name, ()))

    @contextmanager
    def reserve(self, job):
        name = job.root.name
        if name in self.busy or self.state(job)["running"]:
            raise HTTPException(409, "The job is running or being edited.")
        self.busy.add(name)
        try:
            yield
        finally:
            self.busy.remove(name)

    async def start(self, job, *flags, rebuild=None):
        name = job.root.name
        if self.closing:
            raise HTTPException(503, "Workspace is shutting down")
        args = ["worldmax.app.pipeline", "resume", str(job.root), *flags]
        if rebuild is not None:
            args = ["worldmax.app.web_rebuild", str(job.root)]
        settings = Settings.load()
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            "-u",
            "-m",
            *args,
            cwd=ROOT,
            env=dict(os.environ, PYTHONIOENCODING="utf-8"),
            stdin=asyncio.subprocess.PIPE if rebuild is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=os.name == "posix",
            limit=4 << 20,
        )
        self.active[name] = child
        self.lines[name] = deque(maxlen=600)
        self.errors.pop(name, None)
        self.send()
        ack = asyncio.get_running_loop().create_future() if rebuild is not None else None
        task = asyncio.create_task(self._watch(name, child, ack, settings))
        self.watchers.add(task)
        task.add_done_callback(self.watchers.discard)
        if ack is None:
            return {"started": True}
        assert child.stdin is not None
        child.stdin.write(json.dumps(rebuild).encode())
        child.stdin.close()
        try:
            result = await asyncio.wait_for(asyncio.shield(ack), ACK_TIMEOUT)
        except asyncio.TimeoutError:
            if self.active.get(name) is child:
                self.stop(name)
            raise HTTPException(504, "Rebuild not confirmed. Check the job log before retrying.") from None
        if not result.get("ok"):
            raise HTTPException(422, result.get("error") or "Could not start rebuild")
        return dict(result, started=True)

    async def _watch(self, name, child, ack, settings):
        async def drain(stream, response=False):
            while True:
                try:
                    data = await stream.readline()
                except ValueError:  # Skip oversized worker output, keep draining the pipe.
                    continue
                if not data:
                    break
                line = data.decode("utf-8", "replace").rstrip()
                if response and ack is not None and not ack.done():
                    try:
                        message = json.loads(line)
                    except ValueError:
                        message = None
                    if isinstance(message, dict) and "ok" in message:
                        if message["ok"]:
                            ack.set_result(message)
                        else:
                            self.errors[name] = redact(message.get("error") or "Rebuild failed", settings)
                        continue
                if line:
                    safe = redact(line, settings)
                    self.lines[name].append(safe)
                    self.send("log", job=name, line=safe)

        await asyncio.gather(drain(child.stdout, True), drain(child.stderr))
        code = await child.wait()
        stopping = self.stopping.get(name)
        if stopping:
            await stopping
            self.stopping.pop(name)
        self.active.pop(name)
        self.lines.pop(name)
        if code and not stopping:
            self.errors.setdefault(name, f"pipeline exited with code {code}")
        if ack is not None and not ack.done():
            ack.set_result(dict(ok=False, error=self.errors.get(name)))
        self.send()

    def stop(self, name):
        child = self.active.get(name)
        if child is None:
            raise HTTPException(409, "No active workspace process for this job.")
        if name in self.stopping:
            return

        terminate(child)
        self.stopping[name] = asyncio.create_task(stop_group(child))

    async def shutdown(self):
        self.closing = True
        for name in list(self.active):
            self.stop(name)
        if self.watchers:
            await asyncio.gather(*self.watchers)
