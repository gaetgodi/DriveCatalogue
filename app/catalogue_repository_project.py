"""DC6C: associate a DC6B consolidation project with a repository WITHOUT any historical source drive.

Input  : the project file (decisions) and, for each participating catalogue, its portable browser index (read-only) and the catalogue
         database (read-only, for the birth time and the file attributes the index does not carry).
Output : repository rows only - `source`, `occurrence`, `project`, `project_rule`, `membership`.  Nothing is copied, hashed or read
         from a drive; every selected occurrence starts as "needs acquisition".

Nothing in a catalogue, a portable index or the project file is modified.  The whole association is ONE transaction: when it is
cancelled or fails, the repository is exactly as it was.  Associating again refreshes the project's membership (an occurrence that is
no longer selected becomes 'withdrawn'; its occurrence record is kept).
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import catalogue_browse as cb
import catalogue_consolidation as cons
import catalogue_repository as rp
import catalogue_selection as sel
from active_catalogue import QueryCancelled

BATCH = 2000
DEFAULT_STATES = ('include',)


def _ro(path) -> sqlite3.Connection:
    return sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True)


def volume_identity(database, volume_id):
    """The volume evidence the scanner recorded ([[kind, value], ...]); [] when the catalogue cannot be read."""
    try:
        con = _ro(database)
        try:
            return [[k, v] for k, v in con.execute('SELECT kind,value FROM volume_evidence WHERE volume_id=? ORDER BY kind,value', (volume_id,))]
        finally:
            con.close()
    except sqlite3.Error:
        return []


def source_record(member, database, volume_id='') -> dict:
    b = member.browser
    return {'inventory_id': b.meta.get('inventory_id', ''), 'scan_id': b.meta.get('scan_id', ''), 'snapshot_digest': b.meta.get('fingerprint', ''),
            'catalogue_label': member.label, 'catalogue_file': Path(database).name, 'computer': member.computer, 'mount': member.mount,
            'scope_root': (b.meta.get('scope_root') or '').strip('/'), 'volume_id': volume_id, 'volume_identity': volume_identity(database, volume_id),
            'catalogue_files': int(b.meta.get('rows', 0))}


def associate_project(repo: rp.Repository, project: sel.Project, members: dict, *, states=DEFAULT_STATES, progress=None, cancel=None) -> dict:
    """members: {db_key: catalogue_browse.Member} for the catalogues that could be opened.  Returns a summary dict."""
    say = progress or (lambda text: None)
    states = tuple(states)
    now = rp.utc_now()
    summary = {'project': project.name, 'sources': [], 'unavailable': [], 'occurrences_new': 0, 'occurrences_existing': 0, 'memberships': 0,
               'withdrawn': 0, 'states': list(states)}
    sources = [s for s in project.sources() if s[12]]
    with repo.lock:
        repo.db.execute('BEGIN IMMEDIATE')
        try:
            pid = _upsert_project(repo, project, now)
            run = repo.db.execute('SELECT selection_run FROM project WHERE project_id=?', (pid,)).fetchone()[0]
            for n, s in enumerate(sources, 1):
                db_key, database, label = s[0], s[1], s[2]
                member = members.get(db_key)
                if member is None or not member.ok:
                    summary['unavailable'].append(label)
                    continue
                say(f'Repository: associating catalogue {n} of {len(sources)} ({label})')
                info = _associate_source(repo, project, db_key, database, member, pid, run, states, now, say, cancel)
                summary['sources'].append(info)
                for k in ('occurrences_new', 'occurrences_existing', 'memberships', 'withdrawn'):
                    summary[k] += info[k]
            repo.db.execute('UPDATE project SET refreshed_utc=? WHERE project_id=?', (now, pid))
            repo.db.execute("UPDATE seq SET value=value+1 WHERE name='acq_change'")      # DC6D: any plan computed earlier is now outdated
            repo.event('associate', json.dumps({'project': project.name, 'run': run, 'memberships': summary['memberships']}))
            repo.db.execute('COMMIT')
        except BaseException:
            repo.db.execute('ROLLBACK')
            raise
    summary['project_id'] = pid
    return summary


def _upsert_project(repo, project, now) -> int:
    ext = project.meta('project_id', '')
    status, when = project.acceptance()
    row = repo.db.execute('SELECT project_id FROM project WHERE external_id=?', (ext,)).fetchone()
    if row:
        pid = row[0]
        repo.db.execute('UPDATE project SET name=?, profile=?, rules_hash=?, acceptance=?, selection_run=selection_run+1 WHERE project_id=?',
                        (project.name, project.meta('profile', ''), project.rules_hash(), status, pid))
    else:
        pid = repo.db.execute('INSERT INTO project(external_id,name,profile,rules_hash,acceptance,associated_utc,refreshed_utc,selection_run) VALUES(?,?,?,?,?,?,?,1)',
                              (ext, project.name, project.meta('profile', ''), project.rules_hash(), status, now, now)).lastrowid
    repo.db.execute('DELETE FROM project_rule WHERE project_id=?', (pid,))
    labels = [(r.ref, r.label, r.origin, r.state) for r in project.rules()]
    labels += [('ov', 'Individual occurrence decision by the owner', 'owner', ''), ('fallback', 'No rule matched (Review)', 'system', 'review')]
    repo.db.executemany('INSERT INTO project_rule VALUES(?,?,?,?,?)', [(pid, *x) for x in labels])
    return pid


def _associate_source(repo, project, db_key, database, member, pid, run, states, now, say, cancel) -> dict:
    b = member.browser
    snap = next((x for x in cb.list_snapshots(database) if x.scan_id == b.meta.get('scan_id')), None)
    source_id = repo.upsert_source(source_record(member, database, snap.volume_id if snap else ''))
    scope = (b.meta.get('scope_root') or '').strip('/')
    state_fn, ref_fn = cons.make_functions(project, db_key, b.meta.get('scope_root', ''))
    idx = cons.open_index_ro(b)
    cat = _ro(database)
    info = {'label': member.label, 'source_id': source_id, 'occurrences_new': 0, 'occurrences_existing': 0, 'memberships': 0, 'withdrawn': 0}
    total = int(b.meta.get('rows', 0)) or 1
    seen = 0
    try:
        cur = idx.execute(f'SELECT f.id, d.dir, f.name, f.size, f.mtime, d.dir_k, f.name_k, f.ext FROM {b.F} f JOIN {b.D} d ON d.dir_id=f.dir_id ORDER BY f.id')
        while True:
            rows = cur.fetchmany(BATCH)
            if not rows:
                break
            if cancel is not None and cancel.is_set():
                raise QueryCancelled('Association cancelled; the repository is unchanged')
            seen += len(rows)
            chosen = []
            for fid, dr, name, size, mtime, dir_k, name_k, ext in rows:
                st = state_fn(dir_k, name_k, ext, size, mtime, dr, name)
                if st in states:
                    chosen.append((fid, dr, name, size, mtime, st, ref_fn(dir_k, name_k, ext, size, mtime, dr, name)))
            if chosen:
                _store(repo, cat, b, scope, source_id, pid, run, now, chosen, info)
            if (seen // BATCH) % 25 == 0:
                say(f'Repository: {info["label"]}: {seen:,} of {total:,} catalogue entries examined, {info["memberships"]:,} selected')
        info['withdrawn'] = repo.db.execute(
            "UPDATE membership SET decision='withdrawn', run=?, decided_utc=? WHERE project_id=? AND run<>? AND decision<>'withdrawn' "
            'AND occurrence_id IN (SELECT occurrence_id FROM occurrence WHERE source_id=?)', (run, now, pid, run, source_id)).rowcount
    finally:
        idx.close()
        cat.close()
    return info


def _store(repo, cat, browser, scope, source_id, pid, run, now, chosen, info):
    keys = [c[0] for c in chosen]
    extra = {r[0]: (r[1], r[2]) for r in cat.execute(
        'SELECT o.rowid, v.birth_ns, v.attributes FROM observation o LEFT JOIN file_version v ON v.version_id=o.version_id WHERE o.rowid IN (%s)' % ','.join('?' * len(keys)), keys)}
    new = []
    for fid, dr, name, size, mtime, st, ref in chosen:
        birth, attrs = extra.get(fid, (None, None))
        vpath = '/'.join(p for p in (scope, dr, name) if p)
        mt = mtime if isinstance(mtime, int) else None
        new.append((source_id, fid, browser.original_path(dr, name), vpath, '/'.join(p for p in (scope, dr) if p), name, size, mt, birth, attrs))
    before = repo.db.total_changes
    repo.db.executemany('INSERT OR IGNORE INTO occurrence(source_id,catalogue_key,original_path,volume_path,dir_path,file_name,catalogue_size,mtime_ns,birth_ns,attributes) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?)', new)
    inserted = repo.db.total_changes - before
    info['occurrences_new'] += inserted
    info['occurrences_existing'] += len(new) - inserted
    ids = dict(repo.db.execute('SELECT catalogue_key, occurrence_id FROM occurrence WHERE source_id=? AND catalogue_key BETWEEN ? AND ?', (source_id, min(keys), max(keys))))
    repo.db.executemany(
        'INSERT INTO membership(project_id,occurrence_id,decision,rule_ref,run,decided_utc) VALUES(?,?,?,?,?,?) '
        'ON CONFLICT(project_id,occurrence_id) DO UPDATE SET decision=excluded.decision, rule_ref=excluded.rule_ref, run=excluded.run, decided_utc=excluded.decided_utc',
        [(pid, ids[c[0]], c[5], c[6], run, now) for c in chosen])
    info['memberships'] += len(chosen)
