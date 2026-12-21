# CLAUDE.md

@AGENTS.md

## Claude Code notes
- All project rules are in AGENTS.md (imported above). Don't duplicate them here.
- Model: use **Opus** for every build prompt, audit and phase close (`/model opus`).
- Before starting a task, read `TODO.md` and the prompt or doc for the task.
- Build commands (in `.claude/commands/`):
  - `/where` — where the build stands and the exact next command (read-only)
  - `/start-task <id>` — run one build prompt end to end (e.g. `/start-task 5.2`)
  - `/audit-phase <n>` — check every prompt of phase n against the code, fix gaps with tests
  - `/phase-done <n>` — close the phase: review, CHANGELOG, commit, tag `phase-<n>`
- After-demo commands: `/change-request <text>`, `/fix-bug <text>`, `/update-docs`.
- Subagents (`.claude/agents/`): `phase-reviewer` (read-only phase review), `subphase-auditor` (read-only prompt audit).
- **Browser and manual testing (standing instruction from the owner):** for every task, sub-phase and phase, also drive the
  running stack in a real browser (sign in with the demo users in `docs/MANUALS.md`, walk the new screens and the acceptance
  criteria in English and Bangla, the four themes and at 360 px, check loading/empty/error states) and fix what you find.
  Rebuild the changed images first. Report what was checked; never claim a browser test that was not run.
- Use plan mode for any task that touches more than one module.
- When the context gets long: finish the current step, update `TODO.md` "In progress" with an exact resume point,
  and tell the human to start a fresh session with `/where`.
