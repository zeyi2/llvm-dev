"""Eligibility and scoring. All times are UTC and relative to one snapshot."""

import re
from datetime import datetime, timedelta

WINDOW = timedelta(days=90)
MAINTAINERS = {'zeyi2', 'vbvictor'}
BOTS = {'llvmbot', 'llvmorg-github-actions', 'github-actions', 'copilot-pull-request-reviewer'}
TIDY = 'clang-tools-extra/clang-tidy/'
PATHS = (TIDY, 'clang-tools-extra/test/clang-tidy/', 'clang-tools-extra/unittests/clang-tidy/',
         'clang-tools-extra/docs/clang-tidy/', 'clang-tools-extra/docs/clang-tidy.')
PING = re.compile(r'\b(ping|ptal|re-?review|another look|take a look|please review)\b', re.I)


def login(actor):
    return (actor or {}).get('login', '')


def in_scope(title, paths):
    # A compiler change that only adjusts a tidy test is incidental.
    if any(path.startswith(TIDY) for path in paths):
        return True
    if re.search(r'\bclang[- ]tidy\b', title, re.I) and any(
            path.startswith('clang-tools-extra/') for path in paths):
        return True
    return any(path.startswith(PATHS) for path in paths) and all(
        path.startswith((*PATHS, 'clang-tools-extra/docs/ReleaseNotes.')) for path in paths)


def activity(pr):
    author = login(pr['author'])
    ready = pr['createdAt']
    actions = [(ready, 'opened')]
    feedback = []
    comments = list(pr['comments']['nodes'])
    for thread in pr['reviewThreads']['nodes']:
        comments.extend(thread['comments']['nodes'])
    for review in pr['reviews']['nodes']:
        if review['submittedAt'] and (review['state'] != 'COMMENTED' or review['body'].strip()
                                      or review['comments']['totalCount']):
            comments.append(dict(review, createdAt=review['submittedAt']))
    for comment in comments:
        who = login(comment['author'])
        when = comment['createdAt']
        if who == author:
            text = re.sub(r'(?m)^\s*>.*$', '', comment['body']).strip()
            if text:
                actions.append((when, 'ping' if PING.search(text) else 'reply'))
        elif who and who not in BOTS and not who.endswith('[bot]'):
            feedback.append((when, who, comment.get('state', 'COMMENTED')))

    for node in pr['commits']['nodes']:
        commit = node['commit']
        if (login((commit['author'] or {}).get('user')) == author
                and commit['parents']['totalCount'] == 1 and commit['authoredDate'] >= pr['createdAt']):
            actions.append((commit['committedDate'], 'commit'))

    owners = [event for event in feedback if event[1] in MAINTAINERS]
    last = max(owners, default=('', '', ''))
    for event in pr['timelineItems']['nodes']:
        when = event['createdAt']
        if 'actor' not in event:
            ready = when
            actions.append((when, 'ready'))
        elif login(event['actor']) == author and login(event['requestedReviewer']) in MAINTAINERS:
            # CODEOWNERS auto-requests at open/ready are attributed to the author too.
            elapsed = datetime.fromisoformat(when) - datetime.fromisoformat(ready)
            if last[0] or elapsed > timedelta(days=1):
                actions.append((when, 'request'))
    return ready, sorted(actions), sorted(feedback), last


def risk(pr):
    title = pr['title'].lower()
    if re.search(r'\b(crash\w*|assertion|infinite loop|invalid code|miscompil\w*|wrong code)\b', title):
        return 10
    if re.search(r'\b(fix\w*|false positives?|false negatives?|fp|fn|regression)\b', title):
        return 5
    return 5 if any(f['changeType'] == 'ADDED' and f['path'].endswith('Check.cpp')
                    for f in pr['files']['nodes']) else 0


def evaluate(pr, reviewed, now):
    """Return a scored candidate or a reason to leave it out of today's queue."""
    author = login(pr['author'])
    if pr['state'] != 'OPEN' or pr['isDraft'] or not author or author == 'zeyi2':
        return 'ineligible'
    if reviewed.get(pr['number']) == pr['headRefOid']:
        return 'already reviewed'
    connections = [pr[k] for k in ('files', 'comments', 'reviews', 'reviewThreads', 'commits', 'timelineItems')]
    connections.extend(t['comments'] for t in pr['reviewThreads']['nodes'])
    if any(any(c['pageInfo'].values()) for c in connections):
        return 'incomplete history'
    files = [f['path'] for f in pr['files']['nodes']]
    if not in_scope(pr['title'], files):
        return 'incidental or unrelated'

    ready, actions, feedback, last = activity(pr)
    since = (now - WINDOW).isoformat(timespec='seconds').replace('+00:00', 'Z')
    if actions[-1][0] < since:
        return 'inactive'
    waiting = [(t, kind) for t, kind in actions if t >= ready and t > last[0]]
    if pr['reviewDecision'] == 'APPROVED' or (not waiting and last[2] == 'APPROVED'):
        return 'approved'
    if not waiting or (feedback and pr['reviewDecision'] == 'CHANGES_REQUESTED'
                       and feedback[-1][0] >= actions[-1][0]):
        return 'waiting for author or unclear'

    opened = now - datetime.fromisoformat(pr['createdAt'])
    pending = now - datetime.fromisoformat(waiting[0][0])
    ping = any(t >= since and kind in ('ping', 'request') for t, kind in waiting)
    points = {
        'pending': round(40 * min(pending / WINDOW, 1), 2),
        'open': round(20 * min(opened / WINDOW, 1), 2),
        'no_feedback': 0 if feedback else 15,
        'ping': 15 if ping else 0,
        'risk': risk(pr),
    }
    return dict(number=pr['number'], title=pr['title'], author=author, head=pr['headRefOid'],
                open_days=opened.days, pending_days=pending.days, last_maintainer=last[0] or None,
                last_activity=actions[-1][0], points=points, score=round(sum(points.values()), 2),
                file_count=len(files), preflight='not checked')
