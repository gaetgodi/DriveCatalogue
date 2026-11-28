"""DC6D2A information discovery engine: collects the occurrences that match a cross-catalogue search as binary columns, lets J (catalogue_discover.ijs)
group them and summarise the sources, and reads back small result pages.

Division of work (see DC6D2A_DISCOVERY.md): SQLite (each catalogue's portable browser index) selects and indexes the matching rows; Python
collects the columns (dense ids for names) and formats pages; J does grouping, statistics, ordering, the source summaries and rankings.
Nothing here opens a drive, a source file or a catalogue for writing; groups are built from catalogue metadata only and are never
described as verified identical content."""
from __future__ import annotations

import subprocess
import threading
from array import array
from pathlib import Path

import catalogue_acquire as acq

HERE = Path(__file__).resolve().parent
J_DISCOVER = HERE / 'catalogue_discover.ijs'
MODES = ('occ', 'name', 'namesize', 'namesizedate', 'catalogue')
SORTS = ('name', 'count', 'sources', 'size', 'modified', 'bytes')
RANKS = ('occ', 'groups', 'bytes')
GCOLS = ('first', 'start', 'cnt', 'nsrc', 'nspell', 'smin', 'smax', 'shas', 'tmin', 'tmax', 'thas', 'bytes', 'nunk', 'nrk')
SRCCOLS = ('src', 'occ', 'grp', 'bytes', 'tmin', 'tmax', 'thas', 'nunk')
COLUMNS = ('src', 'row', 'nam', 'exa', 'siz', 'mtm', 'mkn', 'nrk')


class DiscoveryError(Exception):
    pass


class Cancelled(Exception):
    pass


def read_slice(path, start, count) -> array:
    """`count` int64 values from position `start` of a column file (only that slice is read)."""
    a = array('q')
    size = Path(path).stat().st_size // 8
    n = max(0, min(count, size - start))
    if n:
        with open(path, 'rb') as f:
            f.seek(8 * start)
            a.fromfile(f, n)
    return a


def read_all(path) -> array:
    return read_slice(path, 0, Path(path).stat().st_size // 8)


def pick(path, indices) -> list:
    """Values of a column file at the given positions."""
    out = []
    with open(path, 'rb') as f:
        for i in indices:
            f.seek(8 * i)
            out.append(int.from_bytes(f.read(8), 'little', signed=True))
    return out


class Result:
    """One collected search: the column files and the dictionaries needed to print names."""

    def __init__(self, workdir, members, exnames, n, query_text):
        self.workdir = Path(workdir)
        self.members = members          # usable catalogue members, in source-index order
        self.exnames = exnames          # exact spelling per exact-name id
        self.n = n
        self.query_text = query_text
        self.mode = self.sort = ''
        self.desc = 0
        self.tot = {}
        self.groups = 0

    def col(self, name):
        return self.workdir / f'{name}.bin'


def collect(members, q, workdir, progress=None, cancel: threading.Event | None = None) -> Result:
    """Run the search in every usable catalogue and write the matching occurrences as columns.  `members` are cb.Member objects."""
    import sys
    assert sys.byteorder == 'little'
    say = progress or (lambda t: None)
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    usable = sorted((m for m in members if m.ok), key=lambda m: (m.label.lower(), m.database.lower()))
    cols = {name: array('q') for name in COLUMNS}
    fold, exact, exnames, folded_names = {}, {}, [], []
    total = 0
    for ordinal, m in enumerate(usable):
        b = m.browser
        clauses, args, needs_dir = b._where(q)
        sql = (f'SELECT f.id,f.name,f.name_k,coalesce(f.size,-1),f.mtime FROM {b.F} f'
               + (f' JOIN {b.D} d ON d.dir_id=f.dir_id' if needs_dir else '') + (' WHERE ' + ' AND '.join(clauses) if clauses else ''))
        cur = b._run(sql, args, cancel, seconds=24 * 3600)
        c_src, c_row, c_nam, c_exa, c_siz, c_mtm, c_mkn = (cols[k] for k in COLUMNS[:7])
        while True:
            rows = cur.fetchmany(100_000)
            if not rows:
                break
            if cancel is not None and cancel.is_set():
                raise Cancelled('Search cancelled')
            for rid, name, name_k, size, mtime in rows:
                fid = fold.get(name_k)
                if fid is None:
                    fid = fold[name_k] = len(folded_names)
                    folded_names.append(name_k)
                eid = exact.get(name)
                if eid is None:
                    eid = exact[name] = len(exnames)
                    exnames.append(name)
                c_src.append(ordinal)
                c_row.append(rid)
                c_nam.append(fid)
                c_exa.append(eid)
                c_siz.append(size)
                if mtime is None:
                    c_mtm.append(0)
                    c_mkn.append(0)
                else:
                    c_mtm.append(mtime)
                    c_mkn.append(1)
            total += len(rows)
            say(f'Collecting matches: {total:,} occurrences, catalogue {ordinal + 1} of {len(usable)}')
    order = sorted(range(len(folded_names)), key=folded_names.__getitem__)
    rank = array('q', bytes(8 * len(order)))
    for position, fid in enumerate(order):
        rank[fid] = position
    nam = cols['nam']
    cols['nrk'] = array('q', (rank[f] for f in nam))
    for name in COLUMNS:
        with open(workdir / f'{name}.bin', 'wb') as f:
            cols[name].tofile(f)
    return Result(workdir, usable, exnames, total, '')


def run_j(jbin, workdir, *request, timeout=3600):
    """Run catalogue_discover.ijs (mode and arguments in `request`) over the column files in workdir."""
    from catalogue_runtime_profile import isolated_command
    workdir, jbin = Path(workdir), Path(jbin)
    if not (jbin / 'jconsole.exe').is_file():
        raise DiscoveryError(f'The J engine was not found ({jbin}); grouping and source summaries cannot be calculated.')
    for n in ('done.txt', 'error.txt'):
        (workdir / n).unlink(missing_ok=True)
    (workdir / 'request.txt').write_text('\t'.join(map(str, request)), encoding='ascii')

    def quoted(path):
        return str(path).replace('\\', '/').replace("'", "''")
    script = workdir / 'run.ijs'
    script.write_text(f"load '{quoted(acq.J_SCRIPT)}'\nload '{quoted(J_DISCOVER)}'\ndsc_main_dcdisc_ '{quoted(workdir)}'\n2!:55 ]0\n", encoding='utf-8')
    cmd = isolated_command(jbin, 'jconsole.exe', script, workdir)
    try:
        subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as exc:
        raise DiscoveryError('The J engine did not finish in time.') from exc
    if not (workdir / 'done.txt').is_file():
        detail = (workdir / 'error.txt').read_text(encoding='utf-8', errors='replace') if (workdir / 'error.txt').is_file() else 'no result'
        raise DiscoveryError(f'The J engine failed: {detail.strip()[:400]}')


def group(res: Result, jbin, mode='name', sort='name', desc=False):
    """Group and order the collected occurrences in J.  Mode: occ | name | namesize | namesizedate | catalogue."""
    if mode not in MODES or sort not in SORTS:
        raise DiscoveryError('Unsupported grouping or sort')
    run_j(jbin, res.workdir, 'group', mode, sort, 1 if desc else 0)
    res.mode, res.sort, res.desc = mode, sort, int(bool(desc))
    t = read_all(res.col('tot'))
    res.tot = dict(zip(('occurrences', 'groups', 'sources', 'bytes', 'unknown_sizes', 'tmin', 'tmax', 'tknown', 'spellings'), t))
    res.groups = res.tot['groups']
    return res


def group_page(res: Result, page, size) -> list:
    """Group records of one page, in display order: [(group number, {column: value})]."""
    k = len(GCOLS)
    a = read_slice(res.col('gout'), page * size * k, size * k)
    return [(page * size + i // k, dict(zip(GCOLS, a[i:i + k]))) for i in range(0, len(a), k)]


def sources(res: Result, jbin, selected_groups, rankby='occ', only_source=-1, cap=500):
    """Source summaries for the information of interest (the given display group numbers; empty = every group of the search), ranked.
    Returns (rows, selected_groups, selected_occurrences, occurrence indices)."""
    if rankby not in RANKS:
        raise DiscoveryError('Unsupported ranking')
    a = array('q', (int(g) for g in selected_groups))
    with open(res.col('selg'), 'wb') as f:
        a.tofile(f)
    run_j(jbin, res.workdir, 'sources', rankby, int(only_source), int(cap))
    k = len(SRCCOLS)
    flat = read_all(res.col('srcout'))
    rows = [dict(zip(SRCCOLS, flat[i:i + k])) for i in range(0, len(flat), k)]
    tot = read_all(res.col('seltot'))
    ng, no = (tot[0], tot[1]) if len(tot) >= 2 else (0, 0)
    res.filtered = tot[2] if len(tot) >= 3 else 0          # occurrences of the selection after the catalogue filter (before the cap)
    return rows, ng, no, list(read_all(res.col('occsel')))
