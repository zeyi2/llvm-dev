"""Select and test clang-tidy PRs. Only daily opens CTIT issues and report PRs."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import astra, ctit, github, preflight, ranking, workspace

ROOT = workspace.ROOT
MAIN = Path(os.getenv('LLVM_MAIN_REPO', ROOT.parent / 'llvm-project'))
QUEUE = ROOT / 'reviews' / 'queue.json'


def refresh():
    now = datetime.now(UTC).replace(microsecond=0)
    reviewed, pending, _ = github.reviewed_heads()
    local = set()
    for path in (QUEUE.parent / 'logs').glob('*/results.json'):
        for number, result in json.loads(path.read_text()).items():
            if result.get('verdict') and result['status'] == 'passed' and not result.get('review_error'):
                local.add((int(number), result['head']))
    candidates, skipped = [], {}
    for pr in github.discover(now - ranking.WINDOW):
        key = pr['number'], pr['headRefOid']
        if key in pending or key in local:
            skipped[pr['number']] = 'open report PR' if key in pending else 'already reviewed locally'
            continue
        result = ranking.evaluate(pr, reviewed, now)
        if isinstance(result, str):
            skipped[pr['number']] = result
        else:
            result['previous_head'] = reviewed.get(pr['number'])
            candidates.append(result)
    candidates.sort(key=lambda c: (-c['score'], -c['pending_days'], c['number']))
    base = subprocess.check_output([ROOT / 'bin/wt', 'warm-base'], text=True,
                                   env=dict(os.environ, LLVM_MAIN_REPO=str(MAIN))).split()[0]
    selected = preflight.select(candidates, MAIN, base)
    return dict(generated_at=now.isoformat(), warm_base=base, selected=selected,
                candidates=candidates, skipped=skipped)


@contextmanager
def exclusive():
    workspace.check_roots()
    QUEUE.parent.mkdir(exist_ok=True)
    with QUEUE.with_suffix('.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit('Another llvm-review operation is running')
        yield


def save_json(path, data):
    with NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
        json.dump(data, out, indent=2, ensure_ascii=False)
        out.write('\n')
    os.replace(out.name, path)


def update():
    data = refresh()
    save_json(QUEUE, data)
    return data


ERRORS = (OSError, ValueError, KeyError, subprocess.SubprocessError)


def finish_reviews(batch, logs, results):
    reports = {}
    # Build time overlaps remote runs. Give all outstanding issues one shared
    # grace period, not a separate timeout per PR.
    deadline = time.monotonic() + 1200
    while batch:
        for number, (item, evidence, integration) in list(batch.items()):
            result = results[number]
            if integration['status'] == 'pending':
                try:
                    update = ctit.report(item, integration['issue'], integration['request'])
                    if update['status'] != 'no matching report':
                        integration.update(update)
                except ERRORS as exc:
                    integration.update(status='unavailable', error=str(exc))
                if integration['status'] == 'pending' and time.monotonic() < deadline:
                    continue
            del batch[number]
            result['ctit'] = integration['status']
            try:
                (evidence / 'ctit.json').write_text(json.dumps(integration, indent=2, ensure_ascii=False))
                if result['status'] != 'passed' or integration['status'] in ('unavailable', 'failed', 'pending'):
                    raise ValueError('Build, lit or CTIT incomplete')
                result['verdict'], reports[number] = astra.review(item, evidence, result, integration)
                print(f"#{number}: {result['verdict']}", flush=True)
            except ERRORS as exc:
                result['review_error'] = str(exc)
            save_json(logs / 'results.json', results)
        if batch:
            time.sleep(max(0, min(120, deadline - time.monotonic())))
    return reports


def propose_reports(reports, results, logs):
    reviewed, pending, base = github.reviewed_heads()
    ready = {}
    for n, report in reports.items():
        head = results[n]['head']
        if reviewed.get(n) == head or (n, head) in pending or not github.current_pr(n, head):
            print(f'#{n}: stale or already submitted, skipping', flush=True)
            continue
        ready[n] = report
    if ready:
        url = github.propose(ready, base, logs.name)
        print(f'Report PR: {url}', flush=True)
        (logs / 'report-pr.txt').write_text(url + '\n')


def run_tests(data, numbers, *, daily=False):
    stamp = datetime.now(workspace.SHANGHAI).strftime('%Y%m%d-%H%M%S')
    logs = QUEUE.parent / 'logs' / stamp
    logs.mkdir(parents=True)
    results, batch = {}, {}
    for item in data['candidates']:
        number = item['number']
        if number not in numbers:
            continue
        evidence = logs / f'pr-{number}'
        evidence.mkdir()
        print(f'#{number}: {evidence}', flush=True)
        result = dict(head=item['head'], base=data['warm_base'], preflight=item['preflight'])
        try:
            workspace.test_pr(item, data['warm_base'], MAIN, evidence)
            result['status'] = 'passed'
        except ERRORS as exc:
            result['status'] = 'failed'
            result['error'] = str(exc)
        if daily and (evidence / 'build.log').is_file():
            try:
                integration = ctit.collect(item, (evidence / 'full.diff').read_bytes(),
                                           trigger=result['status'] == 'passed')
            except ERRORS as exc:
                integration = dict(status='unavailable', error=str(exc))
            result['ctit'] = integration['status']
            batch[number] = item, evidence, integration
        results[number] = result
        save_json(logs / 'results.json', results)
        print(f"#{number}: {result['status']}", flush=True)
    reports = finish_reviews(batch, logs, results)
    if daily and reports:
        propose_reports(reports, results, logs)
    if any(r['status'] == 'failed' or 'review_error' in r or r.get('ctit') == 'unavailable'
           for r in results.values()):
        sys.exit(f'Some checks failed; see {logs}/results.json')


def main():
    parser = argparse.ArgumentParser(prog='llvm-review', description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('refresh', help='refresh the shortlist without building')
    commands.add_parser('show', help='display the last successful shortlist offline')
    commands.add_parser('run', help='refresh, clean previous days and test selected PRs')
    commands.add_parser('daily', help='run tests, request CTIT runs and open an agentic-review report PR')
    test = commands.add_parser('test', help='test one selected PR from the saved queue')
    test.add_argument('number', type=int)
    clean = commands.add_parser('cleanup', help='remove registered review trees, including today')
    clean.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if args.command in ('show', 'test') and not QUEUE.exists():
        parser.error('No queue yet. Run llvm-review refresh first.')
    if args.command == 'show':
        show(json.loads(QUEUE.read_text()))
        return
    with exclusive():
        if args.command == 'cleanup':
            if workspace.cleanup(dry_run=args.dry_run):
                sys.exit('Some worktrees need manual inspection')
        elif args.command == 'test':
            data = json.loads(QUEUE.read_text())
            if args.number not in data['selected']:
                parser.error('PR is not in the current selection')
            run_tests(data, [args.number])
        else:
            data = update()
            show(data)
            if args.command in ('run', 'daily'):
                kept = workspace.cleanup(previous_days=True)
                run_tests(data, data['selected'], daily=args.command == 'daily')
                if kept:
                    sys.exit('Some worktrees need manual inspection')


def show(data):
    print(f"{data['generated_at']} | warm-base {data['warm_base'][:12]} | "
          f"{len(data['candidates'])} ranked | {len(data['selected'])} selected")
    for item in data['candidates']:
        if item['number'] in data['selected']:
            title = ''.join(c for c in item['title'] if c.isprintable())
            print(f"#{item['number']} {item['score']:5.2f}  {item['pending_days']}d pending  "
                  f"[{item['preflight']}] {title}")
    print(QUEUE)


if __name__ == '__main__':
    main()
