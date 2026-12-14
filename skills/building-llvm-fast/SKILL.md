---
name: building-llvm-fast
description: "Builds and tests clang-tidy, llc, and llvm-mca for X86/RISCV using the out-of-tree /home/mitchell/Projects/llvm-dev environment. Use when building or running lit tests in /home/mitchell/Projects/llvm-project, working on multiple PR branches via git worktrees, or debugging sccache."
---

# Building and Testing LLVM Fast (`llvm-dev`)

Use the out-of-tree development environment at `/home/mitchell/Projects/llvm-dev` for all builds, tests, and branch work on `/home/mitchell/Projects/llvm-project`.

## 1. Core Rules & Safety

- **Never run plain `cmake` or `ninja` directly in `/home/mitchell/Projects/llvm-project`** and **never invent a new build directory**.
- **Always use `/home/mitchell/Projects/llvm-dev/bin/llvm-build` and `/home/mitchell/Projects/llvm-dev/bin/wt`**. Put `/home/mitchell/Projects/llvm-dev/bin` on `PATH` or invoke via absolute path:
  ```bash
  export PATH="/home/mitchell/Projects/llvm-dev/bin:${PATH}"
  ```
- **Never run a full `all` build** (e.g. bare `ninja`). Always build scoped targets (`tools`, `test-deps`, or specific binaries).
- **Use long timeouts (5–15 minutes) or run in the background** for build and test commands, as cold or partially cached builds and full lit suites take minutes.
- **Treat `/home/mitchell/Projects/llvm-project` as a clean, read-only `main` mirror.** Never edit files, run `git checkout`/`switch`/`pull`/`merge`/`fetch`/`reset`/`commit`, run raw `git worktree add`, or run plain `cmake`/`ninja` there—mutating it invalidates header `mtime`s or advances `main` ahead of the warmed cache.
- **Always create new worktrees from the sccache-warmed base (`refs/llvm-dev/warm-base`) by omitting the base ref**:
  ```bash
  /home/mitchell/Projects/llvm-dev/bin/wt new <branch>
  ```
  **Never pass `upstream/main` (or `--allow-cold-base`) to `wt new`.** `wt-sync` and `llvm-build tools` automatically update `refs/llvm-dev/warm-base` whenever `builds/main` completes a hot-cache build, and `wt new` refuses unwarmed base refs by default so `sccache` stays near 100% hit rate.
- **No pushing, no force operations (`git push`, `git reset --hard`, `wt remove --force`), and never delete `/home/mitchell/Projects/llvm-dev/cache` or `/home/mitchell/Projects/llvm-dev/builds/*` without asking the user first.**
- **`SCCACHE_BASEDIRS` is managed automatically** by `llvm-build` and `wt` (which restart the local `sccache` daemon whenever worktrees/build dirs change). Do not manually override `SCCACHE_BASEDIRS`.

## 2. Main Checkout Commands (`llvm-build`)

Default source: `/home/mitchell/Projects/llvm-project`
Default build dir: `/home/mitchell/Projects/llvm-dev/builds/main`

```bash
# 1. Configure CMake (uses /home/mitchell/Projects/llvm-dev/cmake/fast-dev.cmake)
/home/mitchell/Projects/llvm-dev/bin/llvm-build configure
# Optional flags before subcommand: --debug, --dylib, --line-tables, -s <src>, -b <build>

# 2. Build the 3 scoped tools (clang-tidy, llc, llvm-mca)
/home/mitchell/Projects/llvm-dev/bin/llvm-build tools

# 3. Build a specific ninja target with sccache configured
/home/mitchell/Projects/llvm-dev/bin/llvm-build ninja <target...>

# 4. Build only minimal test dependencies (without running tests)
/home/mitchell/Projects/llvm-dev/bin/llvm-build test-deps llc
/home/mitchell/Projects/llvm-dev/bin/llvm-build test-deps llvm-mca
/home/mitchell/Projects/llvm-dev/bin/llvm-build test-deps clang-tidy
/home/mitchell/Projects/llvm-dev/bin/llvm-build test-deps all

# 5. Build minimal test deps AND run lit tests
/home/mitchell/Projects/llvm-dev/bin/llvm-build test llc          # X86 + RISCV CodeGen
/home/mitchell/Projects/llvm-dev/bin/llvm-build test llc-x86      # X86 CodeGen only
/home/mitchell/Projects/llvm-dev/bin/llvm-build test llc-riscv    # RISCV CodeGen only
/home/mitchell/Projects/llvm-dev/bin/llvm-build test llvm-mca     # llvm-mca tests
/home/mitchell/Projects/llvm-dev/bin/llvm-build test clang-tidy   # clang-tidy tests
/home/mitchell/Projects/llvm-dev/bin/llvm-build test all          # All of the above

# 6. Preview remaining ninja build steps (dry-run, cheap to verify)
/home/mitchell/Projects/llvm-dev/bin/llvm-build count [targets...]

# 7. Check sccache / ccache hit rates and cache usage
/home/mitchell/Projects/llvm-dev/bin/llvm-build stats
```

## 3. Running a Single Lit Test File

After building test dependencies (`llvm-build test-deps <tool>` or `wt build <branch> ...`), run `llvm-lit` directly from the relevant build directory (`/home/mitchell/Projects/llvm-dev/builds/<branch>/bin/llvm-lit`, or `builds/main/bin/llvm-lit`):

```bash
# Single llc CodeGen test:
/home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
  /home/mitchell/Projects/llvm-project/llvm/test/CodeGen/RISCV/alu32.ll

# Single llvm-mca test directory or file:
/home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
  /home/mitchell/Projects/llvm-project/llvm/test/tools/llvm-mca/RISCV

# Single clang-tidy checker test:
/home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
  /home/mitchell/Projects/llvm-project/clang-tools-extra/test/clang-tidy/checkers/bugprone/use-after-move.cpp
```

For a worktree `<branch>`, replace `builds/main` with `builds/<branch>` and `/home/mitchell/Projects/llvm-project` with `/home/mitchell/Projects/llvm-dev/worktrees/<branch>`.

## 4. Multi-Branch Workflow (`wt`)

For **any PR branch other than `main`**, use `/home/mitchell/Projects/llvm-dev/bin/wt`. Each branch gets an isolated worktree at `/home/mitchell/Projects/llvm-dev/worktrees/<name>` and build directory at `/home/mitchell/Projects/llvm-dev/builds/<name>`, sharing the 50 GiB `sccache` via `SCCACHE_BASEDIRS`.

```bash
# Show the currently recorded sccache-warmed base commit (refs/llvm-dev/warm-base)
/home/mitchell/Projects/llvm-dev/bin/wt warm-base

# List all active git worktrees, warm-base, and their build status
/home/mitchell/Projects/llvm-dev/bin/wt list

# Create worktree + build dir + run CMake configure (ALWAYS omit base ref to use refs/llvm-dev/warm-base!)
# Do NOT pass upstream/main or --allow-cold-base.
/home/mitchell/Projects/llvm-dev/bin/wt new <branch>
/home/mitchell/Projects/llvm-dev/bin/wt new <name> --detach

# Re-configure a worktree's build dir
/home/mitchell/Projects/llvm-dev/bin/wt configure <branch> [cmake_args...]

# Build all 3 default tools (clang-tidy, llc, llvm-mca) or specific targets in worktree
/home/mitchell/Projects/llvm-dev/bin/wt build <branch>
/home/mitchell/Projects/llvm-dev/bin/wt build <branch> llc

# Build minimal test deps and run lit tests in worktree
# <tool>: llc | llc-x86 | llc-riscv | llvm-mca | clang-tidy | all
/home/mitchell/Projects/llvm-dev/bin/wt test <branch> <tool> [lit_args...]

# Rebase a worktree branch onto a common base commit to maximize sccache hits
/home/mitchell/Projects/llvm-dev/bin/wt rebase-onto <branch> <new-base> [old-base]

# Sync upstream/main, warm sccache, and merge main into managed worktrees (runs nightly at 02:00)
/home/mitchell/Projects/llvm-dev/bin/wt sync --dry-run
/home/mitchell/Projects/llvm-dev/bin/wt sync [--only <a,b>] [--no-main-fetch] [--no-main-build] [--no-wt-build] [--no-amp]

# Remove a finished worktree and its build dir (ONLY after asking the user)
/home/mitchell/Projects/llvm-dev/bin/wt remove <branch>
```

### Nightly Auto-Sync (`wt sync` & `llvm-wt-sync.timer`)

- A `systemd --user` timer (`llvm-wt-sync.timer` -> `llvm-wt-sync.service`) runs `wt sync` daily at **02:00**:
  1. Fetches `upstream/main`, fast-forwards `/home/mitchell/Projects/llvm-project` (`main`), builds `tools` to warm `sccache`, and updates `refs/llvm-dev/warm-base` to that warmed commit.
  2. Merges `main` into each managed worktree (default mode `merge`), **preserving staged, unstaged, and untracked files identically** via a private stash ref (`refs/wt-sync-stash/<name>`). If uncommitted WIP conflicts with `main`, the worktree is rolled back losslessly to its pre-sync state.
  3. **Only on merge/rebase conflicts**, invokes `amp --model openai/gpt-6.3-astra` to resolve and verify; if resolution or build verification fails, aborts and restores the original state. Never pushes.
- **Configuration**: `/home/mitchell/Projects/llvm-dev/wt-sync.conf` (zero-config default is `merge`; **add `WT_MODE["<name>"]="skip"` whenever creating a stacked PR or docs-only branch that must not auto-merge `main`**).
- **Reports & Rollback**: Morning reports live at `/home/mitchell/Projects/llvm-dev/logs/latest.md` (`daily-sync-*.md`). Every synced worktree saves a backup ref at `refs/wt-sync-backup/<name>/<timestamp>` (retained 14 days) and never touches remotes.

## 5. Quick Troubleshooting

- **Missing system packages (`clang`, `lld`, `mold`)**: `fast-dev.cmake` auto-detects `clang`/`clang++` and `mold`/`lld`, falling back to `gcc`/`g++`, `ld.gold`, and bundled `/home/mitchell/Projects/llvm-dev/bin/{ninja,sccache}`. Do not run `sudo`; if asked how to speed up builds/links, tell the user to run `sudo pacman -S --needed clang lld mold ninja sccache ccache` and then re-run `llvm-build configure`.
- **Unexpected `sccache` misses across worktrees**: Run `/home/mitchell/Projects/llvm-dev/bin/llvm-build stats` to verify `Base directories` includes your worktree and build dir and `Cache hits rate` is high.

## 6. Reference Guides

- **Read [reference/multi-branch-workflow.md](./reference/multi-branch-workflow.md)** when managing multiple simultaneous PR worktrees, rebasing branches onto a shared base anchor commit, or passing custom CMake flags (`--debug`, `--dylib`, `--line-tables`) to `wt`.
- **Read [reference/cache-and-troubleshooting.md](./reference/cache-and-troubleshooting.md)** when diagnosing `sccache` cache misses, inspecting `SCCACHE_BASEDIRS`, capturing `SCCACHE_LOG=debug` logs, or checking CMake cache details in `cmake/fast-dev.cmake`.
