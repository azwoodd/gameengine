"""Small isolated child-tree and aggregate commit tests, no heavy build."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import tempfile

guard = Path(__file__).with_name("guard.py")
with tempfile.TemporaryDirectory() as tmp:
    pidfile = Path(tmp) / "child.txt"
    child = "import time; time.sleep(20)"
    parent = ("import subprocess,sys,time,pathlib; "
              f"p=subprocess.Popen([sys.executable,'-c',{child!r}]); "
              f"pathlib.Path({str(pidfile)!r}).write_text(str(p.pid)); time.sleep(20)")
    def launch(code, timeout=6):
        return subprocess.run([sys.executable, str(guard), "--memory-mib", "48",
                               "--timeout", str(timeout), "--", sys.executable,
                               "-c", code], capture_output=True, text=True, timeout=15)
    normal = launch("pass")
    print(normal.stdout, end="")
    if normal.returncode:
        raise SystemExit("Guard preflight or assignment failed")
    cap = launch("import sys\ntry: x=bytearray(64*1024**2)\nexcept MemoryError: sys.exit(19)")
    if cap.returncode != 19:
        raise SystemExit(f"Commit cap unproven: {cap.returncode}")
    timeout = launch(parent, 2)
    if timeout.returncode != 125 or not pidfile.exists():
        raise SystemExit("Timeout control unproven")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x100000, False, int(pidfile.read_text(encoding="utf-8")))
    if handle:
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        try:
            if kernel.WaitForSingleObject(handle, 2000) != 0:
                raise SystemExit("Descendant survived timeout")
        finally:
            kernel.CloseHandle(handle)
    elif ctypes.get_last_error() != 87:
        raise SystemExit("Descendant state unknown")
    print("PASS: capped allocation, normal exit, timeout, child cleanup")
