"""DC6B catalogue identity investigation (strictly read-only).

Question answered for two registered catalogues: are they copies of the same catalogue, separate catalogues of the same source,
separate sources holding matching metadata, or is the evidence indeterminate?

What is examined (all through read-only SQLite connections; no drive is accessed and neither catalogue nor index is changed):
  * registry entries (recorded computer name and drive letter),
  * catalogue identity: inventory id, schema, creation time,
  * source identity evidence stored by the scanner: computer, volume (id, file system), volume evidence (serial numbers, GUIDs),
    drive and drive evidence, mount history, scan scope,
  * scan metadata: scan ids, start/end, status, scanner version, recorded counts,
  * file-record equivalence of the latest snapshots, by path: the same (directory, name) in both, then the same size, the same
    modification time and (where the catalogues hold them) the same native file identifier and birth time.

Matching counts, paths and sizes are never taken as proof of one physical source.  The verdict is derived from identity evidence;
equivalent file records only make the verdict 'matching metadata' when the identity evidence differs or is absent.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path

import catalogue_browse as cb
import catalogue_consolidation as cons


def _ro(path):
    con = sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    return con


def identity_facts(database) -> dict:
    """Everything the catalogue says about its own and its source's identity (latest snapshot)."""
    con = _ro(database)
    try:
        snap = con.execute("SELECT scan_id,inventory_id,volume_id,mount_id,scope_id,mode,started_at,ended_at,status,scanner_version,counts FROM scan "
                           "WHERE status IN ('completed','partial','cancelled','failed') ORDER BY rowid DESC LIMIT 1").fetchone()
        facts = {'database_name': Path(database).name, 'snapshot': dict(snap) if snap else None}
        inv = con.execute('SELECT inventory_id,schema_version,created_at,synthetic FROM inventory').fetchall()
        facts['inventories'] = [dict(r) for r in inv]
        facts['computers'] = [dict(r) for r in con.execute('SELECT computer_id,name,created_at FROM computer')]
        facts['volumes'] = [dict(r) for r in con.execute('SELECT volume_id,filesystem,case_sensitive,created_at FROM volume')]
        facts['volume_evidence'] = [dict(r) for r in con.execute('SELECT volume_id,kind,value,issuer,observed_at FROM volume_evidence ORDER BY volume_id,kind,value')]
        facts['drives'] = [dict(r) for r in con.execute('SELECT drive_id,label,kind,created_at FROM drive')]
        facts['drive_evidence'] = [dict(r) for r in con.execute('SELECT drive_id,kind,value,issuer,observed_at FROM drive_evidence ORDER BY drive_id,kind,value')]
        facts['mounts'] = [dict(r) for r in con.execute('SELECT mount_id,volume_id,computer_id,path,valid_from,valid_to FROM mount')]
        facts['scopes'] = [dict(r) for r in con.execute('SELECT scope_id,volume_id,relative_root,policy FROM scan_scope')]
        facts['scans'] = [dict(r) for r in con.execute('SELECT scan_id,volume_id,mode,started_at,ended_at,status,scanner_version,counts FROM scan ORDER BY rowid')]
        return facts
    finally:
        con.close()


def _evidence_set(facts, key='volume_evidence'):
    return {(e['kind'], e['value']) for e in facts[key]}


def record_equivalence(db_a, db_b, progress=None) -> dict:
    """Compare the latest snapshots' file records by path using both catalogues' own tables (read-only, one attached at a time)."""
    started = time.monotonic()
    con = sqlite3.connect(Path(db_a).as_uri() + '?mode=ro', uri=True)
    con.execute("ATTACH DATABASE ? AS b", (Path(db_b).as_uri() + '?mode=ro',))
    try:
        def latest(schema):
            return con.execute(f"SELECT scan_id FROM {schema}.scan WHERE status IN ('completed','partial','cancelled','failed') ORDER BY rowid DESC LIMIT 1").fetchone()[0]
        sa, sb = latest('main'), latest('b')
        view = ('SELECT p.lookup_key AS k, v.size AS size, v.mtime_ns AS mtime, e.native_id AS nid, e.birth_ns AS birth '
                'FROM {s}.observation o JOIN {s}.path p ON p.path_id=o.path_id LEFT JOIN {s}.file_version v ON v.version_id=o.version_id '
                'LEFT JOIN {s}.file_identity_evidence e ON e.file_id=o.file_id AND e.scan_id=o.scan_id WHERE o.scan_id=?')
        con.execute('CREATE TEMP TABLE ra AS ' + view.format(s='main').replace('WHERE o.scan_id=?', f"WHERE o.scan_id='{sa}'"))
        con.execute('CREATE TEMP TABLE rb AS ' + view.format(s='b').replace('WHERE o.scan_id=?', f"WHERE o.scan_id='{sb}'"))
        con.execute('CREATE INDEX temp.ra_k ON ra(k)')
        con.execute('CREATE INDEX temp.rb_k ON rb(k)')
        if progress:
            progress('records loaded; comparing by path')
        na, = con.execute('SELECT count(*) FROM ra').fetchone()
        nb, = con.execute('SELECT count(*) FROM rb').fetchone()
        both, same_size, same_mtime, same_both, same_native, native_known = con.execute(
            'SELECT count(*), sum(a.size IS b.size), sum(a.mtime IS b.mtime), sum(a.size IS b.size AND a.mtime IS b.mtime), '
            'sum(a.nid IS NOT NULL AND a.nid=b.nid AND a.birth IS b.birth), sum(a.nid IS NOT NULL AND b.nid IS NOT NULL) '
            'FROM ra a JOIN rb b ON b.k=a.k').fetchone()
        only_a = con.execute('SELECT count(*) FROM ra a WHERE NOT EXISTS (SELECT 1 FROM rb b WHERE b.k=a.k)').fetchone()[0]
        only_b = con.execute('SELECT count(*) FROM rb b WHERE NOT EXISTS (SELECT 1 FROM ra a WHERE a.k=b.k)').fetchone()[0]
        bytes_a, bytes_b = con.execute('SELECT coalesce((SELECT sum(size) FROM ra),0), coalesce((SELECT sum(size) FROM rb),0)').fetchone()
        dig = {}
        for name in ('ra', 'rb'):
            d = hashlib.sha256()
            for k, size, mtime in con.execute(f'SELECT k,size,mtime FROM {name} ORDER BY k'):
                d.update(f'{k}\x1f{size}\x1f{mtime}\n'.encode('utf-8', 'surrogatepass'))
            dig[name] = d.hexdigest()
        return {'files_a': na, 'files_b': nb, 'bytes_a': bytes_a, 'bytes_b': bytes_b, 'paths_in_both': both or 0, 'only_a': only_a, 'only_b': only_b,
                'same_size': same_size or 0, 'same_mtime': same_mtime or 0, 'same_size_and_mtime': same_both or 0,
                'native_ids_present_in_both': native_known or 0, 'same_native_id_and_birth': same_native or 0,
                'record_digest_equal': dig['ra'] == dig['rb'], 'seconds': time.monotonic() - started, 'scan_a': sa, 'scan_b': sb}
    finally:
        con.close()


VERDICTS = {
    'same_catalogue': 'Copies of the same catalogue',
    'same_source': 'Separate catalogues of the same source (same volume identity)',
    'matching_sources': 'Separate sources containing matching metadata',
    'indeterminate': 'Indeterminate',
}


def judge(fa: dict, fb: dict, eq: dict) -> tuple[str, list]:
    """(verdict key, evidence lines).  Identity evidence decides; matching counts, paths and sizes never decide by themselves."""
    notes = []
    sa, sb = fa['snapshot'] or {}, fb['snapshot'] or {}
    same_inv = bool(sa) and bool(sb) and sa.get('inventory_id') == sb.get('inventory_id')
    same_scan = bool(sa) and bool(sb) and sa.get('scan_id') == sb.get('scan_id')
    same_vol_id = same_inv and sa.get('volume_id') == sb.get('volume_id')
    ev_a, ev_b = _evidence_set(fa), _evidence_set(fb)
    dev_a, dev_b = _evidence_set(fa, 'drive_evidence'), _evidence_set(fb, 'drive_evidence')
    notes.append(f'inventory id equal: {same_inv}; latest scan id equal: {same_scan}; volume id equal (within equal inventory): {same_vol_id}')
    notes.append(f'volume evidence entries: {len(ev_a)} / {len(ev_b)}; shared: {len(ev_a & ev_b)}; only first: {len(ev_a - ev_b)}; only second: {len(ev_b - ev_a)}')
    notes.append(f'drive evidence entries: {len(dev_a)} / {len(dev_b)}; shared: {len(dev_a & dev_b)}; only first: {len(dev_a - dev_b)}; only second: {len(dev_b - dev_a)}')
    comp_a = {c['name'] for c in fa['computers']}
    comp_b = {c['name'] for c in fb['computers']}
    notes.append(f'recorded computer name equal: {comp_a == comp_b}')
    mount_a = {m['path'] for m in fa['mounts']}
    mount_b = {m['path'] for m in fb['mounts']}
    notes.append(f'recorded drive letter / mount path equal: {mount_a == mount_b}')
    equivalent = (eq['files_a'] == eq['files_b'] and eq['only_a'] == 0 and eq['only_b'] == 0 and eq['same_size_and_mtime'] == eq['paths_in_both'])
    notes.append(f'file records: {eq["files_a"]:,} / {eq["files_b"]:,}; paths in both {eq["paths_in_both"]:,}; only first {eq["only_a"]:,}; only second {eq["only_b"]:,}; '
                 f'same size {eq["same_size"]:,}; same modification time {eq["same_mtime"]:,}; same size and time {eq["same_size_and_mtime"]:,}; '
                 f'record digests equal: {eq["record_digest_equal"]}')
    notes.append(f'native file identifiers present in both: {eq["native_ids_present_in_both"]:,}; identical identifier and birth time: {eq["same_native_id_and_birth"]:,}')
    strong_same_volume = bool(ev_a and ev_b and (ev_a & ev_b)) and not (ev_a ^ ev_b)
    conflicting = bool(ev_a and ev_b and (ev_a ^ ev_b) and not (ev_a & ev_b))
    if same_inv and same_scan and same_vol_id:
        return 'same_catalogue', notes + ['The two files carry the same inventory, scan and volume identity: one catalogue registered twice (or a file copy).']
    if strong_same_volume or (same_vol_id and not conflicting):
        why = 'identical volume identity evidence' if strong_same_volume else 'the same volume identifier within the same inventory'
        caveat = []
        if not (dev_a or dev_b):
            caveat = ['Caveat: neither catalogue records drive (hardware) identity evidence, and a sector-level clone of a drive keeps the volume serial number and GUID. '
                      'The verdict therefore establishes the same VOLUME identity, not that the same physical drive was scanned twice.']
        return 'same_source', notes + [f'Different scans (or catalogue files) of one source volume: {why}.'] + caveat
    if conflicting:
        return 'matching_sources', notes + ['The volume identity evidence differs between the two catalogues: they describe different volumes' +
                                            (' whose recorded file metadata is equivalent.' if equivalent else '.')]
    if not (ev_a or ev_b):
        extra = (' The file records are equivalent' if equivalent else ' The file records are not fully equivalent') + ', but file metadata is not identity evidence.'
        return 'indeterminate', notes + ['Neither catalogue stores volume identity evidence, so the source identity cannot be established.' + extra]
    return 'indeterminate', notes + ['The identity evidence is partial (present on one side only or overlapping without agreeing); no conclusion is drawn.']


def investigate(db_a, db_b, registry_entries=(), progress=None) -> dict:
    fa, fb = identity_facts(db_a), identity_facts(db_b)
    if progress:
        progress('comparing file records (read-only)')
    eq = record_equivalence(db_a, db_b, progress)
    verdict, notes = judge(fa, fb, eq)
    return {'a': fa, 'b': fb, 'records': eq, 'verdict': verdict, 'verdict_title': VERDICTS[verdict], 'evidence': notes,
            'registry': [dict(e) for e in registry_entries]}


def report_text(result: dict, names=('First catalogue', 'Second catalogue'), private=True) -> str:
    """Markdown report.  With private=False the catalogue, computer and drive names are replaced by neutral labels."""
    a, b, eq = result['a'], result['b'], result['records']
    out = ['# DC6B catalogue identity investigation', '',
           ('**PRIVATE: contains catalogue, computer and drive names. Keep outside the repository.**' if private else
            'Names of catalogues, computers and drives are replaced by neutral labels in this version.'), '',
           'Read-only: both catalogues and their browser indexes were opened with SQLite `mode=ro`; no drive was accessed; nothing was merged, deleted, renamed or modified.', '',
           f'## Verdict: {result["verdict_title"]}', '']
    out += [f'* {line}' for line in result['evidence']]
    out += ['', 'Matching file counts, paths or sizes are not accepted as proof of one physical source; the verdict follows the identity evidence above.', '']

    def block(title, f):
        o = [f'### {title}', '']
        snap = f['snapshot'] or {}
        o.append(f'* snapshot: scan `{snap.get("scan_id", "")[:8]}`, mode {snap.get("mode", "")}, status **{snap.get("status", "")}**, started {snap.get("started_at", "")}, ended {snap.get("ended_at", "")}, scanner {snap.get("scanner_version", "")}')
        o.append(f'* inventory `{snap.get("inventory_id", "")[:8]}`, volume `{snap.get("volume_id", "")[:8]}`')
        if private:
            o.append(f'* computer: {", ".join(c["name"] for c in f["computers"])}; mounts: {", ".join(sorted({m["path"] for m in f["mounts"]}))}')
        else:
            o.append(f'* computer names recorded: {len(f["computers"])}; mount paths recorded: {len({m["path"] for m in f["mounts"]})}')
        o.append(f'* scans in the catalogue: {len(f["scans"])}; volumes: {len(f["volumes"])} ({", ".join(sorted({str(v["filesystem"]) for v in f["volumes"]}))}); '
                 f'volume evidence entries: {len(f["volume_evidence"])}; drive evidence entries: {len(f["drive_evidence"])}')
        if private:
            for e in f['volume_evidence']:
                o.append(f'  * volume evidence {e["kind"]} = {e["value"]} (issuer {e["issuer"]})')
            for e in f['drive_evidence']:
                o.append(f'  * drive evidence {e["kind"]} = {e["value"]} (issuer {e["issuer"]})')
        else:
            kinds = sorted({e['kind'] for e in f['volume_evidence']} | {e['kind'] for e in f['drive_evidence']})
            o.append(f'  * evidence kinds recorded: {", ".join(kinds) or "none"}')
        return o + ['']
    out += block(names[0], a) + block(names[1], b)
    out += ['## File-record equivalence of the latest snapshots', '',
            '| Measure | Value |', '| --- | --- |',
            f'| Files (first / second) | {eq["files_a"]:,} / {eq["files_b"]:,} |', f'| Logical bytes (first / second) | {eq["bytes_a"]:,} / {eq["bytes_b"]:,} |',
            f'| Paths present in both | {eq["paths_in_both"]:,} |', f'| Only in first / only in second | {eq["only_a"]:,} / {eq["only_b"]:,} |',
            f'| Same size | {eq["same_size"]:,} |', f'| Same modification time | {eq["same_mtime"]:,} |', f'| Same size and modification time | {eq["same_size_and_mtime"]:,} |',
            f'| Native file identifier present in both | {eq["native_ids_present_in_both"]:,} |', f'| Identical native identifier and birth time | {eq["same_native_id_and_birth"]:,} |',
            f'| Ordered record digests (path, size, time) equal | {eq["record_digest_equal"]} |', f'| Comparison time | {eq["seconds"]:.0f} s |', '']
    out += ['## Project-level handling', '',
            'Whatever the verdict, neither catalogue is merged, deleted, renamed or modified. In a consolidation project, **Catalogues...** can switch one registration '
            'off for the estimates (and back on) so that redundant data is not counted twice; the registration, catalogue file and index stay untouched.', '']
    return '\n'.join(out)
