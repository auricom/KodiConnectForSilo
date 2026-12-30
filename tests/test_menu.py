# -*- coding: utf-8 -*-
"""The viewer's own items in Skyline's bar (menu.py), a menu brought over
from Skin Shortcuts (oldmenu.py) and choosing what they open (menupicker.py)."""
import json
import os

import pytest

from resources.lib.silokodi import context, customrows, menu, menupicker, oldmenu

STRINGS = {1: 'Pictures', 2: 'Music', 3: 'Videos', 5: 'Settings', 7: 'File manager', 10001: 'Programs', 20386: 'Recently added movies',
           20387: 'Recently added episodes', 24001: 'Add-ons'}


class Home(dict):
    """Kodi's Home window, as xbmcgui.Window(10000)."""

    def getProperty(self, key):
        return self.get(key, '')

    def setProperty(self, key, value):
        self[key] = value

    def clearProperty(self, key):
        self.pop(key, None)


class Addon(object):
    NAMES = {'plugin.video.example': '[B]Example[/B] TV', 'script.example': 'Example Script'}

    def __init__(self, addon_id='plugin.video.kodiconnectforsilo'):
        if addon_id not in self.NAMES:
            raise RuntimeError('Unknown addon id')
        self.id = addon_id

    def getAddonInfo(self, key):
        return self.NAMES[self.id]


@pytest.fixture
def home(monkeypatch, tmp_path):
    window = Home()
    monkeypatch.setattr(menu.xbmcgui, 'Window', lambda _: window)
    monkeypatch.setattr(menu.kodi, 'HOME', window)
    monkeypatch.setattr(menu.kodi, 'profile_dir', lambda: str(tmp_path))
    monkeypatch.setattr(menu.kodi, 'addon_data_dir', lambda: str(tmp_path / 'addon_data'))
    monkeypatch.setattr(menu.kodi, 'string', lambda number: {30391: 'Automatic', 30389: 'Posters', 30390: 'Wide cards'}.get(
        number, '#%d' % number + (' %s' if number in (30376, 30377, 30378, 30384) else '')))
    monkeypatch.setattr(menu.xbmc, 'getLocalizedString', lambda number: STRINGS.get(number, '?%d' % number), raising=False)
    monkeypatch.setattr(menu.xbmc, 'sleep', lambda _: None, raising=False)
    monkeypatch.setattr(menu.xbmcaddon, 'Addon', Addon)
    monkeypatch.setattr(menu.kodi, 'notify', lambda *a, **k: None)
    return window


def item(name, **more):
    return menu.clean_item(dict({'name': name, 'action': 'ActivateWindow(Pictures)'}, **more))


ROW = {'name': 'New films', 'path': 'videodb://recentlyaddedmovies/', 'type': 'movies'}
CLIPS = {'name': 'Clips', 'path': 'plugin://plugin.video.example/?list=clips'}


# ----- the file and what the skin reads -----

def test_a_menu_is_saved_read_back_and_handed_to_the_skin(home):
    menu.add_item({'name': 'Kids', 'action': 'ActivateWindow(Pictures)', 'icon': 'star', 'rows': [ROW, CLIPS],
                   'entries': [{'name': 'Files', 'action': 'ActivateWindow(FileManager)'}]})
    assert [entry['name'] for entry in menu.load()] == ['Kids']
    read = {key[len('silokodi.menu.'):]: value for key, value in home.items() if value}
    assert read['count'] == '1' and 'full' not in read
    assert (read['1.name'], read['1.icon'], read['1.opens'], read['1.rows'], read['1.entries']) == (
        'Kids', 'silo/bar_star.png', 'Pictures', '2', '1')
    # Kodi's library is listed as it is; an add-on's list through this add-on.
    assert read['1.row.1.native'] == ROW['path'] and '1.row.1.cached' not in read
    assert read['1.row.2.cached'] == CLIPS['path'] and '1.row.2.native' not in read
    assert (read['1.row.1.style'], read['1.row.1.target'], read['1.row.1.cards']) == ('poster', 'videos', 'Automatic')
    assert (read['1.sub.1.name'], read['1.sub.1.opens']) == ('Files', 'File manager')
    assert not [key for key in read if key.startswith('2.')]


def test_nothing_of_an_earlier_menu_is_left(home):
    menu.add_item(item('One', rows=[ROW]))
    menu.add_item(item('Two', entries=[{'name': 'A', 'action': 'noop2'}]))
    assert home['silokodi.menu.full'] == '1'
    menu.save([])
    menu.publish()
    assert {key: value for key, value in home.items() if value and key != 'silokodi.menu.count'} == {}


def test_the_bar_has_room_for_two(home):
    for name in ('One', 'Two', 'Three'):
        menu.add_item(item(name))
    assert [entry['name'] for entry in menu.load()] == ['One', 'Two']


def test_a_file_missing_or_broken_is_no_menu_and_an_odd_one_is_made_whole(home, tmp_path):
    assert menu.load() is None
    for text in ('', '{', '[]', '{"items": 3}'):
        (tmp_path / menu.SAVED).write_text(text)
        assert menu.load() is None
    (tmp_path / menu.SAVED).write_text(json.dumps({'items': [
        3, {'name': 'A', 'icon': 'nosuch', 'rows': [{'name': 'no path'}, dict(ROW, cards='round', target='moon')], 'entries': None}]}))
    found, = menu.load()
    assert (found['icon'], found['hidden'], found['action']) == ('', False, '')
    assert found['rows'] == [dict(ROW, cards='', target='videos')] and found['entries'] == []


def test_a_lock_left_behind_does_not_stop_a_press(home, tmp_path):
    lock = tmp_path / (menu.SAVED + '.lock')
    lock.mkdir()
    os.utime(str(lock), (1, 1))  # by a process Kodi ended long ago
    menu.add_item(item('One'))
    assert len(menu.load()) == 1 and not lock.exists()


def test_episodes_have_wide_cards_unless_chosen(home):
    assert menu.style_of(menu.clean_row(dict(ROW, type='episodes'))) == 'landscape'
    assert menu.style_of(menu.clean_row(dict(ROW, type='episodes', cards='poster'))) == 'poster'
    assert menu.style_of(menu.clean_row(CLIPS)) == 'poster'


def test_the_rows_kept_ready_are_the_menus(home, tmp_path, monkeypatch):
    rows = customrows.CustomRows(list_directory=lambda path: {}, saved=str(tmp_path / 'rows.json'))
    assert menu.row_paths() is None and rows.paths() == []
    menu.save([item('One', rows=[ROW, CLIPS, dict(CLIPS, target='music')]), item('Two', rows=[CLIPS])])
    assert menu.row_paths() == [CLIPS['path']] == rows.paths()


# ----- the Customise menu page's presses -----

def test_items_and_what_they_hold_are_moved_and_taken_out(home):
    menu.save([item('One', rows=[ROW, CLIPS]), item('Two')])
    menu.run({'do': 'move', 'item': '1', 'by': 'down'})
    assert [entry['name'] for entry in menu.load()] == ['Two', 'One']
    menu.run({'do': 'move', 'item': '1', 'by': 'up'})  # already first
    assert [entry['name'] for entry in menu.load()] == ['Two', 'One']
    menu.run({'do': 'list_move', 'item': '2', 'n': '2', 'by': 'up'})
    assert [row['name'] for row in menu.load()[1]['rows']] == ['Clips', 'New films']
    assert home['silokodi.menu.2.row.1.title'] == 'Clips'
    menu.run({'do': 'cards', 'item': '2', 'n': '1'})
    assert home['silokodi.menu.2.row.1.cards'] == 'Posters'
    menu.run({'do': 'cards', 'item': '2', 'n': '1'})
    assert home['silokodi.menu.2.row.1.style'] == 'landscape'
    menu.run({'do': 'cards', 'item': '2', 'n': '1'})
    assert home['silokodi.menu.2.row.1.cards'] == 'Automatic'
    menu.run({'do': 'list_remove', 'item': '2', 'n': '1'})
    assert [row['name'] for row in menu.load()[1]['rows']] == ['New films']
    menu.run({'do': 'hide', 'item': '1'})
    assert menu.load()[0]['hidden'] and home['silokodi.menu.1.hidden'] == '1'


@pytest.mark.parametrize('params', [
    {'do': 'list_remove', 'item': '1', 'n': '9'}, {'do': 'cards', 'item': '1', 'n': '9'}, {'do': 'list_move', 'item': '1', 'n': '1'},
    {'do': 'hide', 'item': '2'}, {'do': 'move', 'item': '2', 'by': 'up'}, {'do': 'delete', 'item': '2'}, {'do': 'name', 'item': '2'},
    {'do': 'icon', 'item': '2'}, {'do': 'list_change', 'item': '1', 'n': '4'}, {'do': 'nothing'}, {}])
def test_a_press_on_something_no_longer_there_changes_nothing(home, params):
    menu.save([item('One', rows=[ROW])])
    before = menu.load()
    menu.run(params)
    assert menu.load() == before


def test_an_item_is_deleted_only_when_asked_twice(home, monkeypatch):
    menu.save([item('One'), item('Two')])
    answers = [False, True]
    monkeypatch.setattr(menu.xbmcgui, 'Dialog', lambda: type('D', (), {'yesno': lambda *_: answers.pop(0)})())
    menu.run({'do': 'delete', 'item': '1'})
    assert len(menu.load()) == 2
    menu.run({'do': 'delete', 'item': '1'})
    assert [entry['name'] for entry in menu.load()] == ['Two']


def test_what_is_chosen_goes_where_it_was_asked_for(home, monkeypatch):
    chosen = {'name': 'Files', 'action': 'ActivateWindow(FileManager)', 'opens': 'File manager'}
    monkeypatch.setattr(menupicker, 'choose_action', lambda for_item=False: dict(chosen))
    monkeypatch.setattr(menupicker, 'choose_row', lambda: dict(ROW, target='videos'))
    menu.run({'do': 'add'})
    menu.run({'do': 'list_add', 'item': '1'})
    menu.run({'do': 'list_add', 'item': '1', 'of': 'sub'})
    found, = menu.load()
    assert (found['name'], [row['name'] for row in found['rows']], [entry['name'] for entry in found['entries']]) == (
        'Files', ['New films'], ['Files'])
    monkeypatch.setattr(menu, 'ask_name', lambda name: name + ' renamed')
    monkeypatch.setattr(menupicker, 'pick', lambda heading, options, current=None: options[0]['value'])
    menu.run({'do': 'name', 'item': '1'})
    menu.run({'do': 'list_change', 'item': '1', 'n': '1'})
    menu.run({'do': 'opens', 'item': '1'})  # keeps the item's own name
    found, = menu.load()
    assert (found['name'], found['rows'][0]['name'], found['rows'][0]['path']) == ('Files renamed', 'New films renamed', ROW['path'])
    monkeypatch.setattr(menupicker, 'choose_row', lambda: dict(CLIPS, target='videos', type=''))
    monkeypatch.setattr(menupicker, 'pick', lambda heading, options, current=None: options[1]['value'])
    menu.run({'do': 'list_change', 'item': '1', 'n': '1'})
    assert menu.load()[0]['rows'][0]['path'] == CLIPS['path']


def test_back_out_of_a_list_changes_nothing(home, monkeypatch):
    menu.save([item('One', rows=[ROW], entries=[{'name': 'A', 'action': 'Quit'}])])
    before = menu.load()
    monkeypatch.setattr(menupicker, 'pick', lambda *a, **k: None)
    monkeypatch.setattr(menu, 'ask_name', lambda name: None)
    for params in ({'do': 'add'}, {'do': 'opens', 'item': '1'}, {'do': 'icon', 'item': '1'}, {'do': 'name', 'item': '1'},
                   {'do': 'list_add', 'item': '1'}, {'do': 'list_change', 'item': '1', 'n': '1'},
                   {'do': 'list_change', 'item': '1', 'n': '1', 'of': 'sub'}):
        menu.run(params)
    assert menu.load() == before


def test_the_focus_goes_where_a_press_leaves_things(home, monkeypatch):
    focused = []
    monkeypatch.setattr(menu.xbmc, 'getCondVisibility', lambda condition: condition == 'Window.IsActive(1174)')
    monkeypatch.setattr(menu.xbmc, 'executebuiltin', lambda what: focused.append(what))
    monkeypatch.setattr(menu.xbmcgui, 'Dialog', lambda: type('D', (), {'yesno': lambda *_: True})())
    monkeypatch.setattr(menupicker, 'choose_row', lambda: dict(ROW))
    menu.save([item('One', rows=[dict(ROW, name=str(n)) for n in range(4)]), item('Two')])
    for params, wanted in (
            ({'do': 'move', 'item': '1', 'by': 'down'}, 11752), ({'do': 'move', 'item': '2', 'by': 'up'}, 11751),
            ({'do': 'list_move', 'item': '1', 'n': '1', 'by': 'down'}, 10023),  # Down again
            ({'do': 'list_move', 'item': '1', 'n': '3', 'by': 'down'}, 10042),  # last: only Up
            ({'do': 'list_move', 'item': '1', 'n': '3', 'by': 'up'}, 10022),
            ({'do': 'list_move', 'item': '1', 'n': '2', 'by': 'up'}, 10013),  # first: only Down
            ({'do': 'list_remove', 'item': '1', 'n': '2'}, 10020), ({'do': 'list_remove', 'item': '1', 'n': '3'}, 10020),
            ({'do': 'list_remove', 'item': '1', 'n': '1'}, 10010), ({'do': 'list_remove', 'item': '1', 'n': '1'}, 10090),
            ({'do': 'list_add', 'item': '2'}, 20010), ({'do': 'delete', 'item': '2'}, 11741), ({'do': 'delete', 'item': '1'}, 11749)):
        menu.run(params)
        assert focused[-1] == 'SetFocus(%d)' % wanted, params


# ----- Home's page follows -----

def test_homes_page_follows_the_item_it_shows(home, monkeypatch):
    menu.save([item('One', rows=[ROW, CLIPS]), item('Two', rows=[CLIPS])])
    home.update({'silo.page': 'custom', 'silo.custom.button': '9031'})
    menu.run({'do': 'list_move', 'item': '1', 'n': '1', 'by': 'down'})
    assert (home['silo.custom.1.title'], home['silo.custom.2.title'], home['silo.custom.3.path']) == ('Clips', 'New films', '')
    menu.run({'do': 'list_move', 'item': '2', 'n': '1', 'by': 'down'})  # the other item's: not Home's
    assert home['silo.custom.1.title'] == 'Clips' and home['silo.custom.2.title'] == 'New films'
    menu.run({'do': 'move', 'item': '1', 'by': 'down'})
    assert home['silo.custom.button'] == '9032' and home['silo.custom.2.title'] == 'New films'
    monkeypatch.setattr(menu.xbmcgui, 'Dialog', lambda: type('D', (), {'yesno': lambda *_: True})())
    menu.run({'do': 'delete', 'item': '1'})  # the one before it
    assert home['silo.custom.button'] == '9031' and home['silo.page'] == 'custom'
    menu.run({'do': 'hide', 'item': '1'})
    assert home['silo.page'] == 'home'


def test_homes_page_goes_with_its_item(home, monkeypatch):
    menu.save([item('One', rows=[ROW]), item('Two')])
    home.update({'silo.page': 'custom', 'silo.custom.button': '9031'})
    monkeypatch.setattr(menu.xbmcgui, 'Dialog', lambda: type('D', (), {'yesno': lambda *_: True})())
    menu.run({'do': 'delete', 'item': '1'})
    assert home['silo.page'] == 'home'


# ----- in words -----

@pytest.mark.parametrize('action, words', [
    ('ActivateWindow(Pictures)', 'Pictures'), ('ActivateWindow(Videos,"videodb://movies/titles/",return)', 'Videos'),
    ('ActivateWindow(Videos,plugin://plugin.video.example/,return)', 'Example TV'),
    ('ActivateWindow(Videos,"plugin://plugin.video.example/?a=b,c",return)', 'Example TV › …'),
    ('RunAddon(script.example)', 'Example Script'), ('RunAddon(script.gone)', 'script.gone'),
    ('RunPlugin(plugin://plugin.video.example/?mode=x)', 'Example TV › …'), ('Powerdown', 'Powerdown'),
    ('ActivateWindow(1190)', 'ActivateWindow(1190)'), ('noop', ''), ('', '')])
def test_an_action_in_words(home, action, words):
    assert menu.describe(action) == words


def test_arguments_split_as_kodi_does():
    assert menu.arguments('Videos,"a,\\"b\\",c",return') == ['Videos', 'a,"b",c', 'return']
    assert menu.arguments('f(1,2),3') == ['f(1,2)', '3'] and menu.arguments('') == []
    path = 'smb://nas/a "b" \\c,d/'
    assert menu.arguments(menu.quoted(path)) == [path]


def test_a_label_loses_its_colours():
    assert menu.plain('[COLOR red]Hot[/COLOR] [B]clips[/B][CR](new) [Live]') == 'Hot clips (new) [Live]'


# ----- hold OK on a folder -----

class Item(object):
    def __init__(self, path, label):
        self.path, self.label = path, label

    def getPath(self):
        return self.path

    def getLabel(self):
        return self.label


def test_a_folder_becomes_an_item_a_row_or_an_entry(home, monkeypatch):
    offered = []

    def pick(heading, options, current=None):
        offered.append([option['value'] for option in options])
        return wanted
    monkeypatch.setattr(menupicker, 'pick', pick)
    clips = Item(CLIPS['path'], '[B]Clips[/B]')
    wanted = ('item', 0)
    menu.add_here(clips)
    assert offered == [[('item', 0), ('power', 0)]]
    found, = menu.load()
    assert (found['name'], found['action'], found['opens']) == (
        'Clips', 'ActivateWindow(Videos,"%s",return)' % CLIPS['path'], 'Example TV › Clips')
    wanted = ('row', 0)
    menu.add_here(clips)
    wanted = ('entry', 0)
    menu.add_here(clips)
    found, = menu.load()
    assert found['rows'] == [dict(CLIPS, target='videos', type='', cards='')]
    assert found['entries'] == [{'name': 'Clips', 'action': found['action'], 'opens': 'Example TV › Clips'}]
    wanted = None
    menu.save([item('One'), item('Two', rows=[ROW] * 6)])
    menu.add_here(clips)
    assert offered[-1] == [('row', 0), ('entry', 0), ('entry', 1), ('power', 0)]  # no place in the bar, no room for a row


def test_a_script_runs_and_has_no_rows(home, monkeypatch):
    offered = []
    monkeypatch.setattr(menupicker, 'pick', lambda heading, options, current=None: offered.append(options) or options[0]['value'])
    menu.add_here(Item('script://script.example/', 'Example Script'))
    menu.add_here(Item('script://script.example/', 'Example Script'))
    assert [option['value'] for option in offered[1]] == [('item', 0), ('entry', 0), ('power', 0)]
    assert (menu.load()[0]['action'], menu.load()[0]['opens']) == ('RunAddon(script.example)', 'Example Script')


# ----- choosing -----

def chooser(monkeypatch, *wanted):
    """Dialog().select answering with the option of each label in turn (None: Back); what each list offered."""
    seen, answers = [], list(wanted)

    class Listed(object):
        def __init__(self, label, label2='', offscreen=False):
            self.label = label

        def setArt(self, art):
            self.art = art

    class Dialog(object):
        def select(self, heading, items, preselect=-1, useDetails=False):
            seen.append((heading, [entry.label for entry in items]))
            want = answers.pop(0)
            return -1 if want is None else [entry.label for entry in items].index(want)

        def notification(self, *_):
            pass
    monkeypatch.setattr(menupicker.xbmcgui, 'ListItem', Listed)
    monkeypatch.setattr(menupicker.xbmcgui, 'Dialog', Dialog)
    return seen


def kodi_answers(monkeypatch, answers):
    def ask(method, **params):
        found = answers.get(params.get('directory') or params.get('content') or method)
        return found
    monkeypatch.setattr(menupicker.kodi, 'jsonrpc', ask)
    monkeypatch.setattr(menupicker.kodi, 'notify', lambda *a, **k: None)


ADDONS = {'video': {'addons': [{'addonid': 'plugin.video.other', 'name': 'zeta'}, {'addonid': 'plugin.video.example', 'name': 'Example TV'}]},
          'executable': {'addons': [{'addonid': 'script.example', 'name': 'Example Script'}]},
          'plugin://plugin.video.example/': {'files': [
              {'label': 'Sport', 'file': 'plugin://plugin.video.example/?list=sport', 'filetype': 'directory'},
              {'label': 'Trailer', 'file': 'plugin://plugin.video.example/?play=1', 'filetype': 'file'}]},
          'plugin://plugin.video.example/?list=sport': {'files': []}}


def test_a_folder_inside_an_addon(home, monkeypatch):
    kodi_answers(monkeypatch, ADDONS)
    seen = chooser(monkeypatch, 'Add-ons', '?1037', 'Example TV', 'Sport', '#30396')
    found = menupicker.choose_action()
    assert found == {'name': 'Sport', 'action': 'ActivateWindow(Videos,"plugin://plugin.video.example/?list=sport",return)',
                     'opens': 'Example TV › Sport'}
    assert seen[2][1] == ['Example TV', 'zeta'] and seen[3] == ('Example TV', ['#30396', 'Sport', 'Trailer'])


def test_something_to_play_is_for_an_item_not_a_row(home, monkeypatch):
    kodi_answers(monkeypatch, ADDONS)
    chooser(monkeypatch, 'Add-ons', '?1037', 'Example TV', 'Trailer')
    assert menupicker.choose_action()['action'] == 'PlayMedia("plugin://plugin.video.example/?play=1")'
    seen = chooser(monkeypatch, 'Add-ons', '?1037', 'Example TV', '#30396')
    assert menupicker.choose_row() == {'name': 'Example TV', 'path': 'plugin://plugin.video.example/', 'target': 'videos', 'type': ''}
    assert seen[1][1] == ['?1037', '?1038', '?1039']  # programs list nothing
    assert seen[3][1] == ['#30396', 'Sport']


def test_back_goes_up_one_list_at_a_time(home, monkeypatch):
    kodi_answers(monkeypatch, ADDONS)
    seen = chooser(monkeypatch, 'Add-ons', '?1037', 'Example TV', 'Sport', None, None, None, None, None)
    assert menupicker.choose_action() is None
    assert [heading for heading, _ in seen] == ['#30380', 'Add-ons', '?1037', 'Example TV', 'Sport', 'Example TV', '?1037', 'Add-ons',
                                                '#30380']


def test_a_program_and_a_page(home, monkeypatch):
    kodi_answers(monkeypatch, ADDONS)
    chooser(monkeypatch, 'Add-ons', 'Programs', 'Example Script')
    assert menupicker.choose_action() == {'name': 'Example Script', 'action': 'RunAddon(script.example)', 'opens': 'Example Script'}
    chooser(monkeypatch, '#30382', 'File manager')
    assert menupicker.choose_action() == {'name': 'File manager', 'action': 'ActivateWindow(FileManager)', 'opens': 'File manager'}


def test_a_folder_that_cannot_be_listed_can_still_be_used_or_left(home, monkeypatch):
    kodi_answers(monkeypatch, {'Files.GetSources': {'sources': [{'label': 'NAS', 'file': 'nfs://nas.example/films/'}]}})
    chooser(monkeypatch, 'Videos', 'NAS', '#30396')
    assert menupicker.choose_row() == {'name': 'NAS', 'path': 'nfs://nas.example/films/', 'target': 'videos', 'type': ''}
    chooser(monkeypatch, 'Videos', 'Playlists' if 136 in STRINGS else '?136', None, None)  # none there: back to the list
    assert menupicker.choose_row() is None


def test_a_playlist_is_a_row(home, monkeypatch):
    path = 'special://profile/playlists/video/best.xsp'
    kodi_answers(monkeypatch, {'special://profile/playlists/video/': {'files': [{'label': 'Best', 'file': path, 'filetype': 'file'}]}})
    chooser(monkeypatch, 'Videos', '?136', 'Best')
    assert menupicker.choose_row() == {'name': 'Best', 'path': path, 'target': 'videos', 'type': ''}
    chooser(monkeypatch, 'Videos', '?136', 'Best')
    assert menupicker.choose_action()['action'] == 'ActivateWindow(Videos,"%s",return)' % path


# ----- a menu brought over from Skin Shortcuts -----

def old_files(tmp_path, files):
    folder = tmp_path / 'addon_data' / 'script.skinshortcuts'
    folder.mkdir(parents=True)
    for name, text in files.items():
        (folder / name).write_text(text, encoding='utf-8')


def shortcut(label, action, more=''):
    return '<shortcut><defaultID>x</defaultID><label>%s</label><label2>Common</label2><icon>a.png</icon><thumb />' \
           '<action>%s</action>%s</shortcut>' % (label, action, more)


VERSION2 = {
    'skin.silo.skyline-mainmenu.DATA.xml': '<shortcuts>%s%s</shortcuts>' % (
        shortcut('My stuff', 'ActivateWindow(Videos,&quot;plugin://plugin.video.example/?a=1&amp;b=2&quot;,return)'),
        shortcut('7', 'noop', '<disabled>True</disabled>')),
    'skin.silo.skyline-mystuff.DATA.xml': '<shortcuts>%s%s</shortcuts>' % (
        shortcut('10001', 'ActivateWindow(Programs,Addons,return)'), shortcut('Gone', 'Quit', '<disabled>True</disabled>')),
    'skin.silo.skyline.properties': json.dumps([
        ['mainmenu', 'mystuff', 'translatedPath', 'ActivateWindow(Videos,"plugin://plugin.video.example/?a=1&b=2",return)'],
        ['mainmenu', 'mystuff', 'widgetPath', 'plugin://plugin.video.example/?list=1&reload=$INFO[Window(Home).Property(x)]'],
        ['mainmenu', 'mystuff', 'widgetName', 'Clips'], ['mainmenu', 'mystuff', 'widgetTarget', 'videos'],
        ['mainmenu', 'mystuff', 'widgetPath.3', 'videodb://recentlyaddedepisodes/'],
        ['mainmenu', 'mystuff', 'widgetName.3', '20387'], ['mainmenu', 'mystuff', 'widgetType.3', 'episodes'],
        ['mainmenu', 'mystuff', 'widgetStyle.3', 'poster'],
        ['mainmenu', '7', 'widgetPath', 'videodb://movies/titles/'], ['mainmenu', '7', 'widgetName', '342'],
        ['mystuff', 'programs', 'icon', 'x.png']])}
VERSION3 = {'skin.silo.skyline.userdata.json': json.dumps({'menus': {
    'mainmenu': {'items': [
        {'name': 'b', 'label': '$LOCALIZE[7]', 'actions': [{'action': 'ActivateWindow(FileManager)'}], 'position': 1, 'disabled': True},
        {'name': 'a', 'label': 'Mine', 'actions': [{'action': 'Quit', 'condition': 'x'}, {'action': 'ActivateWindow(Pictures)'}], 'position': 0,
         'properties': {'widgetPath': 'videodb://recentlyaddedepisodes/', 'widgetLabel': '$LOCALIZE[20387]', 'widgetType': 'episodes',
                        'widgetTarget': 'videos', 'widgetStyle': 'landscape'}}]},
    'mainmenu/a': {'items': [{'name': 's', 'label': '$LOCALIZE[10001]', 'actions': [{'action': 'ActivateWindow(Programs,Addons,return)'}]}]}}})}


def test_a_menu_made_with_version_2(home, tmp_path):
    old_files(tmp_path, VERSION2)
    menu.start(True)
    first, second = menu.load()
    assert (first['name'], first['action'], first['hidden']) == (
        'My stuff', 'ActivateWindow(Videos,"plugin://plugin.video.example/?a=1&b=2",return)', False)
    assert first['rows'] == [
        {'name': 'Clips', 'path': 'plugin://plugin.video.example/?list=1', 'type': '', 'target': 'videos', 'cards': ''},
        {'name': 'Recently added episodes', 'path': 'videodb://recentlyaddedepisodes/', 'type': 'episodes', 'target': 'videos',
         'cards': 'poster'}]
    assert first['entries'] == [{'name': 'Programs', 'action': 'ActivateWindow(Programs,Addons,return)', 'opens': ''}]
    assert (second['name'], second['action'], second['hidden'], len(second['rows'])) == ('File manager', '', True, 1)
    assert home['silokodi.menu.on'] == '1' and home['silokodi.menu.1.name'] == 'My stuff'


def test_a_menu_made_with_version_3(home, tmp_path):
    old_files(tmp_path, VERSION3)
    first, second = menu.start(True)
    assert (first['name'], first['action'], first['rows'][0]['name'], first['rows'][0]['cards']) == (
        'Mine', 'ActivateWindow(Pictures)', 'Recently added episodes', 'landscape')
    assert [entry['name'] for entry in first['entries']] == ['Programs']
    assert (second['name'], second['hidden']) == ('File manager', True)


@pytest.mark.parametrize('kodi_version, name', [('21.3 (21.3.0)', 'My stuff'), ('22.0-RC2', 'Mine')])
def test_with_both_the_one_for_this_kodi(home, tmp_path, monkeypatch, kodi_version, name):
    old_files(tmp_path, dict(VERSION2, **VERSION3))
    monkeypatch.setattr(oldmenu.xbmc, 'getInfoLabel', lambda label: kodi_version)
    assert menu.start(True)[0]['name'] == name


def test_it_comes_over_once(home, tmp_path):
    old_files(tmp_path, VERSION2)
    menu.start(True)
    menu.save([])  # every item deleted since
    assert menu.start(True) == [] and menu.load() == []


def test_no_old_menu_or_a_broken_one_starts_empty(home, tmp_path):
    assert menu.start(False) == [] and menu.load() is None and home['silokodi.menu.on'] == ''
    old_files(tmp_path, {'skin.silo.skyline-mainmenu.DATA.xml': '<shortcuts><short', 'skin.silo.skyline.userdata.json': '{"menus": 3}'})
    assert menu.start(True) == [] and menu.load() is None


@pytest.mark.parametrize('saved, read', [
    ('My own', 'My own'), ('7', 'File manager'), ('$LOCALIZE[7]', 'File manager'), ('::LOCAL::7', 'File manager'), ('$NUMBER[7]', 'File manager'),
    ('$SKIN[31000|skin.x|Its words]', 'Its words'), ('32022', '32022'), ('$ADDON[script.gone 32022]', '$ADDON[script.gone 32022]'), ('', ''),
    ('24 hours', '24 hours')])
def test_saved_labels(home, saved, read):
    assert oldmenu.label(saved) == read


def test_holding_ok_on_an_item_in_the_bar_opens_its_settings(home, monkeypatch):
    props, ran = {}, []
    monkeypatch.setattr(context.kodi, 'set_property', props.__setitem__)
    monkeypatch.setattr(context.xbmc, 'getInfoLabel', lambda label: '9032' if label == 'System.CurrentControlID' else '')
    monkeypatch.setattr(context.xbmc, 'executebuiltin', ran.append)
    context.home_menu()
    assert ran == ['ActivateWindow(1174)']
    assert props == {'menu.item': '2', 'menu.from': 'bar'}  # and Back from them returns to it


def test_a_long_name_has_a_short_one_for_a_full_bar(home):
    values = menu.values([item('Music videos'), item('Stuff')])
    assert values['1.name'] == 'Music videos' and values['1.short'] == 'Mu\u2026'
    assert values['2.short'] == ''  # it fits
    assert menu.shortened('Kids') == '' and menu.shortened('') == ''
    assert menu.shortened('In a list') == 'In\u2026'  # no space before the dots
