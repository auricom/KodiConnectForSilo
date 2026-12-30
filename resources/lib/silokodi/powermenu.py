# -*- coding: utf-8 -*-
"""What Skyline's power button opens: which of its entries show, in what
order, and entries of the viewer's own.

Kept in power.json, in the order they show, and handed to the skin as Home
properties (silokodi.power.<n>...), so a change shows as it's made. Skyline's
menu (its build_power.py) draws those, or its own fixed list when this add-on
isn't running: there's always a way to switch off. Its Customise menu page
calls run() for each press, by the entry's number there.

An entry this device can't do (hibernate, say) keeps its place in the file but
isn't handed over; three that come and go while Kodi runs (NOW) are, and the
skin leaves them out while they don't apply."""
import json
import os

import xbmc
import xbmcgui

from . import fileio, kodi, menu

SAVED = 'power.json'
OWN = 'own'
OWN_MOST = 8
UNLOCKED = '[System.HasLoginScreen | Integer.IsGreater(System.ProfileCount,1)] + System.Loggedon'
SLEEPS = 'System.CanPowerDown | System.CanSuspend | System.CanHibernate'
# (key, name: a string of Kodi's, or of this add-on's from 30000, icon, what it runs, when this device has it), in the
# order Skyline has them. With nothing to run here, the skin does it: what it runs depends on how things are then.
ENTRIES = (
    ('quit', 13012, 'icons/back.png', 'Quit()', 'System.ShowExitButton'),
    ('reload', 30415, 'icons/infodialogs/update.png', 'ReloadSkin()', ''),
    ('skin', 20077, 'icons/infodialogs/configure.png', 'ActivateWindow(SkinSettings)', ''),
    ('info', 130, 'icons/infodialogs/info.png', 'ActivateWindow(SystemInfo)', ''),
    ('files', 7, 'icons/filemanager.png', 'ActivateWindow(FileManager)', ''),
    ('settings', 5, 'icons/settings.png', 'ActivateWindow(Settings)', ''),
    ('off', 13016, 'icons/power.png', 'Powerdown()', 'System.CanPowerDown'),
    ('timer', 20150, 'icons/infodialogs/timer.png', '', SLEEPS),
    ('suspend', 13011, 'icons/power.png', 'Suspend()', 'System.CanSuspend'),
    ('hibernate', 13010, 'icons/power.png', 'Hibernate()', 'System.CanHibernate'),
    ('reboot', 13013, 'icons/infodialogs/update.png', 'Reset()', 'System.CanReboot'),
    ('android', 30416, 'icons/infodialogs/update.png', '',
     'System.CanReboot + System.HasAddon(service.coreelec.settings) + System.PathExist(/dev/system)'),
    ('restart', 30417, 'icons/infodialogs/update.png', 'RestartApp()', 'System.Platform.Linux + !System.Platform.Android'),
    ('user', 20126, 'silo/menu_profile.png', '', ''),
    ('master', 20045, 'icons/infodialogs/configure.png', '', ''),
    ('idle', 13017, 'icons/infodialogs/timer.png', '', ''))
KEYS = tuple(entry[0] for entry in ENTRIES)
NOW = {'user': UNLOCKED, 'master': 'System.HasLocks', 'idle': 'System.HasShutdown'}
SLOTS = len(ENTRIES) + OWN_MOST  # Skyline's build_power.py SLOTS
FIELDS = ('is', 'name', 'icon', 'action', 'opens', 'hidden', 'up', 'down')
# The Customise menu page's controls (its build_menu.py power_id).
PANE, UP, DOWN = 30000, 2, 3


# ----- the file -----

def saved_path():
    return os.path.join(kodi.profile_dir(), SAVED)


def clean_own(entry):
    icons = [name for name, _ in menu.ICONS]
    return dict(menu.clean_entry(entry), **{
        'is': OWN, 'icon': entry.get('icon') if entry.get('icon') in icons else icon_for(entry.get('action') or '')})


def whole(saved):
    """saved with each of Skyline's entries in it once. One it doesn't name (new since) goes where Skyline has it, after
    the one before."""
    out, seen, own = [], set(), 0
    for entry in saved:
        key = entry.get('is') if isinstance(entry, dict) else None
        if key == OWN and entry.get('action') and own < OWN_MOST:
            out.append(clean_own(entry))
            own += 1
        elif key in KEYS and key not in seen:
            out.append({'is': key, 'hidden': bool(entry.get('hidden'))})
            seen.add(key)
    for at, key in enumerate(KEYS):
        if key not in seen:
            after = [entry['is'] for entry in out].index(KEYS[at - 1]) + 1 if at else 0
            out.insert(after, {'is': key, 'hidden': False})
    return out


def load():
    try:
        with open(saved_path(), encoding='utf-8') as handle:
            saved = json.load(handle)
    except (OSError, ValueError):
        saved = None
    entries = saved.get('entries') if isinstance(saved, dict) else None
    return whole(entries if isinstance(entries, list) else [])


def here(entries):
    """The entries this device has, as the skin numbers them (the first is 1)."""
    has = {key for key, _, _, _, when in ENTRIES if not when or xbmc.getCondVisibility(when)}
    return [entry for entry in entries if entry['is'] == OWN or entry['is'] in has]


def now(entries):
    """Of those, the ones that apply as things are."""
    return [entry for entry in entries if entry['is'] not in NOW or xbmc.getCondVisibility(NOW[entry['is']])]


def shown(entries):
    return [entry for entry in now(here(entries)) if not entry.get('hidden')]


# ----- what the skin reads -----

def values(entries):
    """{property: value} for every number, the unused ones too, so nothing of an earlier menu is left."""
    listed = here(entries)
    applying = now(listed)
    own = sum(entry['is'] == OWN for entry in entries)
    out = {'on': '1', 'shown': str(len(shown(entries))), 'full': '1' if own >= OWN_MOST else '',
           'changed': '' if entries == whole([]) else '1'}
    known = {entry[0]: entry for entry in ENTRIES}
    for n in range(1, SLOTS + 1):
        entry, value = listed[n - 1] if n <= len(listed) else None, dict.fromkeys(FIELDS, '')
        if entry:
            value['is'] = entry['is']
            if entry['is'] == OWN:
                opens = entry['opens'] or menu.describe(entry['action'])
                value.update(name=entry['name'], icon=menu.icon_file(entry['icon']), action=entry['action'],
                             opens='' if opens == entry['name'] else opens)
            else:
                _, name, icon, action, _ = known[entry['is']]
                value.update(name=kodi.string(name) if name >= 30000 else xbmc.getLocalizedString(name), icon=icon,
                             action=action, hidden='1' if entry['hidden'] else '')
            if entry in applying:
                value.update(up='' if entry is applying[0] else '1', down='' if entry is applying[-1] else '1')
        out.update({'%d.%s' % (n, field): value[field] for field in FIELDS})
    return out


def publish(entries=None):
    entries = load() if entries is None else entries
    for key, value in values(entries).items():
        kodi.set_property('power.%s' % key, value)
    return entries


def change(edit):
    """Run edit(entries) on the menu as it now is, save it and show it. Never
    left with nothing in it. edit returns False when there was nothing to do."""
    with menu.changing(saved_path()):
        entries = load()
        if edit(entries) is False:
            return load()
        if not shown(entries):
            kodi.notify(kodi.string(30420))
            return load()
        fileio.write_json(saved_path(), {'version': 1, 'entries': entries})
    return publish(entries)


# ----- changes (each press on the Customise menu page) -----

def entry_id(entries, entry, part=0):
    """The page's control for an entry: its line, or an arrow on it."""
    return PANE + next(n for n, listed in enumerate(here(entries), 1) if listed is entry) * 10 + part


def on_entry(n, edit):
    """edit(entry, entries) for the nth the page lists."""
    def edited(entries):
        listed = here(entries)
        return edit(listed[n - 1], entries) if 1 <= n <= len(listed) else False
    return change(edited)


ICON_FOR = (('favourites', 'heart'), ('section=favorites', 'heart'), ('section=watchlist', 'bookmark'), ('playmedia(', 'play'),
            ('(videos', 'film'), ('(music', 'music'), ('(pictures', 'pictures'), ('(games', 'games'), ('(tv', 'tv'),
            ('(radio', 'music'), ('(1174', 'list'), ('runaddon(', 'apps'), ('runscript(', 'apps'), ('addonbrowser', 'apps'))


def icon_for(action):
    """An icon for a new entry, by what it opens."""
    action = action.lower()
    return next((icon for part, icon in ICON_FOR if part in action), 'star')


def add(new):
    """An entry of the viewer's own, at the top: the first the power button shows."""
    def edit(entries):
        if sum(entry['is'] == OWN for entry in entries) >= OWN_MOST:
            return False
        entries.insert(0, clean_own(new))
    return change(edit)


def move(n, by):
    """The entry past the next one that applies, and the focus with it: on the same arrow, to go on moving, or at an end
    the only one it has there."""
    moved = []

    def edit(entry, entries):
        applying = now(here(entries))
        at = next((at for at, listed in enumerate(applying) if listed is entry), None)
        if at is None or not 0 <= at + by < len(applying):
            return False
        beside = applying[at + by]
        entries[:] = [listed for listed in entries if listed is not entry]
        entries.insert(next(place for place, listed in enumerate(entries) if listed is beside) + (by > 0), entry)
        moved.append((entry, at + by, len(applying) - 1))
    entries = on_entry(n, edit)
    if moved:
        entry, at, last = moved[0]
        menu.focus(entry_id(entries, entry, DOWN if at == 0 or by > 0 and at < last else UP))


def toggle(n):
    def edit(entry, _):
        if entry['is'] == OWN:
            return False
        entry['hidden'] = not entry['hidden']
    on_entry(n, edit)


def remove(n):
    def edit(entry, entries):
        if entry['is'] != OWN:
            return False
        entries[:] = [listed for listed in entries if listed is not entry]
    entries = on_entry(n, edit)
    menu.focus(PANE + 10 * max(1, min(n, len(here(entries)))))


def alter(n):
    """OK on one of the viewer's own: another name or icon, or something else to open."""
    from . import menupicker
    listed = here(load())
    if not 1 <= n <= len(listed) or listed[n - 1]['is'] != OWN:
        return
    entry = listed[n - 1]
    chosen = menupicker.pick(entry['name'], [
        {'label': kodi.string(30386), 'icon': 'silo/bar_list.png', 'value': 'name'},
        {'label': kodi.string(30422), 'icon': menu.icon_file(entry['icon']), 'value': 'icon'},
        {'label': kodi.string(30393), 'icon': 'silo/bar_apps.png', 'value': 'other'}])
    new = None
    if chosen == 'name':
        name = menu.ask_name(entry['name'])
        new = name and {'name': name}
    elif chosen == 'icon':
        icon = menupicker.pick(kodi.string(30422), [{'label': kodi.string(string), 'icon': menu.icon_file(name), 'value': name}
                                                    for name, string in menu.ICONS], entry['icon'])
        new = icon and {'icon': icon}
    elif chosen == 'other':
        found = menupicker.choose_action()
        new = found and dict(menu.clean_entry(found), icon=icon_for(found['action']))
    if new:
        on_entry(n, lambda now_there, _: now_there.update(new) if now_there == entry else False)


def reset():
    """Skyline's own entries in their places, and the viewer's gone, once they say so."""
    if xbmcgui.Dialog().yesno(kodi.string(30418), kodi.string(30419)):
        entries = change(lambda entries: entries.__setitem__(slice(None), whole([])))
        menu.focus(entry_id(entries, now(here(entries))[0]))


def run(do, n, up):
    if do == 'add':
        from . import menupicker
        new = menupicker.choose_action()
        if new:
            add(new)
            menu.focus(PANE + 10)
    elif do == 'toggle':
        toggle(n)
    elif do == 'move':
        move(n, -1 if up else 1)
    elif do == 'change':
        alter(n)
    elif do == 'remove':
        remove(n)
    elif do == 'reset':
        reset()
