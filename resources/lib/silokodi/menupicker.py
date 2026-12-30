# -*- coding: utf-8 -*-
"""Choosing what a menu item opens, or what a row on its page lists: Kodi's
pages, its libraries, playlists and folders, add-ons and what's inside them,
favourites, settings and commands, one list after another. Back goes up a
list; Back on the first gives up."""
import xbmc
import xbmcgui

from . import kodi, menu
from .serviceclient import working


def local(number):
    return xbmc.getLocalizedString(number)


def pick(heading, options, current=None):
    """The chosen option's value ({'label', 'label2', 'icon', 'value'}), or None for Back."""
    items = []
    for option in options:
        item = xbmcgui.ListItem(option['label'], option.get('label2') or '', offscreen=True)
        item.setArt({'icon': option.get('icon') or 'DefaultFolder.png'})
        items.append(item)
    at = next((n for n, option in enumerate(options) if option['value'] == current), -1)
    chosen = xbmcgui.Dialog().select(heading, items, preselect=at, useDetails=True)
    return options[chosen]['value'] if chosen >= 0 else None


# ----- what a folder holds -----

def playlist(path):
    return path.split('?', 1)[0].lower().endswith(('.xsp', '.m3u', '.m3u8', '.pls'))


def folder(path, target, files=False):
    """The options inside a folder: its folders and playlists, and with files
    what it holds to play. None when it can't be listed (a share asleep, an
    add-on's error)."""
    media = {'videos': 'video', 'music': 'music', 'pictures': 'pictures'}.get(target, 'files')
    with working():
        found = kodi.jsonrpc('Files.GetDirectory', directory=path, media=media, properties=['thumbnail'])
    if found is None:
        return None
    options = []
    for item in found.get('files') or []:
        address = item.get('file') or ''
        inside = item.get('filetype') == 'directory' or playlist(address)
        if not address or not (inside or files):
            continue
        name = menu.plain(item.get('label'))
        options.append({'label': name, 'icon': item.get('thumbnail') or ('DefaultFolder.png' if inside else 'silo/bar_play.png'),
                        'value': {'name': name, 'path': address, 'target': target, 'leaf': not inside or playlist(address)}})
    return options


def browse(top, for_list):
    """Down through folders from top ({'name', 'path', 'target'}): the folder
    chosen, with where it was found in words; None for Back out of the first."""
    trail = [top]
    while trail:
        here = trail[-1]
        inside = folder(here['path'], here['target'], files=not for_list)
        if inside is None:
            inside = []
        options = []
        if here.get('usable', True):
            options.append({'label': kodi.string(30396), 'label2': here['name'], 'icon': 'silo/check.png', 'value': 'this'})
        options += inside
        if not options:
            kodi.notify(kodi.string(30397))
            trail.pop()
            continue
        chosen = pick(here['name'], options)
        if chosen is None:
            trail.pop()
        elif chosen == 'this':
            return dict(here, opens=' › '.join(place['name'] for place in trail))
        elif chosen['leaf']:
            return dict(chosen, opens=' › '.join(place['name'] for place in trail + [chosen]),
                        file=not playlist(chosen['path']))
        else:
            trail.append(chosen)
    return None


def as_action(found):
    """What a menu item runs to open the folder, or play the file, found by browse."""
    action = 'PlayMedia(%s)' % menu.quoted(found['path']) if found.get('file') else \
        menu.opens_folder(found['path'], found['target'])
    return {'name': found['name'], 'action': action, 'opens': found['opens']}


def as_row(found):
    return {'name': found['name'], 'path': found['path'], 'target': found['target'], 'type': found.get('type') or ''}


# ----- the lists -----

def media_places(kind):
    """A library's own lists, its playlists and its folders."""
    target, name = {'video': ('videos', 3), 'music': ('music', 2)}[kind]
    return [{'name': local(name), 'path': 'library://%s/' % kind, 'target': target, 'icon': 'DefaultFolder.png', 'usable': False},
            {'name': local(136), 'path': 'special://profile/playlists/%s/' % kind, 'target': target,
             'icon': 'DefaultPlaylist.png', 'usable': False}] + sources(kind, target)


def sources(kind, target):
    found = kodi.jsonrpc('Files.GetSources', media=kind) or {}
    return [{'name': menu.plain(source.get('label')), 'path': source['file'], 'target': target, 'icon': 'DefaultHardDisk.png'}
            for source in found.get('sources') or [] if source.get('file')]


def choose_place(heading, places, for_list):
    """One of places, then a folder inside it."""
    while True:
        place = pick(heading, [{'label': place['name'], 'icon': place['icon'], 'value': place} for place in places])
        if place is None:
            return None
        found = browse(place, for_list)
        if found:
            return found


ADDON_KINDS = (('video', 1037, 'videos', 'DefaultAddonVideo.png'), ('audio', 1038, 'music', 'DefaultAddonMusic.png'),
               ('image', 1039, 'pictures', 'DefaultAddonPicture.png'),
               ('executable', 10001, 'programs', 'DefaultAddonProgram.png'))


def choose_addon(for_list):
    """An add-on, by its kind; then, for one with folders, all of it or a folder inside."""
    kinds = ADDON_KINDS[:3] if for_list else ADDON_KINDS
    while True:
        kind = pick(local(24001), [{'label': local(string), 'icon': icon, 'value': (content, string, target)}
                                   for content, string, target, icon in kinds])
        if kind is None:
            return None
        content, string, target = kind
        while True:
            found = kodi.jsonrpc('Addons.GetAddons', content=content, enabled=True, properties=['name', 'thumbnail']) or {}
            addons = sorted(found.get('addons') or [], key=lambda addon: menu.plain(addon.get('name')).lower())
            if not addons:
                kodi.notify(kodi.string(30397))
                break
            addon = pick(local(string), [{'label': menu.plain(addon.get('name')), 'icon': addon.get('thumbnail') or 'DefaultAddon.png',
                                          'value': addon['addonid']} for addon in addons])
            if addon is None:
                break
            name = next(menu.plain(entry.get('name')) for entry in addons if entry['addonid'] == addon)
            if content == 'executable':
                return {'name': name, 'action': 'RunAddon(%s)' % addon, 'opens': name}
            chosen = browse({'name': name, 'path': 'plugin://%s/' % addon, 'target': target}, for_list)
            if chosen:
                return chosen


def pages():
    """Kodi's own pages: (string, picture, what opens it, when it has one)."""
    return (
        (342, 'DefaultMovies.png', 'ActivateWindow(Videos,"videodb://movies/titles/",return)', 'Library.HasContent(movies)'),
        (20343, 'DefaultTVShows.png', 'ActivateWindow(Videos,"videodb://tvshows/titles/",return)', 'Library.HasContent(tvshows)'),
        (20389, 'DefaultMusicVideos.png', 'ActivateWindow(Videos,"videodb://musicvideos/titles/",return)',
         'Library.HasContent(musicvideos)'),
        (2, 'silo/bar_music.png', 'ActivateWindow(Music,"library://music/",return)', ''),
        (1, 'silo/bar_pictures.png', 'ActivateWindow(Pictures)', ''),
        (15016, 'DefaultAddonGame.png', 'ActivateWindow(Games)', ''),
        (10001, 'DefaultAddonProgram.png', 'ActivateWindow(Programs,Addons,return)', ''),
        (19069, 'DefaultPVRGuide.png', 'ActivateWindow(TVGuide)', 'PVR.HasTVChannels'),
        (19019, 'DefaultPVRChannels.png', 'ActivateWindow(TVChannels)', 'PVR.HasTVChannels'),
        (19017, 'DefaultPVRRecordings.png', 'ActivateWindow(TVRecordings)', 'PVR.HasTVChannels'),
        (19021, 'DefaultPVRChannels.png', 'ActivateWindow(RadioChannels)', 'PVR.HasRadioChannels'),
        (8, 'DefaultAddonWeather.png', 'ActivateWindow(Weather)', 'Weather.IsFetched'),
        (1036, 'DefaultFavourites.png', 'ActivateWindow(FavouritesBrowser)', ''),
        (7, 'DefaultFolder.png', 'ActivateWindow(FileManager)', ''),
        (5, 'DefaultAddonService.png', 'ActivateWindow(Settings)', ''))


def choose_silo_page():
    """The profile's own lists and Skyline's pages."""
    listed = 'RunPlugin(plugin://plugin.video.kodiconnectforsilo/?mode=list_page&section=%s)'
    icons = {'watchlist': 'silo/bar_bookmark.png', 'favorites': 'silo/bar_heart.png', 'history': 'silo/menu_history.png'}
    found = simple(kodi.string(30421), [(kodi.string(string), icons[section], listed % section)
                                        for section, string in menu.SILO_LISTS.items()]
                   + [(local(137), 'icons/search.png', 'ActivateWindow(1190)'),
                      (kodi.string(30423), 'silo/bar_list.png', 'ActivateWindow(%d)' % menu.EDITOR)])
    # Silo's Favorites, not Kodi's.
    return found and (dict(found, opens='Silo › ' + found['name']) if 'mode=list_page' in found['action'] else found)


SETTINGS = ((14206, 'InterfaceSettings'), (14200, 'PlayerSettings'), (14211, 'MediaSettings'), (14204, 'PVRSettings'),
            (14036, 'ServiceSettings'), (14209, 'SystemSettings'), (20077, 'SkinSettings'), (24001, 'AddonBrowser'),
            (13200, 'Profiles'), (14111, 'EventLog'), (130, 'SystemInfo'))
COMMANDS = ((13016, 'Powerdown', 'System.CanPowerDown'), (13011, 'Suspend', 'System.CanSuspend'),
            (13010, 'Hibernate', 'System.CanHibernate'), (13013, 'Reboot', 'System.CanReboot'),
            (13012, 'Quit', ''), (10111, 'ActivateWindow(ShutdownMenu)', ''),
            (24034, 'UpdateAddonRepos', ''), (653, 'UpdateLibrary(video)', ''), (653, 'UpdateLibrary(music)', ''))


def simple(heading, found):
    """One of found: [(name, picture, action)]."""
    options = [{'label': name, 'icon': icon, 'value': {'name': name, 'action': action, 'opens': name}} for name, icon, action in found]
    return pick(heading, options)


def choose_page():
    return simple(kodi.string(30382), [(local(string), icon, action) for string, icon, action, when in pages()
                                       if not when or xbmc.getCondVisibility(when)])


def choose_channel():
    """A channel to play, by its group."""
    kinds = [(name, path) for name, path, when in ((19020, 'pvr://channels/tv/', 'PVR.HasTVChannels'),
                                                   (19021, 'pvr://channels/radio/', 'PVR.HasRadioChannels'))
             if xbmc.getCondVisibility(when)]
    places = [{'name': local(name), 'path': path, 'target': 'videos', 'icon': 'DefaultPVRChannels.png', 'usable': False}
              for name, path in kinds]
    found = browse(places[0], False) if len(places) == 1 else choose_place(local(19019), places, False)
    return as_action(found) if found else None


def choose_favourite():
    found = (kodi.jsonrpc('Favourites.GetFavourites', properties=['path', 'window', 'windowparameter', 'thumbnail'])
             or {}).get('favourites') or []
    out = []
    for favourite in found:
        kind, path = favourite.get('type'), favourite.get('path') or favourite.get('windowparameter') or ''
        action = {'media': 'PlayMedia(%s)' % menu.quoted(path), 'script': 'RunScript(%s)' % menu.quoted(path),
                  'window': 'ActivateWindow(%s,%s,return)' % (favourite.get('window') or 'Videos', menu.quoted(path))
                  }.get(kind)
        if action and path:
            out.append((menu.plain(favourite.get('title')), favourite.get('thumbnail') or 'DefaultFavourites.png', action))
    if not out:
        return kodi.notify(kodi.string(30397))
    return simple(local(1036), out)


def choose_setting():
    return simple(local(5), [(local(string), 'DefaultAddonService.png', 'ActivateWindow(%s)' % window)
                             for string, window in SETTINGS])


def choose_command():
    found = [(local(string), 'icons/power.png', action) for string, action, when in COMMANDS
             if not when or xbmc.getCondVisibility(when)]
    return simple(kodi.string(30394), [('%s (%s)' % (name, local(3 if 'video' in action else 2)) if action.startswith('UpdateLibrary')
                                        else name, icon, action) for name, icon, action in found])


def type_command():
    keyboard = xbmc.Keyboard('', kodi.string(30395))
    keyboard.doModal()
    typed = keyboard.getText().strip() if keyboard.isConfirmed() else ''
    return {'name': menu.describe(typed) or typed, 'action': typed, 'opens': ''} if typed else None


def choose_media(kind, for_list):
    found = choose_place(local(3 if kind == 'video' else 2), media_places(kind), for_list)
    return found and (as_row(found) if for_list else as_action(found))


def choose_pictures(for_list):
    places = sources('pictures', 'pictures')
    if not places:
        return kodi.notify(kodi.string(30397))
    found = choose_place(local(1), places, for_list)
    return found and (as_row(found) if for_list else as_action(found))


def addon_chosen(for_list):
    found = choose_addon(for_list)
    if not found or 'action' in found:
        return found
    return as_row(found) if for_list else as_action(found)


def first(heading, kinds):
    """The first list; a list under it left by Back comes back to it."""
    while True:
        chosen = pick(heading, [{'label': label, 'label2': label2, 'icon': icon, 'value': choose}
                                for label, label2, icon, choose in kinds])
        if chosen is None:
            return None
        found = chosen()
        if found:
            return found


def choose_action(for_item=False):
    """What an item or a submenu entry opens: {'name', 'action', 'opens'}, or None."""
    television = xbmc.getCondVisibility('PVR.HasTVChannels | PVR.HasRadioChannels')
    return first(kodi.string(30375 if for_item else 30380), [
        (kodi.string(30421), '', 'silo/bar_heart.png', choose_silo_page),
        (kodi.string(30382), '', 'DefaultFolder.png', choose_page),
        (local(24001), '', 'DefaultAddon.png', lambda: addon_chosen(False)),
        (local(3), '', 'silo/bar_film.png', lambda: choose_media('video', False)),
        (local(2), '', 'silo/bar_music.png', lambda: choose_media('music', False)),
        (local(1), '', 'silo/bar_pictures.png', lambda: choose_pictures(False))] + ([
            (local(19019), '', 'DefaultPVRChannels.png', choose_channel)] if television else []) + [
        (local(1036), '', 'DefaultFavourites.png', choose_favourite),
        (local(5), '', 'DefaultAddonService.png', choose_setting),
        (kodi.string(30394), '', 'icons/power.png', choose_command),
        (kodi.string(30395), '', 'DefaultAddonProgram.png', type_command)])


READY = ((20386, 'videodb://recentlyaddedmovies/', 'videos', 'movies', 'Library.HasContent(movies)', 'DefaultRecentlyAddedMovies.png'),
         (20387, 'videodb://recentlyaddedepisodes/', 'videos', 'episodes', 'Library.HasContent(tvshows)',
          'DefaultRecentlyAddedEpisodes.png'),
         (626, 'videodb://inprogresstvshows/', 'videos', 'tvshows', 'Library.HasContent(tvshows)', 'DefaultInProgressShows.png'),
         (359, 'musicdb://recentlyaddedalbums/', 'music', 'albums', 'Library.HasContent(music)', 'DefaultMusicRecentlyAdded.png'),
         (517, 'musicdb://recentlyplayedalbums/', 'music', 'albums', 'Library.HasContent(music)', 'DefaultMusicRecentlyPlayed.png'),
         (1036, 'favourites://', 'videos', '', '', 'DefaultFavourites.png'))


def choose_ready():
    return pick(kodi.string(30383), [
        {'label': local(string), 'icon': icon, 'value': {'name': local(string), 'path': path, 'target': target, 'type': kind}}
        for string, path, target, kind, when, icon in READY if not when or xbmc.getCondVisibility(when)])


def choose_row():
    """What a row lists: {'name', 'path', 'target', 'type'}, or None."""
    return first(kodi.string(30381), [
        (kodi.string(30383), '', 'DefaultRecentlyAddedMovies.png', choose_ready),
        (local(24001), '', 'DefaultAddon.png', lambda: addon_chosen(True)),
        (local(3), '', 'silo/bar_film.png', lambda: choose_media('video', True)),
        (local(2), '', 'silo/bar_music.png', lambda: choose_media('music', True)),
        (local(1), '', 'silo/bar_pictures.png', lambda: choose_pictures(True))])
