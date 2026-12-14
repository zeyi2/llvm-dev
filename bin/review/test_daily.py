import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from review import astra, ctit, github, workspace
from review import __main__ as queue


PATCH = b'''+++ b/clang-tools-extra/clang-tidy/modernize/UseBitCastCheck.cpp
+// RUN: %check_clang_tidy %s modernize-use-bit-cast %t
+++ b/clang-tools-extra/docs/ReleaseNotes.md
'''

SUMMARY = '''## Summary
Check handles the sample.
## Critical issues
None found.
## Suggestions
None found.
## Evidence
Local lit passed. CTIT: https://example.org/report
## Verdict: APPROVE
No regressions found.
**Stats**: 0 critical, 0 suggestions, 0 nits across 1 file
**Agents**: Test=0, AST=0, Docs=0, Style=0'''


def reply(role, *args):
    return SUMMARY if role == 'Summary' else 'NO_FINDINGS'


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(workspace, 'REVIEWS', self.root))
        self.enterContext(patch.object(queue, 'QUEUE', self.root / 'queue.json'))
        self.item = dict(number=42, head='a' * 40, author='contributor', preflight='clean')
        self.check = 'modernize-use-bit-cast'
        self.api = self.enterContext(patch.object(github, 'api', side_effect=AssertionError))

    def test_report_requires_exact_sha_and_bot(self):
        issue = dict(number=10, body=f'{ctit.PR}42 {self.check}\n/baseline')
        body = f"<!-- ctit-run sha={self.item['head']} -->\n### Clang-Tidy Integration Test Results"
        valid = dict(user=dict(login='github-actions[bot]'), body=body, html_url='report')
        stale = dict(valid, body=body.replace('a' * 40, 'b' * 40))
        spoof = dict(valid, user=dict(login='other'))
        with patch.object(ctit, 'pages', side_effect=[[issue], [stale, spoof], [issue], [valid, stale]]):
            self.assertEqual(ctit.collect(self.item, PATCH, trigger=True)['status'], 'no matching report')
            self.assertEqual(ctit.collect(self.item, PATCH, trigger=True)['url'], 'report')

    def test_conflict_and_changed_head_do_not_post(self):
        with patch.object(ctit, 'lookup', return_value=None), patch.object(ctit, 'compatible') as check:
            check.return_value = 'pin', False
            self.assertEqual(ctit.collect(self.item, PATCH, trigger=True)['status'], 'conflict')
            check.return_value = 'pin', True
            with patch.object(github, 'diff', return_value=None), self.assertRaises(ValueError):
                ctit.collect(self.item, PATCH, trigger=True)
        self.api.assert_not_called()

    def test_daily_limit_survives_duplicate_and_unknown_post_result(self):
        writes = []

        def api(endpoint, *args):
            if endpoint == 'user':
                return '{"login":"zeyi2"}'
            writes.append((endpoint, args))
            if len(writes) == 1:
                raise TimeoutError
            return '{"number":7}'

        self.api.side_effect = api
        with self.assertRaises(TimeoutError):
            ctit.request(self.item, self.check)
        for n in range(42, 49):
            ctit.request(dict(self.item, number=n), self.check)
        self.assertEqual([url for url, _ in writes], [ctit.REPO + '/issues'] +
                         [ctit.REPO + '/issues', ctit.REPO + '/issues/7/labels'] * 4)
        self.assertEqual(writes[-1][1], ('-f', 'labels[]=test-cpp'))

    def test_pending_result_reaches_review_with_original_docs_and_guidelines(self):
        def build(item, base, main, evidence):
            (evidence / 'build.log').write_text('lit output')
            (evidence / 'full.diff').write_bytes(PATCH)

        pending = dict(status='pending', issue=1, request='test')
        pr = dict(title='test', body='untrusted')
        self.api.side_effect = ['{"sha":"tree"}', '{"sha":"commit"}', '{}', '{"html_url":"PR URL"}']
        base = dict(oid='parent', tree=dict(oid='root'))
        with (patch.object(workspace, 'test_pr', side_effect=build),
              patch.object(ctit, 'collect', return_value=pending),
              patch.object(ctit, 'report', return_value=dict(status='reported', report='results',
                                                             url='https://example.org/report')),
              patch.object(github, 'current_pr', return_value=pr),
              patch.object(github, 'reviewed_heads', return_value=({}, set(), base)),
              patch.object(astra, 'invoke', side_effect=reply) as invoke):
            queue.run_tests(dict(warm_base='base', candidates=[self.item]), [42], daily=True)
        roles = {call.args[0]: call.args[1] for call in invoke.call_args_list}
        self.assertEqual(invoke.call_count, 5)
        self.assertIn('### Macros', roles['Test'])
        self.assertIn('### 11.1 ', roles['AST'])
        self.assertIn('MyST', roles['Docs'])
        self.assertIn('### 2.1 ', roles['Style'])
        role, _, payload, _ = invoke.call_args.args
        self.assertEqual(role, 'Summary')
        self.assertEqual(set(payload['findings']), {'Test', 'AST', 'Docs', 'Style'})
        self.assertEqual(payload['ctit']['report'], 'results')
        self.assertNotIn('full_diff', payload)
        report = (self.root / 'reports/42.md').read_text()
        self.assertIn('head_sha: ' + self.item['head'], report)
        self.assertIn('verdict: APPROVE', report)
        calls = self.api.call_args_list
        self.assertEqual([c.args[0] for c in calls], ['repos/clang-tidy-infra/agentic-review/' + endpoint
                         for endpoint in ('git/trees', 'git/commits', 'git/refs', 'pulls')])
        tree, commit, ref, pull = (c.kwargs['data'] for c in calls)
        self.assertEqual(tree['base_tree'], 'root')
        self.assertEqual([(f['path'], f['content']) for f in tree['tree']], [('reviews/42.md', report)])
        self.assertEqual(commit['parents'], ['parent'])
        self.assertEqual(ref, dict(ref='refs/heads/' + pull['head'], sha='commit'))
        self.assertTrue(pull['head'].startswith('zeyi2/reviews-'))
        self.assertEqual(pull['base'], 'main')
        self.assertEqual(json.loads(next(self.root.glob('logs/*/results.json')).read_text())['42']['ctit'],
                         'reported')

    def test_stale_review_does_not_replace_previous_report(self):
        (self.root / 'reports').mkdir()
        report = self.root / 'reports/42.md'
        report.write_text('previous')
        (self.root / 'full.diff').write_bytes(PATCH)
        (self.root / 'build.log').touch()
        with (patch.object(github, 'current_pr', side_effect=[dict(title='test', body=''), None]),
              patch.object(astra, 'invoke', side_effect=reply),
              self.assertRaisesRegex(ValueError, 'changed during review')):
            astra.review(self.item, self.root, {}, {})
        self.assertEqual(report.read_text(), 'previous')

    def test_partial_and_unsafe_reviews_never_become_reports(self):
        for role, output in [('AST', 'Still working'), ('Docs', '- SEVERITY: Critical'),
                             ('Summary', SUMMARY.split('**Agents**')[0]),
                             ('Summary', SUMMARY.replace('APPROVE', 'REQUEST CHANGES')),
                             ('Summary', SUMMARY.replace('Local lit passed.', '<script>x</script>')),
                             ('Summary', SUMMARY.replace('0 suggestions', '1 suggestion'))]:
            with (self.subTest(output=output),
                  patch.object(github, 'current_pr', return_value=dict(title='test', body='')),
                  patch.object(astra, 'invoke', side_effect=lambda r, *_: output if r == role else reply(r)),
                  self.assertRaises(ValueError)):
                astra.review(self.item, self.root, {}, {})
        self.assertFalse((self.root / 'reports/42.md').exists())

    def test_no_proposal_for_stale_merged_or_open(self):
        with (patch.object(github, 'reviewed_heads', return_value=({1: 'a'}, {(2, 'b')}, {})),
              patch.object(github, 'current_pr', return_value=None) as current):
            queue.propose_reports({1: 'merged', 2: 'pending', 3: 'stale'},
                                  {i: dict(head=h) for i, h in enumerate('abc', 1)}, self.root)
        current.assert_called_once_with(3, 'c')
        self.api.assert_not_called()

    def test_queue_excludes_only_completed_heads(self):
        logs = self.root / 'logs/old'
        logs.mkdir(parents=True)
        done = dict(head='a', status='passed', verdict='COMMENT')
        (logs / 'results.json').write_text(json.dumps({1: done, 2: done, 3: dict(head='a', status='passed')}))
        prs = [dict(number=n, headRefOid=h) for n, h in enumerate('abaaa', 1)]
        with (patch.object(github, 'reviewed_heads', return_value=({}, {(4, 'a'), (5, 'b')}, {})),
              patch.object(github, 'discover', return_value=prs),
              patch.object(queue.ranking, 'evaluate', return_value='eligible for ranking') as rank,
              patch.object(queue.subprocess, 'check_output', return_value='base'),
              patch.object(queue.preflight, 'select', return_value=[])):
            queue.refresh()
        self.assertEqual([c.args[0]['number'] for c in rank.call_args_list], [2, 3, 5])
