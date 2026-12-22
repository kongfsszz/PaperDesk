"""Show the requested folder in Explorer without changing Windows focus settings."""
from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import unquote, urlsplit

from shortcuts import call, guid, method

_ptr = c.c_void_p
_shell_windows = guid('9BA05972-F6A8-11CF-A442-00A0C90A8F39')
_iid_windows = guid('85CB6900-4D95-11CF-960C-0080C7F4EE85')
_iid_browser = guid('D30C1661-CDAF-11D0-8A3E-00C04FC9E26E')


class _Index(c.Structure):
    """VT_I4 VARIANT passed by value to IShellWindows::Item."""
    _fields_ = [('vt', w.WORD), ('reserved', w.WORD * 3),
                ('index', c.c_size_t), ('padding', c.c_size_t)]


@contextmanager
def _windows():
    ole = c.WinDLL('ole32')
    hr = ole.CoInitializeEx(None, 2)
    if hr < 0 and hr & 0xffffffff != 0x80010106:
        raise OSError('无法访问 Windows Shell')
    windows = _ptr()
    try:
        if ole.CoCreateInstance(_shell_windows, None, 4, _iid_windows, c.byref(windows)) < 0:
            raise OSError('无法访问文件资源管理器')
        yield windows
    finally:
        if windows:
            method(windows, 2, w.ULONG)(windows)
        if hr >= 0:
            ole.CoUninitialize()


def _matches(url, folder):
    location = urlsplit(url, allow_fragments=False)
    if location.scheme != 'file':
        return False
    path = unquote(location.path)
    return Path('//' + location.netloc + path if location.netloc else path.lstrip('/')) == folder


def _folder_window(windows, folder):
    # Window titles can be identical. Compare Explorer's full file URL instead.
    count = w.LONG()
    call(windows, 7, [_ptr], c.byref(count))
    for i in reversed(range(count.value)):
        item, browser, url = _ptr(), _ptr(), _ptr()
        try:
            call(windows, 8, [_Index, _ptr], _Index(vt=3, index=i), c.byref(item))
            if not item:
                continue
            call(item, 0, [_ptr, _ptr], _iid_browser, c.byref(browser))
            call(browser, 30, [_ptr], c.byref(url))  # IWebBrowser2::get_LocationURL
            if not url or not _matches(c.wstring_at(url), folder):
                continue
            hwnd = w.HWND()
            call(browser, 37, [_ptr], c.byref(hwnd))  # IWebBrowserApp::get_HWND
            if hwnd.value:
                return hwnd.value
        except (OSError, ValueError):
            continue  # A tab may close while Explorer enumerates it.
        finally:
            if url:
                c.windll.oleaut32.SysFreeString(url)
            for obj in (browser, item):
                if obj:
                    method(obj, 2, w.ULONG)(obj)


def _raise_window(user, hwnd):
    if user.IsIconic(hwnd):
        user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE, preserving a maximized window
    if user.GetForegroundWindow() == hwnd or user.SetForegroundWindow(hwnd):
        return
    # If keyboard focus stays in the browser, raise Explorer visually. Leave user-pinned windows alone.
    if user.GetWindowLongW(hwnd, -20) & 8:  # GWL_EXSTYLE / WS_EX_TOPMOST
        return
    flags = 0x4213  # ASYNCWINDOWPOS | NOOWNERZORDER | NOACTIVATE | NOMOVE | NOSIZE
    if user.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags):  # HWND_TOPMOST
        user.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)  # HWND_NOTOPMOST


def show(path, *, select=False):
    """Call only for a validated local path in response to an explicit user action."""
    path = Path(path)
    folder = path.parent if select else path
    user = c.WinDLL('user32')
    user.GetForegroundWindow.restype = w.HWND
    user.IsIconic.argtypes = user.SetForegroundWindow.argtypes = [w.HWND]
    user.GetWindowLongW.argtypes = [w.HWND, c.c_int]
    user.ShowWindowAsync.argtypes = [w.HWND, c.c_int]
    user.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
    original = user.GetForegroundWindow()
    if select:
        subprocess.Popen([str(Path(os.environ['SystemRoot'])/'explorer.exe'), '/select,', str(path)])
    else:
        os.startfile(str(folder))
    try:
        with _windows() as windows:
            # Explorer can reuse a minimized window or publish a new tab asynchronously.
            for delay in (0, .04, .08, .12, .2, .3, .45, .6):
                if delay:
                    time.sleep(delay)
                hwnd = _folder_window(windows, folder)
                current = user.GetForegroundWindow()
                if current and current not in (original, hwnd):
                    return  # The user switched applications during the launch.
                if hwnd:
                    _raise_window(user, hwnd)
                    return
    except OSError:
        pass  # Explorer already received the open request.
