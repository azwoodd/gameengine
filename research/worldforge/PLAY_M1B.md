# Playing the WorldForge M1b build

A small, editable slice of the WorldForge planet: synthetic hills (not real geography) on an Earth-sized
cube-sphere, streamed around you, with terrain edits that are saved and survive restarts. Plain grass
colour, no trees, water or textures yet.

## Launch

From a PowerShell window in the WorldForge worktree:

```powershell
cd C:\Users\Work\.codex\worktrees\worldforge\gameengine
.\scripts\worldforge\run_worldforge.ps1
```

- `-Backend d3d12` uses Direct3D 12 (default `d3d11`).
- `-NoGuard` runs without the resource guard (the guard caps CPU at 60 % and stops the game if free memory
  falls below 4 GiB; it is on by default).
- `-TimeoutMinutes N` (1-60, default 60): a guarded session ends after this long. The guard stops the game
  abruptly, so saved edits are kept and anything still pending is lost. Quit before then, or use `-NoGuard`.
- `-World D:\path\to\folder` uses another world folder. The default is `D:\WorldForge\worlds\synthetic-m1b`,
  created on first launch. Each folder has its own save, settings and logs; delete the folder to start
  over.

The engine binary is `build\windows-runtime\engine\BobbinMill.exe`; the launcher only adds
`--worldforge <folder>`. Without that option the engine behaves exactly as before. Existing launchers,
worlds and settings are not touched.

## Controls

| Key | Action |
|---|---|
| W A S D, mouse | Walk, look |
| Left Shift | Run |
| Space | Jump |
| Tab | Free or capture the mouse cursor |
| F1 | Engine diagnostics |
| E | Interact (for example enter the car parked next to you) |
| B | Terrain brush on or off |
| 1 / 2 / 3 / 4 | Raise / Lower / Flatten / Smooth |
| [ and ] | Brush radius (2–40 m) |
| Hold left mouse button | Edit the ground under the coloured ring |
| Esc or close the window | Quit (remaining edits are saved first) |

The WorldForge panel (top left) shows the brush, whether all edits are saved, tile counts and the last
edit's visible and saved times.

## What to try

1. Walk or run east (the x coordinate in the F1 diagnostics increases): at about x = 523 m you cross the
   edge between two faces of the planet's cube grid. There should be nothing to see.
2. Press B, hold the mouse button and paint some hills, dig a hollow, flatten a pad and smooth it.
3. Close the window, launch again: your edits are still there.

## Known limits of this build

- Synthetic terrain only; real geography is M2 (not started).
- Ground loads 600 m around you; the far horizon is empty.
- Planet-scale travel is not supported yet: the world uses one flat working frame centred on the start, so
  ground tilts slightly against gravity far away (about 1° at 100 km).
- Performance figures were measured on an RTX 3070 only; they say nothing about GTX 1660 / RTX 3050 class
  hardware.
