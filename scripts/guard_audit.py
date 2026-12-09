"""Small, Windows-only guard assurance suite; no builds or network access."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import guard

def command(code, *options):
    return [sys.executable, str(Path(guard.__file__)), "--timeout", "8", "--memory-mib",
            "96", *options, "--", sys.executable, "-c", code]

class Assurance(unittest.TestCase):
    def test_system_cpu_ceiling_stops_child(self):
        # Exercise the actual cancellation path without creating workstation load.
        args=SimpleNamespace(command=[sys.executable,"-c","import time; time.sleep(5)"],
                             memory_mib=64,cpu_percent=1,timeout=8)
        with patch.object(guard,"cpu_load",return_value=89.0),self.assertRaisesRegex(RuntimeError,"Whole-system CPU"):
            guard.run(args)
        # Cleanup must have released the mutex as well as the process tree.
        result=subprocess.run(command("pass"),capture_output=True,text=True,timeout=4)
        self.assertEqual(result.returncode,0,result.stdout)

    def test_live_cancellation(self):
        with tempfile.TemporaryDirectory() as d:
            marker=Path(d)/"cancel"
            with subprocess.Popen(command("import time; time.sleep(5)","--cancel-file",str(marker)),
                                  stdout=subprocess.PIPE,text=True) as proc:
                started=json.loads(proc.stdout.readline())
                self.assertEqual(started["event"],"start")
                marker.touch()
                output=proc.communicate(timeout=4)[0]
                self.assertEqual(proc.returncode,125,output)
                self.assertIn("Cancellation requested",output)

    def test_cpu(self):
        # Tighten the cap to 1% to exercise throttling without loading all cores.
        work = "import time\ne=time.monotonic()+1.8\nwhile time.monotonic()<e: pass"
        result = subprocess.run(command(work,"--cpu-percent","1"),capture_output=True,text=True,timeout=12)
        self.assertEqual(result.returncode,0,result.stdout)
        start,end=map(json.loads,result.stdout.splitlines())
        self.assertEqual(start["cpu_percent"],1)
        rate=end["group_cpu_seconds"]/end["elapsed"]/(os.cpu_count() or 1)
        print(f"Measured group fraction at 1% cap: {rate:.4f}")
        self.assertGreater(rate,0)
        self.assertLess(rate,0.025)

    def test_mutex_descendant_exit(self):
        with tempfile.TemporaryDirectory() as d:
            pidfile=Path(d)/"pid"
            worker=("import subprocess,sys,pathlib,time; "
                    "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(8)']); "
                    f"pathlib.Path({str(pidfile)!r}).write_text(str(p.pid)); time.sleep(1.5)")
            with subprocess.Popen(command(worker),stdout=subprocess.PIPE,text=True) as first:
                until=time.monotonic()+4
                while not pidfile.exists() and time.monotonic()<until:
                    time.sleep(.02)
                self.assertTrue(pidfile.exists())
                second=subprocess.run(command("pass"),capture_output=True,text=True,timeout=4)
                self.assertEqual(second.returncode,125,second.stdout)
                self.assertIn("project lock",second.stdout)
                handle=guard.checked(guard.api("OpenProcess",guard.H,guard.D,guard.W.BOOL,guard.D)(
                    0x100000,False,int(pidfile.read_text(encoding="utf-8"))))
                try:
                    self.assertEqual(first.wait(timeout=8),0)
                    self.assertEqual(guard.wait(handle,0),0)
                finally:
                    guard.close(handle)

    def test_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            marker=Path(d)/"ran"
            args=SimpleNamespace(command=[sys.executable,"-c",f"open({str(marker)!r},'w').close()"],
                                 memory_mib=64,cpu_percent=60,timeout=5)
            original=guard.set_job
            failures=[("new_job",lambda *a:0),("available",lambda:0),("assign",lambda *a:0)]
            for level in (9,15):
                failures.append(("set_job",lambda j,k,p,n,level=level:0 if level==k else original(j,k,p,n)))
            for api,fn in failures:
                with self.subTest(api=api),patch.object(guard,api,fn),self.assertRaises((OSError,RuntimeError)):
                    guard.run(args)
                self.assertFalse(marker.exists())
            with patch.object(guard,"resume",side_effect=KeyboardInterrupt),self.assertRaises(KeyboardInterrupt):
                guard.run(args)
            self.assertFalse(marker.exists())
            self.assertEqual(subprocess.run(command("raise SystemExit(17)"),capture_output=True).returncode,17)

if __name__=="__main__":
    unittest.main(verbosity=2)
