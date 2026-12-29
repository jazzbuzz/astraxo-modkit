"""A virus scanner looks into every new file for a moment, and as long as it does Windows lets nobody move the folder (Astra XO Modkit, GPL-3.0-only)."""
import time


def patient(call, *args):
    """Do it, and once more after a short wait while Windows says no. Gives up after about three seconds with Windows' own message."""
    for wait in (.02, .05, .1, .2, .4, .8, 1.4):
        try:
            return call(*args)
        except PermissionError:
            time.sleep(wait)
    return call(*args)
