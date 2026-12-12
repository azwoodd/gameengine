# Loweswater next stage

Planning baseline, 12 December 2026. The playable nature pilot is `11967f3` on `worldforge/main`. Keep this build and its pinned pack as the comparison. Aaron wants a world with moving air, damp banks and more convincing water, then the ability to fell a tree bare-handed and collect its timber. These are proposed next steps. Today's brief is planning only.

## Split the work

| Owner | Deliverable | Completion check |
|---|---|---|
| Claude while Codex is away | [Headless tree proof](CLAUDE_NONVISUAL_HANDOFF.md), followed by optional numeric shore profiles | Stable IDs, repeated contacts, one fall, one harvest, restart and crash evidence. Zero change to the playable world. |
| Codex next session | One connected visual pass on the meadow, grove and lake | Matched stills and motion clips, an actual shoreline walk and measured cost on both graphics backends |
| Codex when Aaron supplies the Meshy model | Character intake, rig, deformation and locomotion checks | Validated package in a separate test world. Existing character remains available. |
| Codex after the headless proof | Connect the first interactive tree to input, animation, collision, sound and persistence | A playable sequence from empty hands to recovered wood. Aaron judges the feel. |

The M2 [ground results](EA_GROUND_VALIDATION.md) stay open where they failed. Retain the present canopy constant and the 90% stream target. Keep the [wider biome plan](LOWESWATER_VISUAL_PLAN.md) intact. Work inside the 1:1 Loweswater area before expanding coverage.

## First visual pass on return

**Start with the waterline.** The pilot uses four terrain materials. Shore gravel currently comes from a noisy threshold on the lake mask. The surface follows a contour on a 4 m grid with an 8 cm render offset. A larger wave or a finer colour map alone cannot fix the registration between the two.

1. Walk the actual bank and inspect signed distance, relative vertical height, slope, wetness and mask confidence together. Compare gentle and steep banks. Establish a single consistent water edge for terrain, water and plant exclusion. Keep the render offset out of physical elevations.
2. On a gentle sheltered bank, grade from submerged gravel to dark wet silt or fine sand, damp pebbles, then patchy grass. On a steep bank expose darker wet rock, roots and narrow gravel pockets. Vary the width with slope, drainage and exposure. Break up the upper boundary with small patches and stones. Avoid a continuous beige ring. Preserve reeds in shallow sheltered margins and omit meadow flowers from inundated sites.
3. Review actual local sand and mud maps with their provenance. Test the current four-layer budget first. Compare normal, roughness and colour transitions from knee height and from the hillside. Do not let a gravel mix erase visible rock. Treat uncertain shallows as an artistic approximation. The current terrain has no surveyed lake bed.
4. Make water read as a lake using subdued wind-oriented ripples, finer detail close up, grazing-angle reflection, restrained glints and a darker body colour. Keep reflections coherent with sky brightness. Compare calm and breezy conditions. Inspect grazing angles for holes, flicker, floating reeds and a detached water sheet. The far bank needs real distant terrain beyond the existing stream radius.

**Give the landscape one wind direction.** Use a continuous world-space wind field and simulation time. A gust should cross the meadow, move saplings, stir the canopy and roughen the exposed water in sequence. Keep roots and heavy trunks anchored. Give grass tips, fern fronds and leaf clusters different response times. Shelter the understory. Apply the same displacement in visible and shadow passes. No camera-locked motion, tile resets, synchronised swaying or changes to tree identity and collision.

**Separate mist from the streaming fade.** Preserve the concealment of the last terrain ring. Add a separate soft layer of cool mist over the lake and low hollows, driven by height relative to water and terrain. Keep the near player and foreground legible. Test a clear breezy afternoon and a still misty morning at the same locations. Fix the cloud banding at the horizon before adding stronger light shafts. Check that fog also affects distant foliage and water. Keep this visual experiment separate from S13's later survival weather.

**Listen while walking.** Once the motion reads correctly, compare the quiet meadow, the sheltered wood and open shore. Tie leaf rustle and soft water movement to the same gusts. Introduce damp and dry footfall differences where the ground changes. Use reviewed local sound assets only. Keep silent placeholders if no suitable recordings are available.

## First playable interaction

The player approaches a tree empty-handed, faces the trunk and strikes repeatedly. Each valid contact has a short response in the hand, sound, bark and trunk. A miss makes no progress. The last hit starts a readable lean and fall. The stem settles, the stump remains, and a separate gather action transfers timber. The player can leave and return at any stage.

- **Input priority.** UI capture and brush mode consume their own clicks. Otherwise use primary action for a strike and contextual interact for gathering. Test that walking, jumping, turning away or switching targets cannot create phantom hits.
- **Contact.** Use a fixed-tick action window and an animation contact marker. Check actual trunk reach and obstruction at contact. Keep the timing adjustable. A future tool can change effort and timing without changing site identity or inventory ownership.
- **Motion.** Match the hand to the contact point with restrained torso rotation and planted feet. Let the tree pivot near the cut, accelerate as weight shifts, strike nearby ground and settle against the slope. Avoid clipping through the character, crossing a seam twice or spawning a second log when a tile reloads.
- **Authority.** Review Claude's event trace before wiring it in. Define a versioned migration, backup and recovery test on new worlds before any production save integration. The visible motion consumes simulation state. Only the committed collection operation transfers stock. Preserve stump and root state for later clearing and building.
- **Acceptance.** Test one tree near spawn, one at a tile boundary and one on a slope. Reopen mid-damage, mid-fall where supported, before collection and after collection. Compare outcomes across both backends and display settings. No duplicate wood, vanishing stock or resurrected trees.

## Character intake when the model arrives

Do not search Aaron's drives for a guessed model. Use the specific source file or folder he provides, retaining the original mesh, textures and any armature. Record source and commercial-use status. Inspect scale, topology, hand detail, disconnected geometry, symmetry, bind pose, weights and texture dependencies before choosing whether to repair or replace the rig.

Use the existing [Bobbin humanoid standard](../../docs/v1.2/HUMANOID_STANDARD.md) and the `character.json` package path. Preserve the 23 required bones and supported extra fingers or twist joints. Validate metres, ground root, handedness and the Blender −Y to runtime −Z conversion. Review shoulder lift, elbow bend, forearm twist, closed fist, grip, crouch and hillside foot placement. Check idle, walk and run first, then add the strike and recovery. Do not assume a custom action name alone gives the engine a new action state. Keep a separate test publish and the existing fallback.

## Review sequence

1. Preserve baseline frames from `D:\WorldForge\tests\pilot-frames-1212\*-c.png`. Compare the same seed, camera, time and exposure. Add a slow pan across the shore and a continuous walk from the clearing to the lake. Stills alone cannot show wind or flicker.
2. Test wind, mist, bank grading and water separately before combining them. Record CPU and GPU p95, frame-time spikes, shadow cost, memory, vegetation transitions and visible defects. Use both D3D11 and D3D12 on the RTX 3070. Avoid projecting those numbers onto other hardware.
3. Show Aaron the comparison and the first playable interaction separately. Keep the current world available until he accepts the replacement. No milestone closure or wider deployment is implied by this plan.
