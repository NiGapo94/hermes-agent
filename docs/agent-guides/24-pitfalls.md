# Integration safety and current upstream merge policy

The authorization/worktree guard below applies to the upstream recipe that follows.
Its stale-branch warning is a reason to inspect the integration diff, not a claim
that normal three-way squash inherently replaces unrelated main changes. The
upstream reset recipe is usable only within the explicitly authorized disposable
worktree described here; it does not authorize resetting shared or live work.

### Squash merges: verify the base and integration diff safely
Before squash-merging a PR, inspect the current base, branch changes and
prospective integration diff against current `main`. A stale branch does not
inherently overwrite unrelated main changes in a normal three-way squash;
incorrect conflict resolution or whole-file replacement can still revert fixes.
Preserve unrelated dirty and untracked work. Prefer a new isolated worktree
based on current main and apply the intended commits there, resolving and
reviewing conflicts explicitly. `git reset --hard origin/main` is permitted
only in an explicitly authorized, disposable worktree after checking its exact
path, status and target and securing any changes that must survive. Never use
it as blanket preparation in a shared, live, or dirty runtime checkout; a
backup alone is not authorization to discard work. Verify the resulting merge
commit's diff (for example `git diff HEAD~1..HEAD` when HEAD is that commit)
and rerun affected gates — unexpected deletions or reverted fixes are red flags.

## Commits, Merges, PRs

- **Squash merges from stale branches silently revert recent fixes.** Before squash-merging,
  bring the branch to `main` (`git fetch origin main && git reset --hard origin/main`, re-apply
  the PR's commits). Verify with `git diff HEAD~1..HEAD` after merging — unexpected deletions
  are a red flag.
- Salvage by cherry-pick so contributor authorship survives (see rubric).
- Tests per fix: 1–2 INVARIANT tests (behaviour contract, proven red on base), never
  change-detectors; ≤ 2 tests is the salvage bar too. Reject/rewrite in salvaged diffs:
  appendages to facades, new god helpers, compat aliases, wrappers.
