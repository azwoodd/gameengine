# Infrastructure proving ground (V1.4)

The proving ground is a small, controlled world for developing and approving modular infrastructure. It is not
another city.

**To create it:** WorldBuilder › Project › Infrastructure › **Create Proving Ground**. Then publish it like any
world.

## Bays

There are 23 bays, each 70 m apart. Every bay has:
- a label showing its status;
- a 1.75 m person and a 4.2 m car for scale;
- five fixed cameras.

| Status | Meaning | Bays |
|---|---|---|
| **built** | Built with the WorldBuilder construction tools (all 23 bays). | narrow road 4.8 m, wider road 7.3 m, camber 4 %, curved road, unequal-width T-junction, crossroads (Road From Curve); roundabout (Roundabout); dropped kerbs and zebra crossing (Dropped Kerb, Crossing); width transition 4.8 -> 7.3 m and pavement/kerb transition with HB2 kerb placeholders on the tapering kerb line at 0.915 m (Cross-Section Change); straight, curved (R 300 m) and double-track railway (Railway From Curve, 60E2, 3.4 m track centres - an unverified default); turnout and crossover (Add Turnout, Add Crossover); brick viaduct of three 9.144 m spans (Viaduct From Alignment); steel lattice bridge, concrete bridge over a road, steel girder bridge over a canal (Bridge From Alignment); canal wall and towpath (Canal Wall From Curve, on their own 2 m terrain tiles); terrain grading (a road across a 1 in 8 side slope, Conform Terrain) |
| **placeholder** | Placeholder geometry from the component profiles, to replace with your registered assets (**Replace Selected**). | the HB2 kerbs in the kerb transition bay |
| **pending** | The construction system does not exist yet. | none |

## Cameras

Each bay has five cameras, in the `Proving Ground cameras` collection:

| Camera | Position |
|---|---|
| close-up | 3.9 m away, 1.2 m high |
| eye height | 1.7 m high |
| vehicle | 1.3 m high, behind the bay |
| elevated overview | 25 m high |
| distant LOD | 150 m away |

The text datablock `proving_ground.json` lists every camera with its engine arguments, so you can render the same
view in the engine:

```bash
BobbinMill --world <world> --camera X Y Z YAW PITCH --time 14 --virtual-fps 30 --screenshot out.png --screenshot-at 2 --duration 3
```

The camera arguments follow the runtime conventions:
- X Y Z are runtime axes (x east, y up, z south).
- Yaw is in degrees from north, turning west.
- Pitch is positive upwards.

The test checks that each Blender camera and its engine arguments look in the same direction. Lighting is
consistent: time of day 14:00 in the engine, plus a sun lamp in Blender.

## Validation report

**Validation Report** writes the text `Proving Ground Report`. It covers:

- object scale problems;
- missing or unsupported materials;
- registered assets re-checked against their profiles (dimensions, connectors, slots, UVs);
- dense triangle-mesh collision;
- **open connectors**: connector empties that meet no opposite connector.

The placeholders report their open ends on purpose.

**The quality gate is human.** Automated checks validate dimensions, connections and materials only. A kit
becomes production-ready only after you approve it visually in the engine. Nothing here claims artistic approval.

## Evidence (Vulkan, lavapipe)

All three were rendered from the elevated overview cameras:

- `docs/evidence/v1.4/proving_ground_junction_t_lavapipe.png`: the unequal-width T-junction, built with the V1.3
  junction system.
- `docs/evidence/v1.4/proving_ground_rail_double_lavapipe.png`: double-track sleeper placeholders.
- `docs/evidence/v1.4/proving_ground_viaduct_brick_lavapipe.png`: the brick viaduct blockout (spans on piers).

## Verification

`tests/blender_proving_ground.py` (Blender 5.3) checks:

- the 23 bays and their statuses;
- five cameras each;
- pending bays empty;
- roads built;
- sleepers sharing one mesh;
- the engine camera matching the Blender camera;
- a validation report with 0 errors;
- a placeholder replaced by a registered asset;
- a full publish of 358 placements, with reference objects excluded.

D3D11 and D3D12 have not been run.
