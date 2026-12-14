"""Check each patch against the same warm base without checking out any files."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from . import github

RELEASE_NOTES = ('clang-tools-extra/docs/ReleaseNotes.md', 'clang-tools-extra/docs/ReleaseNotes.rst')
EXCLUDE_NOTES = tuple(f'--exclude={path}' for path in RELEASE_NOTES)


def init_repo(repo, main):
    """Share LLVM objects, but never the development index, refs or worktree registry."""
    subprocess.run(['git', 'init', '--bare', '-q', repo], check=True)
    objects = subprocess.check_output(
        ['git', '-C', main, 'rev-parse', '--path-format=absolute', '--git-path', 'objects'],
        text=True).strip()
    (repo / 'objects/info/alternates').write_text(objects + '\n')


def check_patch(repo, patch):
    def applies(*options):
        result = subprocess.run(['git', '--git-dir', repo, 'apply', '--cached', '--check',
                                 *options, '-'], input=patch, capture_output=True, timeout=60)
        if result.returncode not in (0, 1):
            raise ValueError(result.stderr.decode(errors='replace'))
        return result.returncode == 0

    if applies():
        return 'clean'
    if applies(*EXCLUDE_NOTES):
        return 'exclude release notes'
    return 'conflict'


def select(candidates, main, base):
    selected = []
    with TemporaryDirectory() as tmp:
        repo = Path(tmp) / 'preflight.git'
        init_repo(repo, main)
        subprocess.run(['git', '--git-dir', repo, 'read-tree', base], check=True)
        for item in candidates:
            patch = github.diff(item['number'], item['head'])
            if patch is None:
                item['preflight'] = 'changed during scan'
            elif sum(line.startswith(b'diff --git ') for line in patch.splitlines()) != item['file_count']:
                item['preflight'] = 'incomplete diff'
            else:
                item['preflight'] = check_patch(repo, patch)
                if item['preflight'] != 'conflict':
                    selected.append(item['number'])
                    if len(selected) == 5:
                        break
    return selected
