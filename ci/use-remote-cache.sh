#!/usr/bin/env bash
# /home/mitchell/Projects/llvm-dev/ci/use-remote-cache.sh
# Source this file (source /home/mitchell/Projects/llvm-dev/ci/use-remote-cache.sh) if you choose
# to connect your local sccache to a Cloudflare R2 / S3 remote cache warmed by CI.
#
# By default, local sccache uses fast local NVMe disk (/home/mitchell/Projects/llvm-dev/cache/sccache),
# which is recommended for a single developer machine.

_USE_REMOTE_CACHE_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]:-$0}")")"
_LLVM_DEV_ROOT="${LLVM_DEV_ROOT:-$(readlink -f "${_USE_REMOTE_CACHE_DIR}/..")}"

export SCCACHE_BUCKET="${SCCACHE_BUCKET:-llvm-sccache}"
export SCCACHE_REGION="auto"
export SCCACHE_ENDPOINT="https://${CF_ACCOUNT_ID:-YOUR_CF_ACCOUNT_ID}.r2.cloudflarestorage.com"
export SCCACHE_S3_KEY_PREFIX="llvm-x86-riscv-v1/"
export SCCACHE_S3_USE_SSL="true"

# Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY for read/write,
# or set SCCACHE_S3_NO_CREDENTIALS=true if the R2 bucket is configured for public read.
if [[ -z "${AWS_ACCESS_KEY_ID:-}" ]]; then
  export SCCACHE_S3_NO_CREDENTIALS="true"
fi

echo "Configured environment for remote R2 sccache (${SCCACHE_ENDPOINT} / ${SCCACHE_BUCKET})."
echo "Restarting sccache daemon to apply storage backend..."
"${_LLVM_DEV_ROOT}/bin/sccache" --stop-server >/dev/null 2>&1 || true
"${_LLVM_DEV_ROOT}/bin/sccache" --start-server
