# Execution protocol — account-independent development

## Authority and safety

The owner decides product direction, visual acceptance, spending, commercial rights, irreversible data changes and milestone scope. The agent owns routine technical choices, tests, bug fixes within approved scope, documentation and implementation. Original repository instructions and the baseline AGENT_BRIEF protections remain binding. The new explicit planet requirement clarifies the long-term goal; it does not authorise a rewrite. If instructions conflict, preserve working content and obtain owner clarification. Never treat a proposed system as approved merely because it appears in a plan.

- First session: read-only repository audit and planning, with docs written only to an approved separate location. No code changes or downloads until milestone approval. Confirm actual HEAD, status, worktree and base ancestry. Do not reset, clean, overwrite, checkout another branch in the existing worktree, or discard user changes.
- On approval: create an isolated branch/worktree from the verified current V1.5 base and separate WorldForge-only world, cache, log and save directories. No Manchester/Castlefield dependency, imports, testing or publishing; existing worlds and launchers are protected. Do not rewrite the renderer, physics, compiler, existing streaming or unrelated systems because a new feature is desirable. Prefer additive integration and opt-in paths, with legacy-path regression tests using synthetic/new-world fixtures.
- Follow `scripts/guard.py` and repo resource instructions: whole-machine CPU and RAM below 89%; 4 GiB free RAM; 60% job CPU cap; one heavy job and one build worker; 3600 s maximum guarded job. Verify current wrapper usage and commands. If the machine cannot safely run a job, stop or use smaller resumable units, not a bypass. A separate Claude account does not increase workstation capacity.
- Never share passwords, tokens, API keys or private paths in public commits. Use authenticated local Git via normal permissions. Do not run arbitrary third-party scripts or enable blanket shell permissions. No force push. Commit locally; agree remote/push policy with owner first. No asset purchases, large downloads, destructive cleanup or new paid services without approval. Follow the original download approval rule (source, file, size). Batch related approval requests where sensible.

## Cold-start readiness audit

Record confirmed facts and missing prerequisites in a short report before implementation. Use read-only checks first, with exact commands/output summaries and timestamp. A missing item is BLOCKED, not a reason to silently change tools.

| Check | Evidence required |
|---|---|
| Repository | Remote URL, current branch/HEAD, status, worktree list, baseline 4baa5db ancestry, project CLAUDE.md; no changes to protected worktree |
| Windows build | x64 Visual Studio developer environment, SDK, CMake, Python, dependency lock/cache, intended build preset and guarded command (verify actual current names) |
| Runtime | Known-good executable/baseline commit if present, DX11/DX12 launch commands, synthetic test fixtures; actual GPU/driver/RAM recorded |
| World data | Separate WorldForge workspace path; no Manchester import; candidate region, small source extracts, provenance, licence and estimated disk needs |
| Art pipeline | Actual Blender version, exporter/add-on compatibility, permitted asset sources, independent non-LAG runtime geometry; owner-approved reference look pending |
| Agent tooling | Git access and normal shell permissions, local access to files, optional Blender MCP capabilities actually available; do not assume another account inherits connections |
| Tests | Locate native/Python tests, resource guard, automation scripts, known failures and previous evidence; establish baseline on isolated fixtures when approved |
| Storage | Free disk space and bounded data/cache plan; distinguish files in Git from local datasets, dependency caches, Blender sources, binaries and assets |

## Persistent development records

Create these in the approved WorldForge worktree under `research/worldforge/` (or an owner-approved private location for sensitive paths). Link them from a short project CLAUDE.md addition only with permission. Do not replace existing CLAUDE.md. Preserve baseline docs and record amendments separately.

- `CURRENT_STATE.md`: use supplied template; one screen of essential next actions plus links. Read first every session.
- `MASTER_PLAN.md`: milestone dependency graph and acceptance gates; scope exclusions; owner decisions; manual workload and resource envelope. Concise, versioned, not a sprawling duplicate of research.
- `systems/Sxx-*.md`: all 18 systems, detailed for near-term dependencies; concise deferred plans. Update when evidence invalidates assumptions. Plan format follows AGENT_BRIEF §5.
- `DECISIONS.md`: decision ID, date, owner/technical authority, alternatives, rationale, status and affected files. Record open decisions separately from accepted ones. If owner vault is available and authorised, link rather than duplicate private content.
- `MILESTONE_LEDGER.md`: scope, approved acceptance tests, changes, commit IDs, blockers, next steps, reproducible commands and evidence.
- `ASSET_PROVENANCE.md`: asset ID, source URL/version, author, licence, allowed usage/redistribution/derivatives, modifications, attribution, approval and storage location. Quarantine unknown or non-commercial content from game pipeline, including source data and generated derivatives. Never publish unlicensed assets.
- `EVIDENCE_INDEX.md`: test name, commit, environment, command, timestamp, artifact location, expected vs actual result, PASS/FAIL/PARTIAL/BLOCKED/NOT RUN. Use exact measured values, not invented numbers. Store heavy screenshots/logs locally with hashes and keep compact summaries in Git.

## Milestone loop

1. Read CURRENT_STATE, latest commits, approved scope and relevant system plan. Compare worktree status against the handoff; preserve unexpected edits and investigate before touching them.
2. Confirm objective, test cases, resource/asset prerequisites and protected boundaries. If approved scope is clear, proceed without re-asking ordinary decisions. Stop for genuine owner gates only.
3. Implement the smallest useful end-to-end slice, with tests. Prefer simple CPU baselines, shared algorithms, synthetic fixtures and bounded jobs. Add feature flags/adapters when appropriate; keep default legacy behavior intact. Use AI for implementation, not unsupervised artistic signoff.
4. Run focused tests, then affected regression tests. Measure actual elapsed time, memory and frame timings where relevant. Use fixed camera routes and reproducible screenshots for visual tasks; owner approval remains separate from numerical pass.
5. Record defects honestly, fix within scope, and re-test. Do not widen scope or mask known failures. Maintain rollback/checkpoints and preserve old saves. No destructive version migrations without owner approval and backups.
6. Commit small coherent changes locally with tests/docs. Record SHA, exact command, changes and remaining failures in ledger and CURRENT_STATE. End at the next milestone gate with demo launcher/commands, visual evidence, unresolved risks and recommendation. Ask for approval before expanding scope.

## Budget and interruption handling

Avoid repeated full-repository reads, repeated research and unnecessary rebuilds. Use targeted file reads, incremental compilation, bounded experiments, test scripts and cached evidence. Do not estimate an exact number of Claude sessions from unknown usage limits; instead list expected work packages and actual usage if available. Reserve sufficient context to update CURRENT_STATE after each coherent work unit; do not wait for a warning that may never come. On interruption, record dirty files, running jobs, checkpoint SHA and safe resume steps; never discard edits to make a clean-looking checkpoint. No claim of background work after the session ends. A second agent can independently review a clean commit using the same evidence, but never run competing heavy jobs or edit the same worktree.

## Definition of done

Code compiling is not completion. Each accepted milestone needs a runnable isolated demo or headless proof, stated scope, measured acceptance checks, reproducible commands, known limitations, regression results, provenance, and rollback instructions. Visual claims require owner approval. A GTX 1660/RTX 3050 preset on an RTX 3070 is a proxy, not verified minimum-hardware performance. Use a separate hardware validation gate later. A prototype is not a finished product; no claims of complete planet coverage before end-to-end evidence.
