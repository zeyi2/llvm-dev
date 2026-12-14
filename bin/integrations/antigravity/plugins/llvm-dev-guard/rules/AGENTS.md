# LLVM Development Safety Guard

When working on LLVM (`/home/mitchell/Projects/llvm-project` or `/home/mitchell/Projects/llvm-dev`):

- **Read the `building-llvm-fast` skill before any LLVM build, test, or branch work.**
- **Treat `/home/mitchell/Projects/llvm-project` as a read-only `main` mirror.** Never edit files, run `git checkout`/`switch`/`pull`/`merge`/`fetch`/`reset`/`commit`, run raw `git worktree add`, or run plain `cmake`/`ninja` there.
- **Always create new worktrees from the sccache-warmed base (`refs/llvm-dev/warm-base`) by omitting the base ref:**
  `/home/mitchell/Projects/llvm-dev/bin/wt new <branch-name>`
  **Never pass `upstream/main` or `--allow-cold-base`.**
- Perform all edits, git operations, builds (`wt build <branch>`), and tests (`wt test <branch> <tool>`) inside `/home/mitchell/Projects/llvm-dev/worktrees/<branch-name>`.
