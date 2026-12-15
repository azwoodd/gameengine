"""Offline checks of shared terrain posts and habitat at signed page boundaries."""
from pathlib import Path
import tempfile
import hashlib
import json
import time
from unittest.mock import patch
import numpy as np
import check_survival as trial
import survey_stream
import expedition_ground as earth


def compare(pin):
    dem,habitat,_=earth.grid(*pin,False)
    def page(i,j):
        return earth.grid(*pin,False,page=(i,j))[:2]
    a,ha=page(0,-3)
    b,hb=page(0,-4)
    c,hc=page(-1,-3)
    assert np.array_equal(a[-1],dem[0,256:385])
    assert np.array_equal(a[0],b[-1]) and np.array_equal(a[:,0],c[:,-1])
    assert np.array_equal(ha[0],hb[-1]) and np.array_equal(ha[:,0],hc[:,-1])
    # The old pin used one-sided gradients at its perimeter. Heights and water remain exact.
    assert np.array_equal(ha[-1,:,3],habitat[0,512:769,3])
    print("PASS shared elevation and water posts, signed neighbours, slope halo",pin,flush=True)


def check_unavailable_page():
    # A failed download near the player must not starve a valid neighbour.
    with tempfile.TemporaryDirectory(dir=trial.TESTS) as tmp:
        root=Path(tmp)
        cache=root/"cache"/"survey-v1"
        pages=root/"terrain"/"survey-v1"
        for folder in (cache,pages):
            folder.mkdir(parents=True)
        lat,lon=earth.ANCHOR
        (root/"world.json").write_text(json.dumps({"anchor":{"lat_deg":lat,"lon_deg":lon}}))
        (cache/"want.txt").write_text("0 -3\n-1 0\n")
        original=earth.grid
        attempts=[]
        def offline(*args,**kwargs):
            assert args[2] is False
            attempts.append(kwargs["page"])
            if kwargs["page"]==(0,-3):
                raise OSError("test missing raster")
            return original(*args,**kwargs)
        with patch.object(earth,"grid",offline):
            stop,worker=survey_stream.start(root)
            try:
                limit=time.monotonic()+15
                while not (pages/"-1_0.bin").exists() and time.monotonic()<limit:
                    time.sleep(.05)
            finally:
                stop.set()
                worker.join()
        assert attempts==[(0,-3),(-1,0)],attempts
        assert not (pages/"0_-3.bin").exists() and (pages/"-1_0.bin").exists()
        assert "test missing raster" in (cache/"survey.log").read_text()
        print("PASS missing page backed off, no placeholder, available neighbour published")


if __name__=="__main__":
    check_unavailable_page()
    # The original tropical test pin is only 3.7 km from an uncached northern tile.
    # Shift the test within the same raster so the four-page route remains offline.
    compare((5.8669,19.2485))
    compare(trial.PINS["alps"])
    with tempfile.TemporaryDirectory(dir=trial.TESTS) as tmp:
        folder=Path(tmp)
        survey_stream.publish(folder,earth.ANCHOR,(-1,0),False)
        path=folder/"-1_0.bin"
        blob=path.read_bytes()
        assert len(blob)==56+129*129*4+257*257*4
        assert blob[:32]==hashlib.sha256(blob[32:]).digest()
        before=path.stat().st_mtime_ns
        survey_stream.publish(folder,earth.ANCHOR,(-1,0),False)
        assert path.stat().st_mtime_ns==before
        print("PASS baked-world survey digest and reuse")
