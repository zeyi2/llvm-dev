import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from review import astra, workspace
from review import __main__ as queue


def change(path, old='original'):
    return (f'diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n'
            f'@@ -1 +1 @@\n-{old}\n+patched\n').encode()


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.main = root / 'main'
        self.logs = root / 'logs'
        self.logs.mkdir()
        self.reviews = root / 'reviews'
        self.reviews.mkdir()
        self.enterContext(patch.object(workspace, 'REVIEWS', self.reviews))
        self.enterContext(patch.object(queue, 'QUEUE', self.reviews / 'queue.json'))
        subprocess.run(['git', 'init', '-q', self.main], check=True)
        (self.main / 'file.cpp').write_text('original\n')
        workspace.git(self.main, 'add', 'file.cpp')
        tree = workspace.git(self.main, 'write-tree')
        self.base = workspace.git(self.main, '-c', 'user.name=Test', '-c', 'user.email=t@example.org',
                                  'commit-tree', tree, '-m', 'fixture')
        workspace.git(self.main, 'update-ref', workspace.WARM_REF, self.base)
        self.item = dict(number=42, head='abc', file_count=1, preflight='clean')

    def prepare(self, diff=change('file.cpp')):
        with patch.object(workspace.github, 'diff', return_value=diff):
            return workspace.prepare(self.item, self.base, self.main, self.logs)

    def test_reviewer_starts_on_staged_patch(self):
        src, build = self.prepare()
        with patch.object(subprocess, 'check_output', return_value=b'ok') as amp:
            astra.invoke('AST', 'Inspect the checker', self.item, self.logs)
        args, kwargs = amp.call_args
        self.assertIn('--dangerously-allow-all', args[0])
        self.assertEqual(kwargs['cwd'], src)
        self.assertIn('+patched', workspace.git(kwargs['cwd'], 'diff', '--cached'))
        self.assertIn(str(build), kwargs['input'].decode())
        self.assertIn(str(self.logs), kwargs['input'].decode())

    def test_release_notes_and_daily_cleanup(self):
        self.item.update(file_count=2, preflight='exclude release notes')
        diff = change('file.cpp') + change('clang-tools-extra/docs/ReleaseNotes.md')
        src, build = self.prepare(diff)
        self.assertEqual((src / 'file.cpp').read_text(), 'patched\n')
        self.assertEqual((self.main / 'file.cpp').read_text(), 'original\n')
        self.assertFalse((self.main / '.git/worktrees').exists())
        workspace.cleanup(previous_days=True)
        self.assertTrue(build.is_dir())
        os.utime(self.reviews / 'state/pr-42.json', (0, 0))
        workspace.cleanup(dry_run=True)
        self.assertTrue(src.is_dir())
        self.assertEqual(workspace.cleanup(previous_days=True), [])
        self.assertFalse(src.exists())
        self.assertFalse(build.exists())
        self.assertEqual((self.logs / 'full.diff').read_bytes(), diff)
        self.assertEqual(workspace.cleanup(), [])

    def test_protect_manual_changes_and_redirected_build(self):
        src, build = self.prepare()
        (src / 'extra').touch()
        self.assertEqual(workspace.cleanup(), ['pr-42'])
        (src / 'extra').unlink()
        (src / 'file.cpp').write_text('mine')
        self.assertEqual(workspace.cleanup(), ['pr-42'])
        workspace.git(src, 'add', 'file.cpp')
        self.assertEqual(workspace.cleanup(), ['pr-42'])
        build.rename(build.with_name('saved'))
        build.symlink_to(self.main, target_is_directory=True)
        self.assertEqual(workspace.cleanup(), ['pr-42'])
        self.assertEqual((src / 'file.cpp').read_text(), 'mine')
        self.assertTrue((self.main / 'file.cpp').exists())

    def test_changed_head_creates_no_checkout(self):
        with self.assertRaises(ValueError):
            self.prepare(None)
        self.assertFalse((self.reviews / 'worktrees').exists())

    def test_competing_operations_are_rejected(self):
        with queue.exclusive(), self.assertRaises(SystemExit), queue.exclusive():
            self.fail('concurrent operation was allowed')

    def test_failure_is_recorded_and_next_pr_runs(self):
        data = dict(warm_base=self.base, candidates=[self.item, dict(self.item, number=43)])
        with patch.object(workspace, 'test_pr', side_effect=[ValueError('stale'), None]):
            with self.assertRaises(SystemExit):
                queue.run_tests(data, [42, 43])
        results = json.loads(next(self.reviews.glob('logs/*/results.json')).read_text())
        self.assertEqual(results['42']['status'], 'failed')
        self.assertEqual(results['43']['status'], 'passed')
