# Shared third-party sources (D-16)

The WorldForge worktree reuses the pinned third-party source trees of the V1.5 worktree through one directory junction instead of downloading them again. Approved by the owner (D-16, 2026-12-11).

| | Path |
|---|---|
| Junction (in this worktree, git-ignored by `.gitignore` line `third_party/checkouts/`) | `C:\Users\Work\.codex\worktrees\worldforge\gameengine\third_party\checkouts` |
| Target (owned by the V1.5 worktree, **read-only for WorldForge**) | `C:\Users\Work\.codex\worktrees\bobbinmill-v15\gameengine\third_party\checkouts` |

## Verified before creation (2026-12-11)

`scripts/worldforge/verify_checkouts.py` (read-only: `GIT_OPTIONAL_LOCKS=0`, no writes) compared the target with this worktree's `dependencies/lock.json`. The lock file is identical to V1.5's.

| Dependency | Result |
|---|---|
| DiligentCore, SDL, JoltPhysics, meshoptimizer, imgui, json, ozz-animation, DirectXTex, stb | HEAD equals the locked commit, tree digest equals `source_sha256`, working tree clean |
| Lua | Pinned (`pins.json`), not in the lock; HEAD `6e22fedb…` equals the pin; clean |
| DirectX-Headers, DirectXMath | Locked but absent; pinned for `linux` only, so the Windows build does not use them |

The destination did not exist, so nothing was overwritten. `git status` was clean after creation.

## Rules

- Never run `scripts/fetch_deps.py` in the WorldForge worktree. While the junction exists it would run `git status` inside the shared trees (which can refresh their index) and rewrite this worktree's `lock.json`. Use `verify_checkouts.py` instead.
- Build outputs stay in this worktree's `build\…` folders. The engine's CMake adds each dependency with an explicit binary directory under `${CMAKE_BINARY_DIR}/tp/`. After each WorldForge runtime build, `verify_checkouts.py` is rerun to confirm that the shared trees are still clean (no generated files written into a source tree).
- If WorldForge ever needs a different version, a patch or a generated file inside a dependency source, use an **isolated copy** for that dependency (a proposal to the owner first). Never modify the shared tree.
- Dependency updates happen in V1.5 under its own process, not from WorldForge.

## Verify

```powershell
cd C:\Users\Work\.codex\worktrees\worldforge\gameengine
python -B scripts\worldforge\verify_checkouts.py . third_party\checkouts
```

## Remove (safe: removes only the link, never the target's contents)

```powershell
cmd /c rmdir C:\Users\Work\.codex\worktrees\worldforge\gameengine\third_party\checkouts
```

Do **not** use `Remove-Item -Recurse` or Explorer's delete on the junction. Those can descend into and delete the V1.5 checkouts.

## Recreate

```powershell
New-Item -ItemType Junction -Path C:\Users\Work\.codex\worktrees\worldforge\gameengine\third_party\checkouts -Target C:\Users\Work\.codex\worktrees\bobbinmill-v15\gameengine\third_party\checkouts
```

Then run the verify command above.
