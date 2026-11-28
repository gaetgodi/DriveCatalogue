"""Acquisition/registry helper for native JQt. Does not launch or supervise J."""
import argparse
import ctypes
from ctypes import wintypes
from pathlib import Path
import sys
import threading
import time
import traceback

from jqt_catalogue import checked_path, service_scan, ROOT
from catalogue_scan_control import CatalogueRegistry


def serve(session, directory, parent_pid):
    session=checked_path(session)
    directory=checked_path(directory)
    if not session.is_dir() or session.is_relative_to(ROOT) or directory.is_relative_to(ROOT):
        raise ValueError('Private session and catalogue storage must be outside the repository')
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
    kernel.WaitForSingleObject.restype=wintypes.DWORD
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    kernel.CloseHandle.restype=wintypes.BOOL
    parent=kernel.OpenProcess(0x100000,False,parent_pid)  # SYNCHRONIZE only
    if not parent:
        raise ctypes.WinError(ctypes.get_last_error())
    failures=[]
    def run():
        try:
            service_scan(session,CatalogueRegistry(directory))
        except BaseException:
            failures.append(traceback.format_exc())
            traceback.print_exc()
    worker=threading.Thread(target=run)
    try:
        worker.start()
        (session/'scan-service-ready').touch()
        while worker.is_alive():
            if kernel.WaitForSingleObject(parent,0)!=258:
                for name in ('quit','cancel','scan-cancel'):
                    (session/name).touch()
                break
            time.sleep(.1)
    finally:
        for name in ('quit','cancel','scan-cancel'):
            (session/name).touch()
        worker.join()  # Acquisition owns durable cancellation; never terminate it.
        kernel.CloseHandle(parent)
    if failures:
        raise RuntimeError('Scanner service failed; see scan-service.log')
    (session/'scan-service-closed').touch()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--session',required=True,type=Path)
    p.add_argument('--catalogue-directory',required=True,type=Path)
    p.add_argument('--parent-pid',required=True,type=int)
    a=p.parse_args()
    with (a.session/'scan-service.log').open('a',encoding='utf-8') as log:
        sys.stdout=sys.stderr=log
        try:
            serve(a.session,a.catalogue_directory,a.parent_pid)
        except BaseException:
            traceback.print_exc()
            raise SystemExit(1)
