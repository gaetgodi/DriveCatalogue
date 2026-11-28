"""Browse helper for native JQt: serves database-backed catalogue queries to the J worker.

Never launches or supervises J, never scans, never touches a physical drive.  Protocol (all in the private
session directory, ASCII only; every text value is hex-encoded UTF-8 so file names survive unchanged):

  worker -> service:  browse-request.txt (lines "key<TAB>hex") then empty browse-request.ready
  service -> worker:  browse-reply.txt  then empty browse-reply.ready
  reply lines: "OK" | "ERR<TAB>hex"; "S<TAB>key<TAB>hex" (text); "N<TAB>key<TAB>number";
               "R<TAB>id<TAB>hexname<TAB>hexdir<TAB>hexsize<TAB>hexmodified<TAB>hexstate" (page row);
               "C<TAB>hexpath<TAB>files<TAB>bytes" (child folder)
Progress for long operations goes to progress.txt; the GUI's existing Cancel creates the session file
"cancel", which this service honours.
"""
import argparse
import ctypes
import math
import sqlite3
import sys
import threading
import time
import traceback
from ctypes import wintypes
from pathlib import Path

import catalogue_browse as cb
import catalogue_classify as cc
import catalogue_inventory as inv
import catalogue_consolidation as cons
import catalogue_consolidation_service as cons_service
import catalogue_selection as sel
import catalogue_sync
import catalogue_sync_service as sync_service
import catalogue_catsel_service as catsel_service
import catalogue_repository as repository
import catalogue_repository_service as repo_service
import catalogue_acquire_service as acquire_service
import catalogue_discovery_service as discovery_service
import catalogue_acquire
import catalogue_discovery
from active_catalogue import ActiveCatalogue, QueryCancelled


def human(n: int) -> str:
    if n < 1024:
        return f'{n} B'
    unit = min(4, int(math.log(n, 1024)))
    return f"{n / 1024 ** unit:.2f} {('B', 'KiB', 'MiB', 'GiB', 'TiB')[unit]}"


def fmt_total(t):
    count, size, unknown = t
    return f'{count} file records; {human(size)} logical size; {unknown} unknown sizes'


def exact_total(t):
    count, size, unknown = t
    return f'{count} file records; {size} logical bytes; {unknown} unknown sizes'


def hx(text) -> str:
    return str(text).encode('utf-8', 'surrogatepass').hex().upper()


def unhx(text: str) -> str:
    return bytes.fromhex(text).decode('utf-8', 'replace')


SORT_NAMES = {'filename': 'name', 'folder': 'folder', 'size': 'size', 'modified': 'modified', 'state': 'state',
              'extension': 'extension'}


class Engine(cons_service.ConsolidationOps, sync_service.SyncOps, catsel_service.CatselOps, repo_service.RepoOps, acquire_service.AcquireOps, discovery_service.DiscoveryOps):
    """One open snapshot.  All methods return reply lines."""

    def __init__(self, session: Path, cache_dir=None):
        self.session = session
        self.cache_dir = cache_dir
        self.browser: cb.Browser | None = None
        self.catalogue = None
        self.snap = None
        self.coverage_text = ''
        self.last_totals = ''
        self.cancel = threading.Event()

    # -- helpers
    def progress(self, text):
        try:
            (self.session / 'progress.txt').write_text(text, encoding='utf-8')
        except OSError:
            pass

    def watch_cancel(self):
        if (self.session / 'cancel').exists():
            self.cancel.set()

    def close(self):
        if self.browser:
            self.browser.close()
        self.browser = None

    def close_all(self):
        self.close()
        for m in getattr(self, 'ms_cache', {}).values():
            if m.browser:
                m.browser.close()
        self.ms_cache = {}
        if getattr(self, 'inv_store', None) is not None:
            self.inv_store.close()
            self.inv_store = None
        self._cons_close()
        self._repo_close()

    # -- operations
    def op_snapshots(self, a):
        """Recorded snapshots of an active catalogue; 'active 0' lets the J engine handle anything else."""
        try:
            snaps = cb.list_snapshots(a['database'])
        except cb.BrowseError as exc:
            return ['OK', 'N	active	0', f'N	derived	{int(cb.is_derived_index(a["database"]))}', f'S	reason	{hx(str(exc))}']
        lines = ['OK', 'N	active	1']
        for s in snaps:
            lines.append('P	%s	%s	%s	%s	%s' % (hx(s.inventory_id), hx(s.scope_id), hx(s.scan_id), hx(s.label()), hx(s.mount)))
        return lines

    def op_open(self, a):
        self.close()
        self.cancel.clear()
        database = a['database']
        snapshots = cb.list_snapshots(database)
        snap = next((s for s in snapshots if s.scan_id == a['scan'] and s.scope_id == a['scope']), None)
        if snap is None:
            raise cb.BrowseError('The selected snapshot is not recorded in this catalogue')
        started = time.monotonic()

        def progress(info):
            self.watch_cancel()
            if self.cancel.is_set():
                raise QueryCancelled('Index construction cancelled')
            if info['phase'] == 'files' or info['phase'] == 'directories':
                self.progress(f"Building the browser index (one-time, from the recorded catalogue only): {info['phase']} "
                              f"{info['done']:,} of {info['total']:,} • {time.monotonic() - started:.0f} s")
            else:
                self.progress(f"Building the browser index: {info['phase']} • {time.monotonic() - started:.0f} s")
        self.progress('Checking the browser index for this snapshot')
        report = cb.ensure_index(database, snap, self.cache_dir, progress=progress, cancel=self.cancel)
        self.browser = cb.Browser(report.path, scan_id=snap.scan_id)
        self.catalogue = ActiveCatalogue(database)
        self.snap = snap
        self.report = report
        self.coverage_text = self._coverage()
        lines = ['OK']
        lines.append(f"S\tdescription\t{hx(self._provenance_text())}")
        lines.append(f"N\trows\t{self.browser.row_count}")
        lines.append(f"N\tbuilt\t{0 if report.reused else 1}")
        lines.append(f"N\tbuild_seconds\t{report.seconds:.2f}")
        return lines

    def _coverage(self):
        with self.catalogue.connection() as db:
            status = db.execute('SELECT status FROM scan WHERE scan_id=?', (self.snap.scan_id,)).fetchone()[0]
            errors = db.execute('SELECT count(*) FROM scan_error WHERE scan_id=?', (self.snap.scan_id,)).fetchone()[0]
            cov = db.execute('SELECT outcome,count(*) FROM scan_coverage WHERE scan_id=? GROUP BY outcome', (self.snap.scan_id,)).fetchall()
        text = (f'Recorded status: {status} | {errors} scan errors | Unobserved is not missing. '
                'Logical bytes are not disk allocation. Last-known sizes include missing/unknown records.')
        for outcome, n in cov:
            text += f' | {outcome}: {n}'
        self.scan_status, self.scan_errors = status, errors
        return text

    def _provenance_text(self):
        m = self.browser.meta
        return '\n'.join([
            f'Catalogue file: {self.catalogue.path}',
            f'Source inventory: {self.snap.inventory_id}',
            f'Scan: {self.snap.scan_id} (scope {self.snap.scope_id}, root "{m.get("scope_root", "")}")',
            f'Computer: {m.get("computer", "")}; recorded mount: {m.get("mount", "")}',
            f'Snapshot status: {self.snap.status}; started {self.snap.started_at}',
            f'Browser index (derived, kept beside the catalogue; safe to delete): {self.browser.sidecar} — {self.browser.row_count} files, '
            f'{m.get("directories", "?")} directories, built {m.get("built_utc", "?")}',
            'Sizes are LOGICAL file sizes recorded at scan time, not physical disk consumption.',
            'No live source files are accessed.'])

    def _query(self, a) -> cb.BrowseQuery:
        directory = a.get('dir')
        sort = SORT_NAMES.get(a.get('sort', 'Filename').lower(), 'name')
        state = a.get('state', '')
        return cb.BrowseQuery(
            name=a.get('name', ''), path=a.get('path', ''), extension=a.get('extension', ''),
            size_min=cb.parse_size(a.get('low')), size_max=cb.parse_size(a.get('high')),
            date_from=a.get('start', ''), date_to=a.get('finish', ''), state=state,
            hide_system=a.get('hide', '0') == '1', sort=sort, descending=a.get('descending', '0') == '1',
            directory=directory if directory is not None else '', recursive=a.get('recursive', '1') == '1',
            inventory=a.get('inventory', ''))

    def op_query(self, a):
        if not self.browser:
            raise cb.BrowseError('No snapshot is open')
        self.cancel.clear()
        q = self._query(a)
        page_no = int(a.get('page', '0'))
        size = int(a.get('pagesize', '100'))
        self.progress('Querying the browser index')
        pg = self.browser.page(q, page_no, size, cancel=self.cancel)
        directory = q.directory or ''
        totals = self.browser.folder_totals(directory) or ((0, 0, 0),) * 3
        display = directory or '(root)'
        known = sum(r['size'] for r in pg.rows if r['size'] is not None)
        unknown_rows = sum(1 for r in pg.rows if r['size'] is None)
        page_total = (len(pg.rows), known, unknown_rows)
        selected = (pg.total, pg.total_bytes, pg.unknown_sizes)
        totaltext = (f'Folder {display} (all filters ignored) | Direct: {fmt_total(totals[0])} | '
                     f'Descendants only: {fmt_total(totals[1])} | Combined: {fmt_total(totals[2])}')
        selectiontext = f'Filtered (all pages): {fmt_total(selected)} | Displayed page {page_no + 1}: {fmt_total(page_total)}'
        self.last_totals = (f'Direct: {exact_total(totals[0])}\nDescendants only: {exact_total(totals[1])}\n'
                            f'Combined: {exact_total(totals[2])}\nFiltered (all pages): {exact_total(selected)}\n'
                            f'Displayed page: {exact_total(page_total)}')
        lines = ['OK', f'S\ttotaltext\t{hx(totaltext)}', f'S\tselectiontext\t{hx(selectiontext)}',
                 f'S\tcoverage\t{hx(self.coverage_text)}', f'N\tmatchcount\t{pg.total}',
                 f'N\tquery_seconds\t{pg.seconds:.3f}', f'N\taggregate_seconds\t{pg.aggregate_seconds:.3f}']
        for r in pg.rows:
            size = 'Unknown' if r['size'] is None else human(r['size'])
            lines.append('R\t%d\t%s\t%s\t%s\t%s\t%s' % (r['id'], hx(r['name']), hx(r['directory'] or '(root)'), hx(size),
                                                       hx(r['modified'] + (' UTC' if r['mtime_ns'] is not None else '')), hx(r['state'])))
        for path, n, b, u in self.browser.children(directory):
            lines.append('C\t%s\t%d\t%d' % (hx(path), n, b))
        return lines

    def _node_lines(self, parent, nodes):
        return ['K	%s	%s	%s	%d	%d	%d	%d' % (hx(parent), hx(path), hx(name), sn, sb, hc, dn) for path, name, sn, sb, hc, dn in nodes]

    def op_tree(self, a):
        """Children of one directory for the lazy tree (also the root node's totals when asked for the root)."""
        if not self.browser:
            raise cb.BrowseError('No snapshot is open')
        parent = a.get('dir', '')
        lines = ['OK'] + self._node_lines(parent, self.browser.tree_nodes(parent))
        totals = self.browser.folder_totals('')
        if parent == '' and totals:
            lines.append(f'N	root_files	{totals[2][0]}')
            lines.append(f'N	root_bytes	{totals[2][1]}')
        return lines

    def op_locate(self, a):
        if not self.browser:
            raise cb.BrowseError('No snapshot is open')
        filtered = a.get('filtered', '0') == '1'
        info = self.browser.locate(int(a['id']), SORT_NAMES.get(a.get('sort', 'Filename').lower(), 'name'),
                                   a.get('descending', '0') == '1', self._query(a) if filtered else None)
        lines = ['OK', f"S	directory	{hx(info['directory'])}", f"N	position	{info['position']}",
                 f"N	direct_files	{info['direct_files']}"]
        for parent, nodes in info['nodes'].items():
            lines += self._node_lines(parent, nodes)
        return lines

    # -- DC5: cross-catalogue search (each catalogue keeps its own portable index; results are merged on the fly)
    def _registry_entries(self):
        import json
        try:
            directory = Path((self.session / 'catalogue-directory.txt').read_text(encoding='utf-8').strip())
            data = json.loads((directory / 'catalogues.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return []
        seen, out = set(), []
        for entry in data.get('catalogues', []):
            db = str(entry.get('database', ''))
            if db and db.lower() not in seen and not cb.is_derived_index(db):
                seen.add(db.lower())
                out.append(entry)
        return out

    def op_mscatalogues(self, a):
        lines = ['OK']
        for e in self._registry_entries():
            db = str(e['database'])
            status = 'ok' if Path(db).exists() else 'missing'
            label = Path(db).name[:-len('.sqlite')] if db.lower().endswith('.sqlite') else Path(db).name
            lines.append('Q\t%s\t%s\t%s\t%s\t%s' % (hx(db), hx(label), hx(e.get('computer_name', '')), hx(e.get('old_mount', '')), status))
        return lines

    def _members(self, a):
        dbs = [d for d in a.get('dbs', '').split('\n') if d]
        if not hasattr(self, 'ms_cache'):
            self.ms_cache = {}
        for i, db in enumerate(dbs, 1):
            member = self.ms_cache.get(db)
            if member is None or (member.ok and not Path(db).exists()):
                self.progress(f'Preparing catalogue {i} of {len(dbs)} for cross-drive search: {Path(db).name}')
                member = cb.open_member(db, self.cache_dir, progress=lambda info, i=i: (self.watch_cancel(), self.progress(
                    f"Building the browser index for catalogue {i} of {len(dbs)}: {info['phase']} {info['done']:,} of {info['total']:,}")),
                    cancel=self.cancel)
                self.ms_cache[db] = member
        return dbs, [self.ms_cache[d] for d in dbs]

    def _msquery(self, a):
        import dataclasses
        return dataclasses.replace(self._query(a), directory=None, recursive=True)

    def op_ms_prepare(self, a):
        self.cancel.clear()
        dbs, members = self._members(a)
        lines = ['OK']
        for db, m in zip(dbs, members):
            lines.append('U\t%s\t%s' % (hx(db), 'ok' if m.ok else hx(m.error)))
        return lines

    def _ms_counts_lines(self, q, dbs, members):
        search = cb.MultiSearch(members)
        lines, total, nbytes, unknown = [], 0, 0, 0
        counted = {c[0].database: c for c in search.counts(q, None, self.cancel)}
        for db, m in zip(dbs, members):
            if m.ok:
                _, n, b, u = counted[m.database]
                total, nbytes, unknown = total + n, nbytes + b, unknown + u
                lines.append('U\t%s\tok\t%d\t%d\t%d' % (hx(db), n, b, u))
            else:
                lines.append('U\t%s\t%s\t0\t0\t0' % (hx(db), hx(m.error)))
        lines += [f'N\ttotal\t{total}', f'N\tbytes\t{nbytes}', f'N\tunknown\t{unknown}']
        return lines, total, nbytes, unknown

    def op_mscount(self, a):
        self.cancel.clear()
        dbs, members = self._members(a)
        lines, *_ = self._ms_counts_lines(self._msquery(a), dbs, members)
        return ['OK'] + lines

    def op_mspage(self, a):
        self.cancel.clear()
        dbs, members = self._members(a)
        q = self._msquery(a)
        page_no, size = int(a.get('page', '0')), int(a.get('pagesize', '100'))
        count_lines, total, nbytes, unknown = self._ms_counts_lines(q, dbs, members)
        search = cb.MultiSearch(members)
        rows = search.page(q, None, page_no, size, self.cancel)
        usable = sum(1 for m in members if m.ok)
        failed = [m for m in members if not m.ok]
        totaltext = (f'Cross-drive search | {usable} catalogue(s) searched' + (f' | {len(failed)} unavailable (see Summary)' if failed else '')
                     + f' | {fmt_total((total, nbytes, unknown))}')
        known = sum(r['size'] for _, r in rows if r['size'] is not None)
        selectiontext = (f'Matches (all pages, all selected catalogues): {fmt_total((total, nbytes, unknown))} | Displayed page {page_no + 1}: '
                         f'{fmt_total((len(rows), known, sum(1 for _, r in rows if r["size"] is None)))}')
        coverage = 'Each result names its catalogue and recorded drive. Sizes are logical file sizes, not disk usage. No original drive is accessed.'
        for m in failed:
            coverage += f' | UNAVAILABLE {m.label}: {m.error}'
        if q.inventory:
            coverage = f'Inventory drill-down: {inv.describe_spec(q.inventory)} (classification is advisory). ' + coverage
        lines = ['OK', f'S\ttotaltext\t{hx(totaltext)}', f'S\tselectiontext\t{hx(selectiontext)}', f'S\tcoverage\t{hx(coverage)}',
                 f'N\tmatchcount\t{total}'] + count_lines
        index = {m.database: i for i, m in enumerate(members)}
        for m, r in rows:
            original = search.original_path(m, r)
            folder = original[:len(original) - len(r['name'])].rstrip(chr(92) + '/')
            size = 'Unknown' if r['size'] is None else human(r['size'])
            lines.append('R\t%d:%d\t%s\t%s\t%s\t%s\t%s' % (index[m.database], r['id'], hx(r['name']), hx(f'{m.label} | {folder}'),
                                                           hx(size), hx(r['modified'] + (' UTC' if r['mtime_ns'] is not None else '')), hx(r['state'])))
        return lines

    def op_msdetail(self, a):
        dbs, members = self._members(a)
        index, rid = a['ref'].split(':')
        m = members[int(index)]
        d = m.browser.detail(int(rid)) if m.ok else None
        if d is None:
            raise cb.BrowseError('That result is no longer available')
        text = [f'Catalogue: {m.label}', f'Catalogue file: {m.database}', f'Computer: {m.computer}; recorded drive: {m.mount}',
                f"Filename: {d['name']}", f"Original path (display only; never opened or accessed): {d['original_path']}",
                f"Directory: {d['directory'] or '(root)'}", f"Extension: {d['extension'] or '(none)'}",
                f"Size: {'Unknown' if d['size'] is None else str(d['size']) + ' bytes (' + human(d['size']) + ') logical size'}",
                f"Modified: {d['modified']} UTC", f"State: {d['state']}", f"Row reference: {':'.join(map(str, d['row_ref']))}",
                f"Inventory classification (advisory, never an exclusion): {inv.classify_row(m.browser, d)}",
                '', 'Use Locate in tree to open this catalogue at the file.']
        if self.cons_project is not None:
            key = inv.member_key(m.database)
            if any(s[0] == key for s in self.cons_project.sources()):
                text.insert(len(text) - 2, 'Consolidation selection: ' + cons.explain_occurrence(self.cons_project, m.browser, d, key))
            else:
                text.insert(len(text) - 2, f'Consolidation selection: this catalogue is not part of project "{self.cons_project.name}".')
        return ['OK', f"S\ttext\t{hx(chr(10).join(text))}"]

    def op_msexport(self, a):
        self.cancel.clear()
        dbs, members = self._members(a)
        q = self._msquery(a)
        t = time.monotonic()
        info = cb.MultiSearch(members).export_csv(q, a['destination'], None, cancel=self.cancel, progress=lambda p: (
            self.watch_cancel(), self.progress(f"Exporting CSV: {p['done']:,} rows - {time.monotonic() - t:.0f} s")))
        return ['OK', 'S\ttext\t' + hx(f"Exported {info['rows']} matching files ({human(info['logical_bytes'])} logical size) from "
                                       f"{sum(1 for m in members if m.ok)} catalogue(s) to {info['path']} in {time.monotonic() - t:.1f} s")]

    # -- DC6A: catalogue inventory (statistics, advisory classification, metadata-only duplicate candidates) ------------
    # The statistics are derived from each catalogue's portable browser index by SQLite aggregation and cached as aggregates
    # only (dc6a-inventory.derived.sqlite in the browser cache directory).  Nothing is written to a catalogue or an index.
    op_inv_catalogues = op_mscatalogues

    def _inv_store(self):
        if getattr(self, 'inv_store', None) is None:
            self.inv_store = inv.Cache(self.cache_dir)
        return self.inv_store

    def _inv_prepare(self, a):
        """Open (building a missing portable index, as DC5 does) and compute statistics for every selected catalogue.
        Returns (usable keys, {key: member}, U lines)."""
        dbs = [d for d in a.get('dbs', '').split('\n') if d]
        if not hasattr(self, 'ms_cache'):
            self.ms_cache = {}
        store = self._inv_store()
        force = a.get('force', '0') == '1'
        started = time.monotonic()
        keys, members, lines = [], {}, []
        for i, db in enumerate(dbs, 1):
            self.watch_cancel()
            member = self.ms_cache.get(db)
            if member is None or (member.ok and not Path(db).exists()):
                self.progress(f'Inventory: checking catalogue {i} of {len(dbs)} ({Path(db).name}); its portable browser index is built once if missing')
                member = cb.open_member(db, self.cache_dir, progress=lambda info, i=i: (self.watch_cancel(), self.progress(
                    f"Inventory: building the browser index for catalogue {i} of {len(dbs)}: {info['phase']} {info['done']:,} of {info['total']:,}")),
                    cancel=self.cancel)
                self.ms_cache[db] = member
            if not member.ok:
                lines.append('U\t%s\t%s\t0\t0\t0\t' % (hx(db), hx(member.error)))
                continue
            try:
                status = cb.list_snapshots(db)[0].status
            except (cb.BrowseError, IndexError):
                status = ''
            result = inv.compute_member(store, member, status, progress=lambda text, i=i, m=member: (self.watch_cancel(), self.progress(
                f'Inventory: catalogue {i} of {len(dbs)} ({m.label}): {text} \u2022 {time.monotonic() - started:.0f} s')), cancel=self.cancel, force=force)
            key = inv.member_key(db)
            row = store.source(key)
            keys.append(key)
            members[key] = member
            lines.append('U\t%s\tok\t%d\t%d\t%d\t%s' % (hx(db), row[8], row[9], row[10], 'computed' if result['computed'] else 'cached'))
        return keys, members, lines

    def op_inv_view(self, a):
        self.cancel.clear()
        keys, members, ulines = self._inv_prepare(a)
        failed = [u for u in ulines if u.split('\t')[2] != 'ok']
        dim = a.get('dim', 'category')
        if dim not in inv.DIMENSIONS:
            raise cb.BrowseError(f'Unknown statistics dimension {dim!r}')
        title, columns, default = inv.DIMENSIONS[dim]
        if not keys:
            return (['OK', f'S\thdr\t{hx("|".join(columns))}', f'S\ttotaltext\t{hx("No usable catalogue: see the unavailable list.")}',
                     f'S\tselectiontext\t{hx("")}', f'S\tcoverage\t{hx("None of the selected catalogues could be read.")}', 'N\tmatchcount\t0',
                     'N\tsortcol\t%d' % default[0], 'N\tsortdesc\t%d' % int(default[1]), 'N\tpages\t1'] + ulines)
        store = self._inv_store()
        files, n, nbytes, unknown = inv.totals(store, keys)
        page, size = int(a.get('ipage', '0')), int(a.get('ipagesize', '100'))
        v = None
        if dim == 'dup':
            self.progress('Inventory: duplicate candidates (metadata only; no content is read and no drive is accessed)')
            started = time.monotonic()
            inv.compute_duplicates(store, members, keys, cancel=self.cancel, force=a.get('force', '0') == '1', progress=lambda text: (self.watch_cancel(), self.progress(
                f'Inventory: {text} \u2022 {time.monotonic() - started:.0f} s')))
            rows = inv.duplicate_cells(inv.duplicate_rows(store, keys))
            matching, sort, desc, shown_n = len(rows), default[0], default[1], n
        else:
            v = inv.view(store, keys, dim, a.get('ifilter', ''), int(a.get('isort', '-1').replace('_', '-')), a.get('idesc', '0') == '1', page, size)
            rows, matching, sort, desc, shown_n = v.rows, v.matching, v.sort, v.descending, v.shown_n
        pages = max(1, -(-matching // size))
        partial = [r for r in inv.source_rows(store, keys) if r[5] != 'completed']
        totaltext = (f'Inventory of {len(keys)} catalogue(s): {n:,} file occurrences | {inv.human(nbytes)} logical size ({nbytes:,} bytes) | '
                     f'{unknown:,} unknown sizes | latest catalogued snapshot of each catalogue (as in cross-drive search)')
        if dim == 'dup':
            selection = (f'{title}: CANDIDATE groups from catalogue metadata only. They are NOT verified duplicates: no content was compared, '
                         'and matching metadata is not proof of identical contents.')
        else:
            filtered = bool(a.get('ifilter', '').strip())
            selection = (f'{title}: {matching:,} row(s)' + (' match the filter' if filtered else '') + f' | {shown_n:,} of {v.total_n:,} file occurrences'
                         + (f' | showing page {page + 1} of {pages}' if pages > 1 else ''))
        notes = []
        for u in failed:
            f = u.split('\t')
            notes.append(f'NOT INCLUDED {Path(unhx(f[1])).name}: {unhx(f[2])}')
        if partial:
            notes.append(f'{len(partial)} catalogue(s) hold a partial scan, so their coverage is incomplete: ' + ', '.join(r[2] for r in partial))
        notes.append('Statistics are derived from the portable browser indexes and kept apart from the catalogues '
                     f'({store.path.name}, safe to delete). Classification is advisory and never excludes a file. No drive is read.')
        lines = ['OK', f'S\thdr\t{hx("|".join(columns))}', f'S\ttotaltext\t{hx(totaltext)}', f'S\tselectiontext\t{hx(selection)}',
                 f'S\tcoverage\t{hx(" | ".join(notes))}', f'N\tmatchcount\t{matching}', f'N\tsortcol\t{sort}', f'N\tsortdesc\t{int(desc)}',
                 f'N\tpages\t{pages}'] + ulines
        for key, cells in rows:
            lines.append('R\t%s\t%s' % (hx('k' + key), '\t'.join(hx(c) for c in cells)))
        return lines

    def op_inv_drill(self, a):
        spec = inv.drill_spec(a.get('dim', ''), a.get('key', ''))
        if not spec:
            raise cb.BrowseError('Duplicate candidates are statistics only in DC6A: they cannot be listed as files yet.')
        cb.BrowseQuery(inventory=spec).validate()
        return ['OK', f'S\tspec\t{hx(spec)}', f'S\tdescription\t{hx(inv.describe_spec(spec, a.get("label", "")))}']

    def op_detail(self, a):
        d = self.browser.detail(int(a['id']))
        if d is None:
            raise cb.BrowseError('That row is no longer in the index')
        with self.catalogue.connection() as db:
            extra = db.execute('SELECT o.path_id,o.file_id,o.version_id,o.observed_at,v.birth_ns,v.attributes,v.mode FROM observation o '
                               'JOIN file_version v ON v.version_id=o.version_id WHERE o.rowid=? AND o.scan_id=?',
                               (d['id'], self.snap.scan_id)).fetchone()
        size = 'Unknown' if d['size'] is None else f"{d['size']} bytes ({human(d['size'])}) logical size"
        text = [f'Catalogue: active; source UUID: {self.snap.inventory_id}; scan: {self.snap.scan_id}',
                f"Filename: {d['name']}", f"Directory: {d['directory'] or '(root)'}",
                f"Original path (display only; never opened or accessed): {d['original_path']}",
                f"Extension: {d['extension'] or '(none)'}", f'Size: {size}', f"Modified: {d['modified']} UTC",
                f"State: {d['state']}", f"Row reference: {':'.join(map(str, d['row_ref']))}"]
        if extra:
            for label, value in zip(('path_id', 'file_id', 'version_id', 'observed_at', 'birth_ns', 'attributes', 'mode'), extra):
                text.append(f'{label}: {value}')
        text += ['', 'Exact logical byte totals for the displayed query:', self.last_totals, '', 'Snapshot provenance:',
                 self._provenance_text()]
        return ['OK', f"S\ttext\t{hx(chr(10).join(text))}"]

    def op_errors(self, a):
        with self.catalogue.connection() as db:
            rows = db.execute('SELECT relative_path,operation,code,message FROM scan_error WHERE scan_id=? ORDER BY relative_path LIMIT 100',
                              (self.snap.scan_id,)).fetchall()
        text = f'Recorded scan status: {self.scan_status}; total recorded errors: {self.scan_errors}\n'
        for r in rows:
            text += ' | '.join(str(x) for x in r) + ' | \n'
        return ['OK', f'S\ttext\t{hx(text)}']

    def op_export(self, a):
        if not self.browser:
            raise cb.BrowseError('No snapshot is open')
        self.cancel.clear()
        q = self._query(a)
        destination = a['destination']
        t = time.monotonic()
        info = self.browser.export_csv(
            q, destination, cancel=self.cancel,
            progress=lambda p: (self.watch_cancel(), self.progress(f"Exporting CSV: {p['done']:,} rows • {time.monotonic() - t:.0f} s")))
        text = (f"Exported {info['rows']} matching files ({human(info['logical_bytes'])} logical size) to {info['path']} "
                f"in {time.monotonic() - t:.1f} s")
        return ['OK', f'S\ttext\t{hx(text)}']

    def op_close(self, a):
        self.close()
        return ['OK']


def parse_request(path: Path) -> dict:
    out = {}
    for line in path.read_text(encoding='ascii').splitlines():
        if '\t' in line:
            key, value = line.split('\t', 1)
            out[key] = unhx(value)
    return out


def write_reply(session: Path, lines):
    temp = session / 'browse-reply.tmp'
    temp.write_bytes(('\n'.join(lines) + '\n').encode('ascii'))  # raw LF: the J worker parses LF
    temp.replace(session / 'browse-reply.txt')
    (session / 'browse-reply.ready').write_text('ready', encoding='ascii')


def handle(engine: Engine, request: dict):
    op = request.get('op', '')
    try:
        method = getattr(engine, 'op_' + op, None)
        if method is None or op.startswith('_'):
            raise cb.BrowseError(f'Unknown browse operation {op!r}')
        return method(request)
    except QueryCancelled as exc:
        if op.startswith(('inv_', 'cons_', 'sync_', 'csel_', 'repo_', 'acq_', 'disc_')):      # the open snapshot is not involved; the calculation can simply be repeated
            return ['ERR\t' + hx(f'{exc}. Nothing was changed; press Recalculate to continue.')]
        return ['ERR\t' + hx(f'{exc}. Reopen the snapshot to continue.')]
    except (cb.BrowseError, sel.SelectionError, inv.InventoryError, catalogue_sync.SyncError, repository.RepositoryError, catalogue_acquire.AcquireError, catalogue_discovery.DiscoveryError) as exc:
        return ['ERR\t' + hx(str(exc))]
    except sqlite3.DatabaseError as exc:
        return ['ERR\t' + hx(f'SQLite read failed: {exc}')]
    except Exception:  # noqa: BLE001 - reported to the GUI, logged privately
        (engine.session / 'browse-service.log').open('a', encoding='utf-8').write(traceback.format_exc())
        return ['ERR\t' + hx('Browse service error; see browse-service.log in the private session.')]


def serve(session: Path, parent_pid: int, cache_dir=None, poll=0.02):
    session = Path(session)
    engine = Engine(session, cache_dir)
    kernel = None
    parent = None
    if sys.platform == 'win32' and parent_pid:
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        parent = kernel.OpenProcess(0x100000, False, parent_pid)  # SYNCHRONIZE only
        if not parent:
            raise ctypes.WinError(ctypes.get_last_error())
    cb.recover_cache(Path(cache_dir) if cache_dir else cb.default_cache_dir())
    cb.purge_legacy_cache(cache_dir)
    (session / 'browse-service-ready').write_text('ready', encoding='ascii')
    try:
        while not (session / 'quit').exists():
            if parent and kernel.WaitForSingleObject(parent, 0) != 258:
                break
            ready = session / 'browse-request.ready'
            if ready.exists():
                ready.unlink()
                done = threading.Event()

                def watch():  # the GUI's Cancel button creates the session file 'cancel'
                    while not done.wait(0.1):
                        engine.watch_cancel()
                watcher = threading.Thread(target=watch, daemon=True)
                watcher.start()
                try:
                    request = parse_request(session / 'browse-request.txt')
                    lines = handle(engine, request)
                except Exception:  # noqa: BLE001
                    lines = ['ERR\t' + hx('Malformed browse request')]
                finally:
                    done.set()
                    watcher.join()
                write_reply(session, lines)
            else:
                time.sleep(poll)
    finally:
        engine.close_all()
        if kernel and parent:
            kernel.CloseHandle(parent)
        (session / 'browse-service-closed').write_text('closed', encoding='ascii')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session', required=True, type=Path)
    p.add_argument('--parent-pid', required=True, type=int)
    p.add_argument('--cache-directory', type=Path, default=None)
    p.add_argument('--jbin', type=Path, default=None, help='J installation (jconsole.exe) used by the DC6D priority calculation')
    args = p.parse_args()
    if args.jbin:
        catalogue_acquire.JBIN_OVERRIDE = args.jbin
    serve(args.session, args.parent_pid, args.cache_directory)
