# WorldForge — new Claude Code account handover

Date: 2026-12-11. This is a supplemental planning and operational pack; no BobbinMill code or worlds have been changed by preparing it.

## Owner setup

1. Use Claude Code locally on the Windows development machine, rather than only uploading these documents to a web chat. Confirm GitHub authentication, repository access and the intended subscription/billing identity. Do not share passwords, tokens, `.env` files or browser cookies. Use the normal permission prompts; do not grant blanket shell or filesystem permissions.
2. Keep the existing checkout and every Manchester/Castlefield world untouched. The known checkout is `C:\Users\Work\.codex\worktrees\bobbinmill-v15\gameengine`, branch `bobbinmill/v1.5`. The five planning documents were committed at `4baa5dba9c1c593e33637e3be0fd034c474dcbc2` in `azwoodd/gameengine`. Confirm live state with Git; do not reset to this commit if there is newer work.
3. The handover pack is already extracted in `research/worldforge/` of the repository and is committed with it; no ZIP extraction is needed. Give the agent the full path of the repository worktree. The `baseline/` folder is a copy of the supplied research pack and historical vision, not an instruction to replace the repository versions. The `handover/` folder contains the new supplemental instructions. The original files are preserved with identical content; the `baseline/` copies use LF line endings where the Git originals use CRLF.
4. Paste `LAUNCH_PROMPT.md` into Claude Code with the two paths supplied above. The first session is planning and documentation only, writing only inside `research/worldforge/` of the approved worktree; no engine edits, heavy jobs or downloads before preflight. Implementation happens later, in a separate branch and worktree. The agent should confirm prerequisites, ask only genuinely unresolved design decisions, and propose the first isolated milestone.
5. After you approve the first milestone, the agent creates a separate branch/worktree from the verified V1.5 tip, and separate WorldForge-only world/cache/save directories. Approve specific edits and download batches. Never run two heavy agents on this 16 GB machine at once.
6. After milestone approval the agent should execute the agreed scope without waiting for individual routine decisions; it must stop at the next approval gate. A new session begins with `CURRENT_STATE.md`, not an old transcript. The agent should integrate a short reference into the new branch's existing project `CLAUDE.md` only after approval; do not replace root instructions or expose local secrets in the public repo.

## Pack contents

- `LAUNCH_PROMPT.md`: initial cold-start instructions, designed to be copied verbatim.
- `handover/PLANET_REQUIREMENTS.md`: explicit owner requirement for an Earth-sized globe, locally level gameplay, future circumnavigation, and staged verification.
- `handover/EXECUTION_PROTOCOL.md`: authority, scope, readiness audit, persistent handoffs, test gates, asset and licence control.
- `handover/DECISIONS_AND_MILESTONES.md`: confirmed direction vs unapproved proposals, milestone priorities, acceptance checks, dependencies and open risks.
- `handover/CURRENT_STATE_TEMPLATE.md`: template the agent instantiates as a living state file.
- `baseline/`: untouched copies of Claude's five supplied planning documents and the earlier original vision for context. Prefer the actual repository versions when they are newer and do not conflict with owner decisions.

## What readiness does and does not mean

The pack supplies an account-independent handoff and roadmap. It does not contain the full engine checkout, binary dependencies, game assets, geographic datasets or a playable new game. Those must be available or prepared locally under the resource and licence rules. A new Claude subscription is not an unlimited autonomous development team. The owner still approves scope, spending, design and visual quality. Check the provider's current plan and terms before purchasing; official higher usage plans/credits are alternatives where appropriate.
