"""Read CTIT reports and request missing runs only on the CTIT issue tracker."""

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from . import github, workspace

REPO = 'repos/clang-tidy-infra/CTIT'
PR = 'https://github.com/llvm/llvm-project/pull/'
MARKER = re.compile(r'^<!-- ctit-run sha=([a-f0-9]{40}) -->')


def check_name(patch):
    # Only request an individual check named by a lit invocation and backed by
    # its own changed implementation. Never pass through options or globs.
    text = patch.decode(errors='replace')
    checks = set(re.findall(r'^[+ ]// RUN: .*%s ([a-z][a-z0-9-]+) %t', text, re.M))
    paths = re.findall(r'^\+\+\+ b/clang-tools-extra/clang-tidy/([a-z0-9]+)/([a-zA-Z0-9]+)Check\.(?:cpp|h)$',
                       text, re.M)
    matches = [c for c in checks if any(c.replace('-', '') == module + stem.lower()
                                        for module, stem in paths)]
    return matches[0] if len(matches) == 1 else None


def pages(endpoint):
    data = github.api('--paginate', '--slurp', f'{REPO}/issues{endpoint}')
    return [row for page in json.loads(data) for row in page]


def lookup(item, check):
    prefix = f"{PR}{item['number']} "
    issues = [i for i in pages('?state=all&per_page=100') if 'pull_request' not in i
              and ' '.join((i['body'] or '').strip().split()[:2]) == prefix + check]
    if not issues:
        return None
    result = None
    for issue in issues:
        candidate = report(item, issue['number'], issue['body'])
        if candidate['status'] == 'reported':
            return candidate
        if not result or candidate['status'] == 'pending':
            result = candidate
    return result


def report(item, number, request_body):
    result = dict(status='no matching report', issue=number, request=request_body)
    for comment in reversed(pages(f'/{number}/comments?per_page=100')):
        if comment['user']['login'] != 'github-actions[bot]':
            continue
        body = comment['body'] or ''
        marker = MARKER.match(body)
        if (marker and marker[1] == item['head']
                and '### Clang-Tidy Integration Test Results' in body):
            return dict(status='reported', issue=number, url=comment['html_url'],
                        request=request_body, report=body)
        if body.startswith(('Run failed:', 'Run cancelled:')):
            result['status'] = 'failed'
        elif body.startswith('<!-- ctit-run -->') and 'Run started:' in body:
            result['status'] = 'pending'
    return result


def compatible(patch):
    pin = json.loads(github.api(f'{REPO}/contents/llvm-project'))['sha']
    if not re.fullmatch('[a-f0-9]{40}', pin):
        raise ValueError('Invalid CTIT pin')
    repo = workspace.REVIEWS / 'repo.git'
    git = ['git', '-C', repo]
    if subprocess.run([*git, 'cat-file', '-e', pin]).returncode:
        subprocess.run([*git, 'fetch', '--no-tags', '--no-write-fetch-head', '--no-auto-maintenance',
                        '--negotiation-tip=' + workspace.WARM_REF,
                        'https://github.com/llvm/llvm-project.git', pin], check=True, timeout=180)
    # Mirror CTIT's apply_patch.sh, using a disposable index instead of a checkout.
    with TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp) / 'index'))
        subprocess.run([*git, 'read-tree', pin], env=env, check=True)
        rc = subprocess.run([*git, 'apply', '--cached', '--check', '--exclude=*/test/*',
                             '--exclude=*.rst', '--exclude=*.md', '-'], env=env, input=patch,
                            timeout=60).returncode
    return pin, rc == 0


def request(item, check):
    if json.loads(github.api('user'))['login'] != 'zeyi2':
        raise ValueError('Unexpected GitHub account')
    day = datetime.now(workspace.SHANGHAI).date().isoformat()
    ledger = workspace.REVIEWS / 'ctit' / day
    ledger.mkdir(parents=True, exist_ok=True)
    key = ledger / f"{item['number']}-{check}"
    if key.exists() or len(list(ledger.iterdir())) >= 5:
        return dict(status='already reserved or daily limit reached')
    # The queue lock serializes reservations. A timeout can mean GitHub accepted
    # the write, so never refund a reservation or retry a POST automatically.
    key.touch(exist_ok=False)
    body = f"{PR}{item['number']} {check}\n\n<!-- ctit-nightly sha={item['head']} -->"
    issue = json.loads(github.api(f'{REPO}/issues', '-f', f'title=[Test] {check}', '-f', 'body=' + body))
    number = int(issue['number'])
    key.write_text(str(number))
    github.api(f'{REPO}/issues/{number}/labels', '-f', 'labels[]=test-cpp')
    return dict(status='pending', issue=number, request=body)


def collect(item, patch, *, trigger):
    check = check_name(patch)
    if not check:
        return dict(status='no unambiguous check')
    existing = lookup(item, check)
    if existing:
        return dict(check=check, **existing)
    pin, applies = compatible(patch)
    result = dict(check=check, pin=pin, status='eligible' if applies else 'conflict')
    if applies and trigger:
        if github.diff(item['number'], item['head']) != patch:
            raise ValueError('PR changed before CTIT request')
        result.update(request(item, check))
    return result
