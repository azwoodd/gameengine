"""Windows-only bounded execution. Run from the project root with an absolute executable."""
import argparse
import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import subprocess
import sys
import time

K = C.WinDLL("kernel32", use_last_error=True)
H = W.HANDLE
D = W.DWORD
SIZE = C.c_size_t

def api(name, result, *arguments):
    fn = getattr(K, name)
    fn.argtypes, fn.restype = arguments, result
    return fn

def checked(value):
    if not value:
        raise C.WinError(C.get_last_error())
    return value

class Struct(C.Structure):
    pass

class Limits(Struct):
    _fields_ = [("process_time", C.c_longlong), ("job_time", C.c_longlong),
                ("flags", D), ("min_ws", SIZE), ("max_ws", SIZE), ("active", D),
                ("affinity", SIZE), ("priority", D), ("scheduling", D)]

class Extended(Struct):
    _fields_ = [("basic", Limits), ("io", C.c_ulonglong * 6),
                ("process_memory", SIZE), ("job_memory", SIZE),
                ("peak_process", SIZE), ("peak_job", SIZE)]

class Memory(Struct):
    _fields_ = [("length", D), ("load", D), ("total", C.c_ulonglong),
                ("available", C.c_ulonglong), ("rest", C.c_ulonglong * 5)]

class Startup(Struct):
    _fields_ = [("size", D), ("reserved", W.LPWSTR), ("desktop", W.LPWSTR),
                ("title", W.LPWSTR), ("settings", D * 8), ("show", W.WORD),
                ("bytes", W.WORD), ("data", C.c_void_p), ("streams", H * 3)]

class Process(Struct):
    _fields_ = [("process", H), ("thread", H), ("pid", D), ("tid", D)]

ptr = C.c_void_p
new_job = api("CreateJobObjectW", H, ptr, W.LPCWSTR)
set_job = api("SetInformationJobObject", W.BOOL, H, C.c_int, ptr, D)
query_job = api("QueryInformationJobObject", W.BOOL, H, C.c_int, ptr, D, ptr)
new_process = api("CreateProcessW", W.BOOL, W.LPCWSTR, W.LPWSTR, ptr, ptr, W.BOOL,
                  D, ptr, W.LPCWSTR, ptr, ptr)
assign = api("AssignProcessToJobObject", W.BOOL, H, H)
resume = api("ResumeThread", D, H)
close = api("CloseHandle", W.BOOL, H)
kill = api("TerminateProcess", W.BOOL, H, W.UINT)
terminate_job = api("TerminateJobObject", W.BOOL, H, W.UINT)
wait = api("WaitForSingleObject", D, H, D)
get_exit = api("GetExitCodeProcess", W.BOOL, H, ptr)
new_mutex = api("CreateMutexW", H, ptr, W.BOOL, W.LPCWSTR)
release_mutex = api("ReleaseMutex", W.BOOL, H)
memory = api("GlobalMemoryStatusEx", W.BOOL, ptr)
system_times = api("GetSystemTimes", W.BOOL, ptr, ptr, ptr)

def cpu_sample():
    values = [W.FILETIME() for _ in range(3)]  # idle, kernel (includes idle), user
    checked(system_times(*(C.byref(v) for v in values)))
    return tuple((v.dwHighDateTime << 32) | v.dwLowDateTime for v in values)

def cpu_load(previous, current):
    idle, kernel, user = (b - a for a, b in zip(previous, current))
    total = kernel + user
    return 0.0 if total <= 0 else max(0.0, min(100.0, 100.0 * (total - idle) / total))

def available():
    state = Memory()
    state.length = C.sizeof(state)
    checked(memory(C.byref(state)))
    return state.available

def log(**values):
    print(json.dumps(values), flush=True)

def cleanup(job, pi, assigned, mutex, owned):
    """Release everything acquired by run(). Every step is attempted even if an earlier one fails.

    Closing the job handle keeps kill-on-close as the backstop when explicit termination fails.
    The mutex is released only after the job handle is closed, so a second heavy job cannot start
    while this tree may still be running. Returns the list of cleanup failures.
    """
    problems = []
    def attempt(step, action):
        try:
            action()
        except Exception as error:  # cleanup must continue; the caller reports every failure
            problems.append(f"{step}: {error}")
    if assigned:
        attempt("terminate job", lambda: checked(terminate_job(job, 1)))
        def drained():
            deadline = time.monotonic() + 10
            counts = (D * 12)()
            while True:
                checked(query_job(job, 1, C.byref(counts), C.sizeof(counts), None))
                if counts[10] == 0:  # ActiveProcesses, offset 40
                    return
                if time.monotonic() >= deadline:
                    raise RuntimeError("Job tree did not terminate")
                time.sleep(0.01)
        attempt("process accounting", drained)
    if pi.process and not assigned:
        attempt("terminate unassigned child", lambda: checked(kill(pi.process, 1)))
        attempt("wait unassigned child", lambda: checked(wait(pi.process, 10000) == 0))
    for name, handle in (("job", job), ("thread", pi.thread), ("process", pi.process)):
        if handle:
            attempt(f"close {name}", lambda handle=handle: checked(close(handle)))
    if mutex:
        if owned:
            attempt("release mutex", lambda: checked(release_mutex(mutex)))
        attempt("close mutex", lambda: checked(close(mutex)))
    return problems

def resolve_alias(command):
    """A WindowsApps app-execution alias (e.g. .../WindowsApps/python.exe) starts the real program outside this
    job, so its memory and CPU would not be capped. Replace a Python alias with this interpreter; refuse others."""
    exe = Path(command[0])
    if "windowsapps" not in str(exe).lower():
        return command
    if exe.name.lower().startswith("python") and Path(sys.executable).is_file() and             "windowsapps" not in sys.executable.lower():
        return [sys.executable, *command[1:]]
    raise ValueError(f"{exe} is an app-execution alias that would escape the job; give the real executable path")


def run(args):
    args.command = resolve_alias(args.command)
    executable = Path(args.command[0])
    if not executable.is_absolute() or not executable.is_file():
        raise ValueError("Supply the absolute path to an existing executable")
    mutex = checked(new_mutex(None, False, "Local\\BobbinMillHeavyJobV1"))
    job = None
    pi = Process()
    assigned = False
    owned = False
    primary = None
    try:
        if wait(mutex, 0) not in (0, 0x80):
            raise RuntimeError("Another heavy job holds the project lock")
        owned = True
        if available() < 4 * 1024**3:
            raise RuntimeError("Less than 4 GiB available physical memory")
        job = checked(new_job(None, None))
        limit = Extended()
        limit.basic.flags = 0x2000 | 0x200 | 8  # also bound active descendants
        limit.basic.active = 32
        limit.job_memory = args.memory_mib * 1024**2
        checked(set_job(job, 9, C.byref(limit), C.sizeof(limit)))
        cpu = (D * 2)(5, args.cpu_percent * 100)
        checked(set_job(job, 15, cpu, C.sizeof(cpu)))
        actual = (D * 2)()
        checked(query_job(job, 15, C.byref(actual), C.sizeof(actual), None))
        if list(actual) != list(cpu):
            raise RuntimeError("Kernel CPU hard cap readback mismatch")
        si = Startup()
        si.size = C.sizeof(si)
        cmd = C.create_unicode_buffer(subprocess.list2cmdline(args.command))
        checked(new_process(str(executable), cmd, None, None, False, 4, None, None,
                            C.byref(si), C.byref(pi)))
        checked(assign(job, pi.process))
        assigned = True
        if resume(pi.thread) == 0xffffffff:
            raise C.WinError(C.get_last_error())
        start = time.monotonic()
        last_cpu_time, last_cpu, peak_system_cpu = start, cpu_sample(), 0.0
        log(event="start", pid=pi.pid, memory_mib=args.memory_mib, cpu_percent=actual[1]/100)
        while True:
            status = wait(pi.process, 150)
            if status == 0:
                break
            if status != 258:
                raise C.WinError(C.get_last_error())
            if getattr(args, "cancel_file", None) and args.cancel_file.exists():
                raise RuntimeError("Cancellation requested")
            if time.monotonic() - start > args.timeout or available() < 4 * 1024**3:
                raise RuntimeError("Timeout or physical memory pressure")
            if time.monotonic() - last_cpu_time >= 0.5:
                sample = cpu_sample()
                load = cpu_load(last_cpu, sample)
                peak_system_cpu = max(peak_system_cpu, load)
                last_cpu_time, last_cpu = time.monotonic(), sample
                if load >= 89.0:
                    raise RuntimeError(f"Whole-system CPU ceiling reached ({load:.1f}% >= 89%)")
        result = D()
        checked(get_exit(pi.process, C.byref(result)))
        checked(query_job(job, 9, C.byref(limit), C.sizeof(limit), None))
        accounting = (C.c_longlong * 6)()  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
        checked(query_job(job, 1, C.byref(accounting), C.sizeof(accounting), None))
        log(event="finished", exit_code=result.value, peak_job_commit=limit.peak_job,
            group_cpu_seconds=(accounting[0]+accounting[1])/1e7, elapsed=time.monotonic()-start,
            peak_sampled_system_cpu_percent=round(peak_system_cpu, 2))
        return result.value
    except BaseException as error:
        primary = error
        raise
    finally:
        problems = cleanup(job, pi, assigned, mutex, owned)
        if problems:
            if primary is not None:
                # Keep the original failure; record cleanup problems alongside it.
                primary.add_note("cleanup: " + "; ".join(problems))
            else:
                raise RuntimeError("Cleanup failed: " + "; ".join(problems))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--cpu-percent", type=int, choices=range(1,61), default=60)
    parser.add_argument("--cancel-file", type=Path, help="Stop the job tree when this file appears")
    parser.add_argument("--memory-mib", type=int, default=6144)
    parser.add_argument("command", nargs="+")
    options = parser.parse_args()
    if not (1 <= options.timeout <= 3600 and 32 <= options.memory_mib <= 6144):
        parser.error("Timeout must be 1–3600 seconds and memory 32–6144 MiB")
    try:
        sys.exit(run(options))
    except (OSError, ValueError, RuntimeError) as error:
        log(event="blocked", reason=str(error), cleanup=getattr(error, "__notes__", []))
        sys.exit(125)
