#!/usr/bin/env python3
"""Shared PreToolUse / tool.call guard for Antigravity (agy), Factory Droid (droid), and Amp (amp).

Enforces invariants:
1. /home/mitchell/Projects/llvm-project stays a clean, read-only main checkout
   (no file edits, no mutating git ops, no bare cmake/ninja, no raw git worktree add).
2. New worktrees must be created via /home/mitchell/Projects/llvm-dev/bin/wt new <name>
   based on refs/llvm-dev/warm-base (never upstream/main or an unwarmed ref).
3. When LLVM_WT_SYNC_WORKTREE is set (during automated wt-sync conflict resolution),
   also blocks git push/remote, modifying refs/wt-sync-{stash,backup}/*, and editing
   other worktrees outside LLVM_WT_SYNC_WORKTREE.
"""

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

MAIN_REPO = Path(
    os.environ.get("LLVM_MAIN_REPO", "/home/mitchell/Projects/llvm-project")
).resolve()
LLVM_DEV_ROOT = Path(
    os.environ.get("LLVM_DEV_ROOT", "/home/mitchell/Projects/llvm-dev")
).resolve()
BUILDS_ROOT = (LLVM_DEV_ROOT / "builds").resolve()
WORKTREES_ROOT = (LLVM_DEV_ROOT / "worktrees").resolve()
WT_SYNC_WORKTREE: Optional[Path] = (
    Path(os.environ["LLVM_WT_SYNC_WORKTREE"]).resolve()
    if os.environ.get("LLVM_WT_SYNC_WORKTREE")
    else None
)
WARM_BASE_REF = os.environ.get("LLVM_WARM_BASE_REF", "refs/llvm-dev/warm-base")
WT_BIN = str(LLVM_DEV_ROOT / "bin" / "wt")
LLVM_BUILD_BIN = str(LLVM_DEV_ROOT / "bin" / "llvm-build")

WRITE_TOOL_NAMES = {
    # Antigravity
    "write_file",
    "edit_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
    "apply_patch",
    "delete_file",
    "move_file",
    # Factory Droid / Claude-style
    "create",
    "edit",
    "multiedit",
    "applypatch",
    "write",
    "notebookedit",
    "delete",
    # Amp
    "create_file",
    "mac_write_file",
}

SHELL_TOOL_NAMES = {
    "run_command",
    "execute",
    "bash",
    "shell",
    "run_shell_command",
    "shell_command",
    "mac_shell",
}

PATH_ARG_KEYS = (
    "Path",
    "path",
    "file_path",
    "filePath",
    "TargetFile",
    "target_file",
    "destination",
    "dest",
    "source",
    "src",
    "old_path",
    "new_path",
    "filename",
    "file",
)

MUTATING_GIT_SUBCOMMANDS = {
    "checkout",
    "switch",
    "restore",
    "reset",
    "clean",
    "pull",
    "merge",
    "rebase",
    "cherry-pick",
    "commit",
    "am",
    "apply",
    "stash",
    "revert",
    "bisect",
    "submodule",
    "push",
    "fetch",
}

# Git flags that consume a following argument before the subcommand
GIT_VALUE_FLAGS = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--super-prefix",
    "--config-env",
}


def resolve_path(raw: str, base_dir: Path) -> Optional[Path]:
    if not raw or not isinstance(raw, str):
        return None
    expanded = os.path.expanduser(raw.strip())
    if not expanded:
        return None
    p = Path(expanded)
    if not p.is_absolute():
        p = base_dir / p
    try:
        return p.resolve(strict=False)
    except Exception:
        return Path(os.path.normpath(str(p)))


def is_in_dir(path: Optional[Path], root: Path) -> bool:
    if path is None:
        return False
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def git_rev_parse(ref: str) -> Optional[str]:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(MAIN_REPO), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
        return out or None
    except Exception:
        return None


def short_sha(sha: Optional[str]) -> str:
    return sha[:12] if sha else "unknown"


def msg_no_edit_main_repo(detail: str) -> str:
    warm = short_sha(git_rev_parse(WARM_BASE_REF))
    return (
        f"BLOCKED by llvm-dev-guard: {detail}\n"
        f"{MAIN_REPO} must remain a clean, read-only main checkout to protect header mtimes and sccache hits.\n"
        f"Do NOT edit files, switch branches, pull/merge/fetch, or run raw cmake/ninja there.\n\n"
        f"What to do instead:\n"
        f"  1. Read the building-llvm-fast skill.\n"
        f"  2. List existing worktrees: {WT_BIN} list\n"
        f"  3. Create a new worktree from the sccache-warmed base ({WARM_BASE_REF} = {warm}) WITHOUT passing upstream/main:\n"
        f"       {WT_BIN} new <branch-name>\n"
        f"  4. Perform edits and git operations inside {LLVM_DEV_ROOT}/worktrees/<branch-name>/."
    )


def msg_use_warm_base(name: str, bad_ref: str, req_sha: Optional[str], warm_sha: Optional[str]) -> str:
    warm_s = short_sha(warm_sha)
    req_s = short_sha(req_sha) if req_sha else bad_ref
    return (
        f"BLOCKED by llvm-dev-guard: Do NOT create worktree '{name}' from '{bad_ref}' ({req_s}).\n"
        f"The sccache hot cache is warmed for {WARM_BASE_REF} ({warm_s}), NOT '{bad_ref}'.\n"
        f"Starting a worktree from upstream/main or any unwarmed commit causes thousands of cache misses.\n\n"
        f"Run instead (omit the base ref so 'wt new' uses warm-base automatically):\n"
        f"  {WT_BIN} new {name}"
    )


def extract_patch_paths(patch_text: str) -> List[str]:
    paths: List[str] = []
    for line in patch_text.splitlines():
        m = re.match(r"^\*\*\*\s+(?:Add|Update|Delete|Move to)\s+File:\s+(.+?)\s*$", line)
        if m:
            paths.append(m.group(1))
            continue
        m = re.match(r"^(?:\+\+\+|---)\s+[ab]/(.+?)\s*$", line)
        if m:
            paths.append(m.group(1))
            continue
        m = re.match(r"^(?:\+\+\+|---)\s+(/[^ \t]+)", line)
        if m:
            paths.append(m.group(1))
    return paths


def is_other_worktree(path: Optional[Path]) -> bool:
    if WT_SYNC_WORKTREE is None or path is None:
        return False
    return is_in_dir(path, WORKTREES_ROOT) and not is_in_dir(path, WT_SYNC_WORKTREE)


def check_forbidden_mutation_path(path: Optional[Path], detail: str) -> Optional[str]:
    if is_in_dir(path, MAIN_REPO):
        return msg_no_edit_main_repo(detail)
    if is_other_worktree(path):
        return (
            f"BLOCKED by llvm-dev-guard (wt-sync): {detail}\n"
            f"During wt-sync conflict resolution, you may ONLY modify {WT_SYNC_WORKTREE}."
        )
    return None


def check_write_tool(tool_name: str, args: Dict[str, Any], base_dir: Path) -> Optional[str]:
    candidates: List[str] = []
    for k in PATH_ARG_KEYS:
        v = args.get(k)
        if isinstance(v, str):
            candidates.append(v)

    modified_files = args.get("modified_files")
    if isinstance(modified_files, list):
        for item in modified_files:
            if isinstance(item, str):
                candidates.append(item)

    for patch_key in ("patch", "input", "diff", "patchText"):
        v = args.get(patch_key)
        if isinstance(v, str):
            candidates.extend(extract_patch_paths(v))

    for raw in candidates:
        resolved = resolve_path(raw, base_dir)
        reason = check_forbidden_mutation_path(
            resolved,
            f"Direct file modification via '{tool_name}' targeting '{resolved}' is forbidden.",
        )
        if reason:
            return reason
    return None


def split_shell_segments(command: str) -> List[str]:
    """Split a shell command string on top-level ;, &&, ||, |, newline."""
    segments: List[str] = []
    buf: List[str] = []
    in_single = False
    in_double = False
    escaped = False
    i = 0
    n = len(command)

    while i < n:
        ch = command[i]
        if escaped:
            buf.append(ch)
            escaped = False
            i += 1
            continue
        if ch == "\\" and not in_single:
            buf.append(ch)
            escaped = True
            i += 1
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            buf.append(ch)
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            buf.append(ch)
            i += 1
            continue

        if not in_single and not in_double:
            if ch in (";", "\n"):
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = []
                i += 1
                continue
            if ch == "&" and i + 1 < n and command[i + 1] == "&":
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = []
                i += 2
                continue
            if ch == "|":
                seg = "".join(buf).strip()
                if seg:
                    segments.append(seg)
                buf = []
                i += 2 if (i + 1 < n and command[i + 1] == "|") else 1
                continue

        buf.append(ch)
        i += 1

    seg = "".join(buf).strip()
    if seg:
        segments.append(seg)
    return segments


def strip_env_wrappers(tokens: List[str]) -> List[str]:
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("env", "command", "time", "nice", "nohup", "sudo"):
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                i += 1
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok):
            i += 1
            continue
        break
    return tokens[i:]


def check_redirections(segment: str, cur_dir: Path) -> Optional[str]:
    # Strip quoted strings so > inside quotes isn't misread as a redirection
    unquoted = re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", " ", segment)
    for m in re.finditer(r"(?:^|[\s])(?:\d*>>?|&>>?)\s*([^\s;&|<>]+)", unquoted):
        target = m.group(1)
        if target.startswith("&"):
            continue
        resolved = resolve_path(target, cur_dir)
        reason = check_forbidden_mutation_path(
            resolved, f"Shell redirection into '{resolved}' is forbidden."
        )
        if reason:
            return reason
    return None


def check_wt_command(tokens: List[str]) -> Optional[str]:
    if len(tokens) < 2:
        return None
    sub = tokens[1]
    if sub != "new":
        return None

    args = tokens[2:]
    if "--allow-cold-base" in args:
        return (
            f"BLOCKED by llvm-dev-guard: Agents must not pass '--allow-cold-base' to 'wt new'.\n"
            f"Always create worktrees from the sccache-warmed base ({WARM_BASE_REF}) by omitting the base ref:\n"
            f"  {WT_BIN} new <branch-name>"
        )

    positional: List[str] = []
    for a in args:
        if a.startswith("-"):
            continue
        positional.append(a)

    if len(positional) >= 2:
        name = positional[0]
        ref = positional[1]
        warm_sha = git_rev_parse(WARM_BASE_REF)
        req_sha = git_rev_parse(ref)

        # Always forbid upstream/* / origin/* / FETCH_HEAD habits even if temporarily equal
        if re.match(r"^(?:upstream|origin)/", ref) or ref == "FETCH_HEAD":
            return msg_use_warm_base(name, ref, req_sha, warm_sha)

        # If warm-base exists, forbid any ref that does not resolve to warm-base
        if warm_sha and req_sha != warm_sha:
            return msg_use_warm_base(name, ref, req_sha, warm_sha)

    return None


def check_git_command(tokens: List[str], cur_dir: Path) -> Optional[str]:
    target_dirs: List[Path] = []
    i = 1
    subcmd: Optional[str] = None
    subargs: List[str] = []

    while i < len(tokens):
        tok = tokens[i]
        if tok == "-C" and i + 1 < len(tokens):
            p = resolve_path(tokens[i + 1], cur_dir)
            if p:
                target_dirs.append(p)
            i += 2
            continue
        if tok.startswith("-C") and len(tok) > 2:
            p = resolve_path(tok[2:], cur_dir)
            if p:
                target_dirs.append(p)
            i += 1
            continue
        if tok in ("--git-dir", "--work-tree") and i + 1 < len(tokens):
            p = resolve_path(tokens[i + 1], cur_dir)
            if p:
                target_dirs.append(p)
            i += 2
            continue
        if tok.startswith("--git-dir=") or tok.startswith("--work-tree="):
            p = resolve_path(tok.split("=", 1)[1], cur_dir)
            if p:
                target_dirs.append(p)
            i += 1
            continue
        if tok in GIT_VALUE_FLAGS and i + 1 < len(tokens):
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        subcmd = tok
        subargs = tokens[i + 1 :]
        break

    effective_dir = target_dirs[-1] if target_dirs else cur_dir
    targets_main = is_in_dir(effective_dir, MAIN_REPO) or any(
        is_in_dir(d, MAIN_REPO) for d in target_dirs
    )

    if not subcmd:
        return None

    # Block raw `git worktree add` regardless of whether run from MAIN_REPO or a worktree
    # (git worktree add creates worktrees inside the shared repo without wt/sccache/warm-base)
    if subcmd == "worktree" and subargs and subargs[0] == "add":
        if targets_main or is_in_dir(effective_dir, LLVM_DEV_ROOT / "worktrees"):
            return (
                f"BLOCKED by llvm-dev-guard: Do not run raw 'git worktree add' for LLVM.\n"
                f"Always use '{WT_BIN} new <branch-name>' (without upstream/main) so the worktree is based on "
                f"{WARM_BASE_REF}, gets a paired build directory, and updates SCCACHE_BASEDIRS."
            )

    if targets_main and subcmd in MUTATING_GIT_SUBCOMMANDS:
        return msg_no_edit_main_repo(
            f"Mutating git command 'git {subcmd}' targeting {MAIN_REPO} is forbidden."
        )

    # Extra confinement during automated wt-sync conflict resolution
    if WT_SYNC_WORKTREE is not None:
        if subcmd in ("push", "remote", "send-email"):
            return (
                f"BLOCKED by llvm-dev-guard (wt-sync): 'git {subcmd}' is forbidden during automated conflict resolution."
            )
        if any("refs/wt-sync-stash" in a or "refs/wt-sync-backup" in a for a in subargs):
            return (
                "BLOCKED by llvm-dev-guard (wt-sync): Modifying or accessing refs/wt-sync-stash/* or "
                "refs/wt-sync-backup/* via git is forbidden."
            )
        targets_other_wt = is_other_worktree(effective_dir) or any(
            is_other_worktree(d) for d in target_dirs
        )
        if targets_other_wt and subcmd in MUTATING_GIT_SUBCOMMANDS:
            return (
                f"BLOCKED by llvm-dev-guard (wt-sync): Mutating 'git {subcmd}' outside {WT_SYNC_WORKTREE} is forbidden."
            )

    return None


def check_build_command(prog: str, tokens: List[str], cur_dir: Path) -> Optional[str]:
    if prog == "cmake":
        if is_in_dir(cur_dir, MAIN_REPO) or is_in_dir(cur_dir, BUILDS_ROOT):
            return (
                f"BLOCKED by llvm-dev-guard: Never run plain 'cmake' in {cur_dir}.\n"
                f"Use '{WT_BIN} new <branch>' / '{WT_BIN} configure <branch>' or '{LLVM_BUILD_BIN} configure'."
            )
        for tok in tokens[1:]:
            val = tok.split("=", 1)[1] if tok.startswith(("-S=", "-B=")) else tok
            if val.startswith(("-S", "-B")) and len(val) > 2:
                val = val[2:]
            p = resolve_path(val, cur_dir)
            if is_in_dir(p, MAIN_REPO) or is_in_dir(p, BUILDS_ROOT):
                return (
                    f"BLOCKED by llvm-dev-guard: Never run plain 'cmake' targeting {p}.\n"
                    f"Use '{WT_BIN} configure <branch>' or '{LLVM_BUILD_BIN} configure'."
                )
        return None

    if prog in ("ninja", "make"):
        if is_in_dir(cur_dir, MAIN_REPO) or is_in_dir(cur_dir, BUILDS_ROOT):
            return (
                f"BLOCKED by llvm-dev-guard: Never run bare '{prog}' directly in {cur_dir} "
                f"(it bypasses SCCACHE_BASEDIRS or risks a full 'all' build).\n"
                f"Use '{WT_BIN} build <branch> [targets]' or '{LLVM_BUILD_BIN} tools|ninja <targets>'."
            )
        i = 1
        while i < len(tokens):
            tok = tokens[i]
            cand = None
            if tok == "-C" and i + 1 < len(tokens):
                cand = tokens[i + 1]
                i += 2
            elif tok.startswith("-C") and len(tok) > 2:
                cand = tok[2:]
                i += 1
            else:
                i += 1
                continue
            p = resolve_path(cand, cur_dir)
            if is_in_dir(p, MAIN_REPO) or is_in_dir(p, BUILDS_ROOT):
                return (
                    f"BLOCKED by llvm-dev-guard: Never run bare '{prog} -C {cand}' directly.\n"
                    f"Use '{WT_BIN} build <branch> [targets]' or '{LLVM_BUILD_BIN} tools|ninja <targets>'."
                )
    return None


def check_fs_mutation_command(prog: str, tokens: List[str], cur_dir: Path) -> Optional[str]:
    args = tokens[1:]
    non_flag_args = [a for a in args if not a.startswith("-")]

    if prog in ("rm", "rmdir", "touch", "mkdir", "chmod", "chown", "truncate", "tee"):
        for a in non_flag_args:
            p = resolve_path(a, cur_dir)
            reason = check_forbidden_mutation_path(
                p, f"Filesystem mutation '{prog}' targeting '{p}' is forbidden."
            )
            if reason:
                return reason
        return None

    if prog == "mv":
        for a in non_flag_args:
            p = resolve_path(a, cur_dir)
            reason = check_forbidden_mutation_path(
                p, f"Moving files into/out of '{p}' via 'mv' is forbidden."
            )
            if reason:
                return reason
        return None

    if prog in ("cp", "ln"):
        # Check -t <target_dir> or last positional arg (destination)
        for idx, tok in enumerate(args):
            if tok in ("-t", "--target-directory") and idx + 1 < len(args):
                p = resolve_path(args[idx + 1], cur_dir)
                reason = check_forbidden_mutation_path(
                    p, f"Writing into '{p}' via '{prog}' is forbidden."
                )
                if reason:
                    return reason
            elif tok.startswith("--target-directory="):
                p = resolve_path(tok.split("=", 1)[1], cur_dir)
                reason = check_forbidden_mutation_path(
                    p, f"Writing into '{p}' via '{prog}' is forbidden."
                )
                if reason:
                    return reason
        if len(non_flag_args) >= 2:
            dest = resolve_path(non_flag_args[-1], cur_dir)
            reason = check_forbidden_mutation_path(
                dest, f"Writing into '{dest}' via '{prog}' is forbidden."
            )
            if reason:
                return reason
        return None

    if prog == "sed":
        has_inplace = any(
            a == "-i" or a.startswith("-i") or a == "--in-place" or a.startswith("--in-place=")
            for a in args
            if a.startswith("-")
        )
        if has_inplace:
            for a in non_flag_args:
                p = resolve_path(a, cur_dir)
                reason = check_forbidden_mutation_path(
                    p, f"In-place 'sed -i' editing '{p}' is forbidden."
                )
                if reason:
                    return reason
        return None

    if prog == "perl":
        has_inplace = any(re.match(r"^-[A-Za-z]*i", a) for a in args if a.startswith("-"))
        if has_inplace:
            for a in non_flag_args:
                p = resolve_path(a, cur_dir)
                reason = check_forbidden_mutation_path(
                    p, f"In-place 'perl -i' editing '{p}' is forbidden."
                )
                if reason:
                    return reason
        return None

    if prog == "patch":
        target_dir = cur_dir
        for idx, tok in enumerate(args):
            if tok == "-d" and idx + 1 < len(args):
                p = resolve_path(args[idx + 1], cur_dir)
                if p:
                    target_dir = p
        reason = check_forbidden_mutation_path(
            target_dir, f"Applying 'patch' in '{target_dir}' is forbidden."
        )
        if reason:
            return reason
        for a in non_flag_args:
            p = resolve_path(a, cur_dir)
            reason = check_forbidden_mutation_path(
                p, f"Applying 'patch' targeting '{p}' is forbidden."
            )
            if reason:
                return reason
        return None

    return None


def check_shell_command(command: str, base_dir: Path) -> Optional[str]:
    if not command or not isinstance(command, str):
        return None

    cur_dir = base_dir
    for seg in split_shell_segments(command):
        # Always check redirections in the raw segment first
        reason = check_redirections(seg, cur_dir)
        if reason:
            return reason

        # Strip simple redirections before shlex parsing
        try:
            tokens = shlex.split(seg, posix=True)
        except ValueError:
            tokens = seg.split()

        tokens = strip_env_wrappers(tokens)
        if not tokens:
            continue

        prog_raw = tokens[0]
        prog = os.path.basename(prog_raw)

        # Track cd / pushd for subsequent segments in compound commands
        if prog in ("cd", "pushd"):
            if len(tokens) >= 2 and tokens[1] != "-":
                nxt = resolve_path(tokens[1], cur_dir)
                if nxt:
                    cur_dir = nxt
            elif len(tokens) == 1:
                cur_dir = Path.home()
            continue

        # Allow official llvm-build wrapper directly
        if prog == "llvm-build" or prog_raw == LLVM_BUILD_BIN:
            continue

        # Check wt wrapper rules (specifically `wt new` warm-base enforcement)
        if prog == "wt" or prog_raw == WT_BIN:
            reason = check_wt_command(tokens)
            if reason:
                return reason
            continue

        # Check git rules
        if prog == "git":
            reason = check_git_command(tokens, cur_dir)
            if reason:
                return reason
            continue

        # Check direct cmake / ninja / make rules
        if prog in ("cmake", "ninja", "make"):
            reason = check_build_command(prog, tokens, cur_dir)
            if reason:
                return reason
            continue

        # Check direct filesystem mutations inside MAIN_REPO
        reason = check_fs_mutation_command(prog, tokens, cur_dir)
        if reason:
            return reason

    return None


def respond_allow(harness: str) -> None:
    if harness == "agy":
        print(json.dumps({"decision": "allow"}))
    sys.exit(0)


def respond_deny(harness: str, reason: str) -> None:
    if harness == "agy":
        print(json.dumps({"decision": "deny", "reason": reason}))
        sys.exit(0)
    else:
        # Factory Droid PreToolUse JSON deny contract
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": reason,
                    }
                }
            )
        )
        sys.exit(0)


def main() -> None:
    try:
        raw_input = sys.stdin.read()
        payload = json.loads(raw_input) if raw_input.strip() else {}
    except Exception:
        # Fail open on malformed stdin
        sys.exit(0)

    # Detect harness protocol: Antigravity uses `toolCall`, Droid uses `tool_name`/`tool_input`
    if isinstance(payload.get("toolCall"), dict):
        harness = "agy"
        tool_call = payload["toolCall"]
        tool_name = str(tool_call.get("name", ""))
        args = tool_call.get("args") or {}
    else:
        harness = "droid"
        tool_name = str(payload.get("tool_name") or payload.get("toolName") or "")
        args = payload.get("tool_input") or payload.get("toolInput") or {}

    if not isinstance(args, dict):
        args = {}

    cwd_raw = (
        args.get("Cwd")
        or args.get("cwd")
        or args.get("workdir")
        or payload.get("cwd")
        or os.getcwd()
    )
    base_dir = Path(os.path.expanduser(str(cwd_raw))).resolve(strict=False)
    norm_tool = tool_name.lower().strip()

    reason: Optional[str] = None
    if norm_tool in SHELL_TOOL_NAMES:
        cmd_str = args.get("CommandLine") or args.get("command") or args.get("cmd") or ""
        reason = check_shell_command(str(cmd_str), base_dir)
    if reason is None and (norm_tool in WRITE_TOOL_NAMES or isinstance(args.get("modified_files"), list)):
        reason = check_write_tool(tool_name, args, base_dir)

    if reason:
        respond_deny(harness, reason)
    else:
        respond_allow(harness)


if __name__ == "__main__":
    main()
