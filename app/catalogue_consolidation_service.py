"""DC6B helper-service operations for consolidation projects (mixed into catalogue_browse_service.Engine).

Every operation is named cons_* and travels the same private session protocol as the Inventory (hex-encoded UTF-8 lines).  The helper
holds ONE open project at a time.  Source catalogues are opened through the established DC4 index mechanism (missing or outdated
portable indexes are prepared automatically, with the existing fallback location) and are never modified; all decisions live in the
project file.  No drive is accessed.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import catalogue_browse as cb
import catalogue_candidates as cand
import catalogue_consolidation as cons
import catalogue_inventory as inv
import catalogue_selection as sel


def hx(text) -> str:
    # upper-case: the J side decodes with an upper-case digit table, exactly like catalogue_browse_service.hx
    return str(text).encode('utf-8', 'surrogatepass').hex().upper()


def unhx(text: str) -> str:
    return bytes.fromhex(text).decode('utf-8', 'replace')


def _num(text):
    t = str(text).replace(',', '').split(' ')[0]
    try:
        return float(t)
    except ValueError:
        return None


def sort_table(rows, sort, descending):
    """Sort display rows [(key, cells)] by one column: numerically where the cells start with a number, else by folded text."""
    if sort < 0:
        return rows
    nums = [_num(r[1][sort]) for r in rows]
    if rows and all(n is not None for n in nums):
        keyed = sorted(zip(nums, range(len(rows))), key=lambda t: (t[0], t[1]), reverse=bool(descending))
    else:
        keyed = sorted(((cb.fold(str(r[1][sort])), i) for i, r in enumerate(rows)), reverse=bool(descending))
    return [rows[i] for _, i in keyed]


class ConsolidationOps:
    cons_project = None

    # -- helpers ---------------------------------------------------------------------------------------------------------------
    def _cons_dir(self):
        return sel.default_projects_dir()

    def _cons(self) -> sel.Project:
        if self.cons_project is None:
            raise sel.SelectionError('No consolidation project is open. Use Projects... to create or open one.')
        return self.cons_project

    def _cons_close(self):
        if self.cons_project is not None:
            try:
                self.cons_project.close()
            except Exception:       # noqa: BLE001
                pass
            self.cons_project = None

    def _cons_members(self, db_list, revalidate=False):
        """Open (preparing a missing or outdated portable index automatically, as the browser does) each catalogue; returns
        ({db_key: Member}, {db_key: reason when unavailable}).  With revalidate the helper forgets what it opened earlier, so a
        catalogue that was re-scanned or whose index was removed since is checked again (a valid index is reused at once)."""
        if not hasattr(self, 'ms_cache'):
            self.ms_cache = {}
        if revalidate:
            for db in db_list:
                old = self.ms_cache.pop(db, None)
                if old is not None and old.browser:
                    old.browser.close()
        members, errors = {}, {}
        for i, db in enumerate(db_list, 1):
            self.watch_cancel()
            key = inv.member_key(db)
            member = self.ms_cache.get(db)
            if member is None or (member.ok and not Path(db).exists()):
                self.progress(f'Consolidation: checking catalogue {i} of {len(db_list)} ({Path(db).name}); its portable browser index is prepared if missing or outdated')
                member = cb.open_member(db, self.cache_dir, progress=lambda info, i=i: (self.watch_cancel(), self.progress(
                    f"Consolidation: preparing the browser index for catalogue {i} of {len(db_list)}: {info['phase']} {info['done']:,} of {info['total']:,}")),
                    cancel=self.cancel)
                self.ms_cache[db] = member
            if member.ok:
                members[key] = member
            else:
                errors[key] = member.error
        return members, errors

    def _cons_install(self):
        """(Re)install the project's evaluators on every opened catalogue so browser drill-downs use the current decision set."""
        p = self.cons_project
        for s in (p.sources() if p else ()):
            m = getattr(self, 'ms_cache', {}).get(s[1])
            if m is not None and m.ok:
                if p is None:
                    m.browser.set_selection(None, None)
                else:
                    m.browser.set_selection(*cons.make_functions(p, s[0], m.browser.meta.get('scope_root', '')))

    def _cons_state(self, extra=()):
        """Header lines describing the open project (name, acceptance) for every reply."""
        p = self.cons_project
        if p is None:
            return ['S\tproject\t' + hx(''), 'S\tprojectstatus\t' + hx('No project is open.')] + list(extra)
        status, when = p.acceptance()
        return ['S\tproject\t' + hx(p.name), 'S\tprojectstatus\t' + hx(f'{status}' + (f' ({when[:10]})' if when else '')),
                'S\tprofile\t' + hx(p.meta('profile', ''))] + list(extra)

    def _cons_registered(self):
        return [str(e['database']) for e in self._registry_entries()]

    # -- projects ---------------------------------------------------------------------------------------------------------------
    def op_cons_projects(self, a):
        lines = ['OK'] + self._cons_state()
        for name, path, modified in sel.list_projects(self._cons_dir()):
            lines.append('Q\t%s\t%s\t%s' % (hx(name), hx(str(path)), hx(time.strftime('%Y-%m-%d %H:%M', time.localtime(modified)))))
        for prof in sel.list_profiles(self._cons_dir()):
            lines.append('U\t%s\t%s\t%d' % (hx(prof['name']), hx(prof.get('notes', '')), len(prof['rules'])))
        return lines

    def op_cons_catalogues(self, a):
        """Registered catalogues (for choosing the sources of a new project) with their file availability."""
        lines = ['OK'] + self._cons_state()
        for e in self._registry_entries():
            db = str(e['database'])
            label = Path(db).name[:-len('.sqlite')] if db.lower().endswith('.sqlite') else Path(db).name
            lines.append('Q\t%s\t%s\t%s\t%s\t%s' % (hx(db), hx(label), hx(e.get('computer_name', '')), hx(e.get('old_mount', '')),
                                                    'ok' if Path(db).exists() else 'missing'))
        return lines

    def _cons_sources_from(self, db_list):
        self.cancel.clear()
        members, errors = self._cons_members(db_list)
        out = []
        for db in db_list:
            key = inv.member_key(db)
            m = members.get(key)
            if m is None:
                continue
            try:
                status = cb.list_snapshots(db)[0].status
            except (cb.BrowseError, IndexError):
                status = ''
            self.progress(f'Consolidation: recording identity of {m.label}')
            out.append(cons.fill_bytes(cons.source_info(m, db, status), m))
        return out, errors

    def op_cons_create(self, a):
        name = a.get('name', '').strip()
        profiles = {p['name']: p for p in sel.list_profiles(self._cons_dir())}
        profile = profiles.get(a.get('profile') or sel.STARTER_PROFILE_NAME)
        if profile is None:
            raise sel.SelectionError('Unknown profile')
        db_list = [d for d in a.get('dbs', '').split('\n') if d]
        sources, errors = self._cons_sources_from(db_list)
        self._cons_close()
        self.cons_project = sel.Project.create(name, self._cons_dir(), profile, sources)
        self._cons_install()
        lines = ['OK'] + self._cons_state()
        for key, why in errors.items():
            lines.append('U\t%s\t%s' % (hx(key), hx(why)))
        return lines

    def _cons_relink(self):
        """Saved decisions follow the catalogue, not its path: a source whose file is gone is matched, by persistent inventory identity,
        to exactly one registered catalogue that is not already a source, and continued there.  Ambiguous cases are left alone."""
        p = self.cons_project
        if p is None:
            return 0
        sources = p.sources()
        lost = [s for s in sources if s[5] and not Path(s[1]).exists()]
        if not lost:
            return 0
        known = {s[0] for s in sources}
        found = {}
        for db in self._cons_registered():
            if inv.member_key(db) in known or not Path(db).exists():
                continue
            try:
                found.setdefault(cb.list_snapshots(db)[0].inventory_id, []).append(db)
            except (cb.BrowseError, IndexError, OSError):
                continue
        moved = 0
        for s in lost:
            candidates = found.get(s[5], [])
            if len(candidates) == 1:
                name = Path(candidates[0]).name
                moved += bool(p.relink(s[0], candidates[0], name[:-len('.sqlite')] if name.lower().endswith('.sqlite') else None))
        return moved

    def op_cons_open(self, a):
        self._cons_close()
        self.cons_project = sel.Project(a['path'])
        self._cons_relink()
        self._cons_install()
        return ['OK'] + self._cons_state()

    def op_cons_duplicate(self, a):
        copy = self._cons().duplicate(a.get('name', ''))
        self._cons_close()
        self.cons_project = copy
        self._cons_install()
        return ['OK'] + self._cons_state()

    def op_cons_save_profile(self, a):
        """Save the open project's CURRENT rules (profile and owner) as a named, reusable profile (a JSON file)."""
        p = self._cons()
        name = a.get('name', '').strip()
        if not name or name.lower() == sel.STARTER_PROFILE_NAME.lower():
            raise sel.SelectionError('Choose a new name for the profile (the starter profile cannot be replaced)')
        rules = [{'label': r.label, 'state': r.state, 'criteria': r.criteria, 'note': r.note} for r in sel.effective_order(p.rules())]
        d = self._cons_dir() / 'profiles'
        d.mkdir(parents=True, exist_ok=True)
        (d / (sel.slug(name) + sel.PROFILE_SUFFIX)).write_text(json.dumps({'name': name, 'notes': f'Saved from project {p.name}', 'rules': rules}, indent=1), encoding='utf-8')
        return ['OK'] + self._cons_state()

    # -- sources -----------------------------------------------------------------------------------------------------------------
    def op_cons_sources(self, a):
        p = self._cons()
        self.cancel.clear()
        self._cons_relink()
        members, errors = self._cons_members([s[1] for s in p.sources()], revalidate=True)
        self._cons_install()
        lines = ['OK'] + self._cons_state()
        for st in cons.source_status(p, members, errors):
            lines.append('Q\t%s\t%s\t%s\t%d\t%s\t%d\t%d' % (hx(st['db_key']), hx(st['label']), st['state'], int(st['participating']), hx(st['detail']),
                                                             st['files'], st['bytes']))
        have = {s[1].lower() for s in p.sources()}
        for db in self._cons_registered():
            if db.lower() not in have:
                label = Path(db).name[:-len('.sqlite')] if db.lower().endswith('.sqlite') else Path(db).name
                lines.append('U\t%s\t%s' % (hx(db), hx(label)))
        return lines

    def op_cons_participate(self, a):
        self._cons().set_participation(a['key'], a.get('on', '1') == '1', a.get('note', ''))
        self._cons_install()
        return ['OK'] + self._cons_state()

    def op_cons_add_sources(self, a):
        p = self._cons()
        sources, errors = self._cons_sources_from([d for d in a.get('dbs', '').split('\n') if d])
        for s in sources:
            p.add_source(s)
        lines = ['OK'] + self._cons_state()
        for key, why in errors.items():
            lines.append('U\t%s\t%s' % (hx(key), hx(why)))
        return lines

    def op_cons_refresh_sources(self, a):
        """Controlled refresh: accept the current snapshot of the listed (changed) catalogues.  Decisions are never altered."""
        p = self._cons()
        keys = [k for k in a.get('keys', '').split('\n') if k]
        by_key = {s[0]: s for s in p.sources()}
        members, _ = self._cons_members([by_key[k][1] for k in keys if k in by_key])
        done = 0
        for k in keys:
            m = members.get(k)
            if m is None:
                continue
            try:
                status = cb.list_snapshots(m.database)[0].status
            except (cb.BrowseError, IndexError):
                status = ''
            p.apply_snapshot(k, cons.fill_bytes(cons.source_info(m, m.database, status), m))
            done += 1
        return ['OK'] + self._cons_state() + [f'N\trefreshed\t{done}']

    # -- decisions ----------------------------------------------------------------------------------------------------------------
    def op_cons_rule(self, a):
        """Add an owner rule from a row of the Inventory or the preview (dimension + key) with the chosen state."""
        p = self._cons()
        crit = cons.criteria_for(a.get('dim', ''), a.get('key', ''))
        label = a.get('label', '').strip()
        what = {'extension': 'Extension', 'extclass': 'Extension class', 'toplevel': 'Top-level directory', 'dirname': 'Directory name',
                'year': 'Modified in', 'size': 'Size', 'category': 'Category', 'rule': 'DC6A rule', 'catalogue': 'Catalogue', 'content': 'Content type',
                'context': 'Storage context'}[a['dim']]
        p.add_rule(a['state'], crit, f'{what}: {label}'[:100] if label else '')
        self._cons_install()
        return ['OK'] + self._cons_state() + ['S\tmessage\t' + hx(f'{sel.STATE_TITLES[a["state"]]}: {sel.describe_criteria(crit)}. Preview is out of date: press Recalculate preview.')]

    def op_cons_rule_action(self, a):
        p = self._cons()
        key, action = a.get('key', ''), a.get('action', '')
        if key.startswith('ov:'):
            db_key, dir_k, name_k = json.loads(unhx(key[3:]))
            if action == 'clear':
                p.set_override(db_key, dir_k, name_k, 'clear')
            elif action.startswith('state:'):
                p.set_override(db_key, dir_k, name_k, action[6:])
            else:
                raise sel.SelectionError('That action does not apply to an individual decision')
        elif key.startswith('ox:'):
            db_key, dir_, name = json.loads(unhx(key[3:]))
            if action == 'clear':
                p.set_override_exact(db_key, dir_, name, 'clear')
            elif action.startswith('state:'):
                p.set_override_exact(db_key, dir_, name, action[6:])
            else:
                raise sel.SelectionError('That action does not apply to an individual decision')
        else:
            rid = int(key[1:] if key.startswith('r') else key)
            if action.startswith('state:'):
                p.update_rule(rid, state=action[6:])
            elif action == 'toggle':
                p.update_rule(rid, enabled=not p.rule(rid).enabled)
            elif action == 'delete':
                p.delete_rule(rid)
            elif action in ('up', 'down'):
                p.move_rule(rid, -1 if action == 'up' else 1)
            else:
                raise sel.SelectionError('Unknown rule action')
        self._cons_install()
        return ['OK'] + self._cons_state()

    def op_cons_undo(self, a):
        what = self._cons().undo()
        self._cons_install()
        return ['OK'] + self._cons_state() + ['S\tmessage\t' + hx(f'Undid the last change ({what}).')]

    def op_cons_accept(self, a):
        h = self._cons().accept()
        return ['OK'] + self._cons_state() + ['S\tmessage\t' + hx('Selection accepted. Any later change marks it "modified since acceptance".')]

    def op_cons_mark(self, a):
        """Decide for the result selected in the browser: this file occurrence, its directory tree, or its directory's own files."""
        p = self._cons()
        dbs, members = self._members(a)
        index, rid = a['ref'].split(':')
        m = members[int(index)]
        d = m.browser.detail(int(rid)) if m.ok else None
        if d is None:
            raise cb.BrowseError('That result is no longer available')
        key = inv.member_key(m.database)
        if not any(s[0] == key for s in p.sources()):
            raise sel.SelectionError('This catalogue is not part of the open project. Add it with Catalogues... in the Consolidation window.')
        state, scope = a['state'], a.get('scope', 'file')
        dir_k, name_k = cb.fold(d['directory']), cb.fold(d['name'])
        prefix = cons.scope_prefix(m.browser)
        full = (prefix + dir_k).strip('/')
        if scope == 'file':
            b = m.browser          # every exact spelling that folds to this key: a legacy folded decision is split, never silently widened
            variants = [(r[0], r[1]) for r in b.db.execute(f'SELECT d.dir,f.name FROM {b.F} f JOIN {b.D} d ON d.dir_id=f.dir_id WHERE f.name_k=? AND d.dir_k=?', (name_k, dir_k))]
            p.set_override_exact(key, d['directory'], d['name'], state, d['original_path'], variants=variants)
            text = f'{sel.STATE_TITLES[state]}: this file occurrence ({d["name"]}).'
        elif scope == 'tree':
            p.add_rule(state, {'subtree': [full], 'catalogue': [key]}, f'Directory tree: {m.label} | {d["directory"] or "(root)"}'[:100])
            text = f'{sel.STATE_TITLES[state]}: the directory {d["directory"] or "(root)"} and everything below it, in {m.label}.'
        else:
            p.add_rule(state, {'path': [full], 'catalogue': [key]}, f'Directory files: {m.label} | {d["directory"] or "(root)"}'[:100])
            text = f'{sel.STATE_TITLES[state]}: the files directly in {d["directory"] or "(root)"}, in {m.label}.'
        self._cons_install()
        return ['OK'] + self._cons_state() + ['S\tmessage\t' + hx(text + ' Preview is out of date: press Recalculate preview in the Consolidation window.')]

    def op_cons_drill(self, a):
        p = self._cons()
        dim_id = a.get('dim', '')
        if dim_id.startswith('dupg_'):
            spec, label = a.get('key', ''), 'members of one duplicate-candidate group'
        else:
            spec = cons.drill_spec(dim_id, a.get('key', ''), a.get('state', ''))
            label = ''
        if not spec:
            raise sel.SelectionError('This row cannot be listed as files here: use the cross-drive catalogue list instead.')
        cb.BrowseQuery(inventory=spec).validate()
        self._cons_install()
        lines = ['OK', f'S\tspec\t{hx(spec)}', f'S\tdescription\t{hx(inv.describe_spec(spec, label))}'] + self._cons_state()
        lines += self.op_mscatalogues(a)[1:]                       # the browser needs the registry list for its Catalogues... chooser
        for s in p.sources():                                      # and searches exactly the project's participating catalogues
            if s[12]:
                lines.append('U\t%s' % hx(s[1]))
        return lines

    # -- the consolidation view --------------------------------------------------------------------------------------------------
    def op_cons_view(self, a):
        self.cancel.clear()
        p = self._cons()
        started = time.monotonic()
        sources = p.sources()
        members, errors = self._cons_members([s[1] for s in sources], revalidate=a.get('refresh', '0') == '1')
        self._cons_install()
        status = cons.source_status(p, members, errors)
        participating = [k for k in cons.participating_keys(p) if k in members]
        refresh = a.get('refresh', '0') == '1'
        compute = a.get('compute', '1') == '1' or refresh
        n_prev = len(participating)
        for i, k in enumerate(participating if compute else [], 1):
            self.watch_cancel()
            lab = members[k].label
            cons.compute_preview(p, k, members[k], force=refresh, cancel=self.cancel, progress=lambda text, i=i, lab=lab: (self.watch_cancel(), self.progress(
                f'Consolidation: previewing catalogue {i} of {n_prev} ({lab}): {text} • {time.monotonic() - started:.0f} s')))
        dim_id = a.get('dim', 'state')
        page, size = int(a.get('ipage', '0')), int(a.get('ipagesize', '100'))
        sort, desc = int(a.get('isort', '-1').replace('_', '-')), a.get('idesc', '0') == '1'
        text_filter = a.get('ifilter', '')
        scope = a.get('dupscope', 'include')
        rows, matching = [], 0
        sortcol, sortdesc = sort, desc
        cols = list(cons.PREVIEW_COLUMNS)
        group_notes = ''
        if dim_id in cons.PREVIEW_DIMS:
            cols, rows, matching, _ = cons.view(p, dim_id, text_filter, sort, desc, page, size, keys=participating, stale_ok=True)
            if not 0 <= sort < 6:
                sortcol, sortdesc = 2, True
        elif dim_id == 'rules':
            cols = ['Priority', 'Decision', 'Rule', 'What it matches', 'Active', 'Files decided (current preview)']
            counts = {}
            for r in cons.preview_rows(p, participating, stale_ok=True):
                counts.setdefault(r[2], [0, 0])
                counts[r[2]][0] += r[6]
                counts[r[2]][1] += r[7]
            labels = {s[0]: s[2] for s in sources}
            allrows = []
            for rule in sel.effective_order(p.rules()) + [r for r in p.rules() if not r.enabled]:
                c = counts.get(rule.ref, [0, 0])
                tier = 'owner' if rule.origin == 'owner' else 'profile'
                allrows.append((f'r{rule.id}', [f'{tier} #{rule.position}', sel.STATE_TITLES[rule.state], rule.label,
                                                sel.describe_criteria(rule.criteria, labels), 'yes' if rule.enabled else 'no (disabled)',
                                                f'{c[0]:,} files · {cons.human(c[1])}']))
            for ref, title in (('ov', 'Individual occurrence decisions (highest priority)'), ('fallback', 'Fallback when no rule matches')):
                c = counts.get(ref, [0, 0])
                allrows.append((ref, ['-', '-' if ref == 'ov' else 'Review', title, '', 'yes', f'{c[0]:,} files · {cons.human(c[1])}']))
            if text_filter.strip():
                needle = cb.fold(text_filter.strip().replace('*', ''))
                allrows = [r for r in allrows if needle in cb.fold(' '.join(r[1]))]
            matching = len(allrows)
            rows = allrows[page * size:(page + 1) * size] if sort < 0 else sort_table(allrows, sort, desc)[page * size:(page + 1) * size]
        elif dim_id == 'overrides':
            cols = ['Catalogue', 'Decision', 'Directory', 'File name', 'Recorded display path', 'Note']
            labels = {s[0]: s[2] for s in sources}
            allrows = []
            for db_key, dir_k, name_k, state, display, note in p.overrides():
                allrows.append(('ov:' + hx(json.dumps([db_key, dir_k, name_k])), [labels.get(db_key, db_key[:8]), sel.STATE_TITLES[state], dir_k or '(root)', name_k, display, note + (' ' if note else '') + '(applies to every capitalisation)']))
            for db_key, dir_, name, state, display, note in p.exact_overrides():
                allrows.append(('ox:' + hx(json.dumps([db_key, dir_, name])), [labels.get(db_key, db_key[:8]), sel.STATE_TITLES[state], dir_ or '(root)', name, display, note]))
            if text_filter.strip():
                needle = cb.fold(text_filter.strip().replace('*', ''))
                allrows = [r for r in allrows if needle in cb.fold(' '.join(r[1]))]
            matching = len(allrows)
            rows = sort_table(allrows, sort, desc)[page * size:(page + 1) * size]
        elif dim_id == 'sources':
            cols = ['Catalogue', 'Files (recorded)', 'Logical size', 'In estimates', 'Coverage state', 'Details']
            allrows = []
            for st in status:
                allrows.append((st['db_key'], [st['label'], f'{st["files"]:,}', cons.human(st['bytes']), 'yes' if st['participating'] else 'NO (owner excluded)',
                                               st['state'], st['detail']]))
            matching = len(allrows)
            rows = sort_table(allrows, sort, desc)[page * size:(page + 1) * size]
        elif dim_id == 'dup' or dim_id.startswith('dupg_'):
            self.progress('Consolidation: duplicate candidates for the selection (metadata only; no content is read and no drive is accessed)')
            sh, _ = cand.compute(p, members, scope, cancel=self.cancel, force=refresh and dim_id == 'dup', progress=lambda text: (
                self.watch_cancel(), self.progress(f'Consolidation: {text} • {time.monotonic() - started:.0f} s')))
            if dim_id == 'dup':
                cols = ['Candidate group type', 'Candidate groups', 'Files in those groups', 'Surplus copies (upper bound)', 'Groups spanning catalogues', '']
                allrows = [(lvl, c + ['']) for lvl, c in cand.summary_cells(cand.summary(p, sh))]
                matching = len(allrows)
                rows = allrows
            else:
                level = dim_id[5:]
                cols, grows, matching = cand.group_rows(p, sh, level, text_filter, sort, desc, page, size)
                cols = list(cols) + [''] * (6 - len(cols))
                rows = [(spec, c + [''] * (6 - len(c))) for _, c, spec in grows]
                sortcol, sortdesc = sort, desc
            group_notes = f'Scope: {cons.DUP_SCOPE_TITLES[scope]}. '
        else:
            raise sel.SelectionError(f'Unknown view {dim_id!r}')
        fresh, stale = cons.preview_state(p, participating)
        t = cons.totals_by_state(cons.preview_rows(p, participating, stale_ok=True))
        total_n = sum(v[0] for v in t.values())
        total_b = sum(v[1] for v in t.values())
        expected = sum(s['files'] for s in status if s['participating'] and s['state'] in ('current', 'changed') and s['db_key'] in members)
        index_total = sum(int(members[k].browser.meta.get('rows', 0)) for k in participating)
        if total_n == 0 and index_total > 0:
            reconcile = 'no preview calculated yet'
        elif total_n == index_total:
            reconcile = 'reconciles with the inventory of the participating catalogues'
        else:
            reconcile = f'DOES NOT RECONCILE: the indexes hold {index_total:,} files'
        acc, when = p.acceptance()
        outdated = ' | PREVIEW OUT OF DATE - press Recalculate preview' if stale else ''
        totaltext = (f'Project "{p.name}" ({acc}){outdated} | {len(participating)} participating catalogue(s) | Include {t["include"][0]:,} files / {cons.human(t["include"][1])}'
                     f' | Exclude {t["exclude"][0]:,} / {cons.human(t["exclude"][1])} | Review {t["review"][0]:,} / {cons.human(t["review"][1])} | '
                     f'total {total_n:,} files, {cons.human(total_b)} ({reconcile})')
        selectiontext = f'{cons.DIM_TITLES[dim_id]}: {matching:,} row(s)' + (' match the filter' if text_filter.strip() else '')
        pages = max(1, -(-matching // size))
        notes = []
        unavailable = [s for s in status if s['state'] == 'unavailable']
        for s in unavailable:
            notes.append(f'UNAVAILABLE {s["label"]} ({s["files"]:,} files last known): {s["detail"]} - not counted in this preview')
        changed = [s for s in status if s['state'] == 'changed']
        for s in changed:
            notes.append(f'CHANGED {s["label"]}: {s["detail"]}')
        partial = [s['label'] for s in status if s['scan_status'] and s['scan_status'] != 'completed' and s['participating']]
        if partial:
            notes.append(f'{len(partial)} participating catalogue(s) hold a partial scan, so coverage is incomplete: ' + ', '.join(partial))
        excluded = [s['label'] for s in status if not s['participating']]
        if excluded:
            notes.append('Owner-excluded from estimates (still registered, untouched): ' + ', '.join(excluded))
        if stale:
            notes.append('Preview out of date for some catalogues.')
        have = {s[1].lower() for s in sources}
        extra = [d for d in self._cons_registered() if d.lower() not in have]
        if extra:
            notes.append(f'{len(extra)} registered catalogue(s) are not in this project (Catalogues... to add them).')
        notes.append(group_notes + 'Decisions are advisory estimates from catalogue metadata: no drive is read, nothing is copied, moved or deleted, and no content is verified.')
        lines = ['OK', f'S\thdr\t{hx("|".join(cols))}', f'S\ttotaltext\t{hx(totaltext)}', f'S\tselectiontext\t{hx(selectiontext)}',
                 f'S\tcoverage\t{hx(" | ".join(notes))}', f'N\tmatchcount\t{matching}', f'N\tsortcol\t{sortcol}', f'N\tsortdesc\t{int(sortdesc)}',
                 f'N\tpages\t{pages}'] + self._cons_state()
        for key, cells in rows:
            lines.append('R\t%s\t%s' % (hx('k' + key), '\t'.join(hx(c) for c in cells)))
        return lines
