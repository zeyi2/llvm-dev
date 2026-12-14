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
```

## Layout

- `bin/` — `llvm-build`, `wt`, `wt-sync`, `llvm-agent-guard.py`, plus bundled `ninja` & `sccache`
- `cmake/` — `fast-dev.cmake` initial cache & `CMakeUserPresets.json`
- `wt-sync.conf` — nightly sync policy & per-worktree overrides
- `systemd/` — `llvm-wt-sync.{service,timer}` user units
- `integrations/` — guard hooks & rules for Antigravity, Factory Droid, Amp (local-only on `nekoarch`), and workspace `AGENTS.md`
- `skills/` — `building-llvm-fast` & `clang-tidy-markdown-port` agent skills
- `ci/` — optional remote R2 `sccache` workflow & helper
- `docs/` — detailed documentation

## Documentation

- [Setup, Build & Lit Tests](docs/setup-and-build.md)
- [Multi-Branch Worktrees & Nightly Sync](docs/multi-branch-and-sync.md)
- [Cache Maintenance, Troubleshooting & Agent Guards](docs/cache-and-troubleshooting.md)
