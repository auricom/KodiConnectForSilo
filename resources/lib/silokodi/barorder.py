# -*- coding: utf-8 -*-
"""The order of the buttons in Skyline's bar, moved with the arrows on its
Customise menu page.

Kept in the skin's own settings (SkylineBar<n> names the button in the bar's
nth place), not in a file here: Skyline puts Home's bar together from them as
Home loads, before this add-on has started or without it. A place not set has
its usual button, so a bar nobody has changed has none set. A button hidden, or
with nothing behind it here (no TV channels), keeps its place."""
import xbmc
import xbmcgui

from . import kodi, menu

# Skyline's build_home.py BAR_USUAL; own1 and own2 are the viewer's items (menu.py).
USUAL = ('recents', 'home', 'movies', 'series', 'requests', 'tv', 'youtube', 'own1', 'own2', 'music', 'cameras', 'house')
PLACES = range(1, len(USUAL) + 1)
SETTING = 'SkylineBar%d'
# The Customise menu page's lines, one for each place (its build_menu.py): itself, its group, its arrows.
LINES, GROUPS, UP, DOWN = 11500, 11520, 11540, 11560


def own(place):
    """The name here of the viewer's item at place (from 0)."""
    return 'own%d' % (place + 1)


def whole(order):
    """order with every button in it once. One it doesn't name (new since it was made) goes after the one before it in
    the usual order."""
    out = []
    for name in order:
        if name in USUAL and name not in out:
            out.append(name)
    for at, name in enumerate(USUAL):
        if name not in out:
            out.insert(out.index(USUAL[at - 1]) + 1 if at else 0, name)
    return out


def saved():
    return [xbmc.getInfoLabel('Skin.String(%s)' % (SETTING % n)) for n in PLACES]


def load():
    return whole([name or usual for name, usual in zip(saved(), USUAL)])


def save(order):
    """Only the places that change: Kodi writes the skin's settings each time."""
    for n, was, name, usual in zip(PLACES, saved(), order, USUAL):
        setting, wanted = SETTING % n, '' if name == usual else name
        if wanted != was:
            xbmc.executebuiltin('Skin.SetString(%s,%s)' % (setting, wanted) if wanted else 'Skin.Reset(%s)' % setting, True)


def holding():
    """One press at a time (menu.changing)."""
    return menu.changing(menu.saved_path() + '.bar')


def listed(n):
    """Whether the page has a line for the bar's nth place: whatever is there, there's something behind it."""
    return xbmc.getCondVisibility('Control.IsVisible(%d)' % (GROUPS + n))


def move(n, by):
    """The button in the nth place to the next place that way with a line of its own, those between it and there one
    back. The focus goes with it, on the same arrow while that has somewhere to go."""
    with holding():
        ahead = [to for to in (range(n - 1, 0, -1) if by < 0 else range(n + 1, len(USUAL) + 1)) if listed(to)]
        if not (1 <= n <= len(USUAL) and ahead):
            return
        order, to = load(), ahead[0]
        order.insert(to - 1, order.pop(n - 1))
        save(order)
    menu.focus((UP if (by < 0) == (len(ahead) > 1) else DOWN) + to)


def usual():
    """Every button back in its usual place, once they say so."""
    if xbmcgui.Dialog().yesno(kodi.string(30428), kodi.string(30429)):
        with holding():
            save(USUAL)
        xbmc.sleep(60)  # the page draws them there first
        menu.focus(LINES + next((n for n in PLACES if listed(n)), USUAL.index('home') + 1))


def item_gone(place):
    """The viewer's item at place (from 0) was deleted, and those after it are each one place down (menu.py): they stay
    where they are in the bar."""
    with holding():
        order = load()
        names = [own(k) for k in range(menu.PLACES)]
        now = dict(zip(names, names[:place] + names[-1:] + names[place:-1]))
        save([now.get(name, name) for name in order])


def line(place):
    """The line of the viewer's item at place (from 0)."""
    return LINES + load().index(own(place)) + 1


def start():
    """The service's start: an order an older or a newer Skyline left is made whole."""
    save(load())
