"""Aaron, 16 December: "if i try go near our new water in game my game simply crashes". Both his sessions were stopped
by the guard for memory at his last walk, about (-188.8, 73.6) near water. A copy of his world, with its saves and
config, so it opens where he was; rendered. The game's memory is sampled every half second and it is stopped at
3 GiB, well before the guard would. Prints the memory timeline and the tail of the game's log.
usage: check_water_spot.py OUT [seconds]"""
import ctypes as C, ctypes.wintypes as W, json, subprocess, sys, tempfile, time
from pathlib import Path
import check_niagara as niagara
trial = niagara.trial

out = Path(sys.argv[1]); out.mkdir()
seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 45


class Counters(C.Structure):
    _fields_ = [("cb", W.DWORD), ("faults", W.DWORD), ("peak_ws", C.c_size_t), ("ws", C.c_size_t),
                ("a", C.c_size_t), ("b", C.c_size_t), ("c", C.c_size_t), ("d", C.c_size_t),
                ("commit", C.c_size_t), ("peak_commit", C.c_size_t)]


class Status(C.Structure):
    _fields_ = [("length", W.DWORD), ("load", W.DWORD), ("total", C.c_ulonglong), ("avail", C.c_ulonglong),
                ("a", C.c_ulonglong), ("b", C.c_ulonglong), ("c", C.c_ulonglong), ("d", C.c_ulonglong), ("e", C.c_ulonglong)]


def free_mib():
    st = Status(); st.length = C.sizeof(st)
    C.windll.kernel32.GlobalMemoryStatusEx(C.byref(st))
    return round(st.avail / 2**20)


def commit(handle):
    c = Counters(); c.cb = C.sizeof(c)
    C.windll.psapi.GetProcessMemoryInfo(handle, C.byref(c), c.cb)
    return c.commit / 2**20, c.ws / 2**20


before = niagara.digest()
with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="water-spot-") as tmp:
    w = Path(tmp)
    niagara.copy_world(w, True)
    game = trial.GAME.with_name("FreeWorld.exe")
    a = lambda t, op: dict(t0=t, t1=t+.1, action="camp "+op)
    steps = [a(3, "ready"), a(3.5, "ground -236 14.7"), a(6, "ready"),
             dict(t0=8, t1=15, move_x=-1.0), a(16, "ready"), dict(t0=20, t1=22, move_x=-1.0), a(23, "ready"),
             dict(t0=30, t1=33, move_y=1.0), a(34, "ready"), dict(t0=36, t1=40, move_x=-1.0), a(41, "ready")]
    (out/"route.json").write_text(json.dumps({"steps": steps}))
    args = [game, "--worldforge", w, "--atlas-loading", "--backend", "d3d11", "--width", "1600", "--height", "900", "--duration", str(seconds),
            "--time", "12", "--log", out/"spot.log", "--report", out/"spot", "--screenshot", out/"spot.png",
            "--screenshot-at", str(min(15, seconds-1))]
    p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    h = C.windll.kernel32.OpenProcess(0x0410, False, p.pid)
    t0, line, stopped = time.time(), [], False
    while p.poll() is None:
        mib, ws = commit(h)
        line.append((round(time.time()-t0, 1), round(mib), round(ws), free_mib()))
        if mib > 3072:
            p.kill(); stopped = True; break
        time.sleep(.5)
    p.wait()
    print("timeline (s, game commit MiB, game working set MiB, machine free MiB):", line[::4] + line[-6:], flush=True)
    print("stopped at 3 GiB" if stopped else f"exit {p.returncode}", flush=True)
    log = (out/"spot.log").read_text(errors="replace").splitlines() if (out/"spot.log").exists() else []
    print("\n".join(log[-25:]))
    if (out/"spot.json").exists():
        rep = json.loads((out/"spot.json").read_bytes())
        for r in rep.get("script_results", []):
            d = r.get("detail") or {}
            print(r.get("check"), {k: d.get(k) for k in ("feet_m", "swimming", "wading", "fault", "water", "depth", "in_water")}, flush=True)
assert before == niagara.digest()
print("DONE water spot")
