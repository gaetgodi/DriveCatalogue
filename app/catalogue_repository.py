"""DC6C permanent historical consolidation repository: storage architecture, metadata and the minimal controlled ingestion.

A repository is ONE ORDINARY FOLDER that can be copied, moved or opened from another drive:

    <root>/REPOSITORY.json     human-readable identity (repository id, name, schema version)
    <root>/README.txt          how to use the folder without the application
    <root>/repository.sqlite   the metadata database (SQLite, journal mode DELETE: one self-contained file when closed)
    <root>/content/NNNNNN/     preserved files as ORDINARY FILES with meaningful names (NNNNNN = a storage bucket of 1000 content
                               ids; a neutral placement, never a subject classification)
    <root>/.staging/           temporary copies while an ingestion is in flight (safe to delete when no operation is open)

Three things are kept strictly apart (DC6C data model):
    content      what was preserved (SHA-256, exact size, relative physical path)       - shared by everything that is identical
    occurrence   where a file historically lived (catalogue/snapshot, volume, path)     - never discarded because of duplication
    membership   which consolidation project selected which occurrence and why         - many projects may share one occurrence

Nothing here stores an absolute path of the repository: every path in the database is relative to the repository root and is
validated against that root each time it is used.  Nothing here touches a catalogue database or a historical source file: ingestion
opens the source read-only and copies bytes; deduplication is established ONLY by the SHA-256 of the bytes actually read.

TRANSACTIONAL BOUNDARY (filesystem <-> SQLite) of one ingestion.  A file and a database cannot commit atomically together, so the
order is chosen such that no state can ever claim more than the disk holds, and an interrupted operation leaves only things that are
recognisable and recoverable:

    1. journal   INSERT operation(state='started') + reserve the content id            (committed)
    2. stage     copy the source bytes to .staging/opN.part while hashing; fsync
    3. intent    UPDATE operation(state='staged', sha256, size, planned relative path)   (committed)
    4. place     rename .staging/opN.part -> content/NNNNNN/<name>  (never overwrites: rename fails if the name exists)
    5. commit    ONE transaction: INSERT content(status='preserved'), link occurrences, operation -> 'committed'

Content is 'preserved' only by step 5, i.e. only after the physical file is in place AND the metadata is committed.  A crash after
step 3 or 4 leaves a journal row in a non-final state; `recover_interrupted` rolls such an operation forward only when the placed
file hashes to exactly the journalled SHA-256, otherwise it removes only its own staging file or flags the operation for review; it
never deletes anything under content/.  DC6E builds the full reconciliation on exactly these journal states.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import unicodedata
import uuid
from pathlib import Path

REPOSITORY_SCHEMA = 1
APPLICATION_ID = 0x44433643            # 'DC6C'
MARKER_NAME = 'REPOSITORY.json'
README_NAME = 'README.txt'
DB_NAME = 'repository.sqlite'
CONTENT_DIR = 'content'
STAGING_DIR = '.staging'
BUCKET = 1000                           # content ids per storage bucket
MAX_PHYSICAL_NAME = 100                 # UTF-16 code units; keeps content/NNNNNN/<name> far below the classic 260 limit
CHUNK = 1 << 20
EMPTY_SHA256 = hashlib.sha256(b'').hexdigest()
MARKER_FORMAT = 'DriveCatalogue historical consolidation repository'

RESERVED = {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10)),
            'COM\u00b9', 'COM\u00b2', 'COM\u00b3', 'LPT\u00b9', 'LPT\u00b2', 'LPT\u00b3'}
INVALID_CHARS = set('<>:"/\\|?*')

README_TEXT = """DriveCatalogue historical consolidation repository
===================================================

This folder is self-contained. You can copy or move the whole folder to another drive and open it there.

  content\\      the preserved files, as ordinary files with their original names. The numbered sub-folders are only storage
                buckets (1000 files each); they do not mean anything else. Open them with Windows Explorer as usual.
  repository.sqlite   the metadata (where each file came from, which projects selected it, checksums). Plain SQLite: any SQLite tool
                can read it. Do not edit it by hand while the application is using it.
  REPOSITORY.json     the identity and schema version of this repository.
  .staging\\     temporary files of an interrupted copy. Safe to ignore.

Each distinct file content is stored once, however many original locations it came from. The original names, folders, dates and
source drives are kept in the metadata (tables occurrence and content), never lost because a file was a duplicate.
"""

SCHEMA = f"""
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE seq(name TEXT PRIMARY KEY, value INTEGER NOT NULL);

-- source: one catalogue snapshot a historical occurrence was recorded in (identity only; the catalogue's location is NOT a dependency)
CREATE TABLE source(
  source_id INTEGER PRIMARY KEY,
  inventory_id TEXT NOT NULL, scan_id TEXT NOT NULL, snapshot_digest TEXT NOT NULL DEFAULT '',
  catalogue_label TEXT NOT NULL DEFAULT '', catalogue_file TEXT NOT NULL DEFAULT '',   -- file NAME only, informational
  computer TEXT NOT NULL DEFAULT '', mount TEXT NOT NULL DEFAULT '', scope_root TEXT NOT NULL DEFAULT '',
  volume_id TEXT NOT NULL DEFAULT '', volume_identity TEXT NOT NULL DEFAULT '[]',   -- JSON [[kind,value],...] recorded by the scanner
  catalogue_files INTEGER NOT NULL DEFAULT 0, added_utc TEXT NOT NULL,
  UNIQUE(inventory_id, scan_id));

-- content: preserved bytes.  A row exists ONLY once the physical file is in place and this row is committed.
CREATE TABLE content(
  content_id INTEGER PRIMARY KEY,
  sha256 TEXT NOT NULL UNIQUE CHECK(length(sha256)=64),
  size INTEGER NOT NULL CHECK(size>=0),
  rel_path TEXT NOT NULL UNIQUE,                       -- repository-relative, '/' separated, validated on every use
  rel_path_ci TEXT NOT NULL UNIQUE,                    -- case-insensitive key: two paths differing only in case cannot coexist
  original_name TEXT NOT NULL,                          -- the name of the first preserved instance, exactly as recorded
  name_adjusted TEXT NOT NULL DEFAULT '',               -- why the physical name differs from original_name ('' = identical)
  status TEXT NOT NULL CHECK(status IN ('preserved','missing','mismatch','needs_review')),
  acquired_utc TEXT NOT NULL, verified_utc TEXT NOT NULL, verification TEXT NOT NULL,   -- e.g. 'sha256-copy'
  first_occurrence_id INTEGER);

-- occurrence: a historical file occurrence.  Never deleted because its content is duplicated.
CREATE TABLE occurrence(
  occurrence_id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source,
  catalogue_key INTEGER NOT NULL,                       -- observation row of that snapshot (stable within the snapshot)
  original_path TEXT NOT NULL,                          -- full original path (display; never opened)
  volume_path TEXT NOT NULL,                            -- path relative to the source volume, '/' separated, original spelling
  dir_path TEXT NOT NULL, file_name TEXT NOT NULL,       -- volume_path split; source_id+dir_path is the tree-reconstruction key
  catalogue_size INTEGER, mtime_ns INTEGER, birth_ns INTEGER, attributes INTEGER,   -- NULL = not recorded by the catalogue
  content_id INTEGER REFERENCES content,                -- set ONLY from the SHA-256 of bytes that were read
  acquisition TEXT NOT NULL DEFAULT 'pending' CHECK(acquisition IN ('pending','preserved','failed')),
  acquisition_note TEXT NOT NULL DEFAULT '', verified_utc TEXT NOT NULL DEFAULT '',
  UNIQUE(source_id, catalogue_key));
CREATE INDEX occurrence_dir ON occurrence(source_id, dir_path);
CREATE INDEX occurrence_content ON occurrence(content_id);
CREATE INDEX occurrence_candidate ON occurrence(catalogue_size, mtime_ns) WHERE content_id IS NULL;

-- project: a DC6B consolidation project associated with this repository (identity + provenance; the project file stays where it is)
CREATE TABLE project(
  project_id INTEGER PRIMARY KEY,
  external_id TEXT NOT NULL UNIQUE, name TEXT NOT NULL, profile TEXT NOT NULL DEFAULT '',
  rules_hash TEXT NOT NULL DEFAULT '', acceptance TEXT NOT NULL DEFAULT '',
  associated_utc TEXT NOT NULL, refreshed_utc TEXT NOT NULL, selection_run INTEGER NOT NULL DEFAULT 0);
CREATE TABLE project_rule(project_id INTEGER NOT NULL REFERENCES project, ref TEXT NOT NULL, label TEXT NOT NULL, origin TEXT NOT NULL,
  state TEXT NOT NULL, PRIMARY KEY(project_id, ref));

-- membership: the project's selection decision about one occurrence, and why.  decision 'withdrawn' = selected earlier, no longer.
-- Acquisition status and the content relationship are facts about the occurrence (shared by every project): see view membership_view.
CREATE TABLE membership(
  project_id INTEGER NOT NULL REFERENCES project, occurrence_id INTEGER NOT NULL REFERENCES occurrence,
  decision TEXT NOT NULL CHECK(decision IN ('include','exclude','review','withdrawn')),
  rule_ref TEXT NOT NULL, run INTEGER NOT NULL, decided_utc TEXT NOT NULL,
  PRIMARY KEY(project_id, occurrence_id)) WITHOUT ROWID;
CREATE INDEX membership_decision ON membership(project_id, decision);
CREATE VIEW membership_view AS
  SELECT m.project_id, m.occurrence_id, m.decision, m.rule_ref, o.content_id, o.acquisition,
         CASE WHEN o.content_id IS NOT NULL THEN 'preserved' WHEN o.acquisition='failed' THEN 'failed' ELSE 'needs acquisition' END AS acquisition_status
  FROM membership m JOIN occurrence o ON o.occurrence_id=m.occurrence_id;

-- operation: the journal of ingestions (the foundation of DC6E reconciliation)
CREATE TABLE operation(
  op_id INTEGER PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'ingest',
  state TEXT NOT NULL CHECK(state IN ('started','staged','committed','aborted','needs_review')),
  content_id INTEGER, started_utc TEXT NOT NULL, finished_utc TEXT NOT NULL DEFAULT '',
  sha256 TEXT NOT NULL DEFAULT '', size INTEGER, staging_name TEXT NOT NULL DEFAULT '', planned_rel_path TEXT NOT NULL DEFAULT '',
  occurrence_ids TEXT NOT NULL DEFAULT '[]', original_name TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '');

CREATE TABLE event(event_id INTEGER PRIMARY KEY, utc TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
PRAGMA user_version={REPOSITORY_SCHEMA};
PRAGMA application_id={APPLICATION_ID};
"""


class RepositoryError(Exception):
    pass


class PathEscapeError(RepositoryError):
    """A repository-relative path would leave the repository root (or is otherwise unsafe)."""


class UnsafeLocationError(RepositoryError):
    """The chosen repository location is inside a historical source tree or is otherwise unsuitable."""


class InterruptedForTest(BaseException):
    """Raised by test fault injection to simulate a crash between two ingestion steps (BaseException: nothing may swallow it)."""


def utc_now() -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


# ----------------------------------------------------------------------------------------------------------- filesystem helpers
def fs_path(path) -> str:
    """Path for Win32 file operations: absolute and, on Windows, with the extended-length prefix so paths beyond 260 characters work."""
    p = os.path.abspath(str(path))
    if os.name == 'nt' and not p.startswith('\\\\?\\'):
        p = '\\\\?\\UNC\\' + p[2:] if p.startswith('\\\\') else '\\\\?\\' + p
    return p


def plain(path) -> str:
    p = str(path)
    if p.startswith('\\\\?\\UNC\\'):
        return '\\\\' + p[8:]
    return p[4:] if p.startswith('\\\\?\\') else p


def utf16_len(text: str) -> int:
    return len(text.encode('utf-16-le', 'surrogatepass')) // 2


def ci_key(text: str) -> str:
    """Key under which two names collide on a case-insensitive Windows filesystem."""
    return unicodedata.normalize('NFC', text).casefold()


def _split_ext(name: str):
    cut = name.rfind('.')
    if cut <= 0:
        return name, ''
    ext = name[cut:]
    return (name[:cut], ext) if utf16_len(ext) <= 16 else (name, '')


def physical_name(original: str):
    """(name, reasons): a name that Windows can store, derived deterministically from the original.  `reasons` is a list of
    short codes describing every adjustment ([] when the name is used unchanged).  The original is always kept in the metadata."""
    reasons = []
    name = unicodedata.normalize('NFC', original)
    if name != original:
        reasons.append('normalised')
    out = []
    for ch in name:
        o = ord(ch)
        if ch in INVALID_CHARS or o < 32 or o == 127 or 0xD800 <= o <= 0xDFFF or o in (0xFFFE, 0xFFFF):
            out.append('_')
            if 'invalid-char' not in reasons:
                reasons.append('invalid-char')
        else:
            out.append(ch)
    name = ''.join(out)
    trimmed = name.rstrip(' .')
    if trimmed != name:
        reasons.append('trailing-dot-or-space')
        name = trimmed
    if not name:
        name = 'unnamed'
        reasons.append('empty-name')
    stem = name.split('.', 1)[0].rstrip(' ').upper()
    if stem in RESERVED:
        name = '_' + name
        reasons.append('reserved-name')
    if utf16_len(name) > MAX_PHYSICAL_NAME:
        stem_part, ext = _split_ext(name)
        tag = '~' + hashlib.sha256(original.encode('utf-8', 'surrogatepass')).hexdigest()[:8]
        room = MAX_PHYSICAL_NAME - utf16_len(ext) - len(tag)
        cut = stem_part
        while utf16_len(cut) > room:
            cut = cut[:-1]
        name = cut.rstrip(' .') + tag + ext
        reasons.append('truncated')
    return name, reasons


def validate_relative(rel: str, *, first=None) -> list:
    """Validate a repository-relative path as stored in the database and return its components.  Rejects anything that is not a plain
    relative, forward-slash path of safe components (no empty, '.', '..', drive, stream, device or wildcard component)."""
    if not isinstance(rel, str) or not rel or '\x00' in rel:
        raise PathEscapeError(f'Unsafe repository path: {rel!r}')
    if rel.startswith(('/', '\\')) or '\\' in rel or re.match(r'^[A-Za-z]:', rel):
        raise PathEscapeError(f'Unsafe repository path (absolute or not relative): {rel!r}')
    parts = rel.split('/')
    for p in parts:
        if p in ('', '.', '..') or any(c in INVALID_CHARS or ord(c) < 32 for c in p) or p != p.rstrip(' .'):
            raise PathEscapeError(f'Unsafe repository path component {p!r} in {rel!r}')
        if p.split('.', 1)[0].rstrip(' ').upper() in RESERVED:
            raise PathEscapeError(f'Reserved device name in repository path {rel!r}')
    if first is not None and parts[0] != first:
        raise PathEscapeError(f'Repository path {rel!r} is outside {first}/')
    return parts


def resolve_inside(root: Path, rel: str, *, first=None) -> Path:
    """The absolute path of a repository-relative path, guaranteed to stay inside `root` (also through links and junctions)."""
    parts = validate_relative(rel, first=first)
    base = os.path.realpath(plain(root))
    full = os.path.realpath(os.path.join(base, *parts))
    if os.path.commonpath([base, full]) != base or full == base:
        raise PathEscapeError(f'Repository path {rel!r} escapes the repository')
    return Path(os.path.join(plain(root), *parts))


def check_destination(destination, source_roots=()) -> None:
    """Refuse a repository location inside (or equal to) a historical source tree.  `source_roots` are the original locations the
    catalogues recorded (for example 'F:\\' or 'F:\\Users\\me').  A deliberate choice is still possible through the explicit
    allow_inside_source option of create(); this only prevents doing it by accident."""
    dest = os.path.normcase(os.path.abspath(str(destination))).rstrip('\\/')
    for root in source_roots:
        r = os.path.normcase(os.path.abspath(str(root))).rstrip('\\/')
        if not r:
            continue
        if dest == r or dest.startswith(r + os.sep):
            raise UnsafeLocationError(f'{destination} lies inside the historical source location {root}. A repository must not be placed '
                                      'inside the data it preserves. Choose another drive or folder.')


class IngestResult:
    def __init__(self, content_id, sha256, size, created, rel_path, occurrence_ids, name_adjusted):
        self.content_id, self.sha256, self.size, self.created = content_id, sha256, size, created
        self.rel_path, self.occurrence_ids, self.name_adjusted = rel_path, list(occurrence_ids), name_adjusted

    def __repr__(self):
        return f'IngestResult(content={self.content_id}, created={self.created}, path={self.rel_path})'


class LocalFileAdapter:
    """The only acquisition adapter DC6C provides: it reads one local file read-only.  Future adapters (drives, archives, disk images)
    implement the same two members: `name` (the file name to preserve) and `open()` (a binary read stream).  Nothing else in the
    repository knows where the bytes come from."""

    def __init__(self, path):
        self.path = Path(path)
        self.name = self.path.name

    def open(self):
        return open(fs_path(self.path), 'rb')


# DC6D additive tables.  The schema version stays 1: a DC6C program opening a repository that has these tables simply ignores them.
# acq_status   per-occurrence acquisition status DETAIL (absent row = pending); occurrence.acquisition keeps the three DC6C values
# occurrence_key  integer hashes of the recorded volume identity, exact path and folded name: planning evidence read by the J engine
# acq_run      one row per acquisition attempt (a run completing is NOT the same as every selected occurrence being preserved)
# acq_plan     the last computed source ranking (a small JSON document) and the state token it was computed for
SCHEMA_DC6D = """
CREATE TABLE IF NOT EXISTS acq_status(
  occurrence_id INTEGER PRIMARY KEY, status TEXT NOT NULL, code INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
  detail TEXT NOT NULL DEFAULT '', updated_utc TEXT NOT NULL, run_id INTEGER);
CREATE INDEX IF NOT EXISTS acq_status_status ON acq_status(status);
CREATE TABLE IF NOT EXISTS occurrence_key(occurrence_id INTEGER PRIMARY KEY, vkey INTEGER NOT NULL, pkey INTEGER NOT NULL, nkey INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS acq_run(
  run_id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL, started_utc TEXT NOT NULL, finished_utc TEXT NOT NULL DEFAULT '',
  state TEXT NOT NULL, projects TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS acq_plan(plan_id INTEGER PRIMARY KEY CHECK(plan_id=1), token TEXT NOT NULL, projects TEXT NOT NULL,
  created_utc TEXT NOT NULL, document TEXT NOT NULL);
INSERT OR IGNORE INTO seq(name,value) VALUES('acq_change',0);
"""


class VerificationFailure(RepositoryError):
    """The bytes read or the staged copy did not verify; nothing was preserved."""


class Repository:
    """An opened repository.  Methods are thread-safe (one lock); the SQLite file is opened with journal mode DELETE."""
    fault = None          # test hook: callable(point) that may raise InterruptedForTest

    def __init__(self, root):
        self.root = Path(os.path.abspath(str(root)))
        self.lock = threading.RLock()
        marker = self.root / MARKER_NAME
        if not marker.is_file() or not (self.root / DB_NAME).is_file():
            raise RepositoryError(f'{self.root} is not a repository (missing {MARKER_NAME} or {DB_NAME})')
        try:
            info = json.loads(marker.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise RepositoryError(f'{MARKER_NAME} cannot be read: {exc}') from exc
        if info.get('format') != MARKER_FORMAT:
            raise RepositoryError(f'{MARKER_NAME} does not describe a DriveCatalogue repository')
        if int(info.get('schema_version', 0)) > REPOSITORY_SCHEMA:
            raise RepositoryError(f'This repository uses schema {info["schema_version"]}; this program understands up to {REPOSITORY_SCHEMA}')
        self.db = sqlite3.connect(self.root / DB_NAME, timeout=60, check_same_thread=False, isolation_level=None)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA journal_mode=DELETE')
        self.db.execute('PRAGMA synchronous=FULL')
        try:
            if self.db.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID:
                raise RepositoryError(f'{DB_NAME} is not a repository database')
            schema = int(self.meta('schema_version', '0'))
            if schema > REPOSITORY_SCHEMA:
                raise RepositoryError(f'This repository uses schema {schema}; this program understands up to {REPOSITORY_SCHEMA}')
            if schema < 1:
                raise RepositoryError(f'{DB_NAME} has no valid schema version')
            if self.meta('repository_id') != info.get('repository_id'):
                raise RepositoryError('REPOSITORY.json and repository.sqlite belong to different repositories')
        except sqlite3.DatabaseError as exc:
            self.db.close()
            raise RepositoryError(f'{DB_NAME} is not a usable repository database: {exc}') from exc
        except RepositoryError:
            self.db.close()
            raise
        self.repository_id = info['repository_id']
        self.schema_version = schema
        self.db.executescript(SCHEMA_DC6D)

    # ----------------------------------------------------------------------------------------------------------- create / open
    @classmethod
    def create(cls, destination, name='', *, source_roots=(), allow_inside_source=False):
        """Create a new repository in `destination` (which may exist only if it is an empty folder).  Never overwrites anything."""
        dest = Path(os.path.abspath(str(destination)))
        if not allow_inside_source:
            check_destination(dest, source_roots)
        if dest.exists():
            if not dest.is_dir():
                raise RepositoryError(f'{dest} exists and is not a folder')
            if any(dest.iterdir()):
                raise RepositoryError(f'{dest} is not empty. Choose an empty or new folder, or open it if it already is a repository.')
        dest.mkdir(parents=True, exist_ok=True)
        rid = str(uuid.uuid4())
        name = (name or dest.name).strip() or 'Repository'
        now = utc_now()
        con = sqlite3.connect(dest / DB_NAME)
        try:
            con.executescript(SCHEMA)
            con.executemany('INSERT INTO meta VALUES(?,?)', [('repository_id', rid), ('name', name), ('schema_version', str(REPOSITORY_SCHEMA)),
                                                              ('created_utc', now), ('created_by', 'DriveCatalogue DC6C')])
            con.execute("INSERT INTO seq VALUES('content',0)")
            con.execute("INSERT INTO event(utc,kind,detail) VALUES(?,?,?)", (now, 'create', f'schema {REPOSITORY_SCHEMA}'))
            con.commit()
        finally:
            con.close()
        (dest / CONTENT_DIR).mkdir()
        (dest / STAGING_DIR).mkdir()
        (dest / README_NAME).write_text(README_TEXT, encoding='utf-8', newline='\r\n')
        (dest / MARKER_NAME).write_text(json.dumps({'format': MARKER_FORMAT, 'repository_id': rid, 'name': name, 'schema_version': REPOSITORY_SCHEMA,
                                                    'created_utc': now}, indent=2) + '\n', encoding='utf-8')
        return cls(dest)

    @classmethod
    def open(cls, root):
        return cls(root)

    def close(self):
        with self.lock:
            try:
                self.db.close()
            except sqlite3.Error:
                pass

    def meta(self, key, default=None):
        r = self.db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        return r[0] if r else default

    @property
    def name(self):
        return self.meta('name', '')

    def event(self, kind, detail=''):
        self.db.execute('INSERT INTO event(utc,kind,detail) VALUES(?,?,?)', (utc_now(), kind, detail))

    def content_path(self, content_id: int) -> Path:
        """Absolute path of a content file, validated against the root (a tampered database cannot make this escape)."""
        r = self.db.execute('SELECT rel_path FROM content WHERE content_id=?', (content_id,)).fetchone()
        if r is None:
            raise RepositoryError(f'No content {content_id}')
        return resolve_inside(self.root, r[0], first=CONTENT_DIR)

    # ----------------------------------------------------------------------------------------------------------- sources, occurrences
    def upsert_source(self, info: dict) -> int:
        with self.lock:
            row = self.db.execute('SELECT source_id FROM source WHERE inventory_id=? AND scan_id=?', (info['inventory_id'], info['scan_id'])).fetchone()
            if row:
                return row[0]
            cur = self.db.execute(
                'INSERT INTO source(inventory_id,scan_id,snapshot_digest,catalogue_label,catalogue_file,computer,mount,scope_root,volume_id,volume_identity,'
                'catalogue_files,added_utc) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (info['inventory_id'], info['scan_id'], info.get('snapshot_digest', ''), info.get('catalogue_label', ''), info.get('catalogue_file', ''),
                 info.get('computer', ''), info.get('mount', ''), info.get('scope_root', ''), info.get('volume_id', ''),
                 json.dumps(info.get('volume_identity', [])), int(info.get('catalogue_files', 0)), utc_now()))
            return cur.lastrowid

    def add_occurrence(self, source_id, catalogue_key, volume_path, *, original_path=None, size=None, mtime_ns=None, birth_ns=None, attributes=None) -> int:
        """Record one historical occurrence (idempotent per source+catalogue_key).  Returns its persistent id."""
        with self.lock:
            row = self.db.execute('SELECT occurrence_id FROM occurrence WHERE source_id=? AND catalogue_key=?', (source_id, catalogue_key)).fetchone()
            if row:
                return row[0]
            dir_path, _, file_name = volume_path.rpartition('/')
            cur = self.db.execute(
                'INSERT INTO occurrence(source_id,catalogue_key,original_path,volume_path,dir_path,file_name,catalogue_size,mtime_ns,birth_ns,attributes) '
                'VALUES(?,?,?,?,?,?,?,?,?,?)',
                (source_id, catalogue_key, original_path or volume_path, volume_path, dir_path, file_name, size, mtime_ns, birth_ns, attributes))
            return cur.lastrowid

    # ----------------------------------------------------------------------------------------------------------- ingestion
    def _fault(self, point):
        hook = Repository.__dict__.get('fault')       # looked up on the class dict: a plain function must not become a bound method
        if hook is not None:
            hook(point)

    def _unique_physical(self, bucket_rel, wanted, sha):
        """Deterministic, never-colliding physical name inside one bucket: the wanted name first; for DIFFERENT content with the same
        name (compared case-insensitively) the name gets a '~' plus the first 8, 16, then all 64 hex digits of the SHA-256."""
        if not self._name_taken(bucket_rel, wanted):
            return wanted
        stem, ext = _split_ext(wanted)
        for n in (8, 16, 64):
            tag = '~' + sha[:n]
            room = max(1, MAX_PHYSICAL_NAME - utf16_len(ext) - len(tag))
            st = stem
            while utf16_len(st) > room:
                st = st[:-1]
            cand = st.rstrip(' .') + tag + ext
            if not self._name_taken(bucket_rel, cand):
                return cand
        raise RepositoryError('Could not find a free physical name')

    def _name_taken(self, bucket_rel, name):
        rel = f'{bucket_rel}/{name}'
        if self.db.execute('SELECT 1 FROM content WHERE rel_path_ci=?', (ci_key(rel),)).fetchone():
            return True
        return os.path.lexists(fs_path(self.root / bucket_rel / name))

    def ingest(self, source, *, occurrence_ids=(), name=None, expect_size=None, verify_stage=False) -> IngestResult:
        """Preserve one file.  `source` is a path or an adapter (name + open()).  The source is only read.  Identical bytes (SHA-256)
        are stored once: the occurrences are simply linked to the existing content.  Different bytes are always stored separately.
        expect_size: when given, the number of bytes read must equal it (otherwise VerificationFailure, nothing preserved).
        verify_stage: re-read the staged copy from the repository drive and require its SHA-256 to equal the one computed while reading."""
        adapter = LocalFileAdapter(source) if isinstance(source, (str, os.PathLike)) else source
        want = name or adapter.name
        occurrence_ids = list(occurrence_ids)
        with self.lock:
            for oid in occurrence_ids:
                if self.db.execute('SELECT 1 FROM occurrence WHERE occurrence_id=?', (oid,)).fetchone() is None:
                    raise RepositoryError(f'Unknown occurrence {oid}')
            # 1. journal
            self.db.execute('BEGIN IMMEDIATE')
            self.db.execute("UPDATE seq SET value=value+1 WHERE name='content'")
            cid = self.db.execute("SELECT value FROM seq WHERE name='content'").fetchone()[0]
            op = self.db.execute("INSERT INTO operation(state,content_id,started_utc,occurrence_ids,original_name) VALUES('started',?,?,?,?)",
                                 (cid, utc_now(), json.dumps(occurrence_ids), want)).lastrowid
            staging = f'op{op}.part'
            self.db.execute('UPDATE operation SET staging_name=? WHERE op_id=?', (staging, op))
            self.db.execute('COMMIT')
            self._fault('after_journal')
            stage_path = self.root / STAGING_DIR / staging
            try:
                # 2. stage (hash the bytes actually copied)
                h, size = hashlib.sha256(), 0
                (self.root / STAGING_DIR).mkdir(exist_ok=True)
                with adapter.open() as src, open(fs_path(stage_path), 'xb') as dst:
                    while True:
                        buf = src.read(CHUNK)
                        if not buf:
                            break
                        h.update(buf)
                        dst.write(buf)
                        size += len(buf)
                    dst.flush()
                    os.fsync(dst.fileno())
                sha = h.hexdigest()
                self._fault('after_stage')
                if expect_size is not None and size != expect_size:
                    raise VerificationFailure(f'{size} bytes were read but {expect_size} were expected; nothing was preserved')
                if verify_stage and not self._file_matches(stage_path, sha, size):
                    raise VerificationFailure('The staged copy does not match the bytes that were read; nothing was preserved')
                existing = self.db.execute('SELECT content_id,rel_path,size,status FROM content WHERE sha256=?', (sha,)).fetchone()
                if existing:
                    return self._link_existing(op, stage_path, existing, sha, size, occurrence_ids)
                # 3. intent
                bucket_rel = f'{CONTENT_DIR}/{cid // BUCKET:06d}'
                base, reasons = physical_name(want)
                phys = self._unique_physical(bucket_rel, base, sha)
                if phys != base:
                    reasons = reasons + ['name-collision']
                rel = f'{bucket_rel}/{phys}'
                validate_relative(rel, first=CONTENT_DIR)
                self.db.execute("UPDATE operation SET state='staged', sha256=?, size=?, planned_rel_path=? WHERE op_id=?", (sha, size, rel, op))
                self._fault('after_intent')
                # 4. place (rename never overwrites on Windows; an existing name raises and nothing is lost)
                target = resolve_inside(self.root, rel, first=CONTENT_DIR)
                Path(fs_path(target.parent)).mkdir(parents=True, exist_ok=True)
                if os.path.lexists(fs_path(target)):
                    raise RepositoryError(f'{rel} already exists; nothing was overwritten')
                os.rename(fs_path(stage_path), fs_path(target))
                self._fault('after_place')
                # 5. commit
                adjusted = ','.join(reasons)
                self._commit_new(op, cid, sha, size, rel, want, adjusted, occurrence_ids, size)
                return IngestResult(cid, sha, size, True, rel, occurrence_ids, adjusted)
            except InterruptedForTest:
                raise              # a simulated crash must leave exactly what a real one would
            except BaseException as exc:
                self._abort(op, stage_path, exc)
                raise

    def _commit_new(self, op, cid, sha, size, rel, original_name, adjusted, occurrence_ids, actual_size=None):
        now = utc_now()
        self._fault('before_commit')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute("INSERT INTO content(content_id,sha256,size,rel_path,rel_path_ci,original_name,name_adjusted,status,acquired_utc,verified_utc,"
                            "verification,first_occurrence_id) VALUES(?,?,?,?,?,?,?,'preserved',?,?,'sha256-copy',?)",
                            (cid, sha, size, rel, ci_key(rel), original_name, adjusted, now, now, occurrence_ids[0] if occurrence_ids else None))
            self._link(occurrence_ids, cid, now, actual_size, new=True)
            self.db.execute("UPDATE operation SET state='committed', finished_utc=? WHERE op_id=?", (now, op))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def _link(self, occurrence_ids, cid, now, actual_size=None, new=False):
        """Link occurrences to verified content.  A catalogue size that differs from the bytes actually read is recorded as a note
        (the link itself rests only on the SHA-256 of the bytes read)."""
        for oid in occurrence_ids:
            cat = self.db.execute('SELECT catalogue_size FROM occurrence WHERE occurrence_id=?', (oid,)).fetchone()[0]
            note = f'catalogue recorded {cat} bytes, {actual_size} bytes were read' if None not in (cat, actual_size) and cat != actual_size else ''
            self.db.execute("UPDATE occurrence SET content_id=?, acquisition='preserved', acquisition_note=?, verified_utc=? WHERE occurrence_id=?", (cid, note, now, oid))
            # DC6D: the detailed status is committed in the SAME transaction as the content link (new content only for the first file read)
            kind = 'preserved_new' if (new and oid == occurrence_ids[0]) else 'preserved_duplicate'
            self.db.execute('INSERT INTO acq_status(occurrence_id,status,code,attempts,detail,updated_utc) VALUES(?,?,0,0,?,?) '
                            'ON CONFLICT(occurrence_id) DO UPDATE SET status=excluded.status, code=0, detail=excluded.detail, updated_utc=excluded.updated_utc',
                            (oid, kind, note, now))
        if occurrence_ids:
            self.db.execute("UPDATE seq SET value=value+1 WHERE name='acq_change'")

    def mark_failed(self, occurrence_id, note):
        with self.lock:
            self.db.execute("UPDATE occurrence SET acquisition='failed', acquisition_note=? WHERE occurrence_id=? AND content_id IS NULL", (str(note)[:500], occurrence_id))

    def _link_existing(self, op, stage_path, existing, sha, size, occurrence_ids):
        cid, rel, csize, status = existing
        target = resolve_inside(self.root, rel, first=CONTENT_DIR)
        try:
            ok = status == 'preserved' and os.path.getsize(fs_path(target)) == csize == size
        except OSError:
            ok = False
        if not ok:
            raise RepositoryError(f'Identical content already exists as content {cid} but its preserved file is missing or changed. '
                                  'Nothing was overwritten; the repository needs reconciliation (DC6E).')
        now = utc_now()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self._link(occurrence_ids, cid, now, size)
            self.db.execute("UPDATE operation SET state='committed', sha256=?, size=?, content_id=?, finished_utc=?, detail='linked to existing content' WHERE op_id=?",
                            (sha, size, cid, now, op))
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        self._remove_own_staging(stage_path)
        return IngestResult(cid, sha, size, False, rel, occurrence_ids, '')

    def _remove_own_staging(self, stage_path):
        try:
            os.remove(fs_path(stage_path))
        except FileNotFoundError:
            pass

    def _abort(self, op, stage_path, exc):
        """A failure that is NOT a crash (unreadable source, name conflict ...): remove our own staging file and record the outcome."""
        self._remove_own_staging(stage_path)
        try:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            self.db.execute("UPDATE operation SET state='aborted', finished_utc=?, detail=? WHERE op_id=? AND state IN ('started','staged')",
                            (utc_now(), f'{type(exc).__name__}: {exc}'[:500], op))
        except sqlite3.Error:
            pass

    # ----------------------------------------------------------------------------------------------------------- recovery foundation
    def incomplete_operations(self):
        return self.db.execute("SELECT op_id,state,content_id,sha256,size,staging_name,planned_rel_path,occurrence_ids,original_name FROM operation "
                               "WHERE state IN ('started','staged','needs_review') ORDER BY op_id").fetchall()

    def recover_interrupted(self):
        """Conservative recovery of ingestions that were interrupted (crash, power loss, kill).  Returns a list of (op_id, outcome).
        * 'started' : the copy never reached the committed intent; only this operation's own staging file is removed -> 'aborted'.
        * 'staged'  : if the placed file exists and hashes to exactly the journalled SHA-256 and size, the commit is completed
                      ('rolled-forward'); if the file is not placed, the staging file is removed ('aborted'); anything else is
                      flagged 'needs_review' and left untouched.
        Nothing under content/ is ever deleted and no content becomes 'preserved' without a verified, placed file."""
        out = []
        with self.lock:
            for op, state, cid, sha, size, staging, rel, occ, oname in self.incomplete_operations():
                if state == 'needs_review':
                    continue
                stage_path = self.root / STAGING_DIR / staging if staging else None
                if state == 'started':
                    if stage_path is not None:
                        self._remove_own_staging(stage_path)
                    self.db.execute("UPDATE operation SET state='aborted', finished_utc=?, detail='interrupted before the copy completed' WHERE op_id=?", (utc_now(), op))
                    out.append((op, 'aborted'))
                    continue
                try:
                    target = resolve_inside(self.root, rel, first=CONTENT_DIR)
                except PathEscapeError:
                    self.db.execute("UPDATE operation SET state='needs_review', detail='planned path is unsafe' WHERE op_id=?", (op,))
                    out.append((op, 'needs_review'))
                    continue
                if os.path.lexists(fs_path(target)):
                    if self._file_matches(target, sha, size) and not self.db.execute('SELECT 1 FROM content WHERE sha256=? OR rel_path=?', (sha, rel)).fetchone():
                        self._commit_new(op, cid, sha, size, rel, oname, 'recovered', json.loads(occ), size)
                        out.append((op, 'rolled-forward'))
                    else:
                        self.db.execute("UPDATE operation SET state='needs_review', detail='a file exists at the planned path but does not match the journal' WHERE op_id=?", (op,))
                        out.append((op, 'needs_review'))
                else:
                    if stage_path is not None:
                        self._remove_own_staging(stage_path)
                    self.db.execute("UPDATE operation SET state='aborted', finished_utc=?, detail='interrupted before the file was placed' WHERE op_id=?", (utc_now(), op))
                    out.append((op, 'aborted'))
        return out

    @staticmethod
    def _file_matches(path, sha, size):
        try:
            if os.path.getsize(fs_path(path)) != size:
                return False
            h = hashlib.sha256()
            with open(fs_path(path), 'rb') as f:
                while True:
                    b = f.read(CHUNK)
                    if not b:
                        break
                    h.update(b)
            return h.hexdigest() == sha
        except OSError:
            return False

    def orphans(self):
        """Files present in content/ or .staging/ that the metadata does not account for (read-only report for DC6E)."""
        known = {ci_key(r[0]) for r in self.db.execute('SELECT rel_path FROM content')}
        staging = {r[0] for r in self.db.execute("SELECT staging_name FROM operation WHERE state IN ('started','staged')")}
        found = []
        content = self.root / CONTENT_DIR
        if content.is_dir():
            for d in sorted(content.iterdir()):
                if d.is_dir():
                    for f in sorted(d.iterdir()):
                        rel = f'{CONTENT_DIR}/{d.name}/{f.name}'
                        if ci_key(rel) not in known:
                            found.append(rel)
        st = self.root / STAGING_DIR
        if st.is_dir():
            for f in sorted(st.iterdir()):
                if f.name not in staging:
                    found.append(f'{STAGING_DIR}/{f.name}')
        return found

    # ----------------------------------------------------------------------------------------------------------- statistics
    def stats(self) -> dict:
        q = lambda sql, *a: self.db.execute(sql, a).fetchone()
        total, used, free = shutil.disk_usage(plain(self.root))
        s = {'location': str(self.root), 'repository_id': self.repository_id, 'name': self.name, 'schema_version': self.schema_version,
             'created_utc': self.meta('created_utc', ''), 'free_bytes': free, 'total_bytes': total}
        s['content_count'], s['content_bytes'] = q("SELECT count(*), coalesce(sum(size),0) FROM content WHERE status='preserved'")
        s['content_by_status'] = dict(self.db.execute('SELECT status,count(*) FROM content GROUP BY status').fetchall())
        s['occurrence_count'] = q('SELECT count(*) FROM occurrence')[0]
        s['source_count'] = q('SELECT count(*) FROM source')[0]
        s['occurrences_preserved'] = q('SELECT count(*) FROM occurrence WHERE content_id IS NOT NULL')[0]
        s['occurrences_pending'], s['pending_bytes'], s['pending_unknown_size'] = q(
            "SELECT count(*), coalesce(sum(catalogue_size),0), count(*)-count(catalogue_size) FROM occurrence WHERE content_id IS NULL")
        s['occurrences_failed'] = q("SELECT count(*) FROM occurrence WHERE content_id IS NULL AND acquisition='failed'")[0]
        s['verified_duplicate_links'], s['verified_duplicate_bytes'] = q(
            'SELECT coalesce(sum(n-1),0), coalesce(sum((n-1)*size),0) FROM (SELECT c.size AS size, count(*) AS n FROM occurrence o JOIN content c USING(content_id) GROUP BY c.content_id HAVING n>1)')
        s['candidate_groups'], s['candidate_surplus'], s['candidate_surplus_bytes'] = q(
            'SELECT count(*), coalesce(sum(n-1),0), coalesce(sum((n-1)*coalesce(sz,0)),0) FROM (SELECT count(*) AS n, catalogue_size AS sz FROM occurrence '
            'WHERE content_id IS NULL AND catalogue_size IS NOT NULL GROUP BY lower(file_name), catalogue_size, coalesce(mtime_ns,-1) HAVING n>1)')
        s['incomplete_operations'] = q("SELECT count(*) FROM operation WHERE state IN ('started','staged','needs_review')")[0]
        s['projects'] = []
        for pid, ext, name, accept, assoc, refreshed in self.db.execute('SELECT project_id,external_id,name,acceptance,associated_utc,refreshed_utc FROM project ORDER BY name').fetchall():
            row = {'project_id': pid, 'external_id': ext, 'name': name, 'acceptance': accept, 'associated_utc': assoc, 'refreshed_utc': refreshed}
            for d in ('include', 'exclude', 'review', 'withdrawn'):
                row[d] = q('SELECT count(*) FROM membership WHERE project_id=? AND decision=?', pid, d)[0]
            row['selected_preserved'], = q("SELECT count(*) FROM membership_view WHERE project_id=? AND decision='include' AND content_id IS NOT NULL", pid)
            row['selected_pending'], row['selected_pending_bytes'] = q(
                "SELECT count(*), coalesce(sum(o.catalogue_size),0) FROM membership m JOIN occurrence o USING(occurrence_id) WHERE m.project_id=? AND m.decision='include' AND o.content_id IS NULL", pid)
            s['projects'].append(row)
        s['selected_occurrences'] = q("SELECT count(DISTINCT occurrence_id) FROM membership WHERE decision='include'")[0]
        return s

    def selected_status(self, project_id=None) -> dict:
        """The four owner-facing distinctions (never mixing metadata candidates with verified relationships), optionally for one project."""
        where, args = ("WHERE m.decision='include'", ()) if project_id is None else ("WHERE m.decision='include' AND m.project_id=?", (project_id,))
        base = f'FROM membership m JOIN occurrence o USING(occurrence_id) {where}'
        sel_n = self.db.execute(f'SELECT count(DISTINCT m.occurrence_id) {base}', args).fetchone()[0]
        pend = self.db.execute(f'SELECT count(*), coalesce(sum(sz),0) FROM (SELECT DISTINCT m.occurrence_id AS id, o.catalogue_size AS sz {base} AND o.content_id IS NULL)', args).fetchone()
        verified = self.db.execute(f'SELECT count(DISTINCT o.content_id) {base} AND o.content_id IS NOT NULL', args).fetchone()[0]
        return {'selected_occurrences': sel_n, 'requiring_acquisition': pend[0], 'requiring_acquisition_bytes': pend[1], 'verified_content_items': verified}
