"""Compare every file of two bake folders byte for byte (M2: "repeat the final bake twice and compare
every byte"). Exit 0 only when both trees hold the same relative paths with identical bytes.

  python -I -B tools/worldforge_bake/compare_bakes.py D:/WorldForge/tests/<bake-A> D:/WorldForge/tests/<bake-B>
"""
import hashlib
import sys
from pathlib import Path


def tree(root):
    return {p.relative_to(root).as_posix(): p for p in sorted(root.rglob("*")) if p.is_file()}


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()


def main(a, b):
    ta, tb = tree(a), tree(b)
    unmatched = sorted(set(ta) ^ set(tb))
    differing = [n for n in sorted(set(ta) & set(tb))
                 if ta[n].stat().st_size != tb[n].stat().st_size or digest(ta[n]) != digest(tb[n])]
    total = sum(p.stat().st_size for p in ta.values())
    print(f"files {len(ta)} vs {len(tb)}; bytes {total}; differing {len(differing)}; unmatched {len(unmatched)}")
    for n in (differing+unmatched)[:20]:
        print("  DIFF", n)
    return 0 if ta and not differing and not unmatched else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(*(Path(p).resolve(strict=True) for p in sys.argv[1:3])))
