# -*- coding: utf-8 -*-
"""Music, as Skyline shows it: the playing view (Kodi's full-screen window for
music), which Kodi itself never opens.

- It opens as a song starts, as a film does: when nothing was playing, or when
  the song was picked. One that follows another by itself leaves whatever page
  the viewer went to alone. A skin setting turns it off (STAYS).
- The page takes its colour from the cover (cover_tint).
- The song's lyrics, which its add-on or file gives with it: timed ones (LRC)
  move a list in the view line by line, others scroll with the song.
- Kodi's queue says which song is playing by its place in it (music.at)."""
import bisect
import colorsys
import io
import os
import re
import time
from urllib.parse import quote

import xbmc
import xbmcgui
import xbmcvfs

from . import keymap, kodi, mapping, musicpages, songnames

VIEW = 'visualisation'
VIEW_ID = 12006
LINES = 9500  # the view's list of lyrics (Skyline's build_music.py)
STAYS = 'Skin.HasSetting(SkylineMusicStays)'  # the skin's: a song starts without the playing view
SILENT = 'silence.wav'  # what a music add-on gives Kodi while it hands over to the real song
FOLLOWS = 10  # seconds after a song ended by itself in which another is the queue's next
PRESSED = 20  # seconds since the last key for a song to have been picked with it
SETTLE = 5  # seconds at most for Kodi's busy ring to go before the view opens
EARLY = 0.3  # seconds a line is moved to before it's sung: the list takes that long
LONG_REST = 6  # seconds with nothing sung that are shown as such
REST = u'\u00b7  \u00b7  \u00b7'
TIME = re.compile(r'\[(\d+):(\d+)(?:[.:](\d+))?\]')
TAG = re.compile(r'^\s*\[[a-zA-Z#]+:.*\]\s*$')  # [ar:...], [offset:...]
TINTS_KEPT = 200
SHAPE = re.compile(r'^(https?://[^/]+\.mzstatic\.com/.+/)\d+x\d+[a-z]*(\.\w+)$')  # a picture's address on Apple's server ends in its size
BESIDE = '1440x1080sr'  # and this one, cut round who's in it, is as high as the screen and puts them clear of the cover
# How wide Skyline's places for a song's name are, in ems (build_music.py): the playing view's two lines, and the pill on the pages.
VIEW_ROOM, PILL_ROOM = 17.7, 14.0


def lyric_lines(text):
    """[(seconds, words)] of timed lyrics (LRC) with pauses as REST, or
    [(None, words)] of plain ones; [] for none."""
    timed, plain = [], []
    for row in (text or '').replace('\r', '').split('\n'):
        stamps = TIME.findall(row)
        words = ' '.join(TIME.sub('', row).split())
        if stamps:
            for minutes, seconds, part in stamps:
                timed.append((int(minutes) * 60 + int(seconds) + float('0.' + part if part else 0), words))
        elif not TAG.match(row):
            plain.append((None, words))
    if not timed:
        while plain and not plain[-1][1]:
            plain.pop()
        while plain and not plain[0][1]:
            plain.pop(0)
        return plain
    timed.sort(key=lambda line: line[0])
    lines = [(0.0, REST)] if timed[0][0] >= LONG_REST and timed[0][1] else []
    for n, (at, words) in enumerate(timed):
        if words:
            lines.append((at, words))
        elif n + 1 < len(timed) and timed[n + 1][0] - at >= LONG_REST:
            lines.append((at, REST))
    return lines


def line_at(times, now):
    """Which line is sung at now, from the lines' times (the first before any is)."""
    return max(0, bisect.bisect_right(times, now) - 1)


def vivid(pixels):
    """The colour a picture is remembered by, of its (red, green, blue)
    pixels: the average of the hue with most colour in it, or of all of them
    in a picture with next to none."""
    hues = {}
    for red, green, blue in pixels:
        hue, strength, light = colorsys.rgb_to_hsv(red / 255.0, green / 255.0, blue / 255.0)
        weight = strength * light
        if weight > 0.12:
            entry = hues.setdefault(int(hue * 12), [0.0, 0.0, 0.0, 0.0])
            for n, value in enumerate((red, green, blue)):
                entry[n] += value * weight
            entry[3] += weight
    best = max(hues.values(), key=lambda entry: entry[3]) if hues else None
    if best and best[3] > 0.03 * len(pixels):
        return tuple(best[n] / best[3] / 255.0 for n in range(3))
    count = max(1, len(pixels))
    return tuple(sum(pixel[n] for pixel in pixels) / 255.0 / count for n in range(3))


def artist_picture(address, cover):
    """The artist's picture for the view, '' for none: some add-ons give a song's cover again. Apple has a wide
    picture, a shallow banner or a square for one; its server cuts any of them to the shape asked for."""
    address, cover = mapping.art_text(address), mapping.art_text(cover)
    return '' if address == cover else SHAPE.sub(r'\g<1>%s\2' % BESIDE, address)


def cover_tint(address):
    """A cover's colour as the page's (mapping.page_tint), '' for none: Kodi
    may lack the picture library, or not have the picture."""
    try:
        from PIL import Image
    except ImportError:
        return ''
    picture = xbmcvfs.File(address if address.startswith('image://') else 'image://%s/' % quote(address, safe=''))
    try:
        data = bytes(picture.readBytes())
    finally:
        picture.close()
    if not data:
        return ''
    image = Image.open(io.BytesIO(data))
    image.draft('RGB', (64, 64))  # a JPEG read at an eighth of its size
    small = image.convert('RGB').resize((24, 24))
    raw = small.tobytes()
    return mapping.page_tint(*vivid([tuple(raw[n:n + 3]) for n in range(0, len(raw), 3)]))


class Music(object):
    """player: the service's; is_theme: whether a file is a show page's theme tune."""

    def __init__(self, monitor, player, is_theme):
        self.monitor = monitor
        self.player = player
        self.is_theme = is_theme
        self.song = None  # what the properties are about: (file, title, place in the queue)
        self.lines, self.times = [], []
        self.filled = None  # the song whose lyrics are in the view's list, while it's open
        self.line = None  # the line it's on
        self.view = self.words = None  # Kodi's window and its list
        self.stopped_at, self.by_itself = 0, False  # when the last song did, and whether it ended
        self.opens = False  # the view was to open for a silent hand-over: for the song after it
        self.source = None  # and what that was started from
        self.heard = lambda source: None  # told what a song was started from (musicrows.py)
        self.tints = {}  # cover -> its colour
        self.layer = '0'
        self.pages = musicpages.Pages(self.tint)

    def watch(self):
        """The thread."""
        wait = 1
        while not self.monitor.waitForAbort(wait):
            try:
                wait = self.tick()
            except Exception as error:  # a bad look must not end the thread
                wait = 5
                kodi.log_warning('Music: %s' % error)

    # ----- opening the view -----

    def started(self, playing):
        """A song sounds (the service's player, from its onAVStarted)."""
        if xbmc.getSkinDir() != keymap.SKIN or not keymap.skin_has(keymap.MUSIC_FILE):
            return
        asked = kodi.get_property(musicpages.ASKED)
        kodi.set_property(musicpages.ASKED, '')
        chosen = bool(asked) or self.picked()
        if chosen:
            self.source = self.pages.open_list() or (asked if asked != '1' else '')
        opens = self.wanted(chosen)
        if os.path.basename(playing) == SILENT:
            self.opens = opens
            return
        source, self.source = self.source, None
        if source:
            self.heard(source)
        opens, self.opens = opens or self.opens, False
        if opens:
            kodi.background('music-view', self.open_view)

    def wanted(self, chosen):
        """Whether the song that just started brings up the playing view."""
        follows = self.by_itself and time.time() - self.stopped_at < FOLLOWS
        self.by_itself = False
        if xbmc.getCondVisibility('%s | Window.IsVisible(%s) | Window.IsActive(slideshow)' % (STAYS, VIEW)):
            return False
        return chosen or not (follows or self.song)

    @staticmethod
    def picked():
        """Whether it's the title in focus, chosen with the key just pressed."""
        if xbmc.getGlobalIdleTime() >= PRESSED:
            return False
        title = xbmc.getInfoLabel('MusicPlayer.Title')
        return bool(title) and title in (xbmc.getInfoLabel('ListItem.Title'), xbmc.getInfoLabel('ListItem.Label'))

    def open_view(self):
        """Once Kodi's busy ring is gone: a window opened under it is closed with it."""
        until = time.time() + SETTLE
        while xbmc.getCondVisibility('Window.IsActive(busydialog) | Window.IsActive(busydialognocancel)'):
            if time.time() > until or self.monitor.waitForAbort(0.1):
                return
        if xbmc.getCondVisibility('Player.HasAudio + !Window.IsVisible(%s)' % VIEW):
            xbmc.executebuiltin('ActivateWindow(%s)' % VIEW)

    def stopped(self, ended=False):
        self.stopped_at, self.by_itself = time.time(), ended

    # ----- what's playing -----

    def playing(self):
        """(file, title, place in the queue) of the song playing, None for none."""
        if not xbmc.getCondVisibility('Player.HasAudio'):
            return None
        name = xbmc.getInfoLabel('Player.FilenameAndPath')
        if self.is_theme(name):
            return None
        try:
            if not self.player.isPlayingAudio():  # stopped since: Kodi logs an error for the file's name then
                return None
            if os.path.basename(self.player.getPlayingFile()) == SILENT:
                return self.song
        except RuntimeError:  # it has just stopped
            return None
        return name, xbmc.getInfoLabel('MusicPlayer.Title'), xbmc.getInfoLabel('MusicPlayer.PlaylistPosition')

    def tick(self):
        """One look; how many seconds until the next."""
        song = self.playing()
        if song != self.song:
            self.song = song
            self.publish()
        if not song or not xbmc.getCondVisibility('Window.IsVisible(%s)' % VIEW):
            self.filled = None
            return self.pages.tick()
        return self.follow() if self.lines else 0.5

    def publish(self):
        """The song's place, lyrics and colour, for the skin."""
        song = self.song
        self.lines = lyric_lines(xbmc.getInfoLabel('MusicPlayer.Lyrics')) if song else []
        self.times = [at for at, _ in self.lines if at is not None]
        self.filled = None
        place = int(song[2]) - 1 if song and song[2].isdigit() else 0
        title = song[1] if song else ''
        for name, value in (('on', '1' if song else ''), ('at', str(max(0, place))),
                            ('title', songnames.two_lines(title, VIEW_ROOM)), ('name', songnames.one_line(title, PILL_ROOM)),
                            ('artist', artist_picture(xbmc.getInfoLabel('Player.Art(fanart)'), xbmc.getInfoLabel('MusicPlayer.Cover')) if song else ''),
                            ('album', songnames.album_shown(title, xbmc.getInfoLabel('MusicPlayer.Album')) if song else ''),
                            ('song', title),  # last: whose they are
                            ('lyrics', 'timed' if self.times else 'plain' if self.lines else '')):
            kodi.set_property('music.' + name, value)
        cover = xbmc.getInfoLabel('MusicPlayer.Cover') if song else ''
        if cover:
            kodi.background('music-colour', self.colour, song, cover)

    def tint(self, cover):
        """A cover's colour, worked out once."""
        if cover not in self.tints:
            try:
                tint = cover_tint(cover)
            except Exception as error:  # not a picture Pillow reads
                kodi.log_debug('A cover without a colour: %s' % error)
                tint = ''
            if len(self.tints) >= TINTS_KEPT:
                self.tints.clear()
            self.tints[cover] = tint
        return self.tints[cover]

    def colour(self, song, cover):
        """The page's colour, on the layer that isn't showing, which then shows."""
        tint = self.tint(cover)
        if song != self.song or tint == kodi.get_property('music.tint' + self.layer):
            return
        self.layer = '1' if self.layer == '0' else '0'
        kodi.set_property('music.tint' + self.layer, tint)
        kodi.set_property('music.layer', self.layer)

    # ----- the lyrics -----

    def follow(self):
        """The view's list on the line being sung (plain lyrics: as far down as the song is)."""
        try:
            now, whole = self.player.getTime(), self.player.getTotalTime()
        except RuntimeError:
            return 0.5
        if self.times:
            line = line_at(self.times, now + EARLY)
        else:
            line = int(len(self.lines) * min(0.999, now / whole)) if whole > 0 else 0
        if self.filled != self.song:
            # The window's object is kept with its list's: Kodi crashes in a list whose window's has gone.
            self.view = xbmcgui.Window(VIEW_ID)
            self.words = self.view.getControl(LINES)
            self.words.reset()
            self.words.addItems([xbmcgui.ListItem(text) for _, text in self.lines])
            self.filled, self.line = self.song, None
        if line != self.line:
            self.words.selectItem(line)
            self.line = line
        if not self.times or line + 1 >= len(self.times) or xbmc.getCondVisibility('Player.Paused'):
            return 0.5
        return min(0.5, max(0.04, self.times[line + 1] - EARLY - now))


def goto(place):
    """The queue's song at place (from 1), as its list numbers them."""
    kodi.jsonrpc('Player.GoTo', playerid=0, to=max(0, int(place) - 1))
