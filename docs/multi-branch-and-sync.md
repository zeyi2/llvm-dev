# Multi-Branch Worktrees & Nightly Sync

Keep `/home/mitchell/Projects/llvm-project` as a clean, read-only `main` mirror so switching between 12+ PR branches causes **zero rebuild churn**.

---

## Architecture

1. **Shared Git Object Store (`git worktree`)**:
   Every worktree under `worktrees/<branch>` shares `/home/mitchell/Projects/llvm-project/.git` (~2s to create, ~0 extra `.git` disk usage).
2. **Dedicated Build Directory per Worktree (`builds/<branch>`)**:
   Each active worktree keeps its own `.ninja_log` and `.o` files (~1.5–2.5 GiB per Release+Asserts subset build). Switching PRs is just `cd` — **0 recompiles, 0 relinks**.
3. **Shared `sccache` with Automatic `SCCACHE_BASEDIRS`**:
   `sccache` reads `SCCACHE_BASEDIRS` when its daemon starts and normalizes worktree/build prefixes before computing cache keys. Both `wt` and `llvm-build` automatically collect all `worktrees/*` and `builds/*` paths and restart the daemon whenever a new directory is added, yielding **98–100% cache hits** across worktrees on the same base commit.
4. **Warmed Base Alignment (`refs/llvm-dev/warm-base`)**:
   `wt new <branch>` defaults to `refs/llvm-dev/warm-base` (updated after `main` warms `sccache`) and refuses unwarmed refs like `upstream/main` unless `--allow-cold-base` is explicitly passed.

---

## `wt` Command Reference

```bash
# List all worktrees, HEAD commits, and build dirs
wt list

# Create worktree + build dir from refs/llvm-dev/warm-base
wt new pr-riscv-fold

# Detached-HEAD worktree at a specific commit (for reviewing/bisecting)
wt new review-123 HEAD --detach

# Build default tools (clang-tidy, llc, llvm-mca) or a specific target
wt build pr-riscv-fold
wt build pr-riscv-fold llc

# Run lit tests in a worktree
wt test pr-riscv-fold llc-riscv
wt test pr-riscv-fold llvm-mca
wt test pr-riscv-fold clang-tidy

# Rebase onto a shared base commit to maximize sccache hits
wt rebase-onto pr-riscv-fold main

# Remove a finished worktree and its build dir
wt remove pr-riscv-fold

# Sync upstream/main, warm sccache, and merge main into managed worktrees
wt sync --dry-run
wt sync
```

---

## Automated Nightly Sync (02:00 via `systemd --user`)

`bin/systemd/llvm-wt-sync.timer` -> `bin/systemd/llvm-wt-sync.service` (symlinked into `~/.config/systemd/user/`) runs `wt sync` daily at `02:00`:

- Fetches `upstream/main`, fast-forwards `/home/mitchell/Projects/llvm-project`, builds `tools` to warm `sccache`, and advances `refs/llvm-dev/warm-base`.
- Merges `main` into each managed worktree while preserving staged, unstaged, and untracked files identically (private stash ref `refs/wt-sync-stash/<name>`). Rolls back losslessly if uncommitted WIP conflicts with `main`.
- Never invokes an agent on clean merges. Only on merge/rebase conflicts invokes **`amp -x --model openai/gpt-6.3-astra`** (with `LLVM_WT_SYNC_WORKTREE` guard confinement), verifies clean tree + build, and rolls back to `refs/wt-sync-backup/<name>/<timestamp>` on failure or timeout. Never pushes.
- Configure exceptions (e.g., `WT_MODE["<name>"]="skip"` for stacked PRs or docs-only branches) in `wt-sync.conf`.
- Morning summary: `logs/latest.md` | systemd logs: `journalctl --user -u llvm-wt-sync.service`.
