"""DC6B selection rules, consolidation profiles and persistent consolidation projects.

NOTHING HERE TOUCHES A SOURCE DRIVE, A CATALOGUE OR A PORTABLE BROWSER INDEX.  Catalogue indexes are opened read-only (SQLite
URI mode=ro); every decision, rule, override and preview lives in a separate PROJECT FILE (`<name>.dc6b-project.sqlite`), a
self-describing SQLite file designed to move into the future portable consolidation repository (see DC6B_SELECTION.md).

SELECTION MODEL
  Every file occurrence receives exactly one state, Include / Exclude / Review, and the rule that decided it:
    tier 0   an individual-occurrence override (explicit owner decision about one file)
    tier 1   owner rules, in their listed priority order (first matching rule wins)
    tier 2   profile rules (the editable starter profile), in their listed priority order
    tier 3   the fallback: Review
  So explicit owner decisions always outrank profile defaults, and the outcome never depends on evaluation accident.
  Criteria inside one rule are ANDed; several values for one criterion are ORed.  A disabled rule is ignored (reversible).

EXACTNESS AND BOUNDED MEMORY
  Per catalogue the file records are never loaded.  SQLite groups the index by a *signature* (directory, extension, special
  name, plus only those file-level facts some active rule actually reads: name-pattern matches, size segment, modification
  year, individual override) and every signature is evaluated once by the reference evaluator below.  The same evaluator
  explains a single occurrence, so the preview and the explanation cannot disagree.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

import catalogue_browse as cb
import catalogue_classify as cc
import catalogue_dimensions as dim
from active_catalogue import QueryCancelled

PROJECT_FORMAT = 1
PROJECT_SUFFIX = '.dc6b-project.sqlite'
PROFILE_SUFFIX = '.profile.json'
STARTER_PROFILE_NAME = 'Lifetime Historical Data'
STATES = ('include', 'exclude', 'review')
STATE_TITLES = {'include': 'Include', 'exclude': 'Exclude', 'review': 'Review'}
CRITERIA_ORDER = ('catalogue', 'content', 'context', 'category', 'rule', 'ext', 'ext_class', 'name', 'path', 'relpath', 'dirname',
                  'subtree', 'relsubtree', 'size_min', 'size_max', 'year_min', 'year_max', 'date_from', 'date_to')
LIST_CRITERIA = ('catalogue', 'content', 'context', 'category', 'rule', 'ext', 'ext_class', 'name', 'path', 'relpath', 'dirname',
                 'subtree', 'relsubtree')
NO_YEAR = -99999
NS = 1_000_000_000
DAY_NS = 86_400 * NS


def date_ns(iso: str) -> int:
    """Nanoseconds since the epoch of 00:00 UTC on an ISO date."""
    d = _dt.date.fromisoformat(iso)
    return int((d - _dt.date(1970, 1, 1)).days) * DAY_NS


class SelectionError(Exception):
    """A user-presentable problem."""


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec='seconds')


# ---------------------------------------------------------------------------------------------------------- the starter profile
# (label, state, criteria, why).  Order IS the priority.  The profile is only a starting point: it is copied into each project and
# every rule can be edited, disabled, reordered or overridden by explicit owner rules.
STARTER_PROFILE = (
    ('Historical APL and J always included', 'include', {'content': ['apl_j']},
     'APL and J sources, workspaces and transfer files are historical working material: kept wherever they lie.'),
    ('Clearly temporary files and caches', 'exclude', {'context': ['temp'], 'content': ['unclassified', 'executable', 'archive']},
     'Temporary or cache location holding no recognisable personal content type.'),
    ('Personal content inside temporary-named folders', 'review', {'context': ['temp']},
     'A document, image or similar inside a folder named temp/cache may be a personal scratch folder: owner decides.'),
    ('Operating-system components', 'exclude', {'context': ['os']},
     'Windows, boot, recovery and system-state folders and well-known system file names.'),
    ('Email and correspondence', 'include', {'content': ['email']},
     'Mail stores are kept even when they sit in application-data folders.'),
    ('Valuable files inside application folders', 'include',
     {'content': ['documents', 'images', 'development'], 'context': ['devtool', 'installed_app', 'appdata']},
     'Recognised documents, photographs and development files are kept even when they lie in program, application-data or tool folders; an owner rule or occurrence decision can still exclude them.'),
    ('Source-control and development-tool environments', 'review', {'context': ['devtool']},
     'Repository metadata, node_modules, virtual environments and IDE folders: often reproducible, but a whole project may be wanted.'),
    ('Installed application environments', 'review', {'context': ['installed_app']},
     'Program Files and similar: never assumed expendable; an owner rule can include a historical software tree.'),
    ('Application data', 'review', {'context': ['appdata']},
     'AppData and Application Data: mixed settings, caches and occasionally valuable data.'),
    ('Documents and spreadsheets', 'include', {'content': ['documents']}, ''),
    ('Software development', 'include', {'content': ['development']}, ''),
    ('Photographs and images', 'include', {'content': ['images']}, ''),
    ('Audio and video', 'include', {'content': ['media']}, ''),
    ('Database and application data', 'include', {'content': ['database']}, ''),
    ('Archive containers and disk images', 'review', {'content': ['archive']},
     'Containers hold other data: owner decides whether to include, exclude or look inside later.'),
    ('Executables and application components', 'review', {'content': ['executable']},
     'May be a personal program or an installed component.'),
    ('Ambiguous backup content', 'review', {'content': ['unclassified'], 'context': ['backup', 'filehistory']},
     'Unrecognised files inside a backup or File History tree.'),
    ('Unclassified personal files', 'include', {'content': ['unclassified']},
     'Unknown formats and extensions are never a reason for exclusion.'),
)
STARTER_NOTES = ('Historical backup context alone never excludes a file; FileHistory and Seagate trees may hold valuable user data. '
                 'Unknown extensions, empty files and older versions are never excluded automatically. Anything no rule matches is Review.')


# ----------------------------------------------------------------------------------------------------------- criteria handling
def glob_regex(pattern: str):
    """Compile a folded owner pattern: * any text, ? one character, everything else literal.  Matches SQLite GLOB without sets."""
    out = []
    for ch in cb.fold(pattern):
        out.append('.*' if ch == '*' else '.' if ch == '?' else re.escape(ch))
    return re.compile(''.join(out), re.DOTALL)


def sql_glob(pattern: str) -> str:
    """The same pattern as a SQLite GLOB pattern ('[' made literal)."""
    return cb.fold(pattern).replace('[', '[[]')


def _strip_path(p: str) -> str:
    return cb.fold(p.replace('\\', '/')).strip('/')


def normalise_criteria(criteria: dict) -> dict:
    """Validate and fold a criteria dict (stable form: folded strings, sorted-unique lists)."""
    out = {}
    for key, value in (criteria or {}).items():
        if key not in CRITERIA_ORDER:
            raise SelectionError(f'Unknown selection criterion {key!r}')
        if key in LIST_CRITERIA:
            vals = [value] if isinstance(value, str) else list(value)
            if not vals:
                continue
            if key == 'content':
                bad = [v for v in vals if v not in dim.CONTENT_NAMES]
            elif key == 'context':
                bad = [v for v in vals if v not in dim.CONTEXT_NAMES]
            elif key == 'category':
                bad = [v for v in vals if v not in cc.CATEGORY_NAMES]
            elif key == 'rule':
                bad = [v for v in vals if v not in cc.RULE]
            elif key == 'ext_class':
                bad = [v for v in vals if v not in dim.EXT_CLASS_NAMES]
            else:
                bad = []
            if bad:
                raise SelectionError(f'Unknown {key} value {bad[0]!r}')
            if key in ('name', 'dirname', 'path', 'relpath'):
                vals = [cb.fold(str(v)) for v in vals]
            elif key in ('subtree', 'relsubtree'):
                vals = [_strip_path(str(v)) for v in vals]
            elif key == 'ext':
                vals = [cb.fold(str(v)) if not str(v) or str(v).startswith('.') else '.' + cb.fold(str(v)) for v in vals]
            elif key == 'catalogue':
                vals = [str(v) for v in vals]
            out[key] = sorted(set(vals))
        elif key in ('date_from', 'date_to'):
            if value is None or value == '':
                continue
            try:
                out[key] = _dt.date.fromisoformat(str(value).strip()[:10]).isoformat()
            except ValueError as exc:
                raise SelectionError(f'{key} must be a date written YYYY-MM-DD') from exc
        else:
            if value is None or value == '':
                continue
            try:
                out[key] = int(value)
            except (TypeError, ValueError) as exc:
                raise SelectionError(f'{key} must be a whole number') from exc
    if 'size_min' in out and 'size_max' in out and out['size_min'] > out['size_max']:
        raise SelectionError('Minimum size is larger than maximum size')
    if 'year_min' in out and 'year_max' in out and out['year_min'] > out['year_max']:
        raise SelectionError('First year is later than last year')
    if 'date_from' in out and 'date_to' in out and out['date_from'] > out['date_to']:
        raise SelectionError('First date is later than last date')
    return {k: out[k] for k in CRITERIA_ORDER if k in out}


def describe_criteria(c: dict, catalogue_labels=None) -> str:
    """Readable sentence for a criteria dict."""
    if not c:
        return 'every file'
    parts = []
    labels = catalogue_labels or {}
    for k in CRITERIA_ORDER:
        if k not in c:
            continue
        v = c[k]
        if k == 'catalogue':
            parts.append('catalogue is ' + ' or '.join(labels.get(x, x[:8]) for x in v))
        elif k == 'content':
            parts.append('content type is ' + ' or '.join(dim.CONTENT_NAMES[x] for x in v))
        elif k == 'context':
            parts.append('storage context includes ' + ' or '.join(dim.CONTEXT_NAMES[x] for x in v))
        elif k == 'category':
            parts.append('DC6A category is ' + ' or '.join(cc.CATEGORY_NAMES[x] for x in v))
        elif k == 'rule':
            parts.append('DC6A rule is ' + ' or '.join(v))
        elif k == 'ext':
            parts.append('extension is ' + ' or '.join(x or '(no extension)' for x in v))
        elif k == 'ext_class':
            parts.append('extension is ' + ' or '.join(dim.EXT_CLASS_NAMES[x].lower() for x in v))
        elif k == 'name':
            parts.append('file name matches ' + ' or '.join(v))
        elif k == 'path':
            parts.append('full directory path matches ' + ' or '.join(v))
        elif k == 'relpath':
            parts.append('directory path (relative to the catalogue) matches ' + ' or '.join(v))
        elif k == 'dirname':
            parts.append('directory name matches ' + ' or '.join(v))
        elif k == 'subtree':
            parts.append('inside directory tree ' + ' or '.join(x or '(volume root)' for x in v))
        elif k == 'relsubtree':
            parts.append('inside directory tree (relative) ' + ' or '.join(x or '(catalogue root)' for x in v))
        elif k == 'size_min':
            parts.append(f'size at least {v:,} bytes')
        elif k == 'size_max':
            parts.append(f'size at most {v:,} bytes')
        elif k == 'year_min':
            parts.append(f'modified in or after {v}')
        elif k == 'year_max':
            parts.append(f'modified in or before {v}')
        elif k == 'date_from':
            parts.append(f'modified on or after {v} (UTC)')
        elif k == 'date_to':
            parts.append(f'modified on or before {v} (UTC)')
    return ' and '.join(parts)


class Rule:
    """One selection rule (immutable view of a stored row)."""
    __slots__ = ('id', 'origin', 'position', 'state', 'label', 'criteria', 'enabled', 'note')

    def __init__(self, id, origin, position, state, label, criteria, enabled=True, note=''):
        self.id, self.origin, self.position, self.state, self.label = id, origin, position, state, label
        self.criteria, self.enabled, self.note = criteria, bool(enabled), note

    def as_dict(self):
        return {k: getattr(self, k) for k in self.__slots__}

    @property
    def ref(self):
        return f'r{self.id}'


def effective_order(rules):
    """Evaluation order: owner rules first (priority order), then profile rules (priority order); disabled rules are skipped."""
    return sorted((r for r in rules if r.enabled), key=lambda r: (0 if r.origin == 'owner' else 1, r.position, r.id))


# ------------------------------------------------------------------------------------------------------------- reference evaluator
class Plan:
    """Everything derived from the ordered rules that the SQL grouping needs to know."""

    def __init__(self, rules):
        self.rules = effective_order(rules)
        pats, bounds, years, tbounds = [], set(), False, set()
        for r in self.rules:
            c = r.criteria
            for p in c.get('name', ()):
                if sql_glob(p) not in pats:
                    pats.append(sql_glob(p))
            if 'size_min' in c:
                bounds.add(c['size_min'])
            if 'size_max' in c:
                bounds.add(c['size_max'] + 1)
            if 'year_min' in c or 'year_max' in c:
                years = True
            if 'date_from' in c:
                tbounds.add(date_ns(c['date_from']))
            if 'date_to' in c:
                tbounds.add(date_ns(c['date_to']) + DAY_NS)
        self.time_bounds = sorted(tbounds)
        self.name_patterns = pats
        self.size_bounds = sorted(bounds)
        self.uses_year = years
        self._compiled = None
        self._ctx = {}

    # ---- facts about (directory, extension, special) that several criteria share
    def ctx(self, full, ext, special):
        key = (full, ext, special)
        hit = self._ctx.get(key)
        if hit is None:
            if len(self._ctx) > 400_000:
                self._ctx.clear()
            hit = self._ctx[key] = (dim.content_of(ext, special), dim.context_mask(full, ext, special), cc.classify(full, ext, special))
        return hit

    def compiled(self):
        if self._compiled is None:
            self._compiled = [(r, self._compile(r)) for r in self.rules]
        return self._compiled

    def _compile(self, rule):
        c = rule.criteria
        checks = []
        if 'catalogue' in c:
            s = frozenset(c['catalogue'])
            checks.append(lambda F, s=s: F['db_key'] in s)
        if 'ext' in c:
            s = frozenset(c['ext'])
            checks.append(lambda F, s=s: F['ext'] in s)
        if 'ext_class' in c:
            s = frozenset(c['ext_class'])
            checks.append(lambda F, s=s: dim.ext_class(F['ext']) in s)
        if 'content' in c:
            s = frozenset(c['content'])
            checks.append(lambda F, s=s: F['content'] in s)
        if 'context' in c:
            m = sum(dim.CONTEXT_BIT.get(x, 0) for x in c['context'])
            if 'unclassified' in c['context']:
                checks.append(lambda F, m=m: bool(F['mask'] & m) or F['mask'] == 0)
            else:
                checks.append(lambda F, m=m: bool(F['mask'] & m))
        if 'category' in c:
            rules = frozenset(r for cat in c['category'] for r in cc.rules_for_category(cat))
            checks.append(lambda F, s=rules: F['catrule'] in s)
        if 'rule' in c:
            s = frozenset(c['rule'])
            checks.append(lambda F, s=s: F['catrule'] in s)
        if 'name' in c:
            idx = [self.name_patterns.index(sql_glob(p)) for p in c['name']]
            checks.append(lambda F, idx=idx: any(F['flags'][i] for i in idx))
        if 'path' in c:
            rx = [glob_regex(p) for p in c['path']]
            checks.append(lambda F, rx=rx: any(r.fullmatch(F['full']) for r in rx))
        if 'relpath' in c:
            rx = [glob_regex(p) for p in c['relpath']]
            checks.append(lambda F, rx=rx: any(r.fullmatch(F['dir_k']) for r in rx))
        if 'dirname' in c:
            rx = [glob_regex(p) for p in c['dirname']]
            checks.append(lambda F, rx=rx: any(r.fullmatch(F['leaf']) for r in rx))
        if 'subtree' in c:
            ps = c['subtree']
            checks.append(lambda F, ps=ps: any(p == '' or F['full'] == p or F['full'].startswith(p + '/') for p in ps))
        if 'relsubtree' in c:
            ps = c['relsubtree']
            checks.append(lambda F, ps=ps: any(p == '' or F['dir_k'] == p or F['dir_k'].startswith(p + '/') for p in ps))
        if 'size_min' in c:
            lo = c['size_min']
            checks.append(lambda F, lo=lo: F['size'] is not None and F['size'] >= lo)
        if 'size_max' in c:
            hi = c['size_max']
            checks.append(lambda F, hi=hi: F['size'] is not None and F['size'] <= hi)
        if 'year_min' in c:
            lo = c['year_min']
            checks.append(lambda F, lo=lo: F['year'] is not None and F['year'] >= lo)
        if 'year_max' in c:
            hi = c['year_max']
            checks.append(lambda F, hi=hi: F['year'] is not None and F['year'] <= hi)
        if 'date_from' in c:
            lo = date_ns(c['date_from'])
            checks.append(lambda F, lo=lo: F['mtime'] is not None and F['mtime'] >= lo)
        if 'date_to' in c:
            hi = date_ns(c['date_to']) + DAY_NS
            checks.append(lambda F, hi=hi: F['mtime'] is not None and F['mtime'] < hi)
        return checks

    def facts(self, db_key, scope_prefix, dir_k, ext, special, flags, size, year, mtime=None):
        full = (scope_prefix + dir_k).strip('/') if dir_k else scope_prefix.strip('/')
        content, mask, catrule = self.ctx(full, ext, special)
        leaf = dir_k.rsplit('/', 1)[-1] if dir_k else ''
        return {'db_key': db_key, 'full': full, 'dir_k': dir_k, 'leaf': leaf, 'ext': ext, 'special': special, 'flags': flags,
                'size': size, 'year': year, 'mtime': mtime, 'content': content, 'mask': mask, 'catrule': catrule}

    def decide(self, F, override=None):
        """(state, ref) for one fact set.  `override` is an individual-occurrence state or None."""
        if override:
            return override, 'ov'
        for rule, checks in self.compiled():
            if all(chk(F) for chk in checks):
                return rule.state, rule.ref
        return 'review', 'fallback'

    # ---- representative values for grouped signatures
    def size_of_segment(self, seg):
        if seg is None or seg < 0:
            return None
        return 0 if seg == 0 else self.size_bounds[seg - 1]

    def time_of_segment(self, seg):
        """Representative modification time (ns) of a date segment: its lower bound (None for unknown)."""
        if seg is None or seg < 0:
            return None
        return -2 ** 62 if seg == 0 else self.time_bounds[seg - 1]

    def seg_of_size(self, size):
        if size is None:
            return -1
        return sum(1 for b in self.size_bounds if size >= b)

    def flags_of_name(self, name_k):
        return tuple(bool(_py_glob(p, name_k)) for p in self.name_patterns)


_GLOB_CACHE: dict = {}


def _py_glob(sql_pattern: str, text: str) -> bool:
    rx = _GLOB_CACHE.get(sql_pattern)
    if rx is None:
        out = []
        i = 0
        while i < len(sql_pattern):
            ch = sql_pattern[i]
            if ch == '[' and sql_pattern[i:i + 3] == '[[]':
                out.append(re.escape('['))
                i += 3
                continue
            out.append('.*' if ch == '*' else '.' if ch == '?' else re.escape(ch))
            i += 1
        rx = _GLOB_CACHE[sql_pattern] = re.compile(''.join(out), re.DOTALL)
    return rx.fullmatch(text) is not None


def year_of_mtime(mtime):
    """Year of a nanosecond mtime exactly as SQLite computes it, or None when unknown/out of range."""
    if mtime is None:
        return None
    try:
        secs = abs(int(mtime)) // NS
        secs = -secs if mtime < 0 else secs
        return (_dt.datetime(1970, 1, 1) + _dt.timedelta(seconds=secs)).year
    except (OverflowError, ValueError, TypeError):
        return None


def describe_decision(rules_by_ref, ref, state, labels=None) -> str:
    if ref == 'ov':
        return f'{STATE_TITLES[state]} - explicit owner decision for this individual file occurrence'
    if ref == 'fallback':
        return 'Review - no rule matches this occurrence (fallback: never silently included or excluded)'
    rule = rules_by_ref.get(ref)
    if not rule:
        return f'{STATE_TITLES[state]} - rule {ref}'
    origin = 'owner rule' if rule.origin == 'owner' else 'profile rule'
    return f'{STATE_TITLES[state]} - {origin} "{rule.label}": {describe_criteria(rule.criteria, labels)}'


# ---------------------------------------------------------------------------------------------------------------- project store
SCHEMA = '''
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS source(db_key TEXT PRIMARY KEY, database TEXT NOT NULL, label TEXT NOT NULL, computer TEXT NOT NULL,
  mount TEXT NOT NULL, inventory_id TEXT NOT NULL, volume_id TEXT NOT NULL, scan_id TEXT NOT NULL, digest TEXT NOT NULL,
  files INTEGER NOT NULL, bytes INTEGER NOT NULL, scan_status TEXT NOT NULL, participating INTEGER NOT NULL DEFAULT 1,
  note TEXT NOT NULL DEFAULT '', added_utc TEXT NOT NULL, applied_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rule(id INTEGER PRIMARY KEY AUTOINCREMENT, origin TEXT NOT NULL, position INTEGER NOT NULL, state TEXT NOT NULL,
  label TEXT NOT NULL, criteria TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, note TEXT NOT NULL DEFAULT '', created_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS override(db_key TEXT NOT NULL, dir_k TEXT NOT NULL, name_k TEXT NOT NULL, state TEXT NOT NULL,
  display TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', created_utc TEXT NOT NULL, PRIMARY KEY(db_key,dir_k,name_k)) WITHOUT ROWID;
-- DC6C: exact-spelling decisions.  On case-sensitive media (CD/DVD: CDFS, UDF) 'Booklet/page.txt' and 'booklet/page.txt' are different files; an
-- exact decision belongs to exactly one spelling and outranks a legacy folded decision (table override) for that spelling.
CREATE TABLE IF NOT EXISTS override_exact(db_key TEXT NOT NULL, dir TEXT NOT NULL, name TEXT NOT NULL, state TEXT NOT NULL,
  display TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', created_utc TEXT NOT NULL, PRIMARY KEY(db_key,dir,name)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS history(rev INTEGER PRIMARY KEY AUTOINCREMENT, utc TEXT NOT NULL, action TEXT NOT NULL, before TEXT NOT NULL,
  after TEXT NOT NULL, undone INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS preview(db_key TEXT NOT NULL, rules_hash TEXT NOT NULL, state TEXT NOT NULL, ref TEXT NOT NULL, content TEXT NOT NULL,
  mask INTEGER NOT NULL, catrule TEXT NOT NULL, n INTEGER NOT NULL, bytes INTEGER NOT NULL, unknown INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS preview_key ON preview(db_key, rules_hash);
CREATE TABLE IF NOT EXISTS preview_meta(db_key TEXT NOT NULL, rules_hash TEXT NOT NULL, digest TEXT NOT NULL, computed_utc TEXT NOT NULL,
  files INTEGER NOT NULL, bytes INTEGER NOT NULL, seconds REAL NOT NULL, orphan_overrides INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(db_key, rules_hash)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dup_summary(sel_hash TEXT NOT NULL, level TEXT NOT NULL, groups INTEGER NOT NULL, files INTEGER NOT NULL,
  bytes INTEGER NOT NULL, surplus_files INTEGER NOT NULL, surplus_bytes INTEGER NOT NULL, cross_groups INTEGER NOT NULL,
  cross_files INTEGER NOT NULL, aux INTEGER NOT NULL DEFAULT 0, computed_utc TEXT NOT NULL, PRIMARY KEY(sel_hash, level)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dup_group(sel_hash TEXT NOT NULL, level TEXT NOT NULL, rank INTEGER NOT NULL, name_k TEXT NOT NULL, size INTEGER,
  mtime INTEGER, path_k TEXT NOT NULL, n INTEGER NOT NULL, nc INTEGER NOT NULL, surplus_bytes INTEGER NOT NULL,
  PRIMARY KEY(sel_hash, level, rank)) WITHOUT ROWID;
'''


def slug(name: str) -> str:
    s = re.sub(r'[^A-Za-z0-9._ -]+', '_', name.strip()).strip(' .')
    return s or 'project'


def default_projects_dir() -> Path:
    override = os.environ.get('DRIVE_CATALOGUE_PROJECTS')
    if override:
        return Path(override)
    base = os.environ.get('LOCALAPPDATA')
    base = Path(base) if base else Path.home() / 'AppData' / 'Local'
    return base / 'DriveCatalogue' / 'Consolidation'


def list_projects(directory=None):
    """[(name, path, modified)] of every project file in the directory (newest first)."""
    d = Path(directory) if directory else default_projects_dir()
    out = []
    if d.is_dir():
        for p in d.glob('*' + PROJECT_SUFFIX):
            name = p.name[:-len(PROJECT_SUFFIX)]
            con = None
            try:
                con = sqlite3.connect(p.as_uri() + '?mode=ro', uri=True)
                row = con.execute("SELECT value FROM meta WHERE key='name'").fetchone()
                name = row[0] if row else name
            except sqlite3.DatabaseError:
                continue
            finally:
                if con is not None:
                    con.close()
            out.append((name, p, p.stat().st_mtime))
    return sorted(out, key=lambda t: -t[2])


def builtin_profile() -> dict:
    return {'name': STARTER_PROFILE_NAME, 'builtin': True, 'notes': STARTER_NOTES,
            'rules': [{'label': l, 'state': s, 'criteria': c, 'note': n} for l, s, c, n in STARTER_PROFILE]}


def list_profiles(directory=None):
    d = (Path(directory) if directory else default_projects_dir()) / 'profiles'
    out = [builtin_profile()]
    if d.is_dir():
        for p in sorted(d.glob('*' + PROFILE_SUFFIX)):
            try:
                data = json.loads(p.read_text(encoding='utf-8'))
                if data.get('name') != STARTER_PROFILE_NAME:
                    out.append(data)
            except (OSError, ValueError):
                continue
    return out


class Project:
    """An opened consolidation project.  All mutations are transactional, logged in `history` and undoable."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, timeout=60, check_same_thread=False, isolation_level=None)
        self.db.execute('PRAGMA journal_mode=DELETE')
        self.db.execute('PRAGMA synchronous=NORMAL')
        self.db.executescript(SCHEMA)
        fmt = self.meta('format')
        if fmt is None:
            raise SelectionError(f'{self.path.name} is not a consolidation project')
        if int(fmt) > PROJECT_FORMAT:
            raise SelectionError('This project was written by a newer version of the program')

    # ---- creation / copies
    @classmethod
    def create(cls, name, directory=None, profile=None, sources=()):
        """Create a project from a profile (a dict from list_profiles; default the starter profile).  `sources` are source dicts
        (see Project.add_source).  Never overwrites an existing project."""
        d = Path(directory) if directory else default_projects_dir()
        d.mkdir(parents=True, exist_ok=True)
        name = name.strip()
        if not name:
            raise SelectionError('A project needs a name')
        path = d / (slug(name) + PROJECT_SUFFIX)
        if path.exists() or any(n.lower() == name.lower() for n, _, _ in list_projects(d)):
            raise SelectionError(f'A project named "{name}" already exists')
        profile = profile or builtin_profile()
        con = sqlite3.connect(path)
        con.executescript(SCHEMA)
        now = utc_now()
        con.executemany('INSERT INTO meta VALUES(?,?)', [
            ('format', str(PROJECT_FORMAT)), ('name', name), ('project_id', hashlib.sha1(f'{name}{now}{os.getpid()}'.encode()).hexdigest()[:16]),
            ('created_utc', now), ('profile', profile['name']), ('profile_notes', profile.get('notes', '')),
            ('override_rev', '0'), ('accepted_hash', ''), ('accepted_utc', ''), ('dup_scope', 'include'),
            ('classifier', f'{cc.CLASSIFIER_VERSION}.{dim.DIMENSIONS_VERSION}')])
        for i, r in enumerate(profile['rules'], 1):
            con.execute('INSERT INTO rule(origin,position,state,label,criteria,enabled,note,created_utc) VALUES(?,?,?,?,?,1,?,?)',
                        ('profile', i, r['state'], r['label'], json.dumps(normalise_criteria(r['criteria'])), r.get('note', ''), now))
        con.commit()
        con.close()
        project = cls(path)
        for s in sources:
            project.add_source(s, log=False)
        project._log('create', {}, {'profile': profile['name'], 'sources': len(list(sources))})
        return project

    def duplicate(self, new_name, directory=None):
        """A complete copy under a new name (rules, overrides, sources, history).  The original is untouched."""
        d = Path(directory) if directory else self.path.parent
        if any(n.lower() == new_name.strip().lower() for n, _, _ in list_projects(d)):
            raise SelectionError(f'A project named "{new_name}" already exists')
        target = d / (slug(new_name) + PROJECT_SUFFIX)
        if target.exists():
            raise SelectionError(f'A project named "{new_name}" already exists')
        with self.lock:
            dst = sqlite3.connect(target)
            try:
                self.db.backup(dst)
                dst.execute("UPDATE meta SET value=? WHERE key='name'", (new_name.strip(),))
                dst.execute("UPDATE meta SET value=? WHERE key='project_id'", (hashlib.sha1(f'{new_name}{utc_now()}'.encode()).hexdigest()[:16],))
                dst.execute("UPDATE meta SET value=? WHERE key='created_utc'", (utc_now(),))
                dst.commit()
            finally:
                dst.close()
        return Project(target)

    def close(self):
        with self.lock:
            self.db.close()

    # ---- meta
    def meta(self, key, default=None):
        row = self.db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key, value):
        self.db.execute('INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(value)))

    @property
    def name(self):
        return self.meta('name')

    # ---- history / undo ----------------------------------------------------------------------------------------------------
    def _log(self, action, before, after):
        self.db.execute('INSERT INTO history(utc,action,before,after) VALUES(?,?,?,?)', (utc_now(), action, json.dumps(before), json.dumps(after)))

    def history(self, limit=50):
        return self.db.execute('SELECT rev,utc,action,undone FROM history ORDER BY rev DESC LIMIT ?', (limit,)).fetchall()

    def undo(self):
        """Reverse the most recent not-yet-undone change to rules, overrides or source participation.  Returns its description."""
        with self.lock:
            row = self.db.execute("SELECT rev,action,before FROM history WHERE undone=0 AND action NOT IN ('create','accept','refresh') "
                                  'ORDER BY rev DESC LIMIT 1').fetchone()
            if not row:
                raise SelectionError('Nothing to undo')
            rev, action, before = row[0], row[1], json.loads(row[2])
            self.db.execute('BEGIN IMMEDIATE')
            try:
                self._restore(before)
                self.db.execute('UPDATE history SET undone=1 WHERE rev=?', (rev,))
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise
            return action

    def _snapshot(self, what):
        snap = {}
        if 'rules' in what:
            snap['rules'] = [r.as_dict() | {'criteria': r.criteria} for r in self.rules()]
        if 'sources' in what:
            snap['sources'] = {k: [p, n] for k, p, n in self.db.execute('SELECT db_key,participating,note FROM source')}
        return snap

    def _restore(self, snap):
        if 'rules' in snap:
            self.db.execute('DELETE FROM rule')
            for r in snap['rules']:
                self.db.execute('INSERT INTO rule(id,origin,position,state,label,criteria,enabled,note,created_utc) VALUES(?,?,?,?,?,?,?,?,?)',
                                (r['id'], r['origin'], r['position'], r['state'], r['label'], json.dumps(r['criteria']), int(r['enabled']),
                                 r.get('note', ''), utc_now()))
        if 'sources' in snap:
            for k, (p, n) in snap['sources'].items():
                self.db.execute('UPDATE source SET participating=?,note=? WHERE db_key=?', (p, n, k))
        for key, value in snap.get('exact_overrides', ()):
            if value is None:
                self.db.execute('DELETE FROM override_exact WHERE db_key=? AND dir=? AND name=?', key)
            else:
                self.db.execute('INSERT INTO override_exact VALUES(?,?,?,?,?,?,?) ON CONFLICT(db_key,dir,name) DO UPDATE SET state=excluded.state,'
                                'display=excluded.display,note=excluded.note', (*key, value[0], value[1], value[2], utc_now()))
        if 'exact_overrides' in snap:
            self._bump_overrides()
        if 'overrides' in snap:
            for key, value in snap['overrides']:
                db_key, dir_k, name_k = key
                if value is None:
                    self.db.execute('DELETE FROM override WHERE db_key=? AND dir_k=? AND name_k=?', key)
                else:
                    self.db.execute('INSERT INTO override VALUES(?,?,?,?,?,?,?) ON CONFLICT(db_key,dir_k,name_k) DO UPDATE SET state=excluded.state,'
                                    'display=excluded.display,note=excluded.note', (db_key, dir_k, name_k, value[0], value[1], value[2], utc_now()))
            self._bump_overrides()

    def _mutate(self, action, what, change):
        with self.lock:
            before = self._snapshot(what)
            self.db.execute('BEGIN IMMEDIATE')
            try:
                change()
                self._log(action, before, self._snapshot(what))
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise

    # ---- rules -------------------------------------------------------------------------------------------------------------
    def rules(self):
        return [Rule(i, o, p, s, l, json.loads(c), e, n) for i, o, p, s, l, c, e, n in
                self.db.execute('SELECT id,origin,position,state,label,criteria,enabled,note FROM rule ORDER BY (origin<>\'owner\'),position,id')]

    def rule(self, rule_id):
        for r in self.rules():
            if r.id == rule_id:
                return r
        raise SelectionError('No such rule')

    def add_rule(self, state, criteria, label='', origin='owner', note='', top=True):
        """Add an explicit rule.  Owner rules go to the TOP of the owner list (the newest decision is the highest priority) so
        a deliberate decision always outranks what was there before."""
        if state not in STATES:
            raise SelectionError('State must be include, exclude or review')
        crit = normalise_criteria(criteria)
        if not crit:
            raise SelectionError('A rule needs at least one criterion')
        label = label.strip() or describe_criteria(crit)[:80]
        new = {}

        def change():
            if top:
                self.db.execute('UPDATE rule SET position=position+1 WHERE origin=?', (origin,))
                pos = 1
            else:
                pos = (self.db.execute('SELECT coalesce(max(position),0)+1 FROM rule WHERE origin=?', (origin,)).fetchone()[0])
            new['id'] = self.db.execute('INSERT INTO rule(origin,position,state,label,criteria,enabled,note,created_utc) VALUES(?,?,?,?,?,1,?,?)',
                                        (origin, pos, state, label, json.dumps(crit), note, utc_now())).lastrowid
        self._mutate('add rule', ('rules',), change)
        return new['id']

    def update_rule(self, rule_id, state=None, criteria=None, label=None, enabled=None, note=None):
        r = self.rule(rule_id)
        crit = normalise_criteria(criteria) if criteria is not None else r.criteria
        if state is not None and state not in STATES:
            raise SelectionError('State must be include, exclude or review')
        if not crit:
            raise SelectionError('A rule needs at least one criterion')

        def change():
            self.db.execute('UPDATE rule SET state=?,criteria=?,label=?,enabled=?,note=? WHERE id=?',
                            (state or r.state, json.dumps(crit), r.label if label is None else label, int(r.enabled if enabled is None else enabled),
                             r.note if note is None else note, rule_id))
        self._mutate('edit rule', ('rules',), change)

    def delete_rule(self, rule_id):
        self.rule(rule_id)
        self._mutate('delete rule', ('rules',), lambda: self.db.execute('DELETE FROM rule WHERE id=?', (rule_id,)))

    def move_rule(self, rule_id, delta):
        """Move a rule up (delta<0) or down (delta>0) within its own tier."""
        r = self.rule(rule_id)
        peers = [x for x in self.rules() if x.origin == r.origin]
        i = [x.id for x in peers].index(rule_id)
        j = i + (1 if delta > 0 else -1)
        if not 0 <= j < len(peers):
            return

        def change():
            order = [x.id for x in peers]
            order[i], order[j] = order[j], order[i]
            for pos, rid in enumerate(order, 1):
                self.db.execute('UPDATE rule SET position=? WHERE id=?', (pos, rid))
        self._mutate('reorder rule', ('rules',), change)

    # ---- occurrence overrides ----------------------------------------------------------------------------------------------
    def _bump_overrides(self):
        self.set_meta('override_rev', int(self.meta('override_rev', '0')) + 1)

    def set_override(self, db_key, dir_k, name_k, state, display='', note=''):
        """Explicit decision for ONE file occurrence, identified by catalogue + folded directory + folded name (stable across snapshots)."""
        if state not in STATES + ('clear',):
            raise SelectionError('State must be include, exclude, review or clear')
        key = (db_key, dir_k, name_k)
        with self.lock:
            old = self.db.execute('SELECT state,display,note FROM override WHERE db_key=? AND dir_k=? AND name_k=?', key).fetchone()
            self.db.execute('BEGIN IMMEDIATE')
            try:
                if state == 'clear':
                    self.db.execute('DELETE FROM override WHERE db_key=? AND dir_k=? AND name_k=?', key)
                else:
                    self.db.execute('INSERT INTO override VALUES(?,?,?,?,?,?,?) ON CONFLICT(db_key,dir_k,name_k) DO UPDATE SET state=excluded.state,'
                                    'display=excluded.display,note=excluded.note', (*key, state, display, note, utc_now()))
                self._bump_overrides()
                self._log('override', {'overrides': [[list(key), list(old) if old else None]]},
                          {'overrides': [[list(key), None if state == 'clear' else [state, display, note]]]})
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise

    def overrides(self, db_key=None):
        sql = 'SELECT db_key,dir_k,name_k,state,display,note FROM override'
        return self.db.execute(sql + (' WHERE db_key=? ORDER BY dir_k,name_k' if db_key else ' ORDER BY db_key,dir_k,name_k'), (db_key,) if db_key else ()).fetchall()

    def override_count(self):
        return (self.db.execute('SELECT count(*) FROM override').fetchone()[0] + self.db.execute('SELECT count(*) FROM override_exact').fetchone()[0])

    def exact_overrides(self, db_key=None):
        sql = 'SELECT db_key,dir,name,state,display,note FROM override_exact'
        return self.db.execute(sql + (' WHERE db_key=? ORDER BY dir,name' if db_key else ' ORDER BY db_key,dir,name'), (db_key,) if db_key else ()).fetchall()

    def set_override_exact(self, db_key, dir_, name, state, display='', note='', variants=()):
        """Explicit decision for ONE file occurrence identified by catalogue + EXACT directory + EXACT name (original spelling, stable across
        snapshots).  It outranks a legacy folded decision for that spelling.  `variants` = every exact (directory, name) in the catalogue that
        folds to the same key as this one (the caller reads them from the catalogue index).  When a legacy folded decision covers them it is
        SPLIT first: each other variant receives an exact decision with the legacy state (its effective behaviour is unchanged), the legacy
        row is removed, and only then is the new decision applied to this spelling - so decisions about the variants become independent
        without anything silently changing.  One undoable step."""
        if state not in STATES + ('clear',):
            raise SelectionError('State must be include, exclude, review or clear')
        folded = (cb.fold(dir_), cb.fold(name))
        key = (db_key, dir_, name)
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                before_x, after_x = [], []

                def put(k, value):
                    old = self.db.execute('SELECT state,display,note FROM override_exact WHERE db_key=? AND dir=? AND name=?', k).fetchone()
                    before_x.append([list(k), list(old) if old else None])
                    if value is None:
                        self.db.execute('DELETE FROM override_exact WHERE db_key=? AND dir=? AND name=?', k)
                    else:
                        self.db.execute('INSERT INTO override_exact VALUES(?,?,?,?,?,?,?) ON CONFLICT(db_key,dir,name) DO UPDATE SET state=excluded.state,'
                                        'display=excluded.display,note=excluded.note', (*k, value[0], value[1], value[2], utc_now()))
                    after_x.append([list(k), list(value) if value else None])
                legacy_before = legacy_after = None
                lkey = (db_key, folded[0], folded[1])
                legacy = self.db.execute('SELECT state,display,note FROM override WHERE db_key=? AND dir_k=? AND name_k=?', lkey).fetchone()
                if legacy and variants:
                    for vd, vn in variants:
                        if (vd, vn) != (dir_, name) and not self.db.execute('SELECT 1 FROM override_exact WHERE db_key=? AND dir=? AND name=?', (db_key, vd, vn)).fetchone():
                            put((db_key, vd, vn), [legacy[0], legacy[1], legacy[2]])
                    self.db.execute('DELETE FROM override WHERE db_key=? AND dir_k=? AND name_k=?', lkey)
                    legacy_before, legacy_after = list(legacy), None
                put(key, None if state == 'clear' else [state, display, note])
                self._bump_overrides()
                before, after = {'exact_overrides': before_x}, {'exact_overrides': after_x}
                if legacy_before is not None:
                    before['overrides'] = [[list(lkey), legacy_before]]
                    after['overrides'] = [[list(lkey), None]]
                self._log('override', before, after)
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise

    # ---- sources -----------------------------------------------------------------------------------------------------------
    def add_source(self, s, log=True):
        """s: dict(database,label,computer,mount,inventory_id,volume_id,scan_id,digest,files,bytes,scan_status).  Existing decisions
        are untouched; the new source is simply covered by the existing rules once previewed."""
        key = member_key(s['database'])
        if self.db.execute('SELECT 1 FROM source WHERE db_key=?', (key,)).fetchone():
            raise SelectionError(f'{s["label"]} is already in this project')

        def change():
            now = utc_now()
            self.db.execute('INSERT INTO source VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)',
                            (key, s['database'], s['label'], s.get('computer', ''), s.get('mount', ''), s.get('inventory_id', ''), s.get('volume_id', ''),
                             s.get('scan_id', ''), s.get('digest', ''), int(s.get('files', 0)), int(s.get('bytes', 0)), s.get('scan_status', ''), '', now, now))
        if log:
            self._mutate('add catalogue', ('sources',), change)
        else:
            change()
        return key

    def sources(self):
        return self.db.execute('SELECT db_key,database,label,computer,mount,inventory_id,volume_id,scan_id,digest,files,bytes,scan_status,participating,note,'
                               'added_utc,applied_utc FROM source ORDER BY label').fetchall()

    def relink(self, old_key, database, label=None):
        """A catalogue file has moved or been renamed: continue the same source under its new location.  The caller recognised the
        catalogue by its persistent inventory identity.  Decisions are re-keyed, never discarded.  Returns True when something changed."""
        new_key = member_key(database)
        if new_key == old_key:
            return False
        if self.db.execute('SELECT 1 FROM source WHERE db_key=?', (new_key,)).fetchone():
            raise SelectionError('That catalogue is already a separate source of this project')
        with self.lock:
            was_accepted = self.meta('accepted_hash', '') == self.rules_hash()
            self.db.execute('BEGIN IMMEDIATE')
            try:
                self.db.execute('UPDATE source SET db_key=?,database=?,label=COALESCE(?,label) WHERE db_key=?', (new_key, str(database), label, old_key))
                self.db.execute('UPDATE override SET db_key=? WHERE db_key=?', (new_key, old_key))
                self.db.execute('UPDATE override_exact SET db_key=? WHERE db_key=?', (new_key, old_key))
                self.db.execute('UPDATE preview SET db_key=? WHERE db_key=?', (new_key, old_key))
                self.db.execute('UPDATE preview_meta SET db_key=? WHERE db_key=?', (new_key, old_key))
                for rid, crit in self.db.execute('SELECT id,criteria FROM rule').fetchall():
                    if old_key in crit:
                        data = json.loads(crit)
                        if old_key in data.get('catalogue', []):
                            data['catalogue'] = [new_key if k == old_key else k for k in data['catalogue']]
                            self.db.execute('UPDATE rule SET criteria=? WHERE id=?', (json.dumps(data, sort_keys=True), rid))
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise
            if was_accepted:
                self.set_meta('accepted_hash', self.rules_hash())       # same decisions; only the catalogue's location changed
        return True

    def set_participation(self, db_key, participating, note=''):
        """Reversibly include/exclude a whole catalogue registration from consolidation estimates (nothing is deleted or renamed)."""
        if not self.db.execute('SELECT 1 FROM source WHERE db_key=?', (db_key,)).fetchone():
            raise SelectionError('No such catalogue in this project')
        self._mutate('catalogue participation', ('sources',), lambda: self.db.execute(
            'UPDATE source SET participating=?,note=? WHERE db_key=?', (1 if participating else 0, note, db_key)))

    def apply_snapshot(self, db_key, s):
        """Controlled refresh: record that the owner accepts the current snapshot of a catalogue.  Rules and overrides are untouched."""
        old = self.db.execute('SELECT scan_id,digest,files,bytes FROM source WHERE db_key=?', (db_key,)).fetchone()
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                self.db.execute('UPDATE source SET inventory_id=?,volume_id=?,scan_id=?,digest=?,files=?,bytes=?,scan_status=?,applied_utc=? WHERE db_key=?',
                                (s.get('inventory_id', ''), s.get('volume_id', ''), s.get('scan_id', ''), s['digest'], int(s['files']), int(s['bytes']),
                                 s.get('scan_status', ''), utc_now(), db_key))
                self._log('refresh', {}, {'db_key': db_key, 'before': list(old) if old else None, 'after': [s.get('scan_id'), s['digest'], s['files'], s['bytes']]})
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise

    # ---- identity of the current decision set -----------------------------------------------------------------------------
    def rules_hash(self):
        """Hash of everything that decides states: enabled rules in effective order + the override revision + classifier version."""
        plan = [(r.ref, r.origin, r.state, r.criteria) for r in effective_order(self.rules())]
        text = json.dumps([plan, self.meta('override_rev'), self.meta('classifier')], sort_keys=True)
        return hashlib.sha1(text.encode()).hexdigest()[:20]

    def accept(self):
        """Owner acceptance of the previewed decision set.  Requires a current preview of every participating, usable source."""
        h = self.rules_hash()
        have = {r[0] for r in self.db.execute('SELECT db_key FROM preview_meta WHERE rules_hash=?', (h,))}
        missing = [s[2] for s in self.sources() if s[12] and s[0] not in have]
        if missing:
            raise SelectionError('Preview the selection first; no current preview for: ' + ', '.join(missing))
        with self.lock:
            self.set_meta('accepted_hash', h)
            self.set_meta('accepted_utc', utc_now())
            self._log('accept', {}, {'rules_hash': h})
        return h

    def acceptance(self):
        h = self.rules_hash()
        acc = self.meta('accepted_hash', '')
        if not acc:
            return 'draft', ''
        return ('accepted', self.meta('accepted_utc')) if acc == h else ('modified since acceptance', self.meta('accepted_utc'))


def member_key(database) -> str:
    return hashlib.sha1(str(database).replace('\\', '/').lower().encode('utf-8')).hexdigest()[:16]
