# P-006 — Suspected MSVC optimiser defect (bounded, read-only investigation)

Approved by the owner on 2026-12-11 as a bounded, read-only investigation. No engine code, compiler or global option was changed. All compiles and runs used `scripts/guard.py` (1 GiB build and 256 MiB run caps), one at a time.

- **Compiler:** MSVC `cl.exe` 14.51.36231 (19.51) from BuildTools 18, Host x64 / target x64.
- **Evidence:**
  - in the repo: `research/worldforge/evidence/p006/` (sources and the `/O2` assembly);
  - logs and binaries: `D:\WorldForge\logs\p006\`.

## Confirmed findings

1. **Wrong code at `/O2` for a correct program.** `evidence/p006/min.cpp` (with `sink.cpp` in a separate translation unit) has three nested loops:
   ```cpp
   for (int level = 0; level <= 6; ++level)
       for (int f = 0; f < 6; ++f)
           for (uint32_t i = 0; i < (1u << level); ++i)
               for (uint32_t j = 0; j < (1u << level); ++j) { sink(f, level, i, j); ++n; }
   ```

   | Flags | Iterations (expected 32,766) |
   |---|---|
   | `/O2` | 30,035; every level exactly 11/12 of expected |
   | `/O1` | 32,766 |
   | `/Od` | 32,766 |
   | `/O2 /GL` (whole-program) | 30,035 |
   | `/O2` with the bound hoisted into a `const uint32_t span` | 32,766 |

2. **Source-level causes ruled out.**
   - The shift amount is 0–6 on an unsigned 32-bit value: no invalid shift.
   - The counters are 64-bit and stay below 33,000: no overflow.
   - There are no signed/unsigned comparison traps, and no uninitialised variables in the source.
   - `tile_key` packs unsigned 64-bit values within range.
   - The program has no undefined behaviour that would license this result.
3. **Mechanism, from the `/O2` assembly** (`evidence/p006/min-O2.asm`, function `main`):
   - The bound `1u << level` is computed once per level into `esi`, then rotated into the `i`-loop bound through `r13d` (`mov r12d, r13d` / `mov r13d, esi`).
   - The first `f` iteration of every level therefore uses the previous level's bound. At level 0 that is a value read from an **uninitialised stack slot** (`mov r13d, DWORD PTR $T1[rsp]`).
   - At level L ≥ 1, face 0 runs 2^(L−1) × 2^L iterations instead of 4^L. That gives 5.5 × 4^L in total, which is exactly the observed 11/12.
   - At level 0 the result depends on stack contents. That explains the original M1a symptom: an apparently endless loop that used memory until the guard stopped it. In the minimal program the stack slot happened to hold 0.
4. **Existing code scan:** no `for` condition anywhere in `engine/`, `tools/` or `tests/` (C/C++) contains a shift expression, so the exact pattern does not occur. The forge test was already rewritten with a hoisted bound in M1a.

## Uncertain findings

- **Which code shapes trigger it.** The same loops with the bound written through a macro and also used after the loop (`minb.cpp` variants: `1u<<x`, `1ull<<x`, `x+1`, `3x+1`) compiled correctly. So the defect depends on the surrounding code, probably on whether the bound value is otherwise live after the loop. It is not shown to be specific to shifts.
- **Whether other invariant-bound nested loops in existing engine code are affected.** That pattern class (an outer-dependent bound recomputed in an inner loop condition) is too broad to rule out with a text search. No engine test currently fails in a way that points to it.
- Whether newer or older MSVC versions are affected. No other compiler was installed or tried, as instructed.

## Proposed mitigations (not applied; owner decision)

1. Coding rule for new WorldForge code (already followed): compute loop bounds that depend on an outer loop variable into a named `const` before the loop.
2. Report the minimal reproduction to Microsoft Developer Community. This needs the owner's account; the agent will not post it.
3. Keep the forge tests' 1.5 GiB job cap (T-17), so a miscompile of this kind fails fast instead of exhausting machine memory.
4. Re-run `min.cpp` after any future compiler update. It is self-checking: exit code 1 means the defect is still present.
5. Not proposed: changing optimisation flags globally, or editing existing engine loops without a failing test.
