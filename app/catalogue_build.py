"""DC6C: application version and build identity, available without Git being installed.

Three layers, all read-only and cheap:

  version             APP_VERSION below (the human-facing release name).
  source fingerprint  SHA-256 over the application's own source files (*.py, *.ijs, *.ps1, *.cmd in the application folder, tests and
                      benchmarks excluded; file name and bytes, in name order).  Identical sources give identical fingerprints, any change
                      gives a new one - so the fingerprint is a useful build identifier for a packaged copy that has no repository.
  commit / branch     read from BUILD-INFO.json when the packager wrote one, otherwise from the checkout's `.git` metadata (a plain
                      repository or a linked worktree) by reading HEAD / refs / packed-refs directly - no `git` program is run.

`build_id` combines them: `<version>+<commit7>.<fingerprint8>` (or `<version>+<fingerprint8>` without a commit).  A packaged copy is
described as modified when its files no longer match the fingerprint recorded in BUILD-INFO.json.

Packagers call `python catalogue_build.py --write [folder]` (or write_build_info) after copying the sources; the file records the
commit, branch, build time and fingerprint of that moment.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

APP_VERSION = '2026.11-DC6D2A'
INFO_NAME = 'BUILD-INFO.json'
SUFFIXES = ('.py', '.ijs', '.ps1', '.cmd')
EXCLUDED_PREFIXES = ('test_', 'benchmark_', 'stage', 'validate_', 'finalize_', 'demo_', 'launch_', 'verify_')


def app_dir() -> Path:
    return Path(__file__).resolve().parent


def source_fingerprint(folder=None) -> str:
    folder = Path(folder) if folder else app_dir()
    h = hashlib.sha256()
    for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if p.is_file() and p.suffix.lower() in SUFFIXES and not p.name.lower().startswith(EXCLUDED_PREFIXES):
            h.update(p.name.encode('utf-8') + b'\0')
            h.update(p.read_bytes())
            h.update(b'\0')
    return h.hexdigest()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def read_git(folder) -> tuple:
    """(commit, branch) from the checkout's .git metadata, or ('', '') when there is none.  Never runs git."""
    folder = Path(folder)
    dot = folder / '.git'
    try:
        if dot.is_file():
            text = _read(dot)
            if not text.startswith('gitdir:'):
                return '', ''
            gitdir = Path(text[7:].strip())
            if not gitdir.is_absolute():
                gitdir = (folder / gitdir).resolve()
        elif dot.is_dir():
            gitdir = dot
        else:
            return '', ''
        common = gitdir
        cd = _read(gitdir / 'commondir')
        if cd:
            common = (gitdir / cd).resolve()
        head = _read(gitdir / 'HEAD')
        if head.startswith('ref:'):
            ref = head[4:].strip()
            branch = ref[len('refs/heads/'):] if ref.startswith('refs/heads/') else ref
            commit = _read(gitdir / ref) or _read(common / ref)
            if not commit:
                for line in _read(common / 'packed-refs').splitlines():
                    if line and line[0] not in '#^' and line.split(' ', 1)[-1].strip() == ref:
                        commit = line.split(' ', 1)[0]
                        break
            return commit, branch
        return head, '(detached)'
    except OSError:
        return '', ''


def identity(folder=None) -> dict:
    folder = Path(folder) if folder else app_dir()
    actual = source_fingerprint(folder)
    info, source = {}, 'source files only'
    try:
        info = json.loads((folder / INFO_NAME).read_text(encoding='utf-8'))
        source = INFO_NAME
    except (OSError, ValueError):
        pass
    commit, branch = (info.get('commit', ''), info.get('branch', ''))
    if not commit:
        commit, branch = read_git(folder)
        if commit:
            source = 'Git checkout'
    version = info.get('version') or APP_VERSION
    short = commit[:7]
    build_id = f'{version}+{short + "." if short else ""}{actual[:8]}'
    if info.get('build_number'):
        build_id += f'.b{info["build_number"]}'
    recorded = info.get('source_fingerprint', '')
    modified = bool(recorded) and recorded != actual
    return {'version': version, 'build_id': build_id, 'commit': commit, 'commit_short': short, 'branch': branch, 'fingerprint': actual,
            'fingerprint_short': actual[:8], 'source': source, 'built_utc': info.get('built_utc', ''), 'modified': modified,
            'packaged': source == INFO_NAME}


def describe(info=None) -> list:
    i = info or identity()
    lines = [f'Version: {i["version"]}', f'Build: {i["build_id"]}', f'Git commit: {i["commit_short"] or "not available (no Git metadata)"}' +
             (f'  (branch {i["branch"]})' if i['branch'] else ''), f'Source fingerprint: {i["fingerprint_short"]}', f'Build information from: {i["source"]}']
    if i['built_utc']:
        lines.append(f'Built: {i["built_utc"]}')
    if i['modified']:
        lines.append('WARNING: the program files differ from the recorded build (modified since packaging).')
    return lines


def write_build_info(folder=None, *, build_number='', built_utc=None, commit='', branch='') -> dict:
    """For packagers: record the build in BUILD-INFO.json inside the packaged application folder."""
    folder = Path(folder) if folder else app_dir()
    if not commit:
        commit, branch = read_git(folder)
    data = {'version': APP_VERSION, 'commit': commit, 'branch': branch, 'built_utc': built_utc or time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'source_fingerprint': source_fingerprint(folder), 'build_number': str(build_number)}
    (folder / INFO_NAME).write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    return data


if __name__ == '__main__':
    if '--write' in sys.argv:
        rest = [a for a in sys.argv[1:] if not a.startswith('--')]
        print(json.dumps(write_build_info(rest[0] if rest else None), indent=2))
    else:
        print('\n'.join(describe()))
