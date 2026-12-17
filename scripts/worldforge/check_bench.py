"""Aaron's saw bench in a disposable Holme Wood clearing, with normal input: fell a tree, cut a 3 m and a 1 m length,
mark out a bench beyond the 1 m length, fit that length to it and nail it together, then saw the 3 m length into cabin
beams on the bench and visit again. python check_bench.py OUT [--render]"""
import json
import math
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_survival as trial
from check_homestead import visit, hit, cut

ROUND, SAWN = 1, 2  # Shape in Carpentry.hpp, as the report gives it


def bench_of(state):
    benches = [c for c in state["camps"] if c[1] == 4 and c[0] < 0x80000000]
    assert len(benches) == 1, state["camps"]
    return benches[0]


def stand_by(state, bench, length_mm):
    """Steps that stand just beyond the round log of about this length, on the side away from the bench, aimed at
    the point of the log nearest the bench."""
    cx, cz = bench[2] / 1000, bench[4] / 1000
    best = None
    for p in state["poses_mm"]:
        if p[3] != ROUND or abs(p[4] - length_mm) > 600:
            continue
        a = [v / 1000 for v in p[8:11]]
        b = [v / 1000 for v in p[11:14]]
        ab = [b[i] - a[i] for i in range(3)]
        u = max(0., min(1., ((cx - a[0]) * ab[0] + (cz - a[2]) * ab[2]) / max(1e-6, ab[0] ** 2 + ab[2] ** 2)))
        q = [a[i] + ab[i] * u for i in range(3)]
        gap = math.hypot(q[0] - cx, q[2] - cz)
        if best is None or gap < best[0]:
            best = gap, q, p
    assert best, [p[:8] for p in state["poses_mm"]]
    gap, q, piece = best
    assert gap < 2.4, ("log too far from the bench", gap)
    nx, nz = (q[0] - cx) / gap, (q[2] - cz) / gap
    sx, sz = q[0] + nx * .85, q[2] + nz * .85
    return piece, [(f"ground {sx:.3f} {sz - 1.3:.3f}", 1.), "ready", (f"sight {q[0]:.3f} {q[1]:.3f} {q[2]:.3f}", .4)]


def check(out, render):
    out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="sawbench-") as tmp:
        world = Path(tmp)
        trial.inputs("holme", world)
        prep = (["ready", "key f", "slot 1", ("approach", 1.)] + hit(3.8) + [("ready", 2.1), "down", ("slot 1", .6)]
                + hit(4.2) + ["ready", "view", ("slot 2", .6)] + cut(3000) + cut(1000) + [("wood 1000", 1.), "ready"])
        visit(world, out, "timber", prep)
        supplies = visit(world, out, "stakes", ["ready", "slot 0", ("seek 101", 1.25), ("key e", 3.1)])
        assert supplies["pack"]["Stick"] >= 1 and supplies["pack"]["Iron nail"] >= 8
        # Beside the 1 m length, looking at it: the plan lands beyond it, end on to the log (turned alongside, its
        # footprint met a standing tree at tag 217).
        mark = ["ready", "slot 0", ("wood 1000", 1.), "ready", "key k", "key r", "key r", "key r", "ready"]
        built = visit(world, out, "bench", mark + hit(.3) + [("ready", .5), ("key f", 1.5), ("key f", 2.), "ready"])
        bench = bench_of(built)
        assert bench[6] == 1 and bench[7] >= 50000, bench
        assert built["pack"]["Iron nail"] == supplies["pack"]["Iron nail"] - 8
        # Fed like a sash mill (Aaron, 15 December): a log lying beside the bench is not sawn there. The bench asks for one
        # end to be lifted onto its bed. The sawing itself is covered by field_camps_saw_bench_cuts_a_log_into_beams.
        piece, approach = stand_by(built, bench, 3000)
        look = f"sight {bench[2] / 1000:.3f} {bench[3] / 1000 + .6:.3f} {bench[4] / 1000:.3f}"  # at the bench, not the log
        beside = visit(world, out, "beside", ["ready", "slot 0"] + approach + ["ready", (look, .4), "ready"])
        steps = json.loads((out / "beside.json").read_bytes())["script_results"]
        seen = [(s["detail"].get("timber", ""), s["detail"].get("camp_hint", "")) for s in steps if s["check"] == "camp ready"]
        assert not any("on the bench" in t for t, _ in seen), seen
        assert any("Lift one end onto its bed" in t for t, _ in seen), seen
        back = visit(world, out, "return", ["ready"])
        assert back["camps"] == beside["camps"] and bench_of(back) == bench
        if "load" in sys.argv:
            # Use the remaining trunk for a short round after the original bench checks.
            cx, cy, cz = [v/1000 for v in bench[2:5]]
            cut_state=visit(world,out,"short",["ready","view",("slot 2",.6)]+cut(600)+["ready"])
            short=next(p for p in cut_state["poses_mm"] if p[3]==ROUND and p[4]==600)
            stand=(f"ground {cx+1.12:.3f} {cz-.80:.3f}",1.)
            look=(f"sight {cx:.3f} {cy+.62:.3f} {cz+.5:.3f}",.55)
            loaded=visit(world,out,"load",["ready","view","slot 0",("wood 600",1.),"ready",
                           ("key e",1.6),"ready",stand,look,"ready",("key f",1.5),"ready"])
            assert not loaded["shoulder"], loaded["camp_hint"]
            after=visit(world,out,"loaded",["ready",stand,look,"ready"],render)
            piece=next(p for p in after["poses_mm"] if p[0]==short[0])
            assert min(piece[9],piece[12])>bench[3]+620, (piece,after["camp_hint"])
            assert "Saw " in after["camp_hint"],after["camp_hint"]
            sawn=visit(world,out,"mill",["ready",stand,look,"ready",("key f",12.),"ready"])
            assert not any(p[0]==short[0] for p in sawn["poses_mm"]), sawn["camp_hint"]
            assert any(p[3]==SAWN and p[4]==600 for p in sawn["poses_mm"]),sawn["wood"]
            print("PASS carried 600 mm log onto bed via F, reopened and milled it")
        if render:
            cx, cz = bench[2] / 1000, bench[4] / 1000
            visit(world, out, "bench-view", ["ready", (f"ground {cx:.3f} {cz + 2.4:.3f}", 1.2), "ready",
                                             (f"sight {cx:.3f} {bench[3] / 1000 + .7:.3f} {cz:.3f}", .6), "ready"], True)
        print("PASS  saw bench built, asks for a log fed onto its bed, reload")


if __name__ == "__main__":
    check(Path(sys.argv[1]), "--render" in sys.argv)
