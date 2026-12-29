# -*- coding: utf-8 -*-
"""What a page says when something is wrong: Silo or the playlist server
not answering, signed out, the scores site down, a picture that never
starts. Each used to show an empty list, old rows or the wrong reason."""
import datetime
import re
import time
from pathlib import Path

import pytest
import requests

from resources.lib.silokodi import highlights, kodi, mapping, multiview, options, plugin, shuffle, sportshub
from resources.lib.silokodi import service as service_module
from resources.lib.silokodi.api import SignedOut
from tests import test_multiview
from tests.test_fix_service import HomeWindow, cards_service

mv, PICTURE = test_multiview.mv, test_multiview.PICTURE  # mv: its fixture
NO_ANSWER = "Silo can't be reached."


@pytest.fixture
def props(monkeypatch):
    values = {}
    monkeypatch.setattr(kodi, 'set_property', values.__setitem__)
    monkeypatch.setattr(kodi, 'get_property', lambda key: values.get(key, ''))
    return values


# ----- lists and Shuffle -----

@pytest.mark.parametrize('query, noted', [
    ({'section': 'collection', 'collection': 'c1'}, True), ({'section': 'person', 'person': 'p1'}, True),
    ({'section': 'watchlist'}, True), ({'section': 'comingsoon'}, True),
    ({'section': 'continue_watching'}, False)])  # one of Home's many rows: not each of them
def test_a_list_with_no_answer_leaves_the_reason_for_the_skin(monkeypatch, props, query, noted):
    answers = [{'error': NO_ANSWER}, {'items': []}]
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **asked: answers.pop(0))
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, **params: {})
    monkeypatch.setattr(kodi, 'log', lambda message: None)
    for name in ('endOfDirectory', 'setContent', 'setPluginCategory', 'addDirectoryItems'):
        monkeypatch.setattr(plugin.xbmcplugin, name, lambda *a, **k: None, raising=False)
    plugin.widget(1, **query)
    assert props.get('list.problem') == (NO_ANSWER if noted else None)
    plugin.widget(1, **query)
    assert not props.get('list.problem')  # Silo answered: simply empty


def test_shuffle_says_silo_didnt_answer_not_that_theres_nothing(monkeypatch):
    told = []
    monkeypatch.setattr(kodi, 'notify', told.append)
    monkeypatch.setattr(kodi, 'string', lambda number: 'string %d' % number)
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **asked: {'error': NO_ANSWER})
    monkeypatch.setattr(shuffle, 'from_titles', lambda items: None)
    plugin.shuffle_play('collection', 'c1')
    assert told == [NO_ANSWER]
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **asked: {'items': []})
    plugin.shuffle_play('collection', 'c1')
    assert told[1:] == ['string 30211']  # an empty collection


def test_counts_read_as_words():
    assert [mapping.count_of(n, 'title') for n in (None, 0, 1, 2)] == ['0 titles', '0 titles', '1 title', '2 titles']


# ----- signed out, and a first run with Silo away -----

class Meta(dict):
    """The database's saved values alone."""

    def meta(self, key):
        return self.get(key)

    def set_meta(self, key, value):
        self[key] = value


def home_service(monkeypatch, tmp_path, signed_in=False):
    cleared = []

    class Window(HomeWindow):
        def clearProperty(self, key):
            cleared.append(key)
    service, _ = cards_service(monkeypatch, tmp_path)
    monkeypatch.setattr(service_module.xbmcgui, 'Window', Window)
    monkeypatch.setattr(kodi, 'background', lambda name, target, *args: target(*args))
    service.store = type('Store', (), {'signed_in': signed_in})()
    service.db, service.published_signed_in, service.layout_shown = Meta(), None, None
    service.home_cards = {'silo.home.1.1.label': 'Heat', 'silo.tv.1.1.label': 'News', 'silo.recents.1.1.label': 'Heat'}
    service.layout = {'silo.home.count': '1', 'silo.home.1.title': 'Continue Watching', 'silo.tv.count': '9'}
    return service, cleared


def test_signing_out_takes_silos_rows_off_home_and_keeps_live_tvs(monkeypatch, tmp_path, props):
    service, cleared = home_service(monkeypatch, tmp_path)
    service.publish_signed_in()
    assert props['signed_in'] == 'false'
    assert service.home_cards == {'silo.tv.1.1.label': 'News', 'silo.recents.1.1.label': 'Heat'}
    assert service.layout == {'silo.tv.count': '9'} and service.page_sources == {}
    assert {'silo.home.1.1.label', 'silo.home.count', 'silo.home.1.title', 'silo.profile_name'} <= set(cleared)
    assert not [key for key in cleared if key.startswith(('silo.tv.', 'silo.recents.'))]
    # Nor at the next start.
    assert service.db == {'home_cards': service.home_cards, 'layout': service.layout}
    del cleared[:]
    service.publish_signed_in()  # each second after
    assert cleared == [] and not service.forgetting


def test_a_start_signed_out_doesnt_show_the_saved_rows(monkeypatch, tmp_path, props):
    service, cleared = home_service(monkeypatch, tmp_path)
    service.db.update(home_cards=service.home_cards, layout=service.layout)
    service.home_cards, service.layout = {}, {}
    service.forget_home()
    assert service.db['layout'] == {'silo.tv.count': '9'}
    assert set(service.db['home_cards']) == {'silo.tv.1.1.label', 'silo.recents.1.1.label'}


def test_signed_in_keeps_the_rows(monkeypatch, tmp_path, props):
    service, cleared = home_service(monkeypatch, tmp_path, signed_in=True)
    service.publish_signed_in()
    assert props['signed_in'] == 'true' and cleared == [] and 'silo.home.count' in service.layout


def first_run(monkeypatch, tmp_path, errors):
    service, _ = home_service(monkeypatch, tmp_path, signed_in=True)
    service.layout, service.next_sync = {}, 5000
    monkeypatch.setattr(kodi, 'log_warning', lambda message: None)
    monkeypatch.setattr(service_module.errors, 'plain', lambda error: NO_ANSWER)
    service.publish_avatar = service.publish_home_cards = lambda: None

    def publish_layout():
        error = errors.pop(0)
        if error:
            raise error
        service.layout = {'silo.home.count': '1'}
    service.publish_layout = publish_layout
    return service


def test_a_first_run_with_silo_away_says_why_and_asks_again(monkeypatch, tmp_path, props):
    service = first_run(monkeypatch, tmp_path, [requests.ConnectionError('no route'), None])
    service.do('layout')
    assert props['home.problem'] == NO_ANSWER
    assert 0 < service.next_layout - time.time() <= service_module.LAYOUT_RETRY
    service.do('layout')
    assert props['home.problem'] == '' and service.next_layout == 0
    assert service.next_sync == 0  # the first sync failed with it: due now


def test_a_first_run_that_works_syncs_once(monkeypatch, tmp_path, props):
    service = first_run(monkeypatch, tmp_path, [None])
    service.do('layout')
    assert props['home.problem'] == '' and service.next_sync == 5000


def test_a_home_with_rows_stays_as_it_is_when_silo_doesnt_answer(monkeypatch, tmp_path, props):
    service = first_run(monkeypatch, tmp_path, [requests.ConnectionError('no route')])
    service.layout = {'silo.home.count': '1'}
    service.do('layout')
    assert 'home.problem' not in props and service.next_layout == 0


def test_a_layout_refused_for_the_sign_in_reaches_the_worker(monkeypatch, tmp_path, props):
    service = first_run(monkeypatch, tmp_path, [SignedOut(401, 'signed_out', 'Not signed in')])
    with pytest.raises(SignedOut):
        service.do('layout')
    assert 'home.problem' not in props


# ----- the TV page -----

def test_a_time_as_a_note_says_it(monkeypatch):
    now = time.mktime((2026, 3, 4, 18, 0, 0, 0, 0, -1))
    monkeypatch.setattr(kodi, 'time_format', lambda: '%H:%M')
    assert service_module.when_said(now - 3600, now) == '17:00'
    day = datetime.date(2026, 3, 3).strftime('%a')
    assert service_module.when_said(now - 86400, now) == day + ' 18:00'
    assert service_module.when_said(0, now) == 'Kodi started'
    monkeypatch.setattr(kodi, 'time_format', lambda: '%I:%M %p')
    assert service_module.when_said(now - 9 * 3600, now).startswith('9:00')


def test_the_tv_page_says_how_old_its_rows_are_while_they_cant_be_built(monkeypatch, tmp_path, props):
    from resources.lib.silokodi import iplayer, tvrows
    service, _ = cards_service(monkeypatch, tmp_path)
    failing = [False]

    def gather(teams, reminded):
        if failing[0]:
            raise requests.ConnectionError('no playlist')
        return {}
    monkeypatch.setattr(tvrows, 'load_reminders', dict)
    monkeypatch.setattr(tvrows, 'gather', gather)
    monkeypatch.setattr(tvrows, 'fill_reminders', lambda cards: None)
    monkeypatch.setattr(tvrows, 'saved_titles', dict)
    monkeypatch.setattr(iplayer, 'rows', lambda teams, mentions: {})
    monkeypatch.setattr(kodi, 'setting', lambda key: '')
    monkeypatch.setattr(kodi, 'string', lambda number: 'Not updated since %s')
    monkeypatch.setattr(kodi, 'time_format', lambda: '%H:%M')
    monkeypatch.setattr(kodi, 'log_warning', lambda message: None)
    service.publish_sport_flag, service.publish_values = lambda: None, lambda prefix, values: 0
    service.recents_due, service.tv_publishing, service.tv_rows_good = False, True, 0
    service.publish_tv_cards()
    assert props['tv.stale'] == '' and service.tv_rows_good
    failing[0] = True
    service.publish_tv_cards()
    assert re.match(r'Not updated since \d\d:\d\d$', props['tv.stale'])
    failing[0] = False
    service.publish_tv_cards()
    assert props['tv.stale'] == ''


# ----- highlights: gone, or no answer -----

def away(url, timeout):
    raise requests.ConnectionError('refused')


def test_highlights_and_goals_say_the_server_didnt_answer(monkeypatch):
    told = []
    monkeypatch.setattr(kodi, 'log_warning', lambda message: None)
    monkeypatch.setattr(kodi, 'notify', told.append)
    monkeypatch.setattr(kodi, 'string', lambda number: 'string %d' % number)
    monkeypatch.setattr(highlights.requests, 'get', away)
    server = 'http://playlist.example:8097'
    assert highlights.play('some-match', server) is False
    assert highlights.play_goals('700001', server=server) is False
    assert told == ['string %d' % highlights.NO_ANSWER] * 2
    # A server without that list did answer: they're simply not there.
    reply = requests.Response()
    reply.status_code, reply.url = 404, server
    monkeypatch.setattr(highlights.requests, 'get', lambda url, timeout: reply)
    assert highlights.play('some-match', server) is False and told[2:] == ['string %d' % highlights.NOT_KEPT]
    monkeypatch.setattr(highlights.requests, 'get', away)
    # What only offers them goes without.
    assert highlights.listing(server) == [] and highlights.matches(server) == {} and highlights.goal_sets(server) == []


# ----- the Sports pages -----

def test_an_empty_sports_list_says_why():
    def texts(*args):
        return {key[5:]: value for key, value in sportshub.nothing_texts(*args).items()}
    none = texts([], [], False, True)
    assert none['pick'] == '1' and none['fx'] == 'No team chosen yet: press OK to choose yours'
    away_ = texts(['Rovers'], [], True, True)
    assert away_['pick'] == '' and "aren't answering" in away_['fx'] and away_['fx'] == away_['result'] == away_['table']
    assert texts(['Rovers'], [], False, False)['fx'] == 'Loading…'
    assert texts(['Rovres'], [], False, True)['team'].startswith('Can\'t find Rovres')
    fine = texts(['Rovers'], ['a team'], False, True)
    assert (fine['fx'], fine['result']) == ('No fixtures yet', 'No results yet this season')
    assert fine['table'] == "No table for your team's league" and fine['team'] == 'No match coming up yet'


def test_the_scores_store_knows_its_last_call_failed(tmp_path):
    store = sportshub.Store(str(tmp_path / 'kept.json'), 1000)
    assert not store.failing
    store.get = lambda *args, **kwargs: None
    assert store.team('Rovers') is None and store.failing
    store.now += sportshub.PAUSE
    assert not store.failing


# ----- a picture that never comes -----

def test_a_picture_that_never_starts_is_given_up(mv):
    mv.opened()
    assert mv.props['mv.note'] == multiview.STARTING
    mv.keep_picture()
    assert mv.props['mv.note'] == multiview.STARTING
    mv.ours['at'] -= multiview.START_LONG
    mv.keep_picture()
    assert mv.props['mv.note'] == multiview.STILL_STARTING and len(mv.played) == 1
    mv.ours['at'] -= multiview.START_MOST
    mv.keep_picture()
    assert mv.played[-1][0] == 'stop' and mv.ours is None
    assert mv.props['mv.note'] == multiview.NO_PICTURE
    mv.keep_picture()
    assert len(mv.played) == 2  # not tried again by itself
    mv.opened()  # the page opened again
    assert mv.played[-1][0] == PICTURE and mv.props['mv.note'] == multiview.STARTING


def test_a_late_picture_clears_the_note(mv):
    mv.opened()
    mv.ours['at'] -= multiview.START_LONG
    mv.keep_picture()
    mv.av_started(PICTURE)
    assert 'mv.note' not in mv.props and mv.props['mv.live'] == '1'


def test_a_picture_that_keeps_stopping_says_so(mv):
    mv.opened()
    for _ in range(multiview.TRIES):
        mv.av_started(PICTURE)
        mv.stopped()
        mv.tries[-1] -= multiview.RETRY
        mv.keep_picture()
    assert mv.props['mv.note'] == multiview.NO_PICTURE and mv.ours is None
    mv.choose(layout='grid')  # another choice: its picture is tried
    mv.keep_picture()
    assert mv.ours['kind'] == 'picture' and mv.props['mv.note'] == multiview.STARTING


# ----- the long-press menu -----

@pytest.mark.parametrize('resume, first', [(754, ['play_resume', 'play_start', 'dismiss']), (0, ['play_start', 'dismiss'])])
def test_continue_watchings_menu_opens_on_play(monkeypatch, resume, first):
    shown = []
    monkeypatch.setattr(options, 'resume_point', lambda kind, dbid: resume)
    monkeypatch.setattr(options, 'publish', lambda values, keys, labels=None, *a: shown.append((keys, labels)))
    monkeypatch.setattr(options, 'library_header', lambda kind, dbid: {'title': 'Heat'})
    monkeypatch.setattr(kodi, 'string', lambda number: 'Resume from %s' if number == 30278 else 'string %d' % number)
    monkeypatch.setattr(kodi, 'log', lambda message: None)
    from resources.lib.silokodi import serviceclient
    monkeypatch.setattr(serviceclient, 'ask_service', lambda path, **asked: {'content_id': 'movie-1'})
    assert options.open_silo('movie', '7', False, True)
    keys, labels = shown[0]
    assert keys[:len(first)] == first
    assert labels == ({'play_resume': 'Resume from 00:12:34'} if resume else {'play_start': 'string 30194'})


def test_every_action_in_a_panel_has_its_own_picture():
    keys = options.silo_actions(True, False, False, False)
    assert len({options.ICONS[key] for key in keys}) == len(keys)


def test_new_strings_are_in_the_language_file():
    text = (Path(__file__).parent.parent / 'resources/language/resource.language.en_gb/strings.po').read_text('utf-8')
    for number in (30354, highlights.NO_ANSWER):
        assert '"#%d"' % number in text


