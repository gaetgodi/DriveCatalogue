"""Opt-in guarded Windows discovery. Batch metadata is NEVER persisted.

The caller holds the accepted ancestor/directory guards and performs a fresh
non-following stat for each returned name. Only local NTFS is eligible; other
filesystems/platforms retain scandir. No fallback after a row is emitted.
"""
import contextlib
import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass
import errno
import os
import struct
import time

BUFFER_BYTES = 65536
CAPABILITY_ERRORS = frozenset((1, 50, 87, 120))


@dataclass(frozen=True, slots=True)
class Entry:
    name: str
    size: int
    mtime_ns: int
    birth_ns: int
    attributes: int
    file_id: int
    reparse_tag: int


def parse_batch(data):
    """Validate a bounded FILE_ID_EXTD_DIR_INFO buffer before yielding any row.

    The Win32 API supplies no bytes-returned count. Bound checks apply to the
    allocated, zeroed query buffer; an empty/padding record is invalid.
    """
    result = []
    offset = 0
    while True:
        if offset < 0 or offset + 88 > len(data):
            raise OSError(errno.EIO, 'truncated directory record')
        step, _index = struct.unpack_from('<II', data, offset)
        born, _access, written, _change, size, _allocation = struct.unpack_from('<6q', data, offset + 8)
        attrs, length, _ea, tag = struct.unpack_from('<4I', data, offset + 56)
        end = offset + 88 + length
        if not length or length % 2 or end > len(data) or size < 0:
            raise OSError(errno.EIO, 'invalid directory record length/size')
        if step and (step % 8 or step < 88 + length or offset + step + 88 > len(data)):
            raise OSError(errno.EIO, 'invalid next directory offset')
        name = data[offset + 88:end].decode('utf-16-le', errors='surrogatepass')
        if '\0' in name or '/' in name or '\\' in name:
            raise OSError(errno.EIO, 'invalid directory entry name')
        if name not in ('.', '..'):
            ident = int.from_bytes(data[offset + 72:offset + 88], 'little')
            epoch = 116444736000000000
            result.append(Entry(name, size, (written - epoch) * 100,
                                (born - epoch) * 100, attrs, ident, tag))
        if not step:
            return result
        offset += step


class Unsupported(OSError):
    pass


class WindowsAPI:
    def __init__(self):
        self.kernel = c.WinDLL('kernel32', use_last_error=True)
        def bind(name, args, result=w.BOOL):
            f = getattr(self.kernel, name)
            f.argtypes, f.restype = args, result
            return f
        self.create = bind('CreateFileW', [w.LPCWSTR,w.DWORD,w.DWORD,c.c_void_p,w.DWORD,w.DWORD,w.HANDLE], w.HANDLE)
        self.close = bind('CloseHandle', [w.HANDLE])
        self.query = bind('GetFileInformationByHandleEx', [w.HANDLE,c.c_int,c.c_void_p,w.DWORD])
        self.volume_path = bind('GetVolumePathNameW', [w.LPCWSTR,w.LPWSTR,w.DWORD])
        self.volume_info = bind('GetVolumeInformationW', [w.LPCWSTR,w.LPWSTR,w.DWORD,c.c_void_p,c.c_void_p,c.c_void_p,w.LPWSTR,w.DWORD])
        self.drive_type = bind('GetDriveTypeW', [w.LPCWSTR], w.UINT)

    def supported(self, path):
        absolute = os.path.abspath(path)
        # Explicit extended local drive paths are fine; UNC/extended UNC are not.
        if absolute.startswith('\\\\') and not (
                absolute.startswith('\\\\?\\') and len(absolute) > 5 and absolute[5] == ':'):
            return False, 'network/UNC path'
        root = c.create_unicode_buffer(32768)
        if not self.volume_path(absolute, root, len(root)):
            raise c.WinError(c.get_last_error())
        if self.drive_type(root.value) != 3:
            return False, 'non-local/fixed volume'
        fs = c.create_unicode_buffer(256)
        if not self.volume_info(root.value, None, 0, None, None, None, fs, len(fs)):
            raise c.WinError(c.get_last_error())
        return fs.value == 'NTFS', 'filesystem ' + fs.value

    def open(self, path):
        # FILE_LIST_DIRECTORY; share read/write, deny delete; OPEN_EXISTING;
        # FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT.
        handle = self.create(os.path.abspath(path), 1, 3, None, 3, 0x02200000, None)
        if handle == w.HANDLE(-1).value:
            raise c.WinError(c.get_last_error())
        try:
            tags = (w.DWORD * 2)()
            if not self.query(handle, 9, tags, c.sizeof(tags)):
                raise c.WinError(c.get_last_error())
            if tags[0] & 1024 or not tags[0] & 16:
                raise OSError(errno.EIO, 'directory is a reparse point or no longer a directory')
        except BaseException:
            self.close(handle)
            raise
        return handle

    def batch(self, handle):
        data = c.create_string_buffer(BUFFER_BYTES)  # fresh/zeroed: no stale tail
        if self.query(handle, 19, data, len(data)):
            return data.raw
        error = c.get_last_error()
        if error == 18:  # ERROR_NO_MORE_FILES, not any other failure
            return None
        if error in CAPABILITY_ERRORS:
            raise Unsupported(error, 'unsupported extended directory query')
        raise c.WinError(error)

    def finish(self, handle):
        if not self.close(handle):
            raise c.WinError(c.get_last_error())


class Reader:
    def __init__(self, api=None):
        self.api = api
        self.stats = dict(native_directories=0, rows=0, queries=0, query_seconds=0.0,
                          maximum_query_seconds=0.0, opened=0, closed=0,
                          close_failures=0, fallbacks={}, maximum_batch_bytes=0)

    def fallback(self, reason):
        values = self.stats['fallbacks']
        values[reason] = values.get(reason, 0) + 1

    @contextlib.contextmanager
    def entries(self, path, legacy=os.scandir, check_cancel=lambda: None):
        check_cancel()
        if self.api is None:
            if os.name != 'nt':
                self.fallback('non-Windows')
                with legacy(path) as entries:
                    yield entries
                return
            self.api = WindowsAPI()
        supported, reason = self.api.supported(path)
        if not supported:
            self.fallback(reason)
            with legacy(path) as entries:
                yield entries
            return
        check_cancel()
        handle = self.api.open(path)
        self.stats['opened'] += 1
        primary = False

        def batches():
            while True:
                check_cancel()
                start = time.perf_counter()
                try:
                    data = self.api.batch(handle)
                finally:
                    elapsed = time.perf_counter() - start
                    self.stats['queries'] += 1
                    self.stats['query_seconds'] += elapsed
                    self.stats['maximum_query_seconds'] = max(self.stats['maximum_query_seconds'], elapsed)
                if data is None:
                    return
                if len(data) > BUFFER_BYTES:
                    raise OSError(errno.EIO, 'oversized directory buffer')
                self.stats['maximum_batch_bytes'] = max(self.stats['maximum_batch_bytes'], len(data))
                rows = parse_batch(data)
                del data  # do not retain the raw 64 KiB while recursing into a child
                for row in rows:
                    self.stats['rows'] += 1
                    yield row

        iterator = batches()
        first = None
        use_fallback = False
        try:
            try:
                first = next(iterator)
            except StopIteration:
                pass
            except Unsupported as exc:
                self.fallback('unsupported first query: ' + str(exc.errno))
                use_fallback = True
            if not use_fallback:
                self.stats['native_directories'] += 1
                def rows():
                    if first is not None:
                        yield first
                    yield from iterator
                yield rows()
        except BaseException:
            primary = True
            raise
        finally:
            iterator.close()
            try:
                self.api.finish(handle)
                self.stats['closed'] += 1
            except OSError:
                self.stats['close_failures'] += 1
                if not primary:
                    raise
        if use_fallback:
            # Native handle is closed before starting legacy. Ancestor guards
            # belong to Scanner and remain held across this capability fallback.
            check_cancel()
            with legacy(path) as entries:
                yield entries
