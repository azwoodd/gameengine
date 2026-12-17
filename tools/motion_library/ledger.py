"""Storage budget and process-safe reservations for the Ayse motion & asset collector.

Two limits must both hold before any write (brief section 2, decimal GB):
  * additional bytes owned by the collector (everything under its root, plus registered outputs elsewhere)
    plus live reservations <= cap (default 30_000_000_000)
  * the volume's free space minus live reservations minus the new request >= floor (default 70_000_000_000)

Reservations live in catalogue/ledger.json under an exclusive OS file lock, so concurrent collector
processes cannot oversubscribe. A reservation names its owner process; reservations of processes that have
exited are dropped. Measurement never follows symbolic links or junctions (an alias cannot hide bytes or be
counted twice), and a path outside the owned roots is refused."""
import contextlib
import ctypes
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

GB = 1_000_000_000
DEFAULT_CAP = 30 * GB
DEFAULT_FLOOR = 70 * GB
REPARSE = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT


class BudgetError(RuntimeError):
    """A write would cross the cap or the free-space floor."""


def _alive(pid):
    if pid == os.getpid():
        return True
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)  # POSIX only: signal 0 probes without signalling
            return True
        except OSError:
            return False
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return bool(ok) and code.value == 259  # STILL_ACTIVE


def is_link(entry_or_path):
    """True for symbolic links, junctions and other reparse points."""
    try:
        st = os.lstat(entry_or_path)
    except OSError:
        return True
    return Path(entry_or_path).is_symlink() or bool(getattr(st, "st_file_attributes", 0) & REPARSE)


def tree_bytes(root):
    """Allocated bytes of regular files under root, never following links or junctions."""
    total, stack = 0, [str(root)]
    while stack:
        top = stack.pop()
        try:
            with os.scandir(top) as it:
                for e in it:
                    if is_link(e.path):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
                    elif e.is_file(follow_symlinks=False):
                        total += e.stat(follow_symlinks=False).st_size
        except FileNotFoundError:
            continue
    return total


@contextlib.contextmanager
def file_lock(path, timeout=60.0):
    """Exclusive lock across processes (msvcrt on Windows, fcntl elsewhere)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+b")
    deadline = time.monotonic() + timeout
    try:
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"ledger lock busy: {path}")
                time.sleep(0.05)
        yield
    finally:
        try:
            if sys.platform == "win32":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        f.close()


class Ledger:
    def __init__(self, root, cap=DEFAULT_CAP, floor=DEFAULT_FLOOR, extra_owned=(), free_fn=None):
        self.root = Path(root).resolve()
        self.cap, self.floor = int(cap), int(floor)
        self.extra_owned = [Path(p).resolve() for p in extra_owned]
        self.state_path = self.root / "catalogue" / "ledger.json"
        self.lock_path = self.root / "catalogue" / "ledger.lock"
        self._free = free_fn or (lambda: shutil.disk_usage(self.root.anchor if self.root.anchor else self.root).free)

    # -- state ---------------------------------------------------------------------------------------------
    def _read(self):
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {"version": 1, "reservations": {}, "peak_bytes": 0, "baseline": None}

    def _write(self, state):
        tmp = self.state_path.with_suffix(".json.partial")
        tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _live(self, state):
        live = {k: v for k, v in state["reservations"].items() if _alive(int(v["pid"]))}
        state["reservations"] = live
        return sum(int(v["bytes"]) for v in live.values())

    def owned(self):
        total = tree_bytes(self.root)
        for p in self.extra_owned:
            if p.exists() and not is_link(p):
                total += tree_bytes(p) if p.is_dir() else p.stat().st_size
        return total

    def check_path(self, path):
        """Refuse writes outside the owned roots or through a link or junction."""
        p = Path(path)
        resolved = p.resolve()
        roots = [self.root] + self.extra_owned
        if not any(resolved == r or r in resolved.parents for r in roots):
            raise BudgetError(f"{p} is outside the collector's owned folders")
        for parent in [p] + list(p.parents):
            if parent.exists() and is_link(parent) and parent not in (Path(parent.anchor),):
                raise BudgetError(f"{parent} is a link or junction")
            if parent == self.root:
                break
        return resolved

    # -- budget --------------------------------------------------------------------------------------------
    def status(self):
        with file_lock(self.lock_path):
            state = self._read()
            reserved = self._live(state)
            owned = self.owned()
            free = self._free()
            if state.get("baseline") is None:
                state["baseline"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "free_bytes": free, "owned_bytes": owned}
            state["peak_bytes"] = max(int(state.get("peak_bytes", 0)), owned + reserved)
            self._write(state)
        return {"owned_bytes": owned, "reserved_bytes": reserved, "free_bytes": free, "cap_bytes": self.cap,
                "floor_bytes": self.floor, "peak_bytes": state["peak_bytes"], "baseline": state["baseline"],
                "headroom_bytes": max(0, min(self.cap - owned - reserved, free - reserved - self.floor))}

    @contextlib.contextmanager
    def reserve(self, nbytes, what):
        """Reserve `nbytes` for the duration of a job; raises BudgetError when either limit would fail."""
        nbytes = int(nbytes)
        key = uuid.uuid4().hex
        with file_lock(self.lock_path):
            state = self._read()
            reserved = self._live(state)
            owned = self.owned()
            free = self._free()
            if free <= self.floor:
                raise BudgetError(f"D: free space {free / GB:.1f} GB is at or below the {self.floor / GB:.0f} GB floor; "
                                  "no new writes")
            if owned + reserved + nbytes > self.cap:
                raise BudgetError(f"{what}: {nbytes / GB:.2f} GB would exceed the {self.cap / GB:.0f} GB cap "
                                  f"(owned {owned / GB:.2f} GB, reserved {reserved / GB:.2f} GB)")
            if free - reserved - nbytes < self.floor:
                raise BudgetError(f"{what}: {nbytes / GB:.2f} GB would leave less than {self.floor / GB:.0f} GB free "
                                  f"(free {free / GB:.1f} GB, reserved {reserved / GB:.2f} GB)")
            state["reservations"][key] = {"bytes": nbytes, "pid": os.getpid(), "what": what,
                                          "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            state["peak_bytes"] = max(int(state.get("peak_bytes", 0)), owned + reserved + nbytes)
            self._write(state)
        try:
            yield
        finally:
            with file_lock(self.lock_path):
                state = self._read()
                state["reservations"].pop(key, None)
                state["peak_bytes"] = max(int(state.get("peak_bytes", 0)), self.owned() + self._live(state))
                self._write(state)

    def floor_ok(self, pending=0):
        """Live check during a long write: free space minus what is still to come stays above the floor."""
        return self._free() - int(pending) > self.floor


def system_pressure():
    """(cpu_percent, memory_percent) of the whole machine; CPU sampled over ~0.25 s (Windows)."""
    if sys.platform != "win32":
        return 0.0, 0.0

    class MEM(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + \
                   [(n, ctypes.c_ulonglong) for n in ("tp", "ap", "tf", "af", "tv", "av", "ave")]
    m = MEM()
    m.dwLength = ctypes.sizeof(MEM)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))

    def times():
        i, k, u = (ctypes.c_ulonglong() for _ in range(3))
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
        return i.value, k.value + u.value
    i0, t0 = times()
    time.sleep(0.25)
    i1, t1 = times()
    busy = 100.0 * (1 - (i1 - i0) / max(1, t1 - t0))
    return max(0.0, busy), float(m.dwMemoryLoad)


def wait_for_headroom(limit=85.0, log=print, timeout=1800):
    """Pause while the whole machine is above `limit` percent CPU or memory (the owner's ceiling is 89%)."""
    start = time.monotonic()
    while True:
        cpu, mem = system_pressure()
        if cpu <= limit and mem <= limit:
            return
        if time.monotonic() - start > timeout:
            raise BudgetError(f"machine stayed busy (CPU {cpu:.0f}%, memory {mem:.0f}%) for {timeout} s")
        log(f"  waiting: CPU {cpu:.0f}%, memory {mem:.0f}% (limit {limit:.0f}%)")
        time.sleep(10)
