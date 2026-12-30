"""What crosses the border between the host and sandboxed workers: a filtered copy in, a patch out."""
import fnmatch
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

PATCH_LIMIT = 5 * 1024 * 1024
SECRET_NAMES = ('.env', '.env.*', '.envrc', '*.pem', '*.key', '*.p12', '*.pfx', '*.jks', '*.keystore', 'id_rsa*', 'id_dsa*',
                'id_ecdsa*', 'id_ed25519*', '.netrc', '.git-credentials', '.pypirc', 'credentials.json', '.ssh', '.aws',
                '.gnupg', '.git')
PUBLIC_NAMES = ('.env.example', '.env.sample', '.env.template')
SECRET_TEXT = re.compile(rb'-----BEGIN [A-Z ]*PRIVATE KEY|^[^#;\n]*_(?:authToken|auth|password)\s*=\s*[^\s$]', re.M)
# Files that can run code on the host or in CI, or steer an agent there.
RISKY = ('.github/*', '.gitlab-ci.yml', '.circleci/*', '.husky/*', '.vscode/*', '.idea/*', '.claude/*', '.codex/*', '.cursor/*',
         '.mcp.json', 'CLAUDE.md', 'AGENTS.md', '.gitattributes', '.gitmodules', '.npmrc', '.mise.toml', 'mise.toml',
         'package.json', '*lock*', 'Makefile', 'justfile', 'Dockerfile*', '*.config.*', '*.sh')
IDENTITY = ('-c', 'user.name=worker', '-c', 'user.email=worker@sandbox.invalid', '-c', 'commit.gpgsign=false')
MAKE_PATCH = '''#!/bin/sh
# Writes report/changes.patch: the changes since the last patch the Chief applied.
set -eu
d=$(cd "$(dirname "$0")" && pwd)
cd "$d/src"
base=base
[ ! -s "$d/applied" ] || base=patch-$(cat "$d/applied")
git add -A
git -c user.name=worker -c user.email=worker@sandbox.invalid commit -q --allow-empty --no-verify -m candidate
git diff --binary --full-index --no-ext-diff --no-renames "$base" HEAD > "$d/report/changes.patch.tmp"
mv -f "$d/report/changes.patch.tmp" "$d/report/changes.patch"
sha=$(sha256sum "$d/report/changes.patch" | cut -c1-64)
git tag -f "patch-$sha" >/dev/null
git diff --stat "$base" HEAD
echo "report/changes.patch sha256 $sha"
'''


def git(cwd, *args, own=False, stdin=None, check=True, timeout=60):
    """Run git without hooks; own=True also ignores the user's configuration (for copies made here)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_LITERAL_PATHSPECS='1', GIT_EDITOR='true')
    if own: env.update(GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1')
    result = subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false', *args],
                            cwd=cwd, env=env, input=stdin, capture_output=True, timeout=timeout)
    if check and result.returncode:
        raise ValueError(f'git {args[0]} failed: ' + result.stderr.decode(errors='replace').strip()[-500:])
    return result


def names(raw):
    return [os.fsdecode(p) for p in raw.split(b'\0') if p]


def secret_name(rel):
    return any(fnmatch.fnmatch(part, pat) for part in rel.split('/') for pat in SECRET_NAMES if part not in PUBLIC_NAMES)


def risky(rel):
    return any(fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel.rsplit('/', 1)[-1], pat) or fnmatch.fnmatch(rel, '*/' + pat)
               for pat in RISKY)


def put(root, rel, data, executable=False):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o755 if executable else 0o644)


def current(cwd, rel):
    """(data, executable) of a project file, or why it stays on the host."""
    if secret_name(rel): return None, 'secret name'
    path = cwd / rel
    try: info = path.lstat()
    except FileNotFoundError: return None, 'deleted'
    if stat.S_ISLNK(info.st_mode): return None, 'symlink'
    if not stat.S_ISREG(info.st_mode): return None, 'not a file'
    if not path.resolve().is_relative_to(cwd): return None, 'outside the project'
    data = path.read_bytes()
    if SECRET_TEXT.search(data): return None, 'looks like a credential'
    return (data, bool(info.st_mode & 0o100)), None


def export(cwd, staging, against_head):
    """Copy the project's non-ignored files, without secrets or its .git, to staging with a fresh repository.

    The commit tagged `base` is HEAD when against_head (so `git diff base` shows the task's changes),
    else the copied content itself. Returns (staging tree, {left out file: reason})."""
    cwd = Path(cwd).resolve()
    if git(cwd, 'rev-parse', '--is-inside-work-tree', check=False).stdout.strip() != b'true':
        raise ValueError('Sandboxed workers need a git repository as the task cwd')
    staging.mkdir(parents=True, exist_ok=True, mode=0o700)
    dst = Path(tempfile.mkdtemp(dir=staging))
    try:
        left_out, files = {}, {}
        for rel in sorted(set(names(git(cwd, 'ls-files', '-z', '--cached', '--others', '--exclude-standard', '--', '.').stdout))):
            entry, why = current(cwd, rel)
            if entry: files[rel] = entry; put(dst, rel, *entry)
            elif why != 'deleted': left_out[rel] = why
        git(dst, 'init', '-q', '--template=', '-b', 'work', own=True)
        changed = []
        if against_head and git(cwd, 'rev-parse', '-q', '--verify', 'HEAD', check=False).returncode == 0:
            changed = names(git(cwd, 'diff', '--name-only', '-z', '--no-renames', '--no-ext-diff', '--relative', 'HEAD', '--', '.').stdout)
            changed += names(git(cwd, 'ls-files', '-z', '--others', '--exclude-standard', '--', '.').stdout)
            for rel in set(changed) - set(left_out):
                entry = git(cwd, 'ls-tree', '-z', 'HEAD', '--', rel).stdout
                old = git(cwd, 'cat-file', 'blob', f'HEAD:./{rel}').stdout if entry.startswith(b'100') else None
                if old is None or secret_name(rel) or SECRET_TEXT.search(old): (dst / rel).unlink(missing_ok=True)
                else: put(dst, rel, old, entry.startswith(b'100755'))
        git(dst, 'add', '-A', '-f', own=True)
        git(dst, *IDENTITY, 'commit', '-q', '--allow-empty', '-m', 'base', own=True)
        git(dst, 'tag', 'base', own=True)
        for rel in set(changed):
            if rel in files: put(dst, rel, *files[rel])
            else: (dst / rel).unlink(missing_ok=True)
        return dst, left_out
    except BaseException:
        shutil.rmtree(dst, ignore_errors=True)
        raise


def toplevel(cwd):
    return os.fsdecode(git(cwd, 'rev-parse', '--show-toplevel').stdout.rstrip(b'\n'))


def patch_files(cwd, patch):
    """Project-relative paths a patch touches; refuses what a worker must never change."""
    # At the root, because git apply leaves out files outside a subdirectory cwd without an error.
    out = names(git(toplevel(cwd), 'apply', '--numstat', '-z', stdin=patch).stdout)
    # Without rename detection each entry is "added<TAB>deleted<TAB>path".
    paths = [entry.split('\t', 2)[-1] for entry in out]
    if not paths: raise ValueError('The patch is empty')
    for rel in paths:
        if rel.startswith('/') or any(p in ('', '.', '..') for p in rel.split('/')): raise ValueError(f'Unsafe path in patch: {rel!r}')
        if secret_name(rel): raise ValueError(f'The patch touches a file kept from workers: {rel!r}')
    if re.search(rb'^(?:new file mode|new mode|deleted file mode|old mode|index \S+) (?:120000|160000)', patch, re.M):
        raise ValueError('The patch adds or changes a symlink or submodule')
    if re.search(rb'^(?:rename|copy) (?:from|to) ', patch, re.M): raise ValueError('Renames and copies must be plain add/delete')
    return sorted(set(paths))


def apply(cwd, patch, *flags):
    # Patch paths are relative to the task cwd, which may be below the repository root.
    prefix = os.fsdecode(git(cwd, 'rev-parse', '--show-prefix').stdout.rstrip(b'\n'))
    git(toplevel(cwd), 'apply', *([f'--directory={prefix.rstrip("/")}'] if prefix else []), *flags, stdin=patch)


def check_patch(cwd, patch, already=()):
    """Facts for the user's decision: files, what deserves a look, and that it applies cleanly."""
    files = patch_files(cwd, patch)
    apply(cwd, patch, '--check')
    dirty = set(names(git(cwd, 'diff', '--name-only', '-z', '--relative', 'HEAD', '--', '.', check=False).stdout))
    dirty |= set(names(git(cwd, 'ls-files', '-z', '--others', '--exclude-standard', '--', '.').stdout))
    return dict(sha256=hashlib.sha256(patch).hexdigest(), files=files, review_closely=[f for f in files if risky(f)],
                has_your_uncommitted_changes=sorted((dirty - set(already)) & set(files)))


def branch(cwd):
    return git(cwd, 'branch', '--show-current').stdout.decode().strip()


def commit(cwd, files, message, new_branch=None):
    """Commit exactly these files; whatever else is staged or modified stays as it is."""
    if new_branch:
        git(cwd, 'check-ref-format', '--branch', new_branch)
        if branch(cwd) != new_branch: git(cwd, 'switch', '-q', '--no-guess', '-c', new_branch)
    name = branch(cwd)
    if not name: raise ValueError('HEAD is detached; pass --branch')
    if name in ('main', 'master'): raise ValueError(f'Refusing to commit on {name}; pass --branch NAME')
    git(cwd, 'add', '-A', '--', *files)
    git(cwd, 'commit', '-q', '--no-verify', '--only', '-F', '-', '--', *files, stdin=message.encode())
    return dict(branch=name, commit=git(cwd, 'rev-parse', 'HEAD').stdout.decode().strip())


def push(cwd, name, head, remote):
    if name in ('main', 'master'): raise ValueError(f'Refusing to push {name}')
    if git(cwd, 'rev-parse', f'refs/heads/{name}').stdout.decode().strip() != head:
        raise ValueError('The branch moved after the recorded commit; push it yourself')
    if remote not in git(cwd, 'remote').stdout.decode().split(): raise ValueError(f'Unknown remote: {remote}')
    git(cwd, 'push', '--no-verify', '--porcelain', '-u', remote, f'refs/heads/{name}:refs/heads/{name}', timeout=180)
