"""One disposable, detached checkout per PR. No development worktrees or refs."""

import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import github, preflight

ROOT = Path(__file__).resolve().parents[2]
REVIEWS = ROOT / 'reviews'
WARM_REF = 'refs/llvm-dev/warm-base'
SHANGHAI = ZoneInfo('Asia/Shanghai')


def git(path, *args, patch=None):
    return subprocess.check_output(['git', '-C', path, *args], input=patch).decode().strip()


def wt(command, name, *args):
    # wt already accepts independent roots. Keep its prune and remove local too.
    env = dict(os.environ, LLVM_DEV_ROOT=str(REVIEWS), LLVM_MAIN_REPO=str(REVIEWS / 'repo.git'),
               LLVM_WARM_BASE_REF=WARM_REF)
    subprocess.run([ROOT / 'bin/wt', command, name, *args], env=env, check=True)


def paths(name):
    return REVIEWS / 'worktrees' / name, REVIEWS / 'builds' / name


def check_roots():
    for directory in ('.', 'worktrees', 'builds', 'repo.git', 'state', 'logs', 'ctit', 'reports'):
        path = REVIEWS / directory
        if path.resolve() != path:
            raise ValueError(f'Refusing redirected review path: {path}')


def remove(marker, dry_run):
    name = marker.stem
    if not re.fullmatch(r'pr-[0-9]+', name) or marker.is_symlink():
        raise ValueError('invalid registration')
    record = json.loads(marker.read_text())
    src, build = paths(name)
    for path, key in ((src, 'source_inode'), (build, 'build_inode')):
        if path.is_symlink() or not path.is_dir() or path.stat().st_ino != record[key]:
            raise ValueError(f'replaced or missing {path}')
    if (git(src, 'rev-parse', '--absolute-git-dir') != str(REVIEWS / 'repo.git/worktrees' / name)
            or git(src, 'branch', '--show-current') or git(src, 'rev-parse', 'HEAD') != record['base']
            or git(src, 'diff', '--cached', '--name-only', '-z', record['tree'])
            or git(src, 'diff', '--name-only', '-z')
            or git(src, 'ls-files', '--others', '-z')):
        raise ValueError('checkout or local files changed')
    if dry_run:
        print(f'Would remove {src} and {build}')
        return
    # Reverse only the recorded staged patch. Never force removal of a dirty tree.
    patch = subprocess.check_output(['git', '-C', src, 'diff', '--cached', '--binary', '--no-ext-diff'])
    if patch:
        git(src, 'apply', '--index', '--reverse', '-', patch=patch)
    wt('remove', name)
    marker.unlink()


def cleanup(*, dry_run=False, previous_days=False):
    check_roots()
    today = datetime.now(SHANGHAI).date()
    kept = []
    for marker in sorted((REVIEWS / 'state').glob('*.json')):
        try:
            if previous_days and datetime.fromtimestamp(marker.lstat().st_mtime, SHANGHAI).date() >= today:
                continue
            remove(marker, dry_run)
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
            print(f'Kept {marker.stem}: {exc}', flush=True)
            kept.append(marker.stem)
    return kept


def prepare(item, base, main, evidence):
    check_roots()
    name = f"pr-{int(item['number'])}"
    src, build = paths(name)
    marker = REVIEWS / 'state' / f'{name}.json'
    if any(p.exists() or p.is_symlink() for p in (src, build, marker)):
        raise FileExistsError(f'{name} already exists; inspect before cleanup')
    patch = github.diff(item['number'], item['head'])
    if not patch or sum(line.startswith(b'diff --git ') for line in patch.splitlines()) != item['file_count']:
        raise ValueError('PR changed or diff incomplete')
    (evidence / 'full.diff').write_bytes(patch)
    repo = REVIEWS / 'repo.git'
    if not repo.exists():
        preflight.init_repo(repo, main)
    if git(main, 'rev-parse', WARM_REF) != base:
        raise ValueError('Warm base changed; refresh the queue')
    git(repo, 'update-ref', WARM_REF, base)
    wt('new', name, '--detach', '--no-configure')
    build.mkdir()
    options = preflight.EXCLUDE_NOTES if item['preflight'] == 'exclude release notes' else ()
    marker.parent.mkdir(exist_ok=True)
    record = dict(base=base, tree=git(src, 'rev-parse', 'HEAD^{tree}'),
                  source_inode=src.stat().st_ino, build_inode=build.stat().st_ino)
    marker.write_text(json.dumps(record))
    git(src, 'apply', '--index', *options, '-', patch=patch)
    record['tree'] = git(src, 'write-tree')
    marker.write_text(json.dumps(record))
    return src, build


def sandbox(src, build):
    # The overlay reads the warmed cache but drops all writes on exit. A private
    # loopback network keeps this sccache daemon away from the user's server.
    return [
        'bwrap', '--die-with-parent', '--new-session', '--unshare-all', '--unshare-user',
        '--unshare-net', '--disable-userns',
        '--clearenv', '--setenv', 'PATH', f'{ROOT}/bin:/usr/bin', '--setenv', 'HOME', '/tmp',
        '--setenv', 'LANG', 'C.UTF-8', '--setenv', 'SCCACHE_DIR', '/cache',
        '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
        '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib', '/lib64',
        '--dev', '/dev', '--proc', '/proc', '--tmpfs', '/tmp', '--chdir', '/tmp',
        '--ro-bind', ROOT / 'bin', ROOT / 'bin', '--ro-bind', ROOT / 'cmake', ROOT / 'cmake',
        '--ro-bind', Path(__file__).with_name('build.sh'), '/build.sh',
        '--ro-bind', src, src, '--bind', build, build,
        '--overlay-src', ROOT / 'cache/sccache', '--tmp-overlay', '/cache', '--',
    ]


def test_pr(item, base, main, evidence):
    if shutil.disk_usage(REVIEWS).free < 12 * 1024**3:
        raise OSError('Less than 12 GiB free; skipping review build')
    src, build = prepare(item, base, main, evidence)
    with (evidence / 'build.log').open('wb') as log:
        subprocess.run([*sandbox(src, build), 'bash', '/build.sh', src, build], env={'PATH': '/usr/bin'},
                       stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=1800)
