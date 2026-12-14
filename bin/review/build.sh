#!/usr/bin/env bash
# Runs only inside bubblewrap. Source and tool directories are read-only.
set -euo pipefail
src=$1
build=$2
driver=(llvm-build -s "$src" -b "$build")
echo '==> configure'
"${driver[@]}" configure
echo '==> build'
"${driver[@]}" test-deps clang-tidy -j 10
sccache --show-stats
echo '==> lit'
python3 "$build/bin/llvm-lit" -sv -j 8 "$src/clang-tools-extra/test/clang-tidy"
