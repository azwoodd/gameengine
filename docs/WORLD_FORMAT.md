# Wire format and integrity

The executable probe accepts exactly OWPK 1.0 wrapping GEO1. After the 64-byte header, GEO1 consists of four ASCII bytes, little-endian u32 vertex count, u32 index count, packed XYZ float32 triples and u32 triangle indices. Trailing bytes fail. Content-addressed filenames hash the whole envelope. Its embedded digest covers only the payload. source.schema.json governs the implemented, deliberately narrow mesh fixture. Other authoring records have separate typed schemas; future formats are proposals until G1.

## Research basis

The following design notes come from physical page 41 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Do not design a complex archive before the first asset loads. A minimal explicit little-endian envelope is a useful
first experiment. GLB itself already uses a versioned binary container with aligned chunks [74]. Our runtime
envelope is independent of glTF and Rockstar formats. Start with small individual payloads and add indexed
multi-payload packs only after profiling filesystem overhead.

Candidate 64-byte payload envelope
 Offset              Type                         Meaning

 0                   4 bytes                      Magic OWPK (placeholder).

 4                   u16 + u16                    Major and minor versions; 1 and 0 for fixture.

 8                   u32                          Header size = 64.

 12                  u32                          Flags; zero for fixture.

 16                  u64                          Payload offset; 64 in fixture.

 24                  u64                          Payload byte length.

 32                  32 bytes                     SHA-256 of exact payload bytes.

The local Python test used struct format <4sHHIIQQ32s and a 14-byte fixture payload. The envelope is
intentionally not a production archive. For a future indexed pack, define each record type, compression, expanded
length, alignment, offset, digest and dependencies explicitly. Keep compressed and uncompressed size limits
separately; avoid compressing already-compressed DDS unless benchmarks justify it.

Reader safety and compatibility
Check magic, supported version, header and file sizes before reading; check length against file_size - offset instead
of adding untrusted integers. Validate counts against a configurable maximum, dependency depth, mesh index
range, texture layout, finite transforms and quaternion norms. Reject duplicate IDs, unsupported required flags,
missing dependencies and malformed or oversized data. Never map untrusted filenames outside the project
directory. Reject unsafe paths and junction/reparse-point escapes.
A digest detects corrupt or changed payloads; it does not authenticate a malicious distribution. No native C++
struct dumps, implicit padding or ABI dependence. Use explicit read/write helpers and golden byte sequences
shared by C++ and Python. Fuzz parsers separately from the GPU; log a structured error and do not activate a
malformed revision. Consider FlatBuffers only if its benefits justify a new dependency; choose one metadata
representation at Gate 1.

Version policy
Schema version, compiler version, engine ABI and game-save version are separate. Incompatible semantic changes require a
major version or an explicit migration. Never silently reinterpret old fields. Test read support for known previous minor versions
before promising compatibility. A new compiler build must not invalidate every unchanged asset unless its relevant output rules
actually changed.
