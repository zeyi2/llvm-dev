# Review Feedback Cleanup Checklist (EugeneZelenko, vbvictor, rnk)

Concrete patterns collected from merged `clang-tidy` Markdown port PRs:
- `modernize` [1/4] & [2/4]: [#232206](https://github.com/llvm/llvm-project/pull/232206), [#232207](https://github.com/llvm/llvm-project/pull/232207), [#232213](https://github.com/llvm/llvm-project/pull/232213), [#232214](https://github.com/llvm/llvm-project/pull/232214)
- `readability` [1/5]–[5/5]: [#221447](https://github.com/llvm/llvm-project/pull/221447), [#221529](https://github.com/llvm/llvm-project/pull/221529), [#221534](https://github.com/llvm/llvm-project/pull/221534), [#221641](https://github.com/llvm/llvm-project/pull/221641), [#222033](https://github.com/llvm/llvm-project/pull/222033)
- Six modules & `bugprone`: [#217672](https://github.com/llvm/llvm-project/pull/217672), [#214413](https://github.com/llvm/llvm-project/pull/214413), [#214419](https://github.com/llvm/llvm-project/pull/214419), [#214422](https://github.com/llvm/llvm-project/pull/214422), [#214427](https://github.com/llvm/llvm-project/pull/214427)
- Short check docs & follow-ups: [#210467](https://github.com/llvm/llvm-project/pull/210467), [#212692](https://github.com/llvm/llvm-project/pull/212692)

Fix these patterns **before** pushing PR 2 (Rewrite) to minimize review round-trips.

---

## 1. Option Directives, References, and Labels

| # | Pattern to Catch | Fix | Source PR(s) |
|---|---|---|---|
| 1.1 | Plain backticks or bare text for an option name in prose: `` `PermissiveParameterList` ``, `WarnOnIntegerNarrowingConversion Option` | Use `` {option}`PermissiveParameterList` `` (unless the option name collides globally across checks). | Eugene #232207, #232214, #214419, #214427 |
| 1.2 | Redundant trailing word `"option"` / `"check option"` after `{option}`: `` {option}`Threshold` option `` | Drop the redundant word: `` {option}`Threshold` ``. | Eugene #222033, #221529, #214427 |
| 1.3 | Explicit `(module-check-option)=` label above a unique or unreferenced option | Remove it. Only add check-scoped labels for **globally colliding** options that are referenced inline in the same page. | Eugene #232207, #232214 |
| 1.4 | Leftover reST target labels like `(opt_Abbreviations)=`, `(opt_Bounds)=` after switching `:ref:` to `{option}` | Remove the obsolete label. | vbvictor #222033 |
| 1.5 | Option name collides across checks (e.g., `IgnoredParameterNames` in both `readability-identifier-length` and `bugprone-easily-swappable-parameters`) | Add `(module-check-opt)=` directly above `{option}` and link inline as `` [`IgnoredParameterNames`](#module-check-opt) ``. Verify in built HTML. | zeyi2 & vbvictor #221529 |
| 1.6 | 4-backtick ```` ````{option} ```` when there is no nested code fence, OR 3-backtick ```` ```{option} ```` wrapping a ```` ```c++ ```` block | Use 3 backticks for plain `{option}` blocks; use 4 backticks **only** when containing a nested 3-backtick fenced block. Never put 4-backtick code inside 3-backtick `{option}`. | vbvictor #221447, #221529; Eugene #232214 |

## 2. Option Default-Value Phrasing & Block Boundaries

| # | Pattern to Catch | Fix | Source PR(s) |
|---|---|---|---|
| 2.1 | Non-standard default phrasing: `` `true` by default. ``, `Default: \`false\`.`, `Default value: 0.`, `By default, this option is set to \`true\`.`, `This option is set to \`true\` by default.`, `Default value is: \`...\`.` | Normalize to `Default is \`true\`.` / `Default is \`false\`.` / `Default is \`0\`.` / `Default value is \`...\`.` (no colon after `is`). | Eugene #214419, #214422, #214427 |
| 2.2 | `Default is an empty list.` / `By default it is an empty list.` for string/regex options | Use `Default is empty string.` (or `Default is an empty string.`). | Eugene #214422, #214427 |
| 2.3 | `Default value: ...` placed as the first sentence of the option, or separated onto a dangling paragraph | Place `Default is ...` at the **end** of the option description, merged into the preceding sentence/paragraph where natural. | Eugene #214422, #214427 |
| 2.4 | Check-level statement swallowed into the last `{option}` block (e.g. `"This check requires using C++14 or higher to run."` or `"The check will detect the following string comparison functions:"`) | Move check-level prose **outside** the `{option}` block (typically above `## Options` or in its own section). | Eugene #214427, #232207 (`avoid-bind.md`) |
| 2.5 | Code example demonstrating an option accidentally placed **after** the closing fence of `{option}` | Move the example **inside** the `{option}` block and widen the outer fence to 4 backticks (```` ````{option} ````). | vbvictor #221534 (`qualified-auto.md`) |

## 3. Check Terminology, Prose, and Inline Highlighting

| # | Pattern to Catch | Fix | Source PR(s) |
|---|---|---|---|
| 3.1 | Opening summary starts with `"This check finds ..."` or `"This check replaces ..."` | Start directly with the verb (`Finds ...`, `Replaces ...`) per `Contributing.rst` ("Avoid the phrase 'this check'"). | Eugene #232207 (`make-shared.md`), #232214 (`replace-auto-ptr.md`) |
| 3.2 | `"The checker ..."`, `"this ClangTidy check"` | Replace with `"The check ..."` / `"this check"`. | Eugene #214422 |
| 3.3 | Plain `` `clang-tidy` `` when referring to the tool | Use `` {program}`clang-tidy` ``. | Eugene #232207 (`deprecated-headers.md`) |
| 3.4 | `Fix-It`, `fixit-hints` | Use lowercase `fix-it`, `fix-it hints`. | Eugene #232207, #221447 |
| 3.5 | Unhighlighted C/C++ keywords/types/functions (`an enum`, `enum values`, bullet `- aligned_alloc()`) | Highlight with single backticks: `` an `enum` ``, `` `enum` values ``, `` - `aligned_alloc()` ``. | Eugene #232207, #217672 |
| 3.6 | `rst2myst` turns original reST single-backtick typos (`` `false` ``, `` `std::string` ``) into italics (`*false*`, `*std::string*`) | Inspect `*...*` spans; convert code/literals/booleans to inline code `` `false` ``, keeping real English emphasis (`*not*`, `*rvalue*`). | rnk & zeyi2 #210467 |
| 3.7 | Slash included inside inline code for alternatives: `` `if/else if` `` | Keep `/` outside backticks: `` `if`/`else if` ``. | Eugene #221641 (`simplify-boolean-expr.md`) |
| 3.8 | Capitalization & punctuation glitches: `boost headers`, `DeMorgan's Theorem`, reST `--` dash (`otherwise -- every`) | Fix to `Boost headers`, `De Morgan's theorem`, `otherwise every`. | Eugene #217672, #221641, #232207 |

## 4. Code Blocks, Lists, Tables, Links, and Wrapping

| # | Pattern to Catch | Fix | Source PR(s) |
|---|---|---|---|
| 4.1 | Untagged code fence ```` ``` ```` containing C++ code | Add language tag: ```` ```c++ ````. | vbvictor #221641 (`simplify-boolean-expr.md`) |
| 4.2 | Same-module `{doc}` with redundant `../<module>/`: `` {doc}`modernize-use-equals-delete <../modernize/use-equals-delete>` `` | Simplify to `` {doc}`modernize-use-equals-delete <use-equals-delete>` ``. | Eugene #232214 (`replace-disallow-copy-and-assign-macro.md`) |
| 4.3 | Unlinked Clang warning option like `` `-Wold-style-cast` `` | Link to Clang Diagnostics Reference: `` [`-Wold-style-cast`](https://clang.llvm.org/docs/DiagnosticsReference.html#wold-style-cast) ``. | Eugene #232207 (`avoid-c-style-cast.md`) |
| 4.4 | Comma-separated multi-line function lists left over from reST | Convert to consistent `- \`std::foo\`` bullet list where appropriate (match `cert/err33-c.md` / `boost/use-ranges.md`). | Eugene #217672 |
| 4.5 | Stray `:   - item` definition-list syntax emitted by `rst2myst` | Remove `:` if it was accidental indentation; add `deflist` YAML frontmatter only if a true definition list is intended. | zeyi2 & rnk #210467; zeyi2 #214413 |
| 4.6 | Broken or unaligned Markdown pipe tables | Format cleanly and **inspect in rendered HTML**. | vbvictor & zeyi2 #210467 -> #212692 |
| 4.7 | Excessive blank lines (double blank lines) or unnecessary short-line breaks introduced during rewrite | Collapse extra blank lines; avoid gratuitous reflow of untouched paragraphs, and keep edited lines reasonably filled up to ~80 chars. | zeyi2 #210467; Eugene #222033 (`string-compare.md`) |
