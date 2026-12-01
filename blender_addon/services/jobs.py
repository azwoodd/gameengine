# SPDX-License-Identifier: GPL-3.0-or-later
"""Background subprocess jobs polled from the UI thread (pure Python, no bpy).

Reader threads only move bytes from pipes into queues; they never touch Blender data. The add-on's timer
(services/tasks.py) calls poll() on the main thread, which is where results are applied."""
from collections import deque
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

LOG_LINES = 400


def _reader(stream, sink, name):
    try:
        for raw in iter(stream.readline, b""):
            sink.put((name, raw.decode("utf8", "replace").rstrip("\r\n")))
    finally:
        sink.put((name, None))


class ProcessJob:
    """One child process. States: pending, running, done, failed, cancelled."""

    def __init__(self, title, command, *, cwd=None, env=None, cancel_file=None, timeout=None, on_line=None):
        self.title = title
        self.command = [str(c) for c in command]
        self.cwd = cwd
        # V1.4: Python workers write UTF-8 to their pipes and default to UTF-8 for files they open, whatever the
        # Windows code page (V1.3 defect U01: chunk.json written as cp1252 blanked the Geo / Chunks panel).
        self.env = dict(env if env is not None else os.environ)
        self.env["PYTHONUTF8"] = "1"
        self.env["PYTHONIOENCODING"] = "utf-8"
        self.cancel_file = Path(cancel_file) if cancel_file else None
        self.timeout = timeout
        self.on_line = on_line
        self.state = "pending"
        self.returncode = None
        self.stdout = deque(maxlen=LOG_LINES)
        self.stderr = deque(maxlen=LOG_LINES)
        self.progress = None
        self.message = ""
        self._proc = None
        self._lines = queue.Queue()
        self._open = 0
        self._started = None
        self._cancel_at = None
        self._terminated = False

    def start(self):
        flags = 0
        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(self.command, cwd=self.cwd, env=self.env, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        except OSError as error:
            self.state, self.message = "failed", f"could not start {Path(self.command[0]).name}: {error}"
            return self
        self._started = time.monotonic()
        self.state = "running"
        for stream, name in ((self._proc.stdout, "stdout"), (self._proc.stderr, "stderr")):
            threading.Thread(target=_reader, args=(stream, self._lines, name), daemon=True).start()
            self._open += 1
        return self

    def _drain(self):
        while True:
            try:
                name, line = self._lines.get_nowait()
            except queue.Empty:
                return
            if line is None:
                self._open -= 1
                continue
            (self.stdout if name == "stdout" else self.stderr).append(line)
            if self.on_line is not None:
                try:
                    self.on_line(self, name, line)
                except Exception as error:  # a bad progress line must not kill the job
                    self.message = f"progress parse error: {error}"

    def poll(self):
        """Advance; returns True once finished (any terminal state)."""
        if self.state != "running":
            return self.state != "pending"
        self._drain()
        now = time.monotonic()
        last = getattr(self, "last_event", None)
        if last is not None and now - last > STALL_S:   # V1.4: say how long nothing has arrived (still running)
            self.message = f"{getattr(self, 'event_message', '')} - no new data for {now - last:.0f} s " \
                           "(still running; Cancel to stop)"
        if self.timeout and now - self._started > self.timeout and self._cancel_at is None:
            self.message = f"timed out after {self.timeout:.0f} s"
            self.cancel(grace=2.0)
        if self._cancel_at is not None and now > self._cancel_at and self._proc.poll() is None:
            if not self._terminated:
                self._proc.terminate()
                self._terminated = True
                self._cancel_at = now + 5.0
            else:
                self._proc.kill()
        code = self._proc.poll()
        if code is None:
            return False
        deadline = time.monotonic() + 2.0
        while self._open > 0 and time.monotonic() < deadline:
            self._drain()
            time.sleep(0.01)
        self._drain()
        for stream in (self._proc.stdout, self._proc.stderr):
            try:
                stream.close()
            except OSError:
                pass
        self.returncode = code
        if self._cancel_at is not None and code != 0:
            self.state = "cancelled"
        else:
            self.state = "done" if code == 0 else "failed"
        return True

    def cancel(self, grace=10.0):
        """Ask the child to stop: create the cancel file if it has one, then terminate after `grace` seconds."""
        if self.state != "running":
            if self.state == "pending":
                self.state = "cancelled"
            return
        if self.cancel_file is not None:
            try:
                self.cancel_file.parent.mkdir(parents=True, exist_ok=True)
                self.cancel_file.write_text("cancel\n", encoding="utf-8", newline="\n")
            except OSError:
                grace = 0.0
        else:
            grace = 0.0
        self._cancel_at = time.monotonic() + grace

    def wait(self, timeout=None):
        """Blocking helper for tests and command-line use (never called from Blender's UI)."""
        end = None if timeout is None else time.monotonic() + timeout
        while not self.poll():
            if end is not None and time.monotonic() > end:
                self.cancel(grace=0)
            time.sleep(0.05)
        return self

    def last_json(self):
        for line in reversed(self.stdout):
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except ValueError:
                    continue
        return None

    def tail(self, n=8):
        lines = list(self.stderr)[-n:] or list(self.stdout)[-n:]
        return "\n".join(lines)


STALL_S = 60.0


def geo_progress(job, stream, line):
    """on_line handler for geo_worker progress events ({"progress": {...}} on stderr, V1.4): stage, dataset,
    counts or bytes against a total (None = unknown, shown as such - not as stalled)."""
    if stream != "stderr" or not line.startswith('{"progress"'):
        return
    ev = json.loads(line)["progress"]
    job.last_event = time.monotonic()
    parts = [ev["stage"]]
    if ev.get("dataset"):
        parts.append(str(ev["dataset"]))
    done, total, unit = ev.get("done"), ev.get("total"), ev.get("unit", "")
    if done is not None:
        if unit == "bytes":
            parts.append(f"{done / 1048576:.1f} MB" + (f" of {total / 1048576:.1f} MB" if total else " (size unknown)"))
        else:
            parts.append(f"{done}" + (f"/{total}" if total else "") + f" {unit}".rstrip())
    if ev.get("bytes") is not None:
        parts.append(f"{ev['bytes'] / 1048576:.1f} MB transferred")
    if ev.get("message"):
        parts.append(ev["message"])
    job.event_message = " - ".join(parts)
    job.message = job.event_message
    job.progress = (done / total) if (done is not None and total) else None


def revision_progress(job, stream, line):
    """on_line handler for revision.py --progress (JSON lines on stderr)."""
    if stream != "stderr" or not line.startswith("{"):
        return
    event = json.loads(line)
    total = getattr(job, "expected_assets", 0) or 0
    textures_expected = 3 * (getattr(job, "expected_materials", 0) or 0)  # base/normal/orm at most
    kind = event.get("event")
    # V1.3: stage marks (first/last time each event kind was seen) for per-stage timing in the publish log.
    now = time.monotonic()
    marks = job.__dict__.setdefault("marks", {})
    key = event.get("stage") if kind == "stage" else kind
    first = marks.get(key, (now, now))[0]
    marks[key] = (first, now)

    def overall():
        units = textures_expected + total
        if not units:
            return None
        done = min(getattr(job, "textures_done", 0), textures_expected) + getattr(job, "assets_done", 0)
        return min(done / units, 0.99)
    if kind == "asset":
        job.assets_done = getattr(job, "assets_done", 0) + 1
        job.progress = overall()
        job.message = f"compiled mesh {job.assets_done}/{total or '?'}"
    elif kind == "texture":
        job.textures_done = getattr(job, "textures_done", 0) + 1
        job.progress = overall()
        job.message = (f"texture {job.textures_done}{'/' + str(textures_expected) if textures_expected else ''} "
                       f"({event.get('role', '')}, {'cached' if event.get('cache') == 'hit' else 'compiling'})")
    elif kind == "stage":
        job.message = f"stage: {event.get('stage')}"
    elif kind == "note":
        job.__dict__.setdefault("notes", []).append(str(event.get("message", "")))
    elif kind == "selected":
        job.progress = 1.0
        job.selected = event
        job.message = "selected " + str(event.get("revision", ""))[:12]


def child_env(extra=None):
    env = dict(os.environ)
    for key in ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP"):
        env.pop(key, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(extra or {})
    return env
