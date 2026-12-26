# SPDX-License-Identifier: GPL-3.0-only
# Part of Vehicle Forge by zexrox, https://github.com/zexrox/vehicle-forge. Changed for Astra XO Modkit in December 2026:
# only the one function that the garage needs is left.
"""Checks for local package folders."""
import stat


def ordinary_path(path, *, missing=False):
    """Reject Windows reparse points along a local package path."""
    path = path.absolute()
    for part in reversed((path, *path.parents)):
        try:
            info = part.lstat()
        except FileNotFoundError:
            if missing and part == path:
                return
            raise
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked vehicle package path")
