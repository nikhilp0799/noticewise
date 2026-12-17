# Working rules for noticewise

README.md is the build plan: follow each step's description and acceptance criteria. The
plan for each step is in `docs/plans/`.

## Version control

- Never run any git command (add, commit, push, pull, branch, checkout, stash, reset,
  restore, rebase, merge, tag, init). The owner does all git. Inspect files directly, not
  through git.

## Definition of done

- `make check` (ruff lint and format check, `mypy --strict` on `src`, pytest with the 80 %
  coverage gate) is green, plus any checks the task itself needs.
- Never loosen a gate (ruff rules, mypy strictness, the coverage threshold); fix the code.
- Report results honestly, with real measured numbers, including bad ones. Say what was
  skipped.
- **Keep [docs/followups.md](docs/followups.md) current.** Any change that defers work
  adds an item there in the same change: where it came from, why it waits, and what
  unblocks it. Work that finishes an item moves it to *Done* with the date and where the
  result lives. Check the list when a blocker clears (for example, when the Step 3 test
  campaign finishes).

## Hand-off at the end of every task

1. The files created or changed, one line each.
2. The output of the final check run.
3. A commit message for the owner to use with `git commit -F <file>`:
   - an imperative subject under 72 characters, a blank line, then a body explaining what
     changed and why;
   - plain ASCII, with no backticks, dollar signs or double quotes;
   - no Co-Authored-By line and no AI attribution of any kind.

## Model runs

- Long model runs and large downloads wait for the owner's explicit go. While a photo
  shoot or test campaign is under way, only code, tests, fakes and small smoke checks
  run.
- Files listed as DVC stage dependencies in `dvc.yaml` are not edited while a campaign
  depends on them; an edit would rebuild the stage.
