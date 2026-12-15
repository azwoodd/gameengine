# Expeditions | playable slice, 13 December 2026

Start with [building a first camp](CAMP_BETA_2026-12-13.md) for the current controls, gathering, tents, cabins and storage.

See [the field trial and current handoff](FIELD_TRIAL.md#current-implementation) for the optional local character, wildlife, field tools, weather and building prototype.

Run [play_survival.cmd](../../scripts/worldforge/play_survival.cmd) from the WorldForge worktree. The launcher runs the atlas and the D3D11 game as one guarded job. Close the game window before the 60-minute guard limit. The launcher needs the local Python 3.14 GIS environment, the existing nature pilot, the verified timber folder and the built runtime.

Choose **Holme Wood** first. This landing uses the canopy-corrected M2 ground. The Lake District and Bernese Alps buttons exercise the new surface path. Drag the globe to rotate it. Scroll over the globe to zoom. Click for a rough pin, choose an offline place result, or enter exact latitude and longitude. Enter applies a place search result or coordinates. Only the launch button requests terrain. A pin has its own camp. Return by choosing the same pin, cycling previous landings or entering its coordinates again. The player starts at the pin on every visit.

## Original Camp v1 controls (historical)

The controls and bundle economy below describe the earlier prototype. Use the [camp beta guide](CAMP_BETA_2026-12-13.md) to play the current build.

| Action | Control |
| --- | --- |
| Capture the mouse, look, move | Click in the game, mouse, WASD. Shift runs, Space jumps. Tab releases the cursor. |
| Change perspective | V switches between first and third person. |
| Collect tools | F at the rack. Hold T and move the mouse or press 1–8. Slot 3 recalls the selected tool. |
| Change time or weather | P pauses. Use left and right for the hour, up and down for weather. P resumes. |
| Choose an item | Hold Q and move the mouse. Release Q to select, return to the centre to cancel or press Esc. While the wheel is open, number keys can also select a sector. Outside the wheel the number keys select carried stock only. Press 0 to free your hands. |
| Harvest a standing tree | Choose empty hands with 0 or the collected wood axe. Walk right up to the trunk and face it. Hold the left button for eight contacts. If the prompt disappears, move back into reach. |
| Use a slot | A fresh camp has ten empty slots. Press E at a felled tree to fill 1 with timber. C converts each full 50 L into a bundle in 2. Select either occupied slot and click to inspect the pack. |
| Use a command | Select Split timber, Compass, Shelter or Survey on Q and click to split wood, change map radius, start a shelter preview or identify a tree in reach. Unavailable resources are dimmed on Q. Only carried stock appears on the bottom bar. |
| Read the map | M expands or closes the map. North is up. The arrow shows camera direction. The compass rose marks the landing when away from it. The cabin symbols mark shelters. The label gives the radius, 320 or 800 m. |
| Gather the wood | Wait until it lands. Press E within 2.5 m of the stem. |
| Split and inspect | C processes every complete 50 litres of recoverable wood. I opens the field pack. Smaller remainders carry forward. |
| Build | B shows the shelter in front of the character. Walk to move it, R rotates by 45°, B cancels. Left click a green frame to spend 16 bundles. |
| Return | P then G returns to the globe and resets temporary fieldwork. Close after **Camp saved**. A pending change can be lost on an abrupt exit. |

The first recipe is a 3 m square shelter. Its sixteen bundles cover four for framing and floor, eight for walls, four for roofing. The game charges them together at placement. Bigger stems yield more. A dry, clear site must leave room for the landing, other structures, living trees and logs. Footprint samples check the floor height and doorway step. The frame snaps to a half-metre grid. Walk through the open entrance. Full modular joinery, tool durability, carry weight, processing losses from sawing, storage furniture, doors and stairs are future work.

The clock, weather, health, hunger, thirst and energy are session state. Each trip starts without free supplies. The reserved berry, bandage and water sectors have no pickup source yet. Energy reflects movement and work. Exhaustion and collapse have no new penalty. Camp v1 persists only its existing operations. The hotbar is derived from unprocessed wood and unspent bundles on load, with no separate saved copy.

## What the map loads

The atlas renders the verified NASA Blue Marble colour map on an orthographic globe. Search covers the 7,342 Natural Earth records offline, without street geocoding. The pin uses the provider's coordinate fields. Some places have known offsets. Check the coordinates before launching. The habitat inset uses the checked local field for Holme Wood or an existing expedition. A globe pixel can span tens of kilometres. The pin determines actual WGS84 coordinates and is rounded to seven decimal degrees. Each landing is isolated. Walking does not stream another landing or merge progress across overlapping pins.

- **Holme Wood** copies only terrain and nature inputs from the pinned pilot. It has an 800 m play radius and retains the pilot's existing terrain blend in the distance. Its original save and launcher are unchanged.
- **Other landings** sample a local 4,096 m square at 8 m spacing. The GLO-30 source still resolves roughly 30 m. Ground and collision use the same ellipsoid heights and canonical lattice. The walk radius is 1,050 m to keep the streamer inside the supported area. No procedural elevation fallback. The DSM includes buildings and canopy. These landings do not inherit Loweswater's ground validation.
- **Coverage** follows [Copernicus GLO-30 Public](https://registry.opendata.aws/copernicus-dem/) and its [raster layout](https://copernicus-dem-30m.s3.amazonaws.com/readme.html). Water, steep pins, missing data and polar windows requiring too many tiles are refused. A first visit may require network access. D-31 limits each DEM and WBM pair to 65 MB and each pin to four pairs. The download cache is capped at 2 GB. Pre-existing Lake District and EGM2008 data remain read-only. The cache lives in `D:\WorldForge\caches\expedition-dem`. World files are separate under `D:\WorldForge\worlds\expedition-*`.
- **Vertical datum** uses orthometric surface height plus the pinned NGA EGM2008 undulation once. The sampler handles latitude-dependent tile widths, wrapped longitude, northern and western inclusive edges, raster masks and missing support. The byte counts, URLs and SHA-256s are recorded on acquisition. A hash on receipt identifies the retrieved bytes, without an independent provider signature.
- **Ecology** uses the existing Holme Wood habitat at the pilot pin. Elsewhere latitude, elevation, slope and the water mask modulate procedural cover. This is still a temperate asset palette with limited climatic variation. It does not reproduce global biomes, climate, bathymetry or water physics. The M2 stream score remains 25.5% against 90%. Keep all M2 accuracy gates open. For shoreline comparisons keep samples at least 4 m apart and compare pack and rendered water separately.
- **Art** uses the nature pilot's CC0 inputs and Aaron's local [Wood 094](https://ambientcg.com/view?id=Wood094), [Tree End 002](https://ambientcg.com/view?id=TreeEnd002) and [Roof Planks](https://polyhaven.com/a/roof_planks) albedos. See [ambientCG licensing](https://docs.ambientcg.com/license/) and [Poly Haven licensing](https://polyhaven.com/license). Input hashes match the members of the local distribution ZIPs. Only compiled mip chains go in new worlds. No asset data is committed.

produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved

The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30.

## Camp v1 decision

**Accepted for this isolated mode under D-32.** Existing WorldStore v1 and the M2 height-pack reader keep their formats. The [shared schema proposal](TREE_STORE_PROPOSAL.md) is still pending. The brush and legacy quick saves are disabled during expeditions. No migration or mixed brush and tree history is implied.

A new `saves/camp-v1.sqlite` stores an exclusive single-writer, versioned sequence of CBOR operations. Its identity starts with the world descriptor including the height, habitat, generator and anchor pins. Each row chains SHA-256 over the previous digest and the new payload. SQLite commits the batch, its sequence head and digest together with full synchronous writes. The bounded writer takes up to 128 pending events and groups writes for up to 65 ms. UI reports pending and failed states. Shutdown joins the writer. A failed writer can leave newer live state unsaved. Reopen validates the schema identity, sequence, chain, deterministic candidate, timber dimensions and balances. Integrity checks detect accidental corruption. They are not authentication.

Tree commands run on fixed 60 Hz ticks. The stream worker generates accepted natural sites. The frame thread registers nearby sites with Claude's TreeSim and adds Jolt trunk boxes. Strike resolution uses the simulation's finite trunk and a static ray. At contact eight the tree hinges away, then settles against a sampled terrain support angle. On reload a falling tree restarts from its last durable simulation tick. There is no falling rigid-body impact simulation. Static boxes approximate trunks and settled logs. Cosmetic boulders have no body and large boulders block building. A stump remains after gathering.

Recovered pieces retain their source IDs and integer volume in a provenance ledger. The mill debits cumulative volume. Remaining stock equals recovered volume less milled volume. Spendable bundles equal milled volume divided by 50,000 cubic centimetres, less 16 per hut. A hut operation stores the ECEF origin and grid turn, and creates the expense and the structure together. The actor ledger has a finite prototype ceiling of 65,536 pieces. No per-item consumption ledger or practical backpack limit yet.

## Character direction

Expeditions use an original skinned traveller on the built-in ozz rig. The hooded coat, sleeves, gloves, boots and rucksack are generated in ExpeditionArt.cpp. The figure is an interim model. Meshy remains excluded and no character pack or Blender extension was installed.

Use [MPFB for Blender](https://static.makehumancommunity.org/mpfb/) for the next realistic clothed adult. Start with the [MakeHuman asset pack catalogue](https://static.makehumancommunity.org/assets/assetpacks/) and select system assets, Skins 01 or 02, Hair 01, Pants 01, Shirts 01, Shoes 01, Gloves 01 and Hats 01 in its CC0 sections. Keep a per-file licence and hash ledger. Separate packs can have different terms. Check the [export guide](https://static.makehumancommunity.org/mpfb/docs/exporting/index.html) for the GameEngine rig and texture-based materials. Save an editable dressed source, then export a game proxy, hide covered geometry and retarget to [Bobbin's 23-bone standard](../../docs/v1.2/HUMANOID_STANDARD.md). Test bind pose, shoulder rotation, wrist contact, feet, capsule height and backpack clipping before replacing the interim mesh. Obtain asset and dependency approval before downloads or installation.
