# `sccache` Debugging & Environment Reference

## 1. How `SCCACHE_BASEDIRS` Works in `llvm-dev`

- `sccache` reads `SCCACHE_BASEDIRS` (colon-separated paths) only when the background daemon **starts**. It strips matching directory prefixes from `-I` include paths, source paths, and `__FILE__` macros before computing the Blake3 cache key.
- Every invocation of `llvm-build` or `wt` computes all current directories under `/home/mitchell/Projects/llvm-dev/worktrees/*` and `/home/mitchell/Projects/llvm-dev/builds/*` (plus `/home/mitchell/Projects/llvm-project`), compares them against `/home/mitchell/Projects/llvm-dev/cache/sccache/.basedirs.current`, and automatically restarts the `sccache` server if the list changed.
- `cmake/fast-dev.cmake` sets `LLVM_USE_RELATIVE_PATHS_IN_FILES=OFF` and `LLVM_USE_RELATIVE_PATHS_IN_DEBUG_INFO=OFF` so CMake does not inject worktree-depth-dependent `-ffile-prefix-map` flags that defeat `SCCACHE_BASEDIRS`.

## 2. Inspecting Cache Health

```bash
# View hit rate, cache size, and active Base directories
/home/mitchell/Projects/llvm-dev/bin/llvm-build stats

# Inspect the currently recorded basedirs file
cat /home/mitchell/Projects/llvm-dev/cache/sccache/.basedirs.current
```

Check these lines in `llvm-build stats`:
- `Cache hits (C/C++)` vs `Cache misses`
- `Non-cacheable compilations` (should be `0`; `CMAKE_DISABLE_PRECOMPILE_HEADERS=ON` is set in `fast-dev.cmake` because PCH is not cacheable by `sccache`)
- `Base directories` (must list `/home/mitchell/Projects/llvm-project/` and every active worktree and build dir)

## 3. Diagnosing Unexpected Cache Misses

To see why `sccache` missed on a specific translation unit, stop the daemon and compile a single object file with debug logging enabled:

```bash
/home/mitchell/Projects/llvm-dev/bin/sccache --stop-server
SCCACHE_LOG=debug SCCACHE_ERROR_LOG=/tmp/sccache-debug.log \
  /home/mitchell/Projects/llvm-dev/bin/llvm-build ninja lib/Support/CMakeFiles/LLVMSupport.dir/CommandLine.cpp.o
grep -E "Cache|hash|basedir|arguments" /tmp/sccache-debug.log | head -n 40
```

## 4. Minimal Test Dependency Groups (`llvm-build`)

Standard LLVM CMake `check-*` targets compile 80+ unrelated tools and unit tests. `llvm-build test <tool>` and `llvm-build test-deps <tool>` build only the exact binaries required by `llvm-lit`:

- **Common lit utilities**: `FileCheck count not split-file llvm-config`
- **`llvm-mca`**: `llvm-mca` + common lit utilities
- **`llc`**: `llc opt llvm-mc llvm-objdump llvm-readobj llvm-readelf llvm-dwarfdump llvm-as llvm-profdata yaml2obj` + common lit utilities
- **`clang-tidy`**: `clang-tidy clang clang-resource-headers CTTestTidyModule` + common lit utilities (`clang` and `clang-resource-headers` are required because `clang-tools-extra/test/lit.cfg.py` invokes `clang` and loads `CTTestTidyModule`)

Use `/home/mitchell/Projects/llvm-dev/bin/llvm-build count` to run `ninja -n` and see how many build steps remain for each target group without compiling anything.
