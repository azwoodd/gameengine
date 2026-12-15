# ASYE Character Factory

Open the ASYE Character Factory shortcut in D:\WorldForge. Choose Male, Female or Both.
Start Characters builds the selected reference bodies, fit library and appearance components.
Start Clothes builds the selected draft patterns and the shared fabric library.
Stop cancels the current guarded worker. Start again to verify completed receipts and resume.
Only one controller can own the queue at a time. If another game or build holds the project guard,
wait for it to finish, then press Start again. The run log is D:\WorldForge\Factory\factory.log.

The local installation uses Blender 5.3 in background mode with BLENDER_USER_RESOURCES set
to D:\WorldForge\Factory\profile. This keeps ordinary Blender preferences and scenes separate.
Tools contains the user-provided BobbinMill Character Factory 0.1.0, MPFB 2.0.18,
OpenSew 2 and the MakeHuman system, visemes01, visemes02 and faceunits01 packs.
The controller reuses the ZIP's receipt, staging, reference export and catalog code.
The source library lives in Factory\Exports and the runtime pack in assets\people-v2.
The full ZIP catalog remains a backlog. Its production approval flag has not been changed.

## Gameplay

In a live expedition press P, then W. Use Up and Down to select a row, Left and Right
to change it, A and D to rotate, Z to zoom, Enter to apply or Escape to discard.
Resume with P. Choices are saved in the expedition's saves/appearance-v1.bin.
Close the game before regenerating a changed library. A complete library is required
for publication. An unchanged library is skipped. Game meshes and materials are cached
on first use. The old field character remains a fallback for installations without this pack.

## Scope

The 54 body configurations are fitting references. Each has a distinct rest mesh and bind
matrices. Two neutral adults are selectable in game. Source GLBs retain 53 bones and facial
targets. The field adapter collapses fingers and remaps the skeleton to 17 gameplay joints.
It does not yet play facial animation. Clothes use six drafts across four designs, with
five procedural weaves in ten colourways. OpenSew produces neutral-body patterns, Blender
sources and weighted drapes. The first drapes failed the visual fit check. The current game pack uses separate
MakeHuman garments fitted with MPFB and retargeted to the animation pose. It does
not load the six OpenSew drafts. Long skirts use blended leg weights. The authoring
fabric samples are separate from the runtime shader's tint and weave controls. Test every new recipe in motion before
calling it production-ready. The patterns have not been verified against historical originals.

## Developer checks

Run test_factory.py and audit.py with local Python 3.14. Run check_game.py --motion --portrait under
scripts/guard.py with a 4096 MiB job budget. It creates disposable saves using the cached
Holme Wood test world. The compiler requires NumPy, SciPy and Pillow.
Increment the recipe revision in recipes.py whenever changing an authoring algorithm.
Changes to compile_people.py or publish.py invalidate the runtime publication receipt.


## Source credits and reproducibility

The project uses MakeHuman system assets and CC0 community files in the local Tools folder.
The original ZIPs, metadata, and checksums are retained. Source materials and fitted clothing
remain accessible in the isolated MPFB profile and Tools/Detail. Specific portrait materials
include Aksel and African middle age by Mindfront, Zoey by Nyloseth and midtoned female by
callharvey3d. The beard and moustache meshes are by WDG, grinsegold and RehmanPolanski.
Tailored suits and long full skirt are by Margaret Toigo. Facial targets are by Mika Suominen.
See https://static.makehumancommunity.org/assets/assetpacks.html for the original pack listings.
No Poly Haven maps were used. The local setup depends on the configured D drive and this
worktree. For a clean installation, extract the MPFB extension into profile/extensions/user_default/mpfb,
system and target packs into profile/extensions/.user/user_default/mpfb/data, and skins01, skins02,
bodyparts05, suits01 and skirts01 into Tools/Detail. The OpenSew checkout unpacks into
Tools/opensew-2-main. The attached ZIP unpacks under Tools/bobbinmill_character_factory.
Use the same Blender and Python versions and run both starter queues, followed by audit.py.

