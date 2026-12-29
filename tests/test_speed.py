# -*- coding: utf-8 -*-
"""What no longer waits: a card's menu for Silo, a match's page and the
Sports page for ESPN, the TV page for iPlayer, the library for its next
whole sync while changes arrive as they're made. And the sign that
something is on its way, for what still does."""
import threading
import time

import pytest

from resources.lib.silokodi import cameras, iplayer, kodi, matchcentre, multiview, options, plugin, serviceclient
from resources.lib.silokodi import service as service_module
from resources.lib.silokodi import sportshub, tvrows
from tests.test_fix_service import tv_cards_service
from tests.test_service import ticking_service


@pytest.fixture
def props(monkeypatch):
    values = {}
    monkeypatch.setattr(kodi, 'set_property', values.__setitem__)
    monkeypatch.setattr(kodi, 'get_property', lambda key: values.get(key, ''))
    monkeypatch.setattr(kodi, 'clear_property', lambda key: values.pop(key, None))
    return values


@pytest.fixture
def ran(monkeypatch):
    done = []
    import xbmc
    monkeypatch.setattr(xbmc, 'executebuiltin', done.append)
    monkeypatch.setattr(kodi, 'background', lambda name, target, *args: done.append((name, target, args)))
    return done


# ----- a card's menu -----

def menu(monkeypatch, props, ran, said, during=None):
    """Open a film's menu; what the panel showed as it opened."""
    shown = {}

    def ask(path, **query):
        if query.get('quick'):
            return {'content_id': 'movie-1'}
        shown.update(props, opened=list(ran))
        if during:
            during()
        return said
    monkeypatch.setattr(serviceclient, 'ask_service', ask)
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, **params: {'moviedetails': {'title': 'Heat', 'art': {}}})
    assert options.open_silo('movie', '7', False, False)
    return shown


def test_a_cards_menu_opens_before_silo_answers_and_is_filled_in(monkeypatch, props, ran):
    shown = menu(monkeypatch, props, ran, {'content_id': 'movie-1', 'watchlist': True, 'rating': 8, 'not_interested': True})
    assert shown['opened'] == ['ActivateWindow(%d)' % options.WINDOW] and shown['opt.title'] == 'Heat'
    assert [shown['opt.%d.key' % n] for n in range(1, 5)] == ['watchlist_add', 'rate', 'silo_watched', 'not_interested']
    assert [props['opt.%d.key' % n] for n in range(1, 5)] == ['watchlist_remove', 'rate', 'silo_watched', 'interested']
    assert '"rating": 8' in props['opt.target'] and '"content_id": "movie-1"' in shown['opt.target']


def test_silos_answer_leaves_another_titles_menu_alone(monkeypatch, props, ran):
    menu(monkeypatch, props, ran, {'content_id': 'movie-1', 'watchlist': True}, lambda: props.update({'opt.target': 'other'}))
    assert props['opt.target'] == 'other' and props['opt.1.key'] == 'watchlist_add'


def test_a_menu_stays_open_when_silo_doesnt_answer(monkeypatch, props, ran):
    noted = []
    monkeypatch.setattr(kodi, 'notify', noted.append)
    menu(monkeypatch, props, ran, {'error': 'Silo is slow'})
    assert props['opt.1.key'] == 'watchlist_add' and noted == []


# ----- a match's page -----

@pytest.fixture
def espn(monkeypatch):
    """ESPN's matches ({id: state}) and what was asked of it."""
    states, asked = {}, []

    def fetch(url, **params):
        asked.append(params['event'])
        return {'header': {'id': params['event']}, 'boxscore': 'big'} if params['event'] in states else None
    monkeypatch.setattr(sportshub, 'fetch', fetch)
    monkeypatch.setattr(matchcentre, 'summary_values', lambda answer: {
        'state': states[answer['header']['id']], 'kickoff': str(int(time.time()) + 3600), 'venue': 'Park ' + answer['header']['id']})
    monkeypatch.setattr(matchcentre, 'fpl_news', lambda: None)
    monkeypatch.setattr(matchcentre, 'news_values', lambda news, sides: {})
    monkeypatch.setattr(matchcentre, 'offer_goals', lambda: None)
    monkeypatch.setattr(matchcentre, 'offer_highlights', lambda answer: None)
    monkeypatch.setattr(matchcentre, 'KEPT', type(matchcentre.KEPT)())
    return states, asked


def test_a_match_asked_for_ahead_opens_at_once_and_catches_up_after(props, ran, espn):
    states, asked = espn
    states.update({'1': 'pre', '2': 'post'})
    matchcentre.prepare(['1', '2', '3', ''])  # the third isn't ESPN's
    assert asked == ['1', '2', '3'] and matchcentre.KEPT['1']['answer'] == {'header': {'id': '1'}}
    matchcentre.prepare(['1', '2'])
    assert asked == ['1', '2', '3']  # ready: not again
    del asked[:]
    matchcentre.open_match('1')
    assert asked == [] and props['mc.venue'] == 'Park 1'
    assert ran == ['ActivateWindow(1187)', ('match-centre', matchcentre.publish, ('1',))]


def test_a_match_thats_on_or_has_kicked_off_since_is_asked_for_first(props, ran, espn):
    states, asked = espn
    states.update({'1': 'in', '2': 'pre'})
    matchcentre.prepare(['1', '2'])
    assert matchcentre.ready('1') is None and matchcentre.ready('2')
    assert matchcentre.ready('2', now=time.time() + 7200) is None
    del asked[:]
    matchcentre.open_match('1')
    assert asked == ['1'] and ran == ['ActivateWindow(1187)']


def test_only_the_last_matches_are_kept(props, espn):
    states, _ = espn
    states.update({str(n): 'post' for n in range(20)})
    matchcentre.prepare([str(n) for n in range(20)])
    assert list(matchcentre.KEPT) == [str(n) for n in range(20 - matchcentre.KEEP, 20)]


def test_a_slow_answer_isnt_drawn_over_the_match_opened_since(props, espn):
    espn[0].update({'1': 'post', '2': 'post'})
    props['mc.event'] = '2'
    assert matchcentre.publish('1') == {'header': {'id': '1'}} and 'mc.venue' not in props
    assert matchcentre.publish() == {'header': {'id': '2'}} and props['mc.venue'] == 'Park 2'


# ----- the Sports page -----

@pytest.fixture
def hub(monkeypatch, tmp_path):
    gathered = []
    monkeypatch.setattr(sportshub, 'publish', lambda online=True: gathered.append(online))
    monkeypatch.setattr(sportshub, 'SET_AT', [0.0])
    monkeypatch.setattr(kodi, 'profile_dir', lambda: str(tmp_path))
    monkeypatch.setattr(kodi, 'setting', lambda key: 'Rovers' if key == 'tv_teams' else '')
    return gathered


def test_the_sports_page_opens_on_values_set_lately(props, ran, hub):
    sportshub.open_hub(True)
    assert hub == [False] and ran[0] == 'ActivateWindow(%d)' % sportshub.PAGE  # none yet: what's kept, first
    assert ran[1] == ('sports-hub', sportshub.catch_up, (True,))
    props['hub.day.first'], sportshub.SET_AT[0] = '3', time.time() - 5
    del hub[:], ran[:]
    sportshub.open_hub(True)
    assert hub == [] and ran == ['ActivateWindow(%d)' % sportshub.PAGE, ('sports-hub', sportshub.catch_up, (False,))]


def test_values_from_a_while_ago_or_another_day_are_set_again(props, monkeypatch):
    noon = time.mktime((2026, 3, 4, 12, 0, 0, 0, 0, -1))
    midnight = time.mktime((2026, 3, 5, 0, 0, 0, 0, 0, -1))
    monkeypatch.setattr(sportshub, 'SET_AT', [noon])
    assert not sportshub.current(noon + 5)  # none set (a skin loaded afresh)
    props['hub.day.first'] = '3'
    assert sportshub.current(noon + 5) and not sportshub.current(noon + sportshub.OPEN_FRESH)
    sportshub.SET_AT[0] = midnight - 5
    assert not sportshub.current(midnight + 5)


def test_the_page_asks_for_a_team_first_when_it_has_none(props, ran, hub, monkeypatch):
    monkeypatch.setattr(kodi, 'setting', lambda key: '')
    assert sportshub.open_hub(True) == {'choose_team': True} and ran == []
    assert sportshub.open_hub(True, chosen=True) == {} and ran  # asked: opens without one too
    del ran[:]
    assert sportshub.open_hub() == {} and ran  # the panel is about no team


def test_the_first_matches_pages_are_asked_for_once_the_page_is_open(props, hub, monkeypatch):
    asked = []
    monkeypatch.setattr(matchcentre, 'prepare', asked.append)
    props.update({'hub.next.centre': matchcentre.centre_url('11', 'fx.1'), 'hub.fx.1.centre': matchcentre.centre_url('11', 'fx.1'),
                  'hub.fx.2.centre': matchcentre.centre_url('12', 'fx.2'), 'hub.result.1.centre': matchcentre.centre_url('10')})
    sportshub.catch_up()
    assert hub == [True] and asked == [['11', '12', '10']]


def test_the_plugin_leaves_both_pages_to_the_service(props, monkeypatch):
    asked, chose = [], []
    answers = [{'ok': True}, {'choose_team': True}, {'ok': True}]
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **query: asked.append((path, query)) or answers.pop(0))
    monkeypatch.setattr(sportshub, 'choose_team', lambda: chose.append(1))
    plugin.run(['plugin://x/', '-1', '?mode=match_centre&event=5&card=fx.2'])
    plugin.run(['plugin://x/', '-1', '?mode=sports_hub&full=1'])
    assert asked == [('command/match_centre', {'timeout': 20, 'event': '5', 'card': 'fx.2'}),
                     ('command/sports_hub', {'timeout': 20, 'full': '1'}),
                     ('command/sports_hub', {'timeout': 20, 'full': '1', 'chosen': '1'})]
    assert chose == [1] and 'working' not in props


# ----- the sign that something is on its way -----

def test_the_sign_is_up_while_the_service_is_asked(props, monkeypatch):
    seen = []
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **query: seen.append(props.get('working')) or {'error': 'slow'})
    monkeypatch.setattr(kodi, 'notify', lambda text: seen.append(props.get('working', 'gone')))
    plugin.person_page('p1', 'Al Pacino')
    assert seen[0] and seen[1] == 'gone'


def test_a_later_waits_sign_is_left_up(props):
    with serviceclient.working():
        props['working'] = 'another'
    assert props['working'] == 'another'


def test_the_sign_goes_when_what_was_asked_fails_with_an_error(props):
    with pytest.raises(ValueError):
        with serviceclient.working():
            raise ValueError('broken')
    assert 'working' not in props


@pytest.mark.parametrize('answer, stays', [({'url': 'http://media.example/1', 'title': 'Heat'}, True), ({'error': 'gone'}, False)])
def test_a_films_sign_stays_until_the_player_has_it(props, monkeypatch, answer, stays):
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **query: answer)
    monkeypatch.setattr(kodi, 'notify', lambda text: None)
    plugin.play(1, {'id': 'movie-1'}, False)
    assert bool(props.get('working')) == stays
    service_module.clear_working()
    assert 'working' not in props


def test_a_sign_left_on_goes_by_itself(props):
    for since, stays in ((time.time() - 5, True), (time.time() - 41, False), (time.time() + 500, False), ('junk', False)):
        props['working'] = str(since)
        service_module.clear_working(service_module.WORKING_MOST)
        assert ('working' in props) == stays, since


# ----- the whole library, less often -----

class Clock(object):
    now = 1800000000.0

    def time(self):
        return self.now


@pytest.fixture
def syncing(monkeypatch):
    """A service with live updates, just synced, and what it queues second by second."""
    monkeypatch.setattr(kodi, 'setting_int', lambda key: 60)
    clock, listener = Clock(), type('Listener', (), {'connected': True})()
    service, _ = ticking_service(listener=listener)
    queued = []
    service.enqueue = queued.append
    service.check_sync(clock.now)
    assert queued == ['sync']
    del queued[:]

    def run(seconds, step=30):
        for _ in range(int(seconds / step)):
            clock.now += step
            service.check_sync(clock.now)
        found, queued[:] = list(queued), []
        return found
    return service, listener, clock, run


def test_with_live_updates_only_homes_rows_are_asked_for_each_hour(syncing):
    service, _, _, run = syncing
    assert run(3 * 3600) == ['layout'] * 3
    service.playing = lambda: True
    assert run(3600) == []  # not during a film...
    service.playing = lambda: False
    assert run(60) == ['layout']  # ...but as it ends
    assert run(9 * 3600).count('sync') == 1  # twice a day


def test_without_them_it_syncs_each_hour(syncing):
    _, listener, _, run = syncing
    listener.connected = False
    assert run(3 * 3600) == ['sync'] * 3


def test_a_gap_in_them_brings_the_hourly_sync_back_until_it_has_run(syncing):
    _, listener, _, run = syncing
    run(1200)
    listener.connected = False
    run(120)
    listener.connected = True
    assert run(3600) == ['sync']  # an hour after the last, not at once
    assert run(3600) == ['layout']


def test_their_connection_starting_afresh_is_no_gap(syncing):
    _, listener, _, run = syncing
    for _ in range(12):
        listener.connected = False
        assert run(5, step=5) == []
        listener.connected = True
        assert 'sync' not in run(300)


def test_kodi_asleep_is_a_gap(syncing):
    service, _, clock, run = syncing
    clock.now += 5 * 3600  # no tick meanwhile, and the connection still looks up
    service.check_sync(clock.now)
    assert run(0) == ['sync']


def test_a_sync_that_failed_is_tried_again_in_an_hour(syncing, monkeypatch):
    service, _, clock, run = syncing
    monkeypatch.setattr(service_module, 'time', clock)
    monkeypatch.setattr(service_module, 'sync_failure_notice', lambda state, error, now: (None, False))
    service.db = type('Db', (), {'meta': lambda self, key: None, 'set_meta': lambda self, key, value: None})()
    service.sync_failed('sync', ValueError('Silo went away'))
    assert 'sync' in run(3600 + 60)


# ----- the TV page and iPlayer -----

IPLAYER_ROW = 1 + [key for key, _ in tvrows.ROWS].index('iplayer_popular')


def test_the_tv_page_doesnt_wait_for_iplayer(monkeypatch, tmp_path):
    service, _ = tv_cards_service(monkeypatch, tmp_path, {})
    old = 'silo.tv.%d.1.label' % IPLAYER_ROW
    service.home_cards = {old: 'Yesterday'}
    answered, published = threading.Event(), []

    def rows(teams, mentions):
        answered.wait(5)
        return {'iplayer_popular': [{'label': 'Today'}]}
    monkeypatch.setattr(iplayer, 'rows', rows)
    monkeypatch.setattr(service_module, 'IPLAYER_WAIT', 0.01)
    publish = service.publish_tv_rows

    def watched(cards, titles, keep=''):
        changed = publish(cards, titles, keep)
        published.append((service.home_cards['silo.tv.1.1.label'], service.home_cards[old]))
        answered.set()
        return changed
    service.publish_tv_rows = watched
    service.publish_tv_cards()
    channel = service.home_cards['silo.tv.1.1.label']
    assert channel and published == [(channel, 'Yesterday'), (channel, 'Today')]
    assert not service.tv_publishing


def test_iplayers_rows_stay_when_it_fails_and_go_with_its_add_on(monkeypatch, tmp_path):
    service, _ = tv_cards_service(monkeypatch, tmp_path, {})
    old = 'silo.tv.%d.1.label' % IPLAYER_ROW
    service.home_cards = {old: 'Yesterday'}
    monkeypatch.setattr(kodi, 'log_warning', lambda message: None)
    monkeypatch.setattr(iplayer, 'rows', lambda teams, mentions: (_ for _ in ()).throw(ValueError('no answer')))
    service.publish_tv_cards()
    assert service.home_cards[old] == 'Yesterday'
    monkeypatch.setattr(iplayer, 'rows', lambda teams, mentions: {})
    service.publish_tv_cards()
    assert not service.home_cards.get(old)


# ----- looks for pages there is no server for -----

class Looks(object):
    """A monitor that notes how long each look's wait is, and ends after one."""
    def __init__(self):
        self.waits = []

    def abortRequested(self):
        return False

    def waitForAbort(self, seconds):
        self.waits.append(seconds)
        return True


@pytest.mark.parametrize('module, name', [(cameras, 'Cameras'), (multiview, 'Multiview')])
def test_without_a_server_a_pages_looks_are_seldom(monkeypatch, props, module, name):
    for address, wait in (('', module.IDLE_LOOK), ('http://server.example', module.LOOK_EVERY)):
        page = object.__new__(getattr(module, name))
        page.monitor, page.ours, page.door_fetching, page.door, page.panel_until = Looks(), None, False, None, 0
        page.checked = time.time()
        page.stray_grid = page.stray_picture = lambda: None
        monkeypatch.setattr(module, 'server_address', lambda: address)
        props['mv.on'] = '1' if address else ''
        page.watch()
        assert page.monitor.waits == [wait]
