"""DC6B feedback 1: synchronise the catalogue REGISTRY with one catalogue folder.

This changes only the registry file (catalogues.json) and, through the existing DC4 mechanism, missing or outdated portable browser
indexes.  It never opens a catalogue for writing, never deletes or modifies a catalogue database, never scans a drive and never
touches a consolidation project.  It is distinct from refreshing a physical drive's catalogue contents (Scan / Refresh).

Discovery looks only directly inside the chosen folder (no sub-folders).  Only `*.sqlite` files are examined: portable browser
indexes (`*.browser-index.sqlite`) are skipped, SQLite auxiliary files (-wal, -shm, -journal) and scanner lock files never match,
and databases that are not catalogues are counted as unrelated and left alone.

Statuses:  new | registered | missing | incompatible | (flag) redundant
  new          a compatible catalogue in the folder that is not registered
  registered   compatible and already registered (its file is in the folder)
  missing      registered from THIS folder but the file is no longer there (removal needs owner confirmation; other folders untouched)
  incompatible a catalogue whose schema or identity cannot be used (reason given); never registered
  redundant    flagged (not decided) when another catalogue in the folder/registry shares volume identity evidence (same volume GUID and serial)
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

import catalogue_browse as cb
import catalogue_scan_control as control

SETTINGS_NAME = 'catalogue-folder.json'


class SyncError(Exception):
    """A user-presentable problem."""


def norm(path) -> str:
    return str(Path(path)).replace('\\', '/').rstrip('/').lower()


def remembered_folder(registry_dir) -> str:
    try:
        return json.loads((Path(registry_dir) / SETTINGS_NAME).read_text(encoding='utf-8')).get('folder', '')
    except (OSError, ValueError):
        return ''


def remember_folder(registry_dir, folder):
    p = Path(registry_dir)
    p.mkdir(parents=True, exist_ok=True)
    (p / SETTINGS_NAME).write_text(json.dumps({'version': 1, 'folder': str(folder)}), encoding='utf-8')


def _is_unrelated(path: Path) -> bool:
    """True for a file that is not an active catalogue at all (not SQLite, or wrong application id)."""
    from active_inventory import active_header
    try:
        active_header(path)
        return False
    except Exception:       # noqa: BLE001 - anything the existing header check rejects is not a catalogue for us
        try:
            with open(path, 'rb') as f:
                head = f.read(16)
        except OSError:
            return True
        return head != b'SQLite format 3\x00' or not _has_catalogue_tables(path)


def _has_catalogue_tables(path: Path) -> bool:
    try:
        con = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
        try:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
        return {'inventory', 'scan', 'path'} <= names
    except sqlite3.DatabaseError:
        return False


def scan_folder(folder, registry_dir, cancel: threading.Event | None = None) -> dict:
    """Classify the folder against the registry.  Read-only for catalogues and registry."""
    folder = Path(folder)
    if not folder.is_dir():
        raise SyncError(f'The folder does not exist: {folder}')
    registry = control.CatalogueRegistry(registry_dir)
    registered = {}
    for e in registry.entries:
        registered.setdefault(norm(e['database']), []).append(e)
    items, unrelated, skipped_indexes = [], 0, 0
    here = norm(folder)
    for path in sorted(folder.glob('*.sqlite'), key=lambda p: p.name.lower()):
        if cancel is not None and cancel.is_set():
            raise SyncError('Cancelled')
        if cb.is_derived_index(path):
            skipped_indexes += 1
            continue
        if not path.is_file():
            continue
        item = {'database': str(path), 'label': path.name[:-len('.sqlite')], 'status': '', 'detail': '', 'volume_guid': '', 'serial': '',
                'files': None}
        try:
            rows = control.read_registrations(path)
            if not rows:
                item.update(status='incompatible', detail='The catalogue holds no registrable scan for its local owner')
            else:
                item['volume_guid'] = rows[0].get('volume_guid', '')
                item['serial'] = rows[0].get('serial', '')
                item['computer'] = rows[0].get('computer_name', '')
                item['mount'] = rows[0].get('old_mount', '')
                if rows[0].get('identity_conflicts'):
                    item.update(status='incompatible', detail='Conflicting volume identity evidence inside the catalogue')
                else:
                    item['status'] = 'registered' if norm(path) in registered else 'new'
                    item['index'] = index_state(path)
        except (ValueError, OSError, KeyError, sqlite3.DatabaseError) as exc:
            if _is_unrelated(path):
                unrelated += 1
                continue
            item.update(status='incompatible', detail=str(exc) or type(exc).__name__)
        items.append(item)
    present = {norm(i['database']) for i in items}
    for key, entries in registered.items():
        if str(Path(entries[0]['database']).parent).replace('\\', '/').rstrip('/').lower() == here and key not in present and not Path(entries[0]['database']).exists():
            e = entries[0]
            items.append({'database': e['database'], 'label': Path(e['database']).name[:-len('.sqlite')], 'status': 'missing',
                          'detail': 'Registered from this folder but the file is no longer there', 'volume_guid': e.get('volume_guid', ''),
                          'serial': e.get('serial', ''), 'files': None})
    # potential redundancy: shared volume identity (GUID + serial) among folder catalogues and every registered catalogue
    groups = {}
    for i in items:
        if i['status'] in ('new', 'registered') and i['volume_guid']:
            groups.setdefault((i['volume_guid'].lower(), i['serial']), []).append(i['label'])
    for e in registry.entries:
        if norm(e['database']) not in present and e.get('volume_guid') and Path(e['database']).exists():
            groups.setdefault((e['volume_guid'].lower(), e.get('serial', '')), []).append(Path(e['database']).name[:-len('.sqlite')] + ' (other folder)')
    for i in items:
        if i['status'] in ('new', 'registered') and i['volume_guid']:
            others = [x for x in groups[(i['volume_guid'].lower(), i['serial'])] if x != i['label']]
            if others:
                i['redundant'] = 'Shares volume identity with ' + ', '.join(others) + ' (possible redundancy; nothing is decided)'
    return {'folder': str(folder), 'items': items, 'unrelated': unrelated, 'indexes_skipped': skipped_indexes}


def register_new(folder, registry_dir, databases) -> dict:
    """Register the chosen new catalogues through the existing remember() mechanism, which re-reads and validates identity.
    Only registrations of catalogues stored directly in the synchronised folder are accepted."""
    folder_key = norm(folder)
    registry = control.CatalogueRegistry(registry_dir)
    done, failed = [], []
    for db in databases:
        if norm(Path(db).parent) != folder_key:
            failed.append((db, 'not in the synchronised folder'))
            continue
        try:
            registry.remember(db)
            done.append(db)
        except (ValueError, OSError, KeyError) as exc:
            failed.append((db, str(exc)))
    return {'registered': done, 'failed': failed}


def index_state(database) -> str:
    """'valid' | 'missing' | 'outdated' | 'unusable' for the portable browser index of a catalogue's latest snapshot.  Never builds anything."""
    import catalogue_inventory as inv
    m = inv.open_member_readonly(database)
    if m.ok:
        m.browser.close()
        return 'valid'
    if 'no finished snapshot' in m.error or 'index is missing or out of date' not in m.error:
        return 'unusable'
    try:
        snap = cb.list_snapshots(database)[0]
        present = cb.index_path_for(database).exists() or cb.fallback_index_path(database, snap.inventory_id).exists()
    except (cb.BrowseError, IndexError, OSError):
        return 'unusable'
    return 'outdated' if present else 'missing'


def remove_missing(folder, registry_dir, databases) -> list:
    """Remove registrations whose file is gone AND that were registered from this folder.  Registrations from other folders and
    registrations whose file still exists are never removed.  Only the registry file changes."""
    folder_key = norm(folder)
    registry = control.CatalogueRegistry(registry_dir)
    wanted = {norm(d) for d in databases}
    removed = []
    with registry.lock:
        keep = []
        for e in registry.entries:
            p = Path(e['database'])
            if norm(e['database']) in wanted and norm(p.parent) == folder_key and not p.exists():
                removed.append(e['database'])
            else:
                keep.append(e)
        if removed:
            control.write_json(registry.path, dict(version=1, catalogues=keep))
    return sorted(set(removed))


def prepare_indexes(databases, progress=None, cancel=None, cache_dir=None) -> list:
    """Prepare the portable index of each catalogue through the existing DC4 mechanism (open_member).  A valid index is reused as it is;
    a missing one is created; an outdated one is refreshed.  Returns [{'database','action','ok','error'}] with action in
    created | refreshed | reused | cancelled.  Catalogue databases are only read."""
    out = []
    dbs = list(dict.fromkeys(databases))
    for n, db in enumerate(dbs, 1):
        if cancel is not None and cancel.is_set():
            out.append({'database': db, 'action': 'cancelled', 'ok': False, 'error': 'cancelled before this catalogue'})
            continue
        before = index_state(db)
        if progress:
            progress(f'Index {n} of {len(dbs)} ({Path(db).name}): {"valid, reused" if before == "valid" else before + ", preparing"}')
        action = {'valid': 'reused', 'missing': 'created', 'outdated': 'refreshed'}.get(before, 'created')
        m = cb.open_member(db, cache_dir, progress=lambda info, n=n, db=db: (progress and progress(
            f"Index {n} of {len(dbs)} ({Path(db).name}): {info['phase']} {info['done']:,} of {info['total']:,}")), cancel=cancel)
        if m.browser:
            m.browser.close()
        out.append({'database': db, 'action': action if m.ok else 'failed', 'ok': m.ok, 'error': m.error})
    return out


def registered_in_folder(folder, registry_dir) -> list:
    registry = control.CatalogueRegistry(registry_dir)
    here = norm(folder)
    return sorted({e['database'] for e in registry.entries if norm(Path(e['database']).parent) == here and Path(e['database']).exists()})


def prepare_registered(folder, registry_dir, progress=None, cancel=None, cache_dir=None) -> list:
    """Prepare indexes for every already registered catalogue of this folder (missing: created, outdated: refreshed, valid: reused)."""
    return prepare_indexes(registered_in_folder(folder, registry_dir), progress, cancel, cache_dir)


def detect_new(registry_dir, cancel: threading.Event | None = None) -> dict:
    """DC6C feedback: when the owner opens the Catalogues window, catalogues that appeared in the DESIGNATED catalogue folder (the one the
    owner chose in Synchronize Catalogue Folder) are registered automatically.  Adding a registration is harmless and reversible; removing
    one is not done here (a catalogue whose file disappeared stays listed as 'File missing' and is only removed through the confirmed
    Synchronize dialog).  Only the registry file changes: no catalogue is opened for writing, no index is built, no physical drive is
    scanned, nothing is deleted.  Incompatible or unrelated databases are left alone (the Synchronize dialog explains them).
    Returns {'folder', 'registered': [paths], 'failed': [(path, reason)], 'missing': n, 'checked': bool, 'reason'}."""
    result = {'folder': '', 'registered': [], 'failed': [], 'missing': 0, 'checked': False, 'reason': ''}
    folder = remembered_folder(registry_dir)
    if not folder:
        result['reason'] = 'no catalogue folder has been designated yet'
        return result
    result['folder'] = folder
    if not Path(folder).is_dir():
        result['reason'] = 'the designated catalogue folder is not available'
        return result
    registry = control.CatalogueRegistry(registry_dir)
    known = {norm(e['database']) for e in registry.entries}
    result['missing'] = sum(1 for e in registry.entries if norm(Path(e['database']).parent) == norm(folder) and not Path(e['database']).exists())
    candidates = []
    for path in sorted(Path(folder).glob('*.sqlite'), key=lambda p: p.name.lower()):
        if cancel is not None and cancel.is_set():
            break
        if cb.is_derived_index(path) or not path.is_file() or norm(path) in known:
            continue
        try:
            rows = control.read_registrations(path)
        except (ValueError, OSError, KeyError, sqlite3.DatabaseError):
            continue
        if rows and not any(r.get('identity_conflicts') for r in rows):
            candidates.append(str(path))
    result['checked'] = True
    if candidates:
        done = register_new(folder, registry_dir, candidates)
        result['registered'], result['failed'] = done['registered'], done['failed']
    return result
