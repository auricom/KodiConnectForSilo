# -*- coding: utf-8 -*-
"""Films' and shows' pictures saved before they're first shown.

A sync writes a title's details and its pictures' addresses to Kodi's
database; Kodi fetches a picture, sizes it and keeps it in its texture cache
only as it is first drawn. A page of new titles so opened with blank posters,
and its logo came last. This saves the poster, logo and background of every
film and show Kodi doesn't have yet, the newest titles' first, as Kodi's own
library scan does for the titles it adds.

An episode's picture came last of all, after the cast's. A library has tens of
thousands, most never looked at, so a show's are the few its pages open on:
round its first unwatched episode (its own page) and round where you are in it
(an episode's page from Continue Watching). Once a show is opened, that
season's others and the first of each other season's follow.

One picture at a time, never while something plays. The newest titles' and
those of the shows you're watching are saved at once; the rest of the library
waits until the remote has been left alone, and stops while the device is
short of room. An opened show's wait for neither the remote nor its theme tune."""
import os
import shutil
import sqlite3
import threading
import time
from itertools import groupby
from urllib.parse import quote

import xbmc
import xbmcvfs

from . import keymap, kodi, kodidb, mapping

KINDS = ('poster', 'clearlogo', 'fanart')  # in the order they're saved: what a page shows first
NEWEST = 40  # films, and shows, whose pictures don't wait for the remote to rest: about what their first rows hold
FEW = 5  # episodes' pictures saved for each place a show opens on: a page shows three and the edge of a fourth
BEFORE = 2  # of them before the episode it opens on, which a page puts third at most
PAGES = 3  # opened seasons remembered until their pictures are saved, the last opened first
MOST = 60  # of an opened season's pictures: a daily show's can have hundreds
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


def opens_on(episodes):
    """Where a show's pages open, as places in its episodes (kodidb.
    episode_pictures' rows, in order): the one you're on, then the first
    unwatched one, which its own page opens on."""
    regular = [k for k, row in enumerate(episodes) if row[1] > 0] or list(range(len(episodes)))
    seen = [k for k in regular if episodes[k][3] or episodes[k][4]]
    places = []
    if seen:
        # The one last watched, or, once it's finished, the one after it.
        last = max(seen, key=lambda k: (episodes[k][4], k))
        places.append(last + 1 if episodes[last][3] and last + 1 in regular else last)
    first = next((k for k in regular if not episodes[k][3]), regular[0])
    return places + [first] if first not in places else places


def around(episodes, place, count=FEW):
    """The addresses of the pictures a page shows as it opens on this episode:
    its season's only, count of them, in order."""
    season = [k for k, row in enumerate(episodes) if row[1] == episodes[place][1]]
    start = max(0, min(place - season[0] - BEFORE, len(season) - count))
    return [episodes[k][5] for k in season[start:start + count]]


def by_show(rows):
    """{show's id: its episodes in order} of kodidb.episode_pictures' rows."""
    return {show: list(episodes) for show, episodes in groupby(sorted(rows), key=lambda row: row[0])}


def first_episodes(rows):
    """[(address, one of the first shows')] of the episodes' pictures to save:
    the shows you watched last first, then the last added."""
    shows = by_show(rows)
    order = sorted(shows, key=lambda show: (max(row[4] for row in shows[show]), show), reverse=True)
    found = {}
    for number, show in enumerate(order):
        for place in opens_on(shows[show]):
            for address in around(shows[show], place):
                found.setdefault(address, number < NEWEST)
    return list(found.items())


def opened_episodes(rows, season):
    """The addresses of an opened show's pictures in the order to save them:
    the season on the page, the ones round your place in it first, then the
    first few of each other season."""
    found = []
    for number, episodes in sorted(((number, list(episodes)) for number, episodes in
                                    groupby(sorted(rows), key=lambda row: row[1])),
                                   key=lambda one: (one[0] != season, one[0])):
        if number == season:
            place = opens_on(episodes)[0]
            found += around(episodes, place) + around(episodes, place, MOST)
        else:
            found += around(episodes, 0)
    return list(dict.fromkeys(found))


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
        self.opened = []  # (show's id, season) of the pages opened, the last one last, until their pictures are saved
        self.opened_lock = threading.Lock()
        self.failures = {}  # address -> times it failed

    def show_opened(self, show_id, season):
        """A show's page lists this season: its other pictures are wanted next.
        An episode's page lists the show's first season for a moment before
        its own, and the two can arrive in either order: both are kept."""
        page = (show_id, season)
        with self.opened_lock:
            self.opened = ([other for other in self.opened if other != page] + [page])[-PAGES:]

    def take_opened(self):
        with self.opened_lock:
            return self.opened.pop()

    def put_back(self, page):
        """One not finished: after those opened since."""
        with self.opened_lock:
            if page not in self.opened:
                self.opened = ([page] + self.opened)[-PAGES:]

    def look_again(self):
        """Titles were added, or their pictures changed."""
        self.changed = True

    def watch(self):
        """The thread: a round when one is due, or the library changed."""
        while not self.monitor.waitForAbort(1):
            self.save_opened()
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
        """What wanted() and first_episodes() list and Kodi doesn't have: the
        newest titles', then the episodes' of the shows you're watching, then
        the rest of the library's."""
        titles = self.db.title_pictures(KINDS)
        if not titles:
            return []
        found = wanted(titles, self.port, xbmc.getSkinDir() == keymap.SKIN)
        try:
            found += first_episodes(self.episodes())
        except sqlite3.Error as error:  # Kodi is busy with its library: the titles' at least
            kodi.log_warning("Saving episodes' pictures ahead: %s" % error)
        lacking = set(self.lacking([address for address, _newest in found], mapping.art_prefix(self.port)))
        return sorted((one for one in found if one[0] in lacking), key=lambda one: not one[1])

    def episodes(self, show_id=None):
        """Every episode's row in Kodi's library (or one show's) whose picture is Silo's."""
        path = kodidb.find_video_db(kodi.database_dir())[0]
        ours = mapping.art_prefix(self.port)
        return [row for row in kodidb.episode_pictures(path, show_id) if row[5].startswith(ours)] if path else []

    def lacking(self, addresses, prefix):
        """Those of these addresses, which all start with prefix, that Kodi
        has no picture of and that haven't kept failing."""
        # Kodi names each as image://<quoted address>/.
        have = {mapping.art_text(texture['url']) for texture in kodi.textures_under(prefix)}
        return [address for address in addresses if address not in have and self.failures.get(address, 0) < TRIES]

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
            self.save_opened()
            while self.held(newest) and not self.changed:
                if self.monitor.waitForAbort(1):
                    return
                self.save_opened()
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

    def save_opened(self):
        """The rest of the pictures of the shows whose pages were opened, the last first."""
        while self.opened and self.wants_opened():
            show, season = self.take_opened()
            try:
                if not self.save_show(show, season):
                    return
            except Exception as error:  # the next page opened asks again
                kodi.log_warning("Saving an opened show's pictures: %s" % error)

    def wants_opened(self):
        """Not held by the remote, in use on that page, nor by the show's theme tune."""
        return (kodi.setting_bool('save_pictures') and self.ready()
                and not xbmc.getCondVisibility('Player.HasVideo'))

    def save_show(self, show, season):
        """Whether to go on with another: False once Kodi stops."""
        addresses = opened_episodes(self.episodes(show), season)
        free = room()
        if not addresses or free is not None and free < ROOM:
            return True
        saved, row, others = 0, [], list(self.opened)
        for address in self.lacking(addresses, os.path.commonprefix(addresses)):
            if self.opened != others or not self.wants_opened():
                self.put_back((show, season))  # after another page's, opened since, or after the video
                break
            if save(address):
                saved += 1
                self.count(row)
                row = []
            else:
                row.append(address)
                if len(row) >= IN_A_ROW:  # Silo is away
                    row = []
                    break
            if self.monitor.waitForAbort(GAP):
                return False
        self.count(row)
        if saved:
            kodi.log("Saved %d of an opened show's pictures" % saved)
        return True

    def count(self, addresses):
        for address in addresses:
            self.failures[address] = self.failures.get(address, 0) + 1
