# -*- coding: utf-8 -*-
"""The YouTube add-on's TV screen, loaded before it's opened from Skyline.

The add-on keeps a page it fetched for ten minutes and its side menu for an
hour, so its screen opens at once within that time and waits for YouTube
(seconds, on a TV box) after it. Listing a page fills the same copy. So
while somebody is on Skyline's Home, the page its screen opens on is listed
once a minute: the add-on answers from its copy while that's fresh, so
YouTube itself is asked every ten minutes at most, and never by a box
nobody is using. The pictures of the first rows' first tiles are saved in
Kodi's texture cache as the page changes.

Only where YouTube was opened lately (its place on the Recents page), and
never while something plays."""
import time
from urllib.parse import urlsplit

import xbmc
import xbmcaddon

from . import keymap, kodi, mapping, pictures, preload, recents

ADDON = 'plugin.video.youtube'
MENU = 'plugin://%s/' % ADDON
HOME = MENU + 'browse/?id=FEtopics'  # what its screen opens on, unless its menu starts with another page
QUESTIONS = ('whos_watching', 'open_tv_on_launch')  # its settings that make listing the menu open something
FIRST = 15  # seconds after a start: Home has its own rows to load
AGAIN = 60  # seconds between looks
KEPT = 600  # seconds the add-on keeps a page
REST = 60  # seconds since the remote was used: nobody is about to open it
LATELY = 14 * 86400  # opened within this
AFTER_FAILURE = 1800  # until the next look when no page came (the add-on says so on screen); doubles...
AT_MOST = 6 * 3600  # ...up to this
ROWS, TILES = 2, 5  # whose pictures are saved: what its screen shows first


def listing(address, count):
    """What the add-on lists there: [{'file', 'filetype', 'art'...}], [] when it couldn't."""
    found = kodi.jsonrpc('Files.GetDirectory', directory=address, media='video', properties=['art'],
                         limits={'start': 0, 'end': count}) or {}
    return found.get('files') or []


def asks_nothing():
    """Whether its main menu can be listed without a question or its screen opening."""
    try:
        addon = xbmcaddon.Addon(ADDON)
        return not any(addon.getSettingBool(setting) for setting in QUESTIONS)
    except (RuntimeError, TypeError):  # not installed or switched off; another version's settings
        return False


def first_page():
    """The address of the page its screen opens on: its menu's first. Listing
    the menu also has the add-on keep it for the screen."""
    if asks_nothing():
        for entry in listing(MENU, 50):
            if urlsplit(entry.get('file') or '').path.strip('/') == 'browse':
                return entry['file']
    return HOME


class YouTubeAhead(object):
    def __init__(self, monitor):
        self.monitor = monitor
        self.due = time.time() + FIRST
        self.wait = AFTER_FAILURE  # after the next failure
        self.failed = False
        self.opened = False  # its screen is open, or was since the last look
        self.saved = None, 0  # the first rows as they were when their pictures were saved, and when

    def watch(self):
        """The thread."""
        while not self.monitor.waitForAbort(1):
            try:
                self.tick()
            except Exception as error:  # a bad look must not end the thread
                self.due = time.time() + AFTER_FAILURE
                kodi.log_warning('Loading YouTube ahead: %s' % error)

    def tick(self):
        if xbmc.getCondVisibility(recents.PLACE['youtube'][1]):
            self.opened = True
            return
        if self.opened:  # just closed; it drops its pages after each video
            self.opened = False
            if not self.failed:
                self.due = 0
        if time.time() >= self.due and self.wanted():
            try:
                self.load()
            finally:
                preload.load()  # Kodi dropped the add-on's own for YouTube's

    @staticmethod
    def wanted():
        """Somebody is on Home with YouTube in its bar, nothing plays, and they use it."""
        if (xbmc.getGlobalIdleTime() >= REST or xbmc.getSkinDir() != keymap.SKIN
                or not xbmc.getCondVisibility('Window.IsActive(home) + Control.IsVisible(%d) + !Player.HasMedia'
                                              % recents.YOUTUBE_TAB)
                or not kodi.setting_bool('youtube_ahead')):
            return False
        place = recents.load()['places'].get('youtube') or {}
        return time.time() - (place.get('when') or 0) < LATELY

    def load(self):
        rows = listing(first_page(), ROWS)
        self.failed = not rows
        if self.failed:
            self.due = time.time() + self.wait
            kodi.log('YouTube gave no page to load ahead: next try in %d min' % (self.wait // 60))
            self.wait = min(self.wait * 2, AT_MOST)
            return
        self.due, self.wait = time.time() + AGAIN, AFTER_FAILURE
        # A row's address is only its number, but it has its first video's
        # picture; a new page whose rows start as the last did is told by time.
        looks = [(row.get('file'), row.get('label'), (row.get('art') or {}).get('thumb')) for row in rows]
        now = time.time()
        if (looks != self.saved[0] or now - self.saved[1] > KEPT) and self.save_pictures(rows):
            self.saved = looks, now

    def save_pictures(self, rows):
        """The first tiles' pictures into Kodi's cache; whether it got through
        them. Stops as something starts to play or YouTube opens."""
        free = pictures.room()
        if free is not None and free < pictures.ROOM:
            return True  # not now, nor at the next look
        for row in rows:
            for tile in listing(row['file'], TILES) if row.get('filetype') == 'directory' else [row]:
                if self.monitor.abortRequested() or xbmc.getCondVisibility(
                        'Player.HasMedia | ' + recents.PLACE['youtube'][1]):
                    return False
                picture = mapping.art_text((tile.get('art') or {}).get('thumb'))
                if picture.startswith('http'):
                    pictures.save(picture)
        return True
