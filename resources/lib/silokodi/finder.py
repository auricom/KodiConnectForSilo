# -*- coding: utf-8 -*-
"""Search for a Silo-style skin: the library's films, shows and box sets by
title, answered as each letter is typed, small mistakes forgiven and the best
match first. Kodi's own filter finds only titles holding the words exactly as
typed, listed A-Z.

The skin's search page says when it opens, what was picked and when to forget:

    NotifyAll(silokodi,search.open)
    NotifyAll(silokodi,search.picked.<type>.<Kodi's id>)
    NotifyAll(silokodi,search.forget)

and the service, already running (starting the plugin for each letter would
take longer than the search), follows what's typed for as long as the page is
open and publishes on Home:

    silokodi.search.words      the words the rows are for, exactly as typed
    silokodi.search.movies     each row's list of cards (rows.py), or '' for none
    silokodi.search.shows
    silokodi.search.sets
    silokodi.search.requests   titles to request: asked of Silo once typing pauses
    silokodi.search.settled    1 once Silo has been asked: with no row by then, nothing matches
    silokodi.search.recent     the last searches, for under the keys
    silokodi.search.layouts    1 when Kodi's settings give the keyboard more than one layout
"""
import json
import os
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import closing

import xbmc

from . import fileio, kodi, kodidb, mapping, rows

SENDER = 'silokodi'
PREFIX = 'Other.search.'

# ----- the matching -----

# Words that tell titles apart no better than their absence (unless nothing else was typed).
SMALL = frozenset(('the', 'a', 'an', 'of', 'and', 'in', 'to'))
NUMERALS = {'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9', 'x': '10'}
# Letters Unicode doesn't take apart into a plain one and its mark.
PLAIN = str.maketrans({'ø': 'o', 'æ': 'ae', 'œ': 'oe', 'đ': 'd', 'ð': 'd', 'ł': 'l', 'þ': 'th', 'ı': 'i',
                       "'": None, '’': None, '‘': None, '`': None})
WORD = re.compile(r'[^\W_]+')
SPELLED = re.compile(r"[^\W_]+(?:['’‘`][^\W_]+)*")
# What a match costs: the lower a title's sum, the nearer the front. A whole word costs nothing.
STARTS, HOLDS, JOINED, SLIP = .3, .6, .25, .2  # SLIP: on top of 1 for each letter wrong
NOT_FIRST, NOT_ALL = .05, .1  # the words don't begin the title; the title has more words


def folded(text):
    """Lower case, without accents or apostrophes."""
    text = unicodedata.normalize('NFKD', (text or '').casefold()).translate(PLAIN)
    return ''.join(c for c in text if not unicodedata.combining(c))


def words_of(text):
    return WORD.findall(folded(text))


def slips(typed, word, most):
    """How many letters wrong (missing, extra, another one, two swapped) typed
    is as the start of word; more than most: most + 1."""
    before, last = None, list(range(len(word) + 1))
    for i, letter in enumerate(typed, 1):
        now = [i]
        for j, other in enumerate(word, 1):
            cost = min(last[j] + 1, now[j - 1] + 1, last[j - 1] + (letter != other))
            if before is not None and j > 1 and letter == word[j - 2] and typed[i - 2] == other:
                cost = min(cost, before[j - 2] + 1)
            now.append(cost)
        if min(now) > most:
            return most + 1
        before, last = last, now
    return min(last)


def allowed(word, others):
    """How many wrong letters a word may have: few enough that it still says
    which word was meant. Three letters only beside other words."""
    return 2 if len(word) >= 8 else 1 if len(word) >= 4 or (len(word) == 3 and others) else 0


class Titles(object):
    """The library's titles, ready to be searched: [(kind, Kodi's id, title,
    year)]. 72 ms for two thousand on a TV box, so built as the page opens."""

    def __init__(self, titles):
        self.titles, self.by_word = [], {}
        for number, (kind, kodi_id, title, year) in enumerate(titles):
            words = words_of(title)
            main = [word for word in words if word not in SMALL] or words
            self.titles.append((kind, kodi_id, title, year or '', main, ''.join(words)))
            for word in set(words) | set(NUMERALS[word] for word in words if word in NUMERALS):
                self.by_word.setdefault(word, []).append(number)

    def search(self, text):
        """The titles that match, best first: [(kind, id, title, {typed word: the title's})].
        Mistakes are looked for only when nothing has the words as typed."""
        typed = words_of(text)
        if not typed:
            return []
        wanted = list(dict.fromkeys(word for word in typed if word not in SMALL)) or typed[:1]
        whole = ''.join(typed)
        for look in (self.as_typed, self.misspelled, self.first_letter_wrong):
            found = self.matching(wanted, whole, look)
            if found:
                break
        ordered = sorted((round(cost, 3), self.titles[number][3], self.titles[number][2], number, matched)
                         for number, (cost, matched) in found.items())
        return [self.titles[number][:3] + (matched,) for _, _, _, number, matched in ordered]

    def matching(self, wanted, whole, look):
        """{title's number: (cost, {typed word: the title's})} of the titles
        with every word wanted, or with all that was typed run together
        (spiderman, walle)."""
        found = None
        for word in wanted:
            hits = {}
            for other, cost in look(word, len(wanted) > 1):
                for number in self.by_word[other]:
                    if cost < hits.get(number, (9,))[0]:
                        hits[number] = (cost, other)
            found = {number: (found[number][0] + cost if found else cost,
                              dict(found[number][1] if found else {}, **{word: other}))
                     for number, (cost, other) in hits.items() if found is None or number in found}
            if not found:
                break
        out = {}
        for number, (cost, matched) in (found or {}).items():
            main = self.titles[number][4]
            first = main and matched.get(wanted[0]) == main[0]
            out[number] = (cost + (0 if first else NOT_FIRST) + (0 if len(main) <= len(wanted) else NOT_ALL), matched)
        for number, cost in self.run_together(whole, look):
            out.setdefault(number, (cost, {}))
        return out

    def as_typed(self, word, others):
        for other in self.by_word:
            if other == word:
                yield other, 0
            elif other.startswith(word):
                yield other, STARTS
            elif len(word) > 2 and word in other:
                yield other, HOLDS

    def misspelled(self, word, others, same_start=True):
        for found in self.as_typed(word, others):
            yield found
        most = allowed(word, others) if same_start else min(1, allowed(word, others))
        if not most:
            return
        for other in self.by_word:
            if len(other) < len(word) - most or word in other:
                continue
            # Few get the first letter wrong; without the rest, a third of the work.
            if same_start and other[0] != word[0] and other[:2] != word[1::-1]:
                continue
            wrong = slips(word, other[:len(word) + most], most)
            if wrong <= most:
                yield other, wrong + SLIP + (0 if len(other) <= len(word) + most else NOT_ALL)

    def first_letter_wrong(self, word, others):
        return self.misspelled(word, others, same_start=False)

    def run_together(self, whole, look):
        """(title's number, cost) of the titles that read as whole with their spaces left out."""
        if len(whole) < 4:
            return
        most = allowed(whole, False) if look != self.as_typed and len(whole) > 4 else 0
        for number, title in enumerate(self.titles):
            joined = title[5]
            if joined == whole:
                yield number, 0
            elif joined.startswith(whole):
                yield number, NOT_ALL
            elif whole in joined:
                yield number, JOINED
            elif most and joined[:1] == whole[0]:
                wrong = slips(whole, joined[:len(whole) + most], most)
                if wrong <= most:
                    yield number, wrong + SLIP + (0 if len(joined) <= len(whole) + most else NOT_ALL)


def as_meant(text, title, matched):
    """What to keep as a recent search once a title was picked from what was
    typed: its words spelled as the title has them ('harr pot' and 'hary
    poter', Harry Potter), or the title itself when they were all of it."""
    spelled = {}
    for word in SPELLED.findall(title):
        spelled.setdefault(folded(word), word)
    main = [word for word in words_of(title) if word not in SMALL]
    if not matched:
        return title if ''.join(words_of(text)) == ''.join(words_of(title)) else text.strip()
    if set(main) <= set(matched.values()):
        return title
    kept = ' '.join(spelled.get(matched.get(folded(word)), word) for word in SPELLED.findall(text))
    return kept[:1].upper() + kept[1:]


# ----- the library -----

TITLES_SQL = '''
    SELECT 'movie', idMovie, c00, substr(premiered, 1, 4) FROM movie WHERE c00 != ''
    UNION ALL SELECT 'tvshow', idShow, c00, substr(c05, 1, 4) FROM tvshow WHERE c00 != ''
    UNION ALL SELECT 'set', sets.idSet, strSet, MIN(substr(premiered, 1, 4)) FROM sets
        JOIN movie ON movie.idSet = sets.idSet WHERE strSet != '' GROUP BY sets.idSet HAVING COUNT(*) > 1'''
ART_SQL = "(SELECT url FROM art WHERE art.media_id = %s AND art.media_type = '%s' AND art.type = '%s')"
CARDS_SQL = {
    'movie': 'SELECT idMovie, c00, substr(premiered, 1, 4), COALESCE(files.playCount, 0) > 0, 0, '
             'COALESCE(100 * bookmark.timeInSeconds / NULLIF(bookmark.totalTimeInSeconds, 0), 0), '
             + ART_SQL % ('idMovie', 'movie', 'poster') + ', ' + ART_SQL % ('idMovie', 'movie', 'fanart') +
             ' FROM movie LEFT JOIN files ON files.idFile = movie.idFile '
             'LEFT JOIN bookmark ON bookmark.idFile = movie.idFile AND bookmark.type = 1 WHERE idMovie IN (%s)',
    # Watched, as on Home: every episode; else how many are left of one begun.
    'tvshow': 'SELECT tvshow.idShow, tvshow.c00, substr(tvshow.c05, 1, 4), '
              'COUNT(episode.idEpisode) > 0 AND SUM(COALESCE(files.playCount, 0) > 0) = COUNT(episode.idEpisode), '
              'CASE WHEN SUM(files.playCount > 0) THEN SUM(COALESCE(files.playCount, 0) = 0) ELSE 0 END, 0, '
              + ART_SQL % ('tvshow.idShow', 'tvshow', 'poster') + ', ' + ART_SQL % ('tvshow.idShow', 'tvshow', 'fanart') +
              ' FROM tvshow LEFT JOIN episode ON episode.idShow = tvshow.idShow '
              'LEFT JOIN files ON files.idFile = episode.idFile WHERE tvshow.idShow IN (%s) GROUP BY tvshow.idShow',
    'set': 'SELECT sets.idSet, strSet, COUNT(*), 0, 0, 0, '
           + ART_SQL % ('sets.idSet', 'set', 'poster') + ', ' + ART_SQL % ('sets.idSet', 'set', 'fanart') +
           ' FROM sets JOIN movie ON movie.idSet = sets.idSet WHERE sets.idSet IN (%s) GROUP BY sets.idSet',
}


def opened(path):
    return closing(sqlite3.connect('file:%s?mode=ro' % path, uri=True, timeout=1))


def library_titles(connection):
    return connection.execute(TITLES_SQL).fetchall()


def cards(connection, kind, ids):
    """These titles' cards (rows.py's fields), in the ids' order."""
    found = {}
    for kodi_id, title, year, watched, left, percent, poster, fanart in connection.execute(
            CARDS_SQL[kind] % ', '.join('?' * len(ids)), ids):
        found[kodi_id] = {
            'type': kind, 'dbid': str(kodi_id), 'label': title, 'card.title': title,
            'card.sub': mapping.count_of(year, 'movie') if kind == 'set' else year or '',
            'art.poster': poster or '', 'art.fanart': fanart or '',
            'playcount': '1' if watched else '', 'percent': str(int(percent)) if percent and not watched else '',
            'episodes_left': str(left) if left else ''}
    return [found[kodi_id] for kodi_id in ids if kodi_id in found]


# ----- recent searches -----

RECENT = 5
RECENT_FILE = 'searches.json'


class Recent(object):
    """The last searches, newest first, kept with the add-on's data."""

    def __init__(self, path):
        self.path = path

    def all(self):
        try:
            with open(self.path, encoding='utf-8') as handle:
                kept = json.load(handle)
        except (OSError, ValueError):
            return []
        return [text for text in kept if isinstance(text, str) and text.strip()][:RECENT] if isinstance(kept, list) else []

    def add(self, text):
        text = ' '.join((text or '').split())
        if text:
            fileio.write_json(self.path, ([text] + [old for old in self.all() if folded(old) != folded(text)])[:RECENT])

    def forget(self):
        fileio.write_json(self.path, [])


# ----- following the page -----

WINDOW = 'Window.IsVisible(1190)'  # Skyline's search page
KEYS = 'Window.IsActive(virtualkeyboard)'
TYPED = 'Control.GetLabel(312).index(1)'  # Kodi's keyboard: its text field
RECENT_LIST = 1210  # the searches listed under the keys
KEPT = 'Skin.String(silo.search)'  # the page's words with the keys away
LOOK_EVERY = .06  # seconds
OPENING = 1  # seconds the page has to open
TRY_AGAIN = 1  # after the library couldn't be read
KEYS_CLOSING = 1  # seconds the words may be gone while the keys go and the page takes them
PAUSE = .7  # seconds without a letter before Silo is asked for titles to request
SHORTEST_REQUEST = 3  # letters
MOST = 40  # cards in a row
ROWS = (('movie', 'movies'), ('tvshow', 'shows'), ('set', 'sets'))


class Finder(object):
    """The search page's answers. requests(words): Silo's titles to request (mapping.request_card)."""

    def __init__(self, requests, folder=None):
        self.requests = requests
        self.folder = folder or os.path.join(kodi.profile_dir(), 'info')
        self.recent = Recent(os.path.join(kodi.profile_dir(), RECENT_FILE))
        self.lock = threading.Lock()
        self.following = self.again = self.stopped = False
        self.connection = self.titles = None
        self.library = ''  # silokodi.library_updated, as it was read
        self.words = None  # those the rows are for
        self.typing = None  # the same as typed, a space after them included
        self.changed = 0  # when they last changed
        self.found = {}  # (kind, id) -> (title, the words matched), of the rows
        self.asked = None  # the words Silo was last asked for titles to request for

    # What the skin says.

    def handle(self, sender, method):
        """Do what the search page asks if this notification is its; True when it was."""
        if sender != SENDER or not method.startswith(PREFIX):
            return False
        what, _, rest = method[len(PREFIX):].partition('.')
        if what == 'open':
            self.open()
        elif what == 'picked':
            kind, _, kodi_id = rest.partition('.')
            self.picked(kind, kodi_id)
        elif what == 'forget':
            self.recent.forget()
            self.publish_recent()
        return True

    def open(self):
        with self.lock:
            self.again = self.following
            if self.following:  # or it is just stopping, the page having closed: it looks again
                return
            self.following = True
        kodi.background('search', self.run)

    def stop(self):
        self.stopped = True

    def picked(self, kind, kodi_id):
        title, matched = self.found.get((kind, int(kodi_id)) if kodi_id.isdigit() else None) or ('', None)
        if self.words and (title or kind == 'request'):
            self.recent.add(as_meant(self.words, title, matched) if title else self.words)
            self.publish_recent()

    # What it answers.

    def run(self):
        said = False
        while True:
            try:
                self.follow()
            except (OSError, sqlite3.Error, TypeError) as error:  # no library, or Kodi is writing to it
                if not said:
                    kodi.log_warning('Search waits for the library: %s' % error)
                said = True
                time.sleep(TRY_AGAIN)
                if not self.stopped and xbmc.getCondVisibility(WINDOW):
                    continue
            self.connection = self.titles = None
            with self.lock:
                self.following, self.again = self.again and not self.stopped, False
                if not self.following:
                    return

    def follow(self):
        """Answer what's typed until the page closes."""
        opening = time.time()
        while not xbmc.getCondVisibility(WINDOW):
            if self.stopped or time.time() - opening > OPENING:
                return
            time.sleep(LOOK_EVERY)
        with opened(kodidb.find_video_db(kodi.database_dir())[0]) as self.connection:
            self.words = self.typing = self.asked = None
            self.publish_recent()
            self.publish_layouts()
            self.read_library()
            there = 0
            while not self.stopped and xbmc.getCondVisibility(WINDOW):
                now, words = time.time(), self.typed()
                if words is None and now - there <= KEYS_CLOSING:
                    words = self.typing
                else:
                    there = now
                self.look(words or '', now)
                time.sleep(LOOK_EVERY)

    def look(self, typing, now):
        """Answer new words, or the same ones again once the library changed;
        ask Silo for titles to request once they have settled."""
        words = typing.strip()
        if kodi.get_property('library_updated') != self.library:
            self.read_library()
            self.words = self.asked = None
        if words != self.words:
            self.answer(words)
            self.changed = now
        elif now - self.changed > PAUSE and words != self.asked:
            self.asked = words
            kodi.background('search-requests', self.ask_silo, words)
        if typing != self.typing:
            kodi.set_property('search.words', typing if words else '')  # last: the rows are there
            self.typing = typing

    def typed(self):
        """The words to look for: the recent search highlighted under the
        keys, what's typed on them, or the page's own with the keys away
        (None: it has none, or not yet, as the keys go)."""
        if not xbmc.getCondVisibility(KEYS):
            return xbmc.getInfoLabel(KEPT) or None
        if xbmc.getCondVisibility('Control.HasFocus(%d)' % RECENT_LIST):
            chosen = 'Container(%d).ListItem.%%s' % RECENT_LIST
            if not xbmc.getInfoLabel(chosen % 'Property(silo.forget)'):
                return xbmc.getInfoLabel(chosen % 'Label')
        return xbmc.getInfoLabel(TYPED)

    def read_library(self):
        self.library = kodi.get_property('library_updated')
        self.titles = Titles(library_titles(self.connection))

    def answer(self, words):
        """The rows for these words, best match first."""
        matches = self.titles.search(words)
        self.found = {(kind, kodi_id): (title, matched) for kind, kodi_id, title, matched in matches}
        props = {}
        for kind, row in ROWS:
            ids = [match[1] for match in matches if match[0] == kind][:MOST]
            props['search.' + row] = self.list_of(row, cards(self.connection, kind, ids)) if ids else ''
        if not words:
            props['search.requests'] = ''
        for name, value in props.items():
            kodi.set_property(name, value)
        kodi.set_property('search.settled', '')
        self.words = words

    def ask_silo(self, words):
        """Titles Silo could get, after the library's."""
        found = []
        if len(folded(words)) >= SHORTEST_REQUEST:
            try:
                found = [rows.request_card(card) for card in self.requests(words)[:MOST]]
            except Exception as error:  # Silo is away, or the add-on isn't signed in: the library's rows stand
                kodi.log('Search: no titles to request: %s' % error)
        if words == self.words:
            kodi.set_property('search.requests', self.list_of('requests', found) if found else '')
            kodi.set_property('search.settled', '1')

    def list_of(self, row, found):
        os.makedirs(self.folder, exist_ok=True)
        path = rows.write_playlist(self.folder, 'search-' + row, rows.row_file_text(found), lasting=False)
        os.utime(path)  # in use: prune_info_files keeps it
        return path

    def publish_layouts(self):
        """Whether the keys need a way to another layout: known before they first open."""
        chosen = (kodi.jsonrpc('Settings.GetSettingValue', setting='locale.keyboardlayouts') or {}).get('value')
        kodi.set_property('search.layouts', '1' if isinstance(chosen, list) and len(chosen) > 1 else '')

    def publish_recent(self):
        texts = self.recent.all()
        entries = [(text, rows.PLUGIN_PATH, {}) for text in texts]
        if entries:
            os.makedirs(self.folder, exist_ok=True)
            entries.append((kodi.string(30427), rows.PLUGIN_PATH, {'silo.forget': '1'}))
        kodi.set_property('search.recent', rows.info_list_path(self.folder, 'searches', entries) if entries else '')
