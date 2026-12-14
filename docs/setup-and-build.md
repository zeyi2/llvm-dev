# Setup, Build, and Lit Tests

Fast out-of-tree LLVM build setup for **`clang-tidy`**, **`llc`**, and **`llvm-mca`** (targeting **X86** and **RISCV**) on Arch Linux (`x86_64`).

---

## System Specs & One-Time Setup

### Hardware & Toolchain
* **CPU**: Intel Core 7 250H (14 physical cores, 20 threads)
* **RAM**: 30 GiB RAM + 7.7 GiB Swap
* **Disk**: `/home` on NVMe (`741 GiB` total)
* **Bundled in `/home/mitchell/Projects/llvm-dev/bin`**: `ninja 1.13.2`, `sccache 0.20.0`

### 1. Install Arch Linux Packages
```bash
sudo pacman -S --needed clang lld mold ninja sccache ccache
```
* **`clang` / `clang++`** compiles C++ templates in LLVM/Clang ~20–30% faster than GCC and uses less RAM per compile job.
* **`mold`** (and **`lld`**) links large LLVM binaries 10–30x faster than GNU `ld` and 3–5x faster than `ld.gold`.
* Until `clang` and `mold` are installed, `cmake/fast-dev.cmake` automatically falls back to `gcc`/`g++`, `ld.gold`, and the bundled `bin/{ninja,sccache}` binaries. Re-run `llvm-build configure` after installing to switch to them.

### 2. Shell Environment
Add to `~/.bashrc` or `~/.zshrc`:
```bash
export PATH="/home/mitchell/Projects/llvm-dev/bin:${PATH}"
export SCCACHE_DIR="/home/mitchell/Projects/llvm-dev/cache/sccache"
export SCCACHE_CACHE_SIZE="50G"
```

---

## Daily Build & Lit Test Workflow

### Configure Main Build Directory
```bash
llvm-build configure
```
Configures `/home/mitchell/Projects/llvm-dev/builds/main` from `/home/mitchell/Projects/llvm-project/llvm` using `cmake/fast-dev.cmake`.

### Build Only the 3 Tools
Never run bare `ninja` (which builds the default `all` target: **5,240 steps**). Build only what is needed:
```bash
llvm-build tools
# Equivalent to:
# ninja -C /home/mitchell/Projects/llvm-dev/builds/main clang-tidy llc llvm-mca
```
* **Step count**: **3,985 steps** (vs 5,240 for `all`, and vs 9,500+ if all targets and MLIR/ClangIR were enabled).

### Minimal Lit Test Targets
High-level CMake targets like `check-llvm-codegen-x86` or `check-clang-tools` pull in **80+ extra binaries** (`lli`, `dsymutil`, `llvm-exegesis`, `clang-doc`, `clang-query`, unit tests, etc.). `llvm-build test` builds only the exact dependencies for each tool and invokes `llvm-lit` directly.

#### `llvm-mca` (615 steps)
```bash
llvm-build test-deps llvm-mca
# Builds: llvm-mca FileCheck count not split-file llvm-config

llvm-build test llvm-mca
# Single directory:
/home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
  /home/mitchell/Projects/llvm-project/llvm/test/tools/llvm-mca/RISCV
```

#### `llc` — X86 & RISCV CodeGen (2,093 steps)
```bash
llvm-build test-deps llc
# Builds: llc FileCheck count not split-file llvm-config opt llvm-mc
#         llvm-objdump llvm-readobj llvm-readelf llvm-dwarfdump llvm-as
#         llvm-profdata yaml2obj

llvm-build test llc        # X86 + RISCV
llvm-build test llc-riscv  # RISCV only
llvm-build test llc-x86    # X86 only

# Single test file:
/home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
  /home/mitchell/Projects/llvm-project/llvm/test/CodeGen/RISCV/alu32.ll
```
*(Pure `.ll -> llc -> FileCheck` tests need even fewer targets: `llvm-build ninja llc FileCheck count not split-file`, 1,863 steps.)*

#### `clang-tidy` (4,128 steps)
`clang-tools-extra/test/lit.cfg.py` invokes `clang`, requires `clang-resource-headers`, and loads `CTTestTidyModule`.
```bash
llvm-build test-deps clang-tidy
# Builds: clang-tidy clang clang-resource-headers CTTestTidyModule
#         FileCheck count not split-file llvm-config

llvm-build test clang-tidy

# Single checker test:
/home/mitchell/Projects/llvm-dev/builds/main/bin/llvm-lit -sv \
  /home/mitchell/Projects/llvm-project/clang-tools-extra/test/clang-tidy/checkers/bugprone/use-after-move.cpp
```
