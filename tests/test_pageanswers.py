# -*- coding: utf-8 -*-
"""What Silo knows of a title, kept for its info page (pageanswers.py)."""
import threading
import time

import pytest

from resources.lib.silokodi import pageanswers
from resources.lib.silokodi.pageanswers import PageAnswers

FILM = {'tint': 'FF112233', 'page_colours': {'silo.tint.base': '6B112233'}, 'trailer': 'abc', 'series': '', 'videos': [],
        'also_in': [{'poster': 'https://silo.example/p?exp=1'}], 'tracks': {'audio': '', 'subtitles': ''},
        'watchlist': 'false', 'rating': '0'}


class Away(Exception):
    pass


class Page(object):
    """Kodi's info dialog."""

    def __init__(self):
        self.props = {}

    def getProperty(self, key):
        return self.props.get(key, '')

    def setProperty(self, key, value):
        self.props[key] = value


class Monitor(object):
    def waitForAbort(self, seconds):
        time.sleep(0.001)
        return False


class Setup(object):
    def __init__(self, monkeypatch, tmp_path):
        self.silo, self.asked, self.owner, self.page, self.open_page = {'film': dict(FILM)}, [], 'server|me', Page(), None
        self.gate = threading.Event()
        self.gate.set()
        self.focus, self.idle, self.video, self.looked = None, 0, False, 0
        monkeypatch.setattr(pageanswers.kodi, 'profile_dir', lambda: str(tmp_path))
        monkeypatch.setattr(pageanswers.infotrail, 'showing', lambda token: token == self.open_page)
        monkeypatch.setattr(pageanswers.xbmcgui, 'Window', lambda number: self.page)
        monkeypatch.setattr(pageanswers.xbmc, 'getGlobalIdleTime', lambda: self.idle, raising=False)
        monkeypatch.setattr(pageanswers.xbmc, 'getCondVisibility', lambda condition: self.video)
        monkeypatch.setattr(pageanswers, 'focused', self.focused)
        self.rests = []
        self.pages = self.make()

    def make(self):
        return PageAnswers(self.fetch, lambda kind, number: {1: 'film', 2: 'other'}.get(number), lambda: self.owner, Monitor(),
                           failures=(Away,), rested=lambda: self.rests.append(self.focus))

    def fetch(self, content_id, opening):
        self.asked.append((content_id, opening))
        assert self.gate.wait(5)
        if content_id not in self.silo:
            raise Away()
        return dict(self.silo[content_id])

    def focused(self):
        self.looked += 1
        return self.focus

    def settle(self):
        for thread in threading.enumerate():
            if thread.name == 'silokodi-page-answer':
                thread.join(5)


@pytest.fixture
def setup(monkeypatch, tmp_path):
    return Setup(monkeypatch, tmp_path)


def test_a_first_page_waits_for_silo_and_the_next_does_not(setup):
    assert setup.pages.open('film', 'a')['rating'] == '0'
    setup.settle()
    setup.gate.clear()  # Silo is slow now
    began = time.time()
    assert setup.pages.open('film', 'b')['trailer'] == 'abc' and time.time() - began < 0.2
    setup.gate.set()
    setup.settle()
    assert setup.asked == [('film', True)] * 2 and not setup.page.props  # asked again; nothing had changed


def test_what_changed_since_is_put_on_the_open_page(setup):
    setup.pages.ask('film')
    setup.silo['film'].update(watchlist='true', rating='8', trailer='new', tracks={'audio': 'French', 'subtitles': ''},
                              page_colours={'silo.tint.base': '6B445566'}, tint='FF445566')
    setup.open_page = 'b'
    assert setup.pages.open('film', 'b')['watchlist'] == 'false'
    setup.settle()
    props = setup.page.props
    assert (props['silo.watchlist.now'], props['silo.watchlist.for'], props['silo.myrating.now']) == ('true', 'film', '8')
    assert (props['silo.audio.now'], props['silo.audio.for'], props['silo.tint.base']) == ('French', 'film', '6B445566')
    assert 'silo.subtitles.for' not in props and 'silo.late.trailer' not in props  # its button plays the page's own
    assert setup.pages.get('film')['trailer'] == 'new'  # the next page's


def test_a_slow_silo_does_not_hold_a_title_not_seen_before(setup, monkeypatch):
    monkeypatch.setattr(pageanswers, 'PAGE_WAIT', 0.05)
    setup.gate.clear()
    setup.open_page = 'a'
    began = time.time()
    assert setup.pages.open('film', 'a') == {} and time.time() - began < 1
    setup.gate.set()
    setup.settle()
    props = setup.page.props
    assert (props['silo.late.watchlist'], props['silo.late.myrating'], props['silo.late.trailer']) == ('false', '0', 'abc')
    assert props['silo.tint'] == 'FF112233'


def test_a_silo_that_is_away_does_not_hold_it_either(setup, monkeypatch):
    monkeypatch.setattr(pageanswers, 'PAGE_WAIT', 3)
    began = time.time()
    assert setup.pages.open('gone', 'a') == {} and time.time() - began < 1
    setup.settle()
    assert not setup.page.props and setup.pages.get('gone') is None


def test_a_page_already_left_is_not_told(setup, monkeypatch):
    monkeypatch.setattr(pageanswers, 'SHOWS_IN', 0.02)
    setup.pages.ask('film')
    setup.silo['film']['rating'] = '8'
    setup.open_page = 'another'
    setup.pages.open('film', 'b')
    setup.settle()
    assert not setup.page.props


def test_a_button_pressed_on_the_page_stands(setup):
    setup.pages.ask('film')
    setup.silo['film']['watchlist'] = 'true'
    setup.page.props.update({'silo.watchlist.for': 'film', 'silo.watchlist.now': 'false'})
    setup.open_page = 'b'
    setup.pages.open('film', 'b')
    setup.settle()
    assert setup.page.props['silo.watchlist.now'] == 'false'


def test_a_change_made_here_outlives_an_answer_asked_for_before_it(setup):
    setup.pages.ask('film')
    setup.gate.clear()
    setup.open_page = 'b'
    setup.pages.open('film', 'b')  # Silo is asked, and answers as it was before
    setup.pages.edit('film', watchlist='true')
    setup.gate.set()
    setup.settle()
    assert setup.pages.get('film')['watchlist'] == 'true' and not setup.page.props


def test_a_track_choice_forgets_all_the_shows_episodes(setup):
    setup.silo.update(e1=dict(FILM, series='show'), e2=dict(FILM, series='show'))
    for title in ('film', 'e1', 'e2'):
        setup.pages.ask(title)
    setup.pages.forget('show')
    assert [bool(setup.pages.get(title)) for title in ('film', 'e1', 'e2')] == [True, False, False]


def test_a_part_silo_did_not_give_stays_as_it_was(setup):
    setup.pages.ask('film')
    del setup.silo['film']['rating'], setup.silo['film']['also_in']
    setup.pages.ask('film')
    assert setup.pages.get('film')['rating'] == '0' and 'also_in' not in setup.pages.get('film')


def test_expired_links_are_not_given(setup, monkeypatch):
    setup.pages.ask('film')
    assert setup.pages.get('film')['also_in']
    now = time.time()
    monkeypatch.setattr(pageanswers.time, 'time', lambda: now + pageanswers.LINKS + 1)
    assert 'also_in' not in setup.pages.get('film') and setup.pages.get('film')['trailer'] == 'abc'


def test_another_profile_has_its_own(setup):
    setup.pages.ask('film')
    setup.owner = 'server|you'
    assert setup.pages.get('film') is None


def test_they_outlive_a_restart_without_their_links(setup):
    setup.pages.ask('film')
    assert setup.pages.dirty
    setup.pages.save()
    assert not setup.pages.dirty
    again = setup.make()
    assert again.load() == 1 and again.get('film')['rating'] == '0' and 'also_in' not in again.get('film')
    setup.owner = 'server|you'
    assert setup.make().load() == 0


def test_only_so_many_are_kept(setup, monkeypatch):
    monkeypatch.setattr(pageanswers, 'KEEP', 2)
    setup.silo.update(a=FILM, b=FILM)
    for title in ('film', 'a'):
        setup.pages.ask(title)
    setup.pages.get('film')  # used last
    setup.pages.ask('b')
    assert list(setup.pages.kept) == ['film', 'b']


def test_a_card_is_asked_for_once_the_remote_rests_on_it(setup):
    look, last = setup.pages.look, None
    setup.focus = ('movie', 1)
    last = look(last)
    assert not setup.asked  # passing over it
    last = look(last)
    assert setup.asked == [('film', False)]
    setup.focus = ('movie', 2)
    last = look(last)
    setup.focus = ('movie', 1)
    last = look(look(last))
    assert setup.asked == [('film', False)]  # a fresh answer is kept
    setup.idle, looked = 9, setup.looked
    assert look(last) == last and setup.looked == looked  # left alone: Kodi isn't asked
    setup.idle, setup.video = 0, True
    assert look(last) == (None, True) and setup.looked == looked


def test_the_focused_card_is_homes_or_kodis(monkeypatch):
    labels = {}
    monkeypatch.setattr(pageanswers.xbmc, 'getInfoLabel', lambda label: labels.get(label, ''))
    assert pageanswers.focused() is None
    labels.update({'ListItem.DBType': 'tvshow', 'ListItem.DBID': '7'})
    assert pageanswers.focused() == ('tvshow', 7)
    labels.update({'ListItem.Property(home.type)': 'episode', 'ListItem.Property(home.dbid)': '9'})
    assert pageanswers.focused() == ('episode', 9)
    labels.update({'ListItem.Property(home.type)': 'person', 'ListItem.DBType': 'set'})
    assert pageanswers.focused() is None


def test_a_page_opening_is_not_asked_for_again_as_the_card_in_focus(setup, monkeypatch):
    monkeypatch.setattr(pageanswers, 'PAGE_WAIT', 0.02)
    setup.gate.clear()
    setup.pages.open('film', 'a')  # still waiting for Silo
    setup.focus = ('movie', 1)
    setup.pages.look(setup.pages.look(None))
    assert setup.asked == [('film', True)]
    setup.gate.set()
    setup.settle()
    assert setup.pages.get('film') and not setup.pages.asking


def test_a_card_rested_on_has_the_plugins_code_loaded_too(setup):
    last = None
    for card in (('movie', 1), ('movie', 9), ('movie', 9), ('movie', 9), None, None):  # 9: not Silo's
        setup.focus = card
        last = setup.pages.look(last)
    assert setup.rests == [('movie', 9)]
