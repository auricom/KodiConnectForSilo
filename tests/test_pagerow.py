# -*- coding: utf-8 -*-
"""A page's episode row put on its episode once it has loaded (pagerow.py)."""
import pytest

from resources.lib.silokodi import pagerow


class Kodi(object):
    """The page's labels, one set for each look (the last one stays)."""
    def __init__(self, looks, shown=True):
        self.looks, self.shown, self.did, self.waits = looks, shown, [], 0

    def getCondVisibility(self, condition):
        return self.shown

    def getInfoLabel(self, name):
        return self.looks[min(self.waits, len(self.looks) - 1)].get(name, '')

    def executebuiltin(self, action):
        self.did.append(action)

    def wait(self, seconds):  # the page's closed event
        self.waits += 1
        return self.waits > 200


def look(wanted, current='', number=''):
    return {pagerow.WANTED: wanted, 'Container(64).CurrentItem': current, 'Container(64).ListItemAbsolute(14).Episode': number}


@pytest.fixture
def run(monkeypatch):
    def start(*looks, **options):
        fake = Kodi(list(looks), **options)
        monkeypatch.setattr(pagerow, 'xbmc', fake)
        pagerow.place(fake)
        return fake
    return start


def test_the_row_moves_to_the_episode_once_it_has_loaded(run):
    fake = run(look(''), look(''), look('64,15', '5', '15'))
    assert fake.did == ['Control.Move(64,10)'] and fake.waits == 2


def test_a_row_already_there_or_numbered_otherwise_is_left(run, monkeypatch):
    assert run(look('64,15', '15', '15')).did == []
    monkeypatch.setattr(pagerow, 'ROW_WAIT', 0.05)
    assert run(look('64,15', '5', '16')).did == []  # the season doesn't run from 1: the skin's timers
    assert run(look('')).did == []


def test_a_page_that_never_shows_or_closes_ends_it(run):
    assert run(look('64,15', '5', '15'), shown=False).did == []


def test_it_ends_with_the_page(run, monkeypatch):
    fake = Kodi([look('')])
    fake.wait = lambda seconds: True  # closed
    monkeypatch.setattr(pagerow, 'xbmc', fake)
    pagerow.place(fake)
    assert fake.did == []
