"""Identify the Windows volume capabilities used by native preparation."""
import ctypes
import os
from pathlib import Path
import stat

PERSISTENT_ACLS = 0x00000008
HARD_LINKS = 0x00400000


def volume_info(path):
    if os.name != "nt":
        return "", PERSISTENT_ACLS | HARD_LINKS
    path = Path(path).absolute()
    existing = next((p for p in (path, *path.parents) if p.exists()), None)
    if existing is None:
        raise ValueError("The selected drive is unavailable. Reconnect it and retry.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    volume = ctypes.create_unicode_buffer(32768)
    if not kernel.GetVolumePathNameW(str(existing), volume, len(volume)):
        raise ctypes.WinError(ctypes.get_last_error())
    filesystem = ctypes.create_unicode_buffer(256)
    flags = ctypes.c_uint32()
    if not kernel.GetVolumeInformationW(volume.value, None, 0, None, None,
                                       ctypes.byref(flags), filesystem, len(filesystem)):
        raise ctypes.WinError(ctypes.get_last_error())
    return filesystem.value, flags.value


def require_build_volume(path):
    name, _ = volume_info(path)
    if name.upper() in ("FAT", "FAT32"):
        raise ValueError("The workspace uses FAT32, which cannot store large build files. Choose an NTFS or exFAT workspace in Settings.")


def require_shared_game_volume(path):
    name, flags = volume_info(path)
    if not flags & HARD_LINKS:
        raise ValueError(f"The original game files are on {name or 'a filesystem'} without hardlink support. The compact modded environment requires a game drive with Windows hardlinks (such as NTFS). Select an existing compatible installation on such a drive.")


# ------------------------------------------------------------------ links (Astra XO Modkit)

SURROGATE = 0x20000000          # Windows' mark for a name that stands for another place


def leads_away(path, info=None):
    """Is this name only a link to another place? A drive that is connected as a folder is none. A file or folder that Windows keeps in a special way is none either,
    in OneDrive for example, compressed or without doubles. They all look like links at first, and people who had them were turned away."""
    info = path.lstat() if info is None else info
    if stat.S_ISLNK(info.st_mode):
        return True
    tag = getattr(info, "st_reparse_tag", 0)
    if not tag & SURROGATE:
        return False
    if tag == stat.IO_REPARSE_TAG_MOUNT_POINT:
        try:
            return not os.readlink(path).lower().startswith("\\\\?\\volume{")
        except OSError:
            return True
    return True


def real_place(path):
    """The same place without links on the way there. A path that has none stays exactly as it is."""
    path = Path(path).absolute()
    for part in (path, *path.parents):
        try:
            if leads_away(part):
                return path.resolve()
        except OSError:
            continue
    return path


def unname(path):
    """Take one name of a file away. The file stays as long as it has another one, and nothing about it changes: the game's files are often protected against writing,
    and lifting that for one name would lift it for all of them."""
    if os.name != "nt":
        path.unlink()
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CreateFileW.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p)
    kernel.SetFileInformationByHandle.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel.CreateFileW(str(path), 0x00010000, 7, None, 3, 0x00200000, None)         # the right to delete, and a link itself instead of its target
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        how = ctypes.c_uint32(1 | 2 | 16)                   # delete it, at once, although it is protected against writing
        done = kernel.SetFileInformationByHandle(handle, 21, ctypes.byref(how), ctypes.sizeof(how))
    finally:
        kernel.CloseHandle(handle)
    if not done:
        path.unlink()                                       # Windows before 2018 doesn't know this way


def can_link(folder):
    """May this program make a link to a file on another drive? Windows asks for its developer mode, or for an administrator."""
    probe = Path(folder) / f".link-{os.getpid()}"
    try:
        os.symlink(__file__, probe)
    except OSError:
        return False
    probe.unlink()
    return True


def join_folder(source, target):
    """Let a folder that isn't there yet stand for one on another drive. That needs no special right."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(source), str(target))
    else:
        os.symlink(source, target, target_is_directory=True)
