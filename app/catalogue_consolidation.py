"""DC6B selection preview, occurrence explanation and duplicate candidates for a consolidation project.

Reads each catalogue's portable browser index strictly read-only (SQLite URI mode=ro) and writes only into the PROJECT file.
No source drive is accessed, no catalogue or index is modified, no file content is read or hashed.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

import catalogue_browse as cb
import catalogue_classify as cc
import catalogue_dimensions as dim
import catalogue_selection as sel
from active_catalogue import QueryCancelled

TOP_GROUPS = 2000            # largest candidate groups per level kept for drill-down (totals are always exact)
DUP_SCOPES = {'include': ('include',), 'include+review': ('include', 'review'), 'all': ('include', 'exclude', 'review')}
DUP_SCOPE_TITLES = {'include': 'Included occurrences only', 'include+review': 'Included and Review occurrences',
                    'all': 'All participating occurrences'}


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise QueryCancelled('Selection calculation cancelled')


def open_index_ro(browser: cb.Browser) -> sqlite3.Connection:
    """Read-only connection to a portable index (temp tables remain possible; the index file itself cannot change)."""
    con = sqlite3.connect(browser.sidecar.as_uri() + '?mode=ro', uri=True, check_same_thread=False)
    con.execute('PRAGMA cache_size=-65536')
    con.execute('PRAGMA temp_store=FILE')
    return con


def scope_prefix(browser) -> str:
    p = (browser.meta.get('scope_root') or '').strip('/').lower()
    return p + '/' if p else ''


def source_info(member, database, scan_status='') -> dict:
    """The identity and snapshot reference a project records about one catalogue."""
    b = member.browser
    volume = ''
    try:
        volume = cb.list_snapshots(database)[0].volume_id
    except (cb.BrowseError, IndexError):
        pass
    return {'database': str(database), 'label': member.label, 'computer': member.computer, 'mount': member.mount,
            'inventory_id': b.meta.get('inventory_id', ''), 'volume_id': volume, 'scan_id': b.meta.get('scan_id', ''),
            'digest': b.meta.get('fingerprint', ''), 'files': int(b.meta.get('rows', 0)), 'bytes': 0, 'scan_status': scan_status}


def fill_bytes(info, member):
    con = open_index_ro(member.browser)
    try:
        info['bytes'] = con.execute(f'SELECT coalesce(sum(size),0) FROM {member.browser.F}').fetchone()[0]
    finally:
        con.close()
    return info


# --------------------------------------------------------------------------------------------------------- signature machinery
def signature(plan: sel.Plan, has_overrides: bool):
    """[(alias, SQL expression, param names)] of the grouping signature for a plan.  The expressions use f (file), d (directory) and
    o (override) aliases.  Everything not listed here cannot influence any rule, so it is not part of the group."""
    sig = [('dir_id', 'f.dir_id'), ('ext', 'f.ext'), ('sp', cc.special_sql('f.name_k'))]
    for i in range(len(plan.name_patterns)):
        sig.append((f'np{i}', f'(f.name_k GLOB :np{i})'))
    if plan.size_bounds:
        sig.append(('sseg', 'CASE WHEN f.size IS NULL THEN -1 ELSE ' + '+'.join(f'(f.size>={b})' for b in plan.size_bounds) + ' END'))
    else:
        sig.append(('sseg', '0'))
    if plan.uses_year:
        sig.append(('yr', f"coalesce(CAST(strftime('%Y', f.mtime/1000000000, 'unixepoch') AS INTEGER), {sel.NO_YEAR})"))
    else:
        sig.append(('yr', '0'))
    if plan.time_bounds:
        sig.append(('tseg', 'CASE WHEN f.mtime IS NULL THEN -1 ELSE ' + '+'.join(f'(f.mtime>={b})' for b in plan.time_bounds) + ' END'))
    else:
        sig.append(('tseg', '0'))
    sig.append(('ov', "coalesce(o.st,'')" if has_overrides else "''"))
    return sig


def _params(plan):
    return {f'np{i}': p for i, p in enumerate(plan.name_patterns)}


def _create_override_table(con, project, db_key, D, F=None):
    """TEMP table of this catalogue's individual decisions resolved to (directory id, EXACT file name); returns how many matched and how many
    are orphaned.  Legacy folded decisions are expanded to every spelling that folds to their key; exact decisions (DC6C) are written after
    them, so an exact decision outranks a legacy one for its own spelling."""
    F = F or re.sub(r'd(\d+)$', r'f\1', D)
    con.execute('DROP TABLE IF EXISTS temp.ov')
    con.execute('CREATE TEMP TABLE ov(dir_id INTEGER NOT NULL, name TEXT NOT NULL, st TEXT NOT NULL, PRIMARY KEY(dir_id,name)) WITHOUT ROWID')
    legacy, exact = project.overrides(db_key), project.exact_overrides(db_key)
    matched = 0
    for _, dir_k, name_k, state, _, _ in legacy:
        if con.execute(f'SELECT 1 FROM {D} WHERE dir_k=?', (dir_k,)).fetchone():
            matched += 1
            for dir_id, name in con.execute(f'SELECT f.dir_id,f.name FROM {F} f WHERE f.name_k=? AND f.dir_id IN (SELECT dir_id FROM {D} WHERE dir_k=?)', (name_k, dir_k)).fetchall():
                con.execute('INSERT OR REPLACE INTO temp.ov VALUES(?,?,?)', (dir_id, name, state))
    for _, dir_, name, state, _, _ in exact:
        r = con.execute(f'SELECT dir_id FROM {D} WHERE dir=?', (dir_,)).fetchone()
        if r:
            con.execute('INSERT OR REPLACE INTO temp.ov VALUES(?,?,?)', (r[0], name, state))
            matched += 1
    return matched, len(legacy) + len(exact) - matched


def _group_rows(con, browser, plan, has_ov, cancel, F=None, D=None):
    """Cursor over every signature of one catalogue (SQLite does the grouping); F/D override the table names (attached index)."""
    F, D = F or browser.F, D or browser.D
    sig = signature(plan, has_ov)
    cols = ', '.join(f'{expr} AS {alias}' for alias, expr in sig)
    group = ', '.join(str(i) for i in range(1, len(sig) + 1))      # positions: aliases would clash with the table columns
    join = 'LEFT JOIN temp.ov o ON o.dir_id=f.dir_id AND o.name=f.name' if has_ov else ''
    sql = (f'SELECT {cols}, d.dir_k AS dir_k, count(*) AS n, coalesce(sum(f.size),0) AS b, count(*)-count(f.size) AS u '
           f'FROM {F} f JOIN {D} d ON d.dir_id=f.dir_id {join} GROUP BY {group}')
    con.set_progress_handler(lambda: bool(cancel is not None and cancel.is_set()), 4000)
    cur = con.execute(sql, _params(plan))
    names = [c[0] for c in cur.description]
    return cur, names


def decide_group(plan, db_key, prefix, row, names):
    """(state, ref, content, mask, catrule) for one signature row (a tuple aligned with names)."""
    r = dict(zip(names, row))
    flags = tuple(bool(r[f'np{i}']) for i in range(len(plan.name_patterns)))
    size = plan.size_of_segment(r['sseg']) if plan.size_bounds else (0 if r['sseg'] == 0 else None)
    year = (None if r['yr'] == sel.NO_YEAR else r['yr']) if plan.uses_year else None
    mtime = plan.time_of_segment(r['tseg']) if plan.time_bounds else None
    F = plan.facts(db_key, prefix, r['dir_k'], r['ext'], r['sp'], flags, size, year, mtime)
    state, ref = plan.decide(F, r['ov'] or None)
    return state, ref, F['content'], F['mask'], F['catrule'], r


def compute_preview(project: sel.Project, db_key: str, member, progress=None, cancel=None, force=False) -> dict:
    """Exact Include/Exclude/Review aggregates for one catalogue under the project's current decision set.  Reuses a stored preview
    whose (rules hash, snapshot digest) still match."""
    rules_hash = project.rules_hash()
    digest = member.browser.meta.get('fingerprint', '')
    have = project.db.execute('SELECT digest FROM preview_meta WHERE db_key=? AND rules_hash=?', (db_key, rules_hash)).fetchone()
    if have and have[0] == digest and not force:
        return {'computed': False}
    started = time.monotonic()
    browser = member.browser
    plan = sel.Plan(project.rules())
    prefix = scope_prefix(browser)
    con = open_index_ro(browser)
    try:
        matched, orphan = _create_override_table(con, project, db_key, browser.D)
        total = con.execute(f'SELECT count(*) FROM {browser.F}').fetchone()[0]
        cur, names = _group_rows(con, browser, plan, matched > 0, cancel)
        acc: dict = {}
        files = nbytes = seen = 0
        while True:
            _check(cancel)
            batch = cur.fetchmany(20000)
            if not batch:
                break
            for row in batch:
                state, ref, content, mask, catrule, r = decide_group(plan, db_key, prefix, row, names)
                a = acc.setdefault((state, ref, content, mask, catrule), [0, 0, 0])
                a[0] += r['n']
                a[1] += r['b']
                a[2] += r['u']
                files += r['n']
                nbytes += r['b']
            seen += len(batch)
            if progress:
                progress(f'{files:,} of {total:,} occurrences evaluated')
    except sqlite3.OperationalError as exc:
        if cancel is not None and cancel.is_set():
            raise QueryCancelled('Selection calculation cancelled') from exc
        raise
    finally:
        con.close()
    if files != total:
        raise sel.SelectionError(f'Internal reconciliation failure: {files:,} occurrences evaluated, {total:,} in the index')
    with project.lock:
        project.db.execute('BEGIN IMMEDIATE')
        try:
            project.db.execute('DELETE FROM preview WHERE db_key=? AND rules_hash=?', (db_key, rules_hash))
            project.db.executemany('INSERT INTO preview VALUES(?,?,?,?,?,?,?,?,?,?)',
                                   ((db_key, rules_hash, st, ref, content, mask, catrule, n, b, u) for (st, ref, content, mask, catrule), (n, b, u) in acc.items()))
            project.db.execute('INSERT OR REPLACE INTO preview_meta VALUES(?,?,?,?,?,?,?,?)',
                               (db_key, rules_hash, digest, sel.utc_now(), files, nbytes, time.monotonic() - started, orphan))
            # keep only the three most recent decision sets per catalogue (instant undo/redo of recent rule edits)
            old = [r[0] for r in project.db.execute('SELECT rules_hash FROM preview_meta WHERE db_key=? ORDER BY computed_utc DESC LIMIT -1 OFFSET 3', (db_key,))]
            for h in old:
                project.db.execute('DELETE FROM preview WHERE db_key=? AND rules_hash=?', (db_key, h))
                project.db.execute('DELETE FROM preview_meta WHERE db_key=? AND rules_hash=?', (db_key, h))
            project.db.execute('COMMIT')
        except BaseException:
            project.db.execute('ROLLBACK')
            raise
    return {'computed': True, 'files': files, 'seconds': time.monotonic() - started, 'orphans': orphan}


# ---------------------------------------------------------------------------------------------------------------- source status
def source_status(project: sel.Project, members: dict, usable: dict) -> list:
    """One dict per project source: its coverage state and what is known about it.
    members: db_key -> cb.Member (or None); usable: db_key -> reason string when unavailable.
    state: 'current' | 'changed' (a newer or different snapshot than the one accepted) | 'unavailable' | 'excluded'."""
    out = []
    for (key, database, label, computer, mount, inv_id, vol_id, scan_id, digest, files, nbytes, status, participating, note,
         added, applied) in project.sources():
        m = members.get(key)
        entry = {'db_key': key, 'database': database, 'label': label, 'computer': computer, 'mount': mount, 'scan_id': scan_id,
                 'files': files, 'bytes': nbytes, 'scan_status': status, 'participating': bool(participating), 'note': note}
        if m is None or not m.ok:
            entry.update(state='unavailable', detail=usable.get(key) or 'The catalogue is not available')
        elif m.browser.meta.get('fingerprint', '') != digest:
            entry.update(state='changed', detail=f'A different snapshot is now the latest ({m.browser.meta.get("scan_id", "")[:8]} instead of '
                                                  f'{scan_id[:8]}, {int(m.browser.meta.get("rows", 0)):,} files instead of {files:,}). '
                                                  'Decisions are unchanged; use Refresh to accept the new snapshot.')
        else:
            entry.update(state='current', detail='')
        if not participating:
            entry['state'] = 'excluded'
            entry['detail'] = ('Excluded from estimates by the owner' + (f': {note}' if note else '')) + (
                f' (also {entry["detail"]})' if entry.get('detail') else '')
        if status and status != 'completed':
            entry['detail'] = (entry.get('detail', '') + ' ' if entry.get('detail') else '') + f'Scan status {status}: coverage is incomplete.'
        out.append(entry)
    return out


# --------------------------------------------------------------------------------------------------------------------- views
PREVIEW_DIMS = {
    'state': 'Selection summary (Include / Exclude / Review)',
    'catalogue': 'By catalogue',
    'content': 'By content type',
    'context': 'By storage context (primary)',
    'category': 'By DC6A category (advisory)',
    'rule': 'By effective rule',
}
PREVIEW_COLUMNS = ('Item', 'Files', 'Logical size', 'Include', 'Exclude', 'Review')
DIM_ORDER = ('state', 'catalogue', 'content', 'context', 'category', 'rule', 'rules', 'overrides', 'sources', 'dup',
             'dupg_size', 'dupg_name_size', 'dupg_name_size_mtime', 'dupg_path')
DIM_TITLES = {**PREVIEW_DIMS, 'rules': 'Rules (profile and owner) - priority order',
              'overrides': 'Individual occurrence decisions', 'sources': 'Catalogues, coverage and snapshot status',
              'dup': 'Duplicate candidates - summary (metadata only)',
              'dupg_size': 'Candidate groups: identical size (largest first)',
              'dupg_name_size': 'Candidate groups: identical name and size (largest first)',
              'dupg_name_size_mtime': 'Candidate groups: identical name, size and time (largest first)',
              'dupg_path': 'Candidate groups: repeated relative path (largest first)'}


def participating_keys(project):
    return [s[0] for s in project.sources() if s[12]]


def preview_rows(project: sel.Project, keys=None, stale_ok=False):
    """Raw aggregate rows of the CURRENT decision set for the participating (or given) catalogues.  With stale_ok, a catalogue
    that has no preview for the current decision set contributes its most recent earlier preview instead (shown as out of date)."""
    h = project.rules_hash()
    keys = participating_keys(project) if keys is None else keys
    if not keys:
        return []
    marks = ','.join('?' * len(keys))
    rows = project.db.execute(f'SELECT db_key,state,ref,content,mask,catrule,n,bytes,unknown FROM preview WHERE rules_hash=? AND db_key IN ({marks})',
                              [h, *keys]).fetchall()
    if stale_ok:
        have = {r[0] for r in project.db.execute(f'SELECT db_key FROM preview_meta WHERE rules_hash=? AND db_key IN ({marks})', [h, *keys])}
        for k in keys:
            if k not in have:
                last = project.db.execute('SELECT rules_hash FROM preview_meta WHERE db_key=? ORDER BY computed_utc DESC LIMIT 1', (k,)).fetchone()
                if last:
                    rows += project.db.execute('SELECT db_key,state,ref,content,mask,catrule,n,bytes,unknown FROM preview WHERE rules_hash=? AND db_key=?',
                                               (last[0], k)).fetchall()
    return rows


def preview_state(project, keys=None):
    """(fresh keys, stale keys) among the participating sources, relative to the current decision set."""
    h = project.rules_hash()
    keys = participating_keys(project) if keys is None else keys
    fresh = {r[0]: r[1] for r in project.db.execute('SELECT db_key,digest FROM preview_meta WHERE rules_hash=?', (h,))}
    return [k for k in keys if k in fresh], [k for k in keys if k not in fresh]


def human(n: int) -> str:
    n = int(n)
    if n < 1024:
        return f'{n} B'
    unit = min(4, (n.bit_length() - 1) // 10)
    return f"{n / 1024 ** unit:.2f} {('B', 'KiB', 'MiB', 'GiB', 'TiB')[unit]}"


def totals_by_state(rows):
    t = {s: [0, 0, 0] for s in sel.STATES}
    for _, state, _, _, _, _, n, b, u in rows:
        t[state][0] += n
        t[state][1] += b
        t[state][2] += u
    return t


def rule_labels_of(project):
    labels = {r.ref: ('owner: ' if r.origin == 'owner' else 'profile: ') + r.label + ('' if r.enabled else ' (disabled)') for r in project.rules()}
    labels['ov'] = 'Individual occurrence decision (owner)'
    labels['fallback'] = 'Fallback: no rule matched (Review)'
    return labels


def _group_key(dim_id, row, labels, rule_labels):
    db_key, state, ref, content, mask, catrule, n, b, u = row
    if dim_id == 'catalogue':
        return db_key, labels.get(db_key, db_key[:8])
    if dim_id == 'content':
        return content, dim.CONTENT_NAMES[content]
    if dim_id == 'context':
        p = dim.primary_context(mask)
        return p, dim.CONTEXT_NAMES[p]
    if dim_id == 'category':
        cat = cc.RULE[catrule].category
        return cat, cc.CATEGORY_NAMES[cat]
    if dim_id == 'rule':
        return ref, rule_labels.get(ref, ref)
    return state, sel.STATE_TITLES[state]


def view(project: sel.Project, dim_id, text_filter='', sort=-1, descending=True, page=0, page_size=100, keys=None, stale_ok=False):
    """(columns, [(key, six cells)], matching rows, rows in the dimension) for one aggregate dimension of the preview; sorting and
    filtering happen in Python because these dimensions have at most a few dozen rows."""
    keys = participating_keys(project) if keys is None else keys
    labels = {s[0]: s[2] for s in project.sources()}
    rule_labels = rule_labels_of(project)
    agg: dict = {}
    for row in preview_rows(project, keys, stale_ok):
        key, label = _group_key(dim_id, row, labels, rule_labels)
        a = agg.setdefault(key, {'label': label, **{s: [0, 0, 0] for s in sel.STATES}})
        a[row[1]][0] += row[6]
        a[row[1]][1] += row[7]
        a[row[1]][2] += row[8]
    items = []
    for key, a in agg.items():
        n = sum(a[s][0] for s in sel.STATES)
        b = sum(a[s][1] for s in sel.STATES)
        u = sum(a[s][2] for s in sel.STATES)
        items.append((key, a['label'], n, b, u, a))
    if text_filter.strip():
        needle = cb.fold(text_filter.strip().replace('*', ''))
        items = [i for i in items if needle in cb.fold(i[1])]
    if not 0 <= sort < len(PREVIEW_COLUMNS):
        sort, descending = 2, True
    sortkey = {0: lambda i: cb.fold(i[1]), 1: lambda i: i[2], 2: lambda i: i[3], 3: lambda i: i[5]['include'][0],
               4: lambda i: i[5]['exclude'][0], 5: lambda i: i[5]['review'][0]}[sort]
    items.sort(key=lambda i: (sortkey(i), str(i[0])), reverse=bool(descending))
    rows = []
    for key, label, n, b, u, a in items[page * page_size:(page + 1) * page_size]:
        cells = [label, f'{n:,}', human(b) + (f' (+{u:,} unknown)' if u else '')]
        cells += [f'{a[s][0]:,} files · {human(a[s][1])}' for s in sel.STATES]
        rows.append((key, cells))
    return list(PREVIEW_COLUMNS), rows, len(items), len(agg)


# ------------------------------------------------------------------------------------------------- drill-down specs / explanation
def drill_spec(dim_id: str, key: str, state: str = '') -> str:
    """BrowseQuery.inventory spec (parts joined by the unit separator) reproducing one preview row, optionally for one state."""
    parts = []
    if dim_id == 'catalogue':
        return ''     # catalogues are chosen in the cross-drive catalogue list instead
    if dim_id == 'content':
        parts.append(f'content:{key}')
    elif dim_id == 'context':
        parts.append(f'ctxp:{key}')
    elif dim_id == 'category':
        parts.append(f'cat:{key}')
    elif dim_id == 'rule':
        parts.append(f'selref:{key}')
    elif dim_id == 'state':
        parts.append(f'selstate:{key}')
    else:
        return ''
    if state in sel.STATES and dim_id != 'state':
        parts.append(f'selstate:{state}')
    return SEP.join(parts)


SEP = '\x1f'


def make_functions(project: sel.Project, db_key: str, scope_root: str):
    """SQLite functions evaluating the project's CURRENT decision set for single rows (used for drill-down in the browser and for
    explanations).  Returns (state_fn, ref_fn) taking (dir_k, name_k, ext, size, mtime) and, for exact decisions, the exact directory and name as
    two further arguments (the exact spelling outranks a legacy folded decision)."""
    plan = sel.Plan(project.rules())
    prefix = (scope_root.strip('/').lower() + '/') if scope_root.strip('/') else ''
    ov = {(d, n): s for _, d, n, s, _, _ in project.overrides(db_key)}
    ox = {(d, n): s for _, d, n, s, _, _ in project.exact_overrides(db_key)}
    cache: dict = {}

    def both(dir_k, name_k, ext, size, mtime, dir_=None, name=None):
        key = (dir_k, name_k, ext, size, mtime, dir_, name)
        hit = cache.get(key)
        if hit is None:
            if len(cache) > 200_000:
                cache.clear()
            special = cc.special_of(name_k)
            seg_size = size
            F = plan.facts(db_key, prefix, dir_k, ext, special, plan.flags_of_name(name_k), seg_size, sel.year_of_mtime(mtime) if plan.uses_year else None, mtime)
            hit = cache[key] = plan.decide(F, ox.get((dir_, name)) or ov.get((dir_k, name_k)))
        return hit
    return (lambda *a: both(*a)[0]), (lambda *a: both(*a)[1])


def explain_occurrence(project: sel.Project, browser, detail: dict, db_key: str) -> str:
    """One-line effective-rule explanation for a file occurrence (detail as returned by Browser.detail)."""
    prefix = scope_prefix(browser)
    name_k = cb.fold(detail['name'])
    dir_k = cb.fold(detail['directory'])
    ext = name_k[name_k.rfind('.'):] if name_k.rfind('.') > 0 else ''
    state_fn, ref_fn = make_functions(project, db_key, prefix)
    size = detail.get('size')
    mtime = detail.get('mtime_ns')
    state, ref = state_fn(dir_k, name_k, ext, size, mtime, detail['directory'], detail['name']), ref_fn(dir_k, name_k, ext, size, mtime, detail['directory'], detail['name'])
    rules = {r.ref: r for r in project.rules()}
    labels = {s[0]: s[2] for s in project.sources()}
    special = cc.special_of(name_k)
    full = (prefix + dir_k).strip('/')
    content = dim.content_of(ext, special)
    mask = dim.context_mask(full, ext, special)
    return (f'Project "{project.name}": {sel.describe_decision(rules, ref, state, labels)} | content type: {dim.CONTENT_NAMES[content]} | '
            f'storage context: {", ".join(dim.CONTEXT_NAMES[c] for c in dim.context_ids(mask))} | extension: {dim.EXT_CLASS_NAMES[dim.ext_class(ext)].lower()}')


# ----------------------------------------------------------------------------------- selecting from Inventory / preview rows
SELECTABLE = ('category', 'rule', 'extension', 'extclass', 'toplevel', 'dirname', 'year', 'size', 'catalogue', 'content', 'context')


def criteria_for(dim_id: str, key: str) -> dict:
    """The selection criteria that reproduce one Inventory / preview row, so that the owner can click Include / Exclude / Review
    without writing a rule.  Dimensions that describe data quality or file state cannot be turned into rules."""
    import catalogue_inventory as inv
    if dim_id == 'category':
        return {'category': [key]}
    if dim_id == 'rule':
        return {'rule': [key]}
    if dim_id == 'extension':
        return {'ext': [key]}
    if dim_id == 'extclass':
        return {'ext_class': [key]}
    if dim_id == 'toplevel':
        return {'relsubtree': [key]} if key else {'relpath': ['']}
    if dim_id == 'dirname':
        return {'dirname': [key]}
    if dim_id == 'year':
        if not key.lstrip('-').isdigit():
            raise sel.SelectionError('Files with an unknown modification time cannot be selected by year')
        return {'year_min': int(key), 'year_max': int(key)}
    if dim_id == 'size':
        if key == 'unknown':
            raise sel.SelectionError('Files with an unknown size cannot be selected by size range')
        lo, hi = inv.SIZE_BUCKETS[int(key)][1:]
        c = {'size_min': lo}
        if hi is not None:
            c['size_max'] = hi - 1
        return c
    if dim_id == 'catalogue':
        return {'catalogue': [key]}
    if dim_id == 'content':
        return {'content': [key]}
    if dim_id == 'context':
        return {'context': [key]}
    raise sel.SelectionError('This row describes data quality or file state, not something a selection rule can be based on')
