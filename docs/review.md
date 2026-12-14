# Local clang-tidy checks

`llvm-review refresh` selects up to five PRs. `llvm-review show` reads the last
successful selection offline. Neither command builds code, launches Amp, writes
to GitHub, or creates or cleans up LLVM worktrees. The queue is a shortlist,
not a review: an unchanged PR can appear again until a matching report exists.

`llvm-review run` refreshes the queue, cleans up previous days' review worktrees,
then builds and tests the selection serially. `llvm-review test 225804` runs one
PR already in the saved selection without cleanup. Neither sends results to
GitHub, opens CTIT issues or invokes Amp.

`llvm-review daily` is the timer entry point. It adds CTIT and private local
Amp CLI reviews. Only this command creates CTIT issues and proposes reports.
It needs `markdown-it-py` and write access to `clang-tidy-infra/agentic-review`.
The driver never posts comments or pending reviews on LLVM PRs.

Requires Python 3.11+, Git, authenticated `gh`, and a recorded `wt warm-base`.
Builds additionally require the local LLVM toolchain and bubblewrap with
unprivileged user namespaces and `--tmp-overlay` support. Run the following
from the llvm-dev root to install the independent user timer:

```bash
systemctl --user link "$PWD/bin/systemd/llvm-review.service" "$PWD/bin/systemd/llvm-review.timer"
systemctl --user daemon-reload
systemctl --user enable --now llvm-review.timer
systemctl --user list-timers llvm-review.timer
```

The timer runs at 04:00 Asia/Shanghai, without catch-up after downtime. Check
`journalctl --user -u llvm-review.service` for failures. A failed refresh keeps
the previous `reviews/queue.json`. Check its UTC timestamp before using it.
Disable scheduling with `systemctl --user disable --now llvm-review.timer`.
Run the offline tests with `python3 -m unittest discover -s bin/review -t bin`.

## CTIT and Astra

* Look for an exact PR and check in open and closed CTIT issues. Only a
  GitHub Actions results comment tagged with the current head SHA counts.
  Never reopen, duplicate or comment on an existing issue. After the builds,
  allow pending results a shared 20-minute grace period. Record missing or
  stale evidence as such in `pr-N/ctit.json` and the review.
* A new request requires passing local tests, a unique matching lit invocation
  and check implementation, and a clean patch against CTIT's LLVM pin with
  tests and docs excluded as in `apply_patch.sh`. Fetch missing objects only
  into `reviews/repo.git`. As zeyi2, open a CTIT issue and add `test-cpp`.
  `reviews/ctit/YYYY-MM-DD/` reserves at most five requests per Shanghai day,
  including ambiguous failures. Check the issue before manual recovery.
* The driver starts private GPT-6.3 Astra sessions in the patched worktree.
  Each gets the build and evidence paths, PR description, CTIT evidence and
  prior review, if present. `--dangerously-allow-all` skips tool confirmations.
  Reviewers inherit the service environment and can access local credentials.
  The no-posting rule is a workflow instruction, not an access control.
  Four parallel reviewers use the Test, AST, Docs and Style templates in the
  [local skill](../skills/reviewing-clang-tidy/SKILL.md). A fifth call consolidates
  their findings. Edit the skill and its local references directly. The numbers
  after each `review` fence name select guideline sections for that role.
* Validated reports go to `reviews/reports/N.md`. Each refresh skips exact LLVM
  PR number and head SHA pairs from successful local `results.json` records,
  open report PRs and published `main` reports. A new head can rank again.
  Failed builds, unfinished CTIT runs and incomplete reviews do not count.
* After rechecking the LLVM heads, the driver proposes this run's valid reports
  in one PR from `zeyi2/reviews-<timestamp>` to `main`. It never updates an
  existing branch or merges. Check `reviews/logs/<timestamp>/report-pr.txt`
  for the URL, `pr-N/<role>.md` for responses and `<role>.log` for stderr.
  If submission fails, check GitHub for the branch and PR before manually
  submitting saved reports. Local successes aren't automatically resubmitted.
  To revert to test-only scheduling, change
  `daily` to `run` in the service and run `systemctl --user daemon-reload`.

## Builds and cleanup stay under `reviews/`

* Each `worktrees/pr-N` is a detached `wt` checkout paired with `builds/pr-N`.
  A separate bare `repo.git` reads the main mirror's objects but owns its own
  refs and worktree registry. The 02:00 development sync does not manage these
  trees. A changed warm base or PR head requires another refresh.
* `logs/<Shanghai timestamp>/results.json` records each result, head, base and
  patch policy. `pr-N/full.diff` and `pr-N/build.log` in that run directory
  hold the original patch and combined configure, build, cache and lit output.
  A failure does not skip later PRs; the command exits nonzero after the batch.
* During the driver's build and lit run, only the PR build directory
  is mounted writable from the host. Bubblewrap isolates network and processes,
  mounts source read-only, and discards writes to a private overlay over the
  warm sccache. This isolation does not cover subsequent reviewer commands.
  `llvm-build test-deps clang-tidy` builds the
  required tools before the full clang-tidy lit suite runs.
* The timer limits the batch to 16 GiB RAM, ten CPUs and five hours. Each
  sandbox has a 30-minute timeout. Allow roughly 5 GiB per PR on disk. A build
  won't start with less than 12 GiB free. Direct CLI runs don't have the
  systemd resource limits.
* `llvm-review cleanup --dry-run` previews **all** registered checkouts,
  including today's. `llvm-review cleanup` removes them and their disposable
  build directories, keeping the logs. Never store personal files in builds.
  Changed, redirected or unregistered source trees are not force-removed.
  Inspect any kept tree before retrying. Repeated tests refuse to reuse an
  existing directory. Cleanup and testing share one exclusive lock.

## Reading the shortlist

`selected` holds PR numbers in priority order. `candidates` includes the score
breakdown, head SHA and preflight status. `skipped` explains exclusions from
the search results. GitHub search uses the clang-tidy label or title terms;
PRs with neither may be missed. The update date only narrows the search.

* Exclude drafts, zeyi2's PRs, unrelated changes, approved PRs, and heads
  already covered by `clang-tidy-infra/agentic-review`. Skip incomplete history
  rather than guessing (100 items per connection, 50 comments per thread).
* Require author activity within 90 days: opening, ready for review, non-merge
  commits authored after opening, replies or review requests to a code owner.
  Ignore initial automatic requests. Hold PRs where the author appears to owe
  the next response. This is a timeline heuristic, not a reading of intent.
* Pending starts at readiness or the first author action following the last
  response by zeyi2 or vbvictor. More pings do not restart the clock. Pending
  and age earn up to 40 and 20 points respectively, linearly over 90 days.
  No human feedback and a ping/re-request each add 15 once. Title and file
  signals for risk add 0, 5 or 10. Ties prefer longer waits, then lower PR IDs.
* Preflight stops after five eligible patches. Each check uses a temporary bare
  repository with a private index at the same warm SHA. `exclude release notes`
  means a full check failed but skipping only `clang-tools-extra/docs/ReleaseNotes.md`
  and `.rst` succeeded. The original diff remains authoritative for docs review.
  Other conflicts, changed heads and incomplete diffs do not consume a slot.
