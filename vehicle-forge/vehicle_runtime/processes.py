"""Which programs run right now, asked from Windows itself (Astra XO Modkit).

tasklist.exe can hang for minutes when a single program does not answer, seen on 27 December 2026. Then nothing could be
installed or started. This takes a few milliseconds and waits for nobody.
"""
import contextlib
import ctypes
from ctypes import wintypes
from pathlib import Path
import time

from . import families

LATER = "native-later"           # the word behind the program of Tequila, Darner or Suspect Native that makes shaders after the game was closed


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


def _words(api, pid):
    """The command line of a process, or "" when Windows does not tell."""
    api.OpenProcess.restype, api.OpenProcess.argtypes = wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    ask = ctypes.WinDLL("ntdll").NtQueryInformationProcess
    ask.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG))
    handle = api.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        text, size = ctypes.create_string_buffer(1 << 16), wintypes.ULONG()
        if ask(handle, 60, text, len(text), ctypes.byref(size)):           # ProcessCommandLineInformation: how long it is, where it begins, and then the words themselves
            return ""
        return text.raw[16:16 + int.from_bytes(text.raw[:2], "little")].decode("utf-16-le", "replace")
    finally:
        api.CloseHandle(handle)


def _look():
    """What runs right now, without the programs that only make shaders behind a closed game, and those: [(file name in lower case, process id), ...], [(program file, process id), ...]"""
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
            found.append((entry.name.lower(), entry.pid, entry.parent))
            more = api.Process32NextW(shot, ctypes.byref(entry))
        late = {pid for name, pid, _ in found if name in families.LATER and LATER in _words(api, pid).split()}
        # the window of a launcher that somebody renamed, to Vodka.exe for example, is not the game
        rest = [(name, pid) for name, pid, parent in found if pid not in late and parent not in late and not (families.PROGRAM.fullmatch(name) and families.is_window(_file(api, pid)))]
        return rest, [(_file(api, pid), pid) for pid in sorted(late)]
    finally:
        api.CloseHandle(shot)


def running():
    """[(file name in lower case, process id), ...]"""
    return _look()[0]


def behind():
    """The programs of Tequila, Darner and Suspect Native that go on making shaders after the game was closed: [(program file, process id), ...]"""
    return _look()[1]


def _held(lock):
    """Does somebody have this file for himself alone?"""
    try:
        lock.open("r+b").close()
        return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def stop_behind(patience=20):
    """Tequila, Darner and Suspect Native go on making shaders for a while after the game was closed, out of the same files we are about to change. Their own window ends that with a small file, and so do
    we (stop_later in their prepare.rs). Nothing is lost, they go on after the next game. Returns how many were asked."""
    asked = 0
    for program, _ in behind():
        folder = Path(program).parent / "native"
        stop, lock, end = folder / "preparing.stop", folder / "preparing.lock", time.monotonic() + patience
        with contextlib.suppress(OSError):
            stop.write_bytes(b"")
            asked += 1
            while time.monotonic() < end and (_held(lock) or any(path == program for path, _ in behind())):
                time.sleep(.2)
        with contextlib.suppress(OSError):
            stop.unlink(missing_ok=True)
    return asked


def games():
    """The names of the launchers that have the game open right now."""
    return [name for name, _ in running() if name == "game_scarlett_master.exe" or families.PROGRAM.fullmatch(name) and not families.WINDOWS.search(name)]
