"""Read LLVM PRs and propose reports in agentic-review."""

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor


SEARCH = '''
query($q: String!, $endCursor: String) {
  search(query: $q, type: ISSUE, first: 100, after: $endCursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { number } }
  }
}'''

DETAILS = '''
query($n: Int!) {
  repository(owner: "llvm", name: "llvm-project") {
    pullRequest(number: $n) {
      number title state isDraft author { login } createdAt headRefOid reviewDecision
      files(first: 100) { pageInfo { hasNextPage } nodes { path changeType } }
      comments(last: 100) { pageInfo { hasPreviousPage } nodes { author { login } createdAt body } }
      reviews(last: 100) { pageInfo { hasPreviousPage } nodes {
        author { login } submittedAt body state comments(first: 1) { totalCount }
      } }
      reviewThreads(last: 100) { pageInfo { hasPreviousPage } nodes {
        comments(last: 50) { pageInfo { hasPreviousPage } nodes { author { login } createdAt body } }
      } }
      commits(last: 100) { pageInfo { hasPreviousPage } nodes { commit {
        authoredDate committedDate author { user { login } } parents(first: 1) { totalCount }
      } } }
      timelineItems(last: 100, itemTypes: [READY_FOR_REVIEW_EVENT, REVIEW_REQUESTED_EVENT]) {
        pageInfo { hasPreviousPage }
        nodes {
          ... on ReadyForReviewEvent { createdAt }
          ... on ReviewRequestedEvent { createdAt actor { login } requestedReviewer { ... on User { login } } }
        }
      }
    }
  }
}'''

REPORTS = '''
query {
  repository(owner: "clang-tidy-infra", name: "agentic-review") {
    ref(qualifiedName: "refs/heads/main") { target { oid ... on Commit { tree { oid } } } }
    pullRequests(states: OPEN, baseRefName: "main", first: 100) {
      pageInfo { hasNextPage }
      nodes { headRefOid files(first: 100) { pageInfo { hasNextPage } nodes { path changeType } } }
    }
    object(expression: "main:reviews") {
      ... on Tree { entries { name object { ... on Blob { text } } } }
    }
  }
}'''


def api(*args, data=None):
    if data is not None:
        return subprocess.check_output(['gh', 'api', *args, '--input', '-'], timeout=90,
                                       input=json.dumps(data).encode())
    return subprocess.check_output(['gh', 'api', *args], timeout=90)


def reviewed_heads():
    repo = json.loads(api('graphql', '-f', 'query=' + REPORTS))['data']['repository']
    heads = {}
    for entry in repo['object']['entries']:
        name = re.fullmatch(r'(\d+)\.md', entry['name'])
        if name:
            sha = re.search(r'(?m)^head_sha: ([0-9a-f]{40})$', entry['object']['text'])
            if not sha:
                raise ValueError(f"Missing head_sha in reviews/{entry['name']}")
            heads[int(name[1])] = sha[1]
    pulls = repo['pullRequests']
    if pulls['pageInfo']['hasNextPage'] or any(p['files']['pageInfo']['hasNextPage'] for p in pulls['nodes']):
        raise ValueError('Incomplete list of open report PRs')
    pending = set()
    for pull in pulls['nodes']:
        for file in pull['files']['nodes']:
            match = re.fullmatch(r'reviews/(\d+)\.md', file['path'])
            if match and file['changeType'] != 'DELETED':
                text = api(f"repos/clang-tidy-infra/agentic-review/contents/{file['path']}?ref={pull['headRefOid']}",
                           '-H', 'Accept: application/vnd.github.raw').decode()
                sha = re.search(r'(?m)^head_sha: ([0-9a-f]{40})$', text.partition('\n---\n')[0])
                if sha:
                    pending.add((int(match[1]), sha[1]))
    return heads, pending, repo['ref']['target']


def propose(reports, base, stamp):
    # Create a new ref only. Never update an existing branch, even on retries.
    repo = 'repos/clang-tidy-infra/agentic-review'
    branch = f'zeyi2/reviews-{stamp}'
    title = 'Add clang-tidy reviews for LLVM PRs ' + ', '.join(str(n) for n in reports)
    files = [dict(path=f'reviews/{int(n)}.md', mode='100644', type='blob', content=text)
             for n, text in reports.items()]
    tree = json.loads(api(repo + '/git/trees', data=dict(base_tree=base['tree']['oid'], tree=files)))
    commit = json.loads(api(repo + '/git/commits', data=dict(message=title, tree=tree['sha'],
                                                            parents=[base['oid']])))
    api(repo + '/git/refs', data=dict(ref='refs/heads/' + branch, sha=commit['sha']))
    return json.loads(api(repo + '/pulls', data=dict(title=title, head=branch, base='main',
                                                     body='Please verify the reports before merging.')))['html_url']


def details(number):
    result = api('graphql', '-f', 'query=' + DETAILS, '-F', f'n={number}')
    return json.loads(result)['data']['repository']['pullRequest']


def discover(since):
    # updated: is only a coarse prefilter. Ranking checks actual author events.
    query = f'repo:llvm/llvm-project is:pr is:open draft:false -author:zeyi2 updated:>={since.date()}'
    numbers = set()
    for term in ('label:clang-tidy', '"clang-tidy" in:title', 'tidy in:title'):
        result = api('graphql', '--paginate', '--slurp', '-f', 'query=' + SEARCH,
                     '-f', f'q={query} {term}')
        for page in json.loads(result):
            search = page['data']['search']
            if search['issueCount'] > 1000:
                raise ValueError('GitHub search limit exceeded')
            numbers.update(pr['number'] for pr in search['nodes'])
    with ThreadPoolExecutor(max_workers=3) as workers:
        return list(workers.map(details, sorted(numbers)))


def current_pr(number, sha):
    current = json.loads(api(f'repos/llvm/llvm-project/pulls/{number}'))
    if (current['state'] != 'open' or current['draft'] or current['head']['sha'] != sha
            or current['user']['login'].lower() == 'zeyi2'):
        return None
    return current


def diff(number, sha):
    patch = api(f'repos/llvm/llvm-project/pulls/{number}', '-H', 'Accept: application/vnd.github.diff')
    return patch if current_pr(number, sha) else None
