# -*- coding: utf-8 -*-
"""Titles' pictures saved before they're first shown (pictures.py)."""
import re
import sqlite3
from types import SimpleNamespace
from urllib.parse import quote, unquote

import pytest

from resources.lib.silokodi import commands, keymap, kodi, kodidb, mapping, pictures
from resources.lib.silokodi.syncdb import SyncDB

PORT = 57578


def address(content_id, kind):
    return mapping.art_url(PORT, content_id, kind)


def wrapped(url):
    """An address as Kodi's JSON-RPC names a cached picture: escaped, in small letters."""
    return 'image://%s/' % re.sub('%..', lambda escape: escape.group().lower(), quote(url, safe=''))


class Clock(object):
    """time.time() and a monitor whose waits pass in it; steps run at their time."""

    def __init__(self):
        self.now, self.steps, self.stop_at = 1000.0, [], None

    def time(self):
        return self.now

    def abortRequested(self):
        return self.stop_at is not None and self.now >= self.stop_at

    def waitForAbort(self, seconds):
        self.now += seconds
        while self.steps and self.steps[0][0] <= self.now:
            self.steps.pop(0)[1]()
        return self.abortRequested()


@pytest.fixture
def world(monkeypatch, tmp_path):
    """Kodi as pictures.py sees it: what plays, how long the remote has rested, its cache."""
    clock = Clock()
    state = SimpleNamespace(clock=clock, playing=False, video=False, episodes=[], idle=1000, on=True, ready=True, skin=keymap.SKIN,
                            cached=[], asked=[], broken=set(), silo=True, free=50 * 1024 ** 3, log=[],
                            db=SyncDB(str(tmp_path)), saved_at={})

    class File(object):
        def __init__(self, path):
            assert path.startswith('image://') and path.endswith('/') and '/' not in path[8:-1]
            self.address = unquote(path[8:-1])
            state.asked.append(self.address)
            self.found = state.silo and self.address not in state.broken
            if self.found:
                state.cached.append(self.address)
                state.saved_at[self.address] = clock.now

        def readBytes(self, size):
            return b'x' * size if self.found else b''

        def close(self):
            pass

    monkeypatch.setattr(pictures.time, 'time', clock.time)
    monkeypatch.setattr(pictures.xbmcvfs, 'File', File, raising=False)
    monkeypatch.setattr(pictures.xbmc, 'getCondVisibility', lambda what: {
        'Player.HasMedia': state.playing or state.video, 'Player.HasVideo': state.video}[what])
    monkeypatch.setattr(pictures.xbmc, 'getGlobalIdleTime', lambda: state.idle)
    monkeypatch.setattr(pictures.xbmc, 'getSkinDir', lambda: state.skin, raising=False)
    monkeypatch.setattr(pictures.shutil, 'disk_usage', lambda path: SimpleNamespace(free=state.free))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key: key == 'save_pictures' and state.on)
    monkeypatch.setattr(kodi, 'textures_under', lambda prefix: [
        {'textureid': 1, 'url': wrapped(url)} for url in state.cached if url.startswith(prefix)])
    monkeypatch.setattr(kodi, 'database_dir', lambda: str(tmp_path))
    monkeypatch.setattr(kodidb, 'find_video_db', lambda folder: (folder + '/MyVideos131.db', 131))
    monkeypatch.setattr(kodidb, 'episode_pictures', lambda path, show_id=None: [
        row for row in state.episodes if show_id in (None, row[0])])
    monkeypatch.setattr(kodi, 'log', state.log.append)
    monkeypatch.setattr(kodi, 'log_warning', state.log.append)
    state.saver = pictures.Pictures(state.db, PORT, clock, lambda: state.ready)
    yield state
    state.db.close()


def add(db, kind, number, kinds=('poster', 'fanart', 'clearlogo')):
    content_id = '%s:%d' % (kind, number)
    db.put(content_id=content_id, kind=kind, kodi_id=number)
    db.set_art(content_id, {k: 'https://silo.example/%s/%d/%s' % (kind, number, k) for k in kinds})
    return content_id


# ----- what to save, and in which order -----

def test_the_newest_titles_come_first_and_their_posters_before_all():
    titles = [('movie', 'm%d' % n, kind) for n in (3, 2, 1) for kind in ('fanart', 'poster', 'clearlogo')]
    assert [a.split('/art/')[1] for a, _newest in pictures.wanted(titles, PORT, False)] == [
        'm3/poster', 'm2/poster', 'm1/poster', 'm3/clearlogo', 'm2/clearlogo', 'm1/clearlogo',
        'm3/fanart', 'm2/fanart', 'm1/fanart']


def test_films_and_shows_are_counted_apart(monkeypatch):
    """Films' ids run far ahead of shows': a new show mustn't wait behind a thousand films."""
    monkeypatch.setattr(pictures, 'NEWEST', 2)
    titles = [('movie', 'm%d' % n, 'poster') for n in range(9, 0, -1)] + [('tvshow', 's%d' % n, 'poster') for n in (3, 2, 1)]
    newest = [a.split('/')[-2] for a, first in pictures.wanted(titles, PORT, False) if first]
    assert sorted(newest) == ['m8', 'm9', 's2', 's3']


def test_logos_go_under_the_address_the_skin_draws():
    titles = [('movie', 'm1', 'clearlogo'), ('movie', 'm1', 'poster')]
    assert (address('m1', 'clearlogo') + '-trimmed', True) in pictures.wanted(titles, PORT, True)
    assert (address('m1', 'clearlogo'), True) in pictures.wanted(titles, PORT, False)
    assert mapping.trimmed_logo(address('m1', 'clearlogo')) == address('m1', 'clearlogo') + '-trimmed'


def test_only_films_and_shows_in_kodis_library(world):
    add(world.db, 'movie', 1)
    add(world.db, 'tvshow', 2, ('poster', 'thumb'))
    add(world.db, 'episode', 3, ('thumb', 'poster'))
    add(world.db, 'season', 4, ('poster',))
    world.db.put(content_id='movie:5', kind='movie', kodi_id=None)
    world.db.set_art('movie:5', {'poster': 'x'})
    assert world.db.title_pictures(pictures.KINDS) == [
        ('tvshow', 'tvshow:2', 'poster'), ('movie', 'movie:1', 'clearlogo'), ('movie', 'movie:1', 'fanart'),
        ('movie', 'movie:1', 'poster')]


# ----- a round -----

def test_a_round_saves_what_kodi_hasnt_got(world):
    add(world.db, 'movie', 1)
    world.cached.append(address('movie:1', 'poster'))
    world.saver.round()
    assert world.asked == [address('movie:1', 'clearlogo') + '-trimmed', address('movie:1', 'fanart')]
    world.asked[:] = []
    world.saver.round()  # nothing left
    assert world.asked == []


def test_nothing_is_saved_while_something_plays(world):
    add(world.db, 'movie', 1, ('poster',))
    world.playing = True
    world.clock.steps = [(1500, lambda: setattr(world, 'playing', False))]
    world.saver.round()
    assert world.saved_at[address('movie:1', 'poster')] >= 1500


def test_the_rest_of_the_library_waits_for_the_remote_to_rest(world, monkeypatch):
    monkeypatch.setattr(pictures, 'NEWEST', 1)
    add(world.db, 'movie', 1, ('poster',))
    add(world.db, 'movie', 2, ('poster',))
    world.idle = 3
    world.clock.steps = [(1300, lambda: setattr(world, 'idle', 60))]
    world.saver.round()
    assert world.saved_at[address('movie:2', 'poster')] < 1001  # the newest: at once
    assert world.saved_at[address('movie:1', 'poster')] >= 1300


def test_a_title_added_meanwhile_goes_first(world, monkeypatch):
    monkeypatch.setattr(pictures, 'NEWEST', 1)
    for number in (1, 2):
        add(world.db, 'movie', number, ('poster',))
    world.idle = 0  # the older one waits

    def arrives():
        add(world.db, 'movie', 3, ('poster',))
        world.saver.look_again()
    world.clock.steps = [(1100, arrives), (1200, lambda: setattr(world, 'idle', 500))]
    world.clock.stop_at = 1400
    world.saver.watch()
    assert [a.split('/')[-2] for a in world.asked] == ['movie%3A2', 'movie%3A3', 'movie%3A1']
    assert world.saved_at[address('movie:3', 'poster')] < 1105


def test_a_round_ends_when_kodi_stops(world):
    add(world.db, 'movie', 1, ('poster',))
    world.playing, world.clock.stop_at = True, 1010
    world.saver.watch()
    assert world.asked == [] and world.clock.now < 1050


@pytest.mark.parametrize('change', [{'on': False}, {'ready': False}])
def test_not_when_switched_off_or_not_synced_yet(world, change):
    add(world.db, 'movie', 1)
    vars(world).update(change)
    world.saver.round()
    assert world.asked == []


def test_a_device_short_of_room_saves_only_the_newest(world, monkeypatch):
    monkeypatch.setattr(pictures, 'NEWEST', 1)
    for number in (1, 2, 3):
        add(world.db, 'movie', number, ('poster',))
    world.free = pictures.ROOM - 1
    world.saver.round()
    assert world.asked == [address('movie:3', 'poster')]


def test_room_that_cant_be_told_doesnt_stop_it(monkeypatch):
    def broken(path):
        raise OSError('a network share')
    monkeypatch.setattr(pictures.shutil, 'disk_usage', broken)
    assert pictures.room() is None


# ----- episodes -----

def still(show, season, episode):
    return address('episode-%d-%d-%d' % (show, season, episode), 'thumb')


def episodes(show, seasons, seen=()):
    """A show's rows as kodidb.episode_pictures gives them. seasons: {season: its
    episodes}, seen: {(season, episode): (times watched, when)}, stopped ten
    minutes in with 0 times."""
    rows = []
    for season, count in seasons.items():
        for number in range(1, count + 1):
            times, when = dict(seen).get((season, number), (0, ''))
            rows.append((show, season, number, times, when, 600 if when and not times else 0, still(show, season, number)))
    return rows


def shown(addresses):
    """Their (season, episode)s."""
    return [tuple(int(n) for n in a.split('/')[-2].split('-')[2:]) for a in addresses]


def test_an_unwatched_shows_first_episodes():
    rows = episodes(1, {0: 9, 1: 8, 2: 8})
    assert shown(a for a, _first in pictures.first_episodes(rows)) == [(1, n) for n in range(1, 6)]


def test_where_you_are_in_a_show():
    """Season 3 begun, with an episode of season 1 stopped part way long ago:
    Continue Watching opens on S3 E2, and so does the show's own page."""
    seen = {(season, n): (1, '2026-12-0%d 20:00:%02d' % (season, n)) for season in (1, 2) for n in range(1, 11)}
    seen.update({(1, 1): (0, '2026-11-01 20:00:00'), (3, 1): (1, '2026-12-28 20:22:53')})
    rows = episodes(618, {1: 10, 3: 10, 5: 10, 2: 10, 4: 10}, seen)  # as Kodi lists them: out of order
    assert shown(a for a, _first in pictures.first_episodes(rows)) == [(3, n) for n in range(1, 6)]


@pytest.mark.parametrize('seen, first', [
    ({(1, 6): (0, '2026-12-28 20:00:00')}, (1, 4)),   # stopped part way: that one, third on the page
    ({(1, 6): (1, '2026-12-28 20:00:00')}, (1, 5)),   # finished: the next
    ({(1, 10): (1, '2026-12-28 20:00:00')}, (2, 1)),  # a season finished: the next one's first
    ({(2, 10): (1, '2026-12-28 20:00:00')}, (1, 1)),  # nothing after it: the first left
    ({(1, 3): (1, ''), (1, 4): (2, '')}, (1, 3))])    # watched with no date: the furthest
def test_the_place_you_are_at(seen, first):
    rows = episodes(1, {1: 10, 2: 10}, seen)
    assert shown(a for a, _first in pictures.first_episodes(rows))[0] == first


def test_a_show_all_watched_and_one_of_specials_only():
    watched = episodes(1, {1: 3}, {(1, n): (1, '2026-12-01 20:00:0%d' % n) for n in (1, 2, 3)})
    assert shown(a for a, _first in pictures.first_episodes(watched)) == [(1, 1), (1, 2), (1, 3)]
    assert shown(a for a, _first in pictures.first_episodes(episodes(2, {0: 2}))) == [(0, 1), (0, 2)]
    assert pictures.first_episodes([]) == []


def test_the_shows_you_watch_come_first_then_the_newest(monkeypatch):
    monkeypatch.setattr(pictures, 'NEWEST', 2)
    rows = (episodes(1, {1: 1}, {(1, 1): (0, '2026-12-01 20:00:00')}) + episodes(2, {1: 1}, {(1, 1): (0, '2026-12-02 20:00:00')})
            + episodes(3, {1: 1}) + episodes(4, {1: 1}))
    assert pictures.first_episodes(rows) == [
        (still(2, 1, 1), True), (still(1, 1, 1), True), (still(4, 1, 1), False), (still(3, 1, 1), False)]


def test_a_round_saves_them_after_the_newest_titles(world, monkeypatch):
    monkeypatch.setattr(pictures, 'NEWEST', 1)
    for number in (1, 2):
        add(world.db, 'tvshow', number, ('poster',))
    world.episodes = episodes(1, {1: 1}, {(1, 1): (0, '2026-12-01 20:00:00')}) + episodes(2, {1: 9})
    world.episodes.append((3, 1, 1, 0, '', 0, 'https://elsewhere.example/a.jpg'))  # another source's show
    world.cached.append(still(2, 1, 1))
    world.saver.round()
    assert world.asked == [address('tvshow:2', 'poster'), still(1, 1, 1), address('tvshow:1', 'poster')] + [
        still(2, 1, n) for n in (2, 3, 4, 5)]


def test_kodis_library_in_use_leaves_the_titles(world, monkeypatch):
    def locked(path, show_id=None):
        raise sqlite3.OperationalError('database is locked')
    monkeypatch.setattr(kodidb, 'episode_pictures', locked)
    add(world.db, 'movie', 1, ('poster',))
    world.saver.round()
    assert world.asked == [address('movie:1', 'poster')] and 'database is locked' in world.log[0]


# ----- a show's page opened -----

def test_an_opened_season_first_then_the_start_of_the_others(world):
    """While the remote is in use and the show's theme tune plays."""
    world.idle, world.playing = 0, True
    world.episodes = episodes(7, {1: 8, 2: 8, 3: 8}, {(2, 4): (0, '2026-12-01 20:00:00')}) + episodes(8, {1: 3})
    world.cached.append(still(7, 2, 3))
    world.saver.show_opened(7, 2)
    world.saver.save_opened()
    assert shown(world.asked) == ([(2, 2), (2, 4), (2, 5), (2, 6), (2, 1), (2, 7), (2, 8)]
                                  + [(1, n) for n in range(1, 6)] + [(3, n) for n in range(1, 6)])
    world.asked[:] = []
    world.saver.save_opened()
    assert world.asked == []


def test_a_daily_show_isnt_saved_whole(world):
    world.episodes = episodes(7, {1: 300})
    world.saver.show_opened(7, 1)
    world.saver.save_opened()
    assert len(world.asked) == pictures.MOST


def test_the_page_opened_last_goes_first(world):
    world.episodes = episodes(7, {1: 20}) + episodes(8, {1: 2})
    world.saver.show_opened(7, 1)
    world.clock.steps = [(world.clock.now + 0.25, lambda: world.saver.show_opened(8, 1))]
    world.saver.save_opened()
    asked = [a.split('/')[-2] for a in world.asked]
    assert asked.index('episode-8-1-2') == asked.index('episode-8-1-1') + 1 < 8
    assert len(asked) == len(set(asked)) == 22  # and the first show's are finished after


@pytest.mark.parametrize('order', [(1, 3), (3, 1)])
@pytest.mark.parametrize('apart', [0, 0.15, 3])
def test_the_season_shown_is_finished_whichever_comes_last(world, order, apart):
    """An episode's page lists the show's first season for a moment, then its
    own; the two asked at once can arrive in either order."""
    world.episodes = episodes(7, {1: 10, 2: 10, 3: 10})
    world.saver.show_opened(7, order[0])
    world.clock.steps = [(world.clock.now + 1 + apart, lambda: world.saver.show_opened(7, order[1]))]
    world.clock.stop_at = 1100
    world.saver.watch()
    asked = shown(world.asked)
    assert {(s, n) for s in (1, 3) for n in range(1, 11)} <= set(asked) and len(asked) == len(set(asked))


def test_only_the_last_few_opened_are_remembered(world):
    world.episodes, world.video = [row for show in range(1, 6) for row in episodes(show, {1: 1})], True
    for show in (1, 2, 3, 4, 5, 4):
        world.saver.show_opened(show, 1)
        world.saver.save_opened()
    world.video = False
    world.saver.save_opened()
    assert world.asked == [still(4, 1, 1), still(5, 1, 1), still(3, 1, 1)] and not world.saver.opened


def test_an_opened_shows_wait_for_a_video(world):
    world.episodes = episodes(7, {1: 20})
    world.saver.show_opened(7, 1)
    world.clock.steps = [(world.clock.now + 1.25, lambda: setattr(world, 'video', True)),
                         (2000, lambda: setattr(world, 'video', False))]
    world.clock.stop_at = 2100
    world.saver.watch()
    when = [world.saved_at[still(7, 1, n)] for n in range(1, 21)]
    assert max(when[:3]) < 1010 and min(when[4:]) >= 2000


def test_an_opened_show_doesnt_wait_for_a_round_to_end(world):
    """The rest of the library is waiting for the remote, which is in use."""
    for number in range(1, pictures.NEWEST + 2):
        add(world.db, 'movie', number, ('poster',))
    world.idle, world.episodes = 0, episodes(7, {1: 2})
    world.saver.due = 0
    world.clock.steps = [(1200, lambda: world.saver.show_opened(7, 1))]
    world.clock.stop_at = 1300
    world.saver.watch()
    assert address('movie:1', 'poster') not in world.asked
    assert world.saved_at[still(7, 1, 1)] < 1010  # among those of the shows saved at once


@pytest.mark.parametrize('change', [{'on': False}, {'ready': False}, {'free': pictures.ROOM - 1}])
def test_an_opened_shows_not_when_off_or_short_of_room(world, change):
    world.episodes = episodes(7, {1: 2})
    vars(world).update(change)
    world.saver.show_opened(7, 1)
    world.saver.save_opened()
    assert world.asked == []


def test_silo_away_as_a_show_opens(world):
    world.episodes, world.silo = episodes(7, {1: 20}), False
    world.saver.show_opened(7, 1)
    world.saver.save_opened()
    assert len(world.asked) == pictures.IN_A_ROW and not world.saver.failures


def test_a_show_that_cant_be_read_doesnt_end_the_watch(world, monkeypatch):
    def locked(path, show_id=None):
        raise sqlite3.OperationalError('database is locked')
    monkeypatch.setattr(kodidb, 'episode_pictures', locked)
    world.saver.show_opened(7, 1)
    world.saver.save_opened()
    assert 'database is locked' in world.log[0] and not world.saver.opened


@pytest.mark.parametrize('query, opened', [
    ({'id': 'series-1', 'season': '3', 'show': '618'}, [(618, 3)]), ({'id': 'series-1', 'season': '3'}, []),
    ({'season': '3', 'show': '618'}, [])])
def test_the_season_a_page_lists_is_the_one_opened(monkeypatch, query, opened):
    seen = []
    monkeypatch.setattr(commands.episodegaps, 'season_gaps', lambda client, series, season: {'episodes': [], 'request': None})
    service = SimpleNamespace(client=None, pictures=SimpleNamespace(show_opened=lambda *page: seen.append(page)))
    assert commands.episode_gaps(service, query) == {'episodes': [], 'request': None}
    assert seen == opened


def test_episodes_read_from_kodis_library(tmp_path):
    path = str(tmp_path / 'MyVideos131.db')
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE episode (idEpisode INTEGER PRIMARY KEY, idFile INTEGER, idShow INTEGER, c12 TEXT, c13 TEXT);
        CREATE TABLE files (idFile INTEGER PRIMARY KEY, playCount INTEGER, lastPlayed TEXT);
        CREATE TABLE bookmark (idFile INTEGER, type INTEGER, timeInSeconds DOUBLE);
        CREATE TABLE art (media_id INTEGER, media_type TEXT, type TEXT, url TEXT);
        INSERT INTO episode VALUES (1, 11, 5, '1', '2'), (2, 12, 5, '10', '1'), (3, 13, 6, '1', '1'), (4, 14, 6, '1', '2');
        INSERT INTO files VALUES (11, 1, '2026-12-01 20:00:00'), (12, NULL, NULL), (13, NULL, NULL), (14, NULL, NULL);
        INSERT INTO bookmark VALUES (12, 1, 600), (12, 0, 900), (13, 0, 60);
        INSERT INTO art VALUES (1, 'episode', 'thumb', 'a'), (2, 'episode', 'thumb', 'b'), (3, 'episode', 'thumb', 'c'),
                               (1, 'movie', 'thumb', 'x'), (1, 'episode', 'fanart', 'x');""")
    db.commit()
    db.close()
    one = [(5, 1, 2, 1, '2026-12-01 20:00:00', 0, 'a'), (5, 10, 1, 0, '', 600, 'b')]
    assert sorted(kodidb.episode_pictures(path)) == one + [(6, 1, 1, 0, '', 0, 'c')]
    assert sorted(kodidb.episode_pictures(path, 5)) == one
    # A show's page asks for its episodes alone, with a picture or not.
    assert kodidb.show_episodes(path, 5) == [
        {'season': 1, 'episode': 2, 'playcount': 1, 'lastplayed': '2026-12-01 20:00:00', 'resume': {'position': 0}},
        {'season': 10, 'episode': 1, 'playcount': 0, 'lastplayed': '', 'resume': {'position': 600}}]
    assert [e['episode'] for e in kodidb.show_episodes(path, 6)] == [1, 2]


# ----- failures -----

def test_a_picture_that_keeps_failing_is_left_alone(world):
    for number in (1, 2):
        add(world.db, 'movie', number, ('poster',))
    bad = address('movie:2', 'poster')
    world.broken.add(bad)
    for _ in range(pictures.TRIES + 2):
        world.saver.round()
    assert world.asked.count(bad) == pictures.TRIES
    assert world.asked.count(address('movie:1', 'poster')) == 1


def test_silo_away_ends_the_round_and_isnt_held_against_the_pictures(world):
    for number in range(1, 21):
        add(world.db, 'movie', number, ('poster',))
    world.silo = False
    world.saver.round()
    assert len(world.asked) == pictures.IN_A_ROW and not world.saver.failures
    assert world.saver.due == pytest.approx(world.clock.now + pictures.AFTER_FAILURES, abs=1)
    world.silo = True
    world.saver.round()
    assert len(world.cached) == 20


def test_a_round_that_breaks_doesnt_end_the_watch(world, monkeypatch):
    calls = []

    def fails():
        calls.append(world.clock.now)
        if len(calls) == 1:
            raise RuntimeError('database is locked')
    monkeypatch.setattr(world.saver, 'round', fails)
    world.clock.steps = [(1200, world.saver.look_again)]
    world.clock.stop_at = 1300
    world.saver.watch()
    assert len(calls) == 2 and 'database is locked' in world.log[0]


def test_changes_in_a_burst_make_few_rounds(world, monkeypatch):
    calls = []
    monkeypatch.setattr(world.saver, 'round', lambda: calls.append(world.clock.now))
    world.clock.steps = [(1100 + n, world.saver.look_again) for n in range(30)]
    world.clock.stop_at = 1200
    world.saver.watch()
    assert len(calls) <= 5 and calls[-1] >= 1129  # the last change isn't missed


def test_a_change_as_kodi_starts_waits_for_home_too(world):
    world.db.put(content_id='movie-1', kind='movie', library_id='1', kodi_id=1)
    world.db.set_art('movie-1', {'poster': '/p'})
    saver = pictures.Pictures(world.db, PORT, world.clock, lambda: True)
    started, world.clock.stop_at = world.clock.now, world.clock.now + 100
    world.clock.steps = [(started + 3, saver.look_again)]
    saver.watch()
    assert world.saved_at[address('movie-1', 'poster')] == started + pictures.FIRST


def test_the_address_is_wrapped_as_kodi_wraps_it(world):
    assert pictures.save(address('series-tvdb-1:2', 'poster'))
    assert world.asked == ['http://127.0.0.1:57578/art/series-tvdb-1%3A2/poster']


# ----- the service asks for a look -----

@pytest.mark.parametrize('found, looks', [
    ({'art_changed': {'http://127.0.0.1/art/a/poster'}}, 1),  # Silo's picture is new
    ({'changed': True, 'added_or_removed': True}, 1),         # a title came
    ({'changed': True}, 0),                                   # one was watched
    ({}, 0)])
def test_the_worker_asks_for_a_look_after_new_titles_and_pictures(monkeypatch, found, looks):
    from resources.lib.silokodi import service as service_module
    asked, tasks = [], service_module.queue.PriorityQueue()
    state = dict({'art_changed': set(), 'changed': False, 'added_or_removed': False, 'rewrote': False,
                  'touched': set()}, **found)

    def dropped(urls):
        assert not asked  # Kodi's old picture goes first: one it has isn't fetched again
        return len(urls)
    monkeypatch.setattr(kodi, 'forget_textures', dropped)
    monkeypatch.setattr(kodi, 'refresh_library_views', lambda update_library: True)
    monkeypatch.setattr(kodi, 'log', lambda message: None)
    service = service_module.Service.__new__(service_module.Service)
    vars(service).update(tasks=tasks, queued=set(), queued_lock=service_module.threading.Lock(),
                         monitor=SimpleNamespace(abortRequested=lambda: False), syncer=SimpleNamespace(**state),
                         library_update_pending=False, details=SimpleNamespace(clear=lambda: None),
                         pictures=SimpleNamespace(look_again=lambda: asked.append(True)))
    service.do = lambda task: None
    tasks.put((1, 1, 'item'))
    stop = service_module.threading.Timer(0.3, tasks.put, [(2, 2, None)])
    stop.start()
    service._work()
    assert len(asked) == looks


def test_the_service_runs_it(monkeypatch):
    from resources.lib.silokodi import service as service_module
    started = []
    monkeypatch.setattr(service_module.threading, 'Thread',
                        lambda target=None, name=None, args=(): started.append(name) or SimpleNamespace(start=lambda: None))
    source = SimpleNamespace(watch=lambda: None, watch_rings=lambda: None, start=lambda: None, release=lambda: None)
    service = service_module.Service.__new__(service_module.Service)
    nothing = lambda *args: None  # noqa: E731
    vars(service).update(version='1', port=PORT, relay=SimpleNamespace(token='t', start=nothing), cameras=source,
                         multiview=source, pictures=source, youtube=source, pages=source, on_show=source, custom_rows=source,
                         music=source, music_rows=source,
                         monitor=SimpleNamespace(waitForAbort=lambda seconds: True), close_leftover_sessions=nothing,
                         start_quickly=nothing, sync_keymap=nothing, later=nothing, shut_down=nothing, playback=None)
    monkeypatch.setattr(service_module.subtitlebrightness, 'restore', nothing)
    monkeypatch.setattr(service_module.skinoptions, 'state', nothing)
    service.run()
    assert {'silokodi-pictures', 'silokodi-youtube', 'silokodi-pages', 'silokodi-music', 'silokodi-music-rows'} <= set(started)
