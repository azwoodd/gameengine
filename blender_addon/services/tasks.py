# SPDX-License-Identifier: GPL-3.0-or-later
"""Main-thread task runner driven by bpy.app.timers. Heavy work runs in child processes (services/jobs.py);
everything that touches bpy data happens here, on the main thread, in small steps."""
from collections import deque
import time

import bpy

INTERVAL = 0.2
_foreground = None   # at most one heavy task (generation, chunk load, publish, rollback)
_watchers = []       # light background waits (runtime acknowledgement)
_history = deque(maxlen=12)
_timer_on = False


class Task:
    kind = "task"

    def __init__(self, title):
        self.title = title
        self.state = "running"
        self.message = ""
        self.progress = None
        self.log = deque(maxlen=200)
        self.started = time.time()
        self.finished = None

    @property
    def running(self):
        return self.state == "running"

    def note(self, message):
        self.message = message
        self.log.append(message)

    def finish(self, state, message=None):
        self.state = state
        if message is not None:
            self.note(message)
        self.finished = time.time()

    def step(self):
        """Advance; return True when finished."""
        raise NotImplementedError

    def cancel(self):
        if self.running:
            self.finish("cancelled", "cancelled")


class ProcessTask(Task):
    """Runs ProcessJob factories one after another. on_done(task, job) runs on the main thread after each job
    and may return False to stop the sequence; on_finish(task) runs once at the end."""
    kind = "process"

    def __init__(self, title, factories, on_done=None, on_finish=None):
        super().__init__(title)
        self.factories = list(factories)
        self.on_done = on_done
        self.on_finish = on_finish
        self.job = None
        self.jobs = []

    def step(self):
        if not self.running:
            return True
        if self.job is None:
            if not self.factories:
                self.finish("done")
                self._end()
                return True
            factory = self.factories.pop(0)
            self.job = factory(self)
            if self.job is None:
                return self.step()
            self.jobs.append(self.job)
            self.job.start()
            self.note(f"{self.job.title}: started")
        finished = self.job.poll()
        if self.job.message:
            self.message = f"{self.job.title}: {self.job.message}"
        self.progress = self.job.progress
        if not finished:
            return False
        job, self.job = self.job, None
        keep_going = True
        if self.on_done is not None:
            keep_going = self.on_done(self, job) is not False
        if job.state == "cancelled":
            self.finish("cancelled", self.message if self.state != "running" else f"{job.title}: cancelled")
        elif job.state != "done" and self.running:
            self.finish("failed", f"{job.title} failed (exit {job.returncode}): {job.tail(4) or job.message}")
        elif not keep_going and self.running:
            self.finish("done")
        if not self.running:
            self._end()
            return True
        return False

    def _end(self):
        if self.on_finish is not None:
            fn, self.on_finish = self.on_finish, None
            fn(self)

    def cancel(self):
        if not self.running:
            return
        if self.job is not None:
            self.job.cancel()
            self.note(f"{self.job.title}: cancel requested")
        else:
            self.finish("cancelled", "cancelled")
            self._end()


class StepTask(Task):
    """Main-thread work split into generator steps (each yield = one timer tick)."""
    kind = "steps"

    def __init__(self, title, generator_fn, on_finish=None):
        super().__init__(title)
        self._gen = generator_fn(self)
        self.on_finish = on_finish
        self._cancel = False

    def step(self):
        if not self.running:
            return True
        if self._cancel:
            self.finish("cancelled", "cancelled")
        else:
            try:
                next(self._gen)
                return False
            except StopIteration:
                if self.running:
                    self.finish("done")
            except Exception as error:  # report, never leave the timer half-dead
                self.finish("failed", f"{type(error).__name__}: {error}")
        if self.on_finish is not None:
            fn, self.on_finish = self.on_finish, None
            fn(self)
        return True

    def cancel(self):
        self._cancel = True


def busy():
    return _foreground is not None and _foreground.running


def current():
    return _foreground


def history():
    return list(_history)


def watchers():
    return list(_watchers)


def start(task, watcher=False):
    global _foreground
    if watcher:
        _watchers.append(task)
    else:
        if busy():
            raise RuntimeError(f"'{_foreground.title}' is still running; wait for it or cancel it first")
        _foreground = task
    _ensure_timer()
    return task


def cancel_current():
    if _foreground is not None:
        _foreground.cancel()


def _ensure_timer():
    global _timer_on
    if not _timer_on:
        bpy.app.timers.register(_tick, first_interval=0.01, persistent=True)
        _timer_on = True


def _redraw():
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return
    for window in wm.windows:
        for area in window.screen.areas:
            if area.type in {"VIEW_3D", "PROPERTIES"}:
                area.tag_redraw()


def tick_once():
    global _foreground
    if _foreground is not None and _foreground.running:
        if _foreground.step():
            _history.appendleft(_foreground)
    for task in list(_watchers):
        if task.step():
            _watchers.remove(task)
            _history.appendleft(task)
    return busy() or bool(_watchers)


def _tick():
    global _timer_on
    try:
        active = tick_once()
    except Exception as error:  # keep Blender responsive; surface the error in the panel
        if _foreground is not None and _foreground.running:
            _foreground.finish("failed", f"internal error: {error}")
        active = busy() or bool(_watchers)
    _redraw()
    if active:
        return INTERVAL
    _timer_on = False
    return None


def run_until_idle(timeout=600.0, sleep=0.05):
    """Drive tasks synchronously (background-mode tests only; never from the UI)."""
    end = time.monotonic() + timeout
    while tick_once():
        if time.monotonic() > end:
            cancel_current()
            for task in _watchers:
                task.cancel()
            raise TimeoutError("tasks did not finish in time")
        time.sleep(sleep)


def shutdown():
    """Cancel everything (add-on disable / Blender exit)."""
    global _timer_on, _foreground
    if _foreground is not None:
        _foreground.cancel()
        deadline = time.monotonic() + 5.0
        while _foreground.running and time.monotonic() < deadline:
            _foreground.step()
            time.sleep(0.05)
    for task in _watchers:
        task.cancel()
    _watchers.clear()
    _foreground = None
    if _timer_on and bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    _timer_on = False
