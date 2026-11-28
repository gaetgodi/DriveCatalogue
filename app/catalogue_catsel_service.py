"""Helper-service operations for the unified catalogue selection window (mixed into catalogue_browse_service.Engine).  See catalogue_catsel.py."""
from __future__ import annotations

from pathlib import Path

import catalogue_catsel as catsel
import catalogue_sync as sync

T = chr(9)


def _hx(text) -> str:
    return str(text).encode('utf-8', 'surrogatepass').hex().upper()


def _num(v) -> str:
    return '' if v is None else str(int(v))


class CatselOps:
    def _csel_lines(self):
        reg = self._sync_registry_dir()
        lines = []
        for r in catsel.catalogue_rows(reg, self._registry_entries()):
            lines.append('Q' + T + T.join((_hx(r['database']), _hx(r['label']), _num(r['files']), _num(r['bytes']), r['availability'], r['index'], _hx(r['detail']))))
        return lines

    def op_csel_list(self, a):
        """Every registered catalogue with its statistics and index state, plus the remembered browsing selection and name filter."""
        reg = self._sync_registry_dir()
        found = self._csel_detect(reg)
        saved = catsel.load_selection(reg)
        return (['OK', 'S' + T + 'selected' + T + _hx('\n'.join(saved['selected'])), 'S' + T + 'filter' + T + _hx(saved['filter'])]
                + found + self._csel_lines())

    def _csel_detect(self, reg):
        """DC6C feedback: catalogues that appeared in the designated catalogue folder are registered when the window opens (registration only:
        no index is built, no drive scanned, nothing removed).  Returns reply lines describing what happened."""
        try:
            res = sync.detect_new(reg, self.cancel)
        except Exception as exc:      # noqa: BLE001 - detection must never prevent the list from opening
            return ['S' + T + 'autoreg' + T + _hx(f'New catalogues could not be detected: {exc}'), 'N' + T + 'autoreg' + T + '0']
        names = [Path(d).name for d in res['registered']]
        text = ''
        if names:
            self._sync_forget(res['registered'])
            text = f'{len(names)} new catalogue(s) found in {res["folder"]} and registered: ' + ', '.join(names) + '.'
        if res['failed']:
            text += (' ' if text else '') + 'Not registered: ' + '; '.join(f'{Path(d).name} ({why})' for d, why in res['failed']) + '.'
        if res['missing']:
            text += (' ' if text else '') + f'{res["missing"]} registered catalogue(s) from that folder are missing; they stay listed until you remove them in Synchronize catalogue folder.'
        return ['S' + T + 'autoreg' + T + _hx(text), 'N' + T + 'autoreg' + T + str(len(names))]

    def op_csel_save(self, a):
        reg = self._sync_registry_dir()
        catsel.save_selection(reg, [d for d in a.get('dbs', '').split('\n') if d], a.get('filter', ''))
        return ['OK']

    def op_csel_prepare(self, a):
        """Create missing, refresh outdated or corrupt and reuse valid portable indexes of the listed catalogues.  One operation, one
        summary; never scans a drive.  The browsing selection is remembered at the same time."""
        self.cancel.clear()
        reg = self._sync_registry_dir()
        dbs = [d for d in a.get('dbs', '').split('\n') if d]
        catsel.save_selection(reg, dbs, a.get('filter', ''))
        self._sync_forget(dbs)
        prepared = sync.prepare_indexes(dbs, progress=lambda t: (self.watch_cancel(), self.progress(t)), cancel=self.cancel, cache_dir=self.cache_dir)
        self._sync_forget(dbs)
        count = {k: sum(1 for p in prepared if p['action'] == k) for k in ('created', 'refreshed', 'reused', 'failed', 'cancelled')}
        text = (f'Indexes - created: {count["created"]}, refreshed: {count["refreshed"]}, reused unchanged: {count["reused"]}, failed: {count["failed"]}'
                + (f', not reached (cancelled): {count["cancelled"]}' if count['cancelled'] else '') + '.')
        fails = [f'{Path(p["database"]).name}: {p["error"]}' for p in prepared if p['action'] == 'failed']
        text += (' FAILED: ' + ' | '.join(fails)) if fails else ' No failures.'
        lines = ['OK', 'S' + T + 'message' + T + _hx(text)]
        for k in ('created', 'refreshed', 'reused', 'failed', 'cancelled'):
            lines.append('N' + T + k + T + str(count[k]))
        for p in prepared:
            if p['action'] == 'failed':
                lines.append('U' + T + _hx(p['database']) + T + _hx(p['error']))
        return lines + self._csel_lines()
