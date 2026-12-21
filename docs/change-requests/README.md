# Change requests for Smart Inventory (upstream)

BR is built on Smart Inventory (SI). These six changes are **generic product features** that BR needs, so they belong in SI, not in this repo (see `docs/DECISIONS.md` D-BR-001 and D-BR-005).

**When:** run them in the SI repo while you build SI phases 0–9, each right after the SI phase noted in the "When" row. That's cheaper than retrofitting later. If SI already has a feature, the CR only adds tests.

| CR | Title | Needed by BR prompt |
|---|---|---|
| SI-CR-01 | Stock pool and grade dimensions | 3.1, all stock flows |
| SI-CR-02 | Six stock states | 4.8 current stock |
| SI-CR-03 | Unit display formats (feet-inches) | 3.1, 3.4, 6.2 |
| SI-CR-04 | Role scope by subtree with auto-include | 1.3 |
| SI-CR-05 | Approval engine resolvers, thresholds, overrides | 3.4, 4.1, 4.2, 5.x |
| SI-CR-06 | Number series patterns and Bangla digits | 4.2, 6.1 |

Steps for each one:
1. Copy the file into the SI repo as `docs/change-requests/CR-1NN.md`.
2. Run it with an agent.
3. Merge it into SI `master` and tag SI.
4. BR gets it through `git merge upstream/master`. If BR is not yet forked, start the fork from the tag that includes all six.

Later core needs found while building BR are written as `docs/change-requests/UPSTREAM-NNN.md` in the BR repo, then handled the same way.
