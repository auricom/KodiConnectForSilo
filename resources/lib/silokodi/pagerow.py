# -*- coding: utf-8 -*-
"""A show's or an episode's page put on its episode as soon as its episode
row has loaded.

A Silo-style skin puts the row there itself: as the page opens, when the
last page's row was long enough, else with its skin timers, which Kodi looks
at about twice a second. Until then it doesn't draw the row. The skin says
what's wanted in a label, "<row>,<episode number>", empty when there's
nothing to do; the page's own plugin call, idle while the page is open,
does it. Only the row moves, not the focus."""
import time

import xbmc

WANTED = 'Control.GetLabel(6216)'
PAGE = 'Window.IsVisible(movieinformation)'
# How long the page may take to show, then its row to load; and between looks.
PAGE_WAIT, ROW_WAIT, LOOK = 5.0, 2.0, 0.02


def step(wanted):
    """The (row, moves) that put the row on the episode wanted, or None: no
    such row, or its cards aren't numbered from 1 (the skin's timers do those)."""
    row, _, number = (wanted or '').partition(',')
    if not row.isdigit() or not number.isdigit() or int(number) < 1:
        return None
    if xbmc.getInfoLabel('Container(%s).ListItemAbsolute(%d).Episode' % (row, int(number) - 1)) != number:
        return None
    now = xbmc.getInfoLabel('Container(%s).CurrentItem' % row)
    return (int(row), int(number) - int(now)) if now.isdigit() else None


def place(closed):
    """Beside the page's Dialog().info: wait for the page and its row, and move
    it once. closed: an event, set once the page has closed (a thread left
    behind would keep the add-on's interpreter from the next call)."""
    end = time.time() + PAGE_WAIT
    while not xbmc.getCondVisibility(PAGE):
        if time.time() > end or closed.wait(LOOK):
            return
    end = time.time() + ROW_WAIT
    while time.time() < end and xbmc.getCondVisibility(PAGE):
        found = step(xbmc.getInfoLabel(WANTED))
        if found:
            if found[1]:
                xbmc.executebuiltin('Control.Move(%d,%d)' % found)
            return
        if closed.wait(LOOK):
            return
