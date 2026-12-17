# Free World audio

Put recordings in `D:\WorldForge\assets\sfx-v1\` and restart the game. Use Ogg Vorbis, mono preferred, 44.1 or 48 kHz. Trim leading silence. Keep each file below 2 MiB and three seconds. The mixer converts clips to 24 kHz mono. No rebuild is needed.

| Sound | First file | Coverage |
| --- | --- | --- |
| Grass or soft earth | grass-L1.ogg and grass-R1.ogg | Installed, three per foot |
| Stone | stone-L1.ogg and stone-R1.ogg | Installed, three per foot |
| Snow crunch | snow-L1.ogg and snow-R1.ogg | Optional, falls back to ground |
| Wade | wade-L1.ogg and wade-R1.ogg | Optional |
| Axe striking wood | chop-1.ogg | Priority |
| One saw stroke | saw-1.ogg | Priority |
| Heavy timber impact | fell-1.ogg | Priority |
| Pick hitting stone | rock-1.ogg | Optional |
| Swim stroke | swim-1.ogg | Optional |
| Wolf bite | bite-1.ogg | Optional |
| Door movement | door-1.ogg | Optional |
| Rope tightening | lash-1.ogg | Optional |
| Hammer on nail | hammer-1.ogg | Optional |

For variation, supply the same names with 2 and 3 in place of 1. The mixer uses take 1 when a variation is missing. Missing effects use procedural sound. The original step recordings are from [Fantozzi's Footsteps, Grass/Sand & Stone](https://opengameart.org/content/fantozzis-footsteps-grasssand-stone), CC0. Grass uses the soft sand set. The source archive is under the session evidence directory. The decoder is the repository's existing stb_vorbis.
