"""Separate metadata-only active inventory. No archive imports or content reads.

Library API deliberately requires explicit volume/mount registration. There is no
automatic hardware reconciliation and no production-scanning CLI.
"""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import uuid
from datetime import datetime, timedelta, timezone

SCHEMA_VERSION = 2
SCANNER_VERSION = 'stage2.2'


class ScanCancelled(Exception):
    """Cooperative cancellation; distinct from filesystem EINTR failures."""


def uid():
    return str(uuid.uuid4())


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))


def active_header(filename):
    with Path(filename).open('rb') as stream:
        header = stream.read(100)
    if header[:16] != b'SQLite format 3\x00' or int.from_bytes(header[68:72],'big') != 1145263666:
        raise ValueError('not an active inventory database')


@contextlib.contextmanager
def scanner_lease(filename):
    """OS-released cooperative lock across checkpoint gaps and process crashes."""
    descriptor = os.open(str(filename)+'.scanner-lock',os.O_CREAT|os.O_RDWR,0o600)
    with os.fdopen(descriptor,'r+b') as lock:
        lock.seek(0,os.SEEK_END)
        if not lock.tell():
            lock.write(b'0'); lock.flush()
        lock.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('scanner or recovery is active') from exc
        try:
            yield
        finally:
            lock.seek(0)
            if os.name=='nt':
                msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(lock,fcntl.LOCK_UN)


def absence_verified(rel, coverage, *, case_sensitive=True):
    """Coverage maps normalized paths to (outcome, reason). No ancestor inference."""
    key = (lambda p:p) if case_sensitive else str.casefold
    parts = rel.split('/')
    if not parts or any(p in ('','.','..') for p in parts):
        return False
    prefixes = ['']+['/'.join(parts[:i]) for i in range(1,len(parts)+1)]
    if any(coverage.get(key(p),('', ''))[0] in ('inaccessible','skipped') for p in prefixes):
        return False
    for index,prefix in enumerate(prefixes[1:],1):
        outcome,reason = coverage.get(key(prefix),('', ''))
        if outcome!='disappeared':
            continue
        parent = prefixes[index-1]
        if coverage.get(key(parent),('', ''))[0]!='complete':
            continue
        try:
            proof=json.loads(reason)
        except (ValueError,TypeError):
            continue
        if not isinstance(proof,dict) or set(proof)!={'evidence','parent','name'}:
            continue
        # Permit case-only spelling differences under the explicit casefold policy.
        if (proof['evidence']=='absent-entry-v2'
                and isinstance(proof['parent'],str) and isinstance(proof['name'],str)
                and key(proof['parent'])==key(parent)
                and key(proof['name'])==key(parts[index-1])):
            return True
    return False


# Every durable entity has source provenance. Observation/coverage composite keys
# are scoped by globally unique scan IDs. All history tables are append-only.
SCHEMA = """
CREATE TABLE inventory(inventory_id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL,
 created_at TEXT NOT NULL, synthetic INTEGER NOT NULL CHECK(synthetic IN (0,1)));
CREATE TABLE computer(computer_id TEXT PRIMARY KEY, inventory_id TEXT NOT NULL REFERENCES inventory,
 name TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE drive(drive_id TEXT PRIMARY KEY, inventory_id TEXT NOT NULL REFERENCES inventory,
 label TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('physical','virtual','unknown')), created_at TEXT NOT NULL);
CREATE TABLE drive_evidence(evidence_id TEXT PRIMARY KEY, drive_id TEXT NOT NULL REFERENCES drive,
 kind TEXT NOT NULL, value TEXT NOT NULL, issuer TEXT NOT NULL, observed_at TEXT NOT NULL);
CREATE TABLE volume(volume_id TEXT PRIMARY KEY, inventory_id TEXT NOT NULL REFERENCES inventory,
 filesystem TEXT, case_sensitive INTEGER NOT NULL CHECK(case_sensitive IN (0,1)),
 normalization TEXT NOT NULL CHECK(normalization='none'), created_at TEXT NOT NULL);
CREATE TABLE volume_evidence(evidence_id TEXT PRIMARY KEY, volume_id TEXT NOT NULL REFERENCES volume,
 kind TEXT NOT NULL, value TEXT NOT NULL, issuer TEXT NOT NULL, observed_at TEXT NOT NULL);
CREATE TABLE volume_extent(extent_id TEXT PRIMARY KEY, volume_id TEXT NOT NULL REFERENCES volume,
 drive_id TEXT NOT NULL REFERENCES drive, byte_offset INTEGER CHECK(byte_offset>=0),
 byte_length INTEGER CHECK(byte_length>=0), valid_from TEXT NOT NULL, valid_to TEXT);
CREATE TABLE mount(mount_id TEXT PRIMARY KEY, volume_id TEXT NOT NULL REFERENCES volume,
 computer_id TEXT NOT NULL REFERENCES computer, path TEXT NOT NULL, valid_from TEXT NOT NULL, valid_to TEXT);
CREATE TABLE scan_scope(scope_id TEXT PRIMARY KEY, volume_id TEXT NOT NULL REFERENCES volume,
 relative_root TEXT NOT NULL, policy TEXT NOT NULL, exclusions TEXT NOT NULL);
CREATE TABLE scan(scan_id TEXT PRIMARY KEY, inventory_id TEXT NOT NULL REFERENCES inventory,
 volume_id TEXT NOT NULL REFERENCES volume, mount_id TEXT NOT NULL REFERENCES mount,
 scope_id TEXT NOT NULL REFERENCES scan_scope, parent_scan_id TEXT REFERENCES scan,
 mode TEXT NOT NULL CHECK(mode IN ('initial','refresh')), started_at TEXT NOT NULL, ended_at TEXT,
 status TEXT NOT NULL CHECK(status IN ('running','completed','partial','cancelled','failed')),
 scanner_version TEXT NOT NULL, counts TEXT NOT NULL);
CREATE TABLE file_identity(file_id TEXT PRIMARY KEY, volume_id TEXT NOT NULL REFERENCES volume,
 created_scan_id TEXT NOT NULL REFERENCES scan);
CREATE TABLE file_identity_evidence(evidence_id TEXT PRIMARY KEY, file_id TEXT NOT NULL REFERENCES file_identity,
 scan_id TEXT NOT NULL REFERENCES scan, native_id TEXT NOT NULL, birth_ns INTEGER);
CREATE TABLE path(path_id TEXT PRIMARY KEY, volume_id TEXT NOT NULL REFERENCES volume,
 relative_path TEXT NOT NULL, lookup_key TEXT NOT NULL, UNIQUE(volume_id,lookup_key));
CREATE TABLE file_version(version_id TEXT PRIMARY KEY, file_id TEXT NOT NULL REFERENCES file_identity,
 size INTEGER NOT NULL CHECK(size>=0), mtime_ns INTEGER NOT NULL, birth_ns INTEGER,
 attributes INTEGER NOT NULL, mode INTEGER NOT NULL, scan_id TEXT NOT NULL REFERENCES scan);
CREATE TABLE observation(scan_id TEXT NOT NULL REFERENCES scan, path_id TEXT NOT NULL REFERENCES path,
 file_id TEXT NOT NULL REFERENCES file_identity, version_id TEXT NOT NULL REFERENCES file_version,
 state TEXT NOT NULL CHECK(state IN ('new','changed','unchanged','missing','unknown')),
 observed_at TEXT NOT NULL, spelling TEXT NOT NULL, PRIMARY KEY(scan_id,path_id));
CREATE TABLE scan_error(error_id TEXT PRIMARY KEY, scan_id TEXT NOT NULL REFERENCES scan,
 relative_path TEXT NOT NULL, operation TEXT NOT NULL, code TEXT, message TEXT NOT NULL,
 coverage_impact TEXT NOT NULL);
CREATE TABLE scan_coverage(scan_id TEXT NOT NULL REFERENCES scan, relative_path TEXT NOT NULL,
 outcome TEXT NOT NULL CHECK(outcome IN ('complete','inaccessible','disappeared','skipped')),
 reason TEXT NOT NULL, PRIMARY KEY(scan_id,relative_path));
CREATE TABLE entity_revision(revision_id TEXT PRIMARY KEY, entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL,
 parent_revision_id TEXT REFERENCES entity_revision, inventory_id TEXT NOT NULL REFERENCES inventory,
 fields TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE legacy_scan_link(source_catalogue_id TEXT NOT NULL, legacy_scan_id TEXT NOT NULL,
 scan_id TEXT NOT NULL REFERENCES scan, drive_id TEXT REFERENCES drive,
 PRIMARY KEY(source_catalogue_id,legacy_scan_id));
CREATE TABLE merge_batch(batch_id TEXT PRIMARY KEY, source_inventory_id TEXT NOT NULL REFERENCES inventory,
 manifest_hash TEXT NOT NULL, schema_version INTEGER NOT NULL, status TEXT NOT NULL,
 UNIQUE(source_inventory_id,manifest_hash));
CREATE TABLE merge_conflict(conflict_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES merge_batch,
 entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL, local_payload TEXT NOT NULL,
 imported_payload TEXT NOT NULL, reason TEXT NOT NULL, resolution TEXT);
CREATE TABLE current_file(scope_id TEXT NOT NULL REFERENCES scan_scope, path_id TEXT NOT NULL REFERENCES path,
 scan_id TEXT NOT NULL, file_id TEXT NOT NULL, version_id TEXT NOT NULL,
 state TEXT NOT NULL, PRIMARY KEY(scope_id,path_id),
 FOREIGN KEY(scan_id,path_id) REFERENCES observation(scan_id,path_id));
CREATE INDEX scan_volume ON scan(volume_id,started_at);
CREATE INDEX observation_file ON observation(file_id,scan_id);
CREATE INDEX observation_state ON observation(scan_id,state);
CREATE INDEX version_file ON file_version(file_id);
CREATE INDEX version_size ON file_version(size);
CREATE INDEX path_name ON path(lookup_key);
CREATE INDEX errors_scan ON scan_error(scan_id);
CREATE INDEX evidence_file_scan ON file_identity_evidence(file_id,scan_id);
"""

HISTORY = ('inventory', 'computer', 'drive', 'drive_evidence', 'volume',
           'volume_evidence', 'volume_extent', 'mount', 'scan_scope', 'file_identity',
           'file_identity_evidence', 'path', 'file_version', 'observation',
           'scan_error', 'scan_coverage', 'entity_revision', 'legacy_scan_link')
EXPORT_TABLES = ('inventory', 'computer', 'drive', 'drive_evidence', 'volume',
                 'volume_evidence', 'volume_extent', 'mount', 'scan_scope', 'scan',
                 'file_identity', 'file_identity_evidence', 'path', 'file_version',
                 'observation', 'scan_error', 'scan_coverage', 'entity_revision', 'legacy_scan_link')


def install_guards(db):
    for table in HISTORY:
        for action in ('UPDATE', 'DELETE'):
            db.execute(f"CREATE TRIGGER immutable_{table}_{action} BEFORE {action} ON {table} "
                       "BEGIN SELECT RAISE(ABORT,'immutable history'); END")
    db.executescript("""
    CREATE TRIGGER scan_final_update BEFORE UPDATE ON scan WHEN OLD.status!='running'
    BEGIN SELECT RAISE(ABORT,'final scan is immutable'); END;
    CREATE TRIGGER scan_no_delete BEFORE DELETE ON scan
    BEGIN SELECT RAISE(ABORT,'immutable scan'); END;
    CREATE TRIGGER scan_links BEFORE INSERT ON scan BEGIN
      SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM mount m JOIN scan_scope s
      ON s.volume_id=m.volume_id WHERE m.mount_id=NEW.mount_id AND s.scope_id=NEW.scope_id
      AND m.volume_id=NEW.volume_id) THEN RAISE(ABORT,'scan volume mismatch') END;
      SELECT CASE WHEN NEW.parent_scan_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM scan p
      WHERE p.scan_id=NEW.parent_scan_id AND p.status='completed' AND p.scope_id=NEW.scope_id
      AND p.volume_id=NEW.volume_id) THEN RAISE(ABORT,'invalid baseline') END;
    END;
    CREATE TRIGGER observation_links BEFORE INSERT ON observation BEGIN
      SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM scan s JOIN path p ON p.volume_id=s.volume_id
      JOIN file_identity f ON f.volume_id=s.volume_id JOIN file_version v ON v.file_id=f.file_id
      WHERE s.scan_id=NEW.scan_id AND p.path_id=NEW.path_id AND f.file_id=NEW.file_id
      AND v.version_id=NEW.version_id) THEN RAISE(ABORT,'observation identity mismatch') END;
    END;
    """)


class Inventory:
    def __init__(self, filename):
        self.filename = Path(filename).resolve(strict=True)
        # Reject archive files before SQLite can touch their WAL/SHM. The
        # application ID is checkpointed when a new active DB is created.
        active_header(self.filename)
        # mode=rw prevents accidentally creating an empty DB or opening an archive
        self.db = sqlite3.connect(self.filename.as_uri() + '?mode=rw', uri=True, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('PRAGMA busy_timeout=10000')
        try:
            row = self.db.execute('SELECT * FROM inventory ORDER BY created_at,inventory_id LIMIT 1').fetchone()
            if not row or row['schema_version'] != SCHEMA_VERSION:
                raise ValueError('unsupported active inventory schema')
            # Persisted owner is separate from imported inventory rows.
            if self.db.execute('PRAGMA application_id').fetchone()[0] != 1145263666:
                raise ValueError('not an active inventory')
            self.inventory_id = self.db.execute('SELECT inventory_id FROM local_owner').fetchone()[0]
        except Exception:
            self.db.close()
            raise

    @classmethod
    def create(cls, filename, *, synthetic=False):
        filename = Path(filename).resolve()
        # Exclusive creation; never replace any existing file.
        with filename.open('xb'):
            pass
        db = sqlite3.connect(filename)
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript(SCHEMA)
            db.execute('CREATE TABLE local_owner(inventory_id TEXT PRIMARY KEY REFERENCES inventory)')
            owner = uid()
            db.execute('INSERT INTO inventory VALUES(?,?,?,?)', (owner, SCHEMA_VERSION, now(), int(synthetic)))
            db.execute('INSERT INTO local_owner VALUES(?)', (owner,))
            db.execute('PRAGMA application_id=1145263666')
            db.commit()
            install_guards(db)
            db.commit()
        finally:
            db.close()
        return cls(filename)

    def close(self):
        self.db.close()

    def new_drive(self, label, *, kind='unknown', evidence=()):
        drive = uid()
        with self.db:
            self.db.execute('INSERT INTO drive VALUES(?,?,?,?,?)',(drive,self.inventory_id,label,kind,now()))
            for evidence_kind,value,issuer in evidence:
                self.db.execute('INSERT INTO drive_evidence VALUES(?,?,?,?,?,?)',
                                (uid(),drive,evidence_kind,value,issuer,now()))
        return drive

    def revise(self, entity_kind, entity_id, fields, *, parent_revision_id=None):
        """Append descriptive edits; base identity evidence remains immutable."""
        allowed = {'computer':{'name'}, 'drive':{'label'}, 'volume':{'label'}}
        if entity_kind not in allowed or not fields or set(fields)-allowed[entity_kind]:
            raise ValueError('unsupported descriptive edit')
        if not self.db.execute(f'SELECT 1 FROM {entity_kind} WHERE {entity_kind}_id=?',(entity_id,)).fetchone():
            raise ValueError('unknown entity')
        if parent_revision_id:
            parent = self.db.execute('SELECT entity_kind,entity_id FROM entity_revision WHERE revision_id=?',
                                     (parent_revision_id,)).fetchone()
            if not parent or tuple(parent)!=(entity_kind,entity_id):
                raise ValueError('revision parent belongs to a different entity')
        revision = uid()
        with self.db:
            self.db.execute('INSERT INTO entity_revision VALUES(?,?,?,?,?,?,?)',
                (revision,entity_kind,entity_id,parent_revision_id,self.inventory_id,canonical(fields),now()))
        return revision

    def register(self, computer_name, mount_path, *, case_sensitive=True, filesystem=None,
                 computer_id=None, volume_id=None, drive_ids=None, evidence=()):
        """Explicit owner assertion. Missing IDs create new entities, never deduplicate evidence.

        Reuse computer/volume/drive UUIDs only after owner reconciliation. Evidence
        tuples are (kind,value,issuer) and refer to the registered volume.
        """
        with self.db:
            if computer_id is None:
                computer_id = uid()
                self.db.execute('INSERT INTO computer VALUES(?,?,?,?)', (computer_id,self.inventory_id,computer_name,now()))
            if volume_id is None:
                volume_id = uid()
                self.db.execute('INSERT INTO volume VALUES(?,?,?,?,?,?)',
                                (volume_id,self.inventory_id,filesystem,int(case_sensitive),'none',now()))
            if drive_ids is None:
                drive_ids = [uid()]
                self.db.execute('INSERT INTO drive VALUES(?,?,?,?,?)',
                                (drive_ids[0],self.inventory_id,'owner registered','unknown',now()))
            for drive in drive_ids:
                self.db.execute('INSERT INTO volume_extent VALUES(?,?,?,?,?,?,?)',
                                (uid(),volume_id,drive,None,None,now(),None))
            for kind,value,issuer in evidence:
                self.db.execute('INSERT INTO volume_evidence VALUES(?,?,?,?,?,?)',
                                (uid(),volume_id,kind,value,issuer,now()))
            mount = uid()
            self.db.execute('INSERT INTO mount VALUES(?,?,?,?,?,?)',
                            (mount,volume_id,computer_id,str(Path(mount_path).absolute()),now(),None))
        return computer_id, volume_id, mount

    def scope(self, volume_id, relative_root='', *, exclusions=()):
        root = Path(relative_root)
        if root.is_absolute() or '..' in root.parts or root.drive:
            raise ValueError('scope must be relative without parent components')
        payload = canonical(sorted(str(Path(p).absolute()) for p in exclusions))
        rel = root.as_posix() if relative_root else ''
        policy = 'metadata-v2;absence-witness;no-follow;no-unicode-normalization;full-observations'
        row = self.db.execute('SELECT scope_id FROM scan_scope WHERE volume_id=? AND relative_root=? '
                              'AND policy=? AND exclusions=?',(volume_id,rel,policy,payload)).fetchone()
        if row:
            return row[0]
        scope = uid()
        with self.db:
            self.db.execute('INSERT INTO scan_scope VALUES(?,?,?,?,?)',(scope,volume_id,rel,policy,payload))
        return scope

    def recover(self):
        """Explicit recovery when no scanner is running; never promote a baseline."""
        with scanner_lease(self.filename), self.db:
            self.db.execute('BEGIN IMMEDIATE')
            for row in self.db.execute("SELECT scan_id FROM scan WHERE status='running'").fetchall():
                counts = dict(self.db.execute('SELECT state,count(*) FROM observation WHERE scan_id=? GROUP BY state',(row[0],)))
                self.db.execute("UPDATE scan SET status='failed',ended_at=?,counts=? WHERE scan_id=?",(now(),canonical(counts),row[0]))

    def rebuild_current(self, scope_id):
        """Reconstruct last-known state from finalized local history only."""
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if self.db.execute("SELECT 1 FROM scan WHERE status='running'").fetchone():
                raise ValueError('running scan exists')
            scope = self.db.execute('SELECT v.case_sensitive FROM scan_scope s JOIN volume v USING(volume_id) WHERE scope_id=?',(scope_id,)).fetchone()
            if not scope:
                raise ValueError('unknown scope')
            key = (lambda p:p) if scope[0] else str.casefold
            missing = self.db.execute("SELECT o.scan_id,o.spelling FROM observation o JOIN scan s USING(scan_id) "
                "WHERE s.scope_id=? AND s.inventory_id=? AND s.status IN ('completed','partial') AND o.state='missing'",
                (scope_id,self.inventory_id)).fetchall()
            coverage = {}
            for row in missing:
                if row['scan_id'] not in coverage:
                    coverage[row['scan_id']]={key(r['relative_path']):(r['outcome'],r['reason']) for r in self.db.execute(
                        'SELECT * FROM scan_coverage WHERE scan_id=?',(row['scan_id'],))}
                if not absence_verified(row['spelling'],coverage[row['scan_id']],case_sensitive=scope[0]):
                    raise ValueError('unverified missing history; cache rebuild refused')
            self.db.execute('DELETE FROM current_file WHERE scope_id=?',(scope_id,))
            for row in self.db.execute("SELECT scan_id FROM scan WHERE scope_id=? AND inventory_id=? "
                                       "AND status IN ('completed','partial') ORDER BY rowid",
                                       (scope_id,self.inventory_id)).fetchall():
                self.db.execute('INSERT OR REPLACE INTO current_file SELECT ?,path_id,scan_id,file_id,version_id,state '
                                'FROM observation WHERE scan_id=?',(scope_id,row[0]))

    def scan(self, mount_id, scope_id, *, cancel=lambda: False, fault=None, enumeration_backend='legacy'):
        if enumeration_backend not in ('legacy', 'win32-batch'):
            raise ValueError('unknown enumeration backend')
        with scanner_lease(self.filename):
            return Scanner(self, mount_id, scope_id, cancel, fault, enumeration_backend).run()

    def merge_synthetic(self, source_filename):
        """Atomic synthetic-only import. Returns batch ID; conflicts quarantine all rows.

        A read-only SQLite backup pins a consistent source snapshot in memory.
        No supplied SQL, triggers or views are executed in the destination.
        Current caches are local scan caches, deliberately not merged.
        """
        if self.db.execute('SELECT count(*) FROM inventory WHERE synthetic!=1').fetchone()[0]:
            raise ValueError('Stage 2 merge requires synthetic target')
        source_path = Path(source_filename).resolve(strict=True)
        active_header(source_path)
        # Creation-time synthetic marker is checkpointed in the main file.
        # Gate access without creating or touching any source WAL/SHM first.
        gate = sqlite3.connect(source_path.as_uri()+'?mode=ro&immutable=1',uri=True)
        try:
            gate.execute('PRAGMA trusted_schema=OFF')
            owners = gate.execute('SELECT synthetic FROM inventory JOIN local_owner USING(inventory_id)').fetchall()
            if owners != [(1,)]:
                raise ValueError('Stage 2 merge requires synthetic source')
        finally:
            gate.close()
        source = sqlite3.connect(source_path.as_uri()+'?mode=ro',uri=True)
        snapshot = sqlite3.connect(':memory:')
        try:
            source.execute('PRAGMA trusted_schema=OFF')
            source.backup(snapshot)
        finally:
            source.close()
        try:
            snapshot.row_factory = sqlite3.Row
            snapshot.execute('PRAGMA trusted_schema=OFF')
            if snapshot.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('source integrity failure')
            data = {}
            for table in EXPORT_TABLES:
                kind = snapshot.execute('SELECT type FROM sqlite_master WHERE name=?',(table,)).fetchone()
                if not kind or kind[0] != 'table':
                    raise ValueError('source relation is not a table')
                columns = [r[1] for r in self.db.execute(f'PRAGMA table_info({table})')]
                if columns != [r[1] for r in snapshot.execute(f'PRAGMA table_info({table})')]:
                    raise ValueError('schema columns differ')
                data[table] = sorted((dict(r) for r in snapshot.execute(f'SELECT * FROM {table}')),key=canonical)
            owner = snapshot.execute('SELECT inventory_id FROM local_owner').fetchone()[0]
            validate_export(data)
            if owner not in {r['inventory_id'] for r in data['inventory']}:
                raise ValueError('missing source owner')
        finally:
            snapshot.close()
        manifest = hashlib.sha256(canonical(data).encode('utf-8')).hexdigest()
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if self.db.execute("SELECT 1 FROM scan WHERE status='running'").fetchone():
                raise ValueError('cannot merge during a running scan')
            prior = self.db.execute('SELECT batch_id FROM merge_batch WHERE source_inventory_id=? AND manifest_hash=?',
                                    (owner,manifest)).fetchone()
            if prior:
                return prior[0]
            conflicts = []
            inserts = []
            for table,rows in data.items():
                pk = [r[1] for r in sorted(self.db.execute(f'PRAGMA table_info({table})'),key=lambda r:r[5]) if r[5]]
                for row in rows:
                    local = self.db.execute(f'SELECT * FROM {table} WHERE '+ ' AND '.join(k+'=?' for k in pk),
                                            tuple(row[k] for k in pk)).fetchone()
                    if local is not None:
                        if dict(local) != row:
                            conflicts.append((table,canonical([row[k] for k in pk]),canonical(dict(local)),canonical(row),'UUID/payload conflict'))
                        continue
                    if table == 'path':
                        local = self.db.execute('SELECT * FROM path WHERE volume_id=? AND lookup_key=?',
                                                (row['volume_id'],row['lookup_key'])).fetchone()
                    elif table == 'entity_revision':
                        local = self.db.execute('SELECT * FROM entity_revision WHERE entity_kind=? AND entity_id=? '
                            'AND parent_revision_id IS ?',(row['entity_kind'],row['entity_id'],row['parent_revision_id'])).fetchone()
                    if local is not None:
                        conflicts.append((table,canonical([row[k] for k in pk]),canonical(dict(local)),canonical(row),'unique key or concurrent revision conflict'))
                    else:
                        inserts.append((table,row))
            batch = uid()
            # Batch provenance may be recorded even if all source rows are quarantined.
            if not self.db.execute('SELECT 1 FROM inventory WHERE inventory_id=?',(owner,)).fetchone():
                row = next(r for r in data['inventory'] if r['inventory_id']==owner)
                insert_row(self.db,'inventory',row)
            self.db.execute('INSERT INTO merge_batch VALUES(?,?,?,?,?)',
                            (batch,owner,manifest,SCHEMA_VERSION,'conflict' if conflicts else 'completed'))
            if conflicts:
                for table,key,local,incoming,reason in conflicts:
                    self.db.execute('INSERT INTO merge_conflict VALUES(?,?,?,?,?,?,?,?)',
                                    (uid(),batch,table,key,local,incoming,reason,None))
            else:
                self.db.execute('PRAGMA defer_foreign_keys=ON')
                # Completed parents precede children; source rows already validated.
                ordered = [(t,r) for t,r in inserts if t!='scan']
                scans = [r for t,r in inserts if t=='scan']
                scan_order = ordered_scans(scans)
                # Scan references mount/scope; file rows reference scans.
                split = next((i for i,(t,r) in enumerate(ordered) if t=='file_identity'),len(ordered))
                ordered[split:split] = [('scan',r) for r in scan_order]
                for table,row in ordered:
                    if table=='inventory' and row['inventory_id']==owner:
                        continue
                    insert_row(self.db,table,row)
                if self.db.execute('PRAGMA foreign_key_check').fetchone():
                    raise ValueError('combined inventory foreign key failure')
            return batch


def insert_row(db, table, row):
    db.execute(f'INSERT INTO {table} ('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',tuple(row.values()))


def ordered_scans(rows):
    pending = {r['scan_id']:r for r in rows}
    result = []
    while pending:
        ready = [r for r in pending.values() if r['parent_scan_id'] not in pending]
        if not ready:
            raise ValueError('scan parent cycle')
        for row in ready:
            result.append(row)
            del pending[row['scan_id']]
    return result


def validate_export(data):
    if not data['inventory'] or any(r['schema_version']!=SCHEMA_VERSION or r['synthetic']!=1 for r in data['inventory']):
        raise ValueError('only matching-schema synthetic inventories accepted')
    for table,rows in data.items():
        for row in rows:
            for key,value in row.items():
                if key.endswith('_id') and key not in ('legacy_scan_id','native_id') and value is not None:
                    try:
                        if str(uuid.UUID(value)) != value:
                            raise ValueError('noncanonical UUID')
                    except (ValueError,AttributeError) as exc:
                        raise ValueError(f'invalid UUID in {table}.{key}') from exc
    for scan in data['scan']:
        if scan['status']=='running' or scan['ended_at'] is None:
            raise ValueError('unfinished source scan')
        counts = {}
        for row in data['observation']:
            if row['scan_id']==scan['scan_id']:
                counts[row['state']] = counts.get(row['state'],0)+1
        if counts != json.loads(scan['counts']):
            raise ValueError('scan count mismatch')
        if scan['status']=='completed':
            coverage={r['relative_path']:r['outcome'] for r in data['scan_coverage'] if r['scan_id']==scan['scan_id']}
            if coverage.get('')!='complete' or 'inaccessible' in coverage.values() or any(
                    r['scan_id']==scan['scan_id'] and r['coverage_impact']=='unknown' for r in data['scan_error']):
                raise ValueError('completed source has incomplete coverage')
    for scope in data['scan_scope']:
        relative = Path(scope['relative_root'])
        if relative.is_absolute() or relative.drive or '..' in relative.parts:
            raise ValueError('invalid source scope')
        if not isinstance(json.loads(scope['exclusions']),list):
            raise ValueError('invalid exclusions')
    # Rebuild only our known schema in memory; source schema cannot weaken checks.
    check = sqlite3.connect(':memory:')
    try:
        check.execute('PRAGMA foreign_keys=ON')
        check.executescript(SCHEMA)
        install_guards(check)
        check.execute('BEGIN')
        check.execute('PRAGMA defer_foreign_keys=ON')
        for table in EXPORT_TABLES:
            rows = ordered_scans(data[table]) if table=='scan' else data[table]
            for row in rows:
                insert_row(check,table,row)
        if check.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('source foreign key failure')
        check.commit()
        for row in check.execute('SELECT f.volume_id,s.volume_id FROM file_identity f JOIN scan s ON s.scan_id=f.created_scan_id'):
            if row[0]!=row[1]:
                raise ValueError('file creation volume mismatch')
        for row in check.execute('SELECT v.file_id,f.volume_id,s.volume_id FROM file_version v '
                                'JOIN file_identity f USING(file_id) JOIN scan s ON s.scan_id=v.scan_id'):
            if row[1]!=row[2]:
                raise ValueError('version volume mismatch')
        for row in check.execute('SELECT f.volume_id,s.volume_id FROM file_identity_evidence e '
                                'JOIN file_identity f USING(file_id) JOIN scan s USING(scan_id)'):
            if row[0]!=row[1]:
                raise ValueError('evidence volume mismatch')
        for row in check.execute('SELECT p.lookup_key,o.spelling,v.case_sensitive FROM observation o '
                                'JOIN path p USING(path_id) JOIN volume v USING(volume_id)'):
            if row[0] != (row[1] if row[2] else row[1].casefold()):
                raise ValueError('observation path mismatch')
        for revision in data['entity_revision']:
            table = revision['entity_kind']
            if table not in ('computer','drive','volume') or not check.execute(
                f'SELECT 1 FROM {table} WHERE {table}_id=?',(revision['entity_id'],)).fetchone():
                raise ValueError('invalid revision target')
            if revision['parent_revision_id']:
                parent=check.execute('SELECT entity_kind,entity_id FROM entity_revision WHERE revision_id=?',
                                      (revision['parent_revision_id'],)).fetchone()
                if not parent or tuple(parent)!=(table,revision['entity_id']):
                    raise ValueError('invalid revision parent')
        # Missing observations need complete parent coverage and no obscuring prefix.
        for obs in data['observation']:
            if obs['state']=='missing':
                scan = next(s for s in data['scan'] if s['scan_id']==obs['scan_id'])
                sensitive = check.execute('SELECT case_sensitive FROM volume WHERE volume_id=?',(scan['volume_id'],)).fetchone()[0]
                key = (lambda p:p) if sensitive else str.casefold
                coverage = {key(r['relative_path']):(r['outcome'],r['reason']) for r in data['scan_coverage'] if r['scan_id']==obs['scan_id']}
                if scan['status'] not in ('completed','partial') or not absence_verified(obs['spelling'],coverage,case_sensitive=sensitive):
                    raise ValueError('unverified missing observation')
                if not check.execute("SELECT 1 FROM observation o JOIN scan s USING(scan_id) "
                    "WHERE o.path_id=? AND o.file_id=? AND o.version_id=? AND o.state IN ('new','changed','unchanged') "
                    "AND s.status IN ('completed','partial') AND s.started_at<? LIMIT 1",
                    (obs['path_id'],obs['file_id'],obs['version_id'],scan['started_at'])).fetchone():
                    raise ValueError('missing observation has no earlier known state')
    finally:
        check.close()


def extended_path(path):
    r"""Return the Windows extended-length form of a path for system calls.

    Local paths become \\?\C:\...; network paths become \\?\UNC\server\share\...
    so enumeration, directory handles and metadata queries work beyond MAX_PATH
    (260) without relying on the machine's LongPathsEnabled setting. Paths that
    are already absolute and normalised keep every component byte-for-byte (the
    extended prefix is also what lets names with trailing dots or spaces be
    reached). Other systems return the path unchanged. Recorded catalogue paths
    never use this form; it exists only at the point of the call.
    """
    text = str(path)
    if os.name != 'nt' or text.startswith(('\\\\?\\', '\\\\.\\')):
        return text
    drive, rest = os.path.splitdrive(text)
    parts = rest.split('\\')
    if (not drive or rest[:1] != '\\' or '/' in text or '\\\\' in rest
            or any(part in ('.', '..') for part in parts)):
        # Relative, drive-relative or non-canonical input is resolved once; the
        # extended form performs no normalisation of its own.
        text = os.path.abspath(text)
        drive = os.path.splitdrive(text)[0]
    if drive.startswith('\\\\'):
        return '\\\\?\\UNC\\' + text[2:]
    return '\\\\?\\' + text


def plain_message(value):
    """Error text as the user knows the path: the extended prefix is not shown."""
    text = str(value)
    for old, new in (('\\\\\\\\?\\\\UNC\\\\', '\\\\\\\\'), ('\\\\\\\\?\\\\', ''),
                     ('\\\\?\\UNC\\', '\\\\'), ('\\\\?\\', '')):
        text = text.replace(old, new)
    return text


def birth_ns(st):
    return getattr(st, 'st_birthtime_ns', None)


INT64_MIN, INT64_MAX = -2**63, 2**63 - 1
BIRTH_DIAGNOSTIC = 'metadata-birth-time'
_FILETIME_EPOCH_OFFSET = 116444736000000000  # 100 ns ticks, 1601-01-01 -> 1970-01-01


def representable(value):
    """True for an int a SQLite INTEGER can hold exactly (signed 64-bit)."""
    return isinstance(value,int) and INT64_MIN <= value <= INT64_MAX


def filetime_description(value_ns):
    """Exact Windows FILETIME (100 ns ticks since 1601-01-01 UTC) for a Python
    nanosecond timestamp, plus an ISO text when datetime can show it."""
    ticks = value_ns // 100 + _FILETIME_EPOCH_OFFSET
    text = None
    try:
        text = (datetime(1601,1,1,tzinfo=timezone.utc)
                + timedelta(microseconds=ticks // 10)).isoformat() + f'+{ticks % 10}00ns'
    except (OverflowError, ValueError):
        pass
    return {'filetime_ticks': ticks, 'filetime_hex': hex(ticks) if ticks >= 0 else None, 'utc': text}


def metadata_diagnostic(field, value):
    return canonical({'field': field, 'value': value, 'reason': 'outside signed 64-bit range',
                      **filetime_description(value)})


def native_id(st):
    return f'{st.st_dev}:{st.st_ino}' if st.st_ino else ''


def reparse(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st,'st_file_attributes',0) & 0x400)


@contextlib.contextmanager
def directory_guard(path):
    """Hold a no-follow directory handle; Windows denies rename/delete while held.

    POSIX traversal uses directory descriptors, avoiding path replacement races.
    """
    if os.name == 'nt':
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        create = kernel.CreateFileW
        create.argtypes = [wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,
                           wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
        create.restype = wintypes.HANDLE
        close = kernel.CloseHandle
        close.argtypes = [wintypes.HANDLE]
        handle = create(extended_path(Path(path).absolute()),0,3,None,3,0x02200000,None)
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            # FILE_ATTRIBUTE_TAG_INFO, queried on the opened no-follow handle.
            data = (wintypes.DWORD * 2)()
            query = kernel.GetFileInformationByHandleEx
            query.argtypes = [wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
            query.restype = wintypes.BOOL
            if not query(handle,9,ctypes.byref(data),ctypes.sizeof(data)):
                error = ctypes.get_last_error()
                if error not in (1, 50, 87, 120):
                    raise ctypes.WinError(error)
                # FAT rejects FileAttributeTagInfo. Read attributes from the
                # same no-follow, deny-delete handle; never reopen by path.
                class FileInformation(ctypes.Structure):
                    _fields_ = [('dwFileAttributes', wintypes.DWORD),
                                ('ftCreationTime', wintypes.FILETIME),
                                ('ftLastAccessTime', wintypes.FILETIME),
                                ('ftLastWriteTime', wintypes.FILETIME),
                                ('dwVolumeSerialNumber', wintypes.DWORD),
                                ('nFileSizeHigh', wintypes.DWORD),
                                ('nFileSizeLow', wintypes.DWORD),
                                ('nNumberOfLinks', wintypes.DWORD),
                                ('nFileIndexHigh', wintypes.DWORD),
                                ('nFileIndexLow', wintypes.DWORD)]
                info = FileInformation()
                fallback = kernel.GetFileInformationByHandle
                fallback.argtypes = [wintypes.HANDLE, ctypes.POINTER(FileInformation)]
                fallback.restype = wintypes.BOOL
                if not fallback(handle, ctypes.byref(info)):
                    raise ctypes.WinError(ctypes.get_last_error())
                data[0] = info.dwFileAttributes
            if data[0] & 0x400 or not data[0] & 0x10:
                raise OSError('directory is a reparse point or no longer a directory')
            yield path
        finally:
            close(handle)
    else:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield fd
        finally:
            os.close(fd)


class Scanner:
    def __init__(self, inventory, mount_id, scope_id, cancel, fault, enumeration_backend='legacy'):
        self.inv, self.db = inventory, inventory.db
        self.mount_id, self.scope_id = mount_id, scope_id
        self.cancel, self.fault = cancel, fault
        self.scan_id = uid()
        self.coverage, self.seen, self.links = {}, set(), {}
        self.incomplete = False
        self.pending = 0
        # A bounded range of immutable path/history rows, never a whole-volume
        # cache. Commit/publication boundaries and SQLite guards are unchanged.
        self.lookup_lower = None
        self.lookup_paths, self.lookup_evidence, self.lookup_versions = {}, {}, {}
        self.inserts, self.insert_rows = {}, 0
        self.birth_diagnostics = {}
        self.enumeration_backend, self.enumerator = enumeration_backend, None

    def entries(self, directory):
        if os.name == 'nt':
            directory = extended_path(directory)
        if self.enumeration_backend == 'legacy':
            return os.scandir(directory)
        if self.enumeration_backend != 'win32-batch':
            raise ValueError('unknown enumeration backend')
        if self.enumerator is None:
            from catalogue_win32_enumeration import Reader
            self.enumerator = Reader()
        def check_cancel():
            if self.cancel():
                raise ScanCancelled('scan cancelled')
        return self.enumerator.entries(directory, legacy=os.scandir, check_cancel=check_cancel)

    def insert(self, sql, values):
        # Only leaf evidence/version/observation appends use this buffer. Their
        # parent identity/path/scan rows are already present. Flush in dependency
        # order, through ordinary SQLite statements with every guard enabled.
        self.inserts.setdefault(sql, []).append(values)
        self.insert_rows += 1
        if self.insert_rows >= 3000:
            self.flush()

    def flush(self):
        rows, self.inserts = self.inserts, {}
        self.insert_rows = 0
        for sql in ('INSERT INTO file_identity_evidence VALUES(?,?,?,?,?)',
                    'INSERT INTO file_version VALUES(?,?,?,?,?,?,?,?)',
                    'INSERT INTO observation VALUES(?,?,?,?,?,?,?)'):
            if sql in rows:
                self.db.executemany(sql, rows[sql])

    def lookup(self, key):
        if (self.lookup_lower is None or key < self.lookup_lower
                or (self.lookup_upper is not None and key >= self.lookup_upper)):
            rows = self.db.execute('SELECT path_id,lookup_key FROM path WHERE volume_id=? '
                'AND lookup_key>=? ORDER BY lookup_key LIMIT 257',(self.volume,key)).fetchall()
            self.lookup_lower = key
            self.lookup_upper = rows[256]['lookup_key'] if len(rows)>256 else None
            self.lookup_paths = {r['lookup_key']:r['path_id'] for r in rows[:256]}
            previous = [self.previous[p] for p in self.lookup_paths.values() if p in self.previous]
            self.lookup_evidence, self.lookup_versions = {}, {}
            if previous:
                fids = list({p['file_id'] for p in previous})
                marks = ','.join('?' for _ in fids)
                evidence = self.db.execute('SELECT f.file_id,e.native_id,e.birth_ns FROM file_identity f '
                    'LEFT JOIN file_identity_evidence e ON e.evidence_id=('
                    'SELECT x.evidence_id FROM file_identity_evidence x JOIN scan s USING(scan_id) '
                    'WHERE x.file_id=f.file_id ORDER BY s.rowid DESC LIMIT 1) '
                    'WHERE f.file_id IN ('+marks+')',fids).fetchall()
                self.lookup_evidence = {r['file_id']:(r['native_id'],r['birth_ns'])
                    for r in evidence if r['native_id'] is not None}
                vids = list({p['version_id'] for p in previous})
                versions = self.db.execute('SELECT * FROM file_version WHERE version_id IN ('+
                    ','.join('?' for _ in vids)+')',vids).fetchall()
                self.lookup_versions = {r['version_id']:r for r in versions}
        return self.lookup_paths.get(key)

    def checkpoint(self):
        # Bounded durable history batches never publish current state or a
        # completed baseline. The running marker blocks other scan/merge APIs.
        self.pending += 1
        if self.pending >= 1000:
            self.flush()
            self.db.commit()
            self.db.execute('BEGIN IMMEDIATE')
            self.pending = 0
            self.lookup_lower = None

    def error(self, rel, operation, exc):
        self.incomplete = True
        self.db.execute('INSERT INTO scan_error VALUES(?,?,?,?,?,?,?)',
                        (uid(),self.scan_id,rel,operation,str(getattr(exc,'errno',None)),plain_message(exc),'unknown'))

    def covered(self, rel, outcome, reason=''):
        self.coverage[self.key(rel)] = (outcome,reason)
        self.db.execute('INSERT INTO scan_coverage VALUES(?,?,?,?)',
                        (self.scan_id,rel,outcome,reason))
        self.checkpoint()

    def key(self, rel):
        return rel if self.case_sensitive else rel.casefold()

    def excluded(self, path, st):
        return self.path_excluded(path) or native_id(st) in self.excluded_ids

    def path_excluded(self, path):
        p = os.path.normcase(str(Path(path).absolute()))
        return any(p == x or p.startswith(x + os.sep) for x in self.exclusions)

    def birth_diagnostic(self, rel, value):
        self.db.execute('INSERT INTO scan_error VALUES(?,?,?,?,?,?,?)',
                        (uid(),self.scan_id,rel,BIRTH_DIAGNOSTIC,'out-of-range',
                         metadata_diagnostic('birth_ns',value),'none'))

    def record(self, rel, st):
        # Validate before any row or buffer entry is created. Out-of-range
        # mandatory metadata is never altered: the file is reported with its
        # path and left as unverified coverage (absence is not inferred).
        for field,value in (('size',st.st_size),('mtime_ns',st.st_mtime_ns)):
            if not representable(value) or (field=='size' and value<0):
                self.incomplete = True
                self.db.execute('INSERT INTO scan_error VALUES(?,?,?,?,?,?,?)',
                    (uid(),self.scan_id,rel,'metadata-'+field,'out-of-range',
                     metadata_diagnostic(field,value),'unknown'))
                self.covered(rel,'inaccessible','metadata out of range: '+field)
                return
        raw_birth = birth_ns(st)
        unrepresentable_birth = raw_birth if raw_birth is not None and not representable(raw_birth) else None
        key = rel if self.case_sensitive else rel.casefold()
        path_id = self.lookup(key)
        if path_id is None:
            path_id = uid()
            self.db.execute('INSERT INTO path VALUES(?,?,?,?)',(path_id,self.volume,rel,key))
            self.lookup_paths[key] = path_id
            if len(self.lookup_paths)>256:
                self.lookup_lower = None
                self.lookup_paths = {}
        if path_id in self.seen:
            self.error(rel,'case-collision',ValueError('lookup policy collides; choose case-sensitive scope'))
            return
        self.seen.add(path_id)
        previous = self.previous.get(path_id)
        stored_birth = None if unrepresentable_birth is not None else raw_birth
        evidence = (native_id(st), stored_birth)
        # Across scans, require same-path native ID AND birth evidence. Without
        # birth evidence, split conservatively. Never infer a cross-scan move.
        old_evidence = None
        if previous:
            old_evidence = self.lookup_evidence.get(previous['file_id'])
        reuse = (previous and previous['state'] != 'missing' and old_evidence
                 and evidence[0] and evidence[1] is not None and tuple(old_evidence) == evidence)
        # Unrepresentable creation time: the stored NULL carries no evidence, so
        # identity is matched on the exact raw value recorded in the previous
        # diagnostic for this same path, plus the same native ID and a NULL
        # stored birth. Equal strength to the ordinary rule; a replaced file
        # would need an identical native ID and an identical near-1601 stamp.
        link_key = evidence
        if unrepresentable_birth is not None and evidence[0]:
            link_key = (evidence[0],('unrepresentable',unrepresentable_birth))
            reuse = bool(previous and previous['state'] != 'missing' and old_evidence
                         and old_evidence[0] == evidence[0] and old_evidence[1] is None
                         and self.birth_diagnostics.get(key) == unrepresentable_birth)
        linkable = bool(evidence[0]) and (evidence[1] is not None or unrepresentable_birth is not None)
        fid = previous['file_id'] if reuse else self.links.get(link_key) if linkable else None
        if fid is None:
            fid = uid()
            self.db.execute('INSERT INTO file_identity VALUES(?,?,?)',(fid,self.volume,self.scan_id))
        if linkable:
            self.links[link_key] = fid
        if unrepresentable_birth is not None:
            self.birth_diagnostic(rel,unrepresentable_birth)
        self.insert('INSERT INTO file_identity_evidence VALUES(?,?,?,?,?)',
                        (uid(),fid,self.scan_id,*evidence))
        metadata = (st.st_size,st.st_mtime_ns,stored_birth,getattr(st,'st_file_attributes',0),st.st_mode)
        old_version = self.lookup_versions.get(previous['version_id']) if reuse else None
        if old_version and tuple(old_version[k] for k in ('size','mtime_ns','birth_ns','attributes','mode')) == metadata:
            version, state = old_version['version_id'], 'unchanged'
        else:
            version, state = uid(), 'changed' if reuse else 'new'
            self.insert('INSERT INTO file_version VALUES(?,?,?,?,?,?,?,?)',
                            (version,fid,*metadata,self.scan_id))
        self.insert('INSERT INTO observation VALUES(?,?,?,?,?,?,?)',
                        (self.scan_id,path_id,fid,version,state,now(),rel))
        self.checkpoint()

    def walk(self, path, rel):
        if self.cancel():
            raise ScanCancelled('scan cancelled')
        try:
            if self.fault:
                self.fault(path,rel)
            remaining = dict(self.expected_children.get(self.key(rel),{}))
            with directory_guard(path) as directory:
                with self.entries(directory) as entries:
                    for entry in entries:
                        if self.cancel():
                            raise ScanCancelled('scan cancelled')
                        child = f'{rel}/{entry.name}' if rel else entry.name
                        # Seen names are removed before stat/open. A listed entry
                        # which becomes inaccessible or vanishes is NOT absence.
                        remaining.pop(self.key(entry.name),None)
                        child_path = Path(path) / entry.name
                        try:
                            # Windows DirEntry's cached enumeration metadata has
                            # st_ino=0; an explicit non-following stat obtains
                            # native file identity for aliases and hard links.
                            st = os.stat(extended_path(child_path),follow_symlinks=False) if os.name=='nt' else entry.stat(follow_symlinks=False)
                            if self.excluded(child_path,st):
                                self.covered(child,'skipped','scanner output/exclusion')
                                continue
                            if stat.S_ISDIR(st.st_mode) and not reparse(st):
                                # Windows ancestors remain locked. POSIX opens
                                # children relative to the held directory FD.
                                if os.name == 'nt':
                                    self.walk(child_path,child)
                                else:
                                    fdpath = f'/proc/self/fd/{directory}/{entry.name}'
                                    self.walk(fdpath,child)
                            else:
                                self.record(child,st)
                                if reparse(st):
                                    self.covered(child,'skipped','reparse point; metadata only')
                        except ScanCancelled:
                            raise
                        except (OSError, RecursionError) as exc:
                            # RecursionError: a tree deeper than the interpreter's
                            # stack allows is reported, never silently dropped.
                            self.error(child,'stat',exc)
                            self.covered(child,'inaccessible',plain_message(exc))
                self.covered(rel,'complete')
                for name in remaining.values():
                    child = f'{rel}/{name}' if rel else name
                    if self.path_excluded(Path(path)/name):
                        self.covered(child,'skipped','excluded even when not listed')
                    else:
                        self.covered(child,'disappeared',canonical({
                            'evidence':'absent-entry-v2','parent':rel,'name':name}))
        except ScanCancelled:
            raise
        except (OSError, RecursionError) as exc:
            self.error(rel,'enumerate',exc)
            self.covered(rel,'inaccessible',plain_message(exc))

    def known_missing(self, rel):
        return absence_verified(rel,self.coverage,case_sensitive=self.case_sensitive)

    def run(self):
        scope = self.db.execute('SELECT * FROM scan_scope WHERE scope_id=?',(self.scope_id,)).fetchone()
        mount = self.db.execute('SELECT * FROM mount WHERE mount_id=?',(self.mount_id,)).fetchone()
        if not scope or not mount or scope['volume_id'] != mount['volume_id']:
            raise ValueError('scope/mount volume mismatch')
        self.volume = scope['volume_id']
        self.case_sensitive = self.db.execute('SELECT case_sensitive FROM volume WHERE volume_id=?',(self.volume,)).fetchone()[0]
        root = Path(mount['path']) / scope['relative_root']
        dbpath = str(self.inv.filename)
        excluded = json.loads(scope['exclusions']) + [dbpath + suffix for suffix in ('','-wal','-shm','-journal','.scanner-lock')]
        self.exclusions = [os.path.normcase(str(Path(p).absolute())) for p in excluded]
        self.excluded_ids = set()
        for p in excluded:
            try:
                self.excluded_ids.add(native_id(os.stat(p,follow_symlinks=False)))
            except FileNotFoundError:
                pass
        # BEGIN IMMEDIATE serializes publication. Commit the running marker first;
        # bounded history batches remain non-baselines until atomic finalization.
        self.db.execute('BEGIN IMMEDIATE')
        if self.db.execute("SELECT 1 FROM scan WHERE status='running'").fetchone():
            self.db.rollback()
            raise ValueError('running scan exists; recover explicitly after checking scanner ownership')
        self.previous = {r['path_id']:dict(r) for r in self.db.execute(
            'SELECT c.*,o.spelling AS relative_path FROM current_file c JOIN observation o '
            'ON o.scan_id=c.scan_id AND o.path_id=c.path_id WHERE scope_id=?',(self.scope_id,))}
        self.birth_diagnostics = {}
        for r in self.db.execute('SELECT e.relative_path,e.message FROM scan_error e JOIN scan s USING(scan_id) '
                                 'WHERE e.operation=? AND s.volume_id=? ORDER BY e.rowid',(BIRTH_DIAGNOSTIC,self.volume)):
            self.birth_diagnostics[self.key(r[0])] = json.loads(r[1])['value']
        self.expected_children = {}
        for old in self.previous.values():
            parts=old['relative_path'].split('/')
            for index,name in enumerate(parts):
                parent_key=self.key('/'.join(parts[:index]))
                self.expected_children.setdefault(parent_key,{})[self.key(name)]=name
        parent = self.db.execute("SELECT scan_id FROM scan WHERE scope_id=? AND status='completed' ORDER BY rowid DESC LIMIT 1",(self.scope_id,)).fetchone()
        self.db.execute('INSERT INTO scan VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
            (self.scan_id,self.inv.inventory_id,self.volume,self.mount_id,self.scope_id,parent[0] if parent else None,
             'refresh' if self.previous else 'initial',now(),None,'running',SCANNER_VERSION,'{}'))
        self.db.commit()
        try:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                try:
                    with contextlib.ExitStack() as guards:
                        # Hold ancestors on Windows so none can be replaced with
                        # a junction between validation and recursive traversal.
                        for ancestor in reversed(root.parents):
                            if os.name == 'nt':
                                guards.enter_context(directory_guard(ancestor))
                            elif reparse(ancestor.lstat()):
                                raise OSError('scope ancestor is a link')
                        self.walk(root,'')
                except ScanCancelled:
                    raise
                except OSError as exc:
                    self.error('', 'root-guard', exc)
                    self.covered('', 'inaccessible', plain_message(exc))
                status = 'partial' if self.incomplete else 'completed'
            except ScanCancelled:
                status = 'cancelled'
            for pid,old in self.previous.items():
                if pid not in self.seen:
                    state = 'missing' if status != 'cancelled' and self.known_missing(old['relative_path']) else 'unknown'
                    self.insert('INSERT INTO observation VALUES(?,?,?,?,?,?,?)',
                        (self.scan_id,pid,old['file_id'],old['version_id'],state,now(),old['relative_path']))
            self.flush()
            counts = dict(self.db.execute('SELECT state,count(*) FROM observation WHERE scan_id=? GROUP BY state',(self.scan_id,)))
            if status != 'cancelled':
                self.db.execute('INSERT OR REPLACE INTO current_file SELECT ?,path_id,scan_id,file_id,version_id,state '
                                'FROM observation WHERE scan_id=?',(self.scope_id,self.scan_id))
            self.db.execute('UPDATE scan SET status=?,ended_at=?,counts=? WHERE scan_id=?',
                            (status,now(),canonical(counts),self.scan_id))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            # Previously checkpointed history remains immutable. Neither process
            # termination nor ordinary failure can publish a current baseline.
            with self.db:
                counts = dict(self.db.execute('SELECT state,count(*) FROM observation WHERE scan_id=? GROUP BY state',(self.scan_id,)))
                self.db.execute("UPDATE scan SET status='failed',ended_at=?,counts=? WHERE scan_id=?",(now(),canonical(counts),self.scan_id))
            raise
        return self.scan_id
