# /home/mitchell/Projects/llvm-dev/cmake/fast-dev.cmake
# Fast local development CMake cache for LLVM (clang-tidy, llc, llvm-mca; X86 & RISCV)
# Usage:
#   cmake -G Ninja -S /path/to/llvm-project/llvm -B /path/to/build \
#     -C /home/mitchell/Projects/llvm-dev/cmake/fast-dev.cmake

# 1. Projects & Targets (strictly scoped to what is needed)
set(LLVM_ENABLE_PROJECTS "clang;clang-tools-extra" CACHE STRING "Enabled subprojects")
set(LLVM_ENABLE_RUNTIMES "" CACHE STRING "Disabled runtimes for fast tool builds")
set(LLVM_TARGETS_TO_BUILD "X86;RISCV" CACHE STRING "Only build X86 and RISCV backends")
set(LLVM_EXPERIMENTAL_TARGETS_TO_BUILD "" CACHE STRING "No experimental targets")

# Prevent Clang from implicitly enabling ClangIR -> MLIR (new in LLVM main)
set(CLANG_ENABLE_CIR OFF CACHE BOOL "Disable ClangIR to avoid pulling in MLIR")

# Disable clangd & unneeded clang components since we only work on clang-tidy, llc, llvm-mca
set(CLANG_ENABLE_CLANGD OFF CACHE BOOL "Disable clangd build targets")
set(CLANG_ENABLE_OBJC_REWRITER OFF CACHE BOOL "Disable Objective-C rewriter")
set(CLANG_ENABLE_STATIC_ANALYZER ON CACHE BOOL "Keep static analyzer (required by clang-tidy)")
set(CLANG_TIDY_ENABLE_STATIC_ANALYZER ON CACHE BOOL "Keep static analyzer in clang-tidy")
set(CLANG_PLUGIN_SUPPORT ON CACHE BOOL "Keep plugin support (required by CTTestTidyModule in clang-tidy tests)")

# 2. Build Type: Release + Assertions (fast compile, tiny links, full invariant checking)
if(NOT DEFINED CMAKE_BUILD_TYPE OR CMAKE_BUILD_TYPE STREQUAL "")
  set(CMAKE_BUILD_TYPE "Release" CACHE STRING "Build type")
endif()
set(LLVM_ENABLE_ASSERTIONS ON CACHE BOOL "Enable assertions in Release build")
set(LLVM_ENABLE_EXPENSIVE_CHECKS OFF CACHE BOOL "Disable expensive checks by default")

# TableGen optimization:
# - In Debug builds, LLVM_OPTIMIZED_TABLEGEN=ON is mandatory (compiles native -O3 tblgen).
# - In Release+Asserts builds, tblgen is already compiled at -O3; setting LLVM_OPTIMIZED_TABLEGEN=ON
#   triggers a nested NATIVE/ CMake configure and compiles LLVMSupport/TableGen twice.
if(CMAKE_BUILD_TYPE STREQUAL "Debug")
  set(LLVM_OPTIMIZED_TABLEGEN ON CACHE BOOL "Build optimized TableGen in Debug mode")
  set(LLVM_USE_SPLIT_DWARF ON CACHE BOOL "Split DWARF (.dwo) to speed up debug linking")
else()
  set(LLVM_OPTIMIZED_TABLEGEN OFF CACHE BOOL "Avoid duplicate NATIVE sub-configure in Release+Asserts")
endif()

# 3. Compiler Launcher (prefer sccache, fallback to ccache)
get_filename_component(_FAST_DEV_ROOT "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)
find_program(_FAST_DEV_SCCACHE sccache PATHS "${_FAST_DEV_ROOT}/bin" "/home/mitchell/Projects/llvm-dev/bin" ENV PATH)
find_program(_FAST_DEV_CCACHE ccache PATHS "${_FAST_DEV_ROOT}/bin" "/home/mitchell/Projects/llvm-dev/bin" ENV PATH)
if(_FAST_DEV_SCCACHE)
  set(CMAKE_C_COMPILER_LAUNCHER "${_FAST_DEV_SCCACHE}" CACHE FILEPATH "C compiler launcher")
  set(CMAKE_CXX_COMPILER_LAUNCHER "${_FAST_DEV_SCCACHE}" CACHE FILEPATH "CXX compiler launcher")
  # sccache does not reliably support precompiled headers
  set(CMAKE_DISABLE_PRECOMPILE_HEADERS ON CACHE BOOL "Disable PCH with sccache")
elseif(_FAST_DEV_CCACHE)
  set(CMAKE_C_COMPILER_LAUNCHER "${_FAST_DEV_CCACHE}" CACHE FILEPATH "C compiler launcher")
  set(CMAKE_CXX_COMPILER_LAUNCHER "${_FAST_DEV_CCACHE}" CACHE FILEPATH "CXX compiler launcher")
endif()

# 4. Fast Linker auto-detection (prefer mold, then lld, then gold)
if(NOT DEFINED LLVM_USE_LINKER)
  find_program(_FAST_DEV_MOLD mold)
  find_program(_FAST_DEV_LLD ld.lld)
  find_program(_FAST_DEV_GOLD ld.gold)
  if(_FAST_DEV_MOLD)
    set(LLVM_USE_LINKER "mold" CACHE STRING "Use mold linker")
  elseif(_FAST_DEV_LLD)
    set(LLVM_USE_LINKER "lld" CACHE STRING "Use lld linker")
  elseif(_FAST_DEV_GOLD)
    set(LLVM_USE_LINKER "gold" CACHE STRING "Use gold linker fallback until mold/lld installed")
  endif()
endif()

# 5. Ninja Job Pools (tuned for Intel Core 7 250H: 14 cores / 20 threads, 30 GiB RAM)
set(LLVM_PARALLEL_COMPILE_JOBS "20" CACHE STRING "Max parallel compile jobs")
set(LLVM_PARALLEL_LINK_JOBS "4" CACHE STRING "Max parallel link jobs to avoid RAM exhaustion")
set(LLVM_PARALLEL_TABLEGEN_JOBS "8" CACHE STRING "Max parallel TableGen jobs")

# 6. Cache-friendliness & Relink Prevention across Git commits/worktrees
# Critical: prevents git commit/rebase from regenerating VCSRevision.h and relinking all binaries
set(LLVM_APPEND_VC_REV OFF CACHE BOOL "Do not embed git revision SHA into VCSRevision.h")

# Note: Keep LLVM_USE_RELATIVE_PATHS_IN_FILES OFF when using SCCACHE_BASEDIRS across worktrees,
# because LLVM_USE_RELATIVE_PATHS_IN_FILES injects -ffile-prefix-map=${CMAKE_BINARY_DIR}=... with
# worktree-specific relative depth into the compiler command line. SCCACHE_BASEDIRS normalizes
# absolute paths directly.
set(LLVM_USE_RELATIVE_PATHS_IN_FILES OFF CACHE BOOL "Let SCCACHE_BASEDIRS handle path normalization")
set(LLVM_USE_RELATIVE_PATHS_IN_DEBUG_INFO OFF CACHE BOOL "Let SCCACHE_BASEDIRS handle path normalization")

# 7. Strip unneeded build graph targets & optional dependencies to speed up CMake & Ninja
set(LLVM_INCLUDE_EXAMPLES OFF CACHE BOOL "Exclude LLVM examples from build graph")
set(CLANG_INCLUDE_EXAMPLES OFF CACHE BOOL "Exclude Clang examples from build graph")
set(LLVM_INCLUDE_BENCHMARKS OFF CACHE BOOL "Exclude benchmarks from build graph")
set(LLVM_BUILD_BENCHMARKS OFF CACHE BOOL "Do not build benchmarks")
set(LLVM_INCLUDE_DOCS OFF CACHE BOOL "Exclude docs from build graph")
set(CLANG_INCLUDE_DOCS OFF CACHE BOOL "Exclude Clang docs from build graph")
set(CLANG_TOOLS_EXTRA_INCLUDE_DOCS OFF CACHE BOOL "Exclude clang-tools-extra docs")
set(LLVM_ENABLE_BINDINGS OFF CACHE BOOL "Disable OCaml/C# bindings")
set(LLVM_ENABLE_OCAMLDOC OFF CACHE BOOL "Disable OCaml docs")
set(LLVM_INCLUDE_RUNTIMES OFF CACHE BOOL "Exclude runtimes targets")
set(LLVM_BUILD_RUNTIMES OFF CACHE BOOL "Do not build runtimes")

# Keep LLVM_INCLUDE_TESTS=ON and LLVM_INCLUDE_UTILS=ON so lit configs and FileCheck/not/count exist,
# but set LLVM_BUILD_TESTS=OFF so default 'all' doesn't compile all unit tests.
set(LLVM_INCLUDE_TESTS ON CACHE BOOL "Generate lit test targets and site configs")
set(LLVM_BUILD_TESTS OFF CACHE BOOL "Do not build unit tests by default")
set(LLVM_INCLUDE_UTILS ON CACHE BOOL "Include test utilities (FileCheck, count, not, split-file)")
set(LLVM_BUILD_UTILS OFF CACHE BOOL "Only build utils when explicitly requested")

# Optional system libraries: keep ZLIB and ZSTD (some ELF/compressed-section lit tests use them),
# disable optional heavy/unused external integrations.
set(LLVM_ENABLE_Z3_SOLVER OFF CACHE BOOL "Disable Z3 solver")
set(LLVM_ENABLE_LIBXML2 OFF CACHE STRING "Disable libxml2")
set(CLANG_ENABLE_LIBXML2 OFF CACHE BOOL "Disable libxml2 in clang")
set(LLVM_ENABLE_LIBEDIT OFF CACHE STRING "Disable libedit")
set(LLVM_ENABLE_LIBPFM OFF CACHE BOOL "Disable libpfm")
set(LLVM_ENABLE_CURL OFF CACHE STRING "Disable libcurl")
set(LLVM_ENABLE_HTTPLIB OFF CACHE STRING "Disable cpp-httplib")
set(LLVM_ENABLE_FFI OFF CACHE BOOL "Disable libffi")
set(LLVM_ENABLE_TELEMETRY OFF CACHE BOOL "Disable telemetry library")

# Generate compile_commands.json for editor/LSP integration
set(CMAKE_EXPORT_COMPILE_COMMANDS ON CACHE BOOL "Export compile_commands.json")
