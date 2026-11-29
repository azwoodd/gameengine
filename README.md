# Bobbin Mill

A standalone Windows open-world engine starter for building Manchester at street scale. The first authoring target is a warehouse, canal and street crossing the Castlefield tile boundary. This release supplies a headless contract probe and offline tools. The playable city is a later milestone.

## First inspection

1. Read AUDIT_CORRECTION_REPORT.md, docs/AUDIT_GUIDE.md and docs/IMPLEMENTATION_GATES.md.
2. Inspect schemas/, fixtures/golden/, tools/assetc/ and scripts/guard.py.
3. From this directory, use Python 3.12 x64: `python -B -m unittest discover -s tests -v`.
4. Run `python -B tools/assetc/assetc.py inspect fixtures/golden/source.json` and `python geo_worker/grid.py 1 0`.
5. Follow CLAUDE.md only after independent review. See docs/RESOURCE_SAFETY.md before any heavy operation.

Open_World_Engine_Final_Research_v1.0.pdf is under docs/research/. The final baseline occupies physical pages 64–75. The stable repository slug is gameengine. Bobbin Mill is its display name.

The v0.2 corrections are listed in STARTER_CHANGELOG_v0.2.md. The original v0.1 audit evidence is retained separately from docs/evidence/v0.2/.
