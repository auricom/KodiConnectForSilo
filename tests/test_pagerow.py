# -*- coding: utf-8 -*-
"""A page's episode row put on its episode once it has loaded (pagerow.py)."""
import glob
import os
import re

import pytest

from resources.lib.silokodi import pagerow


class Kodi(object):
    """The page's labels and what shows on it, one set for each look (the last one stays)."""
    def __init__(self, looks, shown=True):
        self.looks, self.shown, self.did, self.waits, self.read = looks, shown, [], 0, []

    def now(self, name):
        return self.looks[min(self.waits, len(self.looks) - 1)].get(name, '')

    def getCondVisibility(self, condition):
        return self.shown if condition == pagerow.PAGE else bool(self.now(condition))

    def getInfoLabel(self, name):
        self.read.append(name)
        return self.now(name)

    def executebuiltin(self, action):
        self.did.append(action)

    def wait(self, seconds):  # the page's closed event
        self.waits += 1
        return self.waits > 200


def look(wanted='', current='', number='', row=64):
    """The page while the episode wanted is still to be put in place in its row ('' = nothing to do)."""
    marker, where = {row: (marker, where) for marker, row, where in pagerow.MARKERS}[row]
    return {'Control.IsVisible(%d)' % marker: wanted, where: wanted, 'Container(%d).CurrentItem' % row: current,
            'Container(%d).ListItemAbsolute(14).Episode' % row: number}


@pytest.fixture
def run(monkeypatch):
    def start(*looks, **options):
        fake = Kodi(list(looks), **options)
        monkeypatch.setattr(pagerow, 'xbmc', fake)
        pagerow.place(fake)
        return fake
    return start


def test_the_row_moves_to_the_episode_once_it_has_loaded(run):
    fake = run(look(), look(), look('15', '5', '15'))
    assert fake.did == ['Control.Move(64,10)'] and fake.waits == 2
    assert run(look('15', '18', '15', row=61)).did == ['Control.Move(61,-3)']  # a show's page


def test_a_row_already_there_or_numbered_otherwise_is_left(run, monkeypatch):
    assert run(look('15', '15', '15')).did == []
    monkeypatch.setattr(pagerow, 'ROW_WAIT', 0.05)
    assert run(look('15', '5', '16')).did == []  # the season doesn't run from 1: the skin's timers
    assert run(look()).did == []


def test_a_page_that_never_shows_or_closes_ends_it(run):
    assert run(look('15', '5', '15'), shown=False).did == []


def test_it_ends_with_the_page(run, monkeypatch):
    fake = Kodi([look()])
    fake.wait = lambda seconds: True  # closed
    monkeypatch.setattr(pagerow, 'xbmc', fake)
    pagerow.place(fake)
    assert fake.did == []


def test_nothing_is_read_from_the_page_until_there_is_a_row_to_move(run):
    fake = run(look(), look(), look('15', '15', '15'))
    assert len(fake.read) == 3 and fake.waits == 2


def test_no_label_that_may_be_worked_out_from_conditions_is_read():
    """Kodi can crash when an add-on reads a label with a $VAR while the page is
    drawn. The only control read is its own keyboard's text field."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    read = set()
    for path in glob.glob(os.path.join(here, '*.py')) + glob.glob(os.path.join(here, 'resources', 'lib', '**', '*.py'), recursive=True):
        with open(path, encoding='utf-8') as source:
            read |= set(re.findall(r"Control\.GetLabel\([^)]*\)|\$VAR\[\w+\]|\$EXP\[\w+\]", source.read()))
    assert read == {'Control.GetLabel(312)'}
