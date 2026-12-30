# -*- coding: utf-8 -*-
"""What Skyline's power button opens (powermenu.py): kept, handed over, and changed from the Customise menu page."""
import json

import pytest
import test_menu

from resources.lib.silokodi import context, menu, menupicker, powermenu

home = test_menu.home  # the fixture
FAVOURITES = {'name': 'Favourites', 'action': 'ActivateWindow(FavouritesBrowser)', 'opens': 'Favourites'}


@pytest.fixture
def box(home, monkeypatch):
    """A device that can switch off and sleep, not hibernate; no exit button, profiles, locks or idle shutdown."""
    class Box(object):
        true = {'System.CanPowerDown', 'System.CanSuspend', 'System.CanReboot', powermenu.SLEEPS, 'Window.IsActive(1174)'}
        focused, said = [], []

        def shows(self):
            """What the power button opens, as the skin draws it."""
            out = []
            for n in range(1, powermenu.SLOTS + 1):
                entry = {field: home.get('silokodi.power.%d.%s' % (n, field), '') for field in powermenu.FIELDS}
                key = entry['is']
                if key and not entry['hidden'] and (key not in powermenu.NOW or powermenu.NOW[key] in self.true):
                    out.append(entry['name'] if key == powermenu.OWN else key)
            return out

        def at(self, key):
            """The number the page has for an entry."""
            return next(n for n in range(1, powermenu.SLOTS + 1)
                        if key in (home['silokodi.power.%d.is' % n], home['silokodi.power.%d.name' % n]))

        def press(self, do, key='', **more):
            menu.run(dict({'do': 'power_' + do, 'n': str(self.at(key)) if key else ''}, **more))
            return self.shows()
    box = Box()
    box.focused, box.said = [], []
    monkeypatch.setattr(powermenu.xbmc, 'getCondVisibility', lambda condition: condition in box.true)
    monkeypatch.setattr(powermenu.xbmc, 'executebuiltin', box.focused.append)
    monkeypatch.setattr(powermenu.kodi, 'notify', box.said.append)
    menu.start(True)
    return box


USUAL = ['reload', 'skin', 'info', 'files', 'settings', 'off', 'timer', 'suspend', 'reboot']


def test_it_starts_as_skyline_has_it_without_what_the_device_cannot_do(box, home, tmp_path):
    assert box.shows() == USUAL
    assert not (tmp_path / powermenu.SAVED).exists()  # nothing changed, nothing kept
    read = {key[len('silokodi.power.'):]: value for key, value in home.items() if value and key.startswith('silokodi.power.')}
    assert (read['on'], read['shown'], read.get('changed'), read.get('full')) == ('1', '9', None, None)
    assert (read['1.name'], read['1.icon'], read['1.action']) == ('#30415', 'icons/infodialogs/update.png', 'ReloadSkin()')
    assert (read.get('1.up'), read['1.down'], read['9.up'], read.get('9.down')) == (None, '1', '1', None)
    assert '13.is' not in read and read['12.is'] == 'idle'  # there for when it applies, never an end to move past


def test_an_entry_that_comes_and_goes_shows_when_it_applies(box):
    box.true.add(powermenu.NOW['idle'])
    try:
        assert box.shows() == USUAL + ['idle']
    finally:
        box.true.discard(powermenu.NOW['idle'])


def test_one_of_your_own_goes_first(box, monkeypatch, tmp_path):
    monkeypatch.setattr(menupicker, 'choose_action', lambda: dict(FAVOURITES))
    assert box.press('add') == ['Favourites'] + USUAL
    assert box.focused == ['SetFocus(30010)']
    kept = json.loads((tmp_path / powermenu.SAVED).read_text(encoding='utf-8'))['entries']
    assert kept[0] == dict(FAVOURITES, **{'is': 'own', 'icon': 'heart'})
    menu.start(True)
    assert box.shows() == ['Favourites'] + USUAL  # and is there after a restart
    monkeypatch.setattr(menupicker, 'choose_action', lambda: None)
    assert box.press('add') == ['Favourites'] + USUAL  # Back


def test_there_is_room_for_eight(box, home, monkeypatch):
    monkeypatch.setattr(menupicker, 'choose_action', lambda: dict(FAVOURITES))
    for _ in range(10):
        box.press('add')
    assert box.shows() == ['Favourites'] * 8 + USUAL and home['silokodi.power.full'] == '1'


def test_entries_move_past_the_ones_that_show(box, monkeypatch):
    assert box.press('move', 'skin', by='up')[:3] == ['skin', 'reload', 'info']
    assert box.focused[-1] == 'SetFocus(30013)'  # at the top: only Down
    assert box.press('move', 'skin', by='up')[0] == 'skin'  # nowhere to go
    assert box.press('move', 'skin', by='down')[:3] == ['reload', 'skin', 'info']
    assert box.focused[-1] == 'SetFocus(30023)'  # Down again
    # Past hibernate, which this device hasn't: one press.
    assert box.press('move', 'reboot', by='up')[-2:] == ['reboot', 'suspend']
    assert box.focused[-1] == 'SetFocus(30082)'
    assert box.press('move', 'reboot', by='down')[-2:] == ['suspend', 'reboot']
    assert box.focused[-1] == 'SetFocus(30092)'  # at the end: only Up
    assert box.press('move', 'reboot', by='down')[-1] == 'reboot'


def test_an_entry_is_hidden_and_shown_again_and_one_always_stays(box, home, monkeypatch):
    assert box.press('toggle', 'info') == [key for key in USUAL if key != 'info']
    assert home['silokodi.power.shown'] == '8' and home['silokodi.power.changed'] == '1'
    assert box.press('toggle', 'info') == USUAL and home['silokodi.power.changed'] == ''
    for key in USUAL[:-1]:
        box.press('toggle', key)
    assert box.shows() == ['reboot'] and not box.said
    assert box.press('toggle', 'reboot') == ['reboot'] and box.said == ['#30420']
    # Nor with the last one that shows taken out.
    monkeypatch.setattr(menupicker, 'choose_action', lambda: dict(FAVOURITES))
    box.press('add')
    assert box.press('toggle', 'reboot') == ['Favourites']
    assert box.press('remove', 'Favourites') == ['Favourites'] and len(box.said) == 2


def test_only_your_own_are_taken_out(box, monkeypatch):
    monkeypatch.setattr(menupicker, 'choose_action', lambda: dict(FAVOURITES))
    box.press('add')
    assert box.press('remove', 'reload') == ['Favourites'] + USUAL
    assert box.press('remove', 'Favourites') == USUAL and box.focused[-1] == 'SetFocus(30010)'


def test_ok_on_your_own_changes_it(box, home, monkeypatch):
    monkeypatch.setattr(menupicker, 'choose_action', lambda: dict(FAVOURITES))
    box.press('add')
    answers = ['name', 'icon', 'star', 'other', None]
    monkeypatch.setattr(menupicker, 'pick', lambda *_: answers.pop(0))
    monkeypatch.setattr(menu, 'ask_name', lambda name: 'My ' + name)
    assert box.press('change', 'Favourites')[0] == 'My Favourites'
    box.press('change', 'My Favourites')
    assert home['silokodi.power.1.icon'] == 'silo/bar_star.png'
    monkeypatch.setattr(menupicker, 'choose_action', lambda: {'name': 'Weather', 'action': 'ActivateWindow(Weather)', 'opens': 'Weather'})
    assert box.press('change', 'My Favourites')[0] == 'Weather'
    before = powermenu.load()
    box.press('change', 'Weather')  # Back
    box.press('change', 'reload')  # Skyline's own: nothing to change
    assert powermenu.load() == before


def test_it_goes_back_as_it_was_only_when_asked_twice(box, monkeypatch):
    monkeypatch.setattr(menupicker, 'choose_action', lambda: dict(FAVOURITES))
    box.press('add')
    box.press('toggle', 'info')
    answers = [False, True]
    monkeypatch.setattr(powermenu.xbmcgui, 'Dialog', lambda: type('D', (), {'yesno': lambda *_: answers.pop(0)})())
    assert box.press('reset')[0] == 'Favourites'
    assert box.press('reset') == USUAL and box.focused[-1] == 'SetFocus(30010)'


@pytest.mark.parametrize('params', [{'n': '99'}, {'n': '0'}, {}])
@pytest.mark.parametrize('do', ['toggle', 'move', 'change', 'remove', 'nosuch'])
def test_a_press_on_something_no_longer_there_changes_nothing(box, tmp_path, do, params):
    menu.run(dict(params, do='power_' + do))
    assert not (tmp_path / powermenu.SAVED).exists() and box.shows() == USUAL


def test_a_broken_file_or_an_older_ones_missing_entries(box, tmp_path):
    for text in ('', '{', '[]', '{"entries": 3}'):
        (tmp_path / powermenu.SAVED).write_text(text)
        assert powermenu.load() == powermenu.whole([])
    (tmp_path / powermenu.SAVED).write_text(json.dumps({'entries': [
        3, {'is': 'settings'}, {'is': 'settings'}, {'is': 'nosuch'}, {'is': 'own', 'name': 'Nothing to run'},
        {'is': 'own', 'name': 'A', 'action': 'noop2', 'icon': 'nosuch'}, {'is': 'files', 'hidden': 1}]}))
    entries = powermenu.load()
    assert sorted(entry['is'] for entry in entries) == sorted(powermenu.KEYS + ('own',))
    keys = [entry['is'] for entry in entries]
    assert keys.index('off') == keys.index('settings') + 1  # one it doesn't name goes after its usual neighbour
    assert keys.index('own') < keys.index('files') and entries[keys.index('files')]['hidden'] is True
    assert entries[keys.index('own')]['icon'] == 'star'


@pytest.mark.parametrize('action, icon', [
    ('ActivateWindow(FavouritesBrowser)', 'heart'), ('ActivateWindow(Videos,"videodb://movies/titles/",return)', 'film'),
    ('RunPlugin(plugin://plugin.video.kodiconnectforsilo/?mode=list_page&section=watchlist)', 'bookmark'),
    ('PlayMedia("a.mkv")', 'play'), ('ActivateWindow(TVGuide)', 'tv'), ('RunAddon(script.example)', 'apps'), ('Weather', 'star')])
def test_a_new_entrys_icon(action, icon):
    assert powermenu.icon_for(action) == icon


def test_a_folder_becomes_an_entry(box, monkeypatch):
    monkeypatch.setattr(menupicker, 'pick', lambda heading, options, current=None: ('power', 0))
    menu.add_here(test_menu.Item('plugin://plugin.video.example/?list=clips', '[B]Clips[/B]'))
    assert box.shows()[0] == 'Clips'
    assert menu.load() is None  # the bar has nothing new


def test_holding_ok_on_the_power_button_opens_its_settings(monkeypatch):
    props, ran = {}, []
    monkeypatch.setattr(context.kodi, 'set_property', props.__setitem__)
    monkeypatch.setattr(context.xbmc, 'getInfoLabel', lambda label: '9010' if label == 'System.CurrentControlID' else '')
    monkeypatch.setattr(context.xbmc, 'executebuiltin', ran.append)
    context.home_menu()
    assert ran == ['ActivateWindow(1174)'] and props == {'menu.item': 'power', 'menu.from': 'bar'}


def test_silos_favorites_open_in_browse(box, home):
    home['silo.browse.list.genres'] = 'old'
    menu.open_list('favorites')
    path = 'plugin://plugin.video.kodiconnectforsilo/?mode=widget&section=favorites'
    assert box.focused == ['ActivateWindow(1191)']
    assert {key: value for key, value in home.items() if key.startswith('silo.browse.') and value} == {
        'silo.browse.type': 'favorites', 'silo.browse.list': path, 'silo.browse.list.favorites': path, 'silo.browse.fresh': '1'}
    menu.open_list('nosuch')
    assert len(box.focused) == 1


def test_silos_pages_are_offered(box, monkeypatch):
    seen = test_menu.chooser(monkeypatch, '#30421', '#30161', '#30421', '?137', '#30421', None, None)
    assert menupicker.choose_action() == {
        'name': '#30161', 'opens': 'Silo › #30161',
        'action': 'RunPlugin(plugin://plugin.video.kodiconnectforsilo/?mode=list_page&section=favorites)'}
    assert seen[1][1] == ['#30160', '#30161', '#30162', '?137', '#30423']
    assert menupicker.choose_action() == {'name': '?137', 'action': 'ActivateWindow(1190)', 'opens': '?137'}
    assert menupicker.choose_action() is None  # Back, twice


def test_what_an_entry_opens_is_said_only_when_its_name_does_not(box, home):
    powermenu.add(dict(FAVOURITES))
    assert home['silokodi.power.1.opens'] == ''
    powermenu.add(dict(FAVOURITES, name='Mine'))
    assert home['silokodi.power.1.opens'] == 'Favourites'
