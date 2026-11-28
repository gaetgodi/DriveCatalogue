"""DC6B metadata-only duplicate CANDIDATES for the selected inventory of a consolidation project.

A candidate group is a set of file occurrences with matching catalogue metadata.  It is NOT a verified duplicate: no content is
read, no hash is computed and no drive is accessed.  Every occurrence is retained; nothing is marked redundant by this module.

Work is done in a disposable SQLite file beside the project; each portable index is attached read-only, one at a time.  The
selection (which occurrences take part) is the project's decision set evaluated per signature, joined back to the file rows in SQL,
so memory stays bounded and no file record is loaded into Python.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import time
from pathlib import Path

import catalogue_browse as cb
import catalogue_classify as cc
import catalogue_consolidation as con_
import catalogue_selection as sel
from active_catalogue import QueryCancelled

LEVELS = (
    ('size', 'Identical file size (size over 0)'),
    ('name_size', 'Identical file name and size'),
    ('name_size_mtime', 'Identical name, size and modification time'),
    ('path', 'Repeated relative path across catalogues'),
)
LEVEL_NAMES = dict(LEVELS)
GROUP_COLUMNS = {
    'size': ('Size', 'Copies', 'Catalogues', 'Surplus copies (upper bound)'),
    'name_size': ('File name', 'Size', 'Copies', 'Catalogues', 'Surplus copies (upper bound)'),
    'name_size_mtime': ('File name', 'Size', 'Modified', 'Copies', 'Catalogues', 'Surplus copies (upper bound)'),
    'path': ('Path (relative to each catalogue)', 'Size', 'Copies', 'Catalogues', 'Same size in every copy'),
}


def selection_hash(project: sel.Project, scope: str, keys) -> str:
    digests = {r[0]: r[8] for r in project.sources()}
    text = '|'.join([project.rules_hash(), scope] + [f'{k}:{digests.get(k, "")}' for k in sorted(keys)])
    return hashlib.sha1(text.encode()).hexdigest()[:20]


def summary(project: sel.Project, sel_hash: str):
    rows = project.db.execute('SELECT level,groups,files,bytes,surplus_files,surplus_bytes,cross_groups,cross_files,aux FROM dup_summary WHERE sel_hash=?',
                              (sel_hash,)).fetchall()
    order = [k for k, _ in LEVELS]
    return sorted(rows, key=lambda r: order.index(r[0]))


def summary_cells(rows):
    out = []
    for level, groups, files, nbytes, sfiles, sbytes, cgroups, cfiles, aux in rows:
        label = LEVEL_NAMES[level]
        if level == 'path':
            out.append((level, [label, f'{groups:,}', f'{files:,} files; {con_.human(nbytes)} (known sizes)',
                                f'{sfiles:,} files; {con_.human(sbytes)} where sizes are identical ({aux:,} of {groups:,} groups)', f'{groups:,} (by definition)']))
        else:
            out.append((level, [label, f'{groups:,}', f'{files:,} files; {con_.human(nbytes)}', f'{sfiles:,} files; up to {con_.human(sbytes)}',
                                f'{cgroups:,} groups; {cfiles:,} files']))
    return out


def compute(project: sel.Project, members: dict, scope='include', progress=None, cancel=None, force=False, work_dir=None):
    """Compute (or reuse) candidate statistics and the top groups for the participating, usable catalogues.  Returns (sel_hash, computed)."""
    if scope not in con_.DUP_SCOPES:
        raise sel.SelectionError('Unknown duplicate-candidate scope')
    keys = [k for k in con_.participating_keys(project) if k in members and members[k].ok]
    if not keys:
        raise sel.SelectionError('No participating catalogue is available')
    sh = selection_hash(project, scope, keys)
    if not force and project.db.execute('SELECT count(*) FROM dup_summary WHERE sel_hash=?', (sh,)).fetchone()[0] == len(LEVELS):
        return sh, False
    work = Path(work_dir) if work_dir else project.path.parent
    path = work / f'dc6b-dup-work-{os.getpid()}.tmp'
    for extra in (path, Path(str(path) + '-journal')):
        extra.unlink(missing_ok=True)
    started = time.monotonic()
    w = sqlite3.connect(path.as_uri(), uri=True, isolation_level=None, check_same_thread=False)

    def step(text):
        con_._check(cancel)
        if progress:
            progress(text)
    try:
        w.execute('PRAGMA journal_mode=OFF')
        w.execute('PRAGMA synchronous=OFF')
        w.execute('PRAGMA temp_store=FILE')
        w.execute('PRAGMA cache_size=-65536')
        w.set_progress_handler(lambda: bool(cancel is not None and cancel.is_set()), 4000)
        w.executescript('''
          CREATE TABLE s1(size INTEGER PRIMARY KEY, n INTEGER, nc INTEGER) WITHOUT ROWID;
          CREATE TABLE s2(name_k TEXT, size INTEGER, n INTEGER, nc INTEGER, PRIMARY KEY(name_k,size)) WITHOUT ROWID;
          CREATE TABLE s3(name_k TEXT, size INTEGER, mtime INTEGER, n INTEGER, nc INTEGER, PRIMARY KEY(name_k,size,mtime)) WITHOUT ROWID;
          CREATE TABLE nm(name_k TEXT PRIMARY KEY, nc INTEGER) WITHOUT ROWID;
          CREATE TABLE p(path_k TEXT PRIMARY KEY, n INTEGER, nc INTEGER, smin INTEGER, smax INTEGER) WITHOUT ROWID;''')
        plan = sel.Plan(project.rules())
        states = con_.DUP_SCOPES[scope]
        marks = ','.join(f"'{s}'" for s in states)
        total = len(keys)
        has_ov = {}
        # pass 0: per catalogue, evaluate every signature once and keep it as a join table (state per signature)
        for i, k in enumerate(keys):
            m = members[k]
            b = m.browser
            step(f'selecting occurrences - catalogue {i + 1} of {total}: {m.label}')
            w.execute('ATTACH DATABASE ? AS src', (b.sidecar.as_uri() + '?mode=ro',))
            try:
                matched, _ = con_._create_override_table(w, project, k, 'src.' + b.D)
                has_ov[k] = matched > 0
                sig = con_.signature(plan, has_ov[k])
                aliases = [a for a, _ in sig]
                w.execute(f'DROP TABLE IF EXISTS sig{i}')
                # typed, NOT NULL columns: without them SQLite cannot use the primary key for the join and builds an automatic index per pass
                types = {'dir_id': 'INTEGER', 'ext': 'TEXT', 'sp': 'TEXT', 'ov': 'TEXT'}
                coldefs = ', '.join(f'{a} {types.get(a, "INTEGER")} NOT NULL' for a in aliases)
                w.execute(f'CREATE TABLE sig{i}({coldefs}, st TEXT, PRIMARY KEY({", ".join(aliases)})) WITHOUT ROWID')
                cur, names = con_._group_rows(w, b, plan, has_ov[k], cancel, 'src.' + b.F, 'src.' + b.D)
                prefix = con_.scope_prefix(b)
                batch = cur.fetchmany(20000)
                rows = []
                while batch:
                    for row in batch:
                        state = con_.decide_group(plan, k, prefix, row, names)[0]
                        rows.append(tuple(row[names.index(a)] for a in aliases) + (state,))
                    batch = cur.fetchmany(20000)
                    step(f'selecting occurrences - catalogue {i + 1} of {total}: {m.label}')
                cur.close()
                w.execute('BEGIN')
                w.executemany(f'INSERT OR REPLACE INTO sig{i} VALUES({",".join("?" * (len(aliases) + 1))})', rows)
                w.execute('COMMIT')
            finally:
                w.execute('DETACH DATABASE src')

        def join_sql(i, k):
            sig = con_.signature(plan, has_ov[k])
            conds = ' AND '.join(f's.{a}={expr}' for a, expr in sig)
            # CROSS JOIN pins the loop order (file rows outer, signature lookup by primary key inner); without it SQLite may scan the file table once per signature
            return f'CROSS JOIN sig{i} s ON {conds}', ('LEFT JOIN temp.ov o ON o.dir_id=f.dir_id AND o.name=f.name' if has_ov[k] else '')

        def each(label, sql):
            for i, k in enumerate(keys):
                m = members[k]
                b = m.browser
                step(f'duplicate candidates - {label} - catalogue {i + 1} of {total}: {m.label}')
                w.execute('ATTACH DATABASE ? AS src', (b.sidecar.as_uri() + '?mode=ro',))
                try:
                    if has_ov[k]:
                        con_._create_override_table(w, project, k, 'src.' + b.D)
                    j, o = join_sql(i, k)
                    text = (sql.replace('{F}', 'src.' + b.F).replace('{D}', 'src.' + b.D).replace('{J}', f'{o} {j}')
                            .replace('{S}', f's.st IN ({marks})'))
                    w.execute(text, {**con_._params(plan), 'prefix': con_.scope_prefix(b)})
                finally:
                    w.execute('DETACH DATABASE src')

        each('sizes', 'INSERT INTO s1 SELECT f.size,count(*),1 FROM {F} f {J} WHERE f.size>0 AND {S} GROUP BY f.size '
                      'ON CONFLICT(size) DO UPDATE SET n=n+excluded.n,nc=nc+1')
        each('names and sizes', 'INSERT INTO s2 SELECT f.name_k,f.size,count(*),1 FROM {F} f CROSS JOIN s1 ON s1.size=f.size AND s1.n>1 {J} '
                                'WHERE f.size>0 AND {S} GROUP BY f.name_k,f.size ON CONFLICT(name_k,size) DO UPDATE SET n=n+excluded.n,nc=nc+1')
        each('names, sizes and times', 'INSERT INTO s3 SELECT f.name_k,f.size,f.mtime,count(*),1 FROM {F} f CROSS JOIN s2 ON s2.name_k=f.name_k AND s2.size=f.size AND s2.n>1 {J} '
                                       'WHERE f.size>0 AND f.mtime IS NOT NULL AND {S} GROUP BY f.name_k,f.size,f.mtime '
                                       'ON CONFLICT(name_k,size,mtime) DO UPDATE SET n=n+excluded.n,nc=nc+1')
        each('file names', 'INSERT INTO nm SELECT f.name_k,1 FROM {F} f {J} WHERE {S} GROUP BY f.name_k ON CONFLICT(name_k) DO UPDATE SET nc=nc+1')
        each('relative paths', "INSERT INTO p SELECT :prefix||(CASE WHEN d.dir_k='' THEN '' ELSE d.dir_k||'/' END)||f.name_k,count(*),1,min(f.size),max(f.size) "
                               "FROM {F} f CROSS JOIN {D} d ON d.dir_id=f.dir_id CROSS JOIN nm ON nm.name_k=f.name_k AND nm.nc>1 {J} WHERE {S} GROUP BY 1 "
                               "ON CONFLICT(path_k) DO UPDATE SET n=n+excluded.n,nc=nc+1,smin=min(smin,excluded.smin),smax=max(smax,excluded.smax)")
        step('duplicate candidates - summarising')
        out = []
        for level, table, where in (('size', 's1', 'n>1'), ('name_size', 's2', 'n>1'), ('name_size_mtime', 's3', 'n>1')):
            out.append((level,) + w.execute(
                f'SELECT count(*),coalesce(sum(n),0),coalesce(sum(n*size),0),coalesce(sum(n-1),0),coalesce(sum((n-1)*size),0),'
                f'coalesce(sum(nc>1),0),coalesce(sum(CASE WHEN nc>1 THEN n ELSE 0 END),0),0 FROM {table} WHERE {where}').fetchone())
        out.append(('path',) + w.execute(
            'SELECT count(*),coalesce(sum(n),0),coalesce(sum(CASE WHEN smin IS NOT NULL THEN n*smin ELSE 0 END),0),coalesce(sum(n-1),0),'
            'coalesce(sum(CASE WHEN smin=smax THEN (n-1)*smin ELSE 0 END),0),count(*),coalesce(sum(n),0),coalesce(sum(smin=smax),0) FROM p WHERE nc>1').fetchone())
        step('duplicate candidates - largest groups')
        groups = []
        for level, table, cols, order in (
                ('size', 's1', "'', size, NULL, ''", '(n-1)*size'),
                ('name_size', 's2', "name_k, size, NULL, ''", '(n-1)*size'),
                ('name_size_mtime', 's3', "name_k, size, mtime, ''", '(n-1)*size'),
                ('path', 'p', "'', smin, NULL, path_k", '(n-1)*coalesce(smin,0)')):
            extra = '' if level != 'size' else ''
            for rank, row in enumerate(w.execute(f'SELECT {cols}, n, nc FROM {table} WHERE ' + ('nc>1' if level == 'path' else 'n>1') +
                                                f' ORDER BY {order} DESC, 1, 2 LIMIT {con_.TOP_GROUPS}'), 1):
                name_k, size, mtime, path_k, n, nc = row
                groups.append((level, rank, name_k, size, mtime, path_k, n, nc, (n - 1) * (size or 0)))
    except sqlite3.OperationalError as exc:
        if cancel is not None and cancel.is_set():
            raise QueryCancelled('Selection calculation cancelled') from exc
        raise
    finally:
        w.close()
        for extra in (path, Path(str(path) + '-journal')):
            extra.unlink(missing_ok=True)
    now = sel.utc_now()
    with project.lock:
        project.db.execute('BEGIN IMMEDIATE')
        try:
            project.db.execute('DELETE FROM dup_summary WHERE sel_hash=?', (sh,))
            project.db.execute('DELETE FROM dup_group WHERE sel_hash=?', (sh,))
            project.db.executemany('INSERT INTO dup_summary VALUES(?,?,?,?,?,?,?,?,?,?,?)', ((sh, r[0], *r[1:9], now) for r in out))
            project.db.executemany('INSERT INTO dup_group VALUES(?,?,?,?,?,?,?,?,?,?)', ((sh, *g) for g in groups))
            # keep results for the three most recent selections only
            old = [r[0] for r in project.db.execute('SELECT sel_hash FROM dup_summary GROUP BY sel_hash ORDER BY max(computed_utc) DESC LIMIT -1 OFFSET 3')]
            for h in old:
                project.db.execute('DELETE FROM dup_summary WHERE sel_hash=?', (h,))
                project.db.execute('DELETE FROM dup_group WHERE sel_hash=?', (h,))
            project.db.execute('COMMIT')
        except BaseException:
            project.db.execute('ROLLBACK')
            raise
    return sh, True


def _hex(text: str) -> str:
    return text.encode('utf-8').hex()


def group_spec(level, name_k, size, mtime, path_k) -> str:
    """Browser inventory spec that lists every member occurrence of one candidate group (across all catalogues)."""
    if level == 'size':
        return f'dupsize:{size}'
    if level == 'name_size':
        return f'dupns:{size}:{_hex(name_k)}'
    if level == 'name_size_mtime':
        return f'dupnsm:{size}:{mtime}:{_hex(name_k)}'
    return f'duppath:{_hex(path_k)}'


def group_rows(project: sel.Project, sel_hash: str, level: str, text_filter='', sort=-1, descending=True, page=0, page_size=100):
    """(columns, [(group key, cells)], matching): the stored largest groups of one level, filtered, sorted and paged."""
    cols = GROUP_COLUMNS[level]
    rows = project.db.execute('SELECT rank,name_k,size,mtime,path_k,n,nc,surplus_bytes FROM dup_group WHERE sel_hash=? AND level=? ORDER BY rank',
                              (sel_hash, level)).fetchall()
    if text_filter.strip():
        needle = cb.fold(text_filter.strip().replace('*', ''))
        rows = [r for r in rows if needle in r[1] or needle in r[4]]

    def cells(r):
        rank, name_k, size, mtime, path_k, n, nc, surplus = r
        sz = con_.human(size) if size is not None else 'unknown'
        if level == 'size':
            return [sz, f'{n:,}', f'{nc:,}', f'{n - 1:,} copies; up to {con_.human(surplus)}']
        if level == 'name_size':
            return [name_k, sz, f'{n:,}', f'{nc:,}', f'{n - 1:,} copies; up to {con_.human(surplus)}']
        if level == 'name_size_mtime':
            when = ''
            try:
                when = str(sel._dt.datetime(1970, 1, 1) + sel._dt.timedelta(seconds=mtime // 1_000_000_000))[:19]
            except (OverflowError, ValueError, TypeError):
                when = str(mtime)
            return [name_k, sz, when, f'{n:,}', f'{nc:,}', f'{n - 1:,} copies; up to {con_.human(surplus)}']
        return [path_k, sz, f'{n:,}', f'{nc:,}', 'yes' if surplus else 'sizes differ or unknown']
    keyfn = {
        'size': (lambda r: r[2] or 0, lambda r: r[5], lambda r: r[6], lambda r: r[7]),
        'name_size': (lambda r: r[1], lambda r: r[2] or 0, lambda r: r[5], lambda r: r[6], lambda r: r[7]),
        'name_size_mtime': (lambda r: r[1], lambda r: r[2] or 0, lambda r: r[3] or 0, lambda r: r[5], lambda r: r[6], lambda r: r[7]),
        'path': (lambda r: r[4], lambda r: r[2] or 0, lambda r: r[5], lambda r: r[6], lambda r: r[7]),
    }[level]
    if 0 <= sort < len(keyfn):
        rows.sort(key=lambda r: (keyfn[sort](r), r[0]), reverse=bool(descending))
    chosen = rows[page * page_size:(page + 1) * page_size]
    return list(cols), [(f'{r[0]}', cells(r), group_spec(level, r[1], r[2], r[3], r[4])) for r in chosen], len(rows)
