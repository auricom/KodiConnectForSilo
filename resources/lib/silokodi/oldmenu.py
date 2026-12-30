# -*- coding: utf-8 -*-
"""A menu made for Skyline with Skin Shortcuts, read from the files that
add-on saved, whichever of its versions made it (and whether or not it's
still installed): version 2, Kodi 21's, a DATA.xml for the menu and one for
each submenu beside one file of properties; version 3, Kodi 22's, one JSON
file. menu.py brings it over once, the first time it runs."""
import json
import os
import re
import xml.etree.ElementTree as ElementTree

import xbmc
import xbmcaddon

from . import kodi

FOLDER, SKIN, MENU = 'script.skinshortcuts', 'skin.silo.skyline', 'mainmenu'
RELOAD = re.compile(r'([?&])reload=\$INFO\[[^\]]*\](&?)')
KODI_STRING = re.compile(r'^(?:\$(?:LOCALIZE|NUMBER)\[|::LOCAL::)?\s*(\d+)\]?$')
ADDON_STRING = re.compile(r'^\$ADDON\[(\S+) (\d+)\]$')
SKIN_STRING = re.compile(r'^\$SKIN\[\d+\|[^|\]]*\|([^\]]*)\]$')
# Version 2's names for a few of Kodi's strings, in an item's id.
OWN_IDS = {'3': 'videos', '2': 'music', '342': 'movies', '20343': 'tvshows', '20389': 'musicvideos', '10002': 'pictures',
           '12600': 'weather', '10001': 'programs', '10004': 'settings'}


def label(text):
    """A saved label as it reads: a string of Kodi's or an add-on's by its number, or the text itself."""
    text = (text or '').strip()
    found = SKIN_STRING.match(text)
    if found:
        return found.group(1)
    found = ADDON_STRING.match(text)
    addon, number = (found.group(1), found.group(2)) if found else ('', '')
    if text.startswith('::SCRIPT::'):
        addon, number = FOLDER, text[len('::SCRIPT::'):]
    elif not found and KODI_STRING.match(text):
        number = KODI_STRING.match(text).group(1)
        addon = FOLDER if 32000 <= int(number) < 33000 else ''  # version 2 saves its own strings as bare numbers
    if not number.isdigit():
        return text
    try:
        return (xbmcaddon.Addon(addon).getLocalizedString(int(number)) if addon
                else xbmc.getLocalizedString(int(number))) or text
    except Exception:  # Skin Shortcuts gone
        return text


def listed(path):
    """A row's address without the &reload=$INFO[...] Skin Shortcuts adds to an add-on's."""
    return RELOAD.sub(lambda found: found.group(1) if found.group(2) else '', path or '')


def rows(found):
    """An item's rows from its widget properties: widgetPath, widgetPath.2..."""
    out = []
    for n in range(1, 7):
        def value(name):
            return found.get(name if n == 1 else '%s.%d' % (name, n)) or ''
        if value('widgetPath'):
            out.append({'name': label(value('widgetLabel') or value('widgetName')), 'path': listed(value('widgetPath')),
                        'type': value('widgetType'), 'target': value('widgetTarget').lower() or 'videos',
                        'cards': value('widgetStyle')})
    return out


def action_of(text):
    return '' if (text or '').strip() in ('', 'noop') else text.strip()


# ----- version 2 -----

def data_file(folder, group):
    """A menu's file: its name with anything but letters and digits as '-'."""
    return os.path.join(folder, '%s-%s.DATA.xml' % (SKIN, re.sub(r'-{2,}', '-', re.sub(r'[^-a-z0-9]+', '-', group.lower())).strip('-')))


def shortcuts(path):
    try:
        nodes = ElementTree.parse(path).getroot().findall('shortcut')
    except (OSError, ElementTree.ParseError):
        return None
    return [{'saved': node.findtext('label') or '', 'action': node.findtext('action') or '',
             'hidden': node.find('disabled') is not None, 'default': node.findtext('defaultID') or ''} for node in nodes]


def item_id(item, properties):
    """The id version 2 gave the item, which its properties and its submenu's
    file go by: the one whose saved action is the item's; else worked out from
    its label, as version 2 does."""
    for found, values in properties.items():
        if item['action'] and values.get('translatedPath') == item['action']:
            return found
    saved = item['saved'].replace(' ', '').lower()
    return OWN_IDS.get(saved) or re.sub(r'[^-a-z0-9]+', '-', saved.replace("'", '')).strip('-') or item['default']


def version2(folder):
    items = shortcuts(data_file(folder, MENU))
    if items is None:
        return None
    try:
        with open(os.path.join(folder, SKIN + '.properties'), encoding='utf-8') as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        saved = []
    properties = {}
    for entry in saved:
        if isinstance(entry, list) and len(entry) == 4 and entry[0] == MENU:
            properties.setdefault(entry[1], {})[entry[2]] = entry[3]
    out = []
    for item in items:
        found = item_id(item, properties)
        out.append({'name': label(item['saved']), 'action': action_of(item['action']), 'hidden': item['hidden'],
                    'rows': rows(properties.get(found) or {}),
                    'entries': [{'name': label(entry['saved']), 'action': action_of(entry['action'])}
                                for entry in shortcuts(data_file(folder, found)) or [] if not entry['hidden']]})
    return out


# ----- version 3 -----

def version3(folder):
    try:
        with open(os.path.join(folder, SKIN + '.userdata.json'), encoding='utf-8') as handle:
            menus = json.load(handle).get('menus') or {}
    except (OSError, ValueError, AttributeError):
        return None
    if MENU not in menus:
        return None

    def items(name):
        found = (menus.get(name) or {}).get('items') or []
        return sorted(found, key=lambda item: item.get('position') if item.get('position') is not None else len(found))

    def action(item):
        """Its first action that isn't only for some condition."""
        actions = [entry if isinstance(entry, dict) else {'action': entry} for entry in item.get('actions') or []]
        return action_of(next((entry.get('action') for entry in actions if not entry.get('condition')),
                              actions[0].get('action') if actions else ''))
    return [{'name': label(item.get('label')), 'action': action(item), 'hidden': bool(item.get('disabled')),
             'rows': rows(item.get('properties') or {}),
             'entries': [{'name': label(entry.get('label')), 'action': action(entry)}
                         for entry in items('%s/%s' % (MENU, item.get('name'))) if not entry.get('disabled')]}
            for item in items(MENU)]


def read():
    """The menu's items, from the version made for the Kodi that's running if both left one; None without either."""
    folder = os.path.join(kodi.addon_data_dir(), FOLDER)
    major = xbmc.getInfoLabel('System.BuildVersion').split('.', 1)[0]
    readers = (version2, version3) if major.isdigit() and int(major) < 22 else (version3, version2)
    for reader in readers:
        try:
            items = reader(folder)
        except Exception as error:  # a file nobody expected must not stop the service
            kodi.log_warning('Menu: Skin Shortcuts\' files not read: %s' % type(error).__name__)
            continue
        items = [item for item in items or [] if item['name'] and (item['action'] or item['rows'] or item['entries'])]
        if items:
            return items
    return None
