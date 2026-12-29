"""Which programs run right now, asked from Windows itself (Astra XO Modkit).

tasklist.exe can hang for minutes when a single program does not answer, seen on 27 December 2026. Then nothing could be
installed or started. This takes a few milliseconds and waits for nobody.
"""
import ctypes
from ctypes import wintypes

from . import families


class _Entry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]


def _file(api, pid):
    """The program file of a process, or "" when Windows does not tell."""
    api.OpenProcess.restype, api.OpenProcess.argtypes = wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    api.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    handle = api.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        text, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        return text.value if api.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)) else ""
    finally:
        api.CloseHandle(handle)


def running():
    """[(file name in lower case, process id), ...]"""
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    api.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    for call in (api.Process32FirstW, api.Process32NextW):
        call.argtypes, call.restype = (wintypes.HANDLE, ctypes.POINTER(_Entry)), wintypes.BOOL
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    shot = api.CreateToolhelp32Snapshot(2, 0)
    if shot in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry, found = _Entry(size=ctypes.sizeof(_Entry)), []
        more = api.Process32FirstW(shot, ctypes.byref(entry))
        while more:
            found.append((entry.name.lower(), entry.pid))
            more = api.Process32NextW(shot, ctypes.byref(entry))
        # the window of a launcher that somebody renamed, to Vodka.exe for example, is not the game
        return [(name, pid) for name, pid in found if not (families.PROGRAM.fullmatch(name) and families.is_window(_file(api, pid)))]
    finally:
        api.CloseHandle(shot)


def games():
    """The names of the launchers that have the game open right now."""
    return [name for name, _ in running() if name == "game_scarlett_master.exe" or families.PROGRAM.fullmatch(name) and not families.WINDOWS.search(name)]
