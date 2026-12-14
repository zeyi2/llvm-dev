#!/usr/bin/env python3
"""Audit migrated clang-tidy Markdown check docs against LLVM MyST rules
and recurring EugeneZelenko / vbvictor review feedback.
"""

from __future__ import annotations

import argparse
import html.parser
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple


@dataclass
class Finding:
    path: Path
    line: int
    severity: str  # "ERROR" or "WARN"
    code: str
    message: str


DIRECTIVE_RE = re.compile(r"^([`~]{3,}|:{3,})\{([^}\s]+)\}(.*)$")
FENCE_OPEN_RE = re.compile(r"^([`~]{3,})(.*)$")
TARGET_LABEL_RE = re.compile(r"^\(([A-Za-z0-9_.:-]+)\)=\s*$")
OPTION_DEF_MD_RE = re.compile(r"^(?:[`~]{3,}|:{3,})\{option\}\s+([^\s]+)", re.M)
OPTION_DEF_RST_RE = re.compile(r"^\.\.\s+option::\s+([^\s]+)", re.M)


def build_global_option_index(repo: Path) -> Dict[str, Set[str]]:
    """Map option names to the set of module/check IDs defining them."""
    checks_root = repo / "clang-tools-extra" / "docs" / "clang-tidy" / "checks"
    index: Dict[str, Set[str]] = defaultdict(set)
    if not checks_root.is_dir():
        return index
    for ext in ("*.md", "*.rst"):
        for path in checks_root.glob(f"*/*{ext[1:]}"):
            check_id = f"{path.parent.name}/{path.stem}"
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rx = OPTION_DEF_MD_RE if path.suffix == ".md" else OPTION_DEF_RST_RE
            for m in rx.finditer(text):
                index[m.group(1)].add(check_id)
    return index


def parse_frontmatter(lines: List[str]) -> Tuple[int, bool]:
    """Return (body_start_index, has_deflist_extension)."""
    if not lines or lines[0].strip() != "---":
        return 0, False
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            fm = "\n".join(lines[1:i])
            has_deflist = bool(re.search(r"^\s*-\s*deflist\b", fm, re.M))
            return i + 1, has_deflist
    return 0, False


def audit_markdown(
    path: Path, global_options: Dict[str, Set[str]]
) -> List[Finding]:
    findings: List[Finding] = []
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    module = path.parent.name
    check_id = f"{module}/{path.stem}"

    body_start, has_deflist = parse_frontmatter(lines)

    # Track consecutive blank lines
    blank_run = 0
    for idx, line in enumerate(lines, 1):
        if line.strip() == "":
            blank_run += 1
            if blank_run == 2:
                findings.append(
                    Finding(path, idx, "WARN", "extra-blank-line",
                            "Consecutive blank lines; collapse to a single blank line.")
                )
        else:
            blank_run = 0

    # Collect explicit labels, local options, reference definitions, and shortcut candidates across non-code lines
    explicit_labels: List[Tuple[int, str, Optional[str]]] = []
    local_options: Set[str] = {m.group(1) for m in OPTION_DEF_MD_RE.finditer(raw)}
    ref_defs: Dict[str, int] = {}
    shortcut_candidates: List[Tuple[int, str]] = []

    # Fence stack: list of dicts {char, len, kind, directive, start_line, has_inner_fence, option_name}
    stack: List[dict] = []
    in_code_block = False
    code_fence_char = ""
    code_fence_len = 0

    seen_h1 = False
    checked_first_prose = False

    for idx in range(body_start, len(lines)):
        lineno = idx + 1
        line = lines[idx]
        stripped = line.strip()

        # Check if closing an active code block
        if in_code_block:
            if (
                stripped
                and set(stripped) == {code_fence_char}
                and len(stripped) >= code_fence_len
            ):
                in_code_block = False
            continue

        # Check if closing an active directive container on top of stack
        if stack:
            top = stack[-1]
            if (
                stripped
                and set(stripped) == {top["char"]}
                and len(stripped) == top["len"]
            ):
                closed = stack.pop()
                if closed["directive"] == "option":
                    if closed["char"] == "`" and closed["len"] >= 4 and not closed["has_inner_fence"]:
                        findings.append(
                            Finding(
                                path,
                                closed["start_line"],
                                "WARN",
                                "overwide-option-fence",
                                f"{closed['len']}-backtick {{option}} fence without nested fenced blocks; use 3 backticks.",
                            )
                        )
                continue

        # Check for directive opening (e.g. ```{option}, ````{option}, ```{note}, :::{note})
        dm = DIRECTIVE_RE.match(line)
        if dm:
            fence, directive, arg = dm.group(1), dm.group(2), dm.group(3).strip()
            fchar, flen = fence[0], len(fence)
            if stack and stack[-1]["char"] == fchar:
                stack[-1]["has_inner_fence"] = True
                if flen >= stack[-1]["len"]:
                    findings.append(
                        Finding(
                            path,
                            lineno,
                            "ERROR",
                            "fence-nesting",
                            f"Inner fence ({flen}x'{fchar}') is not shorter than outer {{{stack[-1]['directive']}}} fence ({stack[-1]['len']}x'{fchar}').",
                        )
                    )
            if directive in ("title", "eval-rst"):
                # Treat eval-rst / title body as raw until matching closing fence
                in_code_block = True
                code_fence_char = fchar
                code_fence_len = flen
            else:
                stack.append(
                    {
                        "char": fchar,
                        "len": flen,
                        "directive": directive,
                        "start_line": lineno,
                        "has_inner_fence": False,
                        "option_name": arg.split()[0] if directive == "option" and arg else "",
                    }
                )
            continue

        # Check for code fence opening (```c++, ```, etc.)
        fm = FENCE_OPEN_RE.match(line)
        if fm:
            fence, info = fm.group(1), fm.group(2).strip()
            fchar, flen = fence[0], len(fence)
            if stack and stack[-1]["char"] == fchar:
                stack[-1]["has_inner_fence"] = True
                if flen >= stack[-1]["len"]:
                    findings.append(
                        Finding(
                            path,
                            lineno,
                            "ERROR",
                            "fence-nesting",
                            f"Nested code fence ({flen}x'{fchar}') inside {{{stack[-1]['directive']}}} ({stack[-1]['len']}x'{fchar}') will break MyST rendering; outer fence must be longer.",
                        )
                    )
            if not info:
                # Look ahead briefly to see if it looks like C/C++ code
                snippet = "\n".join(lines[idx + 1 : min(len(lines), idx + 8)])
                if re.search(r"[;{}]|#include|\b(void|int|auto|class|struct|return|std::)\b", snippet):
                    findings.append(
                        Finding(
                            path,
                            lineno,
                            "WARN",
                            "untagged-code-fence",
                            "Bare code fence looks like C/C++; add a language tag (e.g. ```c++).",
                        )
                    )
            in_code_block = True
            code_fence_char = fchar
            code_fence_len = flen
            continue

        # --- Prose / non-code line checks ---

        # Track H1 and first prose paragraph
        if not seen_h1 and re.match(r"^#\s+\S", line):
            seen_h1 = True
            continue
        if seen_h1 and not checked_first_prose and stripped:
            # Skip redirect / alias lines or labels before the first summary sentence
            if not stripped.startswith("`") and not TARGET_LABEL_RE.match(line):
                checked_first_prose = True
                if re.match(r"^(This check|The checker)\b", stripped):
                    findings.append(
                        Finding(
                            path,
                            lineno,
                            "WARN",
                            "first-sentence-style",
                            "Avoid starting the check summary with 'This check' / 'The checker'; start with a verb (e.g. 'Finds ...', 'Replaces ...').",
                        )
                    )

        # Explicit target labels
        tm = TARGET_LABEL_RE.match(line)
        if tm:
            lbl = tm.group(1)
            # Peek next non-empty line to see if it's an {option}
            next_opt = None
            for j in range(idx + 1, min(len(lines), idx + 4)):
                if lines[j].strip():
                    om = OPTION_DEF_MD_RE.match(lines[j])
                    if om:
                        next_opt = om.group(1)
                    break
            explicit_labels.append((lineno, lbl, next_opt))
            if lbl.startswith("opt_"):
                findings.append(
                    Finding(
                        path,
                        lineno,
                        "WARN",
                        "legacy-rst-label",
                        f"Legacy reST option label '({lbl})='; remove if replaced by {{option}}.",
                    )
                )
            continue

        # Reference link definitions: [label]: https://...
        rm = re.match(r"^\[([^\]]+)\]:\s+\S+", line)
        if rm:
            ref_defs[rm.group(1).lower()] = lineno
        else:
            for sm in re.finditer(r"(?<!\])\[([^\[\]\n]+)\](?![(\[\:])", line):
                shortcut_candidates.append((lineno, sm.group(1)))

        # 1. Leftover reST directives / roles / double backticks
        if re.match(
            r"^\.\.\s+(title|code-block|code|option|note|warning|seealso|attention|important|caution|tip|topic)::",
            line,
        ):
            findings.append(
                Finding(path, lineno, "ERROR", "leftover-rst-directive",
                        f"Leftover reST directive: {stripped[:60]}")
            )
        if re.search(r"(?<![A-Za-z0-9_`]):(doc|option|ref|program):`", line):
            findings.append(
                Finding(path, lineno, "ERROR", "leftover-rst-role",
                        "Leftover reST role syntax (:doc:/:option:/:ref:/:program:); convert to MyST {role}`...`.")
            )
        # Double backticks outside code blocks (ignore valid double-backtick spans wrapping a single backtick like `` `x` ``)
        for m in re.finditer(r"(?<!`)``([^`\n]+)``(?!`)", line):
            if "`" not in m.group(1):
                findings.append(
                    Finding(path, lineno, "ERROR", "leftover-double-backticks",
                            f"Leftover reST double backticks ``{m.group(1)}``; use single backticks.")
                )

        # 2. Accidental definition list marker without deflist frontmatter
        if not has_deflist and re.match(r"^:\s+\S", line):
            findings.append(
                Finding(
                    path,
                    lineno,
                    "ERROR",
                    "deflist-without-extension",
                    "Definition-list marker ':   ...' used without `deflist` frontmatter (will render literally). Remove ':' or enable deflist.",
                )
            )

        # 3. {option} inline references: global collisions + redundant 'option' word
        for m in re.finditer(r"\{option\}`([^`]+)`(\s+(?:check\s+)?option\b)?", line):
            opt_name = m.group(1)
            trailing = m.group(2)
            if trailing:
                findings.append(
                    Finding(
                        path,
                        lineno,
                        "WARN",
                        "redundant-option-word",
                        f"Redundant '{trailing.strip()}' after {{option}}`{opt_name}`.",
                    )
                )
            if global_options:
                owners = global_options.get(opt_name, set())
                others = sorted(o for o in owners if o != check_id)
                if others and (opt_name in local_options or check_id in owners or len(owners) > 1):
                    findings.append(
                        Finding(
                            path,
                            lineno,
                            "ERROR",
                            "global-option-collision",
                            f"{{option}}`{opt_name}` is ambiguous globally (also defined in {', '.join(others[:4])}); use an explicit check-scoped target and [`{opt_name}`](#...) link.",
                        )
                    )

        # 4. Option default-value phrasing inside {option} blocks
        in_option = any(s["directive"] == "option" for s in stack)
        if in_option:
            if re.search(r"`[^`]+`\s+by default\b", line, re.I):
                findings.append(
                    Finding(path, lineno, "WARN", "default-style",
                            "Prefer 'Default is `...`.' over '`...` by default.'.")
                )
            if re.search(r"\bDefault(?:\s+value)?:\s*", line):
                findings.append(
                    Finding(path, lineno, "WARN", "default-style",
                            "Prefer 'Default is ...' over 'Default:' / 'Default value:'.")
                )
            if re.search(r"\bDefault\s+value\s+is:\s*", line):
                findings.append(
                    Finding(path, lineno, "WARN", "default-style",
                            "Remove colon after 'Default value is'.")
                )
            if re.search(r"\b(?:By default,?\s+this option is set to|This option is set to\s+`[^`]+`\s+by default)\b", line, re.I):
                findings.append(
                    Finding(path, lineno, "WARN", "default-style",
                            "Prefer concise 'Default is `...`.' phrasing.")
                )
            if re.search(r"\bempty list\.", line, re.I):
                findings.append(
                    Finding(path, lineno, "WARN", "default-empty-list",
                            "Prefer 'Default is empty string.' over 'empty list.' for string/regex options.")
                )

        # 5. Links & {doc} checks
        for m in re.finditer(r"\{doc\}`[^`<]*<\.\./([^/>]+)/([^>`]+)>`", line):
            if m.group(1) == module:
                findings.append(
                    Finding(
                        path,
                        lineno,
                        "WARN",
                        "redundant-same-module-doc",
                        f"Same-module {{doc}} link can drop '../{module}/' -> '<{m.group(2)}>'.",
                    )
                )
        if "https://clang.llvm.org/extra/" in line or "http://clang.llvm.org/extra/" in line:
            findings.append(
                Finding(path, lineno, "ERROR", "absolute-self-link",
                        "Absolute link to clang.llvm.org/extra/...; use relative source link or {doc}/{ref}.")
            )
        if re.search(r"\]\(project:", line):
            findings.append(
                Finding(path, lineno, "ERROR", "project-prefix-link",
                        "Do not use MyST 'project:' prefix in Markdown links.")
            )
        for m in re.finditer(r"\]\(([^)#\s]+\.html(?:#[^)\s]*)?)\)", line):
            url = m.group(1)
            if not url.startswith(("http://", "https://")):
                findings.append(
                    Finding(path, lineno, "ERROR", "relative-html-link",
                            f"Relative link to generated HTML '{url}'; link to source .md/.rst or use {{doc}}.")
                )

        # 6. Terminology checks (strip inline code spans first to reduce noise)
        prose_only = re.sub(r"`[^`]*`", "", line)
        if re.search(r"\bClangTidy\s+check\b", prose_only):
            findings.append(
                Finding(path, lineno, "WARN", "terminology",
                        "Use 'this check' instead of 'ClangTidy check'.")
            )
        if re.search(r"\b(?:The|the|This|this)\s+checker\b", prose_only):
            findings.append(
                Finding(path, lineno, "WARN", "terminology",
                        "Use 'check' instead of 'checker'.")
            )
        if re.search(r"\bFix-It\b|\bfixit-", prose_only):
            findings.append(
                Finding(path, lineno, "WARN", "terminology",
                        "Use lowercase 'fix-it' / 'fix-it hints'.")
            )
        if re.search(r"(?<!\{program\})`clang-tidy`", line):
            findings.append(
                Finding(path, lineno, "WARN", "program-role",
                        "Prefer {program}`clang-tidy` when referring to the clang-tidy tool.")
            )

    # Unclosed fences
    if in_code_block:
        findings.append(
            Finding(path, len(lines), "ERROR", "unclosed-code-fence",
                    "Unclosed code block fence at end of file.")
        )
    for open_dir in stack:
        findings.append(
            Finding(path, open_dir["start_line"], "ERROR", "unclosed-directive",
                    f"Unclosed {{{open_dir['directive']}}} directive fence.")
        )

    # Check unused explicit labels (not referenced via #label or {ref}`...label...`)
    for lbl_line, lbl, next_opt in explicit_labels:
        ref_pat = re.compile(
            rf"#{re.escape(lbl)}\b|\{{ref\}}`[^`]*\b{re.escape(lbl)}\b[^`]*`",
            re.I,
        )
        if not ref_pat.search(raw):
            findings.append(
                Finding(
                    path,
                    lbl_line,
                    "WARN",
                    "unused-explicit-label",
                    f"Explicit label '({lbl})=' is not referenced in this file; remove unless required as a stable external anchor.",
                )
            )
        elif next_opt and global_options:
            owners = global_options.get(next_opt, set())
            if len(owners) <= 1:
                findings.append(
                    Finding(
                        path,
                        lbl_line,
                        "WARN",
                        "unnecessary-option-label",
                        f"Option '{next_opt}' is globally unique; prefer {{option}}`{next_opt}` instead of explicit label '({lbl})='.",
                    )
                )

    # Check for shortcut reference links [Title] matching a [title]: definition
    if ref_defs:
        for lineno, label_text in shortcut_candidates:
            key = label_text.strip().lower()
            if key in ref_defs:
                findings.append(
                    Finding(
                        path,
                        lineno,
                        "ERROR",
                        "shortcut-ref-link",
                        f"Shortcut reference link '[{label_text}]' may render literally in LLVM MyST; use explicit '[{label_text}][{key}]' or inline link.",
                    )
                )

    return findings


class _HtmlLinkInspector(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: List[Tuple[str, str]] = []
        self._in_a = False
        self._a_href = ""
        self._a_classes = ""
        self._in_p = False
        self._p_buf: List[str] = []
        self.paragraphs: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        if tag == "a" and attr_map.get("href"):
            self._in_a = True
            self._a_href = attr_map["href"] or ""
            self._a_classes = attr_map.get("class") or ""
        elif tag == "p":
            self._in_p = True
            self._p_buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_a:
            self.links.append((self._a_href, self._a_classes))
            self._in_a = False
        elif tag == "p" and self._in_p:
            self.paragraphs.append("".join(self._p_buf))
            self._in_p = False

    def handle_data(self, data: str) -> None:
        if self._in_p:
            self._p_buf.append(data)


def audit_html(md_path: Path, html_dir: Path) -> List[Finding]:
    findings: List[Finding] = []
    module = md_path.parent.name
    stem = md_path.stem
    html_path = html_dir / "clang-tidy" / "checks" / module / f"{stem}.html"
    if not html_path.is_file():
        findings.append(
            Finding(md_path, 1, "ERROR", "missing-html",
                    f"Built HTML not found at {html_path}")
        )
        return findings

    content = html_path.read_text(encoding="utf-8", errors="replace")
    parser = _HtmlLinkInspector()
    parser.feed(content)

    # Check for option links pointing to a different check page
    for href, classes in parser.links:
        if "#cmdoption-arg-" in href and not href.startswith("#"):
            findings.append(
                Finding(
                    md_path,
                    1,
                    "ERROR",
                    "html-wrong-option-target",
                    f"Rendered HTML has {{option}} link pointing to another page: '{href}' (global option collision!).",
                )
            )

    # Check paragraphs for unrendered MyST/reST artifacts or broken tables
    for p in parser.paragraphs:
        if re.search(r"\{(option|doc|ref|program)\}`", p):
            findings.append(
                Finding(md_path, 1, "ERROR", "html-unrendered-role",
                        f"Unrendered MyST role in HTML paragraph: {p[:100]!r}")
            )
        if re.search(r"\|\s*---+\s*\|", p):
            findings.append(
                Finding(md_path, 1, "ERROR", "html-broken-table",
                        f"Unrendered Markdown pipe table in HTML paragraph: {p[:100]!r}")
            )
        if re.match(r"^\s*:\s+-\s+", p):
            findings.append(
                Finding(md_path, 1, "ERROR", "html-literal-deflist",
                        f"Literal ': -' deflist marker rendered in HTML: {p[:100]!r}")
            )

    return findings


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repo",
        type=Path,
        help="Path to llvm-project root (enables global {option} collision checks).",
    )
    parser.add_argument(
        "--html-dir",
        type=Path,
        help="Path to built Extra Clang Tools Sphinx HTML directory for post-build checks.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero on WARN as well as ERROR.",
    )
    parser.add_argument("files", nargs="+", type=Path, help="Migrated .md files to audit.")
    args = parser.parse_args(argv)

    global_options: Dict[str, Set[str]] = {}
    if args.repo:
        global_options = build_global_option_index(args.repo)

    all_findings: List[Finding] = []
    for f in args.files:
        if not f.is_file():
            print(f"ERROR: file not found: {f}", file=sys.stderr)
            return 2
        all_findings.extend(audit_markdown(f, global_options))
        if args.html_dir:
            all_findings.extend(audit_html(f, args.html_dir))

    errors = sum(1 for x in all_findings if x.severity == "ERROR")
    warns = sum(1 for x in all_findings if x.severity == "WARN")

    for x in all_findings:
        print(f"{x.path}:{x.line}: [{x.severity}] ({x.code}) {x.message}")

    print(
        f"Audited {len(args.files)} file(s): {errors} error(s), {warns} warning(s)."
    )
    if errors > 0 or (args.strict and warns > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
