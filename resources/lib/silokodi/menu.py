# -*- coding: utf-8 -*-
"""The user's own items in Skyline's menu bar: what each opens, how it shows
(its name or an icon), the rows its page lists and its submenu.

Kept in menu.json and handed to the skin as Home properties
(silokodi.menu.<place>...), so a change shows as it's made: the skin's files
stay as they are and nothing reloads. Skyline's Customise menu page draws
those properties and calls run() for each press; menupicker.py asks what an
item opens or a row lists, and oldmenu.py brings over a menu made with Skin
Shortcuts."""
import json
import os
import re
import time

import xbmc
import xbmcaddon
import xbmcgui

from . import fileio, kodi
from .customrows import cacheable, row_path

SAVED = 'menu.json'
PLACES = 2  # the bar's room beside Skyline's own tabs (its build_home.py CUSTOM_SLOTS)
ROWS = 6  # an item's page (its WIDGETS)
ENTRIES = 8  # a submenu (its CUSTOM_SUB_MAX)
FIRST_TAB = 9031  # the first item's button on Skyline's Home (its CUSTOM_IDS)
EDITOR = 1174  # Skyline's Customise menu page
# How a row's cards can be drawn; '' leaves it to what the row lists.
CARDS = ('', 'poster', 'landscape')
CARD_STRINGS = {'': 30391, 'poster': 30389, 'landscape': 30390}
# The bar's icons (Skyline's silo/bar_<name>.png), each with its name's string.
ICONS = tuple((name, 30400 + n) for n, name in enumerate((
    'star', 'heart', 'bookmark', 'film', 'tv', 'music', 'pictures', 'games', 'sport', 'play', 'apps', 'collection',
    'sparkle', 'list')))
TARGETS = ('videos', 'music', 'pictures', 'programs')
LOCK_MOST = 5  # seconds: a lock older than this was left by a process Kodi ended
# A label's own colours and styles, which the bar has no use for.
STYLED = re.compile(r'\[/?(?:COLOR|B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE)\b[^\]]*\]', re.I)


def plain(label):
    return ' '.join(STYLED.sub('', label or '').replace('[CR]', ' ').split())


def icon_file(name):
    return 'silo/bar_%s.png' % name if name else ''


# ----- the file -----

def saved_path():
    return os.path.join(kodi.profile_dir(), SAVED)


def text(value):
    return value if isinstance(value, str) else ''


def clean_row(row):
    return {'name': text(row.get('name')), 'path': text(row.get('path')), 'type': text(row.get('type')),
            'target': row.get('target') if row.get('target') in TARGETS else 'videos',
            'cards': row.get('cards') if row.get('cards') in CARDS else ''}


def clean_entry(entry):
    return {'name': text(entry.get('name')), 'action': text(entry.get('action')), 'opens': text(entry.get('opens'))}


def clean_item(item):
    """An item with every field, whatever the file (or an older version) left out."""
    out = clean_entry(item)
    out.update(icon=item.get('icon') if item.get('icon') in [name for name, _ in ICONS] else '',
               hidden=bool(item.get('hidden')),
               rows=[clean_row(row) for row in item.get('rows') or [] if isinstance(row, dict) and row.get('path')][:ROWS],
               entries=[clean_entry(entry) for entry in item.get('entries') or []
                        if isinstance(entry, dict) and entry.get('action')][:ENTRIES])
    return out


def load():
    """The items, or None with no menu saved yet."""
    try:
        with open(saved_path(), encoding='utf-8') as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        return None
    items = saved.get('items') if isinstance(saved, dict) else None
    if not isinstance(items, list):
        return None
    return [clean_item(item) for item in items if isinstance(item, dict)][:PLACES]


def save(items):
    fileio.write_json(saved_path(), {'version': 1, 'items': items})


def row_paths():
    """Every row's address, for customrows.py to keep listed; None with no menu to read."""
    items = load()
    if items is None:
        return None
    paths = []
    for item in items:
        for row in item['rows']:
            if kept(row) and row_path(row['path']) not in paths:
                paths.append(row_path(row['path']))
    return paths


class changing(object):
    """Held while the menu is read, changed and saved: Kodi runs each press in
    a process of its own, and two quick ones would each save over the other."""

    def __init__(self, path=None):
        self.path = (path or saved_path()) + '.lock'

    def __enter__(self):
        for _ in range(100):
            try:
                os.mkdir(self.path)
                return self
            except OSError:
                try:
                    if time.time() - os.path.getmtime(self.path) > LOCK_MOST:
                        os.rmdir(self.path)
                        continue
                except OSError:
                    pass  # just released
                xbmc.sleep(50)
        return self  # five seconds: better saved unheld than a press that does nothing

    def __exit__(self, *_):
        try:
            os.rmdir(self.path)
        except OSError:
            pass
        return False


def change(edit):
    """Run edit(items) on the menu as it now is, save it and show it. edit
    returns False when there was nothing to do."""
    with changing():
        items = load() or []
        before = [item['name'] for item in items]
        if edit(items) is False:
            return items
        save(items)
    publish(items)
    kodi.log('Menu: %d items (%d before)' % (len(items), len(before)))
    return items


# ----- what the skin reads -----

def kept(row):
    """Whether the row goes through customrows.py: an add-on's list or a
    folder of videos, which are slow to list. Kodi's library is quick, and its
    items need their own ids; music and pictures it would list as videos."""
    return row['target'] == 'videos' and cacheable(row['path'])


def style_of(row):
    return row['cards'] or ('landscape' if row['type'] == 'episodes' else 'poster')


def row_values(row):
    """A row as Home's page reads it (silo.custom.<row>.<field>)."""
    path = row['path']
    return {'title': row['name'], 'path': path, 'native': '' if kept(row) else path,
            'cached': path if kept(row) else '', 'style': style_of(row), 'target': row['target']}


ROW_FIELDS = ('title', 'path', 'native', 'cached', 'style', 'target')
NO_ROW = dict.fromkeys(ROW_FIELDS, '')
# A name's room in the bar with every tab in it, and letters' widths in the bar's font (Inter), both in hundredths of
# the text's height.
SHORT_ROOM = 253
WIDTHS = {letter: width for letters, width in (
    ("ijl I.,:!t;'()|", 33), ('fr1/-', 43), ('mwMW\u2026', 95), ('ABCDGHKNOPQRSTUVXYZ&+', 74)) for letter in letters}


def shortened(name):
    """The name cut to the bar's room when every tab leaves it that little; '' when it fits. A little early rather
    than late: the bar scrolls once it's too full. Kodi can't: it knows a width for a button, not two."""
    def width(text):
        return sum(WIDTHS.get(letter, 60) for letter in text)
    if width(name) <= SHORT_ROOM:
        return ''
    cut = name
    while cut and width(cut + '\u2026') > SHORT_ROOM:
        cut = cut[:-1]
    return cut.rstrip() + '\u2026'


def values(items):
    """{property: value} for every place, the empty ones too, so nothing of an earlier menu is left."""
    out = {'count': str(len(items)), 'full': '1' if len(items) >= PLACES else ''}
    for place in range(1, PLACES + 1):
        item = items[place - 1] if place <= len(items) else clean_item({})
        rows, entries = item['rows'], item['entries']
        out.update({'%d.%s' % (place, key): value for key, value in (
            ('name', item['name']), ('short', shortened(item['name'])), ('icon', icon_file(item['icon'])), ('hidden', '1' if item['hidden'] else ''),
            ('action', item['action']), ('opens', item['opens'] or describe(item['action'])),
            ('rows', str(len(rows)) if rows else ''), ('entries', str(len(entries)) if entries else ''))})
        for n in range(1, ROWS + 1):
            row = rows[n - 1] if n <= len(rows) else None
            for key, value in (row_values(row) if row else NO_ROW).items():
                out['%d.row.%d.%s' % (place, n, key)] = value
            out['%d.row.%d.cards' % (place, n)] = kodi.string(CARD_STRINGS[row['cards']]) if row else ''
        for n in range(1, ENTRIES + 1):
            entry = entries[n - 1] if n <= len(entries) else clean_entry({})
            for key in ('name', 'action'):
                out['%d.sub.%d.%s' % (place, n, key)] = entry[key]
            out['%d.sub.%d.opens' % (place, n)] = entry['opens'] or describe(entry['action'])
    return out


def publish(items=None):
    items = (load() or []) if items is None else items
    for key, value in values(items).items():
        kodi.set_property('menu.%s' % key, value)
    return items


def show_page(items, place):
    """Home's page for the item at place (None: its item has gone), when it's
    the page Home is on: the rows it copied as it opened are written again, so
    a change shows there too."""
    home = xbmcgui.Window(10000)
    if home.getProperty('silo.page') != 'custom':
        return
    item = items[place] if place is not None and place < len(items) else None
    if not item or item['hidden'] or not item['rows']:
        home.setProperty('silo.page', 'home')
        return
    home.setProperty('silo.custom.button', str(FIRST_TAB + place))
    for n in range(1, ROWS + 1):
        for key, value in (row_values(item['rows'][n - 1]) if n <= len(item['rows']) else NO_ROW).items():
            home.setProperty('silo.custom.%d.%s' % (n, key), value)


def shown_place():
    """The place (from 0) of the item whose page Home is on, or None."""
    button = xbmcgui.Window(10000).getProperty('silo.custom.button')
    return int(button) - FIRST_TAB if button.isdigit() else None


# ----- in words -----

WINDOWS = {'videos': 3, 'music': 2, 'pictures': 1, 'programs': 10001, 'filemanager': 7, 'settings': 5, 'weather': 8,
           'favouritesbrowser': 1036, 'favourites': 1036, 'games': 15016, 'tvguide': 19069, 'tvchannels': 19019,
           'tvrecordings': 19017, 'radioguide': 19069, 'radiochannels': 19019, 'radiorecordings': 19017,
           'addonbrowser': 24001, 'skinsettings': 20077, 'systeminfo': 130, 'musicplaylist': 136}
CALL = re.compile(r'^\s*([\w.]+)\s*(?:\((.*)\))?\s*$', re.S)


def arguments(inside):
    """A builtin's arguments, split as Kodi does: not at a comma in quotes or brackets."""
    out, word, quoted, depth, escaped = [], '', False, 0, False
    for letter in inside or '':
        if escaped:
            word, escaped = word + letter, False
            continue
        if letter == '\\' and quoted:
            escaped = True
            continue
        if letter == '"':
            quoted = not quoted
            continue
        if not quoted:
            depth += letter == '('
            depth -= letter == ')'
            if letter == ',' and depth <= 0:
                out.append(word.strip())
                word = ''
                continue
        word += letter
    return out + [word.strip()] if inside else []


def quoted(path):
    return '"%s"' % path.replace('\\', '\\\\').replace('"', '\\"')


def addon_name(addon_id):
    try:
        return plain(xbmcaddon.Addon(addon_id).getAddonInfo('name')) or addon_id
    except Exception:  # not installed, or turned off
        return addon_id


def describe(action):
    """What a builtin opens, in words: an add-on's or a page's name. One Kodi
    has no name for stays as it is."""
    found = CALL.match(action or '')
    if not found or action == 'noop':
        return ''
    name, args = found.group(1).lower(), arguments(found.group(2))
    where = next((arg for arg in args if '://' in arg), '')
    if where.startswith('plugin://'):
        addon_id, _, folder = where[len('plugin://'):].partition('/')
        return '%s › …' % addon_name(addon_id) if folder else addon_name(addon_id)
    if name in ('runaddon', 'runscript') and args:
        return addon_name(args[0])
    if name in ('activatewindow', 'replacewindow') and args:
        string = WINDOWS.get(args[0].lower())
        if string:
            return xbmc.getLocalizedString(string)
    return action


def opens_folder(path, target):
    """The builtin that opens a folder or a list, as Kodi's favourites do."""
    if path.startswith('script://'):
        return 'RunAddon(%s)' % path[len('script://'):].split('/', 1)[0]
    if target == 'programs' and path.startswith('plugin://') and not path[len('plugin://'):].partition('/')[2]:
        return 'RunAddon(%s)' % path[len('plugin://'):].strip('/')
    return 'ActivateWindow(%s,%s,return)' % (target.capitalize(), quoted(path))


# ----- changes (each press on the Customise menu page) -----

def swap(things, n, by):
    if not (0 <= n < len(things) and 0 <= n + by < len(things)):
        return False
    things[n], things[n + by] = things[n + by], things[n]
    return True


def ask_name(name):
    """A new name from the keyboard, or None: Back, or nothing typed."""
    keyboard = xbmc.Keyboard(name, kodi.string(30386))
    keyboard.doModal()
    return (keyboard.getText().strip() or None) if keyboard.isConfirmed() else None


# The Customise menu page's controls (Skyline's build_menu.py), for the focus to follow what a press changed.
ITEM_LINES, ITEM_ARROWS, ADD_ITEM = EDITOR * 10, EDITOR * 10 + 10, EDITOR * 10 + 9
UP, DOWN = 2, 3  # a line's arrows (line_id's part)


def line_id(place, field, n, part=0):
    """A row's line, or a submenu entry's (n from 0; None: the line that adds one)."""
    return (place + 1) * 10000 + (1000 if field == 'entries' else 0) + (9 if n is None else n + 1) * 10 + part


def focus(control_id):
    if xbmc.getCondVisibility('Window.IsActive(%d)' % EDITOR):
        xbmc.sleep(60)  # the page draws the change first: it can't focus what wasn't there
        xbmc.executebuiltin('SetFocus(%d)' % control_id)


def add_item(new):
    """A new item at the end, when the bar has room for it."""
    def edit(items):
        if len(items) >= PLACES:
            return False
        items.append(clean_item(new))
    return change(edit)


def on_item(place, edit):
    """edit(item) for the item at place."""
    return change(lambda items: edit(items[place]) if 0 <= place < len(items) else False)


def on_list(place, field, edit):
    """edit(list) for an item's rows or entries, then Home's page again if it's the one showing."""
    items = on_item(place, lambda item: edit(item[field]))
    if field == 'rows' and shown_place() == place:
        show_page(items, place)
    return items


def add_to_list(place, field, new, most):
    def edit(things):
        if len(things) >= most:
            return False
        things.append(new)
    return on_list(place, field, edit)


def set_in(place, field, n, new):
    def edit(things):
        if not 0 <= n < len(things):
            return False
        things[n].update(new)
    return on_list(place, field, edit)


def remove_from(place, field, n):
    return on_list(place, field, lambda things: things.pop(n) and None if 0 <= n < len(things) else False)


def move_item(place, by):
    """The item one place along, Home's page following the item it shows."""
    shown = shown_place()
    items = change(lambda items: swap(items, place, by))
    if len(items) > 1 and 0 <= place + by < len(items):
        if shown in (place, place + by):
            show_page(items, 2 * place + by - shown)
        focus(ITEM_ARROWS + place + by + 1)
    return items


def delete_item(place):
    items = load() or []
    if not 0 <= place < len(items):
        return
    if not xbmcgui.Dialog().yesno(kodi.string(30384) % items[place]['name'], kodi.string(30385)):
        return
    shown, name = shown_place(), items[place]['name']
    items = change(lambda now: now.pop(place) and None if place < len(now) and now[place]['name'] == name else False)
    if shown is not None:
        show_page(items, None if shown == place else shown - (shown > place))
    return items


def choose_icon(place):
    """How the item shows in the bar: its name, or one of the icons."""
    items = load() or []
    if not 0 <= place < len(items):
        return
    from .menupicker import pick
    options = [{'label': kodi.string(30387), 'label2': items[place]['name'], 'icon': 'silo/bar_list.png', 'value': ''}]
    options += [{'label': kodi.string(string), 'icon': icon_file(name), 'value': name} for name, string in ICONS]
    chosen = pick(kodi.string(30388), options, items[place]['icon'])
    if chosen is not None:
        on_item(place, lambda item: item.update(icon=chosen))


def rename(place, field='', n=0):
    items = load() or []
    if not 0 <= place < len(items):
        return
    if field and not 0 <= n < len(items[place][field]):
        return
    name = ask_name(items[place][field][n]['name'] if field else items[place]['name'])
    if name is None:
        return
    if field:
        set_in(place, field, n, {'name': name})
    else:
        on_item(place, lambda item: item.update(name=name))


def change_listed(place, field, n):
    """OK on a row or a submenu entry: another name, or something else in its place."""
    from . import menupicker
    items = load() or []
    if not (0 <= place < len(items) and 0 <= n < len(items[place][field])):
        return
    chosen = menupicker.pick(items[place][field][n]['name'], [
        {'label': kodi.string(30386), 'icon': 'silo/bar_list.png', 'value': 'name'},
        {'label': kodi.string(30392 if field == 'rows' else 30393), 'icon': 'silo/bar_apps.png', 'value': 'other'}])
    if chosen == 'name':
        rename(place, field, n)
    elif chosen == 'other':
        new = menupicker.choose_row() if field == 'rows' else menupicker.choose_action()
        if new:
            set_in(place, field, n, clean_row(new) if field == 'rows' else clean_entry(new))


def run(params):
    """A press on the Customise menu page: do, and the place, row or entry it's for (from 1)."""
    from . import menupicker, powermenu
    do = params.get('do') or ''
    if do.startswith('power_'):  # the power menu's entries
        return powermenu.run(do[len('power_'):], int(params.get('n') or 0), params.get('by') == 'up')
    place, n = (int(params.get(key) or 0) - 1 for key in ('item', 'n'))
    by = -1 if params.get('by') == 'up' else 1
    field = 'entries' if params.get('of') == 'sub' else 'rows'
    if do == 'add':
        new = menupicker.choose_action(for_item=True)
        if new:
            focus(ITEM_LINES + len(add_item(new)))
    elif do == 'opens':
        new = menupicker.choose_action()
        if new:
            on_item(place, lambda item: item.update(action=new['action'], opens=new['opens']))
    elif do == 'name':
        rename(place)
    elif do == 'icon':
        choose_icon(place)
    elif do == 'hide':
        items = on_item(place, lambda item: item.update(hidden=not item['hidden']))
        if shown_place() == place:
            show_page(items, place)
    elif do == 'move':
        move_item(place, by)
    elif do == 'delete':
        items = delete_item(place)
        if items is not None:
            focus(ITEM_LINES + min(place + 1, len(items)) if items else ADD_ITEM)
    elif do == 'list_add':
        new = menupicker.choose_row() if field == 'rows' else menupicker.choose_action()
        if new:
            items = add_to_list(place, field, clean_row(new) if field == 'rows' else clean_entry(new),
                                ROWS if field == 'rows' else ENTRIES)
            if place < len(items):
                focus(line_id(place, field, len(items[place][field]) - 1))
    elif do == 'list_change':
        change_listed(place, field, n)
    elif do == 'list_move':
        items = on_list(place, field, lambda things: swap(things, n, by))
        last = len(items[place][field]) - 1 if 0 <= place < len(items) else 0
        if 0 <= n + by <= last:
            # The same arrow again, so it can go on moving, or at an end the only one it has there.
            focus(line_id(place, field, n + by, DOWN if n + by == 0 or by > 0 and n + by < last else UP))
    elif do == 'list_remove':
        items = remove_from(place, field, n)
        if 0 <= place < len(items):
            left = len(items[place][field])
            focus(line_id(place, field, min(n, left - 1) if left else None))
    elif do == 'cards':
        def next_cards(rows):
            if not 0 <= n < len(rows):
                return False
            rows[n]['cards'] = CARDS[(CARDS.index(rows[n]['cards']) + 1) % len(CARDS)]
        on_list(place, 'rows', next_cards)


# ----- a page of Silo's -----

# Browse's lists (Skyline's build_home.py): it loads any whose address is set, so only the open one's is.
BROWSE_LISTS = ('watchlist', 'favorites', 'history', 'comingsoon', 'boxsets', 'collections', 'collection', 'genres')
SILO_LISTS = {'watchlist': 30160, 'favorites': 30161, 'history': 30162}


def open_list(section):
    """One of the profile's own lists in Skyline's Browse, as its avatar menu opens them."""
    if section not in SILO_LISTS:
        return
    home, address = xbmcgui.Window(10000), 'plugin://plugin.video.kodiconnectforsilo/?mode=widget&section=%s' % section
    for name in BROWSE_LISTS:
        home.setProperty('silo.browse.list.%s' % name, address if name == section else '')
    for name, value in (('type', section), ('list', address), ('fresh', '1')):
        home.setProperty('silo.browse.%s' % name, value)
    xbmc.executebuiltin('ActivateWindow(1191)')


# ----- hold OK on a folder -----

def add_here(listitem):
    """The context menu's "Add to Skyline's menu": a new item, a row on one
    you have, an entry in its submenu or one in the power menu."""
    from . import powermenu
    from .menupicker import pick
    path, name = listitem.getPath(), plain(listitem.getLabel())
    if not path or not name:
        return
    target = next((window for window in ('music', 'pictures', 'programs')
                   if xbmc.getCondVisibility('Window.IsActive(%s)' % window)), 'videos')
    program = path.startswith('script://') or target == 'programs'
    action = opens_folder(path, target)
    opens = describe(action)
    opens = opens.replace('…', name) if opens.endswith('› …') else opens if program else name
    items = load() or []
    options = []
    if len(items) < PLACES:
        options.append({'label': kodi.string(30375), 'icon': 'silo/bar_star.png', 'value': ('item', 0)})
    for place, item in enumerate(items):
        if not program and len(item['rows']) < ROWS:
            options.append({'label': kodi.string(30376) % item['name'], 'icon': 'silo/bar_collection.png',
                            'value': ('row', place)})
        if len(item['entries']) < ENTRIES:
            options.append({'label': kodi.string(30377) % item['name'], 'icon': 'silo/bar_list.png',
                            'value': ('entry', place)})
    if sum(entry['is'] == powermenu.OWN for entry in powermenu.load()) < powermenu.OWN_MOST:
        options.append({'label': kodi.string(30414), 'icon': 'icons/power.png', 'value': ('power', 0)})
    if not options:
        return kodi.notify(kodi.string(30379))
    chosen = pick(name, options)
    if not chosen:
        return
    what, place = chosen
    if what == 'item':
        add_item({'name': name, 'action': action, 'opens': opens})
    elif what == 'power':
        powermenu.add({'name': name, 'action': action, 'opens': opens})
    elif what == 'row':
        add_to_list(place, 'rows', clean_row({'name': name, 'path': path, 'target': target}), ROWS)
    else:
        add_to_list(place, 'entries', {'name': name, 'action': action, 'opens': opens}, ENTRIES)
    kodi.notify(kodi.string(30378) % name)


def start(skin):
    """The service's start: a menu made with Skin Shortcuts brought over once,
    then the menu handed to the skin."""
    from . import powermenu
    kodi.set_property('menu.on', '1' if skin else '')
    powermenu.publish()
    items = load()
    if items is None:
        from . import oldmenu
        items = [clean_item(item) for item in oldmenu.read() or []][:PLACES]
        if items:
            save(items)
            kodi.log('Menu: brought over from Skin Shortcuts: %d items, %d rows, %d submenu entries' % (
                len(items), sum(len(item['rows']) for item in items), sum(len(item['entries']) for item in items)))
    return publish(items)
