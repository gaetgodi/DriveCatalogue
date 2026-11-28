"""DC6D helper operations behind the Consolidation workspace window (acq_*).  The window only shows results and sends the owner's
choices; calculation happens in J (catalogue_acquire.ijs, started by catalogue_acquire.py), SQLite and Python as documented in
DC6D_ACQUISITION.md.  Nothing here writes to a source, a medium or a catalogue."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import catalogue_acquire as acq
import catalogue_repository as rp
import catalogue_selection as sel

T = '\t'


def _hx(text) -> str:
    return str(text).encode('utf-8', 'surrogatepass').hex().upper()


def human(n) -> str:
    n = float(n)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if n < 1024 or unit == 'TiB':
            return f'{n:.0f} {unit}' if unit == 'B' else f'{n:.2f} {unit}'
        n /= 1024


def clock(seconds) -> str:
    s = int(seconds)
    return f'{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}'


def source_line(s: dict) -> str:
    mark = 'recommended' if s.get('recommended') else ''
    failed = s['failed'] + s['deferred']
    return (f'{s["rank"]:>2}. {s["name"]} | {s["type"]} | selected {s["selected"]:,} ({human(s["selected_bytes"])}) | '
            f'outstanding {s["outstanding"]:,} ({human(s["outstanding_bytes"])}) | estimated unique {human(s["est_unique_bytes"])} | '
            f'verified preserved {s["preserved"]:,} ({s["progress"] * 100:.0f}%) | attention {failed:,}' + (f' | {mark}' if mark else ''))


def source_detail(s: dict) -> list:
    status = ', '.join(f'{acq.STATUS_TEXT.get(k, k)}: {v}' for k, v in sorted(s['status_counts'].items())) or 'none'
    return [
        f'{s["name"]}   (source {s["source_id"]}, {s["type"]}{", case-sensitive paths" if s["case_sensitive"] else ""})',
        f'Selected: {s["selected"]:,} occurrences, {human(s["selected_bytes"])} logical',
        f'Outstanding (selected, not yet preserved): {s["outstanding"]:,} occurrences, {human(s["outstanding_bytes"])} logical; '
        f'ready to acquire {s["pending"]:,} ({human(s["pending_bytes"])}); unknown size {s["unknown_size"]:,}',
        f'ESTIMATE from metadata (name + size + time, not verified): about {human(s["est_unique_bytes"])} in {s["est_unique"]:,} file(s) would be new; '
        f'potential overlap {human(s["est_overlap_bytes"])} (already preserved {human(s["est_covered_bytes"])}, repeated inside this source {human(s["est_intra_bytes"])}); '
        f'{human(s["est_shared_bytes"])} of the new part is also offered by other sources.',
        f'The estimate can be wrong in both directions: files with equal metadata may differ, and different names may hold equal content. At most '
        f'{human(s["pending_bytes"])} could be new.',
        f'VERIFIED (SHA-256 of bytes actually read): {s["preserved"]:,} occurrence(s) preserved ({human(s["preserved_bytes"])} logical); this source added '
        f'{s["physical_new_items"]:,} new item(s), {human(s["physical_new_bytes"])} physical.',
        f'Acquisition status: {status}',
        f'Also catalogued in another snapshot of the same volume (one read could serve both): {s["siblings"]:,}',
    ]


class AcquireOps:
    acq_last_media = None

    # -- helpers ---------------------------------------------------------------------------------------------------------------
    def _acq_jbin(self):
        jbin = acq.JBIN_OVERRIDE or acq.find_jbin()
        if jbin is None:
            raise acq.AcquireError('The J engine (jconsole) was not found, so the source priorities cannot be calculated.')
        return jbin

    def _acq_project_ids(self):
        """(project object or None, repository project_id or None, why-not text)"""
        p = self.cons_project
        if p is None:
            return None, None, 'No consolidation project is open.'
        if self.repo is None:
            return p, None, 'No repository is open.'
        row = self.repo.db.execute('SELECT project_id, rules_hash FROM project WHERE external_id=?', (p.meta('project_id', ''),)).fetchone()
        if row is None:
            return p, None, 'The project is not associated with this repository yet.'
        return p, row[0], ''

    def _acq_next(self):
        """(key, text) of the most useful next action."""
        p, pid, why = self._acq_project_ids()
        if p is None:
            return 'project', 'Choose or create the consolidation project (what do you want to preserve?).'
        if self.repo is None:
            return 'repository', 'Create or open the repository (where do you want to preserve it?).'
        if pid is None:
            return 'associate', 'Associate the project with the repository. No drive is read and nothing is copied.'
        row = self.repo.db.execute('SELECT rules_hash FROM project WHERE project_id=?', (pid,)).fetchone()
        if row and row[0] != p.rules_hash():
            return 'associate', 'The project\'s decisions changed after it was associated. Associate again so the repository follows the project.'
        plan = acq.stored_plan(self.repo, [pid])
        if plan is None or plan['status'] != 'current':
            return 'plan', ('Calculate the source priorities.' if plan is None else 'The priorities are out of date (something changed). Recalculate them.')
        if plan['recommended'] is None:
            outstanding = sum(s['outstanding'] for s in plan['sources'])
            if outstanding:
                return 'attention', f'{outstanding:,} selected occurrence(s) need attention (failed or deferred). Select a source and use Retry failed.'
            return 'done', 'Every selected occurrence is verified and preserved.'
        rec = next(s for s in plan['sources'] if s['source_id'] == plan['recommended'])
        return 'acquire', f'Insert or connect "{rec["name"]}" (recommended), choose its drive and press Acquire - or choose another source that is convenient.'

    def _acq_reply(self, message='', extra=()):
        lines = ['OK', 'S' + T + 'message' + T + _hx(message)]
        names = [name for name, _, _ in sel.list_projects(self._cons_dir())]
        lines.append('S' + T + 'saved_projects' + T + _hx('\n'.join(names)))
        p, pid, why = self._acq_project_ids()
        lines.append('S' + T + 'project' + T + _hx(p.name if p is not None else ''))
        lines.append('S' + T + 'repository' + T + _hx(str(self.repo.root) if self.repo is not None else ''))
        lines.append('S' + T + 'repository_name' + T + _hx(self.repo.name if self.repo is not None else ''))
        lines.append('S' + T + 'associated' + T + _hx('1' if pid is not None else '0'))
        key, text = self._acq_next()
        lines.append('S' + T + 'next_key' + T + _hx(key))
        lines.append('S' + T + 'next_text' + T + _hx(text))
        plan = acq.stored_plan(self.repo, [pid]) if (self.repo is not None and pid is not None) else None
        lines.append('S' + T + 'plan_status' + T + _hx(plan['status'] if plan else 'none'))
        if plan:
            lines.append('S' + T + 'plan_time' + T + _hx(plan['created_utc']))
            lines.append('S' + T + 'recommended' + T + _hx(str(plan['recommended'] or '')))
            for s in plan['sources']:
                s = {**s, 'recommended': s['source_id'] == plan['recommended']}
                lines.append('Q' + T + _hx(s['source_id']) + T + _hx(source_line(s)) + T + _hx('\n'.join(source_detail(s))) + T + _hx(s['type']) + T +
                             _hx(s['pending']) + T + _hx(s['failed'] + s['deferred']))
        kpi = {f'k{i}': '-' for i in range(1, 7)}
        if plan:
            kpi['k1'] = f'{sum(s["selected"] for s in plan["sources"]):,}'
            kpi['k2'] = f'{sum(s["preserved"] for s in plan["sources"]):,}'
            outstanding = sum(s['outstanding'] for s in plan['sources'])
            kpi['k3'] = f'{outstanding:,} ({human(sum(s["outstanding_bytes"] for s in plan["sources"]))})'
            kpi['k4'] = '~ ' + human(sum(s['est_unique_bytes'] for s in plan['sources'])) + ' (estimate)'
        if self.repo is not None:
            v = acq.verified_summary(self.repo)
            stats = self._repo_stats()
            kpi['k5'] = human(v['physical_bytes'])
            kpi['k6'] = human(stats['free_bytes'])
            lines.append('U' + T + _hx(f'VERIFIED in this repository: {v["content_items"]:,} distinct content item(s), {human(v["physical_bytes"])} physical; '
                                       f'{v["preserved_occurrences"]:,} historical occurrence(s) preserved ({human(v["logical_bytes"])} logical); '
                                       f'{v["verified_duplicate_links"]:,} verified duplicate relationship(s).'))
            lines.append('U' + T + _hx(f'Free space on the repository drive: {human(stats["free_bytes"])}.'))
            if plan:
                total_est = sum(s['est_unique_bytes'] for s in plan['sources'])
                lines.append('U' + T + _hx(f'ESTIMATE (not verified): the remaining sources offer about {human(total_est)} of new content before overlap between sources is resolved; '
                                           f'calculated {plan["created_utc"][:19]} UTC in {plan["seconds"]} s.'))
            inc = self.repo.incomplete_operations()
            if inc:
                lines.append('U' + T + _hx(f'{len(inc)} interrupted operation(s) were found; they are recovered automatically before the next acquisition.'))
        lines += ['S' + T + key + T + _hx(value) for key, value in kpi.items()]
        return lines + list(extra)

    def _repo_stats(self):
        return acq.cached_stats(self.repo)

    def _acq_need_repo(self):
        if self.repo is None:
            raise rp.RepositoryError('Open or create a repository first (Repository...).')
        p, pid, why = self._acq_project_ids()
        if pid is None:
            raise rp.RepositoryError(why)
        return p, pid

    # -- operations ------------------------------------------------------------------------------------------------------------
    def op_acq_state(self, a):
        if self.repo is None:                      # the last remembered repository is reopened exactly as the Repository window does
            where = self._repo_remembered()
            if where and (Path(where) / rp.MARKER_NAME).is_file():
                try:
                    self.repo = rp.Repository.open(where)
                except rp.RepositoryError:
                    pass
        return self._acq_reply('')

    def op_acq_project(self, a):
        name = a.get('project', '').strip()
        path = next((p for n, p, _ in sel.list_projects(self._cons_dir()) if n == name), None)
        if path is None:
            raise rp.RepositoryError(f'No saved project named "{name}".')
        self.op_cons_open({'path': str(path)})
        return self._acq_reply(f'Project "{name}" is now the active project.')

    def op_acq_associate(self, a):
        p = self.cons_project
        if p is None:
            raise rp.RepositoryError('Choose the consolidation project first.')
        self.op_repo_associate({'project': p.name})
        return self._acq_reply(f'Project "{p.name}" is associated with the repository. No drive was read and nothing was copied.')

    def op_acq_plan(self, a):
        self.cancel.clear()
        p, pid = self._acq_need_repo()
        doc = acq.plan(self.repo, [pid], self._acq_jbin(), progress=lambda t: (self.watch_cancel(), self.progress(t)), cancel=self.cancel)
        n = len(doc['sources'])
        return self._acq_reply(f'Source priorities calculated for {n} source(s) in {doc["seconds"]} s. Figures marked ESTIMATE come from metadata, not from file content.')

    def op_acq_drives(self, a):
        import catalogue_scan_control as control
        import jqt_catalogue as jq
        lines = ['OK']
        for d in control.connected_drives(jq.volume_identity):
            ident = d.get('identity') or {}
            kind = 'optical' if ident.get('drive_type') == 5 else ('removable' if ident.get('drive_type') == 2 else 'fixed')
            lines.append('Q' + T + _hx(d['root']) + T + _hx(d['label']) + T + _hx(kind))
        return lines

    def op_acq_check(self, a):
        p, pid = self._acq_need_repo()
        info = acq.check_media(self.repo, int(a['source']), a['drive'])
        return ['OK', 'S' + T + 'status' + T + _hx(info['status']), 'S' + T + 'message' + T + _hx(info['message']),
                'N' + T + 'needs_confirmation' + T + ('1' if info['needs_confirmation'] else '0')]

    def op_acq_defer(self, a):
        n = acq.defer_failures(self.repo, int(a['source']))
        return self._acq_reply(f'{n:,} unresolved occurrence(s) set aside (deferred). They stay recorded and can be retried with "Retry failed and deferred".')

    def _acq_progress(self, c):
        self.watch_cancel()
        done = c['processed']
        self.progress(f'Acquiring {c["source"]}: {done:,} of {c["total"]:,} files processed • {human(c["logical_bytes"])} verified • '
                      f'new {c["new"]:,} • verified duplicates {c["duplicate"]:,} • physical +{human(c["physical_bytes"])} • '
                      f'failures {c["failed"]:,} • deferred {c["deferred"]:,} • elapsed {clock(c["elapsed"])} • current: {c["current"]}')

    def op_acq_run(self, a):
        self.cancel.clear()
        p, pid = self._acq_need_repo()
        source = int(a['source'])
        retry = int(a.get('retry', '0'))
        recovered = acq.recover_for_continuation(self.repo)
        try:
            summary = acq.acquire_source(self.repo, source, a['drive'], [pid], self._acq_jbin(), confirmed=a.get('confirmed', '0') == '1', retry=retry,
                                         allow_partial=a.get('partial', '0') == '1', accept_changed=a.get('changed', '0') == '1',
                                         progress=self._acq_progress, cancel=self.cancel)
        except acq.AcquireError as exc:
            lines = self._acq_reply('')
            return lines + ['N' + T + 'blocked' + T + '1', 'S' + T + 'blocked_text' + T + _hx(str(exc))]
        text = self._acq_summary_text(summary, recovered)
        # recalculate the remaining sources' contribution automatically: the interface refreshes with the new recommendation
        self.progress('Recalculating the priorities of the remaining sources')
        try:
            acq.plan(self.repo, [pid], self._acq_jbin(), progress=lambda t: self.progress(t), cancel=None)
        except acq.AcquireError as exc:
            text += f'\nThe priorities could not be recalculated: {exc}'
        return self._acq_reply('Acquisition attempt finished: ' + summary['state'], ['S' + T + 'summary' + T + _hx(text), 'S' + T + 'run_state' + T + _hx(summary['state'])])

    def _acq_summary_text(self, s, recovered) -> str:
        rem = s.get('remaining', {})
        lines = [f'Source: {s["media"]["name"] if s.get("media") else s["source_id"]}']
        if s['state'] == 'nothing-to-do':
            return '\n'.join(lines + ['Nothing was pending for this source.'])
        state = {'completed': 'This acquisition attempt completed.', 'cancelled': 'The attempt was cancelled; nothing already committed was lost and the rest stays pending.',
                 'stopped': f'The attempt stopped because {s["stop_reason"]}; the remaining files stay pending.'}[s['state']]
        lines.append(state)
        lines += [
            f'Files processed this attempt: {s["processed"]:,} of {s["total"]:,}; elapsed {clock(s["elapsed"])}.',
            f'VERIFIED: {s["logical_bytes"]:,} logical bytes read and checked ({human(s["logical_bytes"])}).',
            f'Newly preserved content items: {s["new"]:,}; verified duplicates (content already in the repository, or identical files read once): {s["duplicate"]:,}.',
            f'Physical bytes added to the repository: {s["physical_bytes"]:,} ({human(s["physical_bytes"])}). Physical storage saving this attempt: '
            f'{human(max(0, s["logical_bytes"] - s["physical_bytes"]))} (verified, for the files processed only; no promise about other sources).',
            f'Failures: {s["failed"]:,} ({", ".join(f"{acq.STATUS_TEXT[k]} {v}" for k, v in sorted(s["by_status"].items()) if k in acq.FAILURES) or "none"}); '
            f'deferred: {s["deferred"]:,}.',
            'Every selected occurrence of this source is now preserved.' if s['all_selected_preserved'] else
            'NOT every selected occurrence of this source is preserved yet: ' + (', '.join(f'{acq.STATUS_TEXT.get(k, k)} {v}' for k, v in sorted(rem.items())) or 'see the list'),
        ]
        if recovered['operations'] or recovered['reset_in_progress']:
            lines.append(f'Before starting, {len(recovered["operations"])} interrupted operation(s) were recovered and {recovered["reset_in_progress"]} file(s) were made pending again.')
        return '\n'.join(lines)
