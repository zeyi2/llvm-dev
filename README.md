# Fast Local LLVM Development Guide

This directory (`/home/mitchell/Projects/llvm-dev/`) provides a fast, out-of-tree build environment for working on **`clang-tidy`**, **`llc`**, and **`llvm-mca`** (targeting **X86** and **RISCV**) on Arch Linux (`x86_64`).

All build files, caches, scripts, and secondary worktrees live outside `/home/mitchell/Projects/llvm-project` so your main git checkout stays clean.

---

## 1. Directory Layout

```text
/home/mitchell/Projects/llvm-dev/
├── README.md                     # This guide
├── bin/
│   ├── llvm-build                # Wrapper for configure, build, lit tests, and cache stats
│   ├── wt                        # Multi-branch git worktree + build dir + sccache manager
│   ├── wt-sync                   # Automated upstream sync, hot-cache warm, and conflict resolver
│   ├── ninja                     # User-local Ninja 1.13.2 binary (works immediately)
│   └── sccache                   # User-local sccache 0.20.0 binary (works immediately)
├── wt-sync.conf                  # Nightly sync policy & per-worktree overrides (default: merge)
├── logs/                         # Daily sync Markdown reports (latest.md) & per-run logs
├── cmake/
│   ├── fast-dev.cmake            # CMake initial-cache file (-C) with speed optimizations
│   └── CMakeUserPresets.json     # Optional CMake preset definitions
├── ci/
│   ├── warm-sccache.yml          # Example GitHub Actions workflow for R2 remote cache
│   └── use-remote-cache.sh       # Helper script to connect local sccache to R2
├── cache/
│   ├── sccache/                  # Shared 50 GiB sccache directory (shared across all worktrees)
│   └── ccache/                   # Optional ccache directory
├── builds/
│   ├── main/                     # Build directory for /home/mitchell/Projects/llvm-project
│   └── <branch>/                 # Build directory for each git worktree
├── skills/
│   ├── building-llvm-fast/       # Agent skill (SKILL.md + reference/*.md)
│   └── clang-tidy-markdown-port/ # Agent skill (SKILL.md + reference/*.md + scripts/)
└── worktrees/
    └── <branch>/                 # Git worktrees created by 'wt new <branch>'
```

### Agent Skills
Agent skills [`building-llvm-fast`](skills/building-llvm-fast/SKILL.md) and [`clang-tidy-markdown-port`](skills/clang-tidy-markdown-port/SKILL.md) are installed (symlinked) at `~/.config/agents/skills/`, `~/.claude/skills/`, `~/.agents/skills/`, and `~/.gemini/config/skills/` (with workspace pointers at `/home/mitchell/Projects/AGENTS.md`).

---

## 2. System Specs & One-Time Setup

### Detected Hardware & OS
* **CPU**: Intel Core 7 250H (14 physical cores, 20 threads)
* **RAM**: 30 GiB RAM + 7.7 GiB Swap
* **Disk**: `/home` on NVMe (`741 GiB` total, `693 GiB` free)
* **Currently Installed**: `gcc 16.2.1`, `cmake 4.5.1`, `python 3.14.10`, `git 2.56.1`, `ld.gold`, `zstd`, `zlib`
* **Bundled in `/home/mitchell/Projects/llvm-dev/bin`**: `ninja 1.13.2`, `sccache 0.20.0`

### Step 1: Install Missing Arch Linux Packages
Run this command once to install **`clang`**, **`lld`**, **`mold`**, **`ninja`**, **`sccache`**, and **`ccache`** system-wide:

```bash
sudo pacman -S --needed clang lld mold ninja sccache ccache
```

*Why?*
* **`clang` / `clang++`** compiles C++ templates in LLVM/Clang ~20–30% faster than GCC and uses less RAM per compile job.
* **`mold`** (and **`lld`**) links large LLVM binaries 10–30x faster than GNU `ld` and 3–5x faster than `ld.gold`.
* Until you run the `pacman` command above, `/home/mitchell/Projects/llvm-dev/cmake/fast-dev.cmake` automatically falls back to `gcc`/`g++`, `ld.gold`, and the pre-installed `/home/mitchell/Projects/llvm-dev/bin/{ninja,sccache}` binaries. Once `clang` and `mold` are installed, re-run `llvm-build configure` to switch to them.

### Step 2: Add `/home/mitchell/Projects/llvm-dev/bin` to Your `PATH`
Add these lines to your `~/.bashrc` or `~/.zshrc`:

```bash
export PATH="/home/mitchell/Projects/llvm-dev/bin:${PATH}"
export SCCACHE_DIR="/home/mitchell/Projects/llvm-dev/cache/sccache"
export SCCACHE_CACHE_SIZE="50G"
```

---

## 3. Daily Workflow: Configure, Build, and Test

### Configure the Main Build Directory
```bash
llvm-build configure
```
This configures `/home/mitchell/Projects/llvm-dev/builds/main` from `/home/mitchell/Projects/llvm-project/llvm` using `/home/mitchell/Projects/llvm-dev/cmake/fast-dev.cmake`.

### Build Only the 3 Tools (`clang-tidy`, `llc`, `llvm-mca`)
Never run bare `ninja` (which builds the default `all` target: **5,240 steps** including all extra tools). Build only what you need:

```bash
llvm-build tools
# Equivalent to:
# ninja -C /home/mitchell/Projects/llvm-dev/builds/main clang-tidy llc llvm-mca
```
* **Step count**: **3,985 steps** (vs 5,240 for `all`, and vs 9,500+ if all targets and MLIR/ClangIR were enabled).

### Build and Run Lit Tests for Each Tool

In LLVM's CMake build system, high-level targets like `ninja check-llvm-codegen-x86` or `ninja check-clang-tools` depend on **80+ extra binaries** (`lli`, `dsymutil`, `llvm-exegesis`, `clang-doc`, `clang-query`, unit tests, etc.).

To save build time, build only the exact dependencies used by each tool's tests and run `llvm-lit` directly (our `llvm-build test` command automates this):

#### A. `llvm-mca`
* **Required targets (615 steps)**:
  ```bash
  llvm-build test-deps llvm-mca
  # Builds: llvm-mca FileCheck count not split-file llvm-config
  ```
* **Run all `llvm-mca` lit tests (X86 + RISCV)**:
  ```bash
  llvm-build test llvm-mca
  # Or run a single directory / test file directly:
  /home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
    /home/mitchell/Projects/llvm-project/llvm/test/tools/llvm-mca/RISCV
  ```
* *(Alternative standard CMake target — builds all 88 `LLVM_TEST_DEPENDS` tools first)*:
  `llvm-build ninja check-llvm-tools-llvm-mca`

#### B. `llc` (X86 and RISCV CodeGen)
* **Required targets (2,093 steps)**:
  ```bash
  llvm-build test-deps llc
  # Builds: llc FileCheck count not split-file llvm-config opt llvm-mc
  #         llvm-objdump llvm-readobj llvm-readelf llvm-dwarfdump llvm-as
  #         llvm-profdata yaml2obj
  ```
  *(Note: If you only run pure `.ll -> llc -> FileCheck` tests, `llvm-build ninja llc FileCheck count not split-file` is even smaller at **1,863 steps**).*
* **Run `llc` CodeGen lit tests**:
  ```bash
  # Both X86 and RISCV:
  llvm-build test llc

  # Only RISCV CodeGen tests:
  llvm-build test llc-riscv

  # Only X86 CodeGen tests:
  llvm-build test llc-x86

  # Single test file:
  /home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
    /home/mitchell/Projects/llvm-project/llvm/test/CodeGen/RISCV/alu32.ll
  ```
* *(Alternative standard CMake targets)*:
  `llvm-build ninja check-llvm-codegen-riscv check-llvm-codegen-x86`

#### C. `clang-tidy`
* **Why `clang` is required for `clang-tidy` tests**:
  `clang-tools-extra/test/lit.cfg.py` calls `llvm_config.use_clang()`, and `check_clang_tidy.py` / module tests invoke `clang`, require built-in headers (`clang-resource-headers`), and load the test plugin `CTTestTidyModule`.
* **Required targets (4,128 steps — skips `clang-doc`, `clang-query`, `clang-move`, `ExtraToolsUnitTests`, etc.)**:
  ```bash
  llvm-build test-deps clang-tidy
  # Builds: clang-tidy clang clang-resource-headers CTTestTidyModule
  #         FileCheck count not split-file llvm-config
  ```
* **Run `clang-tidy` lit tests**:
  ```bash
  # Run all clang-tidy lit tests:
  llvm-build test clang-tidy

  # Run a single checker test file:
  /home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
    /home/mitchell/Projects/llvm-project/clang-tools-extra/test/clang-tidy/checkers/bugprone/use-after-move.cpp
  ```
* *(Alternative standard CMake targets — also builds all other `clang-tools-extra` tools and unit tests)*:
  `llvm-build ninja check-clang-extra-clang-tidy` or `llvm-build ninja check-clang-tools`

---

## 5. Multi-Branch Workflow (12+ PR Branches Without Rebuild Churn)

### Why Switching Branches in One Worktree Is Slow
When you run `git switch` across PR branches with different base commits in a single checkout:
1. Git updates the `mtime` of every changed header (e.g., `include/llvm/IR/...` or `clang/include/clang/AST/...`).
2. Ninja uses `mtime` to decide what is dirty, so it invalidates 1,000–2,500 `.cpp` files and re-runs TableGen.
3. Even with `sccache`, re-running TableGen, preprocessing 2,000 files, and re-linking takes 30–60 seconds every time you switch branches.

### The Architecture: Git Worktrees + Shared `sccache` (`SCCACHE_BASEDIRS`) + Base-Commit Alignment

1. **Shared Git Object Store (`git worktree`)**:
   Every worktree under `/home/mitchell/Projects/llvm-dev/worktrees/<branch>` shares `/home/mitchell/Projects/llvm-project/.git`. Creating a worktree takes ~2 seconds and uses ~0 extra `.git` disk space.
2. **Dedicated Build Directory per Active Worktree (`/home/mitchell/Projects/llvm-dev/builds/<branch>`)**:
   Each active worktree keeps its own `.ninja_log` and `.o` files (~1.5–2.5 GiB per Release+Asserts subset build). With 693 GiB free on `/home`, 12 simultaneous build directories only use ~25–30 GiB total! Switching between two active PRs is just `cd` — **0 files recompiled, 0 relinks**.
3. **Shared `sccache` with Automatic `SCCACHE_BASEDIRS` Registration**:
   * **Important `sccache` detail verified on this machine**: `sccache` reads `SCCACHE_BASEDIRS` when the background daemon server *starts*, and uses it to strip worktree and build directory prefixes from `-I` flags, source paths, and `__FILE__` macros (such as `assert()`) before computing the Blake3 cache key.
   * Both `wt` and `llvm-build` automatically collect all directories in `/home/mitchell/Projects/llvm-dev/worktrees/*` and `/home/mitchell/Projects/llvm-dev/builds/*` into `SCCACHE_BASEDIRS` and transparently restart the local `sccache` daemon whenever a new worktree/build dir is added.
   * Result: When you create a new worktree `pr-feature-2` on the same base commit as `main` (or another worktree), **98–100% of C++ compilation steps are instant `sccache` hits**.
4. **Minimizing Churn Across 12+ PR Branches ("Base-Pool" / Group Rebase Strategy)**:
   * Instead of having 12 PR branches based on 12 random commits from different days (where upstream TableGen `.td` or core header changes invalidate cache keys between branches), **pick one weekly "anchor" commit** (e.g., tag it locally with `git tag base-anchor upstream/main`).
   * Base new PR worktrees on `base-anchor`, or rebase multiple PR branches onto the same `base-anchor` using `wt rebase-onto <branch> base-anchor`.
   * Because all your PR branches share the exact same upstream headers and TableGen outputs, creating a new worktree or rebuilding after a rebase gets nearly 100% `sccache` hits.

### Step-by-Step `wt` Commands

```bash
# 1. List all existing worktrees and build directories
wt list

# 2. Create a new worktree + build dir for a new PR branch 'pr-riscv-fold'
#    (Automatically creates /home/mitchell/Projects/llvm-dev/worktrees/pr-riscv-fold,
#     configures /home/mitchell/Projects/llvm-dev/builds/pr-riscv-fold, and updates SCCACHE_BASEDIRS)
wt new pr-riscv-fold main

# 3. Create a detached-HEAD worktree at a specific commit (great for reviewing/bisecting)
wt new review-123 HEAD --detach

# 4. Build the 3 tools (clang-tidy, llc, llvm-mca) in that worktree
wt build pr-riscv-fold

# 5. Build a specific target in that worktree
wt build pr-riscv-fold llc

# 6. Run lit tests for a tool in that worktree
wt test pr-riscv-fold llc-riscv
wt test pr-riscv-fold llvm-mca
wt test pr-riscv-fold clang-tidy

# 7. Rebase a worktree branch onto a common anchor commit to share cache hits
wt rebase-onto pr-riscv-fold main

# 8. Remove a finished worktree and its build directory
wt remove pr-riscv-fold

# 9. Sync upstream/main, warm sccache, and merge main into all managed worktrees
wt sync --dry-run
wt sync
```

### Automated Nightly Sync (02:00 via `systemd --user`)

`~/.config/systemd/user/llvm-wt-sync.timer` runs `wt sync` every morning at `02:00`:
- Fetches `upstream/main`, fast-forwards `/home/mitchell/Projects/llvm-project`, and builds `tools` to warm `sccache`.
- Merges `main` into each managed worktree (preserving staged, unstaged, and untracked files identically; rolling back losslessly if uncommitted WIP conflicts with `main`).
- Never runs `amp` on clean merges; only on merge conflicts invokes `amp --model openai/gpt-6.3-astra` to resolve and verify.
- Configure exceptions (such as stacked PRs to skip) in `/home/mitchell/Projects/llvm-dev/wt-sync.conf`.
- Read the morning summary at `/home/mitchell/Projects/llvm-dev/logs/latest.md` or inspect logs via `journalctl --user -u llvm-wt-sync.service`.

---

## 6. Cache Maintenance (Stats, Sizing, Cleaning)

* **Location**: `/home/mitchell/Projects/llvm-dev/cache/sccache`
* **Configured Max Size**: `50G` (`SCCACHE_CACHE_SIZE=50G`). A single `Release+Asserts` build of `clang-tidy + llc + llvm-mca + clang` (`X86;RISCV`) produces ~350–500 MB of compressed cache entries, so `50G` comfortably holds ~100 distinct base commits across months of work.

```bash
# Show hit rate, cache size, and compile requests
llvm-build stats
# (or: sccache --show-stats)

# Zero out the hit/miss counters before a benchmark build
sccache --zero-stats

# Restart the sccache daemon (e.g., if you manually changed SCCACHE_BASEDIRS or SCCACHE_CACHE_SIZE)
sccache --stop-server && sccache --start-server
```

*(If using `ccache` instead: `ccache -s` to view stats, `ccache -z` to zero stats, `ccache -M 50G` to set max size, `ccache -c` to clean old entries.)*

---

## 8. Troubleshooting Cache Misses

If you expect cache hits across worktrees or rebuilds but see compilations taking too long:

### 1. Check Live Hit/Miss Counters
```bash
sccache --show-stats
```
Look at:
* `Cache hits (C/C++)` vs `Cache misses (C/C++)`
* `Non-cacheable compilations` (e.g. if PCH was accidentally enabled)

### 2. Verify `SCCACHE_BASEDIRS` Matching
If switching to a new worktree causes cache misses:
1. Check `/home/mitchell/Projects/llvm-dev/cache/sccache/.basedirs.current` to verify your worktree path and build path are listed.
2. Remember that `sccache` reads `SCCACHE_BASEDIRS` when the daemon **starts**. Using `llvm-build` or `wt` automatically restarts the daemon when a new worktree is created. If you invoke `ninja` directly after manually creating a directory, restart the server first:
   ```bash
   llvm-build stats   # or run any llvm-build command to refresh SCCACHE_BASEDIRS
   ```

### 3. Diagnose Exact Miss Reasons with Debug Logging
To inspect why `sccache` missed on a specific file, stop the server and run a single compile command with `SCCACHE_LOG=debug`:

```bash
sccache --stop-server
SCCACHE_LOG=debug SCCACHE_ERROR_LOG=/tmp/sccache-debug.log \
  llvm-build ninja lib/Support/CMakeFiles/LLVMSupport.dir/CommandLine.cpp.o
grep -E "Cache|hash|basedir|arguments" /tmp/sccache-debug.log | head -n 40
```
*(For `ccache`, use `CCACHE_LOGFILE=/tmp/ccache.log` and inspect the log for `Result: ...` and `Normalized ...`.)*
