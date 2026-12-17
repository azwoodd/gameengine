# Free World | Asye alpha teaser | 14 December 2026

This follows ASYE_FACE_RAILS_2026-12-14.md. Use C:/Users/Work/.codex/worktrees/worldforge/gameengine. Keep inherited modifications, untracked work, build.log, player saves and source assets. No commit, clean or reset. The priority changed to an actual in-game trailer. The optional gameplay allocation was used for production quality. Gameplay content and the previous 109 field tests remain at the inherited checkpoint.

## Capture
- engine/app/main.cpp adds --film NEW_DIRECTORY and --film-fov DEGREES to rendered expedition replay. Use --virtual-fps 30 --duration END --screenshot-at START with --script, --camera-route as appropriate. No still screenshot in this mode. Only the expedition HUD is suppressed. --camera-trace reflects the rig before the route override. An empty output directory must not already exist.
- One raw 8-bit RGBA frame per rendered frame including the start boundary. 1920 x 1080 costs about 249 MB per second. Use short shots, ample disk space, a fresh directory per take and disposable test worlds only. Video timing uses the virtual wall clock, paths interpolate in world metres with yaw and pitch in degrees. The pilot is Holme Wood, Loweswater.
- Expedition.hpp and Expedition.cpp allow the expedition mixer to write 400 mono float samples per 60 Hz tick to sound.f32 instead of feeding the playback queue. Requires SDL audio initialization. Ordinary play retains its existing audio path. The track starts when the expedition ticks, before the film window. Align from the end for these takes. No device capture, outside clips, music or generated video.
- scripts/worldforge/film_alpha.py uses check_survival.inputs and check_homestead helpers on disposable terrain, isolated settings for the rendered takes, scripted game input, D3D11, 4x MSAA and stock assets. It writes nine-frame contact sheets. Scripted actor positioning happens off camera in the final edit. Use separate folders for build and shelter because each runs its own timber and stakes prep.
- scripts/worldforge/cut_alpha.py edits the native raw frames, adds the supplied transparent marks, type, fades, letterboxing and colour grade. The sound design layers the actual captured game mix with resonant filtered wind and retimed, echoed timber impacts. No external soundtrack. The artwork files are retained in the production folder. No public upload.

## Environment
D:/WorldForge/logs/teaser-20261214 holds the evidence, both supplied logo PNGs and a local imageio-ffmpeg 0.8.2 encoder under lib. Use the explicit pythoncore-3.14-64 executable and x64 VS 18 developer environment from FREE_WORLD_2026-12-14.md. LINK=/CGTHREADS:1, OPENBLAS_NUM_THREADS=1, OMP_NUM_THREADS=1. One workload, guard.py unchanged, 4 GiB free required. Guard stopped several link attempts due to system memory. buildfilm8.log passed the standard one-worker BobbinMill build with 975515648 peak job commit. Never relax the floor. Keep the original launcher scripts/worldforge/play_survival.cmd.

## Outstanding gameplay
See the face rails handoff for channel bed, collision, catchment, habitat and shoreline work, integrating the wider animal set, pack pursuit, the long plank and separate manual F playthrough. The film is not evidence of dynamic water or those pending changes. A real-time mouse playthrough and the full regression suite remain separate from scripted trailer checks.

## Final editorial direction and reproduction

Use cinema, not master. The first split-screen atlas layout and master export were rejected for looking like a slide. The user then requested imagery for non-gameplay scenes. orbit.png is a single illustrated sunrise plate from ImageGen for the opening only. The title camera push and text are edited locally. There is no video synthesis. The rest of the imagery comes from live game renders. The gameplay edit shows the Holme Wood test pin, not a demonstration of all terrain coverage. The opening describes the intended worldwide selection and terrain feature. Actual loading depends on coverage, data availability and valid land. The user supplied both marks. No marketing claims about replicated roads, buildings or flora.

For another run use a new root, copy orbit.png and both codex-clipboard PNGs from this production folder plus the encoder lib directory. Set the three environment variables above. Each line below is a separate invocation after python -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- followed by the absolute Python executable and -B. Set $out to the new root. Use 40 percent and 2300 MiB for the last two commands. Do not run concurrently.

~~~powershell
scripts/worldforge/film_alpha.py "$out/rushes" final dawn herd fell cross
scripts/worldforge/film_alpha.py "$out/pickup" final build strike twilight race
scripts/worldforge/film_alpha.py "$out/door" final return
scripts/worldforge/film_atlas.py "$out"
scripts/worldforge/cut_alpha.py "$out" "$out/cinema"
~~~

The film_atlas filename is retained for the replacement opening. It uses the new still, not the old atlas render. Verify shot choices against contact sheets before encoding. The animal and terrain workers can vary. Scout, sprint and shelter are discarded tests. The revised race camera tracks the actor, and return avoids the foreground trunk in shelter. Raw frame jobs have high disk requirements. Retain source materials for further cuts.

## Verified delivery
D:/WorldForge/Free World - Alpha Teaser 2026-12-14.mp4 is the cinema export. 889 frames at 1920 x 1080 30 fps, 29.63 seconds, H.264 and 48 kHz stereo AAC. Full error-checked decode and one-second contact sheet inspected (cinema/review.jpg, cinema/decode.log, verify.log). No 0.5 s freeze or 0.3 s blackout detected. Integrated -18.4 LUFS and peak -2.5 dBFS. Audio verification was by measurement. Guard selftest, five audit checks and git diff --check passed with the inherited line-ending warning.

All nine final game takes passed script, fault and save checks. Two deer in flee state after the off-cut approach. No wolf chase verification. Tree down count 1, swimmer true. Build and return restored disposable field state. Cabin 7 restored at stage 3, door opened and player finished inside at z 6.545. Capture jobs and final encoding guarded, no player save changes. Future capture improvements include independent offline audio initialization without SDL playback hardware, an explicit camera route trace after override and a lossless streaming encoder to reduce scratch use. This session retained raw production takes in the evidence directory.
