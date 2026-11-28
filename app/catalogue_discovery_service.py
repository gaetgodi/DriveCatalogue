"""DC6D2A helper operations behind the Discovery window (disc_*): cross-catalogue search with grouped results, source summaries and the
occurrence list that leads to a historical directory.  The window only shows results and sends the owner's choices; collection runs over
the catalogues' portable indexes (SQLite), grouping and source ranking run in J (catalogue_discover.ijs, started by catalogue_discovery.py),
and Python formats pages.  No original drive is read, and no catalogue, index or file is ever written by these operations."""
from __future__ import annotations

import time
from pathlib import Path

import catalogue_acquire as acq
import catalogue_browse as cb
import catalogue_catsel as catsel
import catalogue_discovery as dsc

T = '\t'
GROUP_PAGE = 200
OCC_CAP = 500


def _hx(text) -> str:
    return str(text).encode('utf-8', 'surrogatepass').hex().upper()


def human(n) -> str:
    n = float(n)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if n < 1024 or unit == 'TiB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.2f} {unit}'
        n /= 1024


def day(ns) -> str:
    return cb.format_mtime(int(ns))[:10]


def date_range(has, lo, hi) -> str:
    if not has:
        return 'not recorded'
    a, b = day(lo), day(hi)
    return a if a == b else f'{a} to {b}'


def size_text(shas, lo, hi, unknown) -> str:
    if not shas:
        return 'not recorded' if unknown else '-'
    base = f'{lo:,} B ({human(lo)})' if lo == hi else f'{human(lo)} to {human(hi)}'
    return base + (f' + {unknown} not recorded' if unknown else '')


MODE_NOTE = {
    'occ': 'one line per occurrence',
    'name': 'grouped by file name (ignoring upper/lower case)',
    'namesize': 'grouped by file name and exact byte size',
    'namesizedate': 'grouped by file name, exact byte size and modified time',
    'catalogue': 'grouped by source catalogue',
}


class DiscoveryOps:
    disc = None                 # the current collected search (dsc.Result) and its description
    disc_avail = None           # {database: availability text}

    def _disc_dir(self):
        d = self.session / 'discovery'
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _disc_jbin(self):
        jbin = acq.JBIN_OVERRIDE or acq.find_jbin()
        if jbin is None:
            raise dsc.DiscoveryError('The J engine (jconsole) was not found; grouping and source summaries cannot be calculated.')
        return jbin

    def _disc_need(self):
        if self.disc is None:
            raise dsc.DiscoveryError('Search first: there is no current search.')
        return self.disc

    # ------------------------------------------------------------------------------------------------------------ catalogues / availability
    def op_disc_catalogues(self, a):
        """The registered catalogues, with the ones chosen in Catalogues... marked, and what is known about their availability."""
        reg = self._sync_registry_dir()
        saved = {s.lower() for s in catsel.load_selection(reg)['selected']}
        lines = ['OK']
        for e in self._registry_entries():
            db = str(e['database'])
            ok = Path(db).exists()
            avail = (self.disc_avail or {}).get(db, 'not checked')
            lines.append('Q' + T + T.join((_hx(db), _hx(catsel.label_of(db)), _hx(e.get('computer_name', '')), _hx(e.get('old_mount', '')),
                                          'ok' if ok else 'missing', '1' if db.lower() in saved else '0', _hx(avail))))
        lines.append('N' + T + 'chosen' + T + str(len(saved)))
        return lines

    def op_disc_avail(self, a):
        """Which catalogued sources seem to be connected now.  Reads only volume identity evidence of connected drives (never files).  A drive
        letter alone is never accepted as identity."""
        import catalogue_repository_project as rproj
        import catalogue_scan_control as control
        import jqt_catalogue as jq
        drives = control.connected_drives(jq.volume_identity)
        probed = []
        for d in drives:
            ident = d.get('identity') or {}
            ev = set()
            if ident.get('drive_type') == 5:
                if ident.get('media_fingerprint'):
                    ev.add(('optical_media_fingerprint', ident['media_fingerprint']))
            else:
                if ident.get('volume_guid'):
                    ev.add(('windows_volume_guid', ident['volume_guid']))
                if ident.get('serial'):
                    ev.add(('windows_volume_serial', str(ident['serial'])))
            probed.append((d['root'], ev, ident))
        out = {}
        for e in self._registry_entries():
            db = str(e['database'])
            if not Path(db).exists():
                out[db] = 'catalogue file missing'
                continue
            try:
                vol = cb.list_snapshots(db)[0].volume_id
                recorded = {(k, v) for k, v in acq.evidence_of(__import__('json').dumps(rproj.volume_identity(db, vol)))}
            except Exception:       # noqa: BLE001 - availability is informational only
                recorded = set()
            mount = str(e.get('old_mount', ''))
            hit = next((root for root, ev, _ in probed if recorded & ev), None)
            if hit:
                out[db] = f'connected as {hit} (volume identity matches)'
            elif not recorded:
                out[db] = 'identity not recorded: cannot be confirmed'
            elif any(root.lower() == mount.lower() for root, _, _ in probed if mount):
                out[db] = f'a drive {mount} is connected but is not this source'
            else:
                out[db] = f'not connected (was {mount or "unknown"})'
        self.disc_avail = out
        return ['OK', 'S' + T + 'message' + T + _hx(f'Checked {len(out)} catalogue(s) against {len(probed)} connected drive(s). No file was read.')]

    # ------------------------------------------------------------------------------------------------------------------------------ search
    def _disc_scope(self, a):
        """The databases to search: every registered catalogue, or the ones chosen in Catalogues... ('chosen'); read fresh at every search."""
        reg = self._sync_registry_dir()
        chosen = {s.lower() for s in catsel.load_selection(reg)['selected']}
        dbs = [str(e['database']) for e in self._registry_entries() if Path(str(e['database'])).exists()]
        if a.get('scope') == 'chosen':
            dbs = [d for d in dbs if d.lower() in chosen]
        if not dbs:
            raise dsc.DiscoveryError('No catalogue is available in this scope. Register catalogues (Catalogues... > Synchronize catalogue folder) '
                                     'or choose some in Catalogues...')
        return dbs

    def _disc_query(self, a):
        import dataclasses
        return dataclasses.replace(self._query(a), directory=None, recursive=True)

    def op_disc_search(self, a):
        """Collect the matching occurrences of the chosen catalogues, group them in J and return the first page of groups."""
        self.cancel.clear()
        started = time.monotonic()
        a = dict(a, dbs=chr(10).join(self._disc_scope(a)))
        dbs, members = self._members(a)
        q = self._disc_query(a)
        mode = a.get('mode', 'name')
        sort = a.get('sort', 'name')
        desc = a.get('desc', '0') == '1'
        usable = [m for m in members if m.ok]
        if not usable:
            raise dsc.DiscoveryError('No catalogue can be searched. Check the catalogue selection.')
        try:
            res = dsc.collect(usable, q, self._disc_dir(), progress=lambda t: (self.watch_cancel(), self.progress(t)), cancel=self.cancel)
        except dsc.Cancelled:
            raise cb.QueryCancelled('Search cancelled')
        res.query_text = self._disc_describe(a)
        self.progress(f'Grouping {res.n:,} occurrences in J')
        dsc.group(res, self._disc_jbin(), mode, sort, desc)
        res.failed = [m for m in members if not m.ok]
        self.disc = res
        res.seconds = time.monotonic() - started
        return ['OK'] + self._disc_head(res) + self._disc_group_lines(res, 0)

    def _disc_describe(self, a):
        parts = []
        for key, label in (('name', 'name'), ('pathfilter', 'path'), ('extension', 'extension')):
            if a.get(key):
                parts.append(f'{label} "{a[key]}"')
        if a.get('minsize') or a.get('maxsize'):
            parts.append(f'size {a.get("minsize") or "0"}..{a.get("maxsize") or "any"} bytes')
        if a.get('start') or a.get('finish'):
            parts.append(f'modified {a.get("start") or "any"}..{a.get("finish") or "any"}')
        return ', '.join(parts) or 'all files'

    def _disc_head(self, res):
        t = res.tot
        failed = getattr(res, 'failed', [])
        text = (f'{t["occurrences"]:,} occurrence(s) matching [{res.query_text}] in {t["sources"]:,} of {len(res.members) + len(failed)} catalogue(s); '
                f'{res.groups:,} group(s): {MODE_NOTE[res.mode]}. Logical size {human(t["bytes"])}'
                + (f' ({t["unknown_sizes"]:,} without a recorded size)' if t['unknown_sizes'] else '')
                + f'; modified {date_range(t["tknown"], t["tmin"], t["tmax"])}. No original drive was read.')
        if failed:
            text += ' NOT SEARCHED: ' + '; '.join(f'{m.label} ({m.error})' for m in failed) + '.'
        return ['S' + T + 'totaltext' + T + _hx(text), 'N' + T + 'groups' + T + str(res.groups), 'N' + T + 'occurrences' + T + str(t['occurrences']),
                'N' + T + 'pages' + T + str(max(1, -(-res.groups // GROUP_PAGE))), 'N' + T + 'mode_is_occ' + T + ('1' if res.mode == 'occ' else '0'),
                'S' + T + 'mode' + T + _hx(res.mode), 'S' + T + 'sort' + T + _hx(res.sort),
                'S' + T + 'tookline' + T + _hx(f'Search and grouping took {getattr(res, "seconds", 0):.1f} s.')]

    def _disc_name_of(self, res, occ_index):
        exa = dsc.pick(res.col('exa'), [occ_index])[0]
        return res.exnames[exa]

    def _disc_group_lines(self, res, page):
        recs = dsc.group_page(res, page, GROUP_PAGE)
        firsts = [r['first'] for _, r in recs]
        names = {}
        if res.mode == 'catalogue':
            srcs = dsc.pick(res.col('src'), firsts)
            for f, s in zip(firsts, srcs):
                names[f] = res.members[s].label
        else:
            exas = dsc.pick(res.col('exa'), firsts)
            for f, e in zip(firsts, exas):
                names[f] = res.exnames[e]
        where = {}
        if res.mode != 'catalogue':
            srcs = dsc.pick(res.col('src'), firsts)
            for f, s in zip(firsts, srcs):
                where[f] = res.members[s].label
        lines = []
        for g, r in recs:
            name = names[r['first']]
            if r['nspell'] > 1 and res.mode in ('name', 'namesize', 'namesizedate'):
                name += f'   ({r["nspell"]} spellings)'
            loc = where.get(r['first'], '')
            loc = loc if r['nsrc'] == 1 else f'{r["nsrc"]} catalogues'
            if res.mode == 'catalogue':
                loc = f'{human(r["bytes"])} logical'
            lines.append('Q' + T + T.join(('G', str(g), _hx(name), _hx(size_text(r['shas'], r['smin'], r['smax'], r['nunk'])), str(r['cnt']),
                                          str(r['nsrc']), _hx(date_range(r['thas'], r['tmin'], r['tmax'])), _hx(loc), str(r['first']))))
        lines.append('N' + T + 'page' + T + str(page))
        return lines

    def op_disc_groups(self, a):
        res = self._disc_need()
        page = max(0, int(a.get('page', '0')))
        mode, sort = a.get('mode', res.mode), a.get('sort', res.sort)
        desc = a.get('desc', str(res.desc)) == '1'
        kept = [int(v) for v in a.get('keep', '').split(',') if v.strip()]
        selected = int(a.get('selected', '-1').replace('_', '-'))
        if (mode, sort, int(desc)) != (res.mode, res.sort, res.desc):
            self.cancel.clear()
            dsc.group(res, self._disc_jbin(), mode, sort, desc)
            page = 0
            if selected >= 0:
                page = dsc.pick(res.col('gid'), [selected])[0] // GROUP_PAGE
        mapped = dsc.pick(res.col('gid'), kept) if kept else []
        return (['OK'] + self._disc_head(res) +
                ['Q' + T + T.join(('M', str(old), str(new))) for old, new in zip(kept, mapped)] +
                self._disc_group_lines(res, page))

    # -------------------------------------------------------------------------------------------------------------------------- focus
    def op_disc_focus(self, a):
        """Sources holding the information of interest (the listed group numbers; none = the whole search), ranked, and the matching
        occurrences (optionally only on one source) with their directories."""
        res = self._disc_need()
        groups = [int(g) for g in a.get('groups', '').split(',') if g.strip()]
        rank = a.get('rank', 'occ')
        only = int(a.get('source', '-1'))
        occ_groups = [int(g) for g in a.get('occgroups', '').split(',') if g.strip()] or groups
        rows, ng, no, occ = dsc.sources(res, self._disc_jbin(), groups, rank, only if occ_groups == groups else -1, OCC_CAP)
        if only >= 0 and not any(r['src'] == only for r in rows):
            only = -1
        shown_total = res.filtered if only >= 0 or occ_groups == groups else no
        if occ_groups != groups:
            # the occurrences shown are those of the highlighted group; the sources are those of the information of interest
            _, _, no_occ, occ = dsc.sources(res, self._disc_jbin(), occ_groups, rank, only, OCC_CAP)
            shown_total = res.filtered if only >= 0 else no_occ
        source_sort = int(a.get('source_sort', '-1').replace('_', '-'))
        source_desc = a.get('source_desc', '0') == '1'
        if 0 <= source_sort < 7:
            def source_key(r):
                m = res.members[r['src']]
                values = (m.label.casefold(), r['occ'], r['grp'], r['bytes'],
                          r['tmax'] if r['thas'] else -(2 ** 63),
                          (self.disc_avail or {}).get(m.database, 'not checked').casefold(),
                          ' | '.join(x for x in (m.computer, m.mount) if x).casefold())
                return values[source_sort], m.label.casefold(), r['src']
            rows = sorted(rows, key=source_key, reverse=source_desc)
        occurrence_sort = int(a.get('occurrence_sort', '-1').replace('_', '-'))
        occurrence_desc = a.get('occurrence_desc', '0') == '1'
        if 0 <= occurrence_sort < 5 and occ:
            srcs = dsc.pick(res.col('src'), occ)
            exas = dsc.pick(res.col('exa'), occ)
            sizes = dsc.pick(res.col('siz'), occ)
            mtimes = dsc.pick(res.col('mtm'), occ)
            mkns = dsc.pick(res.col('mkn'), occ)
            folders = []
            for source, row_id in zip(srcs, dsc.pick(res.col('row'), occ)):
                detail = res.members[source].browser.detail(row_id)
                folders.append((detail or {}).get('directory', '?'))
            def occurrence_key(i):
                values = (res.exnames[exas[i]].casefold(), res.members[srcs[i]].label.casefold(),
                          folders[i].casefold(), sizes[i], mtimes[i] if mkns[i] else -(2 ** 63))
                return values[occurrence_sort], res.exnames[exas[i]].casefold(), srcs[i], occ[i]
            order = sorted(range(len(occ)), key=occurrence_key, reverse=occurrence_desc)
            occ = [occ[i] for i in order]
        lines = ['OK']
        scope = (f'{len(groups)} selected information group(s)' if groups else 'all groups of the search')
        for r in rows:
            m = res.members[r['src']]
            b = m.browser
            ident = ' | '.join(x for x in (m.computer, m.mount) if x)
            lines.append('Q' + T + T.join(('S', str(r['src']), _hx(m.label), _hx(ident), str(r['occ']), str(r['grp']), _hx(human(r['bytes'])),
                                          _hx(date_range(r['thas'], r['tmin'], r['tmax'])), _hx((self.disc_avail or {}).get(m.database, 'not checked')),
                                          _hx(m.database))))
        if occ:
            srcs = dsc.pick(res.col('src'), occ)
            rowids = dsc.pick(res.col('row'), occ)
            exas = dsc.pick(res.col('exa'), occ)
            sizes = dsc.pick(res.col('siz'), occ)
            mtimes = dsc.pick(res.col('mtm'), occ)
            mkns = dsc.pick(res.col('mkn'), occ)
            for s, rid, e, z, mt, mk in zip(srcs, rowids, exas, sizes, mtimes, mkns):
                m = res.members[s]
                d = m.browser.detail(rid)
                folder = d['directory'] if d else '?'
                lines.append('Q' + T + T.join(('O', _hx(m.database), str(rid), _hx(res.exnames[e]), _hx(m.label), _hx(folder or '(root)'),
                                              _hx('not recorded' if z < 0 else f'{z:,} B ({human(z)})'),
                                              _hx(cb.format_mtime(mt) if mk else 'not recorded'), _hx(folder))))
        occtext = (f'{min(len(occ), OCC_CAP):,} of {shown_total:,} occurrence(s) shown'
                   + (f' (the first {OCC_CAP}; narrow the search or choose one catalogue)' if shown_total > OCC_CAP else '')
                   + (f' on {res.members[only].label}' if only >= 0 else ''))
        text = (f'Sources holding {scope}: {ng:,} information group(s), {no:,} occurrence(s) in {len(rows)} catalogue(s). Ranked by '
                + {'occ': 'number of matching occurrences', 'groups': 'number of distinct information groups covered', 'bytes': 'logical bytes'}[rank] + '.')
        lines += ['S' + T + 'sourcetext' + T + _hx(text), 'N' + T + 'selgroups' + T + str(ng), 'N' + T + 'seloccs' + T + str(no),
                  'S' + T + 'occtext' + T + _hx(occtext)]
        return lines
