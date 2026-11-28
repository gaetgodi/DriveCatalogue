"""Catalogue selection (DC6B owner feedback 3): one list of every registered catalogue with its size, availability and index state, and the
owner's persistent *browsing* selection.  Registration is a separate, administrative operation (catalogue_sync.py).

Nothing here scans a physical drive or modifies a catalogue.  File counts and logical sizes come from each catalogue's portable browser
index (read-only) and are remembered in a small cache file keyed by the index fingerprint, so they are exact and cheap on later launches.
The browsing selection is a separate state from the cross-drive result narrowing (a screen-only choice) and from the source list of a
consolidation project (stored inside the project)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import catalogue_browse as cb
import catalogue_scan_control as control
import catalogue_sync as sync

SELECTION_FILE = 'catalogue-selection.txt'
STATS_FILE = 'catalogue-stats.json'
LF, CR = chr(10), chr(13)


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_selection(registry_dir) -> dict:
    """{'selected': [database, ...], 'filter': str}.  Plain text (the GUI writes it too): first line the name filter, then one path per line."""
    try:
        text = (Path(registry_dir) / SELECTION_FILE).read_text(encoding='utf-8')
    except OSError:
        return {'selected': [], 'filter': ''}
    lines = [l.strip(CR) for l in text.split(LF)]
    return {'selected': [l for l in lines[1:] if l.strip()], 'filter': lines[0] if lines else ''}


def save_selection(registry_dir, selected, text_filter=''):
    path = Path(registry_dir) / SELECTION_FILE
    body = LF.join([text_filter.replace(LF, ' ')] + sorted(dict.fromkeys(str(x) for x in selected)))
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(body, encoding='utf-8', newline='')
    temporary.replace(path)


def _stats_of(browser) -> tuple[int, int]:
    row = browser.db.execute(f'SELECT COUNT(*),COALESCE(SUM(size),0) FROM {browser.F}').fetchone()
    return int(row[0]), int(row[1])


def label_of(database) -> str:
    name = Path(database).name
    return name[:-len('.sqlite')] if name.lower().endswith('.sqlite') else name


def catalogue_rows(registry_dir, entries, compute_stats=True) -> list[dict]:
    """One dict per registered catalogue: database, label, files, bytes (None when unknown), availability, index
    (Ready | Missing | Outdated | Unavailable), detail.  Reads only; never builds an index."""
    import catalogue_inventory as inv
    cache_path = Path(registry_dir) / STATS_FILE
    cache = _read(cache_path)
    dirty = False
    out = []
    for e in entries:
        db = str(e['database'])
        row = {'database': db, 'label': label_of(db), 'files': None, 'bytes': None, 'availability': 'Available', 'index': 'Unavailable', 'detail': ''}
        if not Path(db).exists():
            row.update(availability='File missing', detail='The catalogue file is not at its registered location')
            old = cache.get(db)
            if old:
                row.update(files=old.get('files'), bytes=old.get('bytes'))
            out.append(row)
            continue
        member = inv.open_member_readonly(db)
        if member.ok:
            row['index'] = 'Ready'
            try:
                digest = member.browser.meta.get('fingerprint', '')
                old = cache.get(db)
                if old and old.get('digest') == digest:
                    row.update(files=old['files'], bytes=old['bytes'])
                elif compute_stats:
                    files, nbytes = _stats_of(member.browser)
                    row.update(files=files, bytes=nbytes)
                    cache[db] = {'digest': digest, 'files': files, 'bytes': nbytes}
                    dirty = True
            except sqlite3.DatabaseError as exc:
                row['detail'] = f'Statistics unavailable: {exc}'
            finally:
                member.browser.close()
        else:
            state = sync.index_state(db)
            row['index'] = {'missing': 'Missing', 'outdated': 'Outdated'}.get(state, 'Unavailable')
            row['detail'] = '' if state in ('missing', 'outdated') else member.error
            if state == 'unusable':
                row['availability'] = 'Unusable'
            old = cache.get(db)
            if old:
                row.update(files=old.get('files'), bytes=old.get('bytes'))
        out.append(row)
    if dirty:
        try:
            control.write_json(cache_path, cache)
        except OSError:
            pass
    return out
