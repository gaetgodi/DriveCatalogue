"""Helper-service operations for catalogue-folder synchronisation (mixed into catalogue_browse_service.Engine).  See catalogue_sync.py."""
from __future__ import annotations

from pathlib import Path

import catalogue_sync as sync


T = chr(9)


def _hx(text) -> str:
    return str(text).encode('utf-8', 'surrogatepass').hex().upper()


class SyncOps:
    def _sync_registry_dir(self):
        try:
            return Path((self.session / 'catalogue-directory.txt').read_text(encoding='utf-8').strip())
        except OSError as exc:
            raise sync.SyncError('The catalogue registry directory is not known to the helper') from exc

    def _sync_forget(self, databases):
        """Drop cached opened catalogues so the next use re-validates them."""
        cache = getattr(self, 'ms_cache', {})
        for db in databases:
            old = cache.pop(db, None)
            if old is not None and old.browser:
                old.browser.close()

    def op_sync_state(self, a):
        return ['OK', 'S\tfolder\t' + _hx(sync.remembered_folder(self._sync_registry_dir()))]

    def op_sync_scan(self, a):
        self.cancel.clear()
        reg = self._sync_registry_dir()
        folder = a.get('folder', '').strip()
        res = sync.scan_folder(folder, reg, self.cancel)
        sync.remember_folder(reg, folder)
        lines = ['OK', 'S\tfolder\t' + _hx(folder), f'N\tunrelated\t{res["unrelated"]}', f'N\tindexes\t{res["indexes_skipped"]}']
        for i in res['items']:
            lines.append('Q\t%s\t%s\t%s\t%s\t%s\t%s' % (_hx(i['database']), _hx(i['label']), i['status'], _hx(i['detail']), _hx(i.get('redundant', '')), i.get('index', '')))
        return lines

    def op_sync_apply(self, a):
        """Register the listed new catalogues, remove the listed missing registrations (the GUI asked the owner first) and prepare
        missing or outdated portable indexes of this folder's catalogues.  Registry file and indexes only."""
        self.cancel.clear()
        reg = self._sync_registry_dir()
        folder = a.get('folder', '').strip()
        add = [d for d in a.get('add', '').split('\n') if d]
        remove = [d for d in a.get('remove', '').split('\n') if d]
        removed = sync.remove_missing(folder, reg, remove) if remove else []
        self._sync_forget(removed)
        out = {'registered': [], 'failed': []}
        if add:
            out = sync.register_new(folder, reg, add)
        self._sync_forget(out['registered'])
        prepared = []
        if a.get('prepare', '1') == '1':
            targets = list(out['registered']) + sync.registered_in_folder(folder, reg)     # new AND already registered catalogues of this folder
            self._sync_forget(targets)
            prepared = sync.prepare_indexes(targets, progress=lambda t: (self.watch_cancel(), self.progress(t)), cancel=self.cancel, cache_dir=self.cache_dir)
        count = {k: sum(1 for p in prepared if p['action'] == k) for k in ('created', 'refreshed', 'reused', 'failed', 'cancelled')}
        parts = [f'Registrations added: {len(out["registered"])}; removed: {len(removed)}.']
        if prepared:
            parts.append(f'Indexes - created: {count["created"]}, refreshed: {count["refreshed"]}, reused unchanged: {count["reused"]}, failed: {count["failed"]}'
                         + (f', not reached (cancelled): {count["cancelled"]}' if count['cancelled'] else '') + '.')
        fails = [f'NOT REGISTERED {Path(db).name}: {why}' for db, why in out['failed']]
        fails += [f'INDEX FAILED {Path(p["database"]).name}: {p["error"]}' for p in prepared if p['action'] == 'failed']
        text = ' '.join(parts) + (' ' + ' | '.join(fails) if fails else ' No failures.')
        lines = ['OK', 'S' + T + 'message' + T + _hx(text.strip()), f'N' + T + f'registered' + T + f'{len(out["registered"])}', f'N' + T + f'removed' + T + f'{len(removed)}',
                 f'N' + T + f'created' + T + f'{count["created"]}', f'N' + T + f'refreshed' + T + f'{count["refreshed"]}', f'N' + T + f'reused' + T + f'{count["reused"]}',
                 f'N' + T + f'failed' + T + f'{count["failed"] + len(out["failed"])}']
        return lines + self.op_mscatalogues(a)[1:]            # the refreshed registry, for every list that shows registered catalogues
