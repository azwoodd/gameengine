# Bounded Windows execution

Run python scripts/guard_selftest.py before enabling heavy work. The launcher takes an absolute executable after --. It creates a suspended child, applies a named session mutex, 6 GiB aggregate job commit, 60% CPU cap and kill-on-close. It checks the 4 GiB free physical reserve before launch and while polling. Children inherit the job. It stops the group on timeout, pressure or parent completion. Start at two compiler workers, keep nested /MP off. Four needs a measured headroom decision. An OOM ends the attempt. Lower the workload before a deliberate retest. Self-test 48 MiB allocation refusal and descendant cleanup on timeout. The cap applies to committed memory, distinct from working set.

## Research basis

The following design notes come from physical page 73 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Written instructions are not an enforceable resource cap. Windows Job Objects provide process-tree accounting,
committed-memory limits and CPU rate controls [132–134]. They do not guarantee a physical working-set cap;
monitor available physical memory separately. Keep the launcher and limits scoped to this repository, never to
unrelated user processes.

 Control                           Initial setting / enforcement

 Parallelism                       Lead plus max 2 coding subagents (sequential is acceptable); one heavy
                                   build/geo/texture/GPU task globally; compile jobs 2, optionally 4 only after measured
                                   headroom. Prevent nested /MP or separate builds bypassing limits.

 Memory                            Reserve ≥4 GiB available system RAM before heavy work; proposed 6 GiB aggregate
                                   committed-memory ceiling per heavy job, lower when Blender/game open. Refuse new work
                                   when below reserve; log pressure and safely cancel if needed.

 CPU                               Start 60% job CPU hard cap, where supported; verify against actual process tree. Do not
                                   promise total PC usage stays below cap because other apps run independently.

 Process lifecycle                 Spawn suspended, assign to job before resume; no breakaway; kill-on-close, controlled
                                   cancellation and timeouts. If assignment or cap fails, stop rather than launch unbounded.
                                   Verify child processes, cleanup and failure handling in small self-test.

 Permissions                       Use repository-scoped approvals; no bypass-permissions mode, no destructive commands or
                                   access outside approved workspace. Hooks must be small, reviewed, scoped and
                                   non-recursive [135]. No remote uploads or credential handling without approval.

Agent ownership and integration
Lead owns schemas, decisions, integration and merge. Runtime agent: renderer/world/physics/gameplay. Tools
agent: compiler, Blender and geo. QA role may inspect and run bounded tests; release role packages after passing
gates. Use isolated worktrees only when useful; no two agents editing shared interfaces simultaneously. Agents
propose changes to lead, which runs integration once.
If subagents are unavailable or memory pressure is high, execute the same gates sequentially. Keep build logs, exact commands, exit
codes and checkpoints. Stop on repeated OOM or failed prerequisites; no endless retry loops.

## v0.2 assurance

One Windows session per project; every heavy acquisition, build, Blender job, texture batch, GIS process or benchmark must use guard.py. Up to 32 active descendant processes within one job. Configure/build/test entry point runs guard_selftest.py and guard_audit.py. CPU settings are read back from the kernel. The audit measures aggregate job CPU time divided by elapsed time and available logical processors under a tighter 1% test cap. The guard terminates remaining descendants, checks ActiveProcesses reaches zero, then releases the mutex. --cancel-file PATH interrupts an active worker when PATH appears. Repeat on the intended host after environment changes.

## v1 cleanup hardening (final-audit follow-up)

`guard.cleanup()` attempts each release step independently: terminate the job, wait for zero active processes, terminate an unassigned child, close the job, thread and process handles, then `ReleaseMutex` (only when the wait acquired it) and close the mutex. A failure in any step is recorded and the remaining steps still run. The job handle is closed before the mutex is released, so kill-on-close still ends the tree if explicit termination failed, and no second heavy job can start before that. If the guarded operation already failed, its original error is kept and the cleanup failures are attached as notes and logged in the `blocked` event; if only cleanup failed, the guard returns 125. `tests/test_guard_cleanup.py` exercises these paths with fake kernel calls on any host. The live Windows self-tests (`guard_selftest.py`, `guard_audit.py`) must still be rerun on the development PC; they were not run in the Linux cloud container.
