# -*- coding: utf-8 -*-
"""Back on an info page reached from another: the page it came from, with
the card picked there focused again.

Kodi can't open an info page over another, so a Silo-style skin's More Like
This, box set row, an episode's Show and a person's titles close the page
(and the person page) and have this add-on open the next. Back then left
for Home. So the add-on keeps a trail of the pages left that way, in Home
window properties (a plugin call lives only as long as its action):

- silokodi.info_page: the page shown last, {'open': how to open it, 'token'}
  (the skin copies its token, the ListItem's silo.page_token, to the page);
- silokodi.info_trail: the pages left for the next one, oldest first, each
  with the control and item picked there (and the person page's facts when
  the title was picked on a person's page);
- silokodi.trail_token: the page whose Back goes back along the trail.

The skin notes where a title was picked, as it closes the page
(Home's silo.trail.from: "<page token>|<control>|<item>", control "person"
for the person page; a row that follows the cast adds "|<cast member>", the
one highlighted), and its Back on an info page (Skyline's window 1194)
closes the page and runs mode=infoback when the page's token is the trail's.
A page opened any other way starts a new trail."""
import json
import time
import uuid

import xbmc
import xbmcgui

from . import kodi

PAGE = 'info_page'
TRAIL = 'info_trail'
TOKEN = 'trail_token'
FROM = 'silo.trail.from'  # the skin's, on Home (not silokodi.)
# How long a trail gets (Back that many pages; older ones drop off).
MAX_TRAIL = 10
PERSON_PAGE, PERSON_GRID = 1195, 5301  # Skyline's person page and its titles
CAST_ROW = 70  # Skyline's Cast & Crew
PERSON_FIELDS = ('id', 'tmdb', 'name', 'bio', 'born', 'age', 'died', 'place', 'photo', 'type')
# How long the page, and then its row, may take to show before giving up.
PAGE_WAIT, ROW_WAIT = 10.0, 5.0


def picked(value):
    """The skin's silo.trail.from as {'token', 'control', 'item'} (item from 0,
    as Kodi's CurrentItem counts from 1; None for a button), or None."""
    parts = (value or '').split('|')
    if len(parts) not in (3, 4) or not parts[0]:
        return None
    token, control, item = parts[:3]
    if control != 'person' and not control.isdigit():
        return None
    found = {'token': token, 'control': control, 'item': max(int(item) - 1, 0) if item.isdigit() else None}
    if len(parts) == 4 and parts[3].isdigit():
        found['cast'] = max(int(parts[3]) - 1, 0)
    return found


def next_trail(trail, current, came_from, how):
    """The trail once a page opens. how: 'keep' (the same page again, after a
    trailer) and 'back' (one taken off the trail) leave it as it is; a page
    picked on the page shown last adds that page; any other starts afresh."""
    if how in ('keep', 'back'):
        return list(trail)
    if came_from and current and came_from['token'] == current.get('token'):
        entry = {'open': current['open'], 'control': came_from['control'], 'item': came_from['item']}
        for more in ('person', 'cast'):
            if came_from.get(more) is not None:
                entry[more] = came_from[more]
        return (list(trail) + [entry])[-MAX_TRAIL:]
    return []


def load(key, default):
    try:
        value = json.loads(kodi.get_property(key) or 'null')
    except ValueError:
        return default
    return value if isinstance(value, type(default)) else default


def new_token():
    return uuid.uuid4().hex[:12]


def showing(token):
    """Whether the page with this token is the one open."""
    return bool(xbmc.getCondVisibility('Window.IsVisible(movieinformation)') and
                xbmc.getInfoLabel('Window(movieinformation).Property(silo.page_token)') == token)


def shown(listitem, open_params, how='fresh', restore=None, token=None):
    """Note the page about to open (open_params: how to open it again) and
    give it its token (one of new_token's already told the service); with
    restore, have the service focus the card picked (and reopen the person
    page) once it shows."""
    home = xbmcgui.Window(10000)
    came_from = picked(home.getProperty(FROM))
    home.clearProperty(FROM)
    if came_from and came_from['control'] == 'person':
        came_from['person'] = {field: home.getProperty('silo.person.%s' % field) for field in PERSON_FIELDS}
    trail = next_trail(load(TRAIL, []), load(PAGE, {}), came_from, how)
    token = token or new_token()
    kodi.set_property(TRAIL, json.dumps(trail))
    kodi.set_property(PAGE, json.dumps({'open': open_params, 'token': token}))
    kodi.set_property(TOKEN, token if trail else '')
    listitem.setProperty('silo.page_token', token)
    if restore:
        from .serviceclient import ask_service
        # page, not token: ask_service sends its own key as token.
        ask_service('command/info_restore', timeout=3, page=token, restore=json.dumps(restore))


def back():
    """The last page off the trail, as (how to open it, what to restore), or
    None. The skin has closed the page Back was pressed on."""
    trail = load(TRAIL, [])
    if not trail:
        return None
    entry = trail.pop()
    kodi.set_property(TRAIL, json.dumps(trail))
    restore = {'control': entry.get('control'), 'item': entry.get('item')}
    for more in ('person', 'cast'):
        if entry.get(more) is not None:
            restore[more] = entry[more]
    return entry.get('open') or {}, restore


def restore(token, wanted, monitor=None):
    """In the service: once the page with token shows, the person page over
    it again (when the title came from one), then focus the card picked,
    when its row has loaded. Left alone if the viewer has moved meanwhile."""
    monitor = monitor or xbmc.Monitor()

    def wait(condition, seconds):
        end = time.time() + seconds
        while time.time() < end and not monitor.abortRequested():
            if condition():
                return True
            monitor.waitForAbort(0.1)
        return False

    if not wait(lambda: showing(token), PAGE_WAIT):
        return
    person = wanted.get('person')
    control = wanted.get('control')
    if person:
        home = xbmcgui.Window(10000)
        for field, value in person.items():
            home.setProperty('silo.person.%s' % field, value or '')
        xbmc.executebuiltin('ActivateWindow(%d)' % PERSON_PAGE)
        if not wait(lambda: xbmc.getCondVisibility('Window.IsVisible(%d)' % PERSON_PAGE), PAGE_WAIT):
            return
        control = PERSON_GRID
    if not str(control or '').isdigit():
        return
    control, item = int(control), wanted.get('item')
    if item is None:  # a button
        xbmc.executebuiltin('SetFocus(%d)' % control)
        return
    item = int(item)
    start = settled_focus(monitor)

    def loaded(row=control, place=item):
        count = xbmc.getInfoLabel('Container(%d).NumItems' % row)
        return count.isdigit() and int(count) > place

    def theirs():
        """The row under the cast lists the highlighted one's titles, not the last one's."""
        return loaded() and (xbmc.getInfoLabel('Container(%d).ListItemAbsolute(%d).Property(silo.with)' % (control, item))
                             == xbmc.getInfoLabel('Container(%d).ListItem.Label' % CAST_ROW))
    cast = wanted.get('cast')
    if cast is not None:
        if not wait(lambda: loaded(CAST_ROW, int(cast)), ROW_WAIT) or xbmc.getInfoLabel('System.CurrentControlId') != start:
            return
        xbmc.executebuiltin('SetFocus(%d,%d,absolute)' % (CAST_ROW, int(cast)))

        def on_cast():
            return xbmc.getInfoLabel('System.CurrentControlId') == str(CAST_ROW)
        # Kodi moves the focus a moment later; the row can be theirs before that (the page opened a second time).
        if wait(on_cast, ROW_WAIT) and wait(lambda: theirs() or not on_cast(), ROW_WAIT) and on_cast():
            xbmc.executebuiltin('SetFocus(%d,%d,absolute)' % (control, item))
        return
    if not wait(loaded, ROW_WAIT):
        kodi.log_debug('Info trail: row %d never reached item %d' % (control, item))
        return
    now = xbmc.getInfoLabel('System.CurrentControlId')
    if now != start:
        kodi.log_debug('Info trail: focus moved from %s to %s; left there' % (start, now))
        return
    xbmc.executebuiltin('SetFocus(%d,%d,absolute)' % (control, item))
    kodi.log_debug('Info trail: focused row %d item %d (was on %s)' % (control, item, start))


def settled_focus(monitor, steady=0.3, longest=1.5):
    """The control focused once the page's own onloads have run (they set
    the focus a few frames after it shows): the same for steady seconds."""
    end = time.time() + longest
    focus, since = xbmc.getInfoLabel('System.CurrentControlId'), time.time()
    while time.time() < end and not monitor.abortRequested():
        monitor.waitForAbort(0.05)
        now = xbmc.getInfoLabel('System.CurrentControlId')
        if now != focus:
            focus, since = now, time.time()
        elif time.time() - since >= steady:
            break
    return focus
