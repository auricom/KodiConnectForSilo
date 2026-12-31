# -*- coding: utf-8 -*-
"""The pages of Kodi's music window, as Skyline shows them: an album's or a
playlist's songs beside its cover, name and facts.

Kodi names every page of an add-on alike (the add-on's name), and knows
nothing of the cover chosen: Pages notes the title in focus while the window
shows, so the page that opens from it has its name and picture (page.*, which
count only while page.path is the folder open). Skyline's own cards set the
same properties as they open a page.

play() is the page's Play and Shuffle: its songs as they're listed, with no
second fetch of the page."""
import re

import xbmc
import xbmcgui

from . import kodi, mapping, songnames

# Set by what starts songs here (a card: its address, or Play): the playing view opens for the next one (music.py).
ASKED = 'music.open'
WINDOW = 'music'  # Kodi's name for it (MyMusicNav.xml)
SONGS = 50  # Skyline's list of songs (build_music.py)
NAMES_KEPT = 300
KIND = re.compile(r'\b(album|playlist)\b', re.I)  # what a page's address says it is
LIST = re.compile(r'[?&]action=(album|playlist)(&|$)')  # and one with an album's or playlist's own songs
FIELDS = ('title', 'name', 'named', 'sub', 'art', 'tint')
ROOM = 13.7  # ems its name has on each of two lines (Skyline's build_music.py)


def seconds(length):
    """'1:34:07' or '34:07' in seconds; 0 for anything else."""
    parts = (length or '').split(':')
    if not all(part.isdigit() for part in parts):
        return 0
    whole = 0
    for part in parts:
        whole = whole * 60 + int(part)
    return whole


def facts(address, songs, length, artist=''):
    """'Playlist · 25 songs · 1 h 34 min', from the page's address, how many
    songs it has and how long they are together ('1:34:07'); '' for none."""
    if not songs:
        return ''
    kind = KIND.search(address)
    return u' \u00b7 '.join(part for part in (artist or (kind.group(1).capitalize() if kind else ''),
                                             '%d song%s' % (songs, '' if songs == 1 else 's'),
                                             mapping.length_label(seconds(length))) if part)


def album_name(title, album):
    """(name, artist) of an album an add-on lists on one line ('Artist -
    Album'), knowing its songs' album; (title, '') for any other."""
    end = ' - ' + album
    if album and title.endswith(end) and len(title) > len(end):
        return album, title[:-len(end)]
    return title, ''


class Pages(object):
    """tint: a picture's colour for the page (music.Music.tint)."""

    def __init__(self, tint):
        self.tint = tint
        self.names = {}  # a page's address -> (title, picture, artist)
        self.shown = None  # (address, how many songs) the properties are about

    def tick(self):
        """One look; how many seconds until the next."""
        if not xbmc.getCondVisibility('Window.IsActive(%s)' % WINDOW):
            self.shown = None
            return 1
        if xbmc.getCondVisibility('ListItem.IsFolder'):
            self.note(xbmc.getInfoLabel('ListItem.FolderPath'), xbmc.getInfoLabel('ListItem.Label'),
                      xbmc.getInfoLabel('ListItem.Icon'))
        address = xbmc.getInfoLabel('Container.FolderPath')
        if address and not xbmc.getCondVisibility('Container.IsUpdating'):
            shown = (address, xbmc.getInfoLabel('Container.NumNonFolderItems'))
            if shown != self.shown:
                self.shown = shown
                self.publish(*shown)
        return 0.25

    def note(self, address, title, picture):
        """The title in focus: the name of the page it would open."""
        if not address or not title or title == '..':
            return
        if address not in self.names and len(self.names) >= NAMES_KEPT:
            self.names.clear()
        self.names[address] = (title, '' if picture.startswith('Default') else picture, self.names.get(address, ('', '', ''))[2])

    def known(self, address):
        """(title, picture, artist) of a page, as far as they're known; one of Skyline's cards gave its own."""
        if address in self.names or kodi.get_property('music.page.path') != address:
            return self.names.get(address, ('', '', ''))
        return tuple(kodi.get_property('music.page.' + name) for name in ('title', 'art', 'artist'))

    def open_list(self):
        """The album or playlist open, as an add-on lists it (musicrows.py's entries); None on any other page."""
        address = xbmc.getInfoLabel('Container.FolderPath')
        found = LIST.search(address)
        if not found or not xbmc.getCondVisibility('Window.IsActive(%s)' % WINDOW):
            return None
        title, picture, artist = self.known(address)
        if not title:
            return None
        return {'file': address, 'filetype': 'directory', 'art': {'thumb': picture or listed('Icon', 0)},
                'label': '%s - %s' % (artist, title) if artist and found.group(1) == 'album' else title}

    def publish(self, address, songs):
        """The page's name, facts and picture, then its colour."""
        page = 'music.page.'
        known = kodi.get_property(page + 'path') == address
        title, picture, artist = self.known(address)
        has_songs = xbmc.getCondVisibility('Container.Content(songs)') and songs.isdigit()
        if has_songs:
            title, found = album_name(title, xbmc.getInfoLabel('Container(%d).ListItemAbsolute(0).Album' % SONGS))
            artist = found or artist
        if title:
            self.names[address] = (title, picture, artist)
        values = {'title': title, 'name': songnames.two_lines(title, ROOM), 'named': title, 'art': picture, 'tint': kodi.get_property(page + 'tint') if known else '',
                  'sub': facts(address, int(songs), xbmc.getInfoLabel('Container.TotalTime'), artist) if has_songs else ''}
        for name in FIELDS:
            kodi.set_property(page + name, values[name])
        kodi.set_property(page + 'path', address)
        if has_songs and not values['tint']:
            cover = picture or xbmc.getInfoLabel('Container(%d).ListItemAbsolute(0).Icon' % SONGS)
            if cover and not cover.startswith('Default'):
                kodi.background('music-page-colour', self.colour, address, cover)

    def colour(self, address, cover):
        tint = self.tint(cover)
        if kodi.get_property('music.page.path') == address:
            kodi.set_property('music.page.tint', tint)


def listed(field, place):
    return xbmc.getInfoLabel('Container(%d).ListItemAbsolute(%d).%s' % (SONGS, place, field))


def songs():
    """[(address, item)] of the songs on the page open, as they're listed."""
    found = []
    count = xbmc.getInfoLabel('Container(%d).NumItems' % SONGS)
    for place in range(int(count) if count.isdigit() else 0):
        if xbmc.getCondVisibility('Container(%d).ListItemAbsolute(%d).IsFolder' % (SONGS, place)):
            continue
        address = listed('FilenameAndPath', place)
        if not address:
            continue
        title = listed('Title', place) or listed('Label', place)
        item = xbmcgui.ListItem(title, path=address)
        item.setProperty('IsPlayable', 'true')
        picture = listed('Icon', place)
        if picture:
            item.setArt({'thumb': picture, 'icon': picture})
        tag = item.getMusicInfoTag()
        tag.setMediaType('song')
        tag.setTitle(title)
        tag.setArtist(listed('Artist', place))
        tag.setAlbum(listed('Album', place))
        tag.setDuration(seconds(listed('Duration', place)))
        found.append((address, item))
    return found


def play(shuffle=False):
    """The page's songs from the first, or shuffled as Kodi does it (its
    Shuffle button puts them back in order)."""
    found = songs()
    if not found:
        return
    queue = xbmc.PlayList(xbmc.PLAYLIST_MUSIC)
    queue.clear()
    queue.unshuffle()
    for address, item in found:
        queue.add(address, item)
    if shuffle:
        queue.shuffle()
    kodi.set_property(ASKED, '1')
    xbmc.Player().play(queue)
