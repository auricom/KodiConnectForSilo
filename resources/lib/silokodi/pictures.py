# -*- coding: utf-8 -*-
"""Films' and shows' pictures saved before they're first shown.

A sync writes a title's details and its pictures' addresses to Kodi's
database; Kodi fetches a picture, sizes it and keeps it in its texture cache
only as it is first drawn. A page of new titles so opened with blank posters,
and its logo came last. This saves the poster, logo and background of every
film and show Kodi doesn't have yet, the newest titles' first, as Kodi's own
library scan does for the titles it adds.

One picture at a time, never while something plays. The newest titles' are
saved at once; the rest of the library waits until the remote has been left
alone, and stops while the device is short of room."""
import shutil
import time
from urllib.parse import quote

import xbmc
import xbmcvfs

from . import keymap, kodi, mapping

KINDS = ('poster', 'clearlogo', 'fanart')  # in the order they're saved: what a page shows first
NEWEST = 40  # films, and shows, whose pictures don't wait for the remote to rest: about what their first rows hold
REST = 60  # seconds since the remote was used, for the rest of the library
FIRST = 45  # seconds after a start: Home has its own pictures to draw
SETTLE = 10  # seconds at least between two rounds: changes come in bursts
AGAIN = 6 * 3600  # between looks when nothing changed (Kodi's cache cleared, a picture that failed)
AFTER_FAILURES = 1800  # until the next look when Silo doesn't answer
IN_A_ROW = 5  # failures one after another: Silo is away, not the pictures
TRIES = 3  # then a picture is left for Kodi to ask for itself, until the next start
GAP = 0.1  # seconds between pictures
ROOM = 2 * 1024 ** 3  # bytes to leave free: below it only the newest titles' are saved
MARK = 100  # a round that saves at least this many says so as it starts


def wanted(titles, port, trimmed):
    """[(address, one of the newest titles')] in the order to save them.
    titles: [(kind of title, content id, kind of picture)], newest first.
    trimmed: whether the skin draws logos without their margins (logos.py)."""
    place, count, found = {}, {}, []
    for title_kind, content_id, kind in titles:
        if content_id not in place:
            place[content_id] = count[title_kind] = count.get(title_kind, 0) + 1
        address = mapping.art_url(port, content_id, kind)
        if kind == 'clearlogo' and trimmed:
            address += mapping.TRIMMED
        found.append((place[content_id] > NEWEST, KINDS.index(kind), place[content_id], address))
    return [(address, not older) for older, _kind, _place, address in sorted(found)]


def save(address):
    """Have Kodi fetch a picture into its texture cache; whether it's there now.
    Opening an image:// address does it (CImageFile), sized as for the screen."""
    picture = xbmcvfs.File('image://%s/' % quote(address, safe=''))
    try:
        return bool(picture.readBytes(1))
    finally:
        picture.close()


def room():
    """Free bytes where Kodi keeps its pictures; None when it can't be told."""
    try:
        return shutil.disk_usage(xbmcvfs.translatePath('special://thumbnails/')).free
    except (OSError, ValueError):  # not there yet, or a network share
        return None


class Pictures(object):
    """ready: whether pictures can be asked for at all (signed in, the library synced once)."""

    def __init__(self, db, port, monitor, ready):
        self.db = db
        self.port = port
        self.monitor = monitor
        self.ready = ready
        self.due = time.time() + FIRST
        self.began = self.due - SETTLE  # when the last round did (a change as Kodi starts waits for FIRST too)
        self.changed = False  # titles or their pictures changed: look again now
        self.failures = {}  # address -> times it failed

    def look_again(self):
        """Titles were added, or their pictures changed."""
        self.changed = True

    def watch(self):
        """The thread: a round when one is due, or the library changed."""
        while not self.monitor.waitForAbort(1):
            now = time.time()
            if now < self.due and not (self.changed and now >= self.began + SETTLE):
                continue
            self.changed = False
            self.began, self.due = now, now + AGAIN
            try:
                self.round()
            except Exception as error:  # a bad round must not end the thread
                kodi.log_warning('Saving pictures ahead: %s' % error)

    def missing(self):
        """What wanted() lists and Kodi doesn't have."""
        titles = self.db.title_pictures(KINDS)
        if not titles:
            return []
        # Kodi names each as image://<quoted address>/.
        have = {mapping.art_text(texture['url']) for texture in kodi.textures_under(mapping.art_prefix(self.port))}
        return [(address, newest) for address, newest in
                wanted(titles, self.port, xbmc.getSkinDir() == keymap.SKIN)
                if address not in have and self.failures.get(address, 0) < TRIES]

    def held(self, newest):
        """Whether this picture has to wait."""
        return (xbmc.getCondVisibility('Player.HasMedia') or not self.ready()
                or not newest and xbmc.getGlobalIdleTime() < REST)

    def round(self):
        """Save what's missing. Ends early when the library changes: its new
        titles come first in the next."""
        if not kodi.setting_bool('save_pictures') or not self.ready():
            return
        waiting = self.missing()
        if len(waiting) >= MARK:
            kodi.log('Saving %d pictures ahead, while nothing plays' % len(waiting))
        started, saved, row = time.time(), 0, []
        for address, newest in waiting:
            while self.held(newest) and not self.changed:
                if self.monitor.waitForAbort(1):
                    return
            if self.changed or not kodi.setting_bool('save_pictures'):
                break
            free = None if newest else room()
            if free is not None and free < ROOM:
                kodi.log('Saving pictures ahead stopped: %d MB free' % (free // 1024 ** 2))
                break
            if save(address):
                saved += 1
                self.count(row)
                row = []
            else:
                row.append(address)
                if len(row) >= IN_A_ROW:  # Silo is away: these aren't held against the pictures
                    self.due = time.time() + AFTER_FAILURES
                    kodi.log_warning('Saving pictures ahead: %d failed in a row, trying again later' % len(row))
                    row = []
                    break
            if self.monitor.waitForAbort(GAP):
                return
        self.count(row)
        if saved:
            kodi.log('Saved %d pictures ahead in %.0f s' % (saved, time.time() - started))

    def count(self, addresses):
        for address in addresses:
            self.failures[address] = self.failures.get(address, 0) + 1
