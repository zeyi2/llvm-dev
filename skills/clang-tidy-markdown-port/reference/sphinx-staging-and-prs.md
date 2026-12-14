# Sphinx Build, Staging Preview (`zeyi2/llvm-staging`), and Stacked PRs

## 1. Setting Up `rst2myst` and LLVM Sphinx Locally

LLVM pins its Sphinx + MyST versions in `llvm/docs/requirements.txt` (currently Sphinx 9.1 / MyST-Parser 5.1 / docutils 0.22 / Furo). `rnk/rst-to-myst@llvm-docs-compat` pins older `docutils<0.22` and `mdformat-myst`, so keeping **two separate venvs** avoids pip resolver conflicts:

```bash
# Venv 1: LLVM Sphinx build (matches upstream CI & Furo theme)
python3 -m venv /tmp/llvm-docs-venv
/tmp/llvm-docs-venv/bin/pip install -r /home/mitchell/Projects/llvm-project/llvm/docs/requirements.txt

# Venv 2: rnk's rst-to-myst fork (llvm-docs-compat branch)
python3 -m venv /tmp/rst2myst-venv
/tmp/rst2myst-venv/bin/pip install "git+https://github.com/rnk/rst-to-myst.git@llvm-docs-compat"
```

What `rnk/rst-to-myst@llvm-docs-compat` adds over upstream `executablebooks/rst-to-myst`:
- Converts `std:option` / `cmdoption` directives to native MyST instead of `{eval-rst}` (`b79a5f08`).
- Emits explicit reference links `[Title][label]` instead of shortcut links `[Title]` (`f163873c`).
- Supports `mdformat-myst 0.3` and MyST Parser 2+ (`90632f68`).

### Converting a Batch with `rst2myst`

Because PR 1 already renamed `foo.rst` -> `foo.md`, feed the original `.rst` bytes from `HEAD` (or a temporary directory of `.rst` copies) to `rst2myst convert`:

```bash
# Example: convert files currently renamed in HEAD (still containing reST) into a temp dir
mkdir -p /tmp/rst-batch
for md in clang-tools-extra/docs/clang-tidy/checks/<module>/<check>.md; do
  base=$(basename "$md" .md)
  cp "$md" "/tmp/rst-batch/${base}.rst"
  /tmp/rst2myst-venv/bin/rst2myst convert "/tmp/rst-batch/${base}.rst"
  cp "/tmp/rst-batch/${base}.md" "$md"
done
```

Then run manual + LLM-assisted cleanup following `reference/myst-and-link-rules.md` and `reference/review-feedback-checklist.md`, and run `scripts/audit_md_port.py`.

---

## 2. Local Sphinx Build & Validation

### Fast Direct `sphinx-build` (No CMake Rebuild Required)

Always put `<repo>/utils/docs` on `PYTHONPATH` so `conf.py` finds `llvm_sphinx` and `Furo` configuration:

```bash
REPO=/home/mitchell/Projects/llvm-dev/worktrees/<branch>  # or /home/mitchell/Projects/llvm-project
VENV=/tmp/llvm-docs-venv

# 1. Smoke-test shared LLVM Sphinx extensions (absolute_links, ghlinks)
"$VENV/bin/python3" "$REPO/utils/docs" --test

# 2. Build full Extra Clang Tools HTML docs with warnings-as-errors
PYTHONPATH="$REPO/utils/docs" "$VENV/bin/sphinx-build" \
  -b html -W --keep-going -j auto \
  "$REPO/clang-tools-extra/docs" \
  /tmp/cte-docs-html
```

*(Alternative CMake target if `LLVM_ENABLE_SPHINX=ON` is configured in a build dir: `ninja -C <build> docs-clang-tools-html`, which outputs to `<build>/tools/clang/tools/extra/docs/html`.)*

### Verify `checks/list.md` Consistency (`update-checks-list.test`)

Renaming `.rst` -> `.md` previously broke `update-checks-list.test` (#211393). Always verify `check_update_docs.py` produces zero diff against `checks/list.md`:

```bash
python3 "$REPO/clang-tools-extra/clang-tidy/tool/check_update_docs.py" -o /tmp/list.md
diff --strip-trailing-cr \
  "$REPO/clang-tools-extra/docs/clang-tidy/checks/list.md" \
  /tmp/list.md
```

### Automated Post-Build HTML Verification

Run a quick check over the generated HTML files for your batch to catch issues Sphinx does not warn about (wrong-page `{option}` links, literal `{option}`/`{doc}`/`{ref}` text, unrendered pipe tables, literal `:   -` deflists):

```bash
python3 /home/mitchell/Projects/llvm-dev/skills/clang-tidy-markdown-port/scripts/audit_md_port.py \
  --repo "$REPO" \
  --html-dir /tmp/cte-docs-html \
  "$REPO/clang-tools-extra/docs/clang-tidy/checks/<module>/<check>.md" ...
```

Also open the built HTML pages locally (e.g. `python3 -m http.server -d /tmp/cte-docs-html 8000`) and visually compare each check side-by-side against `https://clang.llvm.org/extra/clang-tidy/checks/<module>/<check>.html`.

---

## 3. Publishing Preview to `zeyi2/llvm-staging`

`zeyi2/llvm-staging` deploys GitHub Pages at `https://broken.life/llvm-staging/` via `.github/workflows/pages.yaml` and `site/build.py`.

How `site/build.py` discovers Markdown port previews:
```python
for preview in sorted(results_dir.glob("*-markdown-port")):
    if preview.is_dir() and (preview / "index.html").is_file():
        shutil.copytree(preview, out / preview.name)
```

### Directory Structure

```text
zeyi2/llvm-staging/
└── <module>-markdown-port/
    ├── index.html          # Batch table comparing Upstream vs Markdown preview
    └── docs/               # Full Sphinx HTML output from /tmp/cte-docs-html
        ├── index.html
        ├── _static/
        ├── _sources/
        └── clang-tidy/checks/<module>/<check>.html
```

### Comparison `index.html` Template

Match the established layout used in `modernize-markdown-port/index.html`:

```html
<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title><Module> clang-tidy Markdown port</title></head><body>
<h1><Module> clang-tidy Markdown port</h1>
<p><M> documents in <N> batches. Each batch has a pure rename PR followed by a Markdown conversion PR.</p>
<p><a href="docs/index.html">Browse the Furo documentation preview</a></p>
<h2 id="batch-1">Batch 1: PRs 1 and 2</h2>
<table><thead><tr><th>Check name</th><th>Prev</th><th>Now</th></tr></thead><tbody>
<tr><td><module>-<check></td><td><a href="https://clang.llvm.org/extra/clang-tidy/checks/<module>/<check>.html">LLVM documentation</a></td><td><a href="docs/clang-tidy/checks/<module>/<check>.html">Markdown version</a></td></tr>
</tbody></table>
</body></html>
```

*(Note: ask the user before pushing commits to `zeyi2/llvm-staging`. Exclude Sphinx's `.doctrees/` cache when copying HTML into `docs/`.)*

---

## 4. Stacked PR Workflow & Templates

LLVM uses **Squash and Merge** (1 PR = 1 commit). Each batch must be a **2-PR stack**:
- Bottom PR (`base: main`): mechanical rename only.
- Top PR (`base: <bottom PR branch>`): mechanical `rst2myst` + cleanup rewrite.

### Branch & Stack Management (`gh stack`)

Use GitHub's official [`gh stack`](https://github.com/github/gh-stack) extension for all stacked Rename + Rewrite PRs:

```bash
# One-time setup
gh extension install github/gh-stack
git config rerere.enabled true
```

> **Multi-remote note (`origin` + `upstream`):** `llvm-project` has both `origin` and `upstream`. Always pass `--remote <remote>` (e.g. `--remote upstream` for `users/<user>/...` branches on `llvm/llvm-project`, or configure `git config remote.pushDefault <remote>`). Always pass non-interactive flags so `gh stack` does not open a TUI under a PTY.

#### Core 2-Layer Loop (inside an isolated `wt` worktree)

```bash
# Layer 1: Rename branch (bottom of stack, based on main)
gh stack init users/<user>/<module>-md-rename-k
for f in <batch-files>.rst; do git mv "$f" "${f%.rst}.md"; done
git commit -m "[clang-tidy][docs] Rename <module> check docs to Markdown [k/N]"

# Layer 2: Rewrite branch (top of stack, based on Layer 1)
gh stack add users/<user>/<module>-md-rewrite-k
# ... run rst2myst, cleanup, audit_md_port.py, and Sphinx verification ...
git add -A
git commit -m "[clang-tidy][docs] Rewrite <module> check docs to Markdown [k/N]"

# Inspect stack non-interactively
gh stack view --json

# Push both branches and create linked PRs (draft by default; add --open for ready-for-review)
gh stack submit --auto --remote <remote>

# Set LLVM-formatted PR titles and descriptions (templates below)
gh pr edit <rename-pr>  --title "..." --body-file /tmp/pr-rename.md
gh pr edit <rewrite-pr> --title "..." --body-file /tmp/pr-rewrite.md
```

#### Updating Layers & Syncing After Review

```bash
# Edit PR 2 (top layer) directly:
gh stack top
git add ... && git commit -m "Address review feedback"
gh stack push --remote <remote>

# If PR 1 (bottom layer) needs an edit (e.g. fixing a missed .rst link):
gh stack down
git add ... && git commit -m "Update .rst cross-reference"
gh stack rebase --upstack
gh stack top
gh stack push --remote <remote>

# Reconcile with GitHub after merges and clean up local merged branches:
gh stack sync --prune --remote <remote>
```

*(Note: `gh stack` stores stack state in Git's shared `<common-dir>/gh-stack` across linked worktrees and never touches `/home/mitchell/Projects/llvm-project`'s checked-out `main` branch. Never run bare `gh stack view`, `gh stack submit`, `gh stack switch`, or `gh stack modify` in non-interactive shells.)*

### PR 1 Template (Rename)

- **Title**: `[clang-tidy][docs] Rename <module> check docs to Markdown [k/N]`
- **Body**:
  ```markdown
  Tracking issue: #201242

  See the [migration guide] for more information.

  [migration guide]:
  https://llvm.org/docs/SphinxQuickstartTemplate.html#markdown-migration-guidelines

  This is part k of the mechanical rename of the check documentations in <module> module.
  The rewrite is provided by the next PR in this stack.
  ```

### PR 2 Template (Rewrite)

- **Title**: `[clang-tidy][docs] Rewrite <module> check docs to Markdown [k/N]`
- **Body**:
  ```markdown
  Tracking issue: #201242

  See the [migration guide] for more information.

  [migration guide]:
  https://llvm.org/docs/SphinxQuickstartTemplate.html#markdown-migration-guidelines

  This is part k of rewriting check documentations in <module> module from reST to MyST Markdown.

  AI Usage: This was prepared with rnk's fork of rst2myst and AI-assisted cleanup.
  I manually verified that the documentation renders as expected.

  Preview site:
  https://broken.life/llvm-staging/<module>-markdown-port/index.html
  ```

### Landing the Stack

- Wait for approval on both PRs (typically EugeneZelenko and/or vbvictor).
- Merge the entire 2-PR stack atomically with squash-merge (matching LLVM's Squash-and-Merge policy) so `main` does not sit in the broken rename-only intermediate state:
  ```bash
  gh stack merge <rewrite-pr-number> --yes --squash
  ```
  (Alternatively, click GitHub's **Merge stack** button. Do **not** use `gh pr merge` on a stack.)
- After landing, run `gh stack sync --prune --remote <remote>` to clean up merged local branches.
- After addressing review feedback on PR 2, re-run `audit_md_port.py`, rebuild Sphinx HTML (`-W`), and refresh the `zeyi2/llvm-staging` preview if rendering changed.
