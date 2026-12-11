# Research: techniques, datasets, demo site, sources

Compiled 2026-12-11 by Claude Code.

- **✔** = checked against a web source in this session (the source is listed).
- **○** = from prior knowledge, **not** re-checked; verify before relying on it.

This is a starting point, not exhaustive. The planning agent should deepen each system's research, starting from its primary sources.

## A. Games: verified technique → what we take

| Game | Technique | Status | What we adapt / the limitation |
|---|---|---|---|
| Far Cry 5 (Ubisoft, GDC 2018, Étienne Carrier) | Houdini-based tools generate biomes, terrain texturing, freshwater networks, cliff rocks and more over about 100 km² of terrain that changed daily. Vegetation follows local conditions: denser forest on north faces through soil humidity, and species compete | ✔ | Rules as artist-tuned data driven by terrain fields; regenerate when inputs change. We use our own C++ and Python, not Houdini |
| Horizon Zero Dawn (Guerrilla, GDC 2017, Jaap van Muijden) | **GPU runtime placement:** 2D density maps from world data and logic, dithered into points. 500+ asset types, about 100k objects in scene, world data about 4 MB/km². Artists paint over base maps; layered density maps with threshold tests | ✔ | Placement as a pure function of maps lets edits to the maps (clearing, roads) remove vegetation automatically. We start on the CPU per cell; the GPU comes only if measurements demand it |
| Ghost Recon Wildlands (Ubisoft, GDC 2017 "Terrain Tools and Technology", Benoit Martinez) | Roads by terrain-following pathfinding with tunable curviness, areas to avoid and attraction to existing roads (so new roads branch from the network). Roads adapt when the terrain changes. Houdini for road and river terrain edits and placement rules; World Machine terrain (not fully deterministic, per a developer) | ✔ | A cost-based path for **NPC or initial-civilisation** tracks, and a proposal tool for players. Determinism is essential: avoid nondeterministic external tools |
| The Matrix Awakens / City Sample (Epic) | City layout and freeway built in Houdini (City Layout operator) → a Rule Processor populates assets, AI and audio. A later version rebuilt with UE's internal PCG framework | ✔ | One layout generator's output drives many systems. The building generator itself isn't documented publicly |
| No Man's Sky (GDC 2017 talks: Sean Murray "Building Worlds Using Math(s)", Innes McKendrick "Continuous World Generation") | Seeded noise terrain generated on demand; player terrain edits stored as a bounded list of operations | ○ | Edits as compact operations with caps; generation from seed and coordinates |
| Minecraft | Chunk generation in stages with neighbour requirements (noise → surface → carvers → features → structures → light). **Once generated, the whole chunk is saved**, so generator updates only affect new chunks | ○ | Our hybrid: natural layers are regenerated plus deltas; entities are owned. Generation stages with dependency radii are a good model |
| Valheim | Heightmap terrain; biomes from distance and noise; terraforming saved as per-zone height and paint modifications (heavy terraforming bloats saves) | ○ | Per-cell sparse delta rasters with caps and compression |
| Rust (Facepunch) | Map layers: height, splat, biome, alpha, water and a **topology bitmask** (field, forest, road, river, beach, cliff, monument…); hand-made monuments placed with terrain blending | ○ | A topology bitmask layer per cell; hand-made "monuments" ≈ our authored ruins and camps |
| 7 Days to Die | Random world generation: districts and town tiles filled with hand-made points of interest; a road graph | ○ | Hand-made prefabs placed by rules are robust for early ruins |
| Cities: Skylines | Network nodes and segments (Bezier), segment profiles (lanes, meshes); zoning cells along road frontage; growable buildings spawn on zones | ○ | Our network data model; parcels from frontage for later settlement growth |
| Dwarf Fortress | Coarse world and history simulation before play; sites materialise in detail when visited | ○ | The simulation-LOD principle: abstract history and economy, then deterministic materialisation |
| Microsoft Flight Simulator (Asobo) | Streamed elevation and imagery plus procedural or AI reconstruction of buildings from footprints; quality varies with data | ○ | Real data + procedural fill + LOD. Data gaps need fallbacks |
| FUEL (Asobo, 2009) | A very large drivable landscape on 2009 consoles: terrain from data plus procedural detail and vegetation | ○ | Proof that huge traversable worlds fit modest hardware when detail is procedural |
| Elite Dangerous (Stellar Forge) | Rule-based generation from physical models at galaxy scale | ○ | Constrain generation with physical rules (hydrology, climate) |
| Police Simulator: Patrol Officers (Aesir) | Modular building tilesets, small team | ○ | Make a high-quality reference first, then generators that reproduce it |

## B. Papers and techniques (by system)

| System | Reference | Status | Use |
|---|---|---|---|
| Terrain and roads, runtime editing | Bruneton & Neyret, *Real-time rendering and editing of vector-based terrains*, CGF 27(2) 2008 (Eurographics), and the Proland engine (INRIA) | ✔ (paper); Proland licence **Unknown** | Roads and rivers as vector data rasterised into the terrain on the fly, in a quadtree: the closest prior art to player-drawn roads that reshape terrain |
| Terrain erosion | Rune Skovbo Johansen, *Fast and Gorgeous Erosion Filter* (blog, 2026-03-30): erosion emulated as a filter over any height function, GPU-friendly, simple in chunks; a Blender port under MPL-2.0 | ✔ | Local, chunk-friendly erosion detail at runtime. **Implement from the description**: Shadertoy code defaults to CC BY-NC-SA |
| Terrain survey | Galin et al., *A Review of Digital Terrain Modeling*, Eurographics STAR 2019 | ○ | Overview of terrain techniques |
| Hydrology-first terrain | Génevaux et al., *Terrain generation using procedural models based on hydrology*, SIGGRAPH 2013 | ○ | For fictional seeds: rivers first, terrain fitted around them |
| Uplift and fluvial erosion | Cordonnier et al., CGF 2016 | ○ | Fictional large-scale terrain (offline) |
| Depression filling | Barnes, Lehman & Mulla, *Priority-Flood*, 2014 | ○ | Hydrological conditioning of the DEM |
| Flow directions | Tarboton, D-infinity, 1997 | ○ | Flow accumulation |
| Roads | Galin et al., *Procedural Generation of Roads*, CGF 2010; *Authoring Hierarchical Road Networks*, 2011 | ○ | Cost-based road paths on terrain |
| Villages | Emilien et al., *Procedural generation of villages on arbitrary terrains*, The Visual Computer 2012 | ○ | Placing initial-civilisation settlements and ruins |
| Edits surviving regeneration | Lipp et al., *Interactive modeling of city layouts using layers of procedural content*, CGF 2011 | ○ | Directly relevant: manual edits kept while procedural content regenerates |
| Buildings | Müller et al., *Procedural Modeling of Buildings* (CGA shape), SIGGRAPH 2006; Wonka et al., *Instant Architecture*, 2003 | ○ | Facade and kit rules |
| Roofs | Kelly & Wonka, *Procedural extrusions*, SIGGRAPH 2011; Felkel & Obdržálek, straight skeleton, 1998; Aichholzer et al., 1995 | ○ | Roofs from footprints |
| Interiors | Merrell, Schkufza & Koltun, *Computer-generated residential building layouts*, 2010 | ○ | Later: auto-layout for NPC buildings |
| Terrain LOD | Strugar, *CDLOD*, 2009; Losasso & Hoppe, *Geometry clipmaps*, 2004 | ○ | Later GPU terrain LOD |
| Sky and atmosphere | Hillaire, *A Scalable and Production Ready Sky and Atmosphere Rendering Technique*, EGSR 2020; Bruneton's 2017 precomputed scattering code (BSD) | ○ | Aerial perspective and sky |
| Impostors | Octahedral impostors (Ryan Brucks, 2018) | ○ | Distant trees |
| Navigation | Recast/Detour with tile cache (zlib licence) | ○ | Off-road NPC and animal navigation; local tile rebuilds |
| AI LOD | Brockington, *Level-of-detail AI for a large role-playing game*, AI Game Programming Wisdom, 2002 | ○ | Simulation LOD |

## C. Geographic datasets (use region extracts only; ask Aaron before downloading)

| Data | Resolution | Licence | Status | Use and caveat |
|---|---|---|---|---|
| **Copernicus DEM GLO-30** | ~30 m, global | Free of charge, worldwide (Copernicus WorldDEM-30 licence, Article 6 obligations: inform recipients of the source; modified-data notice). On AWS as COGs (`copernicus-dem-30m`); some country tiles not public | ✔ | **Primary elevation.** It's a surface model: trees and buildings add height, so de-bias forests |
| FABDEM (forests and buildings removed) | ~30 m | **CC BY-NC-SA 4.0** (one listing differs) | ✔ | Ideal bare earth, but **non-commercial: don't use for the game.** Reference only |
| GEBCO grid | ~450 m | Free use with attribution | ○ | Bathymetry and coastline depth |
| HydroSHEDS / HydroRIVERS / HydroLAKES | 3–15 arc-second; vectors | v1: free for scientific, educational and commercial use under a licence agreement; v2 core: CC-BY 4.0 (one catalogue record says NC: check) | ✔ (with caveat) | Validate our computed rivers and lakes |
| WorldClim 2.1 / CHELSA | ~1 km | CC BY 4.0 | ○ | Temperature and precipitation |
| SoilGrids 2.0 | 250 m | CC BY 4.0 | ○ | Soil depth and texture → fertility, vegetation |
| Potential natural vegetation (Hengl et al. 2018, PeerJ 6:e5457) | 1 km | Paper CC-BY 4.0; dataset on Harvard Dataverse (doi 10.7910/DVN/QQHCIK), licence to check | ✔ (paper) | **Vegetation without human influence**: exactly the "no civilisation" premise |
| Köppen–Geiger (Beck et al.) | 1 km | CC BY 4.0 | ○ | Climate class → biome rules |
| GLiM lithology | Vector | CC BY | ○ | Rock types → stone and ore resources (procedural deposits conditioned on lithology) |
| Natural Earth | Coarse | Public domain | ○ | Coastlines at overview scale |
| OpenStreetMap | Vector | ODbL (share-alike database) | ○ | **Don't import infrastructure.** At most coastlines or water for validation |
| EA LiDAR DTM 1 m (England) | 1 m | Open Government Licence | ○ (already used in the Manchester work) | **Validation ground truth only** |
| OS Open Rivers / OS Terrain 50 | Vector / 50 m | OGL | ○ | Validation |
| Land cover (ESA WorldCover etc.) | 10 m | CC BY 4.0 | ○ | Shows **modern, human-shaped** cover: use only as a mask of what to *undo* |

**Important reasoning (Proposed):**
- 1 m LiDAR exists for only a few countries. A demo built from it proves nothing about a planet.
- Build the demo from **global-resolution inputs** (30 m) plus procedural detail.
- Use LiDAR only to *measure* how believable the amplified terrain is.

## D. Candidate demo site: Loweswater valley, Lake District, Cumbria (Proposed)

**Why:**
- In a few km² it has:
  - a natural lake (Loweswater);
  - broadleaf woodland on the south-west shore (Holme Wood, with the Holme Force waterfall);
  - fells: Burnbank Fell 475 m (NY 110 209), Blake Fell (NY 110 196), Mellbreak 512 m (NY 148 186);
  - becks;
  - open grassland and flat valley floor (agricultural and development land).
- England has full 1 m LiDAR for validation.
- Aaron can visit for reference photos.

**Human imprints to ignore:** the hamlet of Loweswater (NY 140 209), farms, lanes, field walls. None is imported, and the DTM imprint at 30 m is small.

**Grid references:** ✔ for the summits and village above (Wikipedia, Walking Englishman). The region extent and the 250 m reference tile still need choosing on a map with Aaron. A suggested start is a 2×2 km box centred near NY 122 212 (about E312200 N521200), with the reference tile on the Holme Wood shore.

**Alternative:** Ennerdale, a "Wild Ennerdale" rewilding area with few roads and a lake raised by a weir. Choose a coast site only if Aaron wants coastline first.

## E. Sources checked in this session (2026-12-11)

- Far Cry 5: [GDC Vault session](https://gdcvault.com/play/1025557/Procedural-World-Generation-of-Far), [PlayStation Blog (Carrier)](https://blog.playstation.com/2018/03/22/the-procedural-world-generation-of-far-cry-5/), [SideFX talk](https://www.sidefx.com/learn/talks/procedural-world-generation-far-cry-5/), [80.lv](https://80.lv/articles/houdini-procedural-world-generation-of-far-cry-5/)
- Horizon Zero Dawn: [slides (PDF)](https://www.guerrilla-games.com/media/News/Files/GDC2017_VanMuijden_GPUBasedProceduralPlacementInHorizonZeroDawn.pdf), [Guerrilla page](https://www.guerrilla-games.com/read/gpu-based-procedural-placement-in-horizon-zero-dawn), [GDC Vault](https://www.gdcvault.com/play/1024120/GPU-Based-Run-Time-Procedural)
- Ghost Recon Wildlands: [GDC Vault (free)](https://gdcvault.com/play/1024708/-Ghost-Recon-Wildlands-Terrain), [80.lv procedural technology](https://80.lv/articles/procedural-technology-in-ghost-recon-wildlands/), [80.lv world building](https://80.lv/articles/procedural-world-building-in-ghost-recon-wildlands/), [World Machine forum](https://forum.world-machine.com/t/wm-used-in-ghost-recon-wildlands-part-deux-more-details/4457)
- City Sample / Matrix Awakens: [Epic docs](https://dev.epicgames.com/documentation/en-us/unreal-engine/city-sample-project-unreal-engine-demonstration), [Houdini quick start](https://dev.epicgames.com/documentation/unreal-engine/city-sample-quick-start-for-generating-a-city-and-freeway-using-houdini), [PCG version](https://dev.epicgames.com/documentation/unreal-engine/city-sample-pcg-for-unreal-engine?lang=en-US), [SideFX talk](https://www.sidefx.com/learn/talks/the-matrix-awakens-generating-a-world/)
- Bruneton & Neyret 2008: [Eurographics library](https://diglib.eg.org/items/6c9ac337-23f9-4d26-a584-201cc7fc3e3d), [INRIA page](https://evasion.inrialpes.fr/Publications/2008/BN08), [Proland edit docs](https://proland.inrialpes.fr/doc/proland-4.0/edit/html/index.html)
- Erosion filter: [80.lv](https://80.lv/articles/fast-terrain-erosion-filter-that-emulates-erosion-without-simulation), [runevision blog, March 2026](https://blog.runevision.com/2026/03/), [Blender port (MPL-2.0)](https://www.blendernation.com/2026/05/05/free-download-quick-erosion-filter/)
- Copernicus DEM: [AWS registry](https://registry.opendata.aws/copernicus-dem/), [licence PDF](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM/resources/license/License-COPDEM-30.pdf), [Copernicus Dataspace](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM)
- FABDEM: [ERL paper](https://iopscience.iop.org/article/10.1088/1748-9326/ac4d4f), [GEE community catalogue (licence)](https://gee-community-catalog.org/projects/fabdem/), [Fathom licensing](https://www.fathom.global/insight/fabdem-download/)
- HydroSHEDS: [terms of use](https://hydrosheds.org/terms-of-use), [HydroRIVERS](https://hydrosheds.org/page/hydrorivers), [v2](https://www.hydrosheds.org/products/hydrosheds-v2)
- Potential natural vegetation: [PeerJ article](https://peerj.com/articles/5457)
- Site: [Burnbank Fell](https://wikipedia.com/wiki/Burnbank_Fell), [Loweswater village](https://Www.wikipedia.org/wiki/Loweswater_(village)), [Walking Englishman: Mellbreak](https://walkingenglishman.com/lakes47.html)
- LAG licence: Aaron's field guide `C:\Users\Work\Documents\Codex\2026-12-01\can\outputs\BobbinMill_LAG_Blender_Field_Guide.md`, line 288 (Personal Edition v1.0 §§1–4)
