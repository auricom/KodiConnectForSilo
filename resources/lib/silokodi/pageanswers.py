# -*- coding: utf-8 -*-
"""What Silo knows of a title for its info page, kept so the page needn't wait.

A page asked Silo for its colours, trailer, watchlist, rating, track choices
and collections before it opened: over half of the time until it showed, and
seconds with a slow server. Those answers are kept (the last KEEP titles',
across restarts too), and asked for while a card rests in focus. A page opens
on the kept one, and Silo is asked again as it does: what has changed since is
put on the open page. A title with none kept waits PAGE_WAIT for Silo at most,
then opens without, and gets the answer the same way."""
import json
import os
import threading
import time
from collections import OrderedDict

import xbmc
import xbmcgui

from . import fileio, infotrail, kodi
from .relay import described

KEEP = 300  # titles
PAGE_WAIT = 0.5  # seconds a page waits for a title with no answer kept (Silo's usual: 0.1 to 0.2)
LOOK = 0.25  # seconds between looks at the focused card; the same one twice rests there
AWAY = 5  # seconds since the remote was used: the focused card was already looked at
FRESH = 600  # seconds a kept answer is good enough not to ask again for a card in focus
LINKS = 6 * 3600  # seconds the collections' posters are kept: their links are signed, and expire
SHOWS_IN = 5  # seconds for the page to be there, once its answer is
PAGE = 12003  # Kodi's info dialog
KINDS = ('movie', 'tvshow', 'episode')
FILE = 'pages.json'
VERSION = 1


class PageAnswers(object):
    """fetch(content_id, opening): a title's answer (commands.page_answer), or
    an error of failures. title_of(kind, kodi_id): its content id, or None.
    owner(): the server and profile the answers are for. rested(): called as
    the remote rests on a card."""

    def __init__(self, fetch, title_of, owner, monitor, failures=(), ready=lambda: True, rested=lambda: None):
        self.fetch, self.title_of, self.owner = fetch, title_of, owner
        self.monitor, self.failures, self.ready, self.rested = monitor, failures, ready, rested
        self.changed = threading.Condition()
        self.kept = OrderedDict()  # content id: {'answer', 'at'}, the last used last
        self.kept_for = None  # whose they are
        self.asking = []  # content ids Silo is being asked for
        self.edits = 0  # a title changed here: an answer asked for before that is out of date
        self.dirty = False

    # ----- what's kept -----

    def mine(self):
        """Under the lock: another profile's or server's answers go."""
        owner = self.owner()
        if owner != self.kept_for:
            self.dirty = self.dirty or bool(self.kept)
            self.kept.clear()
            self.kept_for = owner

    def get(self, content_id):
        """A title's kept answer, without what has expired of it, or None."""
        with self.changed:
            self.mine()
            entry = self.kept.get(content_id)
            if not entry:
                return None
            self.kept.move_to_end(content_id)
            answer = dict(entry['answer'])
            if not 0 <= time.time() - entry['at'] < LINKS:
                answer.pop('also_in', None)  # the page asks for it itself
            return answer

    def ask(self, content_id, opening=False):
        """Ask Silo, and keep and return the answer; None if it couldn't be
        had, or a title was changed here meanwhile."""
        with self.changed:
            self.mine()
            edits, owner = self.edits, self.kept_for
            self.asking.append(content_id)
        try:
            answer = self.fetch(content_id, opening)
        except self.failures as error:
            kodi.log_debug('Info page details not had: %s' % described(error))
            return None
        finally:
            with self.changed:
                self.asking.remove(content_id)
        with self.changed:
            self.mine()
            if edits != self.edits or owner != self.kept_for:
                return None
            # What Silo didn't give this time stays as it was, but for links that expire.
            before = dict((self.kept.pop(content_id, None) or {}).get('answer') or {})
            before.pop('also_in', None)
            answer = dict(before, **answer)
            self.kept[content_id] = {'answer': answer, 'at': time.time()}
            while len(self.kept) > KEEP:
                self.kept.popitem(last=False)
            self.dirty = True
            self.changed.notify_all()
        return dict(answer)

    def edit(self, content_id, **values):
        """A title's watchlist or rating was changed here."""
        with self.changed:
            self.edits += 1
            entry = self.kept.get(content_id)
            if entry:
                entry['answer'] = dict(entry['answer'], **values)
                self.dirty = True

    def forget(self, series_id):
        """A title's track choice was changed, a show's for all its episodes."""
        with self.changed:
            self.edits += 1
            for content_id in [i for i, entry in self.kept.items()
                               if series_id in (i, entry['answer'].get('series'))]:
                del self.kept[content_id]
                self.dirty = True

    # ----- a page opening -----

    def open(self, content_id, token):
        """The answer for a page about to open ({} for none yet). Silo is
        asked in any case; infotrail's token names the page to tell."""
        given = self.get(content_id)
        page = {'given': given, 'asked': False, 'answered': threading.Event()}
        kodi.background('page-answer', self.refresh, content_id, token, page)
        if given is None:
            until = time.time() + PAGE_WAIT
            with self.changed:
                # Its own asking, or one begun as the card was in focus.
                while content_id not in self.kept and not page['asked'] and time.time() < until:
                    self.changed.wait(max(0.001, until - time.time()))
            given = page['given'] = self.get(content_id)
        page['answered'].set()
        return given or {}

    def refresh(self, content_id, token, page):
        fresh = self.ask(content_id, opening=True)
        with self.changed:
            page['asked'] = True
            self.changed.notify_all()
        page['answered'].wait(PAGE_WAIT + 1)
        news = differences(page['given'] or {}, fresh) if fresh else {}
        if not news:
            return
        until = time.time() + SHOWS_IN
        while not infotrail.showing(token):
            if time.time() > until or self.monitor.waitForAbort(0.05):
                return
        tell(content_id, news)

    # ----- a card in focus -----

    def watch(self):
        """The service's thread: ask for the card the remote rests on."""
        last = None
        while not self.monitor.waitForAbort(LOOK):
            try:
                last = self.look(last)
            except Exception as error:  # never let it stop
                kodi.log_warning('Info page details ahead: %s' % error)
                last = None

    def look(self, last):
        """last: (the card focused at the last look, or None, whether it's been
        seen to). Kodi is only asked about its focus while the remote is in
        use: each look takes its GUI lock."""
        if last and last[1] and xbmc.getGlobalIdleTime() >= AWAY:
            return last
        busy = not self.ready() or xbmc.getCondVisibility('Player.HasVideo')
        card = None if busy else focused()
        if not card:
            return None, True
        if not last or last[0] != card:
            return card, False
        if not last[1]:
            self.rested()
            content_id = self.title_of(*card)
            if content_id and not self.fresh(content_id):
                self.ask(content_id)
        return card, True

    def fresh(self, content_id):
        """Whether there's no need to ask: just had, or being asked for (its
        page is opening)."""
        with self.changed:
            self.mine()
            entry = self.kept.get(content_id)
            return content_id in self.asking or bool(entry) and 0 <= time.time() - entry['at'] < FRESH

    # ----- across restarts -----

    def save(self):
        with self.changed:
            self.mine()
            # Not the collections: their posters' links would have expired.
            pages = [[content_id, entry['at'], {k: v for k, v in entry['answer'].items() if k != 'also_in'}]
                     for content_id, entry in self.kept.items()]
            owner, self.dirty = self.kept_for, False
        fileio.write_json(path(), {'version': VERSION, 'owner': owner, 'pages': pages})

    def load(self):
        try:
            with open(path()) as handle:
                saved = json.load(handle)
            if saved.get('version') != VERSION or saved.get('owner') != self.owner():
                return 0
            pages = OrderedDict((content_id, {'answer': dict(answer), 'at': float(at)}) for content_id, at, answer in saved['pages'])
        except (IOError, OSError, ValueError, TypeError, KeyError, AttributeError):
            return 0
        with self.changed:
            self.mine()
            pages.update(self.kept)  # asked for since the start
            self.kept = pages
        return len(pages)


def path():
    return os.path.join(kodi.profile_dir(), FILE)


def focused():
    """(kind, its id in Kodi's library) of the focused card, or None: a card
    of Home's own says so in its properties, any other is Kodi's."""
    for kind, number in (('ListItem.Property(home.type)', 'ListItem.Property(home.dbid)'), ('ListItem.DBType', 'ListItem.DBID')):
        kind, number = xbmc.getInfoLabel(kind), xbmc.getInfoLabel(number)
        if kind in KINDS and number.isdigit():
            return kind, int(number)
    return None


def differences(given, fresh):
    """What a page opened with given has to be told, of the parts that can
    change on it: {property: value}, or the track lines and buttons by name."""
    news = {}
    for name in ('watchlist', 'rating', 'trailer'):
        # A trailer only for a page without one: its button plays the page's own.
        if fresh.get(name) and fresh[name] != (given.get(name) or '') and not (name == 'trailer' and given.get(name)):
            news[name] = fresh[name]
    for kind, line in (fresh.get('tracks') or {}).items():
        if (line or '') != ((given.get('tracks') or {}).get(kind) or ''):
            news[kind] = line or ''
    if fresh.get('page_colours') and fresh['page_colours'] != given.get('page_colours'):
        news['colours'] = dict(fresh['page_colours'], **{'silo.tint': fresh.get('tint') or ''})
    return news


def tell(content_id, news):
    """Put it on the open page, as its own buttons do when used (plugin.py):
    one of those already pressed there stands. silo.late.*: a button the
    page opened without."""
    page = xbmcgui.Window(PAGE)
    for name, prop in (('watchlist', 'watchlist'), ('rating', 'myrating'), ('audio', 'audio'), ('subtitles', 'subtitles')):
        if name in news and page.getProperty('silo.%s.for' % prop) != content_id:
            page.setProperty('silo.%s.now' % prop, news[name])
            page.setProperty('silo.%s.for' % prop, content_id)
    for name, prop in (('watchlist', 'watchlist'), ('rating', 'myrating'), ('trailer', 'trailer')):
        if name in news:
            page.setProperty('silo.late.%s' % prop, news[name])
    for prop, value in (news.get('colours') or {}).items():
        page.setProperty(prop, value)
