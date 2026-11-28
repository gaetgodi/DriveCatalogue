"""DC6D: source prioritisation and verified, incremental acquisition of historical files into the DC6C repository.

Division of computational responsibilities (see DC6D_ACQUISITION.md):

  J (catalogue_acquire.ijs)   candidate duplicate grouping, historical occurrence matching, project set operations, outstanding
                              acquisition counts, source contribution estimates, source ranking and its recalculation.  J receives
                              COLUMNS as raw little-endian int64 files and returns small result files.
  SQLite                      persistence, indexed extraction of the needed columns, per-occurrence acquisition status.
  Python / Windows services   filesystem access, media validation, exact path resolution, SHA-256 hashing and buffered copying
                              (Repository.ingest), transactions, error handling, retry, cancellation and progress.

Rigour: metadata (name, size, time, path hashes, volume identity) PROPOSES candidates and orders work; only the SHA-256 of bytes that were
actually read proves identical content.  Nothing here ever writes to a source file, a catalogue or a medium.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import stat as statmod
import subprocess
import sys
import tempfile
import threading
import time
from array import array
from pathlib import Path

import catalogue_repository as rp

HERE = Path(__file__).resolve().parent
J_SCRIPT = HERE / 'catalogue_acquire.ijs'

# ----------------------------------------------------------------------------------------------------------------------- statuses
PENDING = 'pending'
IN_PROGRESS = 'in_progress'
NEW = 'preserved_new'
DUPLICATE = 'preserved_duplicate'
UNAVAILABLE = 'source_unavailable'
MISSING = 'file_missing'
CHANGED = 'source_changed'
READ_FAILURE = 'read_failure'
VERIFY_FAILURE = 'verification_failure'
WRITE_FAILURE = 'repository_write_failure'
DEFERRED = 'deferred'

STATUS_TEXT = {
    PENDING: 'Pending', IN_PROGRESS: 'In progress', NEW: 'Verified and newly preserved', DUPLICATE: 'Verified duplicate',
    UNAVAILABLE: 'Source unavailable', MISSING: 'File missing', CHANGED: 'Source changed', READ_FAILURE: 'Read failure',
    VERIFY_FAILURE: 'Verification failure', WRITE_FAILURE: 'Repository write failure', DEFERRED: 'Deferred'}
FAILURES = (UNAVAILABLE, MISSING, CHANGED, READ_FAILURE, VERIFY_FAILURE, WRITE_FAILURE)
PRESERVED = (NEW, DUPLICATE)
# J status codes of an occurrence that is not preserved: 0 = eligible for the normal run, 2 = failed (explicit retry), 3 = deferred
CODE = {PENDING: 0, IN_PROGRESS: 0, UNAVAILABLE: 0, **{s: 2 for s in FAILURES if s != UNAVAILABLE}, DEFERRED: 3}
RETRY_NONE, RETRY_FAILED, RETRY_ALL = 0, 1, 2

MAX_ATTEMPTS = 3                       # total attempts for a transient read error, in one run
BACKOFF = 0.4                          # seconds, multiplied by the attempt number
SPACE_RESERVE = 16 * 1024 * 1024       # free space that must remain after a file of known size
TIME_TOLERANCE_NS = 0                  # catalogue and source times are compared exactly
LISTING_CACHE = 256                    # directory listings kept while resolving exact historical paths


class AcquireError(Exception):
    """A problem that blocks or aborts acquisition (the message is meant for the owner)."""


class AcquisitionCancelled(Exception):
    pass


class StalePlan(AcquireError):
    pass


# ----------------------------------------------------------------------------------------------------------------------- hashing
def h64(text: str) -> int:
    """Signed 64-bit hash of a text key (planning evidence only: never proof of identical content)."""
    return int.from_bytes(hashlib.blake2b(text.encode('utf-8', 'surrogatepass'), digest_size=8).digest(), 'little', signed=True)


VOLUME_KINDS = ('windows_volume_guid', 'volume_guid', 'windows_volume_name', 'volume_name')
SERIAL_KINDS = ('windows_volume_serial', 'volume_serial')
OPTICAL_KINDS = ('optical_media_fingerprint', 'windows_optical_mount_guid')


def evidence_of(volume_identity_json) -> list:
    try:
        return [(str(k), str(v)) for k, v in json.loads(volume_identity_json or '[]')]
    except (ValueError, TypeError):
        return []


def source_class(row) -> dict:
    """What kind of source a repository `source` row is, from the volume evidence the scanner recorded."""
    ev = evidence_of(row['volume_identity'])
    fingerprints = sorted({v for k, v in ev if k == 'optical_media_fingerprint'})
    if fingerprints:
        return {'type': 'optical', 'case_sensitive': True, 'identity': 'optical_media_fingerprint', 'key': 'optical:' + fingerprints[0]}
    ids = sorted({f'{k}={v}' for k, v in ev if k in VOLUME_KINDS})
    if ids:
        return {'type': 'drive', 'case_sensitive': False, 'identity': 'volume_guid', 'key': 'guid:' + '|'.join(ids)}
    ids = sorted({f'{k}={v}' for k, v in ev if k in SERIAL_KINDS})
    if ids:
        return {'type': 'drive', 'case_sensitive': False, 'identity': 'volume_serial', 'key': 'serial:' + '|'.join(ids)}
    return {'type': 'unknown', 'case_sensitive': False, 'identity': '', 'key': f'catalogue:{row["inventory_id"]}:{row["volume_id"]}'}


def _rows(repo, sql, args=()):
    cur = repo.db.execute(sql, args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


# ----------------------------------------------------------------------------------------------------------------------- change token
def bump(repo):
    repo.db.execute("UPDATE seq SET value=value+1 WHERE name='acq_change'")


def state_token(repo, project_ids) -> str:
    """Everything a plan depends on: the selection runs and rules of the chosen projects and the acquisition change counter."""
    parts = []
    for pid in sorted(project_ids):
        r = repo.db.execute('SELECT selection_run, rules_hash FROM project WHERE project_id=?', (pid,)).fetchone()
        parts.append(f'{pid}:{r[0] if r else 0}:{r[1] if r else ""}')
    change = repo.db.execute("SELECT value FROM seq WHERE name='acq_change'").fetchone()[0]
    return f'{repo.repository_id}|{";".join(parts)}|{change}'


# ----------------------------------------------------------------------------------------------------------------------- keys
def ensure_keys(repo, progress=None, cancel=None, batch=100_000) -> int:
    """Compute the integer planning keys of occurrences that do not have them yet (incremental; bounded batches)."""
    say = progress or (lambda t: None)
    sources = {r['source_id']: r for r in _rows(repo, 'SELECT * FROM source')}
    info = {sid: source_class(r) for sid, r in sources.items()}
    vkey = {sid: h64(i['key']) for sid, i in info.items()}
    done = 0
    while True:
        if cancel is not None and cancel.is_set():
            raise AcquisitionCancelled('Cancelled while preparing the planning keys')
        rows = repo.db.execute('SELECT o.occurrence_id, o.source_id, o.volume_path, o.file_name FROM occurrence o '
                               'WHERE NOT EXISTS(SELECT 1 FROM occurrence_key k WHERE k.occurrence_id=o.occurrence_id) LIMIT ?', (batch,)).fetchall()
        if not rows:
            return done
        out = []
        for oid, sid, vpath, name in rows:
            cs = info[sid]['case_sensitive']
            out.append((oid, vkey[sid], h64(vpath if cs else vpath.casefold()), h64(name.casefold())))
        with repo.lock:
            repo.db.execute('BEGIN IMMEDIATE')
            repo.db.executemany('INSERT OR REPLACE INTO occurrence_key VALUES(?,?,?,?)', out)
            repo.db.execute('COMMIT')
        done += len(rows)
        say(f'Preparing planning keys: {done:,} occurrences')


# ----------------------------------------------------------------------------------------------------------------------- J bridge
JBIN_OVERRIDE = None                    # set by the helper process from --jbin (the J installation that runs the GUI)


def cached_stats(repo) -> dict:
    """Repository.stats() without recomputing it when nothing relevant changed (stats cost seconds at millions of occurrences).
    The cache lives in the repository's meta table, keyed by the same state token the plans use; capacity and location are always live."""
    import sqlite3
    pids = [r[0] for r in repo.db.execute('SELECT project_id FROM project ORDER BY 1')]
    key = state_token(repo, pids)
    stats = None
    row = repo.db.execute("SELECT value FROM meta WHERE key='stats_cache'").fetchone()
    if row:
        try:
            doc = json.loads(row[0])
            if doc.get('key') == key:
                stats = doc['stats']
        except (ValueError, KeyError):
            stats = None
    if stats is None:
        stats = repo.stats()
        try:
            repo.db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('stats_cache',?)", (json.dumps({'key': key, 'stats': stats}),))
        except sqlite3.Error:
            pass
    total, used, free = shutil.disk_usage(rp.plain(repo.root))
    stats = dict(stats, free_bytes=free, total_bytes=total, location=str(repo.root), name=repo.name, repository_id=repo.repository_id,
                 incomplete_operations=repo.db.execute("SELECT count(*) FROM operation WHERE state IN ('started','staged','needs_review')").fetchone()[0])
    return stats


def find_jbin():
    for name in ('DRIVE_CATALOGUE_JBIN', 'DRIVE_CATALOGUE_R9_BIN', 'DRIVE_CATALOGUE_SLIM_BIN'):
        v = os.environ.get(name, '')
        if v and (Path(v) / 'jconsole.exe').is_file():
            return Path(v)
    return None


COLUMN_FILES = ('occ', 'src', 'siz', 'mtm', 'vky', 'pky', 'nky', 'cnt', 'sts')


def export_columns(repo, workdir, project_ids, progress=None, cancel=None) -> dict:
    """Write the needed columns as raw little-endian int64 files (the binary-column interface).  The filter is pushed into SQLite:
    occurrences selected by the chosen project(s) plus everything already preserved (verified content that can cover candidates)."""
    assert sys.byteorder == 'little'
    say = progress or (lambda t: None)
    workdir = Path(workdir)
    ids = [int(p) for p in project_ids]
    marks = ','.join('?' * len(ids)) if ids else 'NULL'
    sql = ('SELECT o.occurrence_id, o.source_id, coalesce(o.catalogue_size,-1), coalesce(o.mtime_ns,-1), k.vkey, k.pkey, k.nkey, '
           'coalesce(o.content_id,0), coalesce(a.code,0) FROM occurrence o JOIN occurrence_key k ON k.occurrence_id=o.occurrence_id '
           'LEFT JOIN acq_status a ON a.occurrence_id=o.occurrence_id '
           f"WHERE o.content_id IS NOT NULL OR o.occurrence_id IN (SELECT occurrence_id FROM membership WHERE decision='include' AND project_id IN ({marks}))")
    cols = [array('q') for _ in COLUMN_FILES]
    cur = repo.db.execute(sql, ids)
    total = 0
    while True:
        rows = cur.fetchmany(200_000)
        if not rows:
            break
        if cancel is not None and cancel.is_set():
            raise AcquisitionCancelled('Cancelled while exporting the planning columns')
        for col, a in zip(zip(*rows), cols):
            a.extend(col)
        total += len(rows)
        say(f'Exporting planning columns: {total:,} occurrences')
    for name, a in zip(COLUMN_FILES, cols):
        with open(workdir / f'{name}.bin', 'wb') as f:
            a.tofile(f)
    mpr, moc = array('q'), array('q')
    cur = repo.db.execute(f"SELECT project_id, occurrence_id FROM membership WHERE decision='include' AND project_id IN ({marks})", ids)
    while True:
        rows = cur.fetchmany(200_000)
        if not rows:
            break
        for col, a in zip(zip(*rows), (mpr, moc)):
            a.extend(col)
    for name, a in (('mpr', mpr), ('moc', moc)):
        with open(workdir / f'{name}.bin', 'wb') as f:
            a.tofile(f)
    return {'occurrences': total, 'memberships': len(moc)}


def run_j(jbin, workdir, mode, *args, timeout=3600):
    """Run the J engine (jconsole) on the column files in workdir.  Returns when done.txt exists; raises AcquireError otherwise."""
    from catalogue_runtime_profile import isolated_command
    workdir = Path(workdir)
    jbin = Path(jbin)
    if not (jbin / 'jconsole.exe').is_file():
        raise AcquireError(f'The J engine was not found ({jbin}); the source priorities cannot be calculated.')
    for n in ('done.txt', 'error.txt'):
        (workdir / n).unlink(missing_ok=True)
    (workdir / 'request.txt').write_text('\t'.join([mode, *map(str, args)]), encoding='ascii')
    lib = str(J_SCRIPT).replace('\\', '/').replace("'", "''")
    wd = str(workdir).replace('\\', '/').replace("'", "''")
    script = workdir / 'run.ijs'
    script.write_text(f"load '{lib}'\nacq_main_dcacq_ '{wd}'\n2!:55 ]0\n", encoding='utf-8')
    cmd = isolated_command(jbin, 'jconsole.exe', script, workdir)
    try:
        subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as exc:
        raise AcquireError('The J engine did not finish in time.') from exc
    if not (workdir / 'done.txt').is_file():
        detail = (workdir / 'error.txt').read_text(encoding='utf-8', errors='replace') if (workdir / 'error.txt').is_file() else 'no result'
        raise AcquireError(f'The J engine failed: {detail.strip()[:400]}')


def _read_ints(path) -> array:
    a = array('q')
    size = Path(path).stat().st_size
    if size:
        with open(path, 'rb') as f:
            a.fromfile(f, size // 8)
    return a


RANK_COLS = ('src', 'rank', 'selN', 'selB', 'presN', 'presB', 'outN', 'outB', 'failN', 'deferN', 'unkN', 'wkN', 'wkB', 'covB', 'intraB',
             'uniqN', 'uniqB', 'sharedB', 'sibN')


def read_rank(workdir) -> tuple:
    a = _read_ints(Path(workdir) / 'rank.bin')
    k = len(RANK_COLS)
    rows = [dict(zip(RANK_COLS, a[i:i + k])) for i in range(0, len(a), k)]
    s = _read_ints(Path(workdir) / 'summary.bin')
    summary = dict(zip(('rows', 'selected', 'workable', 'classes', 'historical_files', 'shared_occurrences'), s)) if len(s) else {}
    p = _read_ints(Path(workdir) / 'proj.bin')
    projects = [dict(zip(('project_id', 'members', 'preserved', 'outstanding', 'outstanding_bytes', 'shared_with_other_projects'), p[i:i + 6]))
                for i in range(0, len(p), 6)]
    return rows, summary, projects


# ----------------------------------------------------------------------------------------------------------------------- plan
def plan(repo, project_ids, jbin, *, progress=None, cancel=None, workdir=None) -> dict:
    """Compute and store the ranked source list for the chosen project(s).  Estimates come from J; verified measurements from SQLite."""
    say = progress or (lambda t: None)
    project_ids = sorted(int(p) for p in project_ids)
    if not project_ids:
        raise AcquireError('Choose a consolidation project that is associated with this repository first.')
    own = workdir is None
    work = Path(tempfile.mkdtemp(prefix='dc6d-plan-')) if own else Path(workdir)
    started = time.monotonic()
    try:
        token = state_token(repo, project_ids)
        ensure_keys(repo, say, cancel)
        exported = export_columns(repo, work, project_ids, say, cancel)
        say(f'Calculating source priorities in J ({exported["occurrences"]:,} occurrences)')
        run_j(jbin, work, 'plan')
        rows, summary, projects = read_rank(work)
    finally:
        if own:
            shutil.rmtree(work, ignore_errors=True)
    sources = {r['source_id']: r for r in _rows(repo, 'SELECT * FROM source')}
    marks = ','.join('?' * len(project_ids))
    out = []
    recommended = None
    for r in rows:
        sid = int(r['src'])
        s = sources[sid]
        cls = source_class(s)
        new_content = repo.db.execute('SELECT count(*), coalesce(sum(c.size),0) FROM content c JOIN occurrence o ON o.occurrence_id=c.first_occurrence_id '
                                      'WHERE o.source_id=?', (sid,)).fetchone()
        status_counts = dict(repo.db.execute(
            f"SELECT a.status, count(*) FROM acq_status a JOIN occurrence o USING(occurrence_id) WHERE o.source_id=? AND o.content_id IS NULL "
            f"AND o.occurrence_id IN (SELECT occurrence_id FROM membership WHERE decision='include' AND project_id IN ({marks})) GROUP BY a.status",
            [sid, *project_ids]).fetchall())
        row = {
            'source_id': sid, 'name': s['catalogue_label'] or s['catalogue_file'] or f'source {sid}', 'catalogue_file': s['catalogue_file'],
            'inventory_id': s['inventory_id'], 'scan_id': s['scan_id'], 'type': cls['type'], 'identity': cls['identity'],
            'case_sensitive': cls['case_sensitive'], 'mount': s['mount'], 'computer': s['computer'],
            'rank': int(r['rank']) + 1,
            'selected': int(r['selN']), 'selected_bytes': int(r['selB']),
            'outstanding': int(r['outN']), 'outstanding_bytes': int(r['outB']),
            'pending': int(r['wkN']), 'pending_bytes': int(r['wkB']),
            'failed': int(r['failN']), 'deferred': int(r['deferN']), 'unknown_size': int(r['unkN']),
            # estimates (metadata evidence, NOT verified)
            'est_covered_bytes': int(r['covB']), 'est_intra_bytes': int(r['intraB']), 'est_overlap_bytes': int(r['covB'] + r['intraB']),
            'est_unique': int(r['uniqN']), 'est_unique_bytes': int(r['uniqB']), 'est_shared_bytes': int(r['sharedB']),
            'siblings': int(r['sibN']),
            # verified measurements (SHA-256 of bytes actually read)
            'preserved': int(r['presN']), 'preserved_bytes': int(r['presB']),
            'physical_new_items': int(new_content[0]), 'physical_new_bytes': int(new_content[1]),
            'status_counts': status_counts,
        }
        row['progress'] = (row['preserved'] / row['selected']) if row['selected'] else 1.0
        out.append(row)
        if recommended is None and row['pending'] > 0:
            recommended = sid
    doc = {'projects': project_ids, 'token': token, 'sources': out, 'recommended': recommended, 'summary': {k: int(v) for k, v in summary.items()},
           'project_sets': [{k: int(v) for k, v in p.items()} for p in projects], 'created_utc': rp.utc_now(),
           'seconds': round(time.monotonic() - started, 2), 'exported': exported}
    with repo.lock:
        repo.db.execute('INSERT INTO acq_plan(plan_id,token,projects,created_utc,document) VALUES(1,?,?,?,?) '
                        'ON CONFLICT(plan_id) DO UPDATE SET token=excluded.token, projects=excluded.projects, created_utc=excluded.created_utc, document=excluded.document',
                        (token, json.dumps(project_ids), doc['created_utc'], json.dumps(doc)))
    return doc


def stored_plan(repo, project_ids=None) -> dict | None:
    """The last computed plan with `status`: 'current', 'outdated' (inputs changed) or 'other' (computed for other projects)."""
    r = repo.db.execute('SELECT token, projects, document FROM acq_plan WHERE plan_id=1').fetchone()
    if r is None:
        return None
    doc = json.loads(r[2])
    if project_ids is not None and sorted(int(p) for p in project_ids) != doc['projects']:
        doc['status'] = 'other'
    else:
        doc['status'] = 'current' if state_token(repo, doc['projects']) == r[0] else 'outdated'
    return doc


# ----------------------------------------------------------------------------------------------------------------------- media
def default_probe(mount):
    """Evidence about the medium currently at `mount` (a drive root such as 'Z:\\'): kind/value pairs plus type, label, file system."""
    root = str(mount)
    if not re.fullmatch(r'[A-Za-z]:[\\/]?', root):
        return {'evidence': [], 'optical': False, 'label': '', 'filesystem': '', 'note': 'not a drive root'}
    import jqt_catalogue as jq
    target = root[0].upper() + ':\\'
    info = jq.volume_identity(target)
    evidence = []
    if info.get('drive_type') == 5:
        evidence.append(('optical_media_fingerprint', info.get('media_fingerprint', '')))
    else:
        evidence += [('windows_volume_guid', info.get('volume_guid', '')), ('windows_volume_serial', str(info.get('serial', '')))]
    return {'evidence': [e for e in evidence if e[1]], 'optical': info.get('drive_type') == 5, 'label': info.get('label', ''),
            'filesystem': info.get('filesystem', ''), 'note': ''}


def check_media(repo, source_id, mount, probe=None) -> dict:
    """Is the medium at `mount` consistent with the selected catalogue (source)?

    status 'match'       recorded identity evidence equals the medium's.  For optical media this is the root-entry fingerprint: evidence,
                         not a unique disc identifier, so the owner still has to confirm the disc (needs_confirmation).
    status 'uncertain'   the catalogue recorded nothing comparable; acquisition needs explicit confirmation.
    status 'mismatch'    the medium is a different one (or another kind); acquisition is blocked.
    status 'unavailable' the medium cannot be read.
    A drive letter is never used as an identity."""
    found = _rows(repo, 'SELECT * FROM source WHERE source_id=?', (source_id,))
    if not found:
        raise AcquireError(f'Unknown source {source_id}')
    src = found[0]
    cls = source_class(src)
    out = {'source_id': source_id, 'name': src['catalogue_label'] or src['catalogue_file'], 'type': cls['type'], 'mount': str(mount)}
    try:
        if not os.path.isdir(rp.fs_path(mount)):
            raise OSError(errno.ENOENT, 'not a folder or drive')
        os.listdir(rp.fs_path(mount))
    except OSError as exc:
        return {**out, 'status': 'unavailable', 'needs_confirmation': False, 'message': f'The location {mount} cannot be read ({exc}). '
                'Insert the medium or connect the drive and try again.'}
    try:
        seen = (probe or default_probe)(mount)
    except Exception as exc:  # noqa: BLE001 - reported to the owner
        return {**out, 'status': 'unavailable', 'needs_confirmation': False, 'message': f'The medium at {mount} could not be identified: {exc}'}
    have = {(k, v) for k, v in seen['evidence']}
    recorded = {(k, v) for k, v in evidence_of(src['volume_identity'])}
    if cls['type'] == 'optical':
        if not seen.get('optical'):
            return {**out, 'status': 'mismatch', 'needs_confirmation': False,
                    'message': f'The catalogue "{out["name"]}" describes an optical disc but {mount} is not an optical drive.'}
        want = {e for e in recorded if e[0] == 'optical_media_fingerprint'}
        got = {e for e in have if e[0] == 'optical_media_fingerprint'}
        if not got:
            return {**out, 'status': 'uncertain', 'needs_confirmation': True,
                    'message': 'The disc could not be fingerprinted. Confirm explicitly that this is the disc of the selected catalogue.'}
        if want & got:
            return {**out, 'status': 'match', 'needs_confirmation': True,
                    'message': f'The root listing of the disc in {mount} matches the catalogue "{out["name"]}" '
                               f'(label "{seen.get("label", "")}"). This is evidence, not proof of identity: confirm that this is the right disc. '
                               'Every file is still checked against the catalogue before it is preserved.'}
        return {**out, 'status': 'mismatch', 'needs_confirmation': False,
                'message': f'The disc in {mount} (label "{seen.get("label", "")}") does not match the catalogue "{out["name"]}": its root listing differs. '
                           'Insert the correct disc. Nothing was read.'}
    if seen.get('optical'):
        return {**out, 'status': 'mismatch', 'needs_confirmation': False,
                'message': f'{mount} is an optical drive but the catalogue "{out["name"]}" describes a different kind of volume.'}
    ident = {e for e in recorded if e[0] in VOLUME_KINDS + SERIAL_KINDS}
    if not ident:
        return {**out, 'status': 'uncertain', 'needs_confirmation': True,
                'message': 'The catalogue recorded no volume identity that can be compared with this drive. Confirm explicitly that this is the right drive; '
                           'every file is still checked against the catalogue before it is preserved.'}
    if ident & have:
        return {**out, 'status': 'match', 'needs_confirmation': False, 'message': f'The volume at {mount} carries the identity recorded in the catalogue.'}
    return {**out, 'status': 'mismatch', 'needs_confirmation': False,
            'message': f'The volume at {mount} is not the one recorded in the catalogue "{out["name"]}" (its volume identity differs). Nothing was read.'}


# ----------------------------------------------------------------------------------------------------------------------- exact paths
class Resolver:
    """Resolve a recorded historical path under a mount using EXACT recorded spellings (case-sensitive sources) with bounded caching."""

    def __init__(self, root, case_sensitive):
        self.root = str(root)
        self.cs = case_sensitive
        self.cache = {}

    def listing(self, directory):
        hit = self.cache.get(directory)
        if hit is None:
            names = os.listdir(rp.fs_path(directory))
            hit = (set(names), {} if self.cs else {n.casefold(): n for n in names})
            if len(self.cache) >= LISTING_CACHE:
                self.cache.pop(next(iter(self.cache)))
            self.cache[directory] = hit
        return hit

    def resolve(self, volume_path):
        """-> (absolute path, note).  Raises FileNotFoundError when the exact recorded path is absent."""
        cur = self.root
        note = ''
        for comp in [c for c in volume_path.split('/') if c]:
            exact, folded = self.listing(cur)
            if comp in exact:
                real = comp
            elif not self.cs and comp.casefold() in folded:
                real = folded[comp.casefold()]
                note = 'capitalisation differs from the catalogue'
            else:
                raise FileNotFoundError(errno.ENOENT, f'{comp} is not present in {cur}')
            cur = os.path.join(cur, real)
        return cur, note


class Reader:
    """File-like wrapper handed to Repository.ingest: honours cancellation, counts bytes and remembers read errors."""

    def __init__(self, path, run):
        self.path, self.run, self.error, self.bytes, self.f = path, run, None, 0, None
        self.name = os.path.basename(path)

    def open(self):
        try:
            self.f = open(rp.fs_path(self.path), 'rb')
        except OSError as exc:
            self.error = exc
            raise
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.f:
            self.f.close()

    def read(self, n):
        if self.run.cancel is not None and self.run.cancel.is_set():
            raise AcquisitionCancelled('Cancelled')
        try:
            b = self.f.read(n)
        except OSError as exc:
            self.error = exc
            raise
        self.bytes += len(b)
        self.run.tick(len(b))
        return b


# ----------------------------------------------------------------------------------------------------------------------- run
def set_status(repo, ids, status, detail='', run_id=None, attempts=0):
    """Record a non-preserved status.  The occurrence keeps the DC6C value (pending/failed); acq_status holds the detail."""
    now = rp.utc_now()
    occ = 'pending' if status in (PENDING, IN_PROGRESS) else 'failed'
    with repo.lock:
        repo.db.execute('BEGIN IMMEDIATE')
        try:
            for oid in ids:
                repo.db.execute('INSERT INTO acq_status(occurrence_id,status,code,attempts,detail,updated_utc,run_id) VALUES(?,?,?,?,?,?,?) '
                                'ON CONFLICT(occurrence_id) DO UPDATE SET status=excluded.status, code=excluded.code, attempts=acq_status.attempts+excluded.attempts, '
                                'detail=excluded.detail, updated_utc=excluded.updated_utc, run_id=excluded.run_id',
                                (oid, status, CODE.get(status, 2), attempts, detail[:500], now, run_id))
                repo.db.execute('UPDATE occurrence SET acquisition=?, acquisition_note=? WHERE occurrence_id=? AND content_id IS NULL',
                                (occ, f'{STATUS_TEXT[status]}: {detail}'[:500] if status not in (PENDING, IN_PROGRESS) else '', oid))
            bump(repo)
            repo.db.execute('COMMIT')
        except BaseException:
            repo.db.execute('ROLLBACK')
            raise


def defer(repo, occurrence_ids, note='Set aside by the owner') -> int:
    """Explicitly defer unresolved occurrences (they stay recorded and can be retried with RETRY_ALL)."""
    ids = [i for (i,) in repo.db.execute(
        f'SELECT occurrence_id FROM occurrence WHERE content_id IS NULL AND occurrence_id IN ({",".join("?" * len(occurrence_ids))})', list(occurrence_ids))] if occurrence_ids else []
    if ids:
        set_status(repo, ids, DEFERRED, note)
    return len(ids)


def defer_failures(repo, source_id, note='Set aside by the owner') -> int:
    ids = [i for (i,) in repo.db.execute(
        "SELECT a.occurrence_id FROM acq_status a JOIN occurrence o USING(occurrence_id) WHERE o.source_id=? AND o.content_id IS NULL AND a.code=2", (source_id,))]
    if ids:
        set_status(repo, ids, DEFERRED, note)
    return len(ids)


def is_transient(exc) -> bool:
    """Read errors worth a bounded retry: I/O and not-ready conditions, not permission/absence."""
    if isinstance(exc, (FileNotFoundError, PermissionError, IsADirectoryError, NotADirectoryError)):
        return False
    code = getattr(exc, 'winerror', None)
    if code in (21, 23, 55, 59, 121, 1117, 1167):       # not ready, CRC, network/device errors, semaphore timeout, I/O device, disconnected
        return True
    return getattr(exc, 'errno', None) in (errno.EIO, errno.EAGAIN, errno.ETIMEDOUT, errno.EBUSY, errno.EINTR)


def is_no_space(exc) -> bool:
    return getattr(exc, 'errno', None) == errno.ENOSPC or getattr(exc, 'winerror', None) in (39, 112)


class Run:
    """State of one acquisition attempt, shared with the reader for progress and cancellation."""

    def __init__(self, repo, source, progress, cancel, total):
        self.repo, self.cancel, self.progress = repo, cancel, progress
        self.t0 = time.monotonic()
        self.last = 0.0
        self.c = {'source': source, 'current': '', 'total': total, 'processed': 0, 'bytes': 0, 'logical_bytes': 0, 'new': 0, 'duplicate': 0, 'physical_bytes': 0,
                  'siblings': 0, 'failed': 0, 'deferred': 0, 'by_status': {}, 'elapsed': 0.0}

    def tick(self, nbytes=0, force=False):
        self.c['bytes'] += nbytes
        now = time.monotonic()
        if force or now - self.last >= 0.25:
            self.last = now
            self.c['elapsed'] = now - self.t0
            if self.progress:
                self.progress(dict(self.c))


def check_repository(repo, need_bytes=0):
    """The repository must be reachable and writable; returns the free bytes."""
    root = repo.root
    try:
        if not (root / rp.MARKER_NAME).is_file() or not (root / rp.DB_NAME).is_file():
            raise AcquireError(f'The repository at {root} is not available (its identity files are missing). Reconnect the drive or open it again.')
        info = json.loads((root / rp.MARKER_NAME).read_text(encoding='utf-8'))
        if info.get('repository_id') != repo.repository_id:
            raise AcquireError(f'The folder {root} now holds a different repository than the one that was opened.')
        staging = root / rp.STAGING_DIR
        staging.mkdir(exist_ok=True)
        probe = staging / f'.write-test-{os.getpid()}'
        probe.write_bytes(b'x')
        probe.unlink()
        free = shutil.disk_usage(rp.plain(root)).free
    except (OSError, ValueError) as exc:
        raise AcquireError(f'The repository at {root} is not accessible or not writable: {exc}') from exc
    return free


def acquire_source(repo, source_id, mount, project_ids, jbin, *, probe=None, confirmed=False, retry=RETRY_NONE, allow_partial=False,
                   accept_changed=False, progress=None, cancel=None, max_attempts=MAX_ATTEMPTS, sleep=time.sleep, workdir=None,
                   require_current_plan=True) -> dict:
    """Acquire the pending selected occurrences of one source from the medium at `mount`.

    Order of events: repository check -> current plan required -> media check (a different medium blocks; an optical disc or uncertain
    identity needs `confirmed`) -> work list from J -> capacity check -> file by file (exact path, metadata comparison against the
    catalogue, read + SHA-256 + copy through Repository.ingest, verified staged copy) -> run summary.  A failed file never invalidates
    files that were already committed.  Returns a summary dict; raises AcquireError when the run is blocked before anything is read."""
    project_ids = sorted(int(p) for p in project_ids)
    say = progress or (lambda c: None)
    free = check_repository(repo)
    if require_current_plan:
        st = stored_plan(repo, project_ids)
        if st is None or st['status'] != 'current':
            raise StalePlan('The acquisition plan is ' + ('missing' if st is None else 'outdated' if st['status'] == 'outdated' else 'for other projects') +
                            '. Recalculate the source priorities before acquiring.')
    media = check_media(repo, source_id, mount, probe)
    if media['status'] in ('mismatch', 'unavailable'):
        raise AcquireError(media['message'])
    if media['needs_confirmation'] and not confirmed:
        raise AcquireError('Confirmation required. ' + media['message'])
    src = _rows(repo, 'SELECT * FROM source WHERE source_id=?', (source_id,))[0]
    cls = source_class(src)

    own = workdir is None
    work = Path(tempfile.mkdtemp(prefix='dc6d-work-')) if own else Path(workdir)
    try:
        ensure_keys(repo, None, cancel)
        export_columns(repo, work, project_ids, None, cancel)
        run_j(jbin, work, 'work', source_id, int(retry))
        ids = list(_read_ints(work / 'work.bin'))
        sib = _read_ints(work / 'sib.bin')
        siblings: dict = {}
        for i in range(0, len(sib), 2):
            siblings.setdefault(int(sib[i]), []).append(int(sib[i + 1]))
    finally:
        if own:
            shutil.rmtree(work, ignore_errors=True)
    if not ids:
        return {'state': 'nothing-to-do', 'source_id': source_id, 'processed': 0, 'all_selected_preserved': _all_preserved(repo, source_id, project_ids),
                'message': 'Nothing is pending for this source.', 'media': media}

    # order: directory then name, which is how a disc or drive is read sequentially
    repo.db.execute('CREATE TEMP TABLE IF NOT EXISTS acq_work(occurrence_id INTEGER PRIMARY KEY)')
    repo.db.execute('DELETE FROM acq_work')
    repo.db.executemany('INSERT INTO acq_work VALUES(?)', [(i,) for i in ids])
    occ = _rows(repo, 'SELECT o.occurrence_id, o.volume_path, o.dir_path, o.file_name, o.catalogue_size, o.mtime_ns FROM occurrence o '
                      'JOIN acq_work w ON w.occurrence_id=o.occurrence_id WHERE o.content_id IS NULL ORDER BY o.dir_path, o.file_name, o.occurrence_id')
    repo.db.execute('DROP TABLE acq_work')
    need = sum(o['catalogue_size'] or 0 for o in occ)
    if need + SPACE_RESERVE > free and not allow_partial:
        raise AcquireError(f'The repository drive has {rp.plain(repo.root)} with {_human(free)} free but the pending files of this source add up to '
                           f'{_human(need)} (an upper bound: duplicates are stored once). Free space, choose a larger drive, or proceed knowing the run '
                           'will stop when space runs out.')

    run_id = repo.db.execute("INSERT INTO acq_run(source_id,started_utc,state,projects) VALUES(?,?,'running',?)",
                             (source_id, rp.utc_now(), json.dumps(project_ids))).lastrowid
    run = Run(repo, src['catalogue_label'] or src['catalogue_file'], say, cancel, len(occ))
    resolver = Resolver(mount, cls['case_sensitive'])
    state, stop_reason = 'completed', ''
    run.tick(force=True)
    try:
        for n, o in enumerate(occ):
            if cancel is not None and cancel.is_set():
                state = 'cancelled'
                break
            run.c['current'] = o['volume_path']
            run.tick(force=True)
            outcome = _acquire_one(repo, run, resolver, mount, o, siblings.get(o['occurrence_id'], []), run_id, accept_changed, max_attempts, sleep)
            if outcome in (UNAVAILABLE, 'no-space', 'repository'):
                state = 'stopped'
                stop_reason = {UNAVAILABLE: 'the source became unavailable', 'no-space': 'the repository drive is full',
                               'repository': 'the repository stopped accepting writes'}[outcome]
                break
            if outcome == 'cancelled':
                state = 'cancelled'
                break
            run.c['processed'] += 1
    except BaseException:
        _close_run(repo, run_id, 'aborted', run)
        raise
    run.tick(force=True)
    _close_run(repo, run_id, state, run)
    left = _all_preserved(repo, source_id, project_ids)
    summary = {'state': state, 'stop_reason': stop_reason, 'run_id': run_id, 'source_id': source_id, 'media': media, **run.c,
               'all_selected_preserved': left, 'remaining': _remaining(repo, source_id, project_ids)}
    return summary


def _human(n):
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if n < 1024 or unit == 'TiB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.2f} {unit}'
        n /= 1024


def _remaining(repo, source_id, project_ids):
    marks = ','.join('?' * len(project_ids))
    return dict(repo.db.execute(
        f"SELECT coalesce(a.status,'pending'), count(*) FROM occurrence o LEFT JOIN acq_status a USING(occurrence_id) WHERE o.source_id=? AND o.content_id IS NULL "
        f"AND o.occurrence_id IN (SELECT occurrence_id FROM membership WHERE decision='include' AND project_id IN ({marks})) GROUP BY 1", [source_id, *project_ids]).fetchall())


def _all_preserved(repo, source_id, project_ids) -> bool:
    return not _remaining(repo, source_id, project_ids)


def _close_run(repo, run_id, state, run):
    with repo.lock:
        repo.db.execute('UPDATE acq_run SET state=?, finished_utc=?, summary=? WHERE run_id=?', (state, rp.utc_now(), json.dumps(run.c), run_id))


def _count(run, status, n=1):
    run.c['by_status'][status] = run.c['by_status'].get(status, 0) + n
    if status in FAILURES:
        run.c['failed'] += n
    elif status == DEFERRED:
        run.c['deferred'] += n


def _acquire_one(repo, run, resolver, mount, o, sibling_ids, run_id, accept_changed, max_attempts, sleep):
    """One primary occurrence (and the siblings one verified read can serve).  Returns the outcome keyword."""
    oid = o['occurrence_id']
    try:
        path, note = resolver.resolve(o['volume_path'])
        st = os.lstat(rp.fs_path(path))
    except (FileNotFoundError, NotADirectoryError) as exc:
        if not _mount_ok(mount):
            return _fail(repo, run, oid, UNAVAILABLE, 'The source is no longer readable', run_id, stop=UNAVAILABLE)
        return _fail(repo, run, oid, MISSING, f'Not found at its recorded path ({exc.strerror or exc})', run_id)
    except OSError as exc:
        if not _mount_ok(mount):
            return _fail(repo, run, oid, UNAVAILABLE, 'The source is no longer readable', run_id, stop=UNAVAILABLE)
        return _fail(repo, run, oid, READ_FAILURE, f'Cannot examine the file: {exc}', run_id)
    if statmod.S_ISDIR(st.st_mode) or statmod.S_ISLNK(st.st_mode) or (getattr(st, 'st_file_attributes', 0) & 0x400):
        return _fail(repo, run, oid, CHANGED, 'The recorded file is now a folder or a link', run_id)
    diffs = []
    if o['catalogue_size'] is not None and st.st_size != o['catalogue_size']:
        diffs.append(f'size is {st.st_size}, the catalogue recorded {o["catalogue_size"]}')
    if o['mtime_ns'] is not None and abs(st.st_mtime_ns - o['mtime_ns']) > TIME_TOLERANCE_NS:
        diffs.append('modification time differs from the catalogue')
    if diffs and not accept_changed:
        return _fail(repo, run, oid, CHANGED, '; '.join(diffs) + ' - not associated with the historical occurrence', run_id)
    # siblings: other snapshots of the same recorded volume, same exact path, identical recorded size and time, verified here
    linked = []
    for sid in sibling_ids:
        r = repo.db.execute('SELECT volume_path, catalogue_size, mtime_ns, content_id FROM occurrence WHERE occurrence_id=?', (sid,)).fetchone()
        if r and r[3] is None and r[0] == o['volume_path'] and r[1] == st.st_size and r[2] == st.st_mtime_ns and not diffs:
            linked.append(sid)
    ids = [oid, *linked]
    try:
        free = shutil.disk_usage(rp.plain(repo.root)).free
    except OSError:
        free = None
    if free is not None and st.st_size + SPACE_RESERVE > free:
        return _fail(repo, run, oid, WRITE_FAILURE, f'Not enough space in the repository: {st.st_size:,} bytes needed, {free:,} free', run_id, stop='no-space', others=linked)
    set_status(repo, ids, IN_PROGRESS, '', run_id)
    attempt = 0
    while True:
        attempt += 1
        reader = Reader(path, run)
        try:
            res = repo.ingest(reader, occurrence_ids=ids, name=o['file_name'],
                              expect_size=st.st_size, verify_stage=True)
        except AcquisitionCancelled:
            set_status(repo, ids, PENDING, 'cancelled; will be read again', run_id)
            return 'cancelled'
        except rp.VerificationFailure as exc:
            if reader.bytes != st.st_size:
                return _fail(repo, run, oid, CHANGED, f'The file changed while it was being read ({exc})', run_id, others=linked)
            return _fail(repo, run, oid, VERIFY_FAILURE, str(exc), run_id, others=linked)
        except OSError as exc:
            if reader.error is exc:
                if not _mount_ok(mount):
                    return _fail(repo, run, oid, UNAVAILABLE, 'The source is no longer readable', run_id, stop=UNAVAILABLE, others=linked)
                if isinstance(exc, FileNotFoundError):
                    return _fail(repo, run, oid, MISSING, f'The file disappeared ({exc})', run_id, others=linked)
                if is_transient(exc) and attempt < max_attempts:
                    sleep(BACKOFF * attempt)
                    continue
                return _fail(repo, run, oid, READ_FAILURE, f'{exc} (after {attempt} attempt(s))', run_id, others=linked, attempts=attempt)
            if is_no_space(exc):
                return _fail(repo, run, oid, WRITE_FAILURE, 'Not enough space in the repository', run_id, stop='no-space', others=linked)
            return _fail(repo, run, oid, WRITE_FAILURE, f'{exc}', run_id, others=linked)
        except (rp.RepositoryError, Exception) as exc:  # noqa: BLE001 - never lets one file stop a run silently
            return _fail(repo, run, oid, WRITE_FAILURE, f'{type(exc).__name__}: {exc}', run_id, others=linked, stop='repository' if _repo_broken(repo) else None)
        break
    run.c['logical_bytes'] += st.st_size * (1 + len(linked))
    if res.created:
        run.c['new'] += 1
        run.c['physical_bytes'] += res.size
        _count(run, NEW)
    else:
        run.c['duplicate'] += 1
        _count(run, DUPLICATE)
    if linked:
        run.c['siblings'] += len(linked)
        run.c['duplicate'] += len(linked)
        _count(run, DUPLICATE, len(linked))
    return 'ok'


def _fail(repo, run, oid, status, detail, run_id, stop=None, others=(), attempts=1):
    for x in others:                                  # siblings were never read: they simply stay pending
        set_status(repo, [x], PENDING, '', run_id)
    set_status(repo, [oid], status, detail, run_id, attempts)
    _count(run, status)
    return stop or status


def _mount_ok(mount) -> bool:
    try:
        os.listdir(rp.fs_path(mount))
        return True
    except OSError:
        return False


def _repo_broken(repo) -> bool:
    try:
        check_repository(repo)
        return False
    except AcquireError:
        return True


def verified_summary(repo) -> dict:
    """Verified measurements (never estimates) for the whole repository."""
    q = lambda sql: repo.db.execute(sql).fetchone()
    return {'content_items': q("SELECT count(*) FROM content WHERE status='preserved'")[0],
            'physical_bytes': q("SELECT coalesce(sum(size),0) FROM content WHERE status='preserved'")[0],
            'preserved_occurrences': q('SELECT count(*) FROM occurrence WHERE content_id IS NOT NULL')[0],
            'logical_bytes': q('SELECT coalesce(sum(catalogue_size),0) FROM occurrence WHERE content_id IS NOT NULL')[0],
            'verified_duplicate_links':
            q('SELECT coalesce(sum(n-1),0) FROM (SELECT count(*) AS n FROM occurrence WHERE content_id IS NOT NULL GROUP BY content_id HAVING n>1)')[0]}


def recover_for_continuation(repo) -> dict:
    """Safe continuation after an interrupted run: finish or abort journalled operations, then make occurrences left 'in progress' pending."""
    outcomes = repo.recover_interrupted()
    with repo.lock:
        n = repo.db.execute("UPDATE acq_status SET status='pending', code=0, detail='interrupted; will be read again' WHERE status='in_progress'").rowcount
        repo.db.execute("UPDATE acq_run SET state='interrupted', finished_utc=? WHERE state='running'", (rp.utc_now(),))
        if n or outcomes:
            bump(repo)
    return {'operations': outcomes, 'reset_in_progress': n}
