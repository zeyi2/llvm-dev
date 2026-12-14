"""Run local Astra reviewers in the PR's patched worktree."""

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from . import github, workspace

SKILL = workspace.ROOT / 'skills/reviewing-clang-tidy'


def prompts():
    skill = (SKILL / 'SKILL.md').read_text()
    rules = (SKILL / 'reference/review-guidelines.md').read_text()
    sections = {m[1]: m[0] for m in re.finditer(r'(?ms)^## (\d+)\..*?(?=^## \d+\.|\Z)', rules)}
    common = skill.split('## Step 1:', 1)[1].partition('## Step 2:')[0]
    notes = skill.partition('## Important Notes')[2]
    roles = {}
    for role, ids, template in re.findall(r'(?ms)^```review (\w+)([ 0-9]*)\n(.*?)^```$', skill):
        parts = [common, notes, template, *(sections[i] for i in ids.split())]
        if role == 'Test':
            parts.append((SKILL / 'reference/robust-check-guidelines.md').read_text())
        roles[role] = '\n'.join(parts)
    if roles.keys() != {'Test', 'AST', 'Docs', 'Style', 'Summary'}:
        raise ValueError('Missing review templates in SKILL.md')
    return roles


def invoke(role, instructions, payload, evidence):
    src, build = workspace.paths(f"pr-{payload['number']}")
    prompt = (f'{instructions}\n\nBuild directory: {build}\nEvidence directory: {evidence}\n'
              f'PR data:\n{json.dumps(payload, ensure_ascii=False)}')
    with (evidence / f'{role}.log').open('wb') as log:
        return subprocess.check_output(
            [Path.home() / '.local/bin/amp', '--executor', 'local', '--model', 'openai/gpt-6.3-astra',
             '--visibility', 'private', '--dangerously-allow-all', '--no-ide', '--no-color', '--execute'],
            cwd=src, input=prompt.encode(), stderr=log, timeout=900
        ).decode().strip()


def validate_findings(role, text):
    if text == 'NO_FINDINGS':
        return
    fields = re.findall(r'^- (SEVERITY|FILE|LINE|RULE|DESCRIPTION|SUGGESTION):[ \t]*\S.*$', text, re.M)
    expected = 'SEVERITY FILE LINE RULE DESCRIPTION SUGGESTION'.split()
    if not fields or fields != expected * text.count('- SEVERITY:') or not text.startswith('- SEVERITY:'):
        raise ValueError(f'Incomplete {role} response')


def validate_summary(body, integration):
    parts = re.split(r'^## (.+)$', body.strip(), flags=re.M)
    headings = parts[1::2]
    sections = dict(zip(headings, (s.strip() for s in parts[2::2])))
    order = ['Summary', 'Since last review', 'Critical issues', 'Suggestions', 'Nits', 'Evidence']
    expected = [h for h in order if h in sections or h not in ('Since last review', 'Nits')]
    if (parts[0] or headings[:-1] != expected or not all(sections.values())
            or not re.fullmatch(r'Verdict: (APPROVE|COMMENT|REQUEST CHANGES)', headings[-1])):
        raise ValueError('Incomplete review sections')
    verdict = headings[-1].removeprefix('Verdict: ')
    reason, _, footer = sections[headings[-1]].partition('**Stats**: ')
    stats = re.fullmatch(r'(\d+) critical, (\d+) suggestions?, (\d+) nits? across \d+ files?\s+'
                         r'\*\*Agents\*\*: Test=\d+, AST=\d+, Docs=\d+, Style=\d+', footer)
    if not reason.strip() or not stats or body.count('```') % 2 or re.search(
            r'(?im)^\s*(?:TODO|TBD|WIP|\[Only for updates|\[If none|\[1-2 sentence)|/home/mitchell/', body):
        raise ValueError('Incomplete review or private path')
    for name, count in zip(('Critical issues', 'Suggestions', 'Nits'), stats.groups()):
        content = sections.get(name, 'None found.')
        found = re.findall(r'^- `?\[(?:Test|AST|Docs|Style)\]`? \*\*.+?:\d+', content, re.M)
        if len(found) != int(count) or (not found and content != 'None found.'):
            raise ValueError(f'Inconsistent {name}')
    if (int(stats[1]) > 0) != (verdict == 'REQUEST CHANGES'):
        raise ValueError('Verdict contradicts critical issues')
    if integration.get('url') and integration['url'] not in sections['Evidence']:
        raise ValueError('Missing CTIT evidence link')
    return verdict


def review(item, evidence, result, integration):
    from markdown_it import MarkdownIt

    n, head = item['number'], item['head']
    pr = github.current_pr(n, head)
    if not pr:
        raise ValueError('PR changed before review')
    reports = workspace.REVIEWS / 'reports'
    reports.mkdir(exist_ok=True)
    path = reports / f'{n}.md'
    previous = path.read_text() if path.is_file() else None
    if not previous and item.get('previous_head'):
        previous = github.api(f'repos/clang-tidy-infra/agentic-review/contents/reviews/{n}.md',
                              '-H', 'Accept: application/vnd.github.raw').decode()
    payload = dict(number=n, title=pr['title'],
                   description=pr['body'], author=item['author'], previous_review=previous,
                   local_tests=result, ctit=integration)
    roles = prompts()
    summary = roles.pop('Summary')
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {role: pool.submit(invoke, role, prompt, payload, evidence) for role, prompt in roles.items()}
        findings = {role: job.result() for role, job in jobs.items()}
    for role, text in findings.items():
        (evidence / f'{role}.md').write_text(text)
        validate_findings(role, text)
    body = invoke('Summary', summary, dict(payload, findings=findings), evidence)
    (evidence / 'Summary.md').write_text(body)
    verdict = validate_summary(body, integration)
    if not github.current_pr(n, head):
        raise ValueError('PR changed during review')
    date = datetime.now(workspace.SHANGHAI).date()
    title = ' '.join(pr['title'].splitlines())
    header = (f'---\npr: {n}\ntitle: {json.dumps(title, ensure_ascii=False)}\n'
              f'url: https://github.com/llvm/llvm-project/pull/{n}\nauthor: {item["author"]}\n'
              f'head_sha: {head}\nreviewed_at: {date}\nverdict: {verdict}\n---\n\n'
              f'# PR #{n}: {title}\n\n**Reviewed head**: `{head}` on {date}\n\n')
    report = header + body + '\n'
    tokens = MarkdownIt('commonmark').enable('table').parse(report.split('\n---\n', 1)[1])
    if any(t.type in ('html_block', 'html_inline', 'image') for block in tokens
           for t in [block, *(block.children or [])]):
        raise ValueError('Unsafe report markup')
    draft = evidence / 'review.md'
    draft.write_text(report)
    draft.replace(path)
    return verdict, report
