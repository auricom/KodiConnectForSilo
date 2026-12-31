# -*- coding: utf-8 -*-
"""The order of the buttons in Skyline's bar (barorder.py)."""
import re

import pytest

from resources.lib.silokodi import barorder, menu


class Skin(object):
    """Kodi with Skyline's settings, on its Customise menu page: which lines it has and what a press ran."""

    def __init__(self):
        self.settings, self.missing, self.ran, self.focused = {}, (), [], []

    def label(self, name):
        found = re.match(r'Skin\.String\((\w+)\)$', name)
        return self.settings.get(found.group(1), '') if found else ''

    def condition(self, test):
        found = re.match(r'Control\.IsVisible\((\d+)\)$', test)
        if not found:
            return test == 'Window.IsActive(1174)'
        return barorder.load()[int(found.group(1)) - barorder.GROUPS - 1] not in self.missing

    def run(self, what, wait=False):
        name, inside = re.match(r'([\w.]+)\((.*)\)$', what).groups()
        if name == 'SetFocus':
            return self.focused.append(int(inside))
        assert wait  # Kodi has set it before the next press reads it
        self.ran.append(what)
        if name == 'Skin.Reset':
            self.settings.pop(inside, None)
        else:
            self.settings.update([inside.split(',')])

    def order(self):
        return ' '.join(barorder.load())


@pytest.fixture
def skin(monkeypatch, tmp_path):
    skin = Skin()
    monkeypatch.setattr(barorder.xbmc, 'getInfoLabel', skin.label)
    monkeypatch.setattr(barorder.xbmc, 'getCondVisibility', skin.condition)
    monkeypatch.setattr(barorder.xbmc, 'executebuiltin', skin.run)
    monkeypatch.setattr(barorder.xbmc, 'sleep', lambda _: None, raising=False)
    monkeypatch.setattr(menu.kodi, 'profile_dir', lambda: str(tmp_path))
    monkeypatch.setattr(menu.kodi, 'set_property', lambda *_: None)
    monkeypatch.setattr(menu.kodi, 'string', lambda number: '#%d %%s' % number)
    monkeypatch.setattr(barorder.xbmcgui, 'Dialog', lambda: type('D', (), {'yesno': lambda *_: True})())
    return skin


def test_a_bar_nobody_has_changed_has_nothing_set(skin):
    barorder.start()
    assert barorder.load() == list(barorder.USUAL) and skin.ran == []


def test_a_button_moves_one_place_and_only_what_changed_is_written(skin):
    menu.run({'do': 'bar_move', 'n': '10', 'by': 'up'})  # Music, over the second item
    assert skin.order() == 'recents home movies series requests tv youtube own1 music own2 cameras house'
    assert skin.settings == {'SkylineBar9': 'music', 'SkylineBar10': 'own2'}
    menu.run({'do': 'bar_move', 'n': '9', 'by': 'down'})  # and back: nothing is set again
    assert barorder.load() == list(barorder.USUAL) and skin.settings == {}


def test_it_passes_what_has_no_line_on_the_page(skin):
    skin.missing = ('own1', 'own2', 'requests')
    menu.run({'do': 'bar_move', 'n': '7', 'by': 'down'})  # YouTube, past two places with no item in them
    assert skin.order() == 'recents home movies series requests tv own1 own2 music youtube cameras house'
    menu.run({'do': 'bar_move', 'n': '6', 'by': 'up'})  # TV, past Requests, which stays before it no longer
    assert skin.order() == 'recents home movies tv series requests own1 own2 music youtube cameras house'


def test_the_focus_goes_with_it_on_an_arrow_it_can_press(skin):
    skin.missing = ('recents', 'house')
    for n, by, wanted in ((3, 'up', barorder.DOWN + 2),  # first now (Recents isn't there): only Down
                          (2, 'down', barorder.DOWN + 3), (10, 'down', barorder.UP + 11),  # last: only Up
                          (11, 'up', barorder.UP + 10)):
        menu.run({'do': 'bar_move', 'n': str(n), 'by': by})
        assert skin.focused[-1] == wanted, (n, by)


@pytest.mark.parametrize('n, by', [('1', 'up'), ('12', 'down'), ('0', 'down'), ('13', 'up'), ('', 'up')])
def test_a_press_with_nowhere_to_go_changes_nothing(skin, n, by):
    menu.run({'do': 'bar_move', 'n': n, 'by': by})
    assert skin.settings == {} and skin.focused == []


def test_every_order_can_be_made_and_undone(skin):
    for n in (12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2):  # the last to the front, one place at a time
        menu.run({'do': 'bar_move', 'n': str(n), 'by': 'up'})
    assert skin.order().startswith('house recents home') and sorted(barorder.load()) == sorted(barorder.USUAL)
    menu.run({'do': 'bar_usual'})
    assert skin.settings == {} and skin.focused[-1] == barorder.LINES + 1


def test_the_order_put_back_leaves_the_focus_on_the_first_line(skin):
    skin.missing = ('recents',)
    menu.run({'do': 'bar_usual'})
    assert skin.focused == [barorder.LINES + 2]


def test_the_usual_order_only_once_they_say_so(skin, monkeypatch):
    menu.run({'do': 'bar_move', 'n': '2', 'by': 'up'})
    monkeypatch.setattr(barorder.xbmcgui, 'Dialog', lambda: type('D', (), {'yesno': lambda *_: False})())
    menu.run({'do': 'bar_usual'})
    assert skin.order().startswith('home recents')


def test_an_order_from_another_version_is_made_whole(skin):
    # Its own place's usual button is missing, one is there twice and one this version doesn't have.
    skin.settings = {'SkylineBar1': 'movies', 'SkylineBar5': 'gone'}
    barorder.start()
    assert sorted(barorder.load()) == sorted(barorder.USUAL)
    assert skin.order() == 'recents movies home series requests tv youtube own1 own2 music cameras house'
    before = list(skin.ran)
    barorder.start()
    assert skin.ran == before  # once


def test_the_items_stay_where_they_are_when_the_first_is_deleted(skin):
    menu.save([menu.clean_item({'name': name, 'action': 'noop2'}) for name in ('One', 'Two')])
    for n in (9, 8, 7, 6, 5, 4, 3, 2):  # the second one first in the bar
        menu.run({'do': 'bar_move', 'n': str(n), 'by': 'up'})
    assert skin.order().startswith('own2 recents')
    menu.run({'do': 'delete', 'item': '1'})
    assert [item['name'] for item in menu.load()] == ['Two']  # now the first of the items
    assert skin.order().startswith('own1 recents') and skin.focused[-1] == barorder.LINES + 1
    menu.run({'do': 'delete', 'item': '1'})  # the last: a new one goes where it was
    assert skin.order().startswith('own1 recents') and skin.focused[-1] == menu.ADD_ITEM


def test_a_new_item_gets_the_focus_wherever_its_place_is(skin, monkeypatch):
    from resources.lib.silokodi import menupicker
    monkeypatch.setattr(menupicker, 'choose_action', lambda for_item=False: {'name': 'Files', 'action': 'noop2', 'opens': 'Files'})
    menu.run({'do': 'bar_move', 'n': '8', 'by': 'up'})
    menu.run({'do': 'add'})
    assert skin.focused[-1] == barorder.LINES + 7
