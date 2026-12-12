# Environment material library: inventory and verification

Claude Code, 2026-12-12. This is the HANDOFF.md §7 task: catalogue the library, check its listings against the files, list missing material categories, and check licences and provenance.

The work was **read-only**: nothing in the library was moved, changed, copied into the repository or committed. Using any of it in the engine is M3 work and needs owner approval (MASTER_PLAN, S05).

## What was checked

- **Library:** `D:\Downloads\environmentassets`. The collector finished on 2026-12-12 with "1011 downloaded; 3 failed".
- **Listings (SHA-256):**

  | File | SHA-256 |
  |---|---|
  | `catalogue.json` | `ee12fbfc7dc0f86d9825a6d698115adabbc16a9ac3d9c72b92a7287990c8f39d` |
  | `manifest.json` | `d9ac197665ae9db0c3a1ceaaa30d18088638aab919a28d30011c6519718479b3` |
  | `manifest.csv` | `9e2548da447b6e31c17885e9d94e36d0f92c7faa8c51d3605066d0c8a875b2f3` |
  | `coverage.txt` | `cccfe4aedd2ec6bad246c3c290f1de60a4421d0b496ed96ea75fb1bc7caf6e61` |
  | `LICENCES.txt` | `b951478645a1f49c34a97dcec34f1e7842bf7086e5c6048fa923e0c860632795` |

- **Method:** one guarded, read-only pass over every file. Every file was opened read-only, and the SHA-256 of each file is recorded in the report.
  - The manifest, catalogue and CSV were cross-checked against each other and against each folder's `material.json`.
  - Each listed file was checked for presence and size, and against the MD5 recorded for Poly Haven files.
  - Each member of every ambientCG zip was CRC-tested.
  - Each image's PNG signature and header were read.
  - The map channels of each material were listed.
  - The library was searched for unlisted files, folders missing from the manifest, unsafe zip paths and unexpected member types.
- **Report:** `D:\WorldForge\tests\m2-material-library-check.json`, SHA-256 `1e2a8c6993796df1b1cc80c6889d7faf44cca82a219f3f03b4a016df34df113b`. Log: `m2-material-library-check`. 957 s, 74.2 GB read.
- **Tool used.** The pass was made with a session-scratch verifier, not the repository's `scripts/worldforge/inventory_environment.py`, which Codex used on the partial library. The verifier covers what that tool covers, and adds zip member CRCs and the listing cross-checks.
- **If the repository tool is re-run** for a standard snapshot, note that it refuses maps whose longer side is not 2048. This library has 42 such maps (2048 × 2877 up to 2048 × 4224).

## Result: the files match their listings

**0 problems** across 1,016 entries:
- every downloaded file is present, at its recorded size;
- every Poly Haven MD5 matches;
- every member of all 688 ambientCG zips passes its CRC check;
- the catalogue, CSV and each `material.json` agree with the manifest;
- there are no orphan folders, loose files or unsafe zip paths.

| | Count |
|---|---|
| Entries | 1,016: ambientCG 692, Poly Haven 324 |
| Downloaded | 1,011 (3,965 files, 69.1 GiB) |
| Failed (read timeout) | 3: Poly Haven `leaves_forest_ground` (ForestFloor); ambientCG `Ground051` and `Ground053` (SoilEarth). The two ambientCG folders hold only `material.json` |
| No 2K package offered | 2: ambientCG `Ground095C` and `Ground096C` (SoilEarth) |
| Licence field | CC0-1.0 on all 1,016, with `https://creativecommons.org/publicdomain/zero/1.0/` |
| Resolution | All 2K packages. Of the 6,235 map PNGs headers read, 5,997 are 2048 × 2048. 238 are non-square (2048 × 1024: 142; 1024 × 2048: 23; others up to 2048 × 4224) |

**Formats:**
- **Poly Haven:** separate PNG maps (albedo, normal DX and GL, ARM, AO, height, roughness).
- **ambientCG:** one `_2K-PNG.zip` per material, holding PNG maps, plus a `.blend`, `.usdc`, `.mtlx` and `.tres` each. One material, Rock001, ships JPG maps instead.
- **Bit depth:** most maps are 16-bit: 2,159 RGB, 1,300 grey, 307 RGBA and 109 grey with alpha. The 8-bit maps are 1,365 grey, 829 RGB, 141 RGBA and 2 grey with alpha. There are also 14 palette and 9 one-bit maps. `bobbin_texc` decodes through stb_image and has a 16-bit path (`tools/native/src/texc.cpp:154`); stb_image also expands palette and low-bit PNGs. So no conversion step should be needed, though nothing has been compiled from this library yet.

**Map sets:**

| Source | Map set | Materials |
|---|---|---|
| ambientCG | colour, normal GL and DX, roughness, displacement, AO | 529 |
| ambientCG | as above, without AO | 123 |
| ambientCG | with metalness | 19 |
| ambientCG | with opacity | 15 |
| ambientCG | no roughness map (`Gravel001`, `Concrete001`) | 2 |
| Poly Haven | full set | 312 |
| Poly Haven | full set plus mask | 7 |
| Poly Haven | no separate AO (AO is in ARM) | 4 |

**Embedded scenes:** each ambientCG zip carries a `.blend` file (688 in all). Blender files can contain scripts. The terrain pipeline needs none of them: extract only the image maps, and never open these files with script auto-run enabled.

## Labels are candidates, not classifications

- **The collector says so itself.** Categories, tags and biome candidates come from automatic metadata classification. Its manifest says "candidate labels require visual review".
- **Examples of wrong labels:**
  - 313 downloaded materials are tagged as suiting all 12 biomes.
  - ambientCG Bark001–Bark013 and others sit under ForestFloor. They are tree bark, which belongs to the vegetation stream, not the ground.
  - Poly Haven `brown_mud_leaves_01` is a candidate for Desert and Tundra.
- **Folder counts versus tag counts.** The folders hold primary categories only: UrbanRuralTransition 365, RockCliffs 253, SoilEarth 198, GravelPebbles 80, ForestFloor 40, SnowIce 34, GrassMeadow 13, RiverCoastSediment 12, SandDesert 9, MossWeathering 7. MudWetlands (72) and Agricultural (5) exist only as tags, so `coverage.txt` counts tags, not folders.

## Coverage against the terrain needs

- **What was matched:** whole words in titles and provider tags, matched against:
  - the M3 terrain sets (MASTER_PLAN, S05);
  - the HANDOFF §7 first demonstration;
  - the M2 terrain classes;
  - the Loweswater setting.
- **What a hit means:** only that a material is worth reviewing. It is not a verified match. Saved as `D:\WorldForge\tests\m2-material-library-gaps.json`, SHA-256 `f7874507202ace30bc05077781474d1b76349a839f8e65d15a043197d92739fb`.

| Need | Candidates | Note |
|---|---|---|
| Grass / meadow | 36 | Only 13 sit in GrassMeadow. Few are pure grass: many mix leaves or soil |
| Exposed soil / earth | 182 | Plentiful |
| Rock exposure / cliff | 139 | Plentiful. Visual review needed for Lake District slate and volcanic rock |
| Scree / talus / rubble | 4 | **Thin:** ambientCG Ground107, Ground108, Ground111; Poly Haven `rubble` |
| Mud | 63 | Plentiful |
| Moss | 73 | Many are mossy rock or brick, not moss ground |
| Leaf litter / forest floor | 81 | Plentiful (remove the bark sets) |
| Gravel | 120 | Plentiful |
| Pebbles / river sediment / shingle | 103 | Plentiful |
| Sand / lake shore | 114 | Mostly desert or beach sand. Lake-shore gravel and silt need review |
| Slate | 1 | **Gap:** only ambientCG Gravel040. Loweswater's fells are Skiddaw Group slate |
| Bracken / fern | 0 | **Gap:** a dominant fell-side cover |
| Heather / moorland | 0 | **Gap** |
| Peat / bog / marsh | 0 | **Gap** (the M2 wet class) |
| Roots | 8 | |
| Dry-stone wall | 0 | **Gap:** the defining field boundary of the area (a prop or material) |
| Stone wall (any) | 69 | Mostly castle or fort walls |
| Canal bank masonry / brick / cobbles | 65 | Enough for the artificial-bank demonstration |
| Snow | 31 | Not needed for Loweswater M2/M3 |

**Missing material categories to source** (CC0 only):
- **Upland vegetation ground cover:** bracken, heather, moorland grass, rush.
- **Peat and bog.**
- **Slate:** bedrock, scree and slate-rich soil.
- **Dry-stone wall.**
- **Scree** in larger variety.
- **Cleaner single-surface grass.**

If no CC0 source covers some of these, they would need to be made in-house. That is a separate owner decision.

## Licence and provenance

The library has two asset families. Both provider pages were read on 2026-12-12 (read-only; nothing downloaded):

| Family | Provider statement | Commercial use | Attribution |
|---|---|---|---|
| ambientCG (692) | [docs.ambientcg.com/license](https://docs.ambientcg.com/license/): all assets are CC0 1.0 Universal, covering both the downloadable files and the preview renders | Yes. Raw files may ship inside a game | Not required (optional credit text offered) |
| Poly Haven (324) | [polyhaven.com/license](https://polyhaven.com/license): all assets are CC0; they are Poly Haven's own work or donated | Yes, including redistribution | Not required |

- **Poly Haven API terms** ([ToS.md](https://github.com/Poly-Haven/Public-API/blob/master/ToS.md)) apply to the API service, not to the assets.
  - Use is free, including commercial use, with no key.
  - API clients must send a unique User-Agent or Referer. The collector's request headers are not recorded in the library, so this cannot be confirmed from here.
  - The attribution clause covers only live API use inside a product, never downloaded CC0 assets.
- **Per-asset provenance in the manifest:** the provider page, the exact download URL, the size, an MD5 (Poly Haven), and the SHA-256 of every file (in the check report).
- **Assets already in use:** the 12 Poly Haven sets acquired under P-005 already have rows in `ASSET_PROVENANCE.md`. Any asset taken from this library needs its own row before use.
- **Commercial-safe:** yes for both families, on the providers' own terms. No paid, account-gated or non-CC0 asset is in the library.

## Mapping to the M2 terrain classes

HANDOFF §7 asks that classes and masks come from the bake and materials from the material system. The M2 classes (RELIEF_VALIDATION.md) map naturally to material families:

| Class | Family |
|---|---|
| Valley floor and rolling | Grass and meadow over soil |
| Woodland | Leaf litter, moss and roots |
| Steep | Grass, bracken and soil |
| Rocky | Rock, slate and scree |
| Channel and banks | Pebbles, gravel and mud |
| Lake shore | Gravel, sand and silt |
| Wet | Peat, moss and rush |

The rocky, steep and wet families are exactly where the library has gaps. The blended class weights (σ = 40 m, transitions of at least 96.7 m) are a ready input for these material weights.
