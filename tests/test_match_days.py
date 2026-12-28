# -*- coding: utf-8 -*-
"""The Sports page's Matches tab (sportshub.match_days and what fills it), the
live hero's club colours (toned) and the page's Menu key (page_menu)."""
import calendar
import datetime

import pytest

from resources.lib.silokodi import sportshub

SAT = calendar.timegm((2026, 12, 26, 15, 0, 0))
DAY = 86400


def team(team_id, name, short=''):
    return {'id': team_id, 'displayName': name, 'shortDisplayName': short or name,
            'logo': 'https://a.espncdn.com/i/teamlogos/soccer/500/%s.png' % team_id}


def board_goal(minute, name, team_id='1', **more):
    return dict({'clock': {'displayValue': minute}, 'team': {'id': team_id}, 'scoringPlay': True,
                 'athletesInvolved': [{'shortName': name}]}, **more)


def event(n, start, home, away, state='pre', score=('0', '0'), clock="0'", name='', details=(), detail='FT',
          completed=None):
    return {'id': str(n), 'date': datetime.datetime.fromtimestamp(start, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'),
            'competitions': [{
                'status': {'displayClock': clock, 'type': {
                    'state': state, 'name': name, 'shortDetail': detail,
                    'completed': state == 'post' if completed is None else completed}},
                'details': list(details),
                'competitors': [{'homeAway': 'home', 'score': score[0], 'team': home},
                                {'homeAway': 'away', 'score': score[1], 'team': away}]}]}


EVERTON, CITY = team('368', 'Everton'), team('382', 'Manchester City', 'Man City')
FULHAM, BRIGHTON = team('370', 'Fulham'), team('331', 'Brighton & Hove Albion', 'Brighton')
VILLA, LEEDS = team('362', 'Aston Villa'), team('357', 'Leeds United', 'Leeds')


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(sportshub.kodi, 'clock', lambda at: datetime.datetime.fromtimestamp(at).strftime('%H:%M'))


class Asked(sportshub.Store):
    """A store answering from {dates: scoreboard}, noting what was asked."""
    def __init__(self, boards, now, data=None):
        self.path, self.now, self.online, self.changed = '', now, True, False
        self.data, self.boards, self.asked = data if data is not None else {}, boards, []
        self.get = self.ask

    def ask(self, url, **params):
        assert url.endswith('/soccer/eng.1/scoreboard')
        self.asked.append(params['dates'])
        return {'events': self.boards.get(params['dates'], [])}


def a_match(n, start, state='pre', home='H', away='A', **more):
    side = lambda name, i: {'id': i, 'name': name, 'words': [name.lower()], 'badge': name + '.png', 'goals': '0'}  # noqa: E731
    return dict({'id': str(n), 'start': start, 'state': state, 'clock': '', 'played': state == 'post', 'scorers': '',
                 'home': side(home, '1'), 'away': side(away, '2')}, **more)


def test_a_scoreboard_becomes_matches():
    found = sportshub.league_matches({'events': [
        event(1, SAT, FULHAM, BRIGHTON, 'in', ('0', '3'), "63'", details=[
            board_goal("6'", 'J. Hinshelwood'), board_goal("45'+2'", 'João Pedro', penaltyKick=True),
            board_goal("50'", 'J. Hinshelwood'), dict(board_goal("55'", 'A. Booked'), scoringPlay=False)]),
        event(2, SAT, VILLA, LEEDS, 'post', ('2', '0'), details=[board_goal("28'", 'I. Gruev', ownGoal=True)]),
        event(3, SAT, EVERTON, CITY, 'post', detail='Postponed', completed=False),
        {'id': '4', 'date': '2026-12-26T15:00Z', 'competitions': [{'competitors': []}]}]})  # no sides: left out
    live, over, off = found
    assert (live['id'], live['start'], live['state'], live['clock']) == ('1', SAT, 'in', "63'")
    assert live['scorers'] == "Hinshelwood 6', 50'  ·  João Pedro 45+2' pen"
    assert (live['away']['name'], live['away']['goals']) == ('Brighton', '3') and 'brighton' in live['away']['words']
    assert (over['played'], over['clock'], over['scorers']) == (True, 'FT', "Gruev 28' og")
    assert (off['played'], off['clock'], off['state']) == (False, 'Postponed', 'post')


def test_the_day_a_match_is_under_way_is_asked_for_by_itself():
    month = [event(1, SAT, FULHAM, BRIGHTON), event(2, SAT + 5 * 3600, EVERTON, CITY),
             event(3, SAT - DAY, VILLA, LEEDS, 'post', ('2', '0'))]
    month += [event(10 + n, SAT + n * DAY, VILLA, LEEDS) for n in (-2, 1, 2, 3, 4, 5)]
    today = [event(1, SAT, FULHAM, BRIGHTON, 'in', ('0', '1'), "20'"), event(2, SAT + 5 * 3600, EVERTON, CITY)]
    store = Asked({'202612': month, '20261226': today}, SAT - 60)
    found = sportshub.with_scores(store, 'eng.1', sportshub.months_of(store, 'eng.1', SAT - 60), SAT - 60)
    assert store.asked == ['202612'] and {m['state'] for m in found if m['id'] == '1'} == {'pre'}  # not kicked off
    store.now = SAT + 1200
    found = sportshub.with_scores(store, 'eng.1', sportshub.months_of(store, 'eng.1', store.now), store.now)
    assert store.asked == ['202612', '20261226']  # the month's kept; its day has a match on
    assert {m['id']: m['away']['goals'] for m in found}['1'] == '1' and len(found) == len(month)
    # Again only after SCORES_TTL; once its matches are over, no more than the month.
    sportshub.with_scores(store, 'eng.1', found, store.now + 10)
    assert len(store.asked) == 2
    store.boards['20261226'] = [event(1, SAT, FULHAM, BRIGHTON, 'post', ('0', '4'))]
    kept = [m for m in sportshub.months_of(store, 'eng.1', store.now)]
    store.now = SAT + 7200
    sportshub.with_scores(store, 'eng.1', kept, store.now)
    store.now += 600
    found = sportshub.with_scores(store, 'eng.1', kept, store.now)
    assert store.asked[2:].count('20261226') == 1 and found[0]['away']['goals'] == '4'
    # The next day its answer goes, and another page's under a name of its own stays.
    store.data['answers']['day.eng.1.20261226'] = {'at': 0, 'value': []}
    sportshub.with_scores(store, 'eng.1', [], store.now + DAY)
    assert sorted(store.data['answers']) == ['day.eng.1.20261226', 'month.eng.1.202612']


def test_a_months_edge_asks_the_next_one_too():
    now = calendar.timegm((2026, 12, 28, 14, 0, 0))
    december = [event(n, SAT + (n - 3) * DAY, VILLA, LEEDS, 'post') for n in (1, 2, 3)]
    january = [event(20 + n, now + (3 + n) * DAY, VILLA, LEEDS) for n in range(8)]
    store = Asked({'202612': december, '202701': january}, now)
    assert len(sportshub.months_of(store, 'eng.1', now)) == 11 and store.asked == ['202612', '202701']
    # At a month's start, the one before, for the days gone by; a month no longer used goes.
    store.now = calendar.timegm((2027, 1, 1, 9, 0, 0))
    store.boards['202701'] = january[:2] + [event(40 + n, store.now + n * DAY, VILLA, LEEDS) for n in range(1, 9)]
    sportshub.months_of(store, 'eng.1', store.now)
    assert store.asked[2:] == ['202701', '202612']
    store.now = calendar.timegm((2027, 1, 20, 9, 0, 0))
    store.boards['202701'] = [event(60 + n, store.now + (n - 3) * DAY, VILLA, LEEDS) for n in range(10)]
    sportshub.months_of(store, 'eng.1', store.now)
    assert sorted(store.data['answers']) == ['month.eng.1.202701']


def test_the_strip_always_opens_on_the_same_place():
    noon = SAT - 3 * 3600
    days = [a_match(n, SAT + n * DAY) for n in (-5, -3, -1, 0, 1, 3, 4, 6, 7, 8)]
    dates = lambda places: [p and p[0].day for p in places]  # noqa: E731
    assert dates(sportshub.match_days(days, noon)) == [23, 25, 26, 27, 29, 30, 1, 2]
    # No match today: the next day's in its place.
    assert dates(sportshub.match_days([d for d in days if d['start'] != SAT], noon)) == [23, 25, 27, 29, 30, 1, 2, 3]
    # A season's start, its end, and a league with nothing.
    assert dates(sportshub.match_days(days[3:5], noon)) == [None, None, 26, 27, None, None, None, None]
    assert dates(sportshub.match_days(days[:2], noon)) == [None, 21, 23, None, None, None, None, None]
    assert sportshub.match_days([], noon) == [None] * 8


def test_a_days_matches_are_live_then_to_come_then_over():
    order = [a_match(1, SAT - 9000, 'post'), a_match(2, SAT + 9000), a_match(3, SAT, 'in', home='B'),
             a_match(4, SAT, 'in', home='A'), a_match(5, SAT + 18000)]
    assert [m['id'] for m in sportshub.match_days(order, SAT + 600)[2][1]] == ['4', '3', '2', '5', '1']


def test_a_days_names():
    names = [sportshub.day_name(datetime.date(2026, 12, d), SAT) for d in (24, 25, 26, 27, 29)]
    assert names == ['Thu 24', 'Yesterday', 'Today', 'Tomorrow', 'Tue 29']


CHANNELS = {'One Sports Main Event': {'channelid': 11, 'label': 'One Sports Main Event', 'channelnumber': 401}}


def test_cards_say_the_score_or_when_and_where():
    now = SAT + 3780
    teams = {n: dict(a_match(n, 0)['home'], id=str(n), name=name, words=[name.lower()]) for n, name in enumerate(
        ('Fulham', 'Brighton', 'Hull', 'Liverpool', 'Villa', 'Leeds'))}
    live = a_match(1, SAT, 'in', clock="63'", home='x', scorers="Hinshelwood 6'")
    live.update(home=teams[0], away=dict(teams[1], goals='3'))
    later = dict(a_match(2, SAT + 9000), home=teams[2], away=teams[3])
    over = dict(a_match(3, SAT - 9000, 'post', clock='FT'), home=dict(teams[4], goals='2'), away=teams[5])
    off = dict(a_match(4, SAT - 9000, 'post', clock='Postponed', played=False), home=teams[4], away=teams[5])
    shows = [{'title': 'Fulham v Brighton', 'start': SAT - 1800, 'channels': ['One Sports Main Event']},
             {'title': 'Hull v Liverpool', 'start': SAT + 7200, 'channels': ['One Sports Main Event']}]
    places = [None, None, (datetime.date(2026, 12, 26), [live, later, over, off])]
    out = sportshub.day_cards(places, shows, CHANNELS, [], ['3'], now)
    assert [name for name, _ in out] == ['', '', 'Today'] and out[0][1] == []
    on, coming, done, postponed = out[2][1]
    assert (on['badge'], on['when'], on['home_goals'], on['away_goals'], on['sub']) == (
        "LIVE  63'", '', '0', '3', "Hinshelwood 6'")
    assert (on['channel'], on['live'], on['lost'], on['mine']) == ('One Main Event', '1', '', '')
    assert 'mode=play_channel&id=11' in on['play'] and on['centre'].endswith('event=1&card=m.3.1')
    assert (coming['when'], coming['home_goals'], coming['sub'], coming['mine'], coming['live']) == (
        sportshub.kodi.clock(SAT + 9000), '', '', '1', '')
    assert 'mode=tv_remind' in coming['play'] and coming['name'] == 'One Sports Main Event'
    assert (done['when'], done['home_goals'], done['lost'], done['sub'], done['play']) == (
        'Full time', '2', 'away', 'No goals', '')
    assert (postponed['when'], postponed['home_goals'], postponed['sub'], postponed['lost']) == ('Postponed', '', '', '')
    # A match under way on none of the viewer's channels: nothing to watch or set.
    alone = sportshub.day_cards([None, None, (datetime.date(2026, 12, 26), [live])], [], CHANNELS, [], [], now)[2][1][0]
    assert (alone['play'], alone['channel'], alone['sub']) == ('', '', "Hinshelwood 6'")


def test_the_pages_values_hide_the_places_past_a_days_matches():
    card = dict.fromkeys(sportshub.MATCH_FIELDS, 'x')
    out = sportshub.values({}, [], [], '', [], [], days=[('', []), ('Yesterday', [card]), ('Today', [card, card])])
    assert (out['day.first'], out['day.count']) == ('1', '3')  # Today, second of the two days shown
    assert (out['day.1.name'], out['day.3.name'], out['day.8.name']) == ('', 'Today', '')
    assert out['m.3.2.centre'] == 'x' and out['m.3.3.home'] == '' and 'm.3.3.centre' not in out
    assert sportshub.values({}, [], [], '', [], [])['day.first'] == ''


def test_a_badge_all_in_black_or_navy_is_the_one_for_dark_pages():
    small = lambda n: sportshub.logo('https://a.espncdn.com/i/teamlogos/soccer/500/%s.png' % n)  # noqa: E731
    assert '/soccer/500-dark/367.png&' in small('367') and '/soccer/500/368.png&' in small('368')
    assert '/soccer/500/3670.png&' in small('3670')


def test_a_clubs_colour_stays_behind_white_words():
    def light(colour):
        red, green, blue = (int(colour[i:i + 2], 16) for i in (2, 4, 6))
        return 0.299 * red + 0.587 * green + 0.114 * blue
    for colour in ('000000', 'FFFFFF', 'D11317', '99C5EA', '0606FA', 'FFCD00', '660E36'):
        home, away = sportshub.toned(colour, sportshub.HOME_BRIGHT), sportshub.toned(colour, sportshub.AWAY_BRIGHT)
        assert 55 <= light(home) <= 106 and 55 <= light(away) <= 151, colour
    assert sportshub.toned('D11317', 105) == 'FFD11317'  # in between: its own


def test_the_hero_has_the_colours_only_while_the_match_is_on():
    card = {'title': 't', 'home': 'H', 'away': 'A', 'home_big': '', 'away_big': '', 'competition': '', 'start': SAT,
            'venue': '', 'channel': '', 'reminded': '', 'live': '', 'watch': '', 'remind': ''}
    def hero(state):
        return sportshub.next_match(card, SAT, {'state': state, 'clock': "3'", 'score': '0–0', 'home_colour': 'FF1',
                                                'away_colour': 'FF2'})
    assert (hero('in')['next.home_colour'], hero('in')['next.away_colour']) == ('FF1', 'FF2')
    assert hero('post')['next.home_colour'] == hero('pre')['next.away_colour'] == ''


@pytest.mark.parametrize('focus,mv,menu,asked,ran', [
    ('live', '1', True, ['One'], []), ('match', '1', False, ['Two'], []),
    ('live', '', True, [], []), ('live', '', False, [], ['Action(Select)']),
    ('none', '1', True, [], []), ('none', '1', False, [], ['Action(Select)'])])
def test_menu_on_a_live_match_starts_multiview(monkeypatch, focus, mv, menu, asked, ran):
    import xbmc
    from resources.lib.silokodi import serviceclient
    sent, done = [], []
    shown = {'live': 'HasFocus(5721)', 'match': 'HasFocus(5727)', 'none': '?'}[focus]
    monkeypatch.setattr(sportshub.kodi, 'get_property', lambda key: mv if key == 'mv.on' else '')
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda condition: shown in condition, raising=False)
    monkeypatch.setattr(xbmc, 'getInfoLabel', lambda label: 'One' if '5721' in label else 'Two', raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', done.append, raising=False)
    monkeypatch.setattr(serviceclient, 'ask_service', lambda path, **query: sent.append(query['channel']) or {})
    sportshub.page_menu(menu)
    assert (sent, done) == (asked, ran)
