"""V1.2: the runtime picks up a character package published while it runs (no restart).
Needs build/linux/engine/BobbinMill (or BOBBIN_ENGINE) and a compiled world (worlds/castlefield/store);
skipped otherwise."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("BOBBIN_ENGINE", ROOT / "build/linux/engine/BobbinMill"))
WORLD = ROOT / "worlds" / "castlefield"


@unittest.skipUnless(ENGINE.is_file() and (WORLD / "store" / "active").is_file(), "engine or world store not built")
class HotReload(unittest.TestCase):
    def test_published_character_loads_while_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            world = Path(tmp) / "w"
            world.mkdir()
            shutil.copy2(WORLD / "world.json", world / "world.json")
            os.symlink(WORLD / "store", world / "store") if os.name != "nt" else shutil.copytree(WORLD / "store", world / "store")
            report = Path(tmp) / "report"
            p = subprocess.Popen([str(ENGINE), "--world", str(world), "--headless", "--duration", "4", "--report", str(report),
                                  "--save", str(Path(tmp) / "slot.json")],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            time.sleep(1.0)
            shutil.copytree(ROOT / "fixtures/character/standard", world / "characters" / "player")
            p.communicate(timeout=300)
            self.assertEqual(p.returncode, 0)
            events = [e["text"] for e in json.loads(Path(str(report) + ".json").read_text(encoding="utf-8"))["events"]]
            self.assertIn("character package changed; reloading", events)
            self.assertTrue(any(e.startswith("character 'player' loaded: 23 joints") for e in events), events)
            self.assertTrue(any(e.startswith("skinned mesh: 176 vertices") for e in events), events)


if __name__ == "__main__":
    unittest.main()
