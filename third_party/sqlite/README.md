# SQLite (vendored for WorldForge)

- Version: 3.55.0, source ID `2026-12-07 14:18:39 c63252be05c68d554991a6c822b67595ea358916c16f2c27d1c611000e56a985`
- Source: official amalgamation `https://www.sqlite.org/2026/sqlite-amalgamation-3550000.zip` (listed on `https://www.sqlite.org/download.html`)
- Download: 3,076,745 bytes; SHA3-256 `d1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214` (matches the value published on the download page); SHA-256 `c3408626159420e3096ff78825648787eb92e3e1250ecbae1ea096cfeb1fd782`
- Files kept: `sqlite3.c` (9,796,105 bytes, SHA-256 `d16663a4682aed21b2e595c68d94758b94c1efba655636093cf18f12b4c1df5a`) and `sqlite3.h` (699,967 bytes, SHA-256 `40f64c4288bb9ec835d5f8926bfcbb610e715af625d4041a4d82beaaa3945ed6`), unmodified. `shell.c` and `sqlite3ext.h` are not used.
- Licence: public domain ("The author disclaims copyright to this source code" in every file section). Suitable for commercial use and redistribution; no attribution required.
- Approval: owner decision D-03, 2026-12-11. Provenance row LIB-SQLITE in `research/worldforge/ASSET_PROVENANCE.md`.
- Used by: `engine/forge` (`forge_sqlite3` target, compiled as C with its own flags).

To update: download a newer amalgamation from sqlite.org, verify its SHA3-256 against the download page, replace both files, update this README and the provenance row, and run `forge_tests`.
