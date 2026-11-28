"""DC6A catalogue inventory: exact statistics, advisory classification and metadata-only duplicate candidates.

Architecture (see DC6A_INVENTORY.md):
  * Every registered catalogue keeps its own independent catalogue + portable browser index (DC4/DC5).  Nothing here changes
    either of them and there is no master file index.  Catalogues and indexes are only ever opened read-only; no physical drive
    is touched.
  * Per catalogue the statistics are computed by SQLite aggregation (GROUP BY over the browser index, streamed in fixed-size
    batches), never by loading file records into Python or J.  Only the AGGREGATES (a few thousand rows per catalogue, plus the
    directory-name distribution) are stored, in one clearly derived cache file `dc6a-inventory.derived.sqlite` in the browser
    cache directory.  It is keyed by the index fingerprint, so a changed catalogue is recomputed; it is safe to delete.
  * Combining catalogues is a SQL GROUP BY over those aggregates, so any subset of catalogues is instant once prepared.
  * Duplicate candidates are the one cross-catalogue computation: files are grouped by metadata inside a disposable workspace
    SQLite file, progressively pruned (a file that cannot share a size with another cannot share a name+size either), then
    deleted.  Candidates are NOT verified duplicates: no content is read and no drive is accessed.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import catalogue_browse as cb
import catalogue_classify as cc
import catalogue_dimensions as dm
from active_catalogue import QueryCancelled

INVENTORY_VERSION = 1
CACHE_NAME = 'dc6a-inventory.derived.sqlite'
EPOCH = _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc)

# dimension id -> (title, column titles, default sort (column, descending))
DIMENSIONS = {
    'catalogue': ('Catalogues', ('Catalogue', 'Files', 'Logical size', '% of size', 'Scan status'), (2, True)),
    'category': ('Classification (advisory)', ('Category', 'Files', 'Logical size', '% of files', '% of size'), (2, True)),
    'rule': ('Classification rules and explanations', ('Rule', 'Files', 'Logical size', 'Category', 'Why (rule explanation)'), (2, True)),
    'extension': ('File extensions', ('Extension', 'Files', 'Logical size', '% of size', 'Extension class (advisory)'), (2, True)),
    'extclass': ('Extension classes (advisory)', ('Extension class', 'Distinct extensions', 'Files', 'Logical size', '% of size'), (3, True)),
    'toplevel': ('Top-level directories', ('Top-level directory', 'Files', 'Logical size', '% of files', '% of size'), (2, True)),
    'dirname': ('Directory names (files directly inside)', ('Directory name', 'Directories', 'Files (direct)', 'Logical size', '% of size'), (3, True)),
    'year': ('Modification year', ('Year', 'Files', 'Logical size', '% of files', '% of size'), (0, False)),
    'size': ('File size', ('Size range', 'Files', 'Logical size', '% of files', '% of size'), (0, False)),
    'quality': ('Missing or invalid metadata', ('Check (checks overlap)', 'Files', 'Logical size', '% of files', 'Meaning'), (0, False)),
    'state': ('Recorded file state', ('State', 'Files', 'Logical size', '% of files', '% of size'), (1, True)),
    'dup': ('Duplicate candidates (metadata only)', ('Candidate group type', 'Candidate groups', 'Files in those groups',
                                                      'Surplus copies (upper bound)', 'Groups spanning catalogues'), (0, False)),
}
ORDER = tuple(DIMENSIONS)

SIZE_BUCKETS = (('0 bytes', 0, 1), ('1 byte to 1 KiB', 1, 1024 + 1), ('over 1 KiB to 10 KiB', 1025, 10 * 1024 + 1),
                ('over 10 KiB to 100 KiB', 10 * 1024 + 1, 100 * 1024 + 1), ('over 100 KiB to 1 MiB', 100 * 1024 + 1, 2 ** 20 + 1),
                ('over 1 MiB to 10 MiB', 2 ** 20 + 1, 10 * 2 ** 20 + 1), ('over 10 MiB to 100 MiB', 10 * 2 ** 20 + 1, 100 * 2 ** 20 + 1),
                ('over 100 MiB to 1 GiB', 100 * 2 ** 20 + 1, 2 ** 30 + 1), ('over 1 GiB to 10 GiB', 2 ** 30 + 1, 10 * 2 ** 30 + 1),
                ('over 10 GiB', 10 * 2 ** 30 + 1, None))
QUALITY = (
    ('nosize', 'Size unknown or invalid', 'The catalogue holds no usable logical size (stored as unknown).'),
    ('zero', 'Zero-length files', 'Size recorded as exactly 0 bytes.'),
    ('nomtime', 'Modified time missing or invalid', 'No usable modification time (stored as unknown).'),
    ('pre1980', 'Modified before 1980', 'Modification time before 1 January 1980 (often a default or corrupt timestamp).'),
    ('future', 'Modified after the scan finished', 'Modification time later than the end of the scan that recorded it.'),
    ('noext', 'No extension', 'File name has no extension (a leading dot alone is not one).'),
    ('state:missing', 'Recorded as missing', 'Last known record of a file not seen in the latest scan.'),
    ('state:unknown', 'State unknown', 'Scanner could not establish the file state.'),
)


class InventoryError(Exception):
    """A user-presentable problem."""


def human(n: int) -> str:
    n = int(n)
    if n < 1024:
        return f'{n} B'
    unit = min(4, (n.bit_length() - 1) // 10)
    return f"{n / 1024 ** unit:.2f} {('B', 'KiB', 'MiB', 'GiB', 'TiB')[unit]}"


def member_key(database) -> str:
    return hashlib.sha1(str(database).replace('\\', '/').lower().encode('utf-8')).hexdigest()[:16]


def cache_path(cache_dir=None) -> Path:
    return (Path(cache_dir) if cache_dir else cb.default_cache_dir()) / CACHE_NAME


# ----------------------------------------------------------------------------------------------------- derived cache
SCHEMA = '''
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS source(db_key TEXT PRIMARY KEY, database TEXT NOT NULL, label TEXT NOT NULL, computer TEXT NOT NULL,
  mount TEXT NOT NULL, scan_id TEXT NOT NULL, scan_status TEXT NOT NULL, digest TEXT NOT NULL, files INTEGER NOT NULL,
  bytes INTEGER NOT NULL, unknown INTEGER NOT NULL, computed_utc TEXT NOT NULL, seconds REAL NOT NULL);
CREATE TABLE IF NOT EXISTS dim(db_key TEXT NOT NULL, dim TEXT NOT NULL, key TEXT NOT NULL, label TEXT NOT NULL, label_k TEXT NOT NULL,
  n INTEGER NOT NULL, bytes INTEGER NOT NULL, unknown INTEGER NOT NULL, aux INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(db_key, dim, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dup(sel_key TEXT NOT NULL, level TEXT NOT NULL, groups INTEGER NOT NULL, files INTEGER NOT NULL,
  bytes INTEGER NOT NULL, surplus_files INTEGER NOT NULL, surplus_bytes INTEGER NOT NULL, cross_groups INTEGER NOT NULL,
  cross_files INTEGER NOT NULL, aux INTEGER NOT NULL DEFAULT 0, computed_utc TEXT NOT NULL, PRIMARY KEY(sel_key, level)) WITHOUT ROWID;
'''


class Cache:
    """The derived aggregate store.  It never holds file records and is rebuilt automatically when it does not match."""

    def __init__(self, cache_dir=None):
        self.path = cache_path(cache_dir)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = self._open()

    def _open(self):
        for attempt in range(2):
            db = sqlite3.connect(self.path, timeout=60, check_same_thread=False, isolation_level=None)
            try:
                db.execute('PRAGMA journal_mode=DELETE')
                db.execute('PRAGMA synchronous=NORMAL')
                db.executescript(SCHEMA)
                row = db.execute("SELECT value FROM meta WHERE key='version'").fetchone()
                if row is None:
                    db.execute("INSERT INTO meta VALUES('version',?)", (f'{INVENTORY_VERSION}.{cc.CLASSIFIER_VERSION}',))
                    return db
                if row[0] == f'{INVENTORY_VERSION}.{cc.CLASSIFIER_VERSION}':
                    return db
            except sqlite3.DatabaseError:
                pass
            db.close()
            for extra in (self.path, Path(str(self.path) + '-journal')):   # derived data: discard and rebuild
                extra.unlink(missing_ok=True)
        raise InventoryError('The derived inventory cache could not be prepared')

    def close(self):
        self.db.close()

    def source(self, db_key):
        return self.db.execute('SELECT db_key,database,label,computer,mount,scan_id,scan_status,digest,files,bytes,unknown FROM source '
                               'WHERE db_key=?', (db_key,)).fetchone()

    def forget(self, db_key):
        self.db.execute('DELETE FROM dim WHERE db_key=?', (db_key,))
        self.db.execute('DELETE FROM source WHERE db_key=?', (db_key,))


# ------------------------------------------------------------------------------------------------ per-catalogue statistics
def _interrupt(con, cancel):
    con.set_progress_handler(lambda: bool(cancel is not None and cancel.is_set()), 2000)


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise QueryCancelled('Inventory calculation cancelled')


def _open_index(browser: cb.Browser) -> sqlite3.Connection:
    con = sqlite3.connect(browser.sidecar.as_uri() + '?mode=ro', uri=True, check_same_thread=False)
    con.execute('PRAGMA query_only=ON')
    con.execute('PRAGMA cache_size=-65536')
    return con


def _label(ext: str) -> str:
    return ext or '(no extension)'


def compute_member(cache: Cache, member: cb.Member, scan_status='', progress=None, cancel=None, force=False) -> dict:
    """Make sure the cache holds current statistics for one usable member.  Returns {'computed': bool, ...}."""
    browser = member.browser
    key = member_key(member.database)
    digest = f"{browser.meta['fingerprint']}|{INVENTORY_VERSION}|{cc.CLASSIFIER_VERSION}"
    have = cache.source(key)
    if have and have[7] == digest and not force:
        return {'computed': False, 'key': key}
    started = time.monotonic()
    F, D = browser.F, browser.D
    con = _open_index(browser)
    _interrupt(con, cancel)
    rows: list[tuple] = []          # (dim, key, label, n, bytes, unknown, aux)

    def step(text, fraction=None):
        _check(cancel)
        if progress:
            progress(text)

    try:
        total, nbytes, unknown = con.execute(f'SELECT count(*),coalesce(sum(size),0),count(*)-count(size) FROM {F}').fetchone()
        scan_end = cb.scan_end_ns(browser.meta)

        step('statistics: extensions')
        for ext, n, b, u in con.execute(f'SELECT ext,count(*),coalesce(sum(size),0),count(*)-count(size) FROM {F} GROUP BY ext'):
            rows.append(('extension', ext, _label(ext), n, b, u, int(ext in cc.RECOGNISED_EXTENSIONS)))

        step('statistics: file states')
        for state, n, b, u in con.execute(f'SELECT state,count(*),coalesce(sum(size),0),count(*)-count(size) FROM {F} GROUP BY state'):
            name = cb.STATE_NAMES.get(state, 'other')
            rows.append(('state', name, name, n, b, u, state))

        step('statistics: modification years')
        year_sql = (f"CASE WHEN mtime IS NULL THEN 'unknown' ELSE printf('%04d', {cb.YEAR_SQL.replace('f.', '')}) END")
        for key_, n, b, u in con.execute(f'SELECT {year_sql},count(*),coalesce(sum(size),0),count(*)-count(size) FROM {F} GROUP BY 1'):
            rows.append(('year', key_, 'Unknown' if key_ == 'unknown' else key_, n, b, u, 0 if key_ != 'unknown' else 1))

        step('statistics: file sizes')
        cases = ' '.join(f'WHEN size>={lo}' + (f' AND size<{hi}' if hi is not None else '') + f' THEN {i}' for i, (_, lo, hi) in enumerate(SIZE_BUCKETS))
        for bucket, n, b, u in con.execute(f'SELECT CASE WHEN size IS NULL THEN -1 {cases} END,count(*),coalesce(sum(size),0),count(*)-count(size) FROM {F} GROUP BY 1'):
            rows.append(('size', f'{bucket:02d}' if bucket >= 0 else 'unknown',
                         'Unknown or invalid size' if bucket < 0 else SIZE_BUCKETS[bucket][0], n, b, u, bucket + 1))

        step('statistics: top-level directories')
        root = con.execute(f"SELECT dir_id,dn,db,du FROM {D} WHERE dir=''").fetchone()
        if root and root[1]:
            rows.append(('toplevel', '', '(files directly in the root)', root[1], root[2], root[3], 0))
        if root:
            for dir_k, dir_, n, b, u in con.execute(f'SELECT dir_k,min(dir),sum(sn),sum(sb),sum(su) FROM {D} WHERE parent_id=? GROUP BY dir_k', (root[0],)):
                rows.append(('toplevel', dir_k, dir_, n, b, u, 0))

        step('statistics: directory names')
        leaf = "length(rtrim(dir_k, replace(dir_k,'/','')))+1"
        for leaf_k, leaf_, dirs, n, b, u in con.execute(
                f'SELECT substr(dir_k,{leaf}),min(substr(dir,{leaf})),count(*),sum(dn),sum(db),sum(du) FROM {D} GROUP BY 1'):
            rows.append(('dirname', leaf_k, leaf_ or '(drive root)', n, b, u, dirs))

        step('statistics: data quality')
        quality = {'nosize': (f'size IS NULL', ()), 'zero': ('size=0', ()), 'nomtime': ('mtime IS NULL', ()),
                   'pre1980': ('mtime<?', (cb.PRE1980_NS,)), 'noext': ("ext=''", ())}
        if scan_end is not None:
            quality['future'] = ('mtime>?', (scan_end,))
        for name, code in (('missing', 3), ('unknown', 4)):
            quality['state:' + name] = ('state=?', (code,))
        for i, (qkey, title, meaning) in enumerate(QUALITY):
            where, args = quality.get(qkey, (None, ()))
            n = b = u = 0
            if where:
                n, b, u = con.execute(f'SELECT count(*),coalesce(sum(size),0),count(*)-count(size) FROM {F} WHERE {where}', args).fetchone()
            rows.append(('quality', qkey, title, n, b, u, i))

        step('statistics: classification (advisory)')
        prefix = (browser.meta.get('scope_root') or '').strip('/').lower()
        prefix = prefix + '/' if prefix else ''
        by_rule: dict[str, list] = {r.id: [0, 0, 0] for r in cc.RULES}
        cursor = con.execute(
            f'SELECT d.dir_k,g.ext,g.sp,g.n,g.b,g.u FROM (SELECT dir_id,ext,{cc.special_sql("name_k")} AS sp,count(*) AS n,'
            f'coalesce(sum(size),0) AS b,count(*)-count(size) AS u FROM {F} GROUP BY dir_id,ext,sp) g JOIN {D} d ON d.dir_id=g.dir_id')
        seen = 0
        while True:
            batch = cursor.fetchmany(20000)
            if not batch:
                break
            for dir_k, ext, sp, n, b, u in batch:
                full = (prefix + dir_k).strip('/')
                acc = by_rule[cc.classify(full, ext, sp)]
                acc[0] += n
                acc[1] += b
                acc[2] += u
            seen += len(batch)
            step(f'statistics: classification (advisory) - {seen:,} directory/extension groups')
        order = {c: i for i, (c, _) in enumerate(cc.CATEGORIES)}
        by_cat: dict[str, list] = {c: [0, 0, 0] for c, _ in cc.CATEGORIES}
        for rid, (n, b, u) in by_rule.items():
            if n:
                rule = cc.RULE[rid]
                rows.append(('rule', rid, rid, n, b, u, order[rule.category]))
                for k, v in enumerate((n, b, u)):
                    by_cat[rule.category][k] += v
        for cat, (n, b, u) in by_cat.items():
            if n:
                rows.append(('category', cat, cc.CATEGORY_NAMES[cat], n, b, u, order[cat]))
    except sqlite3.OperationalError as exc:
        if cancel is not None and cancel.is_set():
            raise QueryCancelled('Inventory calculation cancelled') from exc
        raise
    finally:
        con.close()

    seconds = time.monotonic() - started
    status = scan_status or 'unknown'
    rows.append(('catalogue', key, member.label, total, nbytes, unknown, 0))
    db = cache.db
    db.execute('BEGIN IMMEDIATE')
    try:
        cache.forget(key)
        db.executemany('INSERT INTO dim VALUES(?,?,?,?,?,?,?,?,?)',
                       ((key, d, k, lab, cb.fold(lab), n, b, u, aux) for d, k, lab, n, b, u, aux in rows))
        db.execute('INSERT INTO source VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (key, member.database, member.label, member.computer, member.mount, browser.meta['scan_id'], status, digest,
                    total, nbytes, unknown, _dt.datetime.now(_dt.timezone.utc).isoformat(), seconds))
        db.execute('COMMIT')
    except BaseException:
        db.execute('ROLLBACK')
        raise
    return {'computed': True, 'key': key, 'seconds': seconds}


def open_member_readonly(database) -> cb.Member:
    """Like cb.open_member, but NEVER builds or rewrites a browser index: a missing or stale index is reported as unavailable.
    Used for examining real catalogues strictly read-only (reports, verification)."""
    try:
        snaps = cb.list_snapshots(database)
        if not snaps:
            return cb.Member(database, error='The catalogue has no finished snapshot')
        snap = snaps[0]
        fp = cb.source_fingerprint(cb.ActiveCatalogue(database), snap)
        digest = cb._fingerprint_digest(fp)
        for candidate in (cb.index_path_for(database), cb.fallback_index_path(database, snap.inventory_id)):
            if candidate.exists() and cb._snapshot_row(candidate, snap.scan_id, digest, snap.inventory_id):
                return cb.Member(database, cb.Browser(candidate, scan_id=snap.scan_id))
        return cb.Member(database, error='The portable browser index is missing or out of date (not rebuilt in read-only mode)')
    except cb.BrowseError as exc:
        return cb.Member(database, error=str(exc))
    except (sqlite3.DatabaseError, OSError) as exc:
        return cb.Member(database, error=f'{type(exc).__name__}: {exc}')


# ------------------------------------------------------------------------------------------------------------------- views
def _selection(cache: Cache, keys):
    keys = [k for k in keys if cache.source(k)]
    if not keys:
        raise InventoryError('No prepared catalogue is selected')
    return keys, ','.join('?' * len(keys))


def source_rows(cache: Cache, keys):
    keys, marks = _selection(cache, keys)
    return cache.db.execute(f'SELECT db_key,database,label,computer,mount,scan_status,files,bytes,unknown FROM source WHERE db_key IN ({marks}) '
                            'ORDER BY label', keys).fetchall()


def totals(cache: Cache, keys):
    keys, marks = _selection(cache, keys)
    return cache.db.execute(f'SELECT count(*),sum(files),sum(bytes),sum(unknown) FROM source WHERE db_key IN ({marks})', keys).fetchone()


def pct(part, whole) -> str:
    return '-' if not whole else f'{100.0 * part / whole:.2f}%'


# sort expressions per dimension column (all deterministic; ties fall back to the key)
_SORT = {
    'generic': ('label_k', 'n', 'bytes', 'n', 'bytes'),
    'catalogue': ('label_k', 'n', 'bytes', 'bytes', 'label_k'),
    'extension': ('label_k', 'n', 'bytes', 'bytes', 'aux'),
    'dirname': ('label_k', 'aux', 'n', 'bytes', 'bytes'),
    'rule': ('key', 'n', 'bytes', 'aux', 'key'),
    'year': ('key', 'n', 'bytes', 'n', 'bytes'),
    'size': ('aux', 'n', 'bytes', 'n', 'bytes'),
    'quality': ('aux', 'n', 'bytes', 'n', 'aux'),
}
_FIXED_ORDER_DIMS = {'quality': 'aux', 'size': 'aux'}


@dataclass
class View:
    dim: str
    columns: tuple
    rows: list           # [(key, [5 display cells])]
    matching: int        # rows matching the filter
    shown_n: int         # files represented by the matching rows
    shown_bytes: int
    total_n: int         # files in the whole dimension for the selected catalogues
    total_bytes: int
    sort: int
    descending: bool
    page: int
    page_size: int


def view(cache: Cache, keys, dim, text_filter='', sort=-1, descending=False, page=0, page_size=100) -> View:
    if dim not in DIMENSIONS or dim == 'dup':
        raise InventoryError(f'Unknown statistical dimension {dim!r}')
    keys, marks = _selection(cache, keys)
    if dim == 'extclass':
        return _extclass_view(cache, keys, marks, text_filter, sort, descending, page, page_size)
    title, columns, default = DIMENSIONS[dim]
    if sort < 0 or sort >= len(columns):
        sort, descending = default
    sortset = _SORT.get(dim, _SORT['generic'])
    where, args = f'db_key IN ({marks}) AND dim=?', [*keys, dim]
    base_args = list(args)
    if text_filter.strip():
        pattern = cb.like_pattern(text_filter.strip(), anchored=cb.has_wildcard(text_filter))
        if dim == 'rule':     # rules are found by id, category or explanation words
            ids = [r.id for r in cc.RULES if cb.fold(text_filter.strip()) in cb.fold(r.id + ' ' + cc.CATEGORY_NAMES[r.category] + ' ' + r.explanation)]
            where += (' AND key IN (' + ','.join('?' * len(ids)) + ')') if ids else ' AND 0'
            args += ids
        else:
            where += " AND label_k LIKE ? ESCAPE '\\'"
            args.append(pattern)
    total_n, total_bytes = cache.db.execute(f'SELECT coalesce(sum(n),0),coalesce(sum(bytes),0) FROM dim WHERE db_key IN ({marks}) AND dim=?',
                                            base_args).fetchone()
    expr = sortset[sort]
    direction = 'DESC' if descending else 'ASC'
    aux_agg = 'sum(aux)' if dim == 'dirname' else 'max(aux)'      # directory counts add up; order/flag columns do not
    column = {'label_k': 'label_k', 'key': 'key', 'n': 'sum(n)', 'bytes': 'sum(bytes)', 'aux': aux_agg}[expr]
    order = f'{column} {direction}, key ASC'
    matching, shown_n, shown_bytes = cache.db.execute(
        f'SELECT count(*),coalesce(sum(n),0),coalesce(sum(bytes),0) FROM (SELECT key,sum(n) n,sum(bytes) bytes FROM dim WHERE {where} GROUP BY key)', args).fetchone()
    sql = (f'SELECT key,min(label),sum(n),sum(bytes),sum(unknown),{aux_agg},count(*),min(label_k) AS label_k FROM dim WHERE {where} GROUP BY key '
           f'ORDER BY {order} LIMIT ? OFFSET ?')
    rows = []
    overall = inv_totals = totals(cache, keys)
    if dim == 'quality':       # the checks overlap, so shares are of the whole selection, not of the sum of the checks
        total_n, total_bytes = overall[1], overall[2]
    for key, label, n, b, u, aux, ncat, _ in cache.db.execute(sql, [*args, page_size, page * page_size]):
        rows.append((key, cells(dim, key, label, n, b, u, aux, ncat, total_n, total_bytes, cache)))
    return View(dim, columns, rows, matching, shown_n, shown_bytes, total_n, total_bytes, sort, bool(descending), page, page_size)


def _extclass_view(cache, keys, marks, text_filter, sort, descending, page, page_size) -> View:
    """Extension classes (recognised / plausible unknown / unusual / none) derived from the per-extension statistics.  Descriptive only:
    nothing is hidden or excluded because of an unusual extension string."""
    title, columns, default = DIMENSIONS['extclass']
    if sort < 0 or sort >= len(columns):
        sort, descending = default
    agg = {c: [set(), 0, 0, 0] for c, _ in dm.EXT_CLASSES}
    for key, n, b, u in cache.db.execute(f"SELECT key,sum(n),sum(bytes),sum(unknown) FROM dim WHERE db_key IN ({marks}) AND dim='extension' GROUP BY key", keys):
        a = agg[dm.ext_class(key)]
        a[0].add(key)
        a[1] += n
        a[2] += b
        a[3] += u
    total_n = sum(a[1] for a in agg.values())
    total_b = sum(a[2] for a in agg.values())
    items = [(c, dm.EXT_CLASS_NAMES[c], len(a[0]), a[1], a[2], a[3]) for c, a in agg.items() if a[1]]
    if text_filter.strip():
        needle = cb.fold(text_filter.strip().replace('*', ''))
        items = [i for i in items if needle in cb.fold(i[1])]
    sk = {0: lambda i: i[1], 1: lambda i: i[2], 2: lambda i: i[3], 3: lambda i: i[4], 4: lambda i: i[4]}[sort]
    items.sort(key=lambda i: (sk(i), i[0]), reverse=bool(descending))
    rows = [(c, [label, f'{d:,}', f'{n:,}', human(b) + (f' (+{u:,} unknown)' if u else ''), pct(b, total_b)])
            for c, label, d, n, b, u in items[page * page_size:(page + 1) * page_size]]
    return View('extclass', columns, rows, len(items), sum(i[3] for i in items), sum(i[4] for i in items), total_n, total_b, sort, bool(descending), page, page_size)


def cells(dim, key, label, n, b, u, aux, ncat, total_n, total_bytes, cache):
    size = human(b) + (f' (+{u:,} unknown)' if u else '')
    if dim == 'extension':
        klass = dm.ext_class(key)
        note = {'recognised': 'yes - recognised', 'none': 'none - no extension',
                'plausible': 'NO - plausible unknown extension, kept visible', 'unusual': 'NO - unusual extension string, kept visible'}[klass]
        return [label, f'{n:,}', size, pct(b, total_bytes), note]
    if dim == 'dirname':
        return [label, f'{aux:,}', f'{n:,}', size, pct(b, total_bytes)]
    if dim == 'rule':
        rule = cc.RULE[key]
        return [key, f'{n:,}', size, cc.CATEGORY_NAMES[rule.category], f'[{rule.basis}] {rule.explanation}']
    if dim == 'catalogue':
        status = cache.db.execute('SELECT scan_status FROM source WHERE db_key=?', (key,)).fetchone()
        return [label, f'{n:,}', size, pct(b, total_bytes), (status[0] if status else '') + (' (coverage incomplete)' if status and status[0] != 'completed' else '')]
    if dim == 'quality':
        meaning = next((m for k, _, m in QUALITY if k == key), '')
        return [label, f'{n:,}', size, pct(n, total_n), meaning]
    return [label, f'{n:,}', size, pct(n, total_n), pct(b, total_bytes)]


def drill_spec(dim: str, key: str) -> str:
    """The BrowseQuery.inventory spec reproducing one Inventory row, or '' when the row cannot be drilled into."""
    if dim == 'extension':
        return f'ext:{key}' if key else 'noext:'
    if dim == 'extclass':
        return f'extclass:{key}'
    if dim == 'category':
        return f'cat:{key}'
    if dim == 'rule':
        return f'rule:{key}'
    if dim == 'toplevel':
        return f'top:{key}'
    if dim == 'dirname':
        return f'dirname:{key}'
    if dim == 'year':
        return f'year:{key}'
    if dim == 'size':
        if key == 'unknown':
            return 'size:unknown'
        lo, hi = SIZE_BUCKETS[int(key)][1:]
        return f'size:{lo}-' + ('' if hi is None else str(hi))
    if dim == 'state':
        return f'state:{key}'
    if dim == 'quality':
        return key if ':' in key else f'{key}:'
    return ''


def describe_spec(spec: str, label: str = '') -> str:
    """Readable text for a drill-down spec (shown above the browser results); several conditions read 'a, and b'."""
    if cb.INV_SEP in (spec or ''):
        return ', and '.join(describe_spec(part, label if i == 0 else '') for i, part in enumerate(spec.split(cb.INV_SEP)))
    kind, _, value = (spec or '').partition(':')
    if kind == 'content':
        return f'content type {dm.CONTENT_NAMES.get(value, value)}'
    if kind == 'ctxp':
        return f'primary storage context {dm.CONTEXT_NAMES.get(value, value)}'
    if kind == 'ctxany':
        return f'storage context includes {dm.CONTEXT_NAMES.get(value, value)}'
    if kind == 'extclass':
        return f'extension class {dm.EXT_CLASS_NAMES.get(value, value).lower()}'
    if kind == 'selstate':
        return f'selection state {value.capitalize()}'
    if kind == 'selref':
        return label or f'effective selection rule {value}'
    if kind in ('dupsize', 'dupns', 'dupnsm', 'duppath'):
        return label or 'members of one duplicate-candidate group (metadata match only, not verified duplicates)'
    if kind == 'cat':
        return f'category {cc.CATEGORY_NAMES.get(value, value)}'
    if kind == 'rule' and value in cc.RULE:
        return f'classification rule {cc.explain(value)}'
    if kind == 'ext':
        return f'extension {value}'
    if kind == 'noext':
        return 'files without an extension'
    if kind == 'top':
        return f'top-level directory {label or value or "(files directly in the root)"}'
    if kind == 'dirname':
        return f'files directly inside directories named {label or value}'
    if kind == 'year':
        return f'modified in {label or value}'
    if kind == 'size':
        return f'size range {label or value}'
    if kind == 'state':
        return f'recorded state {value}'
    meaning = {q[0]: q[1] for q in QUALITY}
    return meaning.get(kind, label or spec)


def classify_row(browser: cb.Browser, detail: dict) -> str:
    """Advisory classification line for one file occurrence (rule id, category and why)."""
    prefix = (browser.meta.get('scope_root') or '').strip('/').lower()
    full = '/'.join(p for p in (prefix, cb.fold(detail['directory'])) if p)
    name_k = cb.fold(detail['name'])
    ext = name_k[name_k.rfind('.'):] if name_k.rfind('.') > 0 else ''
    return cc.explain(cc.classify(full, ext, cc.special_of(name_k)))


# ------------------------------------------------------------------------------------------------- duplicate candidates
LEVELS = (
    ('size', 'Identical file size (size over 0)'),
    ('name_size', 'Identical file name and size'),
    ('name_size_mtime', 'Identical name, size and modification time'),
    ('path', 'Repeated relative path across catalogues'),
)


def selection_key(cache: Cache, keys) -> str:
    parts = []
    for k in sorted(keys):
        row = cache.source(k)
        if row:
            parts.append(f'{k}:{row[7]}')
    return hashlib.sha1('|'.join(parts).encode()).hexdigest()


def duplicate_rows(cache: Cache, keys):
    rows = cache.db.execute('SELECT level,groups,files,bytes,surplus_files,surplus_bytes,cross_groups,cross_files,aux FROM dup WHERE sel_key=?',
                            (selection_key(cache, keys),)).fetchall()
    order = [k for k, _ in LEVELS]
    return sorted(rows, key=lambda r: order.index(r[0]))


def compute_duplicates(cache: Cache, members: dict, keys, progress=None, cancel=None, force=False, work_dir=None):
    """Metadata-only duplicate-candidate statistics for the selected, prepared catalogues.  Returns True when computed.

    `members` maps db_key -> cb.Member.  Work happens in a disposable SQLite file in the cache directory that is removed at the
    end; each browser index is attached read-only one at a time.  A file only enters a later (more specific) level when it already
    belongs to a repeated group of the previous level, which keeps the workspace small.  Existing results are reused."""
    keys = [k for k in keys if k in members and members[k].ok and cache.source(k)]
    if not keys:
        raise InventoryError('No prepared catalogue is selected')
    sel = selection_key(cache, keys)
    if not force and cache.db.execute('SELECT count(*) FROM dup WHERE sel_key=?', (sel,)).fetchone()[0] == len(LEVELS):
        return False
    work = Path(work_dir) if work_dir else cache.path.parent
    return _compute_duplicates_impl(cache, members, keys, sel, progress, cancel, work, time.monotonic())


def _compute_duplicates_impl(cache, members, keys, sel, progress, cancel, work, started):
    path = work / f'dc6a-dup-work-{os.getpid()}.tmp'
    for extra in (path, Path(str(path) + '-journal')):
        extra.unlink(missing_ok=True)
    # a file: URI so that read-only ATTACH of the indexes is honoured
    con = sqlite3.connect(path.as_uri(), uri=True, isolation_level=None, check_same_thread=False)

    def step(text):
        _check(cancel)
        if progress:
            progress(text)
    try:
        con.execute('PRAGMA journal_mode=OFF')
        con.execute('PRAGMA synchronous=OFF')
        con.execute('PRAGMA temp_store=FILE')
        con.execute('PRAGMA cache_size=-65536')
        _interrupt(con, cancel)
        con.executescript('''
          CREATE TABLE s1(size INTEGER PRIMARY KEY, n INTEGER, nc INTEGER) WITHOUT ROWID;
          CREATE TABLE s2(name_k TEXT, size INTEGER, n INTEGER, nc INTEGER, PRIMARY KEY(name_k,size)) WITHOUT ROWID;
          CREATE TABLE s3(name_k TEXT, size INTEGER, mtime INTEGER, n INTEGER, nc INTEGER, PRIMARY KEY(name_k,size,mtime)) WITHOUT ROWID;
          CREATE TABLE nm(name_k TEXT PRIMARY KEY, nc INTEGER) WITHOUT ROWID;
          CREATE TABLE p(path_k TEXT PRIMARY KEY, n INTEGER, nc INTEGER, smin INTEGER, smax INTEGER) WITHOUT ROWID;''')
        total = len(keys)

        def each(label, sql):
            for i, k in enumerate(keys, 1):
                m = members[k]
                b = m.browser
                step(f'duplicate candidates - {label} - catalogue {i} of {total}: {m.label}')
                prefix = (b.meta.get('scope_root') or '').strip('/').lower()
                prefix = prefix + '/' if prefix else ''
                con.execute('ATTACH DATABASE ? AS src', (b.sidecar.as_uri() + '?mode=ro',))
                try:
                    con.execute(sql.replace('{F}', 'src.' + b.F).replace('{D}', 'src.' + b.D), {'prefix': prefix})
                finally:
                    con.execute('DETACH DATABASE src')

        each('sizes', 'INSERT INTO s1 SELECT size,count(*),1 FROM {F} WHERE size>0 GROUP BY size ON CONFLICT(size) DO UPDATE SET n=n+excluded.n,nc=nc+1')
        each('names and sizes', 'INSERT INTO s2 SELECT f.name_k,f.size,count(*),1 FROM {F} f JOIN s1 ON s1.size=f.size AND s1.n>1 WHERE f.size>0 '
                                'GROUP BY f.name_k,f.size ON CONFLICT(name_k,size) DO UPDATE SET n=n+excluded.n,nc=nc+1')
        each('names, sizes and times', 'INSERT INTO s3 SELECT f.name_k,f.size,f.mtime,count(*),1 FROM {F} f JOIN s2 ON s2.name_k=f.name_k AND s2.size=f.size AND s2.n>1 '
                                       'WHERE f.size>0 AND f.mtime IS NOT NULL GROUP BY f.name_k,f.size,f.mtime ON CONFLICT(name_k,size,mtime) DO UPDATE SET n=n+excluded.n,nc=nc+1')
        each('file names', 'INSERT INTO nm SELECT name_k,1 FROM {F} GROUP BY name_k ON CONFLICT(name_k) DO UPDATE SET nc=nc+1')
        each('relative paths', "INSERT INTO p SELECT :prefix||(CASE WHEN d.dir_k='' THEN '' ELSE d.dir_k||'/' END)||f.name_k,count(*),1,min(f.size),max(f.size) "
                               "FROM {F} f JOIN {D} d ON d.dir_id=f.dir_id JOIN nm ON nm.name_k=f.name_k AND nm.nc>1 "
                               "GROUP BY 1 ON CONFLICT(path_k) DO UPDATE SET n=n+excluded.n,nc=nc+1,smin=min(smin,excluded.smin),smax=max(smax,excluded.smax)")
        step('duplicate candidates - summarising')
        out = []
        out.append(('size',) + con.execute(
            'SELECT count(*),coalesce(sum(n),0),coalesce(sum(n*size),0),coalesce(sum(n-1),0),coalesce(sum((n-1)*size),0),'
            'coalesce(sum(nc>1),0),coalesce(sum(CASE WHEN nc>1 THEN n ELSE 0 END),0),0 FROM s1 WHERE n>1').fetchone())
        out.append(('name_size',) + con.execute(
            'SELECT count(*),coalesce(sum(n),0),coalesce(sum(n*size),0),coalesce(sum(n-1),0),coalesce(sum((n-1)*size),0),'
            'coalesce(sum(nc>1),0),coalesce(sum(CASE WHEN nc>1 THEN n ELSE 0 END),0),0 FROM s2 WHERE n>1').fetchone())
        out.append(('name_size_mtime',) + con.execute(
            'SELECT count(*),coalesce(sum(n),0),coalesce(sum(n*size),0),coalesce(sum(n-1),0),coalesce(sum((n-1)*size),0),'
            'coalesce(sum(nc>1),0),coalesce(sum(CASE WHEN nc>1 THEN n ELSE 0 END),0),0 FROM s3 WHERE n>1').fetchone())
        out.append(('path',) + con.execute(
            'SELECT count(*),coalesce(sum(n),0),coalesce(sum(CASE WHEN smin IS NOT NULL THEN n*smin ELSE 0 END),0),coalesce(sum(n-1),0),'
            'coalesce(sum(CASE WHEN smin=smax THEN (n-1)*smin ELSE 0 END),0),count(*),coalesce(sum(n),0),coalesce(sum(smin=smax),0) FROM p WHERE nc>1').fetchone())
    except sqlite3.OperationalError as exc:
        if cancel is not None and cancel.is_set():
            raise QueryCancelled('Inventory calculation cancelled') from exc
        raise
    finally:
        con.close()
        for extra in (path, Path(str(path) + '-journal')):
            extra.unlink(missing_ok=True)
    db = cache.db
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    db.execute('BEGIN IMMEDIATE')
    try:
        db.execute('DELETE FROM dup WHERE sel_key=?', (sel,))
        db.executemany('INSERT INTO dup VALUES(?,?,?,?,?,?,?,?,?,?,?)', ((sel, r[0], *r[1:9], now) for r in out))
        db.execute('COMMIT')
    except BaseException:
        db.execute('ROLLBACK')
        raise
    return True


def duplicate_cells(rows):
    names = dict(LEVELS)
    out = []
    for level, groups, files, nbytes, sfiles, sbytes, cgroups, cfiles, aux in rows:
        label = names[level]
        if level == 'path':
            out.append((level, [label, f'{groups:,}', f'{files:,} files; {human(nbytes)} (known sizes)',
                                f'{sfiles:,} files; {human(sbytes)} where sizes are identical ({aux:,} of {groups:,} groups)', f'{groups:,} (by definition)']))
        else:
            out.append((level, [label, f'{groups:,}', f'{files:,} files; {human(nbytes)}', f'{sfiles:,} files; up to {human(sbytes)}',
                                f'{cgroups:,} groups; {cfiles:,} files']))
    return out
