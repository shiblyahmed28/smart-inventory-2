---
description: Close a phase — review, CHANGELOG, close commit, tag phase-<n> (and the milestone tag).
argument-hint: "<phase number, e.g. 8>"
---

# /phase-done $ARGUMENTS

1. Preconditions (stop with a clear message if any fails): every sub-phase of phase $ARGUMENTS is in Done in `TODO.md`
   (optional ones may be DEFERRED); `docs/reports/audit-phase-$ARGUMENTS.md` verdict is CLEAN (else ➡️ `/audit-phase $ARGUMENTS`);
   `git status` clean on `master`.
2. `make check`, `make e2e`, `make migrate-check` (+ `make ledger-verify` from phase 5) green.
3. Run the **phase-reviewer** agent for phase $ARGUMENTS; save its output to `docs/reports/review-phase-$ARGUMENTS.md`.
   FAIL → stop and list blockers. PASS WITH FIXES → fix them (`fix(<module>): review phase $ARGUMENTS — …`) and re-run step 2.
4. Regenerate `docs/openapi.yaml`. In `CHANGELOG.md`: if this phase has a milestone tag in `docs/prompts/README.md`, move
   Unreleased into `## <tag> (<date>)`; otherwise add "Phase $ARGUMENTS closed" under Unreleased. Mark the phase closed in `TODO.md`
   and tick its rows in the Plan table of `docs/prompts/README.md`. Also rewrite `STATUS.md` (phase table, due items, last
   check results, open items for the human, next command) and update "Due now" in `TODO.md`, so both go in the close commit.
5. Commit and tag:
   ```bash
   git add -A
   git commit -m "chore: close phase $ARGUMENTS" -m "Refs: Phase $ARGUMENTS"
   git tag -a phase-$ARGUMENTS -m "Phase $ARGUMENTS accepted"
   # milestone phases only: git tag -a <tag> -m "Smart Inventory <tag>"
   ```
   Never move or delete an existing tag. Push only if asked.
6. Report: ✅ phase closed (tags) · ➡️ first prompt of the next phase — start a fresh session and run `/where` ·
   📋 one demo suggestion · ⚠️ human-only items for the next phase (from `docs/prompts/README.md`).
