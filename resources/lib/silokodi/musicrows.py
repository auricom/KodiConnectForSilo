# -*- coding: utf-8 -*-
"""The rows of Skyline's Music page: what the Apple Music add-on has for the
viewer (its Listen Now shelves, their playlists, what was played lately),
and its other pages.

The add-on fetches each of its pages as it's opened, a second or two each on
a TV box, so the rows are listed in the background and kept: the page opens
with them at once. They're asked for again when the page opens, once they're
FRESH old, and now and then while somebody is there who uses it; never while
a video plays. A page that didn't come (the connection was down) leaves the row
it gave before, and is asked for again soon.

What was played lately is the add-on's list and what was played here: Apple
is told of each song, but not of the album or playlist it was started from,
so its list has only what was played with other apps. An address or a page a
song was started from (heard) goes first at once.

Each card has its cover's colour (music.cover_tint), for the page and the
album's or playlist's own. Working it out also has Kodi keep the cover."""
import json
import os
import time
from urllib.parse import parse_qs, urlsplit

import xbmc
import xbmcaddon

from . import fileio, keymap, kodi, mapping, menu, rows

ADDON = 'plugin.audio.applemusic'
MENU = 'plugin://%s/' % ADDON
PAGE = MENU + '?action='
LISTEN_NOW, PLAYLISTS, PLAYED = PAGE + 'listennow', PAGE + 'library&kind=playlists', PAGE + 'recent&kind=played'
PAGE_SHOWN = 'Window.IsActive(home) + String.IsEqual(Window(Home).Property(silo.page),music)'
YOURS = 'Your Playlists'  # the row after Listen Now's shelves
SIGN_IN = 'signin'  # the entry its menu has until somebody signed in
SHELVES = 4  # of Listen Now's
CARDS = 12  # in a row: Skyline's build_home.py OTHER_CARDS
ROWS = 7  # and its PAGE_ROWS
FIELDS = ('type', 'card.title', 'card.sub', 'hero.title', 'hero.facts', 'art.poster', 'tint', 'music.path', 'music.play')
FIRST = 10  # seconds after a start
FRESH = 600  # seconds the rows are left alone, however often the page opens
AGAIN = 3600  # seconds until they're asked for with the page closed...
LATELY = 14 * 86400  # ...where it was opened within this
REST = 60  # seconds since the remote was used: nobody is about to open it
SOON = 15  # until the next try when the add-on gave nothing, or not every page, and some rows aren't there yet, else
AFTER_FAILURE = 300  # this; doubles...
AT_MOST = 6 * 3600  # ...up to this, or AGAIN where most pages came
GAP = 0.05  # seconds between two covers' colours
KEPT = ('file', 'filetype', 'label', 'art', 'artist')  # of an entry
# The colours of the last row's tiles, which have no picture.
TILES = ((0.75, 0.25, 0.35), (0.3, 0.35, 0.8), (0.1, 0.55, 0.45), (0.75, 0.45, 0.1), (0.5, 0.25, 0.7), (0.1, 0.45, 0.7))


def saved_path():
    return os.path.join(kodi.profile_dir(), 'music_rows.json')


def load():
    """{'at' (0 while a page is still to come), 'opened', 'signed_out', 'rows': [[title, [card]]], 'played': the row's name, 'here' and 'theirs':
    [[when, entry]] of what was played here and what the add-on lists}."""
    try:
        with open(saved_path(), encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    for name in ('rows', 'here', 'theirs'):
        if not isinstance(data.get(name), list):
            data[name] = []
    return data


def listing(address, count=CARDS):
    """What the add-on lists there: [{'file', 'filetype', 'label', 'art', 'artist'}]; None when it couldn't."""
    found = kodi.jsonrpc('Files.GetDirectory', directory=address, media='music', properties=['art', 'artist'],
                         limits={'start': 0, 'end': count})
    return None if found is None else found.get('files') or []


def action(entry):
    """What an entry's address asks the add-on for: 'album', 'playlist', 'station'..., '' for none."""
    return (parse_qs(urlsplit(entry.get('file') or '').query).get('action') or [''])[0]


def identity(entry):
    """What an entry is, whichever page listed it."""
    asks = parse_qs(urlsplit(entry.get('file') or '').query)
    return (action(entry), asks['id'][0]) if asks.get('id') else entry.get('file')


def stamped(entries, before, now):
    """[[when, entry]] of the add-on's list of what was played lately, which has no times: those that came in at
    its top since before (the same, last time) were played now; the rest keep theirs."""
    times = {identity(entry): when for when, entry in before}
    top = identity(before[0][1]) if before else None
    found, came = [], bool(before)
    for place, entry in enumerate(entries):
        key = identity(entry)
        came = came and (key not in times or (place == 0 and key != top))
        found.append([now - place / 1000.0 if came else times.get(key, 0), {name: entry[name] for name in KEPT if name in entry}])
    return found


def is_page(entry):
    return entry.get('filetype') == 'directory'


def picture(entry):
    art = entry.get('art') or {}
    found = mapping.art_text(art.get('thumb') or art.get('icon'))
    return '' if found.startswith('Default') else found


def card(entry, row, tints):
    """An entry as a card of the row named row. An album is listed on one
    line ('Artist - Album'): its name, with the artist under it."""
    title, sub, kind = menu.plain(entry.get('label')), '', action(entry)
    if kind == 'album' and ' - ' in title:
        sub, _, title = title.partition(' - ')
    elif not is_page(entry):
        sub = ', '.join(entry.get('artist') or [])
    said = sub or {'playlist': 'Playlist', 'station': 'Station', 'album': 'Album'}.get(kind, '')
    cover = picture(entry)
    return {'type': 'music', 'card.title': title, 'card.sub': sub, 'hero.title': title,
            'hero.facts': u' \u00b7 '.join(part for part in (said, row) if part), 'art.poster': cover,
            'tint': tints.get(cover, ''), 'music.path' if is_page(entry) else 'music.play': entry.get('file') or ''}


def tile(entry, place):
    """One of the add-on's own pages: a coloured tile with its name."""
    title = menu.plain(entry.get('label'))
    return {'type': 'music', 'card.title': title, 'hero.title': title, 'tint': mapping.page_tint(*TILES[place % len(TILES)]),
            'music.path': entry.get('file') or ''}


class MusicRows(object):
    """publish: service.publish_values; tint: a cover's colour (music.Music.tint)."""

    def __init__(self, monitor, publish, tint):
        self.monitor = monitor
        self.publish_values = publish
        self.tint = tint
        self.data = load()
        self.shown = False
        self.there = None  # whether the add-on is, once looked
        self.notes = []  # (when, what) songs were started from, until the next look
        self.due = 0  # not before then, after a failure
        self.wait = self.first_wait()

    def first_wait(self):
        whole = self.data['rows'] and self.data.get('at') and not self.data.get('signed_out')
        return AFTER_FAILURE if whole else SOON

    def later(self, at_most):
        """The next try put off, each time for longer; how long."""
        wait = self.wait
        self.due, self.wait = time.time() + wait, min(wait * 2, at_most)
        return wait

    def watch(self):
        """The thread."""
        wait = FIRST
        while not self.monitor.waitForAbort(wait):
            wait = 1
            try:
                self.tick()
            except Exception as error:  # a bad look must not end the thread
                self.due = time.time() + AFTER_FAILURE
                kodi.log_warning('Music rows: %s' % error)

    def tick(self):
        there = (xbmc.getSkinDir() == keymap.SKIN and keymap.skin_has(keymap.MUSIC_FILE)
                 and xbmc.getCondVisibility('System.AddonIsEnabled(%s)' % ADDON))
        if there != self.there:
            self.there = there
            self.publish()
        if not there:
            return
        shown = xbmc.getCondVisibility(PAGE_SHOWN)
        opened, self.shown = shown and not self.shown, shown
        if opened:
            self.data['opened'] = time.time()
        if self.notes:
            self.note()
        if self.wanted(opened):
            self.fill()

    # ----- what was played lately -----

    def heard(self, source):
        """What a song was just started from: a card's address, or an album or playlist (musicpages.open_list)."""
        self.notes.append((time.time(), source))

    def note(self):
        """Those go first in the row, which shows it at once."""
        came = False
        while self.notes:
            when, source = self.notes.pop(0)
            entry = source if isinstance(source, dict) else self.carded(source)
            if entry and picture(entry):
                here = [one for one in self.data['here'] if identity(one[1]) != identity(entry)]
                self.data['here'], came = ([[when, entry]] + here)[:CARDS], True
        if not came or self.data.get('signed_out'):
            return
        title = self.data.get('played') or 'Recently Played'
        row = [title, [card(entry, title, self.tints()) for entry in self.lately()]]
        found = self.data['rows']
        place = next((n for n, (name, _) in enumerate(found) if name.lower() == title.lower()), None)
        if place is not None:
            found[place] = row
        elif found and len(found) < ROWS:
            found.insert(len(found) - 1, row)
        self.publish()
        if self.colour():
            self.publish()
        fileio.write_json(saved_path(), self.data)

    def carded(self, address):
        """The card here that plays address, as an entry."""
        for _, cards in self.data['rows']:
            for one in cards:
                if one.get('music.play') == address:
                    return {'file': address, 'filetype': 'file', 'label': one['card.title'], 'art': {'thumb': one.get('art.poster')}}
        return None

    def lately(self):
        """Both lists as one, the last played first."""
        found = {}
        for when, entry in sorted(self.data['here'] + self.data['theirs'], key=lambda one: -one[0]):
            found.setdefault(identity(entry), entry)
        return [entry for entry in found.values() if action(entry) and picture(entry)][:CARDS]

    def tints(self):
        """{cover: its colour} of the cards there are."""
        return {one.get('art.poster'): one.get('tint') for _, cards in self.data['rows'] for one in cards if one.get('tint')}

    # ----- asking for them -----

    def wanted(self, opened):
        now = time.time()
        if now < self.due or xbmc.getCondVisibility('Player.HasVideo'):
            return False
        age = now - (self.data.get('at') or 0)
        if not self.data['rows'] or (opened and self.data.get('signed_out')):
            return True
        if not self.data.get('played') and not self.data.get('signed_out'):  # kept by a version that didn't know it
            return True
        return (self.shown and age >= FRESH) or (
            age >= AGAIN and now - (self.data.get('opened') or 0) < LATELY and xbmc.getGlobalIdleTime() < REST)

    def interrupted(self):
        return self.monitor.abortRequested() or xbmc.getCondVisibility('Player.HasVideo')

    def fill(self):
        """The rows asked for, shown as they are, then again with their colours."""
        started = time.time()
        found = self.rows()
        if found is None:
            if not self.interrupted():
                kodi.log_warning('Music rows: nothing from the add-on, asking again in %d s' % self.later(AT_MOST))
                if not self.data['rows']:  # its own menu, rather than a page with nothing on it
                    self.data['rows'] = [self.menu_row()]
                    self.publish()
                    self.data['rows'] = []
            return
        self.data.update(found)
        if found['at']:
            self.wait = self.first_wait()
        else:
            kodi.log_warning('Music rows: not every page came, asking again in %d s' % self.later(AGAIN))
        self.publish()
        if self.colour():
            self.publish()
        fileio.write_json(saved_path(), self.data)
        kodi.log('Music rows: %s in %.1f s' % (', '.join('%s %d' % (title, len(cards)) for title, cards in self.data['rows']),
                                               time.time() - started))

    @staticmethod
    def menu_row(asks=''):
        """A row of one tile that opens the add-on's own menu, where its sign-in is: asks, the sign-in entry's label."""
        name = xbmcaddon.Addon(ADDON).getAddonInfo('name')
        return [name, [dict(tile({'label': name, 'file': MENU}, 0), **{'card.title': 'Sign in' if asks else 'Open',
                                                                     'hero.facts': menu.plain(asks)})]]

    def rows(self):
        """{'rows', 'signed_out', 'at'} as the add-on has them now, 'at' 0 when a page didn't come; None when it gave
        nothing or something began to play."""
        pages = listing(MENU, 50)
        if not pages:
            return None
        sign_in = next((entry for entry in pages if action(entry) == SIGN_IN), None)
        if sign_in:
            return {'signed_out': True, 'rows': [self.menu_row(sign_in.get('label'))], 'at': time.time()}
        tints = self.tints()
        played = next((menu.plain(entry.get('label')) for entry in pages if action(entry) == 'recent'), 'Recently Played')
        before = [] if self.data.get('signed_out') else self.data['rows']
        rows_found, missed = [], []

        def add(title, address):
            if self.interrupted():
                return False
            entries = listing(address)
            if entries is None:
                missed.append(address)
            if title.lower() == played.lower():
                self.data['played'] = title
                if entries is not None:
                    self.data['theirs'] = stamped(entries, self.data['theirs'], time.time())
                entries = self.lately()
            entries = entries or []
            if title.lower() not in [row[0].lower() for row in rows_found]:
                cards = [card(entry, title, tints) for entry in entries if action(entry) and picture(entry)]
                if not cards and address in missed:
                    cards = next((kept for name, kept in before if name.lower() == title.lower()), [])
                if cards:
                    rows_found.append([title, cards])
            return True
        shelves = listing(LISTEN_NOW, 30)
        if shelves is None:
            missed.append(LISTEN_NOW)
            names = [title for title, _ in before]
            rows_found += before[:names.index(YOURS) if YOURS in names else -1][:SHELVES]
        for shelf in shelves or []:
            if is_page(shelf) and len(rows_found) < SHELVES and not add(menu.plain(shelf.get('label')), shelf['file']):
                return None
        if not add(YOURS, PLAYLISTS):
            return None
        if played.lower() not in [row[0].lower() for row in rows_found] and not add(played, PLAYED):
            return None
        if not rows_found:
            return None
        others = [entry for entry in pages if is_page(entry) and action(entry) not in ('', 'listennow')]
        rows_found.append(['More', [tile(entry, place) for place, entry in enumerate(others)]])
        return {'signed_out': False, 'rows': rows_found[:ROWS], 'at': 0 if missed else time.time()}

    def colour(self):
        """Each card's colour from its cover, where it has none yet; whether any came."""
        came = False
        for _, cards in self.data['rows']:
            for one in cards:
                if one.get('tint') or not one.get('art.poster'):
                    continue
                if self.interrupted() or self.monitor.waitForAbort(GAP):
                    return came
                one['tint'] = self.tint(one['art.poster'])
                came = came or bool(one['tint'])
        return came

    def publish(self):
        props = {}
        if self.there:
            props['silo.music.there'] = '1'
            for number, (title, cards) in enumerate(self.data['rows'][:ROWS], 1):
                props.update(rows.row_properties(number, cards, 'music', CARDS, FIELDS))
                props['silo.music.%d.title' % number] = title
                props['silo.music.%d.path' % number] = '1'  # Skyline's rows show where there's one
        self.publish_values('silo.music.', props)
