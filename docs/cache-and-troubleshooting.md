# Cache Maintenance, Troubleshooting & Agent Guards

---

## Cache Maintenance

* **Location**: `/home/mitchell/Projects/llvm-dev/cache/sccache`
* **Max Size**: `50G` (`SCCACHE_CACHE_SIZE=50G`). A single `Release+Asserts` subset build (`X86;RISCV`) produces ~350–500 MB of compressed entries.

```bash
# Show hit rate, cache size, and compile requests
llvm-build stats

# Zero out counters before benchmarking
sccache --zero-stats

# Restart sccache daemon manually
sccache --stop-server && sccache --start-server
```

*(If using `ccache`: `ccache -s`, `ccache -z`, `ccache -M 50G`, `ccache -c`.)*

---

## Troubleshooting Cache Misses

1. **Check live counters**: `sccache --show-stats` — check `Cache hits (C/C++)`, `Cache misses (C/C++)`, and `Non-cacheable compilations` (e.g., accidental PCH).
2. **Verify `SCCACHE_BASEDIRS`**: Check `cache/sccache/.basedirs.current` to ensure your worktree and build dir are listed. Run `llvm-build stats` to refresh the daemon if directories were created manually.
3. **Debug exact miss reason**:
   ```bash
   sccache --stop-server
   SCCACHE_LOG=debug SCCACHE_ERROR_LOG=/tmp/sccache-debug.log \
     llvm-build ninja lib/Support/CMakeFiles/LLVMSupport.dir/CommandLine.cpp.o
   grep -E "Cache|hash|basedir|arguments" /tmp/sccache-debug.log | head -n 40
   ```

---

## Agent Safety Guards (`llvm-agent-guard.py`)

`bin/llvm-agent-guard.py` enforces three invariants across AI coding agents:

1. `/home/mitchell/Projects/llvm-project` stays a clean, read-only `main` mirror (blocks file edits, mutating `git` ops, raw `git worktree add`, and bare `cmake`/`ninja`).
2. `wt new <branch>` must use `refs/llvm-dev/warm-base` (blocks `upstream/main` and `--allow-cold-base`).
3. During `wt-sync` conflict resolution (`LLVM_WT_SYNC_WORKTREE` set), also blocks `git push`/`git remote`, modifying `refs/wt-sync-{stash,backup}/*`, and mutating any other worktree.

### Harness Integrations
| Agent | Repo Path | Local Symlink |
| --- | --- | --- |
| Antigravity (`agy`) | `bin/integrations/antigravity/plugins/llvm-dev-guard/` | `~/.gemini/config/plugins/llvm-dev-guard/` |
| Factory Droid (`droid`) | `bin/integrations/factory/hooks.json` | `~/.factory/hooks.json` |
| Amp (`amp`) | `bin/integrations/amp/plugins/llvm-dev-guard.ts` | `~/.config/amp/plugins/llvm-dev-guard.ts` *(machine-local: only active on host `nekoarch`)* |
| Workspace Rules | `bin/integrations/workspace/AGENTS.md` | `/home/mitchell/Projects/AGENTS.md` |
