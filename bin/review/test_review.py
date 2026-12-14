import subprocess
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from review import __main__ as queue
from review import preflight, ranking

NOW = datetime(2026, 12, 14, tzinfo=UTC)


def ago(days):
    return (NOW - timedelta(days=days)).strftime('%Y-%m-%dT%H:%M:%SZ')


def comment(days, who, body):
    return dict(createdAt=ago(days), author={'login': who}, body=body)


class RankingTests(unittest.TestCase):
    def setUp(self):
        self.pr = dict(number=42, author={'login': 'alice'}, title='Update foo',
                       createdAt=ago(120), state='OPEN', isDraft=False, headRefOid='new',
                       reviewDecision=None)
        for key in ('files', 'comments', 'reviews', 'reviewThreads', 'commits', 'timelineItems'):
            self.pr[key] = dict(nodes=[], pageInfo={'hasPreviousPage': False})
        self.pr['files']['nodes'].append(dict(path='clang-tools-extra/test/clang-tidy/foo.cpp',
                                             changeType='MODIFIED'))
        self.comments = self.pr['comments']['nodes']

    def rank(self):
        return ranking.evaluate(self.pr, {42: 'old'}, NOW)

    def test_author_window_and_capped_score(self):
        self.comments.extend([comment(1, 'llvmbot', 'ping'), comment(91, 'alice', 'ping')])
        self.assertEqual(self.rank(), 'inactive')
        self.comments.append(comment(90, 'alice', '> ping\n\nUpdated tests'))
        self.assertEqual(self.rank()['score'], 75)
        self.comments.extend([comment(2, 'alice', 'PTAL'), comment(1, 'alice', 'ping')])
        self.assertEqual(self.rank()['score'], 90)
        self.assertEqual(self.rank()['pending_days'], 120)

    def test_waiting_changes_direction_only_once(self):
        self.pr['reviewDecision'] = 'CHANGES_REQUESTED'
        self.comments.extend([comment(30, 'alice', 'ping'), comment(20, 'vbvictor', 'Please fix')])
        self.assertEqual(self.rank(), 'waiting for author or unclear')
        self.comments.extend([comment(15, 'alice', 'Fixed'), comment(3, 'alice', 'More tests')])
        self.assertEqual(self.rank()['pending_days'], 15)
        self.assertEqual(self.rank()['points']['ping'], 0)

    def test_automatic_request_and_merge_do_not_revive(self):
        self.pr['timelineItems']['nodes'].append(dict(createdAt=ago(120), actor={'login': 'alice'},
                                                      requestedReviewer={'login': 'zeyi2'}))
        self.pr['commits']['nodes'].append(dict(commit=dict(author={'user': self.pr['author']},
            authoredDate=ago(1), committedDate=ago(1), parents={'totalCount': 2})))
        self.assertEqual(self.rank(), 'inactive')
        self.pr['timelineItems']['nodes'][0]['createdAt'] = ago(1)
        self.assertEqual(self.rank()['points']['ping'], 15)

    def test_scope_and_current_head(self):
        self.pr['createdAt'] = ago(7)
        self.assertIsInstance(self.rank(), dict)
        self.pr['files']['nodes'].append(dict(path='clang/lib/Sema/a.cpp', changeType='MODIFIED'))
        self.assertEqual(self.rank(), 'incidental or unrelated')
        self.pr['title'] = '[clang-tidy] fix crash'
        self.assertEqual(self.rank()['points']['risk'], 10)
        self.pr['headRefOid'] = 'old'
        self.assertEqual(self.rank(), 'already reviewed')
        self.pr['author']['login'] = 'zeyi2'
        self.assertEqual(self.rank(), 'ineligible')


class QueueTests(unittest.TestCase):
    def test_failed_refresh_preserves_last_queue(self):
        with TemporaryDirectory() as tmp, patch.object(queue, 'QUEUE', Path(tmp) / 'queue.json'):
            queue.QUEUE.write_text('previous')
            with patch.object(queue.github, 'reviewed_heads', side_effect=OSError), self.assertRaises(OSError):
                queue.update()
            self.assertEqual(queue.QUEUE.read_text(), 'previous')

    def test_preflight_isolated_and_backfills_to_five(self):
        def change(path, before):
            return (f'diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n'
                    f'@@ -1 +1 @@\n-{before}\n+after\n').encode()

        with TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(['git', 'init', '-q', repo], check=True)
            (repo / 'foo.cpp').write_text('before\n')
            subprocess.run(['git', '-C', repo, 'add', 'foo.cpp'], check=True)
            base = subprocess.check_output(['git', '-C', repo, 'write-tree'], text=True).strip()
            index = repo / '.git/index'
            original = index.read_bytes()
            good = change('foo.cpp', 'before')
            notes = change('clang-tools-extra/docs/ReleaseNotes.rst', 'old')
            rows = [dict(number=n, head='sha', file_count=2 if n == 2 else 1) for n in range(10)]
            patches = [None, change('foo.cpp', 'wrong'), good + notes, b'', good, good, good, good]
            with patch.object(preflight.github, 'diff', side_effect=patches):
                self.assertEqual(preflight.select(rows, repo, base), [2, 4, 5, 6, 7])
            self.assertEqual(rows[1]['preflight'], 'conflict')
            self.assertEqual(rows[2]['preflight'], 'exclude release notes')
            self.assertEqual(index.read_bytes(), original)
            self.assertEqual((repo / 'foo.cpp').read_text(), 'before\n')
