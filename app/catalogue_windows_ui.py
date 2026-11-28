"""Native filename selection only; this module never opens a catalogue."""
import ctypes as c
from ctypes import wintypes as w
import threading


class OpenFileName(c.Structure):
    _fields_ = [('lStructSize',w.DWORD),('hwndOwner',w.HWND),('hInstance',w.HINSTANCE),
                ('lpstrFilter',w.LPCWSTR),('lpstrCustomFilter',w.LPWSTR),('nMaxCustFilter',w.DWORD),
                ('nFilterIndex',w.DWORD),('lpstrFile',w.LPWSTR),('nMaxFile',w.DWORD),
                ('lpstrFileTitle',w.LPWSTR),('nMaxFileTitle',w.DWORD),('lpstrInitialDir',w.LPCWSTR),
                ('lpstrTitle',w.LPCWSTR),('Flags',w.DWORD),('nFileOffset',w.WORD),
                ('nFileExtension',w.WORD),('lpstrDefExt',w.LPCWSTR),('lCustData',w.LPARAM),
                ('lpfnHook',c.c_void_p),('lpTemplateName',w.LPCWSTR),('pvReserved',c.c_void_p),
                ('dwReserved',w.DWORD),('FlagsEx',w.DWORD)]


def choose_catalogue(owner, directory='', *, cancelled=None, _api=None, suggested=''):
    api=_api or c.WinDLL('comdlg32',use_last_error=True)
    select=api.GetSaveFileNameW
    select.argtypes=[c.POINTER(OpenFileName)];select.restype=w.BOOL
    error=api.CommDlgExtendedError;error.argtypes=[];error.restype=w.DWORD
    filename=c.create_unicode_buffer(32768)
    if suggested: filename.value=suggested  # editable suggestion; the owner may type any other name
    options=OpenFileName()
    options.lStructSize=c.sizeof(options);options.hwndOwner=int(owner)
    options.lpstrFilter='SQLite catalogue (*.sqlite)\0*.sqlite\0\0'
    options.lpstrFile=c.cast(filename,w.LPWSTR);options.nMaxFile=len(filename)
    options.lpstrInitialDir=directory or None
    options.lpstrTitle='Choose or create a catalogue';options.lpstrDefExt='sqlite'
    # Explorer, existing parent, no CWD changes, hide read-only, sizing, no MRU.
    # Omit OFN_OVERWRITEPROMPT: selection never writes or replaces a file.
    options.Flags=0x00080000|0x00000800|0x00000008|0x00000004|0x00800000|0x02000000|0x00010000
    done=threading.Event()
    watcher=None
    if _api is None and (owner or cancelled):
        # The broker must still shut down if its JQt owner exits while choosing.
        user=c.WinDLL('user32',use_last_error=True)
        kernel=c.WinDLL('kernel32',use_last_error=True)
        kernel.GetCurrentThreadId.restype=w.DWORD
        thread_id=kernel.GetCurrentThreadId()
        user.IsWindow.argtypes=[w.HWND];user.IsWindow.restype=w.BOOL
        callback=c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
        user.EnumThreadWindows.argtypes=[w.DWORD,callback,w.LPARAM]
        user.GetWindowTextW.argtypes=[w.HWND,w.LPWSTR,c.c_int]
        user.PostMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]
        @callback
        def close_picker(hwnd,_):
            title=c.create_unicode_buffer(128)
            user.GetWindowTextW(hwnd,title,len(title))
            if title.value==options.lpstrTitle:
                user.PostMessageW(hwnd,0x10,0,0)
            return True
        def watch():
            while not done.wait(.1):
                try:
                    stop=(owner and not user.IsWindow(int(owner))) or (cancelled and cancelled())
                except OSError:
                    stop=True
                if stop:
                    user.EnumThreadWindows(thread_id,close_picker,0)
        watcher=threading.Thread(target=watch,daemon=True);watcher.start()
    try:
        if select(c.byref(options)):
            return filename.value
        code=error()
        if code:
            raise OSError(code,'Windows catalogue picker failed (CommDlgExtendedError)')
        return ''
    finally:
        done.set()
        if watcher:watcher.join(1)
