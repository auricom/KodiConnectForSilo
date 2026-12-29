# -*- coding: utf-8 -*-
"""The plugin's code loaded before it's needed.

Kodi keeps the Python of the last plugin call or script it ran, and only
that one: the same add-on's next call runs in it at once, while any other's
starts afresh and loads its code, a third to half a second of a page's time
on a TV box. Another add-on's call in between drops it (the YouTube screen
loaded ahead is one, youtubeahead.py). So the service makes a call that does
nothing but load the code (mode=ready): soon after a start, after it has
used another add-on itself, and now and then as the remote rests on a card."""
import time

import xbmc

CALL = 'RunPlugin(plugin://plugin.video.kodiconnectforsilo/?mode=ready)'
AGAIN = 30  # seconds between calls as cards are rested on: one is next to nothing while the code is loaded

_called = {'at': None}


def load():
    _called['at'] = time.monotonic()
    xbmc.executebuiltin(CALL)


def soon():
    """The same, unless it was just done."""
    if _called['at'] is None or time.monotonic() - _called['at'] >= AGAIN:
        load()
