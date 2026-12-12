// Checkpoint 1: stable identity for each possible tree (S3; contracts A3, A5; D-24, D-25).
#include <algorithm>
#include <cstdio>
#include <map>
#include <random>
#include <set>

#include "TestHarness.hpp"
#include "TreeFixture.hpp"
#include "forge/geo/Hash.hpp"
#include "forge/terrain/TerrainEdits.hpp"
#include "forge/terrain/TileMesh.hpp"

using namespace treefx;

namespace {

std::string hex(uint64_t v) {
    char b[24];
    std::snprintf(b, sizeof b, "0x%016llx", (unsigned long long)v);
    return b;
}

// Union of per-tile evaluations in the given order. Fails on a key owned twice.
std::vector<Candidate> per_tile_union(const std::vector<Tile>& order, const StandConfig& cfg) {
    std::map<uint64_t, Candidate> all;
    for (const Tile& t : order)
        for (const Candidate& c : accept_owned({t}, cfg)) {
            CHECK_MSG(all.emplace(c.key, c).second, "site owned twice: " << describe(c.tuple));
        }
    std::vector<Candidate> out;
    for (auto& [k, c] : all) out.push_back(c);
    return out;
}

// No two accepted sites closer than the exclusion radius, including across tile and face edges.
void check_spacing(const std::vector<Candidate>& sites, double r) {
    int close = 0;
    for (size_t a = 0; a < sites.size(); ++a)
        for (size_t b = a + 1; b < sites.size(); ++b) {
            const DVec3 d = sites[a].foot - sites[b].foot;
            if (dot(d, d) < r * r) ++close;
        }
    CHECK_MSG(close == 0, close << " accepted pairs closer than " << r << " m");
}

}  // namespace

FT_TEST(tree_key_reference_vectors) {
    // Values from an independent Python implementation of the field chain (scratch nsk_ref.py; listed in
    // research/worldforge/CLAUDE_TREE_RESULTS.md).
    constexpr uint64_t seed = kWorldSeed, tile = 0x1234'5678'9ABC'DEF0ull;
    CHECK(kNaturalSiteDomain == 0x57464E5349544531ull);
    CHECK(natural_site_key({0, 0, 0, 0, 0, 0}) == 0x7cd00ebe18dcc2d2ull);
    CHECK(natural_site_key({seed, 1, 1, 1, tile, 0}) == 0xfc70c03dbcd35ce0ull);
    CHECK(natural_site_key({seed, 1, 1, 1, tile, 4095}) == 0x07581e7428308f30ull);
    CHECK(natural_site_key({seed, 1, 1, 2, tile, 0}) == 0x8893685e83eb4be0ull);
    CHECK(natural_site_key({seed + 1, 1, 1, 1, tile, 0}) == 0x5c18369b0fba0cffull);
    // A distinct domain from the three-argument site_id, whose golden values stay untouched.
    CHECK(natural_site_key({seed, 1, 1, 1, tile, 0}) != site_id(tile, 1, 0));
    // Pilot stratum index: (j / 2) * 64 + (i / 2).
    CHECK(stratum_index(0, 0) == 0 && stratum_index(1, 1) == 0 && stratum_index(2, 0) == 1);
    CHECK(stratum_index(0, 2) == 64 && stratum_index(127, 127) == 4095 && stratum_index(126, 3) == 64 + 63);
}

FT_TEST(tree_key_excludes_minor_density_and_runtime_inputs) {
    const StandArea a = pilot_area();
    const Tile t = a.corner_tile;
    const StandConfig base = stand_config();
    StandConfig minor = stand_config(kWorldSeed, 1, 7), dense = stand_config(kWorldSeed, 1, 0, 0.9);
    dense.exclusion_radius_m = 1.0;
    for (uint32_t idx : {0u, 1u, 63u, 64u, 2080u, 4095u}) {
        const Candidate c0 = make_candidate(t, idx, base), c1 = make_candidate(t, idx, minor), c2 = make_candidate(t, idx, dense);
        CHECK(c0.key == c1.key && c0.key == c2.key);
        CHECK(c0.s_q == c1.s_q && c0.t_q == c2.t_q && c0.tuple == c2.tuple);
        CHECK(c0.foot.x == c2.foot.x && c0.foot.y == c2.foot.y && c0.foot.z == c2.foot.z);
        CHECK(c0.tuple.species_group == kGroupWoody && c0.tuple.layer == kLayerTrees);
        CHECK(c0.key == natural_site_key(c0.tuple));
        // Stratum (i, j) = (2 * (idx % 64), 2 * (idx / 64)); the candidate stays within (0.12, 1.88) of it.
        const int64_t i0 = 2 * (idx % 64) * kSubUnits, j0 = 2 * (idx / 64) * kSubUnits;
        CHECK(c0.s_q > i0 + kSubUnits * 12 / 100 - 1 && c0.s_q < i0 + kSubUnits * 188 / 100 + 1);
        CHECK(c0.t_q > j0 + kSubUnits * 12 / 100 - 1 && c0.t_q < j0 + kSubUnits * 188 / 100 + 1);
    }
    // The batched generator and the single-candidate path agree bit for bit.
    const std::vector<Candidate> all = tile_candidates(t, base);
    CHECK(all.size() == (size_t)kStrataPerTile);
    for (uint32_t idx : {0u, 777u, 4095u}) {
        const Candidate c = make_candidate(t, idx, base);
        CHECK(all[idx].key == c.key && all[idx].foot.x == c.foot.x && all[idx].foot.z == c.foot.z);
    }
}

FT_TEST(tree_site_registry_refuses_conflicting_tuples) {
    SiteRegistry reg;
    std::string err;
    const NaturalSiteTuple a{kWorldSeed, 1, 1, 1, 0xABCDull, 5}, b{kWorldSeed, 1, 1, 1, 0xABCDull, 6};
    CHECK_MSG(reg.record(a, err), err);
    CHECK_MSG(reg.record(a, err), err);  // the same tuple again is fine
    CHECK_MSG(reg.record(b, err), err);
    CHECK(reg.size() == 2);
    // A different tuple under an existing digest (forced here; a real collision or a corrupt record).
    err.clear();
    CHECK(!reg.record(natural_site_key(a), b, err));
    CHECK(err.find("index=5") != std::string::npos && err.find("index=6") != std::string::npos);
    CHECK(reg.find(natural_site_key(a)) && *reg.find(natural_site_key(a)) == a);
    // Every candidate of the stand registers without conflict.
    const StandArea area = pilot_area();
    SiteRegistry all;
    for (const Tile& t : area.tiles)
        for (const Candidate& c : tile_candidates(t, stand_config())) CHECK_MSG(all.record(c.key, c.tuple, err), err);
    CHECK(all.size() == area.tiles.size() * (size_t)kStrataPerTile);
}

FT_TEST(tree_candidates_lie_inside_their_owner_tile) {
    const StandArea a = pilot_area();
    // The corner tile plus a tile on each side of a cube-face edge.
    Tile edge{0, kChunkLevel, (1u << kChunkLevel) - 1, 1234u}, across;
    CHECK(tile_neighbor(edge, 1, 0, across) && across.face != edge.face);
    int checked = 0, wrong = 0;
    for (const Tile& t : {a.corner_tile, edge, across})
        for (const Candidate& c : tile_candidates(t, stand_config())) {
            ++checked;
            if (!(tile_at(c.foot, kChunkLevel) == t)) ++wrong;
        }
    CHECK_MSG(wrong == 0, wrong << " of " << checked << " candidates fall outside their owner tile");
}

FT_TEST(tree_stand_250m_digest_and_counts) {
    const StandArea a = pilot_area();
    const StandConfig cfg = stand_config();
    AcceptStats st;
    const std::vector<Candidate> accepted = accept_owned(a.tiles, cfg, &st);
    std::vector<uint64_t> core, halo;
    std::map<uint64_t, int> per_tile;
    for (const Candidate& c : accepted) {
        const Zone z = zone(a, c.foot);
        if (z == Zone::Core) core.push_back(c.key), ++per_tile[tile_key(c.tile)];
        if (z == Zone::Halo) halo.push_back(c.key);
    }
    std::vector<uint64_t> both = core;
    both.insert(both.end(), halo.begin(), halo.end());
    const uint64_t d_core = keys_digest(core), d_all = keys_digest(both);
    ft::measure("trees.stand.tiles", (double)a.tiles.size(), "tiles");
    ft::measure("trees.stand.tiles_with_core_sites", (double)per_tile.size(), "tiles");
    ft::measure("trees.stand.candidates_owned", (double)st.owned, "sites");
    ft::measure("trees.stand.passed_density", (double)st.passed_density, "sites");
    ft::measure("trees.stand.accepted_owned", (double)st.accepted, "sites");
    ft::measure("trees.stand.core", (double)core.size(), "sites");
    ft::measure("trees.stand.halo", (double)halo.size(), "sites");
    std::printf("    DIGEST trees.stand.core %s\n    DIGEST trees.stand.core_and_halo %s\n", hex(d_core).c_str(), hex(d_all).c_str());
    CHECK(per_tile.size() >= 4);  // the centre is a tile corner
    for (const Tile& t : {a.corner_tile}) CHECK(per_tile.count(tile_key(t)) == 1);
    CHECK(core.size() > 1000 && !halo.empty());
    check_spacing(accepted, cfg.exclusion_radius_m);
    // Deterministic test vectors for this build of the generator (key v1, species table v1).
    CHECK_MSG(core.size() == 1351 && halo.size() == 79, "core " << core.size() << " halo " << halo.size());
    CHECK_MSG(d_core == 0x1a02ab8e1a8da504ull && d_all == 0x62d07a97b9ad69b4ull, "core " << hex(d_core) << " all " << hex(d_all));
}

FT_TEST(tree_stand_repeatable_under_order_eviction_and_density) {
    const StandArea a = pilot_area();
    const StandConfig cfg = stand_config();
    const std::vector<Candidate> single = accept_owned(a.tiles, cfg);
    const uint64_t want = keys_digest(keys_of(single));
    // Per-tile evaluation in forward, reverse and shuffled order equals the single pass: no duplicate
    // owners and no missing edge sites.
    std::vector<Tile> order = a.tiles;
    CHECK(keys_digest(keys_of(per_tile_union(order, cfg))) == want);
    std::reverse(order.begin(), order.end());
    CHECK(keys_digest(keys_of(per_tile_union(order, cfg))) == want);
    std::mt19937_64 rng(42);
    std::shuffle(order.begin(), order.end(), rng);
    CHECK(keys_digest(keys_of(per_tile_union(order, cfg))) == want);
    // Eviction: drop every other tile's result and regenerate it alone.
    for (size_t k = 0; k < a.tiles.size(); k += 2) {
        std::vector<uint64_t> before, after;
        for (const Candidate& c : single)
            if (c.tile == a.tiles[k]) before.push_back(c.key);
        after = keys_of(accept_owned({a.tiles[k]}, cfg));
        CHECK(before == after);
    }
    // Display density (D-24) selects by key and never renumbers; the gameplay stand is unaffected.
    std::set<uint64_t> shown_quarter, shown_half;
    for (const Candidate& c : single) {
        if (shown_at_display_density(c.key, 0.25)) shown_quarter.insert(c.key);
        if (shown_at_display_density(c.key, 0.5)) shown_half.insert(c.key);
    }
    CHECK(std::includes(shown_half.begin(), shown_half.end(), shown_quarter.begin(), shown_quarter.end()));
    CHECK(shown_quarter.size() < shown_half.size() && shown_half.size() < single.size());
    CHECK(keys_digest(keys_of(accept_owned(a.tiles, cfg))) == want);
    // An ecological density change only switches sites on or off: shared keys keep every attribute.
    const SyntheticHeight h(kWorldSeed);
    std::map<uint64_t, TreeSite> lo, hi;
    for (const TreeSite& s : make_sites(accept_owned(a.tiles, stand_config(kWorldSeed, 1, 0, 0.10)), h)) lo.emplace(s.key(), s);
    for (const TreeSite& s : make_sites(accept_owned(a.tiles, stand_config(kWorldSeed, 1, 0, 0.20)), h)) hi.emplace(s.key(), s);
    int shared = 0, differ = 0;
    for (auto& [k, s] : lo) {
        auto it = hi.find(k);
        if (it == hi.end()) continue;
        ++shared;
        const TreeSite& o = it->second;
        if (!(s.cand.tuple == o.cand.tuple && s.cand.s_q == o.cand.s_q && s.cand.t_q == o.cand.t_q && s.species == o.species &&
              s.dims == o.dims && s.anchor.ecef.x == o.anchor.ecef.x && s.anchor.ecef.z == o.anchor.ecef.z))
            ++differ;
    }
    ft::measure("trees.density_0.10_vs_0.20.shared", shared, "sites");
    CHECK(shared > 500 && differ == 0);
}

FT_TEST(tree_stand_minor_bump_keeps_major_or_seed_change_distinguishes) {
    const StandArea a = pilot_area();
    const std::vector<Candidate> v1 = accept_owned(a.tiles, stand_config());
    const uint64_t d1 = keys_digest(keys_of(v1));
    CHECK(keys_digest(keys_of(accept_owned(a.tiles, stand_config(kWorldSeed, 1, 1)))) == d1);
    CHECK(keys_digest(keys_of(accept_owned(a.tiles, stand_config(kWorldSeed, 1, 99)))) == d1);
    const std::vector<Candidate> major = accept_owned(a.tiles, stand_config(kWorldSeed, 2, 0));
    const std::vector<Candidate> seed = accept_owned(a.tiles, stand_config(kWorldSeed + 1, 1, 0));
    CHECK(keys_digest(keys_of(major)) != d1 && keys_digest(keys_of(seed)) != d1);
    const std::vector<uint64_t> v1_keys = keys_of(v1);
    const std::set<uint64_t> k1(v1_keys.begin(), v1_keys.end());
    int overlap = 0;
    for (const Candidate& c : major) overlap += (int)k1.count(c.key);
    for (const Candidate& c : seed) overlap += (int)k1.count(c.key);
    CHECK_MSG(overlap == 0, overlap << " keys survive a major or seed change");
}

FT_TEST(tree_root_follows_terrain_triangle_after_brush_edit) {
    const StandArea a = pilot_area();
    const StandConfig cfg = stand_config();
    const SyntheticHeight base(kWorldSeed);
    const std::vector<Candidate> accepted = accept_owned({a.corner_tile}, cfg);
    // Raise 2 m over a 25 m radius around the corner tile's centre.
    BrushOp op;
    op.kind = BrushKind::Raise;
    op.center = tile_center_ecef(a.corner_tile);
    op.radius = 25.0;
    op.amount = 2.0;
    EditSet edits;
    apply_changes(edits, compute_brush(op, base, edits));
    const EditedHeight edited(base, edits);
    const std::vector<TreeSite> before = make_sites(accepted, base), after = make_sites(accepted, edited);
    const TileMesh mesh = build_tile_mesh(a.corner_tile, edited);
    int moved = 0;
    double worst = 0.0;
    for (size_t k = 0; k < before.size(); ++k) {
        const TreeSite &s0 = before[k], &s1 = after[k];
        CHECK(s0.key() == s1.key() && s0.cand.s_q == s1.cand.s_q && s0.cand.t_q == s1.cand.t_q);
        CHECK(s0.dims == s1.dims && s0.species == s1.species && s0.anchor.tile_key == s1.anchor.tile_key);
        for (int c = 0; c < 3; ++c) CHECK(s0.anchor.orient.col(c).x == s1.anchor.orient.col(c).x);
        if (length(s1.anchor.ecef - s0.anchor.ecef) > 1e-6) ++moved;
        // The root is on the mesh triangle TileMesh draws from the edited heights.
        const int64_t ci = s1.cand.s_q / kSubUnits, cj = s1.cand.t_q / kSubUnits;
        const double fs = (double)(s1.cand.s_q % kSubUnits) / kSubUnits, ftv = (double)(s1.cand.t_q % kSubUnits) / kSubUnits;
        auto v = [&](int64_t i, int64_t j) { return mesh.ecef[(size_t)(j * kChunkSamples + i)]; };
        const DVec3 A = v(ci, cj), B = v(ci + 1, cj), C = v(ci + 1, cj + 1), D = v(ci, cj + 1);
        const DVec3 p = fs > ftv ? A * (1 - fs) + B * (fs - ftv) + C * ftv : A * (1 - ftv) + C * fs + D * (ftv - fs);
        worst = std::max(worst, length(p - s1.anchor.ecef));
    }
    ft::measure("trees.edit.roots_moved", moved, "sites");
    ft::measure("trees.edit.max_root_to_mesh_triangle", worst, "m");
    CHECK(moved > 10 && moved < (int)before.size());
    CHECK(worst < 1e-6);
    // Acceptance reads no player edit: the accepted set is the same before and after.
    CHECK(keys_digest(keys_of(accept_owned({a.corner_tile}, cfg))) == keys_digest(keys_of(accepted)));
}

FT_TEST(tree_stand_across_cube_face_edge) {
    // Two tiles either side of a face edge, and their edge neighbours on both faces.
    const Tile left{0, kChunkLevel, (1u << kChunkLevel) - 1, 1234u};
    Tile right;
    CHECK(tile_neighbor(left, 1, 0, right) && right.face != left.face);
    // Faces are rotated against each other: a step in j from `right` can fold back onto `left`, so the
    // owners are collected by key.
    std::map<uint64_t, Tile> unique{{tile_key(left), left}, {tile_key(right), right}};
    for (const Tile& t : {left, right})
        for (auto [di, dj] : {std::pair{0, -1}, std::pair{0, 1}, std::pair{-1, 0}, std::pair{1, 0}}) {
            Tile n;
            if (tile_neighbor(t, di, dj, n)) unique.emplace(tile_key(n), n);
        }
    std::vector<Tile> owners;
    for (auto& [k, t] : unique) owners.push_back(t);
    const StandConfig cfg = stand_config();
    const std::vector<Candidate> single = accept_owned(owners, cfg);
    CHECK(keys_digest(keys_of(per_tile_union(owners, cfg))) == keys_digest(keys_of(single)));
    check_spacing(single, cfg.exclusion_radius_m);
    // Sites near the edge exist on both faces and each has exactly one owner, the tile containing it.
    const LocalFrame f = LocalFrame::at_ecef(lattice_ecef(tile_corner(left, 1, 0, kSampleLevel), 0.0));
    const DVec3 along = normalize(lattice_ecef(tile_corner(left, 1, 1, kSampleLevel), 0.0) - f.origin);
    int near_left = 0, near_right = 0, wrong = 0;
    std::set<uint64_t> keys;
    for (const Candidate& c : single) {
        CHECK(keys.insert(c.key).second);
        if (!(tile_at(c.foot, kChunkLevel) == c.tile)) ++wrong;
        const DVec3 d = c.foot - f.origin;
        const double off = length(d - along * dot(d, along));  // distance from the edge line
        if (off < 6.0) (c.tile.face == left.face ? near_left : near_right)++;
    }
    ft::measure("trees.face_edge.sites", (double)single.size(), "sites");
    ft::measure("trees.face_edge.within_6m_left", near_left, "sites");
    ft::measure("trees.face_edge.within_6m_right", near_right, "sites");
    CHECK(wrong == 0 && near_left > 0 && near_right > 0);
}

FT_TEST(tree_felled_identity_is_never_reassigned) {
    const StandArea a = pilot_area();
    const StandConfig cfg = stand_config();
    const std::vector<Candidate> stand = accept_owned({a.corner_tile}, cfg);
    CHECK(stand.size() > 100);
    // An instance edit (S6) removes one site by key.
    const Candidate felled = stand[stand.size() / 2];
    const std::set<uint64_t> instance_edits{felled.key};
    std::vector<Candidate> regenerated = accept_owned({a.corner_tile}, cfg), standing;
    for (const Candidate& c : regenerated)
        if (!instance_edits.count(c.key)) standing.push_back(c);
    CHECK(standing.size() + 1 == regenerated.size());
    // The felled site keeps its candidate and tuple; no neighbour takes its key or index or moves.
    const Candidate again = make_candidate(felled.tile, felled.tuple.site_index, cfg);
    CHECK(again.key == felled.key && again.s_q == felled.s_q && again.t_q == felled.t_q);
    for (const Candidate& c : standing) CHECK(c.key != felled.key && c.tuple.site_index != felled.tuple.site_index);
    std::vector<Candidate> expect;
    for (const Candidate& c : stand)
        if (c.key != felled.key) expect.push_back(c);
    CHECK(keys_of(standing) == keys_of(expect));
    // After a generator major change the old key matches no new site (S6: no nearest-site re-matching).
    for (const Candidate& c : accept_owned({a.corner_tile}, stand_config(kWorldSeed, 2, 0))) CHECK(c.key != felled.key);
}
