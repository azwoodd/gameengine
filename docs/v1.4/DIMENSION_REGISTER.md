# Dimension source register (V1.4)

Generated from `data/infrastructure/dimensions.json` by `scripts/build_infra_handbook.py`. WorldBuilder and the component profiles read the JSON; edit it there, then regenerate.

**Read the category and status before relying on a value.** The brief asks that assumptions are never presented as verified standards:

* **verified_standard**: a national standard or official guidance value
* **manufacturer**: a product dimension from a manufacturer's datasheet
* **historical**: a reference for a specific historical structure (not universal)
* **measured**: measured from this project's geographic data
* **artistic**: an artistic assumption chosen for the game world
* **configurable_default**: a starting value the author is expected to adjust

* status **verified_by_project**: computed and checked by this project's own tools
* status **secondary_source**: read from the listed source via search summaries (the primary document was not opened in this session)
* status **unverified**: not confirmed by any source read in this session - check before relying on it

> V1.4 session: gov.uk, historicengland.org.uk, nationaltrust.org.uk, networkrail.co.uk and wikipedia.org could not be fetched (network policy); values from them are marked accordingly. Never present 'unverified' or 'configurable_default' values as standards.

## Roads

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `carriageway.secondary_street` | 4.1 m x 5.5 m | verified_standard | secondary_source | [surrey_mfs], [mfs] | lightly trafficked two-way secondary streets, excluding parking bays |
| `carriageway.preset.service_access` | 3 m | configurable_default | unverified | [v14_brief], [mfs] | proposed modelling default from the brief; not a universal UK standard |
| `carriageway.preset.narrow_street` | 4.8 m | configurable_default | unverified | [v14_brief], [mfs] | proposed modelling default from the brief; not a universal UK standard |
| `carriageway.preset.residential` | 5.5 m | configurable_default | unverified | [v14_brief], [mfs] | proposed modelling default from the brief; not a universal UK standard |
| `carriageway.preset.urban_two_way` | 6 m | configurable_default | unverified | [v14_brief], [mfs] | proposed modelling default from the brief; not a universal UK standard |
| `carriageway.preset.wider_urban` | 7.3 m | configurable_default | unverified | [v14_brief], [mfs] | proposed modelling default from the brief; not a universal UK standard |
| `road.camber_crossfall` | 0.025 (1 in 40) (range 0 - 0.05 (1 in 20)) | configurable_default | unverified | [worldbuilder] | 2.5 % crossfall default |
| `road.dropped_kerb.upstand` | 25.0 mm | configurable_default | unverified | [project] | kerb upstand at a dropped kerb (vehicle crossover / pedestrian); a modelling default, not a verified design standard |
| `road.dropped_kerb.ramp` | 1.2 m | configurable_default | unverified | [project] | pavement ramp width at a dropped kerb (at most 60 % of the pavement); a modelling default, not a verified design standard |
| `road.dropped_kerb.transition` | 1 m | configurable_default | unverified | [project] | transition kerb length either side of a dropped kerb; a modelling default, not a verified design standard |
| `road.crossing.zebra_width` | 3.2 m | configurable_default | unverified | [project] | zebra crossing width along the road; a modelling default, not a verified design standard |
| `road.roundabout.diameter` | 36 m | configurable_default | unverified | [project] | inscribed circle diameter (outer kerb to outer kerb); a modelling default, not a verified design standard |
| `road.roundabout.circulatory_width` | 8 m | configurable_default | unverified | [project] | circulatory carriageway width; a modelling default, not a verified design standard |
| `road.roundabout.apron` | 1.5 m | configurable_default | unverified | [project] | overrun apron width around the central island; a modelling default, not a verified design standard |

## Kerbs

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `kerb.hb2.width` | 125.0 mm | manufacturer | secondary_source | [marshalls_hb2], [nbs_hb] | BS EN 1340:2003 half battered kerb (HB2) work size |
| `kerb.hb2.height` | 255.0 mm | manufacturer | secondary_source | [marshalls_hb2], [nbs_hb] |  |
| `kerb.hb2.length` | 915.0 mm | manufacturer | secondary_source | [marshalls_hb2], [nbs_hb] | one retailer lists 914 mm; tolerance +/-3 mm |
| `kerb.hb3.height` | 150.0 mm | manufacturer | secondary_source | [nbs_hb] | HB3 125 x 150 mm profile |
| `kerb.upstand` | 125.0 mm (range 0.0 mm - 180.0 mm) | configurable_default | unverified | [mfs] | typical exposed kerb face; set per street; geo_worker raised pavements use 0.12 m |
| `kerb.dropped.upstand_max` | 6.0 mm | verified_standard | secondary_source | [ts_dda], [inclusive_mobility] | flush dropped kerb tolerance at crossings |

## Pavements

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `footway.width.normal` | 2 m | verified_standard | secondary_source | [ts_dda], [inclusive_mobility] | normal minimum: two wheelchair users can pass |
| `footway.width.absolute_min` | 1.5 m | verified_standard | secondary_source | [ts_dda] | constrained locations (bus stops, obstacles) |
| `flag.600x600.size` | 600.0 mm x 600.0 mm x 50.0 mm | manufacturer | secondary_source | [nbs_flags], [jdpipes_flags] | BS EN 1339 flag, supplier reference B50 |
| `flag.450x450.size` | 450.0 mm x 450.0 mm x 50.0 mm | manufacturer | secondary_source | [nbs_flags], [jdpipes_flags] | listed as a small-element size by some suppliers |

## Road markings

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `marking.yellow_line.width` | 50.0 mm | verified_standard | secondary_source | [rbkc_markings], [tsm5] | council document: standard 50 mm (100 mm with permission); data/road_markings_uk.json still uses 75 mm - unresolved until TSM Ch.5 is read |
| `marking.table` | - | configurable_default | unverified | [tsm5] | every value in data/road_markings_uk.json is PROVISIONAL (see its status field) |

## Railway track

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `rail.gauge.standard` | 1.435 m | verified_standard | secondary_source | [orr_metrolink] | between inner running faces; ORR table 5.5 (Metrolink plain ballasted track) |
| `rail.56e1` | height 158.8 mm, head 69.8 mm, web 20.0 mm, foot 140.0 mm, kg_m 56.3 m | manufacturer | secondary_source | [bs_rails] | BS 113 lb rail |
| `rail.60e2` | height 172.0 mm, head 72.0 mm, web 16.5 mm, foot 150.0 mm, kg_m 60.03 m | manufacturer | secondary_source | [bs_rails] | 60E1 shares height and foot width |
| `sleeper.spacing` | 650.0 mm (range 600.0 mm - 700.0 mm) | configurable_default | secondary_source | [railwaynews], [nr_s102] | mainline 650-700 mm (1430-1540 per km); RT/CE/S/102 governs |
| `sleeper.concrete.size` | 2.5 m x 285.0 mm x 210.0 mm | configurable_default | unverified | [nr_trk030], [trackwork] | G44-like monoblock; length/width/depth not confirmed from Network Rail drawings |
| `sleeper.timber.size` | 2.6 m x 250.0 mm x 130.0 mm | configurable_default | unverified | [worldbuilder] | common UK softwood/hardwood sleeper size; not confirmed |
| `track.centres` | 3.4 m (range 3.4 m - 4.5 m) | configurable_default | unverified | [nr_s102] | double track centre spacing; the 'six foot' is a named interval, not an exact measurement |
| `ballast.depth_below_sleeper` | 300.0 mm | configurable_default | secondary_source | [wp_ballast], [nr_s102] | general reference value; RT/CE/S/102 not read |
| `ballast.shoulder` | 300.0 mm (range 150.0 mm - 450.0 mm) | configurable_default | secondary_source | [wp_ballast] | general reference 150-450 mm |
| `rail.inclination` | 0.05 (1 in 20) | configurable_default | unverified | [worldbuilder] | 1:20 rail cant towards the track centre (UK practice; not confirmed) |
| `track.cant.max` | 150.0 mm | configurable_default | unverified | [worldbuilder] | upper limit for authored cant; check Network Rail track geometry standards |
| `turnout.crossing_angle.1_in_8` | 0.125 (1 in 8) | configurable_default | unverified | [worldbuilder] | 1 in 8 crossing: parameterised turnout option; verify against Network Rail S&C designs |
| `turnout.crossing_angle.1_in_9_25` | 0.1081 (1 in 9.25) | configurable_default | unverified | [worldbuilder] | 1 in 9.25 crossing: parameterised turnout option; verify against Network Rail S&C designs |
| `turnout.crossing_angle.1_in_15` | 0.06667 (1 in 15) | configurable_default | unverified | [worldbuilder] | 1 in 15 crossing: parameterised turnout option; verify against Network Rail S&C designs |

## Tramway

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `rail.gauge.metrolink_grooved` | 1.432 m | measured | secondary_source | [orr_metrolink] | ORR table 5.4: Metrolink grooved (street) track nominal gauge |
| `rail.59r2` | height 180.0 mm, foot 180.0 mm, head_with_groove 113.0 mm, web 12.0 mm, kg_m 58.14 m | manufacturer | secondary_source | [am_grooved] | grooved tram rail Ri59N; column meaning interpreted from a table summary - check the datasheet; Metrolink's actual section not confirmed |

## Brick viaducts

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `viaduct.msjar.arches` | 224 count | historical | unverified | [v14_brief], [he_1200837] | quoted in the brief; Historic England text not read here |
| `viaduct.msjar.arch_span` | 9.144 m | historical | unverified | [v14_brief] | 30 ft average span and height (historical average, not a universal dimension) |
| `viaduct.msjar.width` | 8.534 m | historical | unverified | [v14_brief] | 28 ft width |

## Steel bridges

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `viaduct.castlefield_steel.length` | 330 m | historical | secondary_source | [wp_castlefield], [nt_castlefield] | former GNR steel viaduct, eight spans of similar design, 1892-93, Heenan & Froude; Grade II (1292315) |
| `viaduct.castlefield_steel.height` | 17 m | historical | secondary_source | [wp_castlefield] | infobox height |
| `viaduct.castlefield_steel.spans` | 8 count | historical | secondary_source | [wp_castlefield], [graces] | steel columns tied by lattice girders, riveted cylindrical collars |

## Canal walls

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `canal.water_depth` | 1.5 m | artistic | unverified | [worldbuilder] | geo_worker water.DEPTH default; LiDAR does not see the bed - author or estimate it |
| `canal.towpath.width` | 2 m (range 1.2 m - 3.5 m) | configurable_default | unverified | [worldbuilder] | artistic default; measure locally |
| `canal.coping.size` | 550.0 mm x 150.0 mm | artistic | unverified | [worldbuilder] | stone coping width x height: wall thickness (0.45 m default) + 50 mm overhang each side; measure local examples |

## Pedestrian infrastructure

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `railing.height` | 1.1 m | configurable_default | unverified | [worldbuilder] | guarding height default; check BS 6180 / Approved Document K for the situation |
| `steps.riser` | 160.0 mm (range 150.0 mm - 170.0 mm) | configurable_default | unverified | [worldbuilder] | public stair riser default |
| `steps.going` | 300.0 mm (range 280.0 mm - 350.0 mm) | configurable_default | unverified | [worldbuilder] | public stair going default |

## Scale references

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `scale.humanoid.height` | 1.75 m | artistic | unverified | [worldbuilder] | scale reference figure in the proving ground |
| `scale.car.size` | 4.2 m x 1.8 m x 1.5 m | artistic | unverified | [worldbuilder] | scale reference hatchback (length, width, height) |

## Bridge

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `bridge.dsm_deck_heights` | - | measured | secondary_source | [project] | DSM-derived deck heights are reference only (brief 13): never trusted as surveyed deck levels |
| `bridge.steel_plate.span` | 18 m | configurable_default | unverified | [project] | steel span starting value for plate girder railway bridges (Bridge From Alignment); a modelling default, not a structural or standard value |
| `bridge.steel_plate.girder_depth` | 1.8 m | configurable_default | unverified | [project] | plate girder depth below the deck; roughly span / 10 as a visual starting point; a modelling default, not a structural or standard value |
| `bridge.steel_lattice.span` | 30 m | configurable_default | unverified | [project] | lattice truss span starting value; a modelling default, not a structural or standard value |
| `bridge.steel_lattice.truss_height` | 5 m | configurable_default | unverified | [project] | through truss height (bottom to top chord); a modelling default, not a structural or standard value |
| `bridge.steel_lattice.panel` | 3.75 m | configurable_default | unverified | [project] | truss panel length (Warren diagonals); a modelling default, not a structural or standard value |
| `bridge.concrete.span` | 25 m | configurable_default | unverified | [project] | concrete road bridge span starting value; a modelling default, not a structural or standard value |
| `bridge.concrete.deck_depth` | 1.6 m | configurable_default | unverified | [project] | deck surface to soffit (slab and box girder); a modelling default, not a structural or standard value |
| `bridge.concrete.barrier_height` | 900.0 mm | configurable_default | unverified | [project] | concrete parapet barrier height (plus a steel rail); a modelling default, not a structural or standard value |
| `bridge.concrete.deck_width` | 11 m | configurable_default | unverified | [project] | two-lane road deck between barrier faces plus margins; a modelling default, not a structural or standard value |

## Project datum

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `castlefield.h0` | 22 m | measured | verified_by_project | [project] | world.json h0 from the EA LiDAR DTM (geo_worker/h0.py) |
| `castlefield.vector_alignment` | -500.0 mm x -2.5 m | measured | verified_by_project | [project] | Overture -> LiDAR building-edge alignment (geo.json) |

## Masonry

| Key | Value | Category | Status | Sources | Note |
|---|---|---|---|---|---|
| `brick.work_size` | 215.0 mm x 102.5 mm x 65.0 mm | verified_standard | secondary_source | [wienerberger], [designingbuildings] | UK clay brick (BS EN 771-1 tolerances T2 +/-4/3/2 mm) |
| `brick.joint` | 10.0 mm | verified_standard | secondary_source | [designingbuildings] | nominal mortar joint; coordinating size 225 x 112.5 x 75 mm |

## Sources

* [marshalls_hb2] Marshalls, 125 x 255 Half Battered Kerb datasheet (BS EN 1340:2003) - <https://media.marshalls.co.uk/image/upload/v1523957771/125_x_255_Half_Battered_Kerb_Datasheet.pdf>
* [nbs_hb] NBS Source, Half battered kerb (HB2 125 x 255 mm, 915 mm) - <https://source.thenbs.com/product/half-battered-kerb/vK64aRxVxFRU4ZSEh36WiM>
* [nbs_flags] NBS Source, British Standard paving (BS EN 1339) - <https://source.thenbs.com/product/british-standard-paving/2ZhoVCz3m6oS4vTc6GV9pu>
* [jdpipes_flags] JD Pipes, flag paving size table (BS EN 1339 types) - <https://www.jdpipes.co.uk/products-and-services/landscape-finishing-products/flag-paving>
* [ts_dda] Transport Scotland, Disability Discrimination Act good practice guide for roads, 4 Design standards - <https://www.transport.gov.scot/publication/disability-discrimination-act-good-practice-guide-for-roads-contents/j11185-06>
* [inclusive_mobility] DfT, Inclusive Mobility (2021), section 4.1 (not read: host unreachable) - <https://www.gov.uk/government/publications/inclusive-mobility-making-transport-accessible-for-passengers-and-pedestrians>
* [surrey_mfs] Surrey County Council Healthy Streets 5.4 (citing Manual for Streets) - <https://surreycc.gov.uk/land-planning-and-development/healthy-streets/requirements-and-guidance/section?id=5.4>
* [mfs] DfT, Manual for Streets (2007), section 7 (not read: host unreachable) - <https://www.gov.uk/government/publications/manual-for-streets>
* [tsm5] DfT, Traffic Signs Manual Chapter 5 Road Markings (2018) (not read: host unreachable) - <https://www.gov.uk/government/publications/traffic-signs-manual>
* [rbkc_markings] Royal Borough of Kensington and Chelsea, Part 2 traffic signs and road markings - <https://www.rbkc.gov.uk/media/document/part-2---traffic-signs-and-road-markings>
* [bs_rails] British Steel, Rail profiles and grades (2026) - <https://www.britishsteel.co.uk/wp-content/uploads/2026/07/Rail-profiles-and-grades-20.07.26-1.pdf>
* [am_grooved] ArcelorMittal, Grooved rails (59R2 / Ri59N) - <https://rails.arcelormittal.com/wp-content/uploads/2023/10/ArcelorMittal-GROOVED-Rails-EN.pdf>
* [orr_metrolink] Office of Rail and Road report, Manchester Metrolink track dimensions tables 5.4 / 5.5 - <https://www.orr.gov.uk/media/18519/download>
* [nr_s102] Network Rail RT/CE/S/102 Track construction standards (ballast depths, shoulders, sleeper spacing) (not read) - <https://standards.globalspec.com/std/1414834/rt-ce-s-102-issue-5>
* [nr_trk030] Network Rail NR/L2/TRK/030 concrete sleepers and bearers (not read) - <https://standards.globalspec.com/std/9992315/nr-l2-trk-030>
* [railwaynews] railwaynews.net wiki, railway sleepers (650-700 mm, 1430-1540 per km) - <https://railwaynews.net/wiki/what-are-railway-sleepers-railroad-ties-concrete-vs-wood>
* [wp_ballast] Wikipedia, Track ballast (300 mm depth, 150-450 mm shoulder) - general reference - <https://en.wikipedia.org/wiki/Track_ballast>
* [trackwork] Trackwork Moll, concrete sleepers (G44, EG47 for Network Rail) - <https://www.trackwork.co.uk/track-materials/concrete-sleepers/>
* [wienerberger] Wienerberger UK, technical guidance: brick dimensions and tolerances (BS EN 771-1) - <https://www.wienerberger.co.uk/content/dam/wienerberger/united-kingdom/marketing/documents-magazines/technical/brick-technical-guidance-sheets/UK_MKT_DOC_Tech%20Guidance%20Sheet%20Dimensions%20and%20Tolerances.pdf>
* [designingbuildings] Designing Buildings Wiki, Brick sizes (coordinating size 225 x 112.5 x 75) - <https://www.designingbuildings.co.uk/wiki/Brick_sizes>
* [he_1200837] Historic England list entry 1200837, Manchester South Junction and Altrincham Railway Viaduct (not read: host unreachable) - <https://historicengland.org.uk/listing/the-list/list-entry/1200837>
* [he_1292315] Historic England list entry 1292315, Castlefield Railway Viaduct from G-Mex to Dawson Street (not read) - <https://historicengland.org.uk/listing/the-list/list-entry/1292315>
* [wp_castlefield] Wikipedia, Castlefield Viaduct (8 steel spans, 330 m, height 17 m) - <https://en.wikipedia.org/wiki/Castlefield_Viaduct>
* [nt_castlefield] National Trust, History of Castlefield Viaduct (330 m steel viaduct, 1892) - <https://www.nationaltrust.org.uk/visit/cheshire-greater-manchester/castlefield-viaduct/history-of-castlefield-viaduct>
* [graces] Grace's Guide, Castlefield Viaduct (Heenan and Froude; steel columns, lattice girders, riveted collars) - <https://gracesguide.co.uk/Castlefield_Viaduct>
* [v14_brief] User's V1.4 brief section 20 (historical reference quoted by the user)
* [project] Bobbin Mill project data (worlds/castlefield, geo_worker)
* [worldbuilder] WorldBuilder / geo_worker defaults (artistic or configurable)
