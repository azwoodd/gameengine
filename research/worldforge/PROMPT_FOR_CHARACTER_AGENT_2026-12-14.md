Continue the Free World character system: finish the player's hands, the bow and rope animation, and clothing. Claude has stopped, so you have the folder to yourself.

Folder: C:\Users\Work\.codex\worktrees\worldforge\gameengine (branch worldforge/main). Nothing is committed. Never reset, clean, commit or push.

Read these first:
1. research/worldforge/HANDOFF_CHARACTERS_AND_ARCHER_2026-12-14.md (your task in detail)
2. research/worldforge/FREE_WORLD_HANDOFF_2026-12-14_EVENING.md (state of the game, known issues)
3. research/worldforge/archer-stand-in-2026-12-14.png (what the archer looks like now)

Do this, in order:
1. Palm position. Write one function that gives the palm position and direction of each hand for the current pose, taken from the new hand geometry. Everything held should use it.
2. Rope in the hand. Since the character changed, the rope and the coil no longer line up with the hand. Attach them to the palm: walking, hauling a log, leading a horse, first and third person. Only move the point where the rope is held. Leave the rope physics alone.
3. Hauling pose. When the player pulls a log, keep the hand on the side of the load (over the shoulder or facing it), so the rope does not have to pass through the body.
4. Hands and gloves. Fingers close round what they hold. Build the gloves from the new hands and replace the separate modelled fist (engine/app/FieldGlove.hpp) where you can.
5. Bow animation. The bow already works: damage, arrows, saving, limbs, string and quiver are done. Replace the body of Expedition::poseArcher and then Expedition::drawArcherView (engine/app/ExpeditionBow.cpp). Expedition::bowHold tells you each frame which movement it is and how far along. Needed: carry, take an arrow from the quiver, nock, draw, aim up and down, release, let down. Also aiming while walking and crouched, a proper stance, a lower drawing elbow, fingers on the string and round the grip, and smooth blending. The string, limbs and arrow follow the draw by themselves, so do not animate them.
6. Then carry on with clothing and the rest of your character plan.

Rules:
- One build or game run at a time, always through scripts/guard.py. Never change or bypass it. The whole machine stays under 89% CPU and memory.
- Keep existing behaviour, saves and original assets. Use throwaway test worlds.
- Do not change the bow rules (engine/forge/gameplay/Archery.*), the journal or the rope physics. If you need something there, write it down for Claude.
- Ask Aaron before any download, account or purchase, and check the licence first.
- Do not spend long on one corner case. Get the asked-for part working, note what is left and go on.

Check your work in the game, not only in tests. For example (use a new tag each time, 85 is the next free one):
powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag 85 -Steps "build:BobbinMill:forge_tests:runtime_tests,field,runtime,script:check_bow.py:shoot,script:check_wound.py:lead"
check_bow.py saves pictures of the archer from behind, the side, the front and first person. Look at them. The test command "camp archer aside RADIANS" turns only the drawn figure. check_wound.py with "haul" fails on a known rope twitch, so do not treat that as yours.

When you stop or get near your usage limit: leave the game building, add what you changed, tested and left open to the end of HANDOFF_CHARACTERS_AND_ARCHER_2026-12-14.md, and tell Aaron "the folder is free for Claude".
