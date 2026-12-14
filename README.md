# llvm-dev

Personal out-of-tree LLVM development harness for **`clang-tidy`**, **`llc`**, and **`llvm-mca`** (`X86` + `RISCV`) on Arch Linux. Keeps `/home/mitchell/Projects/llvm-project` as a read-only `main` mirror while running parallel PR worktrees with shared `sccache`, nightly automated sync, and AI agent guard hooks.

## Quick Start

```bash
# Main build & lit tests
llvm-build configure
llvm-build tools
llvm-build test llc-riscv    # llc | llc-x86 | llc-riscv | llvm-mca | clang-tidy

# Multi-branch worktrees (warmed from refs/llvm-dev/warm-base)
wt list
wt new <branch>
wt build <branch> [targets...]
wt test <branch> <tool>
wt remove <branch>

# Nightly sync (also runs at 02:00 via systemd --user; resolves conflicts with amp + GPT-6.3 Astra)
wt sync --dry-run
wt sync

# Local clang-tidy checks (no GitHub writes)
llvm-review refresh        # selection only
llvm-review show           # offline, last successful selection
llvm-review run            # selection, cleanup, builds and lit only
llvm-review cleanup --dry-run

# The 04:00 timer runs llvm-review daily: also opens missing CTIT issues
# and proposes validated reports in one agentic-review PR. No auto-merge.
```

## Layout

- `bin/` — `llvm-build`, `wt`, `wt-sync`, `llvm-agent-guard.py`, plus bundled `ninja` & `sccache`
- `cmake/` — `fast-dev.cmake` initial cache & `CMakeUserPresets.json`
- `wt-sync.conf` — nightly sync policy & per-worktree overrides
- `bin/llvm-review` — daily clang-tidy checks and reviews. Reports live in `reviews/reports/`.
- `bin/` also holds the review implementation, user timers, agent guards and optional CI helpers.
- `skills/` — LLVM builds, clang-tidy Markdown migration and [PR review](skills/reviewing-clang-tidy/SKILL.md)
- `docs/` — detailed documentation

## Documentation

- [Setup, Build & Lit Tests](docs/setup-and-build.md)
- [Multi-Branch Worktrees & Nightly Sync](docs/multi-branch-and-sync.md)
- [Local clang-tidy checks](docs/review.md)
- [Cache Maintenance, Troubleshooting & Agent Guards](docs/cache-and-troubleshooting.md)
