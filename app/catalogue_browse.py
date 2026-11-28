"""DC4 shared browser query layer: bounded-memory, database-backed file listing.

Design (see DC3_DC5_BROWSER_PLAN.md):
  * Original catalogues are only ever opened read-only (never immutable, never written).
  * A disposable *sidecar index* per snapshot (catalogue inventory + scan) is built from one
    read-only pass over the catalogue and published atomically in the browser cache directory
    (default %LOCALAPPDATA%\\DiskCatalogue\\BrowserCache).  No physical drive is touched.
  * Queries run only against the sidecar; every sort key has an index; pages are LIMIT/OFFSET (or
    keyset 'after') windows, so memory is bounded by the page size, not by the catalogue.

Stable row identity (contract for DC3 tree and DC5 cross-catalogue search):
  RowRef = (inventory_id, scan_id, id)   where id is the catalogue observation rowid.
  A snapshot's observations are immutable history, so a RowRef never changes meaning.
Directory identity: (inventory_id, scan_id, dir_id).  dir_id is the rank of the directory's
case-folded path among the snapshot's directories; d.parent_id gives the tree (root dir_id is 0, path '').

Sort order (deterministic across page boundaries): primary key, then observation rowid, both in the
requested direction.  Name/folder ordering uses the J engine's fold (fold() below) with exact-spelling tie-break.  Sizes are LOGICAL file sizes, not disk allocation.
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path

from active_catalogue import ActiveCatalogue, QueryCancelled

INDEX_VERSION = 1
CACHE_ENV = 'DISKCATALOGUE_BROWSER_CACHE'
STATES = {'new': 0, 'changed': 1, 'unchanged': 2, 'missing': 3, 'unknown': 4}
STATE_NAMES = {v: k for k, v in STATES.items()}
STATE_CODES = {**STATES, 'legacy_unknown': 100}  # legacy_unknown exists in the GUI list but never in active catalogues
SYSTEM_PREFIXES = ('windows/', 'program files/', 'program files (x86)/', 'programdata/',
                   '$recycle.bin/', 'system volume information/')
SORTS = {'name': 'f.name_k', 'folder': 'f.dir_id', 'extension': 'f.ext', 'size': 'f.size',
         'modified': 'f.mtime', 'state': 'f.state'}
PAGE_SIZES = (100, 500, 1000)
# Rough sidecar size per file (bytes); measured value is reported by benchmark_browse.py.
ESTIMATED_BYTES_PER_FILE = 400


class BrowseError(Exception):
    """A user-presentable problem (unavailable/incompatible catalogue, bad filter...)."""


def default_cache_dir() -> Path:
    override = os.environ.get(CACHE_ENV)
    if override:
        return Path(override)
    base = os.environ.get('LOCALAPPDATA')
    base = Path(base) if base else Path.home() / 'AppData' / 'Local'
    return base / 'DiskCatalogue' / 'BrowserCache'


# ----------------------------------------------------------------------------- filters

# Case folding is exactly the one documented for the in-memory engine (r8 GUI-06): ASCII, Latin-1 letters, OE and
# Y-diaeresis; every other script keeps code-point order and exact-case matching.
_FOLD = {c: c + 32 for c in range(65, 91)}
_FOLD.update({c: c + 32 for c in range(0xC0, 0xDF) if c != 0xD7})
_FOLD.update({0x152: 0x153, 0x178: 0xFF})


def fold(text: str) -> str:
    return text.translate(_FOLD)


def has_wildcard(text: str) -> bool:
    return '*' in text or '?' in text


def _escape_like(text: str) -> str:
    return text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def like_pattern(text: str, anchored: bool) -> str:
    """Translate a user pattern to a LIKE pattern (already case-folded)."""
    text = fold(text)
    if has_wildcard(text):
        out = []
        for ch in text:
            out.append('%' if ch == '*' else '_' if ch == '?' else _escape_like(ch))
        return ''.join(out)
    escaped = _escape_like(text)
    return escaped if anchored else '%' + escaped + '%'


def parse_date_ns(value: str, end_of_day: bool) -> int | None:
    value = (value or '').strip()
    if not value:
        return None
    try:
        day = _dt.datetime.strptime(value[:10], '%Y-%m-%d').replace(tzinfo=_dt.timezone.utc)
    except ValueError as exc:
        raise BrowseError(f'Date must be YYYY-MM-DD: {value!r}') from exc
    ns = int(day.timestamp()) * 1_000_000_000
    return ns + 86_399_999_999_999 if end_of_day else ns


def parse_size(value) -> int | None:
    if value is None or str(value).strip() == '':
        return None
    text = str(value).strip()
    if not text.isdigit():
        raise BrowseError(f'Size must be a whole number of bytes: {value!r}')
    return int(text)


@dataclass(frozen=True)
class BrowseQuery:
    name: str = ''
    path: str = ''
    extension: str = ''
    size_min: int | None = None
    size_max: int | None = None
    date_from: str = ''
    date_to: str = ''
    state: str = ''
    hide_system: bool = False
    sort: str = 'name'
    descending: bool = False
    directory: str | None = None   # None: whole snapshot; '' is the root directory
    recursive: bool = True
    inventory: str = ''            # DC6A drill-down from an Inventory row ('kind:value', see inventory_clause); advisory, read-only

    def validate(self):
        if self.sort not in SORTS:
            raise BrowseError(f'Unsupported sort column {self.sort!r}')
        if self.state and self.state not in STATE_CODES:
            raise BrowseError(f'Unsupported state {self.state!r}')
        for v in (self.size_min, self.size_max):
            if v is not None and (v < 0 or v > 2**63 - 1):
                raise BrowseError('Size out of range')
        if self.inventory:
            inventory_clause(self.inventory)
        return self

    def filter_key(self) -> str:
        """Identity of the filter alone (aggregates are independent of sort and page)."""
        return json.dumps([self.name, self.path, self.extension, self.size_min, self.size_max,
                           self.date_from, self.date_to, self.state, self.hide_system, self.directory, self.recursive, self.inventory])

    def where(self):
        self.validate()
        clauses, args, needs_dir = [], [], False
        if self.name:
            clauses.append("f.name_k LIKE ? ESCAPE '\\'")
            args.append(like_pattern(self.name, anchored=has_wildcard(self.name)))
        if self.path:
            needs_dir = True
            clauses.append("(CASE WHEN d.dir_k='' THEN f.name_k ELSE d.dir_k||'/'||f.name_k END) LIKE ? ESCAPE '\\'")
            args.append(like_pattern(self.path.replace('\\', '/'), anchored=has_wildcard(self.path)))
        if self.extension:
            ext = self.extension if self.extension.startswith(('.', '*', '?')) else '.' + self.extension
            if has_wildcard(ext):
                clauses.append("f.ext LIKE ? ESCAPE '\\'")
                args.append(like_pattern(ext, anchored=True))
            else:
                clauses.append("substr(f.name_k,-?)=?")
                args.extend((len(ext), fold(ext)))
        if self.size_min is not None:
            clauses.append('f.size>=?'); args.append(self.size_min)
        if self.size_max is not None:
            clauses.append('f.size<=?'); args.append(self.size_max)
        lo = parse_date_ns(self.date_from, False)
        hi = parse_date_ns(self.date_to, True)
        if lo is not None:
            clauses.append('f.mtime>=?'); args.append(lo)
        if hi is not None:
            clauses.append('f.mtime<=?'); args.append(hi)
        if self.state:
            clauses.append('f.state=?'); args.append(STATE_CODES[self.state])
        if self.hide_system:
            needs_dir = True
            clauses.append('d.sys=0')
        if self.inventory:
            extra, extra_args, extra_dir = inventory_clause(self.inventory)
            clauses.append(extra)
            args.extend(extra_args)
            needs_dir = needs_dir or extra_dir
        return clauses, args, needs_dir


# DC6A: filters that reproduce one Inventory row exactly (the same predicate the statistics were grouped by).
_LEAF_SQL = "substr(d.dir_k, length(rtrim(d.dir_k, replace(d.dir_k,'/','')))+1)"
YEAR_SQL = "CAST(strftime('%Y', f.mtime/1000000000, 'unixepoch') AS INTEGER)"
PRE1980_NS = 315532800 * 1_000_000_000


def scan_end_ns(meta: dict):
    """End of the recorded scan in ns since the epoch (None when the catalogue recorded none)."""
    try:
        when = _dt.datetime.fromisoformat(str(meta['fingerprint_detail']['scan'][1]))
        if when.tzinfo is None:
            when = when.replace(tzinfo=_dt.timezone.utc)
        return int((when - _dt.datetime(1970, 1, 1, tzinfo=_dt.timezone.utc)).total_seconds()) * 1_000_000_000
    except (KeyError, IndexError, TypeError, ValueError):
        return None


INV_SEP = ''     # joins several drill-down conditions (all must hold)


def inventory_clause(spec: str):
    """(SQL clause, args, needs_directory_join) for an Inventory drill-down spec such as 'ext:.jpg' or 'cat:documents'.
    Several conditions may be joined with INV_SEP; they are ANDed."""
    if INV_SEP in (spec or ''):
        clauses, args, need = [], [], False
        for part in spec.split(INV_SEP):
            c, a, n = _inventory_clause(part)
            clauses.append('(' + c + ')')
            args += a
            need = need or n
        return ' AND '.join(clauses), args, need
    return _inventory_clause(spec)


def _unhex(text: str) -> str:
    try:
        return bytes.fromhex(text).decode('utf-8')
    except ValueError as exc:
        raise BrowseError('Bad inventory filter value') from exc


def _inventory_clause(spec: str):
    import catalogue_classify as cc
    import catalogue_dimensions as dm
    kind, _, value = (spec or '').partition(':')
    if kind == 'content':
        if value not in dm.CONTENT_NAMES:
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return 'dc6_content(f.ext,f.name_k)=?', [value], False
    if kind == 'ctxp':
        if value not in dm.CONTEXT_NAMES:
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return 'dc6_ctxp(d.dir_k,f.ext,f.name_k)=?', [value], True
    if kind == 'ctxany':
        if value not in dm.CONTEXT_BIT:
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return '(dc6_ctxmask(d.dir_k,f.ext,f.name_k) & ?)<>0', [dm.CONTEXT_BIT[value]], True
    if kind == 'extclass':
        if value not in dm.EXT_CLASS_NAMES:
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return 'dc6_extclass(f.ext)=?', [value], False
    if kind in ('selstate', 'selref'):
        fn = 'dc6_selstate' if kind == 'selstate' else 'dc6_selref'
        return f'{fn}(d.dir_k,f.name_k,f.ext,f.size,f.mtime,d.dir,f.name)=?', [value], True
    if kind == 'dupsize':
        if not value.isdigit():
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return 'f.size=?', [int(value)], False
    if kind == 'dupns':
        size, _, name = value.partition(':')
        if not size.isdigit():
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return '(f.size=? AND f.name_k=?)', [int(size), _unhex(name)], False
    if kind == 'dupnsm':
        size, _, rest = value.partition(':')
        mtime, _, name = rest.partition(':')
        if not (size.isdigit() and mtime.lstrip('-').isdigit()):
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return '(f.size=? AND f.mtime=? AND f.name_k=?)', [int(size), int(mtime), _unhex(name)], False
    if kind == 'duppath':
        return 'dc6_path(d.dir_k,f.name_k)=?', [_unhex(value)], True
    if kind == 'ext':
        return 'f.ext=?', [value], False
    if kind == 'noext':
        return "f.ext=''", [], False
    if kind == 'nosize':
        return 'f.size IS NULL', [], False
    if kind == 'zero':
        return 'f.size=0', [], False
    if kind == 'nomtime':
        return 'f.mtime IS NULL', [], False
    if kind == 'pre1980':
        return 'f.mtime<?', [PRE1980_NS], False
    if kind == 'future':       # modified after the end of the scan that recorded it (per catalogue; see Browser.__init__)
        return 'f.mtime>dc6_scan_end()', [], False
    if kind == 'size':
        if value == 'unknown':
            return 'f.size IS NULL', [], False
        lo, _, hi = value.partition('-')
        if not (lo.isdigit() and (hi == '' or hi.isdigit())):
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return ('f.size>=?', [int(lo)], False) if hi == '' else ('(f.size>=? AND f.size<?)', [int(lo), int(hi)], False)
    if kind == 'year':
        if value == 'unknown':
            return 'f.mtime IS NULL', [], False
        if not value.lstrip('-').isdigit():
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return f'(f.mtime IS NOT NULL AND {YEAR_SQL}=?)', [int(value)], False
    if kind == 'state':
        if value not in STATE_CODES:
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return 'f.state=?', [STATE_CODES[value]], False
    if kind == 'rule':
        if value not in cc.RULE:
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return 'dc6_rule(d.dir_k,f.ext,f.name_k)=?', [value], True
    if kind == 'cat':
        rules = cc.rules_for_category(value)
        if not rules:
            raise BrowseError(f'Bad inventory filter {spec!r}')
        return 'dc6_rule(d.dir_k,f.ext,f.name_k) IN (' + ','.join('?' * len(rules)) + ')', list(rules), True
    if kind == 'top':
        if value == '':
            return "d.dir_k=''", [], True
        return "(d.dir_k=? OR d.dir_k LIKE ? ESCAPE '\\')", [value, _escape_like(value) + '/%'], True
    if kind == 'dirname':
        return f'{_LEAF_SQL}=?', [value], True
    raise BrowseError(f'Unsupported inventory filter {spec!r}')


# ----------------------------------------------------------------------------- snapshots

@dataclass(frozen=True)
class Snapshot:
    inventory_id: str
    scope_id: str
    scan_id: str
    computer: str
    mount: str
    started_at: str
    status: str
    volume_id: str
    relative_root: str

    def label(self) -> str:
        return f'{self.computer} | {self.mount} | {self.started_at} | {self.status} | scope {self.relative_root} | volume {self.volume_id}'


SNAPSHOT_SQL = ('SELECT s.inventory_id,s.scope_id,s.scan_id,p.name,m.path,s.started_at,s.status,s.volume_id,sc.relative_root '
                'FROM scan s JOIN mount m USING(mount_id) JOIN computer p USING(computer_id) '
                'JOIN scan_scope sc USING(scope_id) '
                "WHERE s.status IN ('completed','partial','cancelled','failed') ORDER BY s.rowid DESC")


def list_snapshots(catalogue_path) -> list[Snapshot]:
    if is_derived_index(catalogue_path):
        raise BrowseError('This is a derived browser index, not a catalogue. Open the catalogue it belongs to; the index is rebuilt automatically.')
    try:
        cat = ActiveCatalogue(catalogue_path)
        with cat.connection() as db:
            return [Snapshot(*row) for row in db.execute(SNAPSHOT_SQL).fetchall()]
    except FileNotFoundError as exc:
        raise BrowseError(f'Catalogue not found: {catalogue_path}') from exc
    except (ValueError, sqlite3.DatabaseError) as exc:
        raise BrowseError(f'Catalogue unavailable or incompatible: {exc}') from exc


def source_fingerprint(cat: ActiveCatalogue, snap: Snapshot) -> dict:
    """Cheap identity+revision of one snapshot (observation history is immutable by trigger)."""
    with cat.connection() as db:
        scan = db.execute('SELECT status,ended_at,counts,scanner_version FROM scan WHERE scan_id=?', (snap.scan_id,)).fetchone()
        if scan is None:
            raise BrowseError('Snapshot no longer exists in the catalogue')
        n, lo, hi = db.execute('SELECT count(*),min(rowid),max(rowid) FROM observation WHERE scan_id=?', (snap.scan_id,)).fetchone()
        schema = db.execute('SELECT DISTINCT schema_version FROM inventory').fetchall()
    return {'index_version': INDEX_VERSION, 'inventory_id': snap.inventory_id, 'scope_id': snap.scope_id,
            'scan_id': snap.scan_id, 'scan': list(scan), 'observations': [n, lo, hi], 'schema': schema}


def _fingerprint_digest(fp: dict) -> str:
    return hashlib.sha256(json.dumps(fp, sort_keys=True).encode()).hexdigest()


INDEX_SUFFIX = '.browser-index.sqlite'


def is_derived_index(path) -> bool:
    return str(path).lower().endswith(INDEX_SUFFIX)


def index_path_for(catalogue_path) -> Path:
    """`<catalogue-name>.browser-index.sqlite` beside the catalogue (the catalogue's own `.sqlite` suffix is replaced)."""
    path = Path(catalogue_path)
    stem = path.name[:-len('.sqlite')] if path.name.lower().endswith('.sqlite') else path.name
    return path.with_name(stem + INDEX_SUFFIX)


def fallback_index_path(catalogue_path, inventory_id: str, cache_dir=None) -> Path:
    base = Path(cache_dir) if cache_dir else default_cache_dir()
    return base / (index_path_for(catalogue_path).name[:-len(INDEX_SUFFIX)] + '-' + inventory_id[:8] + INDEX_SUFFIX)


# ----------------------------------------------------------------------------- index build

def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def recover_cache(cache_dir: Path) -> list[str]:
    """Remove temporary index builds left by dead processes (interrupted construction)."""
    removed = []
    if not cache_dir.is_dir():
        return removed
    for item in cache_dir.glob('*.building-*'):
        try:
            pid = int(item.name.rsplit('-', 1)[1].split('.')[0])
        except (ValueError, IndexError):
            pid = 0
        if not _pid_alive(pid):
            for extra in (item, Path(str(item) + '-journal')):
                try:
                    extra.unlink()
                    removed.append(extra.name)
                except FileNotFoundError:
                    pass
    return removed


def _split(spelling: str) -> tuple[str, str]:
    cut = spelling.rfind('/')
    return (spelling[:cut], spelling[cut + 1:]) if cut >= 0 else ('', spelling)


def _ext(name: str) -> str:
    cut = name.rfind('.')
    return name[cut:] if cut > 0 else ''


def _is_system(scope_root: str, directory: str) -> int:
    key = ((scope_root + '/' if scope_root else '') + directory + '/').lower()
    return int(any(key.startswith(p) for p in SYSTEM_PREFIXES))


@dataclass
class BuildReport:
    path: Path
    rows: int
    directories: int
    seconds: float
    bytes: int
    reused: bool = False
    scan_id: str = ''
    location: str = 'beside the catalogue'


def _snapshot_row(index: Path, scan_id: str, digest: str | None = None, inventory_id: str | None = None):
    """(n, digest, rows, directories) when the index holds a valid table set for the snapshot, else None."""
    try:
        con = sqlite3.connect(index.as_uri() + '?mode=ro', uri=True, timeout=30)
    except sqlite3.DatabaseError:
        return None
    try:
        version = con.execute("SELECT value FROM index_meta WHERE key='index_version'").fetchone()
        if not version or version[0] != str(INDEX_VERSION):
            return None
        owner = con.execute("SELECT value FROM index_meta WHERE key='inventory_id'").fetchone()
        if inventory_id is not None and (not owner or owner[0] != inventory_id):
            return None
        row = con.execute('SELECT n,digest,rows,directories FROM snapshot WHERE scan_id=?', (scan_id,)).fetchone()
        if row and (digest is None or row[1] == digest):
            return row
        return None
    except sqlite3.DatabaseError:
        return None
    finally:
        con.close()


def _snapshot_count(index: Path) -> int:
    try:
        con = sqlite3.connect(index.as_uri() + '?mode=ro', uri=True, timeout=30)
        try:
            return con.execute('SELECT count(*) FROM snapshot').fetchone()[0]
        finally:
            con.close()
    except sqlite3.DatabaseError:
        return 0


def _prepare_index_file(path: Path, inventory_id: str) -> sqlite3.Connection:
    """Open (creating) the index for writing. An index of another catalogue or format is discarded (it is derived data)."""
    for attempt in range(2):
        con = sqlite3.connect(path, timeout=600, isolation_level=None)
        try:
            con.execute('PRAGMA journal_mode=DELETE')
            con.execute('PRAGMA synchronous=NORMAL')
            con.execute('PRAGMA temp_store=FILE')
            con.execute('CREATE TABLE IF NOT EXISTS index_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            con.execute('CREATE TABLE IF NOT EXISTS snapshot(n INTEGER PRIMARY KEY, scan_id TEXT NOT NULL UNIQUE, digest TEXT NOT NULL,'
                        ' rows INTEGER NOT NULL, directories INTEGER NOT NULL, built_utc TEXT NOT NULL, detail TEXT NOT NULL)')
            meta = dict(con.execute('SELECT key,value FROM index_meta'))
            if not meta:
                con.execute("INSERT INTO index_meta VALUES('index_version',?)", (str(INDEX_VERSION),))
                con.execute("INSERT INTO index_meta VALUES('inventory_id',?)", (inventory_id,))
                return con
            if meta.get('index_version') == str(INDEX_VERSION) and meta.get('inventory_id') == inventory_id:
                return con
        except sqlite3.OperationalError:       # locked, read-only, cannot open: the caller decides (fallback location)
            con.close()
            raise
        except sqlite3.DatabaseError:
            pass
        con.close()
        if attempt:
            break
        for extra in (path, Path(str(path) + '-journal')):
            extra.unlink(missing_ok=True)
    raise BrowseError(f'The browser index {path.name} could not be prepared')


def ensure_index(catalogue_path, snap: Snapshot, cache_dir=None, progress=None, cancel: threading.Event | None = None,
                 force=False, index_path=None) -> BuildReport:
    """Make sure `<catalogue>.browser-index.sqlite` holds a valid index of the snapshot, building it if needed.

    The index lives beside the catalogue (portable with it); when that folder is not writable it falls back to the
    browser cache directory. Validity is the catalogue identity and snapshot revision, never a path or drive letter.
    All tables of one snapshot are built in one transaction, so an interrupted or cancelled build leaves nothing behind
    and a completed scan/catalogue is never touched (the catalogue is only ever opened read-only).
    progress(dict) receives {'phase','done','total'}; cancel.set() aborts.
    """
    cat = ActiveCatalogue(catalogue_path)
    fp = source_fingerprint(cat, snap)
    digest = _fingerprint_digest(fp)
    primary = Path(index_path) if index_path else index_path_for(catalogue_path)
    fallback = fallback_index_path(catalogue_path, snap.inventory_id, cache_dir)
    if not force:
        for candidate in (primary, fallback):
            if candidate.exists():
                row = _snapshot_row(candidate, snap.scan_id, digest, snap.inventory_id)
                if row:
                    return BuildReport(candidate, row[2], row[3], 0.0, candidate.stat().st_size, reused=True, scan_id=snap.scan_id,
                                       location='beside the catalogue' if candidate == primary else 'browser cache')
    total = fp['observations'][0]
    need = total * ESTIMATED_BYTES_PER_FILE
    started = time.monotonic()

    def report(phase, done):
        if cancel is not None and cancel.is_set():
            raise QueryCancelled('Index construction cancelled')
        if progress:
            progress({'phase': phase, 'done': done, 'total': total})

    last_error = None
    for target in (primary, fallback):
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(target.parent).free
            if free < need * 1.5:
                raise BrowseError(f'Not enough disk space for the browser index: about {need // 2**20} MiB needed (plus headroom), '
                                  f'{free // 2**20} MiB free in {target.parent}')
            probe = _prepare_index_file(target, snap.inventory_id)
        except (OSError, sqlite3.OperationalError) as exc:   # read-only media, no permission: try the next location
            last_error = exc
            continue
        break
    else:
        raise BrowseError(f'The browser index could not be created beside the catalogue or in the cache: {last_error}')
    out = probe
    failed = False
    try:
        out.execute('BEGIN IMMEDIATE')
        row = out.execute('SELECT n,digest FROM snapshot WHERE scan_id=?', (snap.scan_id,)).fetchone()
        if row and row[1] == digest and not force:         # another process finished it while we waited for the lock
            out.execute('ROLLBACK')
            out.close()
            return BuildReport(target, total, 0, 0.0, target.stat().st_size, reused=True, scan_id=snap.scan_id)
        if row:
            n = row[0]
            for table in (f'f{n}', f'd{n}'):
                out.execute(f'DROP TABLE IF EXISTS {table}')
            out.execute('DELETE FROM snapshot WHERE n=?', (n,))
        else:
            n = (out.execute('SELECT max(n) FROM snapshot').fetchone()[0] or 0) + 1
        F, D = f'f{n}', f'd{n}'
        with cat.connection(cancel=cancel, seconds=24 * 3600) as src:
            scope_root = src.execute('SELECT relative_root FROM scan_scope WHERE scope_id=?', (snap.scope_id,)).fetchone()[0]
            mount = src.execute('SELECT m.path,p.name FROM scan s JOIN mount m USING(mount_id) JOIN computer p USING(computer_id) WHERE s.scan_id=?', (snap.scan_id,)).fetchone()
            report('directories', 0)
            dirs: dict[str, str] = {}
            count = 0
            for (spelling,) in src.execute('SELECT spelling FROM observation WHERE scan_id=?', (snap.scan_id,)):
                directory = _split(spelling)[0]
                while directory not in dirs:
                    dirs[directory] = fold(directory)
                    if not directory:
                        break
                    directory = _split(directory)[0]
                dirs.setdefault('', '')
                count += 1
                if count % 100000 == 0:
                    report('directories', count)
            order = sorted(dirs, key=lambda d: (dirs[d], d))
            ids = {d: i for i, d in enumerate(order)}
            for ddl in (f'''
                CREATE TABLE {D}(dir_id INTEGER PRIMARY KEY, dir TEXT NOT NULL UNIQUE, dir_k TEXT NOT NULL, parent_id INTEGER, sys INTEGER NOT NULL,
                               dn INTEGER NOT NULL DEFAULT 0, db INTEGER NOT NULL DEFAULT 0, du INTEGER NOT NULL DEFAULT 0,
                               sn INTEGER NOT NULL DEFAULT 0, sb INTEGER NOT NULL DEFAULT 0, su INTEGER NOT NULL DEFAULT 0)''',
                f'''CREATE TABLE {F}(id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_k TEXT NOT NULL, dir_id INTEGER NOT NULL,
                               ext TEXT NOT NULL, size INTEGER, mtime INTEGER, state INTEGER NOT NULL)''',):
                out.execute(ddl)
            out.executemany(f'INSERT INTO {D}(dir_id,dir,dir_k,parent_id,sys) VALUES(?,?,?,?,?)',
                            ((ids[d], d, dirs[d], None if d == '' else ids[_split(d)[0]], _is_system(scope_root, d)) for d in order))
            batch, written = [], 0
            cursor = src.execute(
                'SELECT o.rowid,o.spelling,v.size,v.mtime_ns,o.state FROM observation o '
                'LEFT JOIN file_version v ON v.version_id=o.version_id WHERE o.scan_id=? ORDER BY o.rowid', (snap.scan_id,))
            while True:
                rows = cursor.fetchmany(20000)
                if not rows:
                    break
                for rowid, spelling, size, mtime, state in rows:
                    directory, name = _split(spelling)
                    size = size if isinstance(size, int) and size >= 0 else None
                    mtime = mtime if isinstance(mtime, int) else None
                    batch.append((rowid, name, fold(name), ids[directory], _ext(fold(name)), size, mtime, STATES.get(state, 99)))
                out.executemany(f'INSERT INTO {F} VALUES(?,?,?,?,?,?,?,?)', batch)
                written += len(batch)
                batch.clear()
                report('files', written)
            if written != total:
                raise BrowseError(f'Index row count {written} differs from catalogue snapshot count {total}')
        report('indexes', written)
        for name, cols in (('name', 'name_k,name,id'), ('dir', 'dir_id,id'), ('ext', 'ext,id'),
                           ('size', 'size,id'), ('mtime', 'mtime,id'), ('state', 'state,id')):
            out.execute(f'CREATE INDEX {F}_{name} ON {F}({cols})')
            report('indexes', written)
        out.execute(f'CREATE INDEX {D}_parent ON {D}(parent_id,dir_k)')
        # Direct and subtree (descendants-inclusive) totals per directory: a parent always has a smaller dir_id than its
        # children (its key is a strict prefix), so one reverse pass rolls the totals up.
        report('folders', written)
        totals = {r[0]: [r[1], r[2], r[3], r[1], r[2], r[3]] for r in out.execute(
            f'SELECT dir_id,count(*),coalesce(sum(size),0),count(*)-count(size) FROM {F} GROUP BY dir_id')}
        parent_of = dict(out.execute(f'SELECT dir_id,parent_id FROM {D}'))
        for dir_id in sorted(parent_of, reverse=True):
            parent = parent_of[dir_id]
            if parent is not None and dir_id in totals:
                own = totals[dir_id]
                mine = totals.setdefault(parent, [0, 0, 0, 0, 0, 0])
                mine[3] += own[3]; mine[4] += own[4]; mine[5] += own[5]
        out.executemany(f'UPDATE {D} SET dn=?,db=?,du=?,sn=?,sb=?,su=? WHERE dir_id=?', ((*v, k) for k, v in totals.items()))
        out.execute(f'PRAGMA analysis_limit=2000')
        out.execute(f'ANALYZE {F}')
        detail = {'fingerprint_detail': fp, 'inventory_id': snap.inventory_id, 'scan_id': snap.scan_id, 'scope_id': snap.scope_id,
                  'scope_root': scope_root, 'mount': mount[0], 'computer': mount[1], 'catalogue_file_name': Path(catalogue_path).name}
        out.execute('INSERT INTO snapshot VALUES(?,?,?,?,?,?,?)',
                    (n, snap.scan_id, digest, written, len(order), _dt.datetime.now(_dt.timezone.utc).isoformat(), json.dumps(detail, sort_keys=True)))
        out.execute('COMMIT')                       # the whole snapshot becomes visible atomically
    except BaseException:
        try:
            out.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        failed = True
        raise
    finally:
        out.close()
        if failed:   # a cancelled/failed build must not leave an empty index file behind
            try:
                if _snapshot_count(target) == 0:
                    for extra in (target, Path(str(target) + '-journal')):
                        extra.unlink(missing_ok=True)
            except OSError:
                pass
    return BuildReport(target, written, len(order), time.monotonic() - started, target.stat().st_size, scan_id=snap.scan_id,
                       location='beside the catalogue' if target == primary else 'browser cache')


def purge_legacy_cache(cache_dir=None) -> list[str]:
    """Remove the superseded per-snapshot `*.dcx` sidecars of the first DC4 design (derived data, never catalogues)."""
    cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
    removed = []
    for item in cache_dir.glob('*.dcx'):
        try:
            item.unlink()
            removed.append(item.name)
        except OSError:
            pass
    return removed


def prune_cache(cache_dir=None, keep: set[str] | None = None) -> list[str]:
    """Delete fallback indexes (and legacy *.dcx sidecars) in the browser cache not in `keep`. Never touches catalogues."""
    cache_dir = Path(cache_dir) if cache_dir else default_cache_dir()
    removed = []
    for pattern in ('*.dcx', '*' + INDEX_SUFFIX):
        for item in cache_dir.glob(pattern):
            if keep is not None and item.name not in keep:
                item.unlink()
                removed.append(item.name)
    return removed


# ----------------------------------------------------------------------------- queries

def format_mtime(ns):
    if ns is None:
        return 'Unknown'
    try:
        return (_dt.datetime(1970, 1, 1) + _dt.timedelta(microseconds=ns // 1000)).strftime('%Y-%m-%d %H:%M:%S')
    except (OverflowError, ValueError, OSError):
        return 'Out of range'


@dataclass
class Page:
    rows: list
    total: int
    unknown_sizes: int
    total_bytes: int
    page: int
    page_size: int
    seconds: float
    aggregate_seconds: float = 0.0


class Browser:
    """Read-only handle on one snapshot's sidecar index."""

    def __init__(self, sidecar: Path, cache_kb=65536, scan_id: str | None = None):
        self.sidecar = Path(sidecar)
        try:
            self.db = sqlite3.connect(self.sidecar.as_uri() + '?mode=ro', uri=True, check_same_thread=False)
            self.db.execute('PRAGMA query_only=ON')
            self.db.execute(f'PRAGMA cache_size=-{cache_kb}')
            self.db.execute('PRAGMA case_sensitive_like=ON')
            if scan_id is None:
                rows = self.db.execute('SELECT scan_id FROM snapshot').fetchall()
                if len(rows) != 1:
                    raise BrowseError('Name the snapshot: this index holds ' + str(len(rows)))
                scan_id = rows[0][0]
            row = self.db.execute('SELECT n,digest,rows,directories,built_utc,detail FROM snapshot WHERE scan_id=?', (scan_id,)).fetchone()
            if row is None:
                raise BrowseError('The browser index does not contain this snapshot')
            self.n = row[0]
            self.F, self.D = f'f{self.n}', f'd{self.n}'
            self.meta = {**json.loads(row[5]), 'fingerprint': row[1], 'rows': str(row[2]), 'directories': str(row[3]), 'built_utc': row[4]}
        except sqlite3.DatabaseError as exc:
            raise BrowseError(f'Browser index unavailable: {exc}') from exc
        self._agg_key = None
        self._agg = None
        self.lock = threading.Lock()
        import catalogue_classify
        self.db.create_function('dc6_rule', 3, catalogue_classify.sql_function(self.meta.get('scope_root', '')), deterministic=True)
        _end = scan_end_ns(self.meta)
        self.db.create_function('dc6_scan_end', 0, lambda: _end, deterministic=True)
        self._register_dc6b(catalogue_classify)

    def _register_dc6b(self, catalogue_classify):
        """DC6B drill-down functions: content type, storage context, extension class, full path.  The selection functions answer ''
        until a consolidation project supplies its evaluator (set_selection)."""
        import catalogue_dimensions as dm
        prefix = (self.meta.get('scope_root') or '').strip('/').lower()
        prefix = prefix + '/' if prefix else ''
        sp = catalogue_classify.special_of
        self.db.create_function('dc6_content', 2, lambda ext, name_k: dm.content_of(ext, sp(name_k)), deterministic=True)
        self.db.create_function('dc6_extclass', 1, dm.ext_class, deterministic=True)

        def mask(dir_k, ext, name_k):
            return dm.context_mask((prefix + dir_k).strip('/'), ext, sp(name_k))
        self.db.create_function('dc6_ctxmask', 3, mask, deterministic=True)
        self.db.create_function('dc6_ctxp', 3, lambda d, e, n: dm.primary_context(mask(d, e, n)), deterministic=True)
        self.db.create_function('dc6_path', 2, lambda dir_k, name_k: (prefix + (dir_k + '/' if dir_k else '') + name_k), deterministic=True)
        self.set_selection(None, None)

    def set_selection(self, state_fn, ref_fn):
        """Install (or clear) the consolidation-project evaluators behind the selstate: / selref: drill-down conditions."""
        for arity in (5, 7):          # 7 = also the exact directory and name (DC6C: exact-spelling decisions)
            self.db.create_function('dc6_selstate', arity, state_fn or (lambda *a: ''))
            self.db.create_function('dc6_selref', arity, ref_fn or (lambda *a: ''))

    def close(self):
        self.db.close()

    @property
    def row_count(self):
        return int(self.meta['rows'])

    def original_path(self, directory: str, name: str) -> str:
        """Display-only reconstruction of the original location; never opened or accessed."""
        root = self.meta.get('mount', '')
        rel = (self.meta.get('scope_root') or '')
        full = '/'.join(p for p in (rel, directory, name) if p)
        return root.rstrip('\\/') + '\\' + full.replace('/', '\\') if root else full

    def _where(self, q: BrowseQuery):
        clauses, args, needs_dir = q.where()
        if q.directory is None:
            return clauses, args, needs_dir
        row = self.db.execute(f'SELECT dir_id,dir_k FROM {self.D} WHERE dir=?', (q.directory,)).fetchone()
        if row is None:
            return clauses + ['0'], args, needs_dir
        dir_id, dir_k = row
        if not q.recursive:
            return clauses + ['f.dir_id=?'], args + [dir_id], needs_dir
        if q.directory == '':
            return clauses, args, needs_dir
        lo, hi = self.db.execute(f'SELECT min(dir_id),max(dir_id) FROM {self.D} WHERE dir_k>=? AND dir_k<?',
                                 (dir_k + '/', dir_k + '0')).fetchone()
        if lo is None:
            return clauses + ['f.dir_id=?'], args + [dir_id], needs_dir
        prefix = q.directory + '/'
        # Exact-case descendants (ids by folded key are contiguous, so the range keeps this index-friendly).
        return (clauses + ['(f.dir_id=? OR (f.dir_id BETWEEN ? AND ? AND substr(d.dir,1,?)=?))'],
                args + [dir_id, lo, hi, len(prefix), prefix], True)

    def folder_totals(self, directory: str):
        """(direct, descendants_only, combined) as (files, known bytes, unknown sizes) for one directory."""
        row = self.db.execute(f'SELECT dn,db,du,sn,sb,su FROM {self.D} WHERE dir=?', (directory,)).fetchone()
        if row is None:
            return None
        dn, db, du, sn, sb, su = row
        return (dn, db, du), (sn - dn, sb - db, su - du), (sn, sb, su)

    def children(self, directory: str):
        """Immediate child directories with descendants-inclusive totals: [(path, files, bytes, unknown)]."""
        row = self.db.execute(f'SELECT dir_id FROM {self.D} WHERE dir=?', (directory,)).fetchone()
        if row is None:
            return []
        return self.db.execute(f'SELECT dir,sn,sb,su FROM {self.D} WHERE parent_id=? AND sn>0 ORDER BY dir_k,dir', (row[0],)).fetchall()

    def tree_nodes(self, directory: str):
        """Lazy-tree rows for the children of `directory`: [(path, name, files_below, bytes_below, has_children, direct_files)].
        Only directories that contain files (directly or below) appear, in the same case-folded order as everywhere else."""
        row = self.db.execute(f'SELECT dir_id FROM {self.D} WHERE dir=?', (directory,)).fetchone()
        if row is None:
            return []
        rows = self.db.execute(
            f'SELECT c.dir,c.sn,c.sb,EXISTS(SELECT 1 FROM {self.D} g WHERE g.parent_id=c.dir_id AND g.sn>0),c.dn '
            f'FROM {self.D} c WHERE c.parent_id=? AND c.sn>0 ORDER BY c.dir_k,c.dir', (row[0],)).fetchall()
        return [(path, path.rpartition('/')[2], sn, sb, int(hc), dn) for path, sn, sb, hc, dn in rows]

    _RANK_KEYS = {'name': ('f.name_k', 'f.name', 'f.id'), 'folder': ('f.id',), 'extension': ('f.ext', 'f.id'),
                  'size': ('coalesce(f.size,-1)', 'f.id'), 'modified': ('coalesce(f.mtime,-9223372036854775808)', 'f.id'),
                  'state': ('f.state', 'f.id')}

    def locate(self, row_id: int, sort='name', descending=False, query: BrowseQuery | None = None):
        """Where a file lives in the tree: its directory, the ancestor chain (root first), the lazy-tree rows needed to
        show that chain expanded, and the file's 0-based position in its directory's listing for the given sort.
        When `query` is supplied, the position is within that filtered directory listing."""
        if sort not in self._RANK_KEYS:
            raise BrowseError(f'Unsupported sort column {sort!r}')
        row = self.db.execute(f'SELECT d.dir,f.dir_id FROM {self.F} f JOIN {self.D} d USING(dir_id) WHERE f.id=?', (row_id,)).fetchone()
        if row is None:
            raise BrowseError('That file is no longer in the index')
        directory, dir_id = row
        parts = directory.split('/') if directory else []
        chain = [''] + ['/'.join(parts[:i + 1]) for i in range(len(parts))]
        keys = self._RANK_KEYS[sort]
        cols = ','.join(keys)
        target = self.db.execute(f'SELECT {cols} FROM {self.F} f WHERE f.id=?', (row_id,)).fetchone()
        op = '>' if descending else '<'
        marks = ','.join('?' * len(keys))
        if query is None:
            position = self.db.execute(f'SELECT count(*) FROM {self.F} f WHERE f.dir_id=? AND ({cols}) {op} ({marks})',
                                       (dir_id, *target)).fetchone()[0]
        else:
            query = replace(query, directory=directory, recursive=False, sort=sort, descending=descending)
            clauses, args, needs_dir = self._where(query)
            join = f' JOIN {self.D} d ON d.dir_id=f.dir_id' if needs_dir else ''
            where = ' AND '.join(clauses)
            matches = self.db.execute(f'SELECT 1 FROM {self.F} f{join} WHERE f.id=? AND {where}', (row_id, *args)).fetchone()
            if matches is None:
                position = -1
            else:
                position = self.db.execute(
                    f'SELECT count(*) FROM {self.F} f{join} WHERE {where} AND ({cols}) {op} ({marks})',
                    (*args, *target)).fetchone()[0]
        nodes = {parent: self.tree_nodes(parent) for parent in chain[:-1]}
        return {'directory': directory, 'chain': chain, 'position': position, 'nodes': nodes,
                'direct_files': self.db.execute(f'SELECT dn FROM {self.D} WHERE dir_id=?', (dir_id,)).fetchone()[0]}

    def aggregates(self, q: BrowseQuery, cancel: threading.Event | None = None):
        """Exact count, known-size byte total and unknown-size count for the filter."""
        key = q.filter_key()
        if key == self._agg_key:
            return self._agg
        clauses, args, needs_dir = self._where(q)
        join = f' JOIN {self.D} d ON d.dir_id=f.dir_id' if needs_dir else ''
        sql = f'SELECT count(*),count(f.size),coalesce(sum(f.size),0) FROM {self.F} f' + join + (' WHERE ' + ' AND '.join(clauses) if clauses else '')
        t = time.monotonic()
        total, known, total_bytes = self._run(sql, args, cancel).fetchone()
        self._agg = (total, total - known, total_bytes, time.monotonic() - t)
        self._agg_key = key
        return self._agg

    def _run(self, sql, args, cancel=None, seconds=120):
        deadline = time.monotonic() + seconds
        self.db.set_progress_handler(lambda: time.monotonic() > deadline or bool(cancel and cancel.is_set()), 1000)
        try:
            return self.db.execute(sql, args)
        except sqlite3.OperationalError as exc:
            if 'syntax' in str(exc) or 'no such' in str(exc):
                raise
            raise QueryCancelled('Query cancelled or timed out') from exc

    def _order(self, q: BrowseQuery):
        direction = 'DESC' if q.descending else 'ASC'
        if q.sort == 'name':  # ties by exact spelling, then row id (same direction, so the index serves both ways)
            return f'ORDER BY f.name_k {direction}, f.name {direction}, f.id {direction}'
        return f'ORDER BY {SORTS[q.sort]} {direction}, f.id {direction}'

    _MERGE_KEYS = {'name': ('f.name_k', 'f.name'), 'folder': ('d.dir_k', 'd.dir'), 'extension': ('f.ext',),
                   'size': ('coalesce(f.size,-1)',), 'modified': ('coalesce(f.mtime,-9223372036854775808)',), 'state': ('f.state',)}

    def iter_sorted(self, q: BrowseQuery, cancel=None, batch=2000):
        """Stream every matching row in the requested order as (sort_key, row), fetching `batch` rows at a time (bounded
        memory). The key is comparable across catalogues, which is what the global merge needs."""
        clauses, args, _ = self._where(q)
        keys = self._MERGE_KEYS[q.sort]
        direction = 'DESC' if q.descending else 'ASC'
        order_cols = ('f.dir_id',) if q.sort == 'folder' else keys
        order = ','.join(f'{c} {direction}' for c in order_cols) + f', f.id {direction}'
        sql = (f'SELECT f.id,f.name,d.dir,f.ext,f.size,f.mtime,f.state,{",".join(keys)} FROM {self.F} f JOIN {self.D} d ON d.dir_id=f.dir_id'
               + (' WHERE ' + ' AND '.join(clauses) if clauses else '') + ' ORDER BY ' + order)
        width = 7
        if True:   # no lock held for the generator's lifetime: a merge keeps one cursor per catalogue open
            cur = self._run(sql, args, cancel, seconds=24 * 3600)
            try:
                while True:
                    rows = cur.fetchmany(batch)
                    if not rows:
                        return
                    for r in rows:
                        yield (tuple(r[width:]), dict(id=r[0], name=r[1], directory=r[2], extension=r[3], size=r[4], mtime_ns=r[5],
                                                      modified=format_mtime(r[5]), state=STATE_NAMES.get(r[6], 'other')))
            except sqlite3.OperationalError as exc:
                raise QueryCancelled('Query cancelled or timed out') from exc

    def page(self, q: BrowseQuery, page=0, page_size=100, cancel=None, with_aggregates=True) -> Page:
        if page_size not in PAGE_SIZES and not (1 <= page_size <= 10000):
            raise BrowseError('Unsupported page size')
        if page < 0:
            raise BrowseError('Invalid page')
        with self.lock:
            started = time.monotonic()
            agg = self.aggregates(q, cancel) if with_aggregates else (0, 0, 0, 0.0)
            clauses, args, needs_dir = self._where(q)
            # Two steps keep deep pages fast: the window of ids is found on the sort index (usually covering), and
            # only those <=page_size rows are joined to the directory table and re-ordered for display.
            inner = (f'SELECT f.id FROM {self.F} f' + (f' JOIN {self.D} d ON d.dir_id=f.dir_id' if needs_dir else '')
                     + (' WHERE ' + ' AND '.join(clauses) if clauses else '') + ' ' + self._order(q) + ' LIMIT ? OFFSET ?')
            sql = ('SELECT f.id,f.name,d.dir,f.ext,f.size,f.mtime,f.state FROM (' + inner + f') w JOIN {self.F} f ON f.id=w.id '
                   f'JOIN {self.D} d ON d.dir_id=f.dir_id ' + self._order(q))
            try:
                rows = [dict(id=r[0], name=r[1], directory=r[2], extension=r[3], size=r[4], mtime_ns=r[5],
                             modified=format_mtime(r[5]), state=STATE_NAMES.get(r[6], 'other'))
                        for r in self._run(sql, (*args, page_size, page * page_size), cancel)]
            except sqlite3.OperationalError as exc:
                raise QueryCancelled('Query cancelled or timed out') from exc
            return Page(rows, agg[0], agg[1], agg[2], page, page_size, time.monotonic() - started, agg[3])

    def detail(self, row_id: int) -> dict | None:
        r = self.db.execute(f'SELECT f.id,f.name,d.dir,f.ext,f.size,f.mtime,f.state,f.dir_id FROM {self.F} f JOIN {self.D} d USING(dir_id) WHERE f.id=?', (row_id,)).fetchone()
        if r is None:
            return None
        return dict(id=r[0], name=r[1], directory=r[2], extension=r[3], size=r[4], mtime_ns=r[5], modified=format_mtime(r[5]),
                    state=STATE_NAMES.get(r[6], 'other'), dir_id=r[7],
                    original_path=self.original_path(r[2], r[1]),
                    row_ref=[self.meta['inventory_id'], self.meta['scan_id'], r[0]])

    def export_csv(self, q: BrowseQuery, destination, progress=None, cancel=None) -> dict:
        """Stream every matching row to a CSV (UTF-8 with BOM), atomically; returns counts."""
        destination = Path(destination)
        temp = destination.with_name(destination.name + f'.partial-{os.getpid()}')
        clauses, args, _ = self._where(q)
        sql = (f'SELECT f.id,f.name,d.dir,f.ext,f.size,f.mtime,f.state FROM {self.F} f JOIN {self.D} d ON d.dir_id=f.dir_id'
               + (' WHERE ' + ' AND '.join(clauses) if clauses else '') + ' ' + self._order(q))
        rows = written = 0
        total_bytes = 0
        try:
            with open(temp, 'w', newline='', encoding='utf-8-sig') as handle:
                out = csv.writer(handle)
                out.writerow(['Computer', 'Original path', 'Directory', 'Filename', 'Extension', 'Logical size (bytes)',
                              'Modified (UTC)', 'State', 'Row reference'])
                with self.lock:
                    cur = self._run(sql, args, cancel, seconds=24 * 3600)
                    for rid, name, directory, ext, size, mtime, state in cur:
                        out.writerow([_safe(self.meta.get('computer', '')), _safe(self.original_path(directory, name)), _safe(directory), _safe(name),
                                      _safe(ext), '' if size is None else size, format_mtime(mtime),
                                      STATE_NAMES.get(state, 'other'),
                                      f"{self.meta['inventory_id']}:{self.meta['scan_id']}:{rid}"])
                        rows += 1
                        total_bytes += size or 0
                        if rows % 50000 == 0:
                            if cancel is not None and cancel.is_set():
                                raise QueryCancelled('Export cancelled')
                            if progress:
                                progress({'phase': 'export', 'done': rows})
            os.replace(temp, destination)
        except sqlite3.OperationalError as exc:  # progress-handler interrupt while streaming
            temp.unlink(missing_ok=True)
            raise QueryCancelled('Export cancelled or timed out') from exc
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        return {'rows': rows, 'logical_bytes': total_bytes, 'path': str(destination)}


def _safe(text: str) -> str:
    """Neutralise spreadsheet formula injection from untrusted file names."""
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


# ----------------------------------------------------------------------------- DC5: cross-catalogue search
class Member:
    """One catalogue taking part in a cross-drive search: its own portable index, opened read-only."""

    def __init__(self, database, browser=None, error=''):
        self.database = str(database)
        self.browser = browser
        self.error = error
        name = Path(database).name
        self.label = name[:-len('.sqlite')] if name.lower().endswith('.sqlite') else name

    @property
    def computer(self):
        return self.browser.meta.get('computer', '') if self.browser else ''

    @property
    def mount(self):
        return self.browser.meta.get('mount', '') if self.browser else ''

    @property
    def ok(self):
        return self.browser is not None


def open_member(database, cache_dir=None, progress=None, cancel=None) -> Member:
    """Open (building the portable index if missing) the latest snapshot of one catalogue. An unavailable or
    incompatible catalogue becomes a Member with an explicit error instead of an exception."""
    try:
        snaps = list_snapshots(database)
        if not snaps:
            return Member(database, error='The catalogue has no finished snapshot')
        report = ensure_index(database, snaps[0], cache_dir, progress=progress, cancel=cancel)
        return Member(database, Browser(report.path, scan_id=snaps[0].scan_id))
    except QueryCancelled:
        raise
    except BrowseError as exc:
        return Member(database, error=str(exc))
    except (sqlite3.DatabaseError, OSError) as exc:
        return Member(database, error=f'{type(exc).__name__}: {exc}')


class MultiSearch:
    """Search several catalogue indexes and combine the results. There is no master index: every member stays an
    independent, portable catalogue + index. Totals are exact; sorting is global; paging streams a k-way merge so
    memory is bounded by the page size, never by the number of matches."""

    def __init__(self, members):
        self.members = list(members)

    def usable(self, selected=None):
        return [m for m in self.members if m.ok and (selected is None or m.database in selected)]

    def counts(self, q: BrowseQuery, selected=None, cancel=None):
        """[(member, total, bytes, unknown)] for the usable selected members."""
        out = []
        for m in self.usable(selected):
            total, unknown, nbytes, _ = m.browser.aggregates(q, cancel)
            out.append((m, total, nbytes, unknown))
        return out

    def iter_merged(self, q: BrowseQuery, selected=None, cancel=None):
        """Globally ordered stream of (member, row). Ties break by catalogue order, then row id (same direction)."""
        import heapq
        members = self.usable(selected)

        def tagged(ordinal, m):
            for key, row in m.browser.iter_sorted(q, cancel):
                yield (key, ordinal, row['id']), m, row
        merged = heapq.merge(*(tagged(i, m) for i, m in enumerate(members)), key=lambda t: t[0], reverse=q.descending)
        for _, m, row in merged:
            yield m, row

    def page(self, q: BrowseQuery, selected=None, page=0, page_size=100, cancel=None):
        import itertools
        if page < 0 or page_size < 1:
            raise BrowseError('Invalid page')
        return list(itertools.islice(self.iter_merged(q, selected, cancel), page * page_size, (page + 1) * page_size))

    @staticmethod
    def original_path(m, row) -> str:
        return m.browser.original_path(row['directory'], row['name'])

    def export_csv(self, q: BrowseQuery, destination, selected=None, progress=None, cancel=None) -> dict:
        destination = Path(destination)
        temp = destination.with_name(destination.name + f'.partial-{os.getpid()}')
        rows = total_bytes = 0
        try:
            with open(temp, 'w', newline='', encoding='utf-8-sig') as handle:
                out = csv.writer(handle)
                out.writerow(['Catalogue', 'Computer', 'Recorded drive', 'Original path', 'Directory', 'Filename', 'Extension',
                              'Logical size (bytes)', 'Modified (UTC)', 'State', 'Row reference'])
                for m, row in self.iter_merged(q, selected, cancel):
                    out.writerow([_safe(m.label), _safe(m.computer), _safe(m.mount), _safe(self.original_path(m, row)),
                                  _safe(row['directory']), _safe(row['name']), _safe(row['extension']),
                                  '' if row['size'] is None else row['size'], row['modified'], row['state'],
                                  f"{m.browser.meta['inventory_id']}:{m.browser.meta['scan_id']}:{row['id']}"])
                    rows += 1
                    total_bytes += row['size'] or 0
                    if rows % 50000 == 0:
                        if cancel is not None and cancel.is_set():
                            raise QueryCancelled('Export cancelled')
                        if progress:
                            progress({'phase': 'export', 'done': rows})
            os.replace(temp, destination)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        return {'rows': rows, 'logical_bytes': total_bytes, 'path': str(destination)}
