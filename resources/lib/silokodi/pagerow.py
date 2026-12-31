# -*- coding: utf-8 -*-
"""A show's or an episode's page put on its episode as soon as its episode
row has loaded.

A Silo-style skin puts the row there itself: as the page opens, when the
last page's row was long enough, else with its skin timers, which Kodi looks
at about twice a second. Until then it doesn't draw the row. The skin has a
hidden control for each row, shown while that row is still to be moved; the
page's own plugin call, idle while the page is open, does it. Only the row
moves, not the focus.

It asks for no label the skin works out from conditions (a $VAR): Kodi
reorders a condition's parts as it works them out and holds no lock for a
label, so doing it here while the page is drawn has crashed Kodi. It does
hold one for getCondVisibility."""
import time

import xbmc

# Each row's hidden control, the row, and where the number of the episode it is to be put on is.
MARKERS = ((6217, 64, 'Window(movieinformation).Property(silo.episode_number)'),
           (6218, 61, 'Container(62).ListItem.Episode'))
PAGE = 'Window.IsVisible(movieinformation)'
# How long the page may take to show, then its row to load; and between looks.
PAGE_WAIT, ROW_WAIT, LOOK = 5.0, 2.0, 0.02


def wanted():
    """The (row, episode number) still to be done, or None."""
    for marker, row, number in MARKERS:
        if xbmc.getCondVisibility('Control.IsVisible(%d)' % marker):
            return row, xbmc.getInfoLabel(number)
    return None


def step(row, number):
    """The (row, moves) that put the row on the episode wanted, or None: its
    cards aren't numbered from 1 (the skin's timers do those)."""
    if not number.isdigit() or int(number) < 1:
        return None
    if xbmc.getInfoLabel('Container(%s).ListItemAbsolute(%d).Episode' % (row, int(number) - 1)) != number:
        return None
    now = xbmc.getInfoLabel('Container(%s).CurrentItem' % row)
    return (row, int(number) - int(now)) if now.isdigit() else None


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
        asked = wanted()
        found = step(*asked) if asked else None
        if found:
            if found[1]:
                xbmc.executebuiltin('Control.Move(%d,%d)' % found)
            return
        if closed.wait(LOOK):
            return
