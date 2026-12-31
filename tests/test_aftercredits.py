# -*- coding: utf-8 -*-
"""The note that a film has a scene during or after its credits (aftercredits)."""
from types import SimpleNamespace

import pytest

from resources.lib.silokodi import aftercredits, kodi, service
from resources.lib.silokodi.api import ApiError, SiloClient
from resources.lib.silokodi.sync import Syncer
from resources.lib.silokodi.syncdb import SyncDB
from silo_fakes import FakeSilo, movie

DURING, AFTER = 'duringcreditsstinger', 'aftercreditsstinger'
CREDITS = [('intro', 10.0, 60.0), ('credits', 6000.0, 6600.0)]


@pytest.fixture
def silo():
    fake = FakeSilo()
    for number, words in enumerate(((DURING,), (AFTER,), (AFTER, DURING), ('heist',)), 1):
        fake.add_movie(movie('film-%d' % number, 'Film %d' % number))
        fake.keywords['film-%d' % number] = words
    return fake


@pytest.fixture
def syncer(silo, open_kodi, tmp_path):
    return Syncer(silo, SyncDB(str(tmp_path)), open_kodi, 7777)


def test_a_sync_learns_which_films_have_a_scene(silo, syncer):
    syncer.sync()
    scenes = [aftercredits.of_film(syncer.db, 'film-%d' % number) for number in (1, 2, 3, 4, 5)]
    assert scenes == ['during', 'after', 'both', '', '']


def test_a_later_sync_follows_silo_without_writing_the_films_again(silo, syncer):
    syncer.sync()
    silo.keywords.update({'film-1': (), 'film-4': (AFTER,)})
    silo.calls[:] = []
    assert syncer.sync() is False
    assert aftercredits.of_film(syncer.db, 'film-1') == '' and aftercredits.of_film(syncer.db, 'film-4') == 'after'
    assert not [call for call in silo.calls if call[0] == 'item']


def test_a_silo_that_cannot_say_leaves_the_sync_and_what_is_known_alone(silo, syncer):
    syncer.sync()
    silo.keyword_error = ApiError(422, 'validation_failed', 'Validation failed')
    silo.add_movie(movie('film-6', 'Film 6'))
    syncer.sync()
    assert syncer.db.get('film-6') and aftercredits.of_film(syncer.db, 'film-2') == 'after'


def test_only_films_have_the_note(syncer):
    syncer.db.put(content_id='episode-1', kind='episode', library_id='2')
    syncer.db.set_meta(aftercredits.META + '2', {'episode-1': 'after'})
    assert aftercredits.of_film(syncer.db, 'episode-1') == ''


def test_silo_is_asked_by_keyword_a_page_at_a_time(monkeypatch):
    asked = []
    pages = [{'items': [{'content_id': 'a'}], 'page': {'has_more': True, 'next_cursor': 'next'}},
             {'items': [{'content_id': 'b'}], 'page': {}}]

    def post(self, path, body):
        asked.append((path, body))
        return pages[len(asked) - 1]
    monkeypatch.setattr(SiloClient, 'post', post)
    client = SiloClient.__new__(SiloClient)
    assert list(client.ids_with_keyword(1, 'movie', AFTER)) == ['a', 'b']
    assert [path for path, _ in asked] == ['/catalog/query'] * 2
    assert asked[0][1]['groups'][0]['rules'] == [{'field': 'keyword', 'op': 'is', 'value': AFTER}]
    assert 'cursor' not in asked[0][1] and asked[1][1]['cursor'] == 'next'


@pytest.mark.parametrize('markers, chapters, expected', [
    (CREDITS, [], 6000),
    # A scene between two stretches of credits: the first.
    ([('credits', 6000.0, 6100.0), ('credits', 6300.0, 6600.0)], [], 6000),
    # Opening credits aren't the end's.
    ([('credits', 30.0, 90.0)], [], 6300),
    # None marked: the last chapter, but not one in the last two minutes.
    ([], [0, 3000, 6100], 6100),
    ([], [0, 3000, 6100, 6590], 6100),
    # Nor more than ten minutes before the end.
    ([], [0, 3000], 6000),
    # No chapters: five minutes before the end.
    ([], [], 6300),
    ([], [0], 6300),
])
def test_when_the_credits_start(markers, chapters, expected):
    version = {'duration_seconds': 6600, 'chapters': [{'start_seconds': start} for start in chapters]}
    assert aftercredits.credits_from(version, {'runtime': 111}, markers) == expected


def test_a_length_only_in_the_details_will_do_and_none_at_all_means_no_note():
    assert aftercredits.credits_from(None, {'runtime': 110}, []) == 6300
    assert aftercredits.credits_from({}, {}, []) is None
    assert aftercredits.credits_from({'duration_seconds': 60}, {}, []) == 0


class Timer(object):
    def __init__(self, call):
        self.call, self.cancelled = call, False

    def cancel(self):
        self.cancelled = True


@pytest.fixture
def note(monkeypatch):
    props, timers, notices = {}, [], []
    monkeypatch.setattr(kodi, 'set_property', props.__setitem__)
    monkeypatch.setattr(kodi, 'clear_property', lambda key: props.pop(key, None))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key: note.setting)
    monkeypatch.setattr(kodi, 'string', lambda number: 'text %d' % number)
    monkeypatch.setattr(aftercredits.xbmc, 'getSkinDir', lambda: note.skin, raising=False)
    monkeypatch.setattr(aftercredits.xbmcgui, 'Dialog',
                        lambda: SimpleNamespace(notification=lambda *args: notices.append(args)))

    def later(delay, func, *args):
        timers.append(Timer(lambda: func(*args)))
        return timers[-1]
    note = aftercredits.Note(later)
    note.props, note.timers, note.notices, note.setting, note.skin = props, timers, notices, True, 'skin.silo.skyline'
    return note


def session(credits_from=6000.0, origin=0.0):
    return SimpleNamespace(content_id='film-1', credits_from=credits_from, origin=origin)


def test_the_note_shows_once_as_the_credits_start(note):
    note.started(session(), 'after')
    note.tick(5999.4)
    assert not note.props
    note.tick(6000.2)
    assert note.props == {'credits_scene': 'after'} and len(note.timers) == 1
    note.timers[0].call()
    assert not note.props
    note.tick(6001.2)
    note.tick(5000)
    note.tick(6000.5)  # wound back and there again
    assert not note.props and len(note.timers) == 1


def test_a_stream_starting_part_way_in_counts_from_there(note):
    note.started(session(origin=1500.0), 'both')
    note.tick(4499)
    assert not note.props
    note.tick(4500)
    assert note.props == {'credits_scene': 'both'}


@pytest.mark.parametrize('scene, setting, start', [('', True, 6000.0), ('after', False, 6000.0), ('after', True, None)])
def test_no_note(note, scene, setting, start):
    note.setting = setting
    note.started(session(start), scene)
    note.tick(6500)
    assert not note.props and not note.timers


def test_stopping_takes_the_note_away_and_its_timer_with_it(note):
    note.started(session(), 'during')
    note.tick(6000)
    note.clear()
    assert not note.props and note.timers[0].cancelled
    note.started(session(), 'during')
    note.clear()  # stopped before the credits
    note.tick(6000)
    assert not note.props


def test_another_skin_shows_a_notice_without_a_sound(note):
    note.skin = 'skin.estuary'
    note.started(session(), 'during')
    note.tick(6000)
    assert not note.props and not note.timers
    assert note.notices[0][1] == 'text %d' % aftercredits.TEXTS['during']
    assert note.notices[0][3:] == (10000, False)


def test_the_player_starts_ticks_and_clears_it(monkeypatch):
    done = []
    playing = SimpleNamespace(content_id='film-1', markers=CREDITS, credits_from=6000.0, origin=0.0)
    fake = SimpleNamespace(later=lambda *args: None, db=SimpleNamespace(), recently_played={}, client=None,
                           theme=SimpleNamespace(owns=lambda path: False), cameras=SimpleNamespace(av_started=done.append),
                           multiview=SimpleNamespace(av_started=done.append), tell_upnext=lambda s: None,
                           seek_previews=SimpleNamespace(started=lambda s, at: done.append((s.content_id, at)), stop=lambda: None),
                           publish_playing=lambda content_id: None,
                           playback=SimpleNamespace(on_started=lambda path: playing, active=playing,
                                                    on_tick=lambda seconds, paused: None))
    player = service.Player(fake)
    player.getPlayingFile, player.isPlayingVideo, player.getTime = lambda: 'x', lambda: True, lambda: 6001.0
    for name in ('rewind', 'show_markers'):
        monkeypatch.setattr(player, name, lambda s: None, raising=False)
    for module in ('playeraudio', 'playersubs', 'subtitlebrightness', 'catchmeup'):
        monkeypatch.setattr(service, module, SimpleNamespace(
            apply=lambda *a: None, apply_pick=lambda *a: True, save_choice=lambda *a: None, started=lambda *a: None))
    monkeypatch.setattr(service.aftercredits, 'of_film', lambda db, content_id: 'after')
    monkeypatch.setattr(player, 'credits_note', SimpleNamespace(
        started=lambda s, scene: done.append((s.content_id, scene)), tick=done.append))
    player.onAVStarted()
    player.tick()
    assert ('film-1', 'after') in done and ('film-1', 6001.0) in done and done[-1] == 6001.0


def test_every_scene_has_its_words():
    words = open('resources/language/resource.language.en_gb/strings.po', encoding='utf-8').read()
    for number in aftercredits.TEXTS.values():
        assert 'msgctxt "#%d"' % number in words
