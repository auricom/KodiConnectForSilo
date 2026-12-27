# -*- coding: utf-8 -*-
"""Catch me up: a match's goals so far, then the channel being watched, live (catchmeup.py)."""
import json

import pytest

from resources.lib.silokodi import catchmeup, highlights, moments, multiview, options, service, tvrows
from test_goals_reel import FakeService, ListItem, PlayList

SERVER = 'http://playlist.example:8097'
EVENT = '401000001'
WATCHED, ARCHIVED = 12, 34  # the channel being watched, which keeps no catch-up; the one whose catch-up has the goals


def goal(n, status='ready'):
    at = 1798380000 + 600 * n
    return {'at': at, 'minute': "%d'" % (10 * n), 'text': ('Early', 'Later', 'Last')[n - 1], 'side': 'home', 'score': '%d-0' % n,
            'url': '/catchmeup/%s-%d.ts' % (EVENT, at), 'seconds': 45, 'status': status}


def answer(*goals, **more):
    return dict({'event': EVENT, 'title': 'Northtown v Southport City', 'state': 'in', 'soon': 0, 'channel': 'League Channel',
                 'goals': list(goals)}, **more)


@pytest.fixture
def kodi(monkeypatch):
    """Kodi as Catch me up sees it: its queue, properties, what plays, and what's asked of it."""
    import xbmc
    import xbmcgui

    class Kodi(object):
        def __init__(self):
            self.props, self.queue, self.played, self.told, self.ran, self.live = {}, PlayList(1), [], [], [], []
            self.playing, self.window = 'pvr://channels/tv/All/12.pvr', False
    fake = Kodi()

    def run(builtin):
        fake.ran.append(builtin)
        if builtin == 'ActivateWindow(1177)':
            fake.window = True
        elif builtin == 'Dialog.Close(1177)':
            fake.window = False
    monkeypatch.setattr(xbmcgui, 'ListItem', ListItem, raising=False)
    monkeypatch.setattr(xbmc, 'PLAYLIST_VIDEO', 1, raising=False)
    monkeypatch.setattr(xbmc, 'PlayList', lambda kind: fake.queue, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', run, raising=False)
    monkeypatch.setattr(xbmc, 'getInfoLabel', lambda label: fake.playing, raising=False)
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda condition: fake.window, raising=False)
    monkeypatch.setattr(xbmc, 'Player', lambda: type('Player', (), {'play': lambda self, item: fake.played.append(item)})(),
                        raising=False)
    monkeypatch.setattr(catchmeup.kodi, 'get_property', lambda key: fake.props.get(key, ''))
    monkeypatch.setattr(catchmeup.kodi, 'set_property', fake.props.__setitem__)
    monkeypatch.setattr(catchmeup.kodi, 'clear_property', lambda key: fake.props.pop(key, None))
    monkeypatch.setattr(catchmeup.kodi, 'notify', lambda message, *more: fake.told.append(message))
    monkeypatch.setattr(catchmeup.kodi, 'string', lambda n: {
        30316: 'Goal %d of %d', 30343: 'Catching you up, goal %d of %d', 30348: '%d goals'}.get(n, str(n)))
    monkeypatch.setattr(moments, 'play_live', fake.live.append)
    monkeypatch.setattr(moments, 'wait', lambda seconds, done: any(done() for _ in range(5)))
    return fake


def asks(monkeypatch, *answers):
    """The server's answers in turn, the last again and again; what was asked."""
    asked, left = [], list(answers)

    def ask(server, event_id, after=0, look=False, timeout=0):
        asked.append((event_id, after, look))
        return left.pop(0) if len(left) > 1 else left[0]
    monkeypatch.setattr(catchmeup, 'ask', ask)
    return asked


def plays(kodi, player, address):
    """Kodi starts playing an address."""
    kodi.playing = address
    kodi.queue.position = next((n for n, (one, _) in enumerate(kodi.queue.items) if one == address), -1)
    player.isPlaying = lambda: bool(kodi.playing)
    player.getPlayingFile = lambda: kodi.playing
    catchmeup.started(address, player.service.later)


def test_the_goals_wait_for_the_first_then_play(monkeypatch, kodi):
    asked = asks(monkeypatch, answer(goal(1, 'cutting'), goal(2, 'cutting')), answer(goal(1, 'cutting'), goal(2, 'cutting')),
                 answer(goal(1), goal(2, 'cutting')))
    assert catchmeup.start(EVENT, WATCHED, SERVER) is True
    assert asked == [(EVENT, 0, False), (EVENT, 0, True), (EVENT, 0, True)]  # asked for once, then only looked at
    assert [address for address, _ in kodi.queue.items] == [SERVER + goal(n)['url'] for n in (1, 2)]
    assert kodi.queue.items[1][1].tag.values['title'] == "Goal 2 of 2: 20' Later"
    assert kodi.played == [kodi.queue] and kodi.told == ['30342']
    assert kodi.ran[0] == 'Dialog.Close(notification)'  # the notice goes as the goal's own line comes
    assert kodi.props[highlights.REEL_BACK] == str(WATCHED)


def test_a_goal_cut_already_plays_without_a_notice(monkeypatch, kodi):
    """The notice was still up when the goal's line came: two at once."""
    asked = asks(monkeypatch, answer(goal(1), goal(2, 'cutting')))
    assert catchmeup.start(EVENT, WATCHED, SERVER) is True
    assert asked == [(EVENT, 0, False)]
    assert kodi.played == [kodi.queue] and kodi.told == []
    assert 'Dialog.Close(notification)' not in kodi.ran  # another's is left alone


def test_a_match_on_a_channel_without_catch_up_goes_back_to_that_channel(monkeypatch, kodi):
    """The goals come from another channel's catch-up; live again is the channel that was being watched."""
    props = kodi.props
    asks(monkeypatch, answer(goal(1)))
    monkeypatch.setattr(multiview, 'server_address', lambda: SERVER)
    monkeypatch.setattr(tvrows, 'playing_channel', lambda: WATCHED)
    found = {'event': EVENT, 'kick_off': 1, 'goals': [goal(1)]}
    target = {'channel': 'Main Channel', 'channelid': WATCHED, 'when': 'now', 'title': 'Northtown v Southport City',
              'showing': {'channelid': ARCHIVED, 'name': 'League Channel', 'start': 1}, 'simulcast': True,
              'back': catchmeup.back_channel(WATCHED, found), 'moments': options.moment_target(found)}
    props.update({'opt.target': json.dumps(target), 'opt.1.key': 'catch_up'})
    options.run('1')
    player = service.Player(FakeService())
    plays(kodi, player, SERVER + goal(1)['url'])
    kodi.playing, kodi.queue.position = '', -1  # the last goal ended
    player.reel_after(True)
    assert kodi.live == [str(WATCHED)]
    assert highlights.REEL_BACK not in props and catchmeup.STATE not in props and kodi.queue.size() == 0
    assert not kodi.window


def test_the_channel_playing_the_match_is_the_one_to_go_back_to(monkeypatch):
    """The panel opened on another channel's card of the same match, while watching it."""
    asked = []

    def jsonrpc(method, **params):
        asked.append(params['channelid'])
        return {'channeldetails': {'broadcastnow': {'title': 'the match' if params['channelid'] == WATCHED else 'a film'}}}
    monkeypatch.setattr(catchmeup.kodi, 'jsonrpc', jsonrpc)
    monkeypatch.setattr(moments, 'shows_match', lambda programme, found: programme.get('title') == 'the match')
    for playing, back in ((WATCHED, WATCHED), (56, ARCHIVED), (None, ARCHIVED), (ARCHIVED, ARCHIVED)):
        monkeypatch.setattr(tvrows, 'playing_channel', lambda: playing)
        assert catchmeup.back_channel(ARCHIVED, {}) == back
    assert asked == [WATCHED, 56]


@pytest.mark.parametrize('answers, told', [
    ([None], '30346'),  # no answer
    ([answer(error='catchup')], '30346'),
    ([answer(soon=1)], '30344'),  # too new
    ([answer(goal(1, 'cutting')), answer(goal(1, 'failed'), error='busy')], '30345'),
    ([answer(goal(1, 'cutting')), answer(goal(1, 'failed'))], '30346'),
    ([answer(goal(1, 'cutting'))], '30346'),  # never cut
])
def test_whats_on_stays_on_when_there_are_none(monkeypatch, kodi, answers, told):
    asks(monkeypatch, *answers)
    assert catchmeup.start(EVENT, WATCHED, SERVER) is False
    assert kodi.told[-1] == told and kodi.played == [] and highlights.REEL_BACK not in kodi.props
    assert catchmeup.STATE not in kodi.props


def test_a_goal_that_failed_is_left_out(monkeypatch, kodi):
    asks(monkeypatch, answer(goal(1, 'failed'), goal(2)))
    assert catchmeup.start(EVENT, WATCHED, SERVER) is True
    assert [address for address, _ in kodi.queue.items] == [SERVER + goal(2)['url']]


def test_something_else_started_meanwhile_is_left_alone(monkeypatch, kodi):
    def ask(server, event_id, after=0, look=False, timeout=0):
        if look:
            kodi.playing = 'plugin://plugin.video.example/?id=1'
        return answer(goal(1, 'ready' if look else 'cutting'))
    monkeypatch.setattr(catchmeup, 'ask', ask)
    assert catchmeup.start(EVENT, WATCHED, SERVER) is False
    assert kodi.played == []


def test_asked_for_again_the_later_one_plays(monkeypatch, kodi):
    def ask(server, event_id, after=0, look=False, timeout=0):
        if look:
            kodi.props[catchmeup.STARTING] = 'a later one'
        return answer(goal(1, 'cutting'))
    monkeypatch.setattr(catchmeup, 'ask', ask)
    assert catchmeup.start(EVENT, WATCHED, SERVER) is False
    assert kodi.played == [] and kodi.props[catchmeup.STARTING] == 'a later one' and kodi.told == ['30342']


@pytest.fixture
def playing(monkeypatch, kodi):
    """Two goals, the first playing: (Kodi, the service's Player)."""
    asks(monkeypatch, answer(goal(1), goal(2)))
    catchmeup.start(EVENT, WATCHED, SERVER)
    player = service.Player(FakeService())
    plays(kodi, player, SERVER + goal(1)['url'])
    return kodi, player


def line(kodi):
    return [kodi.props.get('cmu.' + key, '') for key in ('title', 'line', 'n', 'count', 'last', 'show')]


def test_the_line_over_each_goal(playing):
    kodi, player = playing
    assert line(kodi) == ['Catching you up, goal 1 of 2', u"10' Early  ·  1 – 0", '1', '2', '', '1']
    assert kodi.window
    (delay, hide, args), = player.service.timers  # not the last: nothing more to look for
    assert delay == catchmeup.SHOWN
    hide(*args)
    assert line(kodi)[-1] == ''  # read: the picture's clear as the goal goes in
    plays(kodi, player, SERVER + goal(2)['url'])
    assert line(kodi) == ['Catching you up, goal 2 of 2', u"20' Later  ·  2 – 0", '2', '2', '1', '1']
    hide(*args)
    assert line(kodi)[-1] == '1'  # the first's timer doesn't hide the second's
    assert kodi.ran.count('ActivateWindow(1177)') == 1


def test_one_scored_while_catching_up_joins_the_queue(monkeypatch, playing):
    kodi, player = playing
    plays(kodi, player, SERVER + goal(2)['url'])
    delay, look, args = player.service.timers[-1]
    assert delay == catchmeup.LAST_LOOK
    asked = asks(monkeypatch, answer(goal(3, 'cutting')))
    look(*args)
    assert asked == [(EVENT, goal(2)['at'] + catchmeup.SAME_GOAL, False)]
    assert kodi.queue.items[-1][0] == SERVER + goal(3)['url'] and kodi.queue.size() == 3
    assert line(kodi)[:5] == ['Catching you up, goal 2 of 3', u"20' Later  ·  2 – 0", '2', '3', '']
    look(*args)
    assert kodi.queue.size() == 3  # once


def test_none_scored_since(monkeypatch, playing):
    kodi, player = playing
    plays(kodi, player, SERVER + goal(2)['url'])
    for reply in (None, answer(), answer(goal(3, 'failed'))):
        asks(monkeypatch, reply)
        catchmeup.look_again(goal(2)['at'])
    assert kodi.queue.size() == 2 and line(kodi)[4] == '1'


def test_the_keys(playing):
    kodi, player = playing
    catchmeup.press('next')
    assert kodi.ran[-1] == 'PlayerControl(Next)' and kodi.live == []
    plays(kodi, player, SERVER + goal(2)['url'])
    catchmeup.press('next')  # after the last: live
    assert kodi.live == [str(WATCHED)] and not kodi.window
    assert catchmeup.STATE not in kodi.props and highlights.REEL_BACK not in kodi.props  # the Player goes nowhere


def test_ok_goes_live_at_once(playing):
    kodi, player = playing
    catchmeup.press('live')
    assert kodi.live == [str(WATCHED)] and not kodi.window
    kodi.playing = 'pvr://channels/tv/All/12.pvr'
    player.reel_after(False)
    assert kodi.queue.size() == 0 and kodi.live == [str(WATCHED)]  # once


def test_a_goal_still_being_cut_is_waited_for(playing):
    kodi, player = playing
    player.service.timers[:] = []
    kodi.playing, kodi.queue.position = '', 1  # the first ended; Kodi is opening the second
    player.reel_after(True)
    (delay, again, args), = player.service.timers
    assert (delay, args) == (highlights.REEL_WAIT, (True, 1)) and kodi.live == [] and catchmeup.STATE in kodi.props
    player.service.timers[:] = []
    player.reel_after(True, service.REEL_LOOKS)  # long enough: live
    assert kodi.live == [str(WATCHED)] and player.service.timers == []


def test_a_goal_that_will_not_play_goes_on(monkeypatch, playing):
    kodi, player = playing
    for name in ('cameras', 'multiview'):
        setattr(player.service, name, type('Quiet', (), {'stopped': lambda self, failed=False: None})())
    player.service.recents_stopped = lambda ended=False: None
    monkeypatch.setattr(player, '_ended', lambda: None)
    player.service.timers[:] = []
    player.onPlayBackError()
    assert kodi.props[highlights.REEL_BACK] == str(WATCHED)
    (delay, after, args), = player.service.timers
    assert args == (True,)
    kodi.playing, kodi.queue.position = '', -1
    after(*args)
    assert kodi.live == [str(WATCHED)]


def test_stopped_stays_stopped(playing):
    kodi, player = playing
    kodi.playing, kodi.queue.position = '', -1
    player.reel_after(False)
    assert kodi.live == [] and not kodi.window and catchmeup.STATE not in kodi.props and kodi.queue.size() == 0


def test_something_else_playing_takes_the_line_away(playing):
    kodi, player = playing
    catchmeup.started('http://silo.example/film.mkv', player.service.later)
    assert catchmeup.STATE not in kodi.props and not kodi.window


def test_nothing_happens_for_anything_else_that_plays(kodi):
    catchmeup.started('http://silo.example/film.mkv', None)
    assert kodi.ran == [] and kodi.props == {}


class Reply(object):
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return json.loads(self.body)


def test_what_the_server_is_asked(monkeypatch):
    import requests
    asked, replies = [], [Reply(json.dumps(answer(goal(1), {'at': 5}, 'junk')))]
    monkeypatch.setattr(requests, 'get', lambda url, params, timeout: asked.append((url, params, timeout)) or replies[0])
    assert [g['text'] for g in catchmeup.ask(SERVER, EVENT)['goals']] == ['Early']
    catchmeup.ask(SERVER, EVENT, after=1798380030.0)
    assert catchmeup.offered(EVENT, SERVER) == 1
    assert asked == [(SERVER + '/catchmeup.json', {'event': EVENT}, catchmeup.TIMEOUT),
                     (SERVER + '/catchmeup.json', {'event': EVENT, 'after': 1798380030}, catchmeup.TIMEOUT),
                     (SERVER + '/catchmeup.json', {'event': EVENT, 'look': 1}, catchmeup.OFFER_TIMEOUT)]
    for reply in (Reply('nope', 404), Reply('nope'), Reply('[]')):  # an older server, say
        replies[0] = reply
        assert catchmeup.ask(SERVER, EVENT) is None and catchmeup.offered(EVENT, SERVER) == 0
    assert catchmeup.offered(EVENT, '') == 0 and catchmeup.offered('', SERVER) == 0  # no server, no match


def test_it_is_the_panels_first_action():
    found = {'kick_off': 1, 'second_half': 0, 'goals': [goal(1)]}
    assert options.actions('now', True, True, False, False, False, found, catch_up=True)[:3] == ['catch_up', 'kick_off', 'goals']
    assert 'catch_up' not in options.actions('now', True, True, False, False, False, found)
    assert 'catch_up' not in options.actions('past', True, True, False, False, False, found, catch_up=True)


def test_it_takes_a_row_that_fits(kodi):
    keys = options.actions('now', True, True, False, False, True, {'kick_off': 1, 'second_half': 1, 'goals': [goal(1)]},
                           multiview=True, catch_up=True)
    assert keys == ['catch_up', 'kick_off', 'second_half', 'goals', 'from_start', 'live', 'multiview', 'remove_recent']
    assert len(keys) <= options.SLOTS
    assert (catchmeup.goals_text(3), catchmeup.goals_text(1)) == ('3 goals', '30347')
    options.publish_slots(['catch_up'], label2s={'catch_up': '3 goals'})
    assert (kodi.props['opt.1.label'], kodi.props['opt.1.label2'], kodi.props['opt.1.icon']) == (
        '30341', '3 goals', 'silo/goal_net.png')


@pytest.mark.parametrize('can_play, title_end, wanted', [
    (2, 3600, ['catch_up', 'kick_off', 'goals']),  # under way: the server can cut two of its goals
    (0, 3600, ['kick_off', 'goals', 'from_start']),  # it can't, or there's no server
    (2, -60, ['kick_off', 'goals', ''])])  # over
def test_the_panel_offers_it_for_a_match_under_way(monkeypatch, kodi, can_play, title_end, wanted):
    from resources.lib.silokodi import banner, iplayer
    now = 1798383600
    main = {'channelid': WATCHED, 'label': 'Main Channel', 'hasarchive': False}
    found = {'event': EVENT, 'kick_off': now - 3600, 'second_half': 0, 'goals': [goal(1), goal(2)]}
    asked = []
    monkeypatch.setattr(banner, 'shown_channel', lambda name: main)
    monkeypatch.setattr(banner, 'broadcasts', lambda channel, now=None: [
        {'start': now - 7200, 'end': now + title_end, 'title': 'Northtown v Southport City', 'broadcastid': 5}])
    monkeypatch.setattr(iplayer, 'on_iplayer', lambda name: False)
    monkeypatch.setattr(tvrows, 'load_reminders', lambda: {})
    monkeypatch.setattr(tvrows, 'playing_channel', lambda: WATCHED)
    monkeypatch.setattr(moments, 'for_programme', lambda *args: (found, {
        'channelid': ARCHIVED, 'name': 'League Channel', 'start': now - 7200}))
    monkeypatch.setattr(options, 'home_tint', lambda: '')
    monkeypatch.setattr(catchmeup, 'offered', lambda event_id: asked.append(event_id) or can_play)
    assert options.open_for('Main Channel', start=now - 7200, now=now)
    assert [kodi.props['opt.%d.key' % n] for n in (1, 2, 3)] == wanted
    assert asked == ([] if title_end < 0 else [EVENT])  # one that's over isn't asked about
    target = json.loads(kodi.props['opt.target'])
    assert target['back'] == (WATCHED if wanted[0] == 'catch_up' else '')
    if wanted[0] == 'catch_up':
        assert kodi.props['opt.1.label2'] == '2 goals'
