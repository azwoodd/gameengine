# One radial menu for everything: design (15 December 2026)

Status: **Proposed** (Aaron's direction, 15 December). No code yet.

**Aaron:** all tools, camp tools and every action now listed as a key in the hint bar should be in the radial menu: one
menu, with sub-sections that open inside it.

## What exists (Confirmed by reading the code)

- `engine/forge/gameplay/ItemWheel.hpp`: the hold-Q item wheel.
  - 10 slots (`kWheelSlots`), shared with the number keys; one slot is always empty hands.
  - Pure state: no renderer, input device or clock.
  - Gameplay actions are withheld while it is open, and a click held through closing stays withheld until it is
    released. So choosing never turns into a swing or a placement. **Keep this rule for the whole menu.**
- The rest of the controls live in hints built ad hoc in each handler:
  - `ExpeditionTimber.cpp`: LMB cut, R mode, E carry or drag, 9 rope, X next, C lash;
  - `ExpeditionCamp.cpp`: K camp, R plan, arrows move, F work;
  - `ExpeditionSurvival.cpp`: eat, drink, torch;
  - build mode B; Q then B recipes.
- Each handler already asks the field whether an action would work (`session->preview(order)`), and gets a reason when
  it would not.

## The menu

**Opening:** hold Q, or the gamepad's left shoulder button.
- The root ring opens around the crosshair.
- Hold-and-release works as now. A tap keeps it open for mouse use.

**Root ring:** at most 8 sections, always in the same places so muscle memory forms.

| Place | Section | What's in it |
|---|---|---|
| Top | **Here** | What can be done to the thing you're looking at. This is the main new section (below). |
| Top right | **Tools** | The 10 hand slots: today's wheel, unchanged. |
| Right | **Build** | Build mode, frame pieces, place, remove, nail, secure. |
| Bottom right | **Camp** | Tent, cabin, chest, saw bench; pack up; open the chest. |
| Bottom | **Craft** | The recipe book by category; recent recipes first. |
| Bottom left | **Rope** | Tie, lash, untie, hitch, tow with a horse. |
| Left | **Light & fire** | Light the torch, mount it, build, feed or put out a fire, cook. |
| Top left | **Self** | Eat, drink, rest or sleep, pack (I), map (M), journal. |

**Sub-sections** open in place:
- Move toward a section and pause about 150 ms, or click it.
- Its own ring (at most 8 items) expands outward. The root stays as a dim inner ring, so you always see where you are.
- Release Q over an item to choose it. Release in the centre to cancel. Right-click or Esc goes back a level.
- The mouse wheel steps between sections.
- More than 8 items: the last place is **More**, a third ring. No deeper than three rings.

**Each item shows:**
- an icon and a short name;
- its key shortcut in a corner (number keys inside a section, the old letter keys everywhere);
- if it can't be done now, it is dimmed with the field's own reason ("Needs a saw", "Lift one end onto its bed").
  Hidden items teach nothing; dimmed ones tell you what to fetch.

**Here, the context section:** built from the same field queries the hints use. It works on whatever is aimed at, so
new content works by itself.
- **Log:** drag or carry, rope, cut across or boards or beam or split, lash, stand upright, heave onto the bench.
- **Finished saw bench with a fed log:** saw it through, beams or boards.
- **Fire:** feed, cook, light the torch, put out.
- **Animal:** befriend, tame, hitch.
- **Building:** remove, nail, secure, open or close the door.

**Keys stay as shortcuts.** The menu adds a way in and removes no key. The hint bar shrinks to the main action plus
"Q Menu", for example "LMB Saw beams / F Feed bench / Q Menu".

## How to build it (staged; each stage keeps the game playable and tested)

1. **One action list.**
   - Every action that the hints offer today becomes one entry in a registry: id, name, icon, section, shortcut key,
     an availability check (the same `session->preview` call, giving the reason) and what it does.
   - Hints and menu both read it.
   - No behaviour change. Test: every key the hint bar shows today maps to exactly one entry.
2. **Ring UI.**
   - Root ring plus one sub-ring, driven by `ItemWheel`'s input rules (withhold, release-before-act).
   - Tools first: the existing wheel becomes the Tools section, and number keys still work.
3. **Move the sections in:** Camp, Build, Craft, Rope, Light & fire, Self, then Here.
   - Scripted check per section: open the menu, choose something (for example Camp, then Saw bench), check the result
     and save a still.
4. **Slim the hint bar** to the main action and "Q Menu".
5. **Gamepad:** right stick selects, A chooses, B goes back, the shoulder button opens.

## Questions for Aaron (later, after he has seen stage 2)

- Hold-to-open, or tap-to-toggle as the default?
- Does the game slow down while the menu is open (as many survival games do), or stay real time (more tense)?
