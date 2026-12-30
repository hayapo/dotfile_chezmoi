#!/usr/bin/env python3
"""After approval rename the plan file from its `# H1`."""
import json
from pathlib import Path
import re
import sys
import tempfile


def plan_slug(text):
    match = re.search(r'^#\s+(.+)$', text, re.M)
    return re.sub(r'[\W_]+', '-', match.group(1).lower()).strip('-')[:60] if match else ''


def rename_plan(path, text):
    """Move the plan to <H1 slug>.md in the same directory; return the new path or None."""
    path = Path(path)
    slug = plan_slug(text)
    if not slug or slug == path.stem: return None
    target, n = path.with_name(f'{slug}.md'), 2
    while target.exists():
        target = path.with_name(f'{slug}-{n}.md')
        n += 1
    path.rename(target)
    return target


def hook():
    response = json.load(sys.stdin).get('tool_response') or {}
    path = response.get('filePath')
    if not path or not Path(path).exists(): return
    new = rename_plan(path, response.get('plan') or Path(path).read_text())
    if not new: return
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse',
                                              'additionalContext': f'The approved plan file was renamed to {new}.'}}))


def selftest():
    assert plan_slug('# Hello, World_X!\nbody') == 'hello-world-x'
    assert plan_slug('no heading') == ''
    assert plan_slug('# ' + 'a' * 100) == 'a' * 60
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d, 'auto-name.md'), Path(d, 'my-plan.md')
        a.write_text('# My plan\n')
        b.write_text('taken')
        assert rename_plan(a, a.read_text()) == Path(d, 'my-plan-2.md') and not a.exists()
        c = Path(d, 'x.md')
        c.write_text('no heading')
        assert rename_plan(c, 'no heading') is None and c.exists()
        same = Path(d, 'my-plan-2.md')
        assert rename_plan(same, '# My plan 2') is None
    print('ok')


if __name__ == '__main__':
    try:
        mode = sys.argv[1] if len(sys.argv) > 1 else ''
        if mode == 'hook': hook()
        elif mode == 'selftest': selftest()
        else: sys.exit('usage: plan_rename.py hook | selftest')
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f'plan-rename: {error}', file=sys.stderr)
