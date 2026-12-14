# MyST Syntax, Directives, Links, and Anchor Rules (`clang-tidy`)

Derived from `/home/mitchell/Projects/llvm-project/utils/docs/llvm_sphinx/__init__.py`, `/home/mitchell/Projects/llvm-project/llvm/docs/SphinxQuickstartTemplate.md`, and merged `clang-tidy` Markdown port PRs (#210467–#232214).

## 1. LLVM's Active MyST Configuration

From `utils/docs/llvm_sphinx/__init__.py`:

```python
extensions = ["llvm_sphinx.ext.mlir_pygments", "myst_parser"]
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
myst_enable_extensions = ["substitution", "colon_fence"]
myst_heading_anchors = 6
myst_heading_slug_func = "llvm_sphinx.make_slug"
```

Key implications:
- Only `substitution` and `colon_fence` are enabled globally. **`deflist` is NOT enabled globally.**
- Heading anchors up to level 6 are auto-generated with `llvm_sphinx.make_slug` (strips leading numbering like `1.2 ` then runs `docutils.nodes.make_id`).
- `clang-tools-extra/docs/conf.py` uses the shared `furo` theme (`configure_furo`) and adds `sphinx.ext.todo` and `sphinx.ext.mathjax`.

## 2. Directives and Fence Nesting

### Established `clang-tidy/checks/` Convention

Across the 550+ migrated check docs under `clang-tools-extra/docs/clang-tidy/checks/`, directives consistently use backtick fences:

- Document title at top of file:
  ````markdown
  ```{title} clang-tidy - modernize-avoid-bind
  ```

  # modernize-avoid-bind
  ````
- Simple admonitions (`note`, `warning`, `seealso`):
  ````markdown
  ```{note}
  Currently, only constructors are transformed to make use of pass-by-value.
  ```
  ````
- Options **without** nested triple-backtick code blocks (3 backticks):
  ````markdown
  ```{option} CheckHeaderFile
  {program}`clang-tidy` cannot know if the header file included by the currently
  analyzed C++ source file is not included by any other C source files.
  Default is `false`.
  ```
  ````
- Options **with** nested triple-backtick code blocks (**4 backticks outside, 3 inside**):
  `````markdown
  ````{option} RemoveStars
  If the option is set to `true`, the check will remove stars...

  ```c++
  auto *my_first_pointer = new TypeName;
  ```
  Default is `false`.
  ````
  `````

### Why Outer Fence MUST Be Longer Than Inner Fence

MyST requires the outer directive fence to have **strictly more** backticks than any fenced block inside it ([MyST nesting docs](https://myst-parser.readthedocs.io/en/latest/syntax/roles-and-directives.html#nesting-directives)):
- **Valid**: 4 backticks on ```` ````{option} ````, 3 backticks on ```` ```c++ ````.
- **Broken**: 3 backticks on ```` ```{option} ```` with 3 or 4 backticks on code inside — the inner opening fence prematurely closes the `{option}` directive (verified side-by-side in PR #232214 via `zeyi2/llvm-staging/fence-nesting-markdown-port/`).
- **Minimalism rule** (agreed between zeyi2 and vbvictor in PR #221529): use 4 backticks **only** when the `{option}` contains a nested 3-backtick fenced block; otherwise use 3 backticks.

> **Note on colon fences (`:::{note}`, `:::{option}`)**: `SphinxQuickstartTemplate.md` recommends colon fences (`colon_fence` is enabled globally) for rich directives in general LLVM docs, and colon fences naturally avoid backtick-length counting around ```` ```c++ ````. However, existing `clang-tools-extra/docs/clang-tidy/checks/*.md` files uniformly use backtick fences (` ```{option}` / ` ````{option}`). Match the surrounding `clang-tidy` check docs unless the `clang-tidy` maintainers decide to switch all check docs to colon fences.

## 3. Global `{option}` Namespace & Explicit Anchor Policy

Sphinx's `std:option` domain is **global across the entire Extra Clang Tools project**, not scoped per file.

### Decision Rule (Reconciling PR #221529 and PRs #232207/#232214)

1. **Check whether an option name is globally unique** across `clang-tools-extra/docs/clang-tidy/checks/` (search both `\{option\} Name` and `\.\. option:: Name`, or run `scripts/audit_md_port.py`):
   - **Unique option name**:
     - Do **NOT** add an explicit `(module-check-option)=` label (EugeneZelenko flagged unnecessary labels in PRs #232207 and #232214).
     - Reference it inline with `` {option}`OptionName` ``.
   - **Globally colliding option name** (e.g. `IgnoredParameterNames` exists in both `readability-identifier-length` and `bugprone-easily-swappable-parameters`, or common names like `IncludeStyle`, `IgnoreMacros`, `StrictMode`, `Threshold`):
     - If the option is **NOT** referenced inline in the file: do **NOT** add an unused explicit `(module-check-option)=` label (Eugene flagged unused labels on `IncludeStyle` / `MakeSmartPtrFunction` in #232207/#232214).
     - If the option **IS** referenced inline in the file: `{option}` would silently link to whichever check Sphinx registered first (often the wrong page!). Add an explicit check-scoped MyST target directly above the option directive and link to it with a fragment link:
       ````markdown
       (readability-identifier-length-ignored-parameter-names)=

       ```{option} IgnoredParameterNames
       ...
       ```
       ````
       and reference it as `` [`IgnoredParameterNames`](#readability-identifier-length-ignored-parameter-names) ``.
     - Always verify the generated `<a href="...">` in the built HTML to confirm no `{option}` link jumped to a different check page.
2. **Remove stale reST-era option targets**: when converting `:ref:`Abbreviations<opt_Abbreviations>`` to `` {option}`Abbreviations` ``, delete the now-unused `(opt_Abbreviations)=` label (vbvictor in PR #222033).

## 4. Internal & External Links

### Cross-References Between `clang-tidy` Checks
- **Same module**: omit the redundant `../<module>/` prefix (Eugene in PR #232214 `replace-disallow-copy-and-assign-macro.md`):
  - Good: `` {doc}`modernize-use-equals-delete <use-equals-delete>` ``
  - Bad: `` {doc}`modernize-use-equals-delete <../modernize/use-equals-delete>` ``
- **Different module**: use relative `../<other-module>/<check>`:
  - Good: `` {doc}`llvm-namespace-comment <../llvm/namespace-comment>` ``
- **Explicit Sphinx labels across docs** (e.g. `NOLINT` anchor): keep `` {ref}`clang-tidy-nolint` ``.

### Same-Project Markdown Links (`SphinxQuickstartTemplate.md` + `absolute_links.py`)
- Link to source files with their `.md` or `.rst` extension (e.g., `[text](GettingStarted.md)`), **never** to generated `.html` paths (e.g. `GettingStarted.html`).
- **Never** use `https://clang.llvm.org/extra/...` for links within `clang-tools-extra/docs/` (`llvm_sphinx.ext.absolute_links` flags nonportable self-documentation URLs).
- **Never** add MyST's `project:` prefix to relative links (breaks GitHub source browsing).
- Heading fragment links use lowercase hyphenated slugs: `[section](#heading-slug)` or `[other](OtherDoc.md#heading-slug)`.

### External & Reference Links
- **Never use shortcut reference syntax** `[Title]` with a matching `[Title]: https://...` definition — it renders literally in LLVM's MyST setup (fixed in `rnk/rst-to-myst` commit `f163873c`). Always use:
  - Explicit reference links: `[Title][label]` with `[label]: https://...`, OR
  - Inline links: `[Title](https://...)`, OR
  - Autolinks for bare URLs: `<https://en.cppreference.com/...>`.
- **Clang warning flags**: link Clang diagnostic flags such as `-Wold-style-cast` to the Clang Diagnostics Reference (Eugene in PR #232207):
  ```markdown
  [`-Wold-style-cast`](https://clang.llvm.org/docs/DiagnosticsReference.html#wold-style-cast)
  ```

## 5. Definition Lists, Lists, and Tables

### Definition Lists (`deflist`)
- Because `deflist` is **not** enabled in `utils/docs/llvm_sphinx/__init__.py`, `rst2myst` output containing `:   ...` renders literally as broken text!
- **Case A (most common — accidental indentation in original `.rst`)**: remove the leading `:` and convert to a normal bullet list or paragraph (see `readability/misplaced-array-index.md` in PR #210467).
- **Case B (intentional definition list)**: enable `deflist` per-file via YAML frontmatter (pattern established in `bugprone/exception-escape.md` in PR #214413, mimicking `llvm/docs/Atomics.md`):
  ```yaml
  ---
  myst:
    enable_extensions:
      - deflist
  ---
  ```

### Pipe Tables
- Sphinx builds will **not** always warn on malformed Markdown tables (e.g. `modernize/redundant-void-arg.md` in PR #210467 rendered as raw pipe text and required follow-up fix PR #212692).
- Always align/format pipe tables cleanly with a header separator row (`| --- | --- |`), a blank line before and after the table, and **visually verify every table in rendered HTML**.
