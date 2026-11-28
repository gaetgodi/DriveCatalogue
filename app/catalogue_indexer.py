"""Builds or updates `<catalogue>.browser-index.sqlite` for every recorded snapshot of one catalogue.

Runs as its own low-priority process, started after a scan or refresh has been committed (and by `register_catalogues.py`).
It is separate from the scanner: the catalogue is opened read-only, a failure, cancellation or crash here can never affect
a completed scan, and the index is built in one transaction per snapshot (see catalogue_browse.ensure_index).

usage: python catalogue_indexer.py DATABASE [--status FILE] [--cancel FILE] [--parent-pid PID] [--snapshots all|latest]

Progress is written to the status file as one line: state|catalogue|phase|done|total|snapshot|snapshots|message
(state: running, done, failed, cancelled). The cancel file (created by the GUI's Cancel) or the death of the parent
process stops the build and rolls it back.
"""
import argparse
import os
import sys
import threading
import time
from pathlib import Path

import catalogue_browse as cb
from active_catalogue import QueryCancelled


def _parent_alive(pid: int) -> bool:
    if not pid:
        return True
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    handle = ctypes.windll.kernel32.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    alive = ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 258
    ctypes.windll.kernel32.CloseHandle(handle)
    return alive


def spawn(session, database):
    """Start the indexer for a just-committed catalogue as a separate low-priority process. Never raises: indexing is
    optional, derived work and must not affect the scan that produced the catalogue."""
    import subprocess
    try:
        session = Path(session)
        (session / 'index-cancel').unlink(missing_ok=True)
        flags = (0x08000000 | 0x4000) if os.name == 'nt' else 0   # no window, below-normal priority
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), str(database), '--status', str(session / 'index-status.txt'),
                          '--cancel', str(session / 'index-cancel'), '--parent-pid', str(os.getpid())],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        return True
    except Exception:  # noqa: BLE001
        return False


def run(database, status=None, cancel_file=None, parent_pid=0, snapshots='all', cache_dir=None) -> int:
    database = Path(database)
    name = database.name
    cancel = threading.Event()

    def write(state, phase='', done=0, total=0, i=0, n=0, message=''):
        if status:
            text = '|'.join(str(x).replace('|', '/').replace('\n', ' ') for x in (state, name, phase, done, total, i, n, message))
            try:
                tmp = Path(str(status) + '.tmp')
                tmp.write_text(text, encoding='utf-8')
                tmp.replace(status)
            except OSError:
                pass

    def watch():
        while not cancel.wait(0.25):
            if (cancel_file and Path(cancel_file).exists()) or not _parent_alive(parent_pid):
                cancel.set()
    if cancel_file and Path(cancel_file).exists():      # a cancel requested before we even started
        cancel.set()
    threading.Thread(target=watch, daemon=True).start()
    try:
        if cb.is_derived_index(database):
            raise cb.BrowseError('This is a derived browser index, not a catalogue')
        snaps = cb.list_snapshots(database)
        if snapshots == 'latest':
            snaps = snaps[:1]
        built = 0
        for i, snap in enumerate(snaps, 1):
            last = [0.0]

            def progress(info, i=i):
                now = time.monotonic()
                if now - last[0] > 0.5:
                    last[0] = now
                    write('running', info['phase'], info['done'], info['total'], i, len(snaps))
            write('running', 'checking', 0, 0, i, len(snaps))
            report = cb.ensure_index(database, snap, cache_dir, progress=progress, cancel=cancel)
            built += 0 if report.reused else 1
        write('done', '', 0, 0, len(snaps), len(snaps), f'{built} snapshot(s) indexed, {len(snaps) - built} already current')
        return 0
    except QueryCancelled:
        write('cancelled', message='Indexing cancelled; the catalogue is unchanged and the index will be built when it is next opened')
        return 3
    except Exception as exc:  # noqa: BLE001 - reported; must never propagate into the scan
        write('failed', message=f'{type(exc).__name__}: {exc}')
        return 1


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('database')
    p.add_argument('--status')
    p.add_argument('--cancel')
    p.add_argument('--parent-pid', type=int, default=0)
    p.add_argument('--snapshots', choices=('all', 'latest'), default='all')
    p.add_argument('--cache-directory')
    a = p.parse_args()
    if os.name == 'nt':   # below-normal priority: indexing must not slow the owner's work
        try:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        except Exception:  # noqa: BLE001
            pass
    sys.exit(run(a.database, a.status, a.cancel, a.parent_pid, a.snapshots, a.cache_directory))
