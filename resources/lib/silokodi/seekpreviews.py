# -*- coding: utf-8 -*-
"""Preview pictures while skipping through a title, for a Silo-style skin's seek bar.

A preview server beside the camera server (its address, port 8099) makes them from the title's own file while it
plays, and forgets them when it stops: no library is gone through beforehand. As a title starts this names its
file there; while the viewer seeks (Player.Seeking) it asks for the picture at the time sought, which the server
answers at once with the nearest it has, and again until that is the right one.

The Home window properties, while a seek is in progress:

    silokodi.seek.picture   the picture's file; '' when there is none
    silokodi.seek.at        where the time sought is along the title, 0 to STEPS: a skin places the picture by it

The pictures are saved in special://temp/siloseek/, each under its own name, since Kodi keeps a picture it has
drawn by its name, and in a file rather than given by its web address, since Kodi keeps those for good in its
picture cache. They go when the title stops.
"""
import os
import threading
import time
from urllib.parse import urlsplit

import requests
import xbmc
import xbmcvfs

from . import cameras, kodi

PORT = 8099
FOLDER = 'special://temp/siloseek/'
STEPS = 40
IDLE = 0.15  # seconds between looks for a seek
SEEKING = 0.05  # the same during one
ASK_AGAIN = 0.1  # seconds before asking for the right picture again while the nearest one shows
LEAVE = 0.4  # seconds the last picture is kept after a seek, for the skin to fade it out
# Seconds to reach the server, and to have its answer: Kodi can't close while one is waited for.
OPEN_WAIT = (2, 10)
PICTURE_WAIT = (2, 3)
TRY_AGAIN = 60  # seconds before the next seek may try a server that didn't answer again


def server_address():
    """The preview server's address, from the camera server's; '' without one."""
    host = urlsplit(cameras.server_address()).hostname
    return 'http://%s:%d' % ('[%s]' % host if ':' in host else host, PORT) if host else ''


def seconds_of(label):
    """Seconds in a time as Kodi writes it (1:02:03, 02:03, 3); None when it isn't one."""
    total = 0
    try:
        for part in label.strip().split(':'):
            total = total * 60 + int(part)
    except ValueError:
        return None
    return total


def clear_folder(folder):
    """Remove the pictures in folder."""
    try:
        names = os.listdir(folder)
    except OSError:  # no folder yet
        return
    for name in names:
        if name.endswith('.jpg'):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


class Title(object):
    """One playing title, followed on a thread of its own until end()."""

    def __init__(self, server, path, at, position, folder):
        self.server, self.path, self.start_at, self.position, self.folder = server, path, at, position, folder
        self.session = requests.Session()
        self.over = threading.Event()
        self.film = None  # the server's id for the title
        self.refused = False  # the server can't take pictures from this file
        self.tried = None  # when it was last asked to open it
        self.saved = set()

    def end(self):
        self.over.set()

    def open(self, at):
        """Name the title to the server, unless it refused it, or didn't answer a moment ago."""
        if self.refused or (self.tried is not None and time.time() - self.tried < TRY_AGAIN):
            return
        self.tried = time.time()
        try:
            reply = self.session.post(self.server + '/films', json={'path': self.path, 'at': at}, timeout=OPEN_WAIT)
            if reply.status_code == 200:
                self.film = reply.json()['id']
            else:
                self.refused = True
                kodi.log('No seek previews for this title: %s' % reply.json().get('error'))
        except (requests.RequestException, ValueError, KeyError) as error:
            kodi.log_debug('Seek previews: the server did not answer: %s' % error)

    def picture(self, at):
        """(the picture's file, whether it's the right one) for a time; (None, False) when there's none yet."""
        try:
            reply = self.session.get('%s/films/%s/%d.jpg' % (self.server, self.film, at), timeout=PICTURE_WAIT)
        except requests.RequestException as error:
            kodi.log_debug('Seek previews: no picture: %s' % error)
            return None, True
        if reply.status_code == 404:  # the server was started again since, or gave the title up
            self.film = None
        if reply.status_code != 200:
            return None, False
        name = os.path.join(self.folder, '%s-%s.jpg' % (self.film, reply.headers.get('X-At', '%d' % at)))
        if name not in self.saved:
            os.makedirs(self.folder, exist_ok=True)
            with open(name, 'wb') as handle:
                handle.write(reply.content)
            self.saved.add(name)
        return name, reply.headers.get('X-Exact') == '1'

    def follow(self):
        try:
            self.open(self.start_at)
            self._follow()
        finally:
            for key in ('seek.picture', 'seek.at'):
                kodi.clear_property(key)
            for name in self.saved:
                try:
                    os.remove(name)
                except OSError:
                    pass
            if self.film:
                try:
                    self.session.delete('%s/films/%s' % (self.server, self.film), timeout=PICTURE_WAIT)
                except requests.RequestException:
                    pass  # it forgets the title by itself in time
            self.session.close()

    def _follow(self):
        sought = None  # the time the picture showing was asked for
        right, asked, left = True, 0, 0
        while not self.over.wait(SEEKING if sought is not None else IDLE):
            if not xbmc.getCondVisibility('Player.Seeking'):
                if sought is not None:
                    left = left or time.time()
                    if time.time() - left >= LEAVE:
                        kodi.clear_property('seek.picture')
                        sought, left = None, 0
                continue
            left = 0
            wanted = seconds_of(xbmc.getInfoLabel('Player.SeekTime'))
            if wanted is None:
                continue
            if wanted != sought:
                played = seconds_of(xbmc.getInfoLabel('Player.Time'))
                if played is not None and abs(wanted - played) <= 1:
                    # Once Kodi carries the seek out, it gives the time played until the seek lands: stay on
                    # the picture sought.
                    if sought is None:
                        continue
                    wanted = sought
            if wanted == sought and (right or time.time() - asked < ASK_AGAIN):
                continue
            if not self.film:
                self.open(self.position(wanted))
                if not self.film:
                    continue
            length = seconds_of(xbmc.getInfoLabel('Player.Duration'))
            if length:
                kodi.set_property('seek.at', str(min(STEPS, max(0, int(round(wanted * STEPS / float(length)))))))
            sought, asked = wanted, time.time()
            name, right = self.picture(self.position(wanted))
            kodi.set_property('seek.picture', name or '')


class SeekPreviews(object):
    def __init__(self):
        self.title = None
        self.folder = xbmcvfs.translatePath(FOLDER)
        clear_folder(self.folder)  # what a last run left

    def started(self, session, seconds):
        """A Silo title plays, from seconds into it."""
        self.stop()
        server = server_address()
        path = getattr(session, 'file_path', '')
        if not server or not path:
            return
        self.title = Title(server, path, session.source_position(seconds), session.source_position, self.folder)
        kodi.background('seek-previews', self.title.follow)

    def stop(self):
        title, self.title = self.title, None
        if title:
            title.end()
