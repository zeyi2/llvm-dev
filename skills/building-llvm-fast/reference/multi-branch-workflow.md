# Multi-Branch Worktree Workflow (`wt`)

`/home/mitchell/Projects/llvm-dev/bin/wt` manages isolated Git worktrees paired with dedicated Ninja build directories and a shared `sccache`.

## Directory Mapping

| Resource | Path |
| :--- | :--- |
| Main Git Checkout (stays on `main`) | `/home/mitchell/Projects/llvm-project` |
| Main Build Directory | `/home/mitchell/Projects/llvm-dev/builds/main` |
| Branch `<name>` Worktree | `/home/mitchell/Projects/llvm-dev/worktrees/<name>` |
| Branch `<name>` Build Directory | `/home/mitchell/Projects/llvm-dev/builds/<name>` |
| Shared `sccache` (50 GiB max) | `/home/mitchell/Projects/llvm-dev/cache/sccache` |

## Why Worktrees Instead of `git switch` / `git checkout`

1. Switching branches in a single checkout updates header `mtime`s (`include/llvm/IR/*`, `clang/include/clang/AST/*`), causing Ninja to mark 1,000–2,500 `.cpp` files and TableGen outputs dirty.
2. Keeping one build directory per active branch (`~1.5–2.5 GiB` per `Release+Asserts` subset build) means switching between active PRs requires zero recompiles and zero relinks.
3. Creating a new worktree via `wt new <branch> <base>` automatically registers both `/home/mitchell/Projects/llvm-dev/worktrees/<branch>` and `/home/mitchell/Projects/llvm-dev/builds/<branch>` in `SCCACHE_BASEDIRS` and restarts the `sccache` server, yielding 98–100% cache hits on unmodified files.

## Base-Commit Alignment Strategy (`refs/llvm-dev/warm-base`)

To maximize `sccache` hits across many simultaneous PR branches:

1. `wt-sync` (nightly at 02:00) and `llvm-build tools` (on a clean `builds/main`) record the last successfully built commit in `refs/llvm-dev/warm-base`. Inspect it with `/home/mitchell/Projects/llvm-dev/bin/wt warm-base`.
2. **Always create new worktrees by omitting `[commit-ish]`**: `/home/mitchell/Projects/llvm-dev/bin/wt new <branch>` automatically starts from `refs/llvm-dev/warm-base` and refuses unwarmed refs such as `upstream/main` (unless `--allow-cold-base` is explicitly passed by a human).
3. When aligning an existing worktree branch onto that shared warm commit, run:
   ```bash
   /home/mitchell/Projects/llvm-dev/bin/wt rebase-onto <branch> refs/llvm-dev/warm-base [old-base]
   ```
4. Because `cmake/fast-dev.cmake` sets `LLVM_APPEND_VC_REV=OFF`, committing or rebasing does not regenerate `VCSRevision.h` or force binary relinks.

## Passing Build Variants to `wt new` or `wt configure`

Both `llvm-build` and `wt new` accept build variant flags:

- `--debug`: Configures `CMAKE_BUILD_TYPE=Debug` with `LLVM_OPTIMIZED_TABLEGEN=ON` and `LLVM_USE_SPLIT_DWARF=ON`.
- `--dylib`: Enables `LLVM_LINK_LLVM_DYLIB=ON` and `CLANG_LINK_CLANG_DYLIB=ON`.
- `--line-tables`: Adds `-gline-tables-only` to `Release+Asserts` for symbolicated crash backtraces without full DWARF overhead.
- `--no-configure` (`wt new` only): Creates the git worktree without running CMake configure immediately.

Example:
```bash
/home/mitchell/Projects/llvm-dev/bin/wt new pr-tidy-fix --line-tables
/home/mitchell/Projects/llvm-dev/bin/wt build pr-tidy-fix clang-tidy
/home/mitchell/Projects/llvm-dev/bin/wt test pr-tidy-fix clang-tidy
```

## Nightly Automated Sync (`wt sync` + `systemd --user`)

`/home/mitchell/Projects/llvm-dev/bin/wt-sync` (invoked via `wt sync`) runs automatically every day at **02:00** via `~/.config/systemd/user/llvm-wt-sync.timer`:

1. **Main update + hot cache**: `git fetch upstream main` -> `git merge --ff-only upstream/main` in `/home/mitchell/Projects/llvm-project` -> builds `llvm-build tools` to populate `sccache`.
2. **Per-worktree sync (default `merge`)**:
   - Skips worktrees already containing `main`, configured as `skip`, detached HEAD, or with an active git merge/rebase/cherry-pick.
   - If a worktree has staged, unstaged, or untracked files, stashes them (`git stash push --include-untracked`) into a private ref `refs/wt-sync-stash/<name>` (keeping `git stash list` clean), runs `git merge --no-edit main`, optionally runs an incremental `wt build <name>` on the clean merged tree, and restores with `git stash apply --index` so staged/unstaged/untracked states match pre-sync.
   - If restoring WIP conflicts with `main`, rolls back losslessly to the pre-sync commit and restores WIP identically (saving the merged commit at `refs/wt-sync-merged/<name>/<timestamp>`).
3. **Conflict resolution (`agy` only on conflicts)**:
   - Never launches `agy` on clean merges or up-to-date worktrees.
   - When `git merge` hits conflicts, launches `agy -p ... --model gemini-4-neon-high --dangerously-skip-permissions`, verifies the merge completed cleanly with no conflict markers and compiles (if a Ninja build dir exists), and rolls back to `refs/wt-sync-backup/<name>/<timestamp>` on failure/timeout.
4. **Configuration & Operations**:
   - Edit `/home/mitchell/Projects/llvm-dev/wt-sync.conf` only for exceptions (`WT_MODE["<name>"]="skip|merge|rebase"`, `WT_TARGETS["<name>"]="..."`).
   - Check latest morning report: `/home/mitchell/Projects/llvm-dev/logs/latest.md`
   - Inspect timer & logs:
     ```bash
     systemctl --user list-timers llvm-wt-sync.timer
     journalctl --user -u llvm-wt-sync.service -n 100 --no-pager
     ```
   - Roll back a worktree to its pre-sync commit:
     ```bash
     git -C /home/mitchell/Projects/llvm-dev/worktrees/<name> reset --hard refs/wt-sync-backup/<name>/<timestamp>
     ```
