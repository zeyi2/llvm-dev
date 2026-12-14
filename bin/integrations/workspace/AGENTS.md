# LLVM Project Agent Instructions

For building and testing LLVM (`clang-tidy`, `llc`, `llvm-mca` for `X86` and `RISCV`), working across PR branches, or checking build cache (`sccache`), use the **`building-llvm-fast`** skill:
- Skill file: `/home/mitchell/Projects/llvm-dev/skills/building-llvm-fast/SKILL.md`
- Always use `/home/mitchell/Projects/llvm-dev/bin/llvm-build` and `/home/mitchell/Projects/llvm-dev/bin/wt` (never run bare `cmake`/`ninja` in `/home/mitchell/Projects/llvm-project` or switch branches in the main checkout).

For migrating `clang-tidy` check documentation from reST (`.rst`) to MyST Markdown (`.md`), auditing migrated docs, building Sphinx previews (`zeyi2/llvm-staging`), or preparing rename/rewrite stacked PRs, use the **`clang-tidy-markdown-port`** skill:
- Skill file: `/home/mitchell/Projects/llvm-dev/skills/clang-tidy-markdown-port/SKILL.md`
