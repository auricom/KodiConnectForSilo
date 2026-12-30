# -*- coding: utf-8 -*-
"""Context menu items, and Skyline's keys on Home and its list pages (Back,
Play, Menu, Info: zz_skyline_home.xml), which default.py runs before it
loads the plugin (run_key)."""
import xbmc
import xbmcgui

from . import kodi


# The tabs of the viewer's own items on Skyline's Home (menu.FIRST_TAB), and their places.
MENU_TABS = {'9031': '1', '9032': '2', '9010': 'power'}  # and the power button's menu


def ask_service(path, timeout=75, **query):
    """serviceclient's, loaded when first asked: most keys never ask the
    service."""
    from .serviceclient import ask_service as ask
    return ask(path, timeout=timeout, **query)


def dismiss(listitem):
    """The context menu's item on a plugin row's card (a library item)."""
    tag = listitem.getVideoInfoTag()
    if _dismiss(tag.getMediaType(), str(tag.getDbId())):
        xbmc.executebuiltin('Container.Refresh')


def home_menu():
    """Home's context menu key. A card of Home's published rows is the
    skin's, not a library item, so Kodi has no menu for it: a library
    title's gets Silo's card menu; anything else Kodi's."""
    focused = xbmc.getInfoLabel('System.CurrentControlID')
    if focused in MENU_TABS:  # an item of the viewer's own in the bar, or the power button: its settings
        kodi.set_property('menu.item', MENU_TABS[focused])
        kodi.set_property('menu.from', 'bar')  # so Back returns to it
        return xbmc.executebuiltin('ActivateWindow(1174)')
    recent = xbmc.getInfoLabel('ListItem.Property(home.tv.recent)')
    play = xbmc.getInfoLabel('ListItem.Property(home.tv.play)')
    if play:  # only the TV page's cards have one: the rest don't load tvrows
        from .tvrows import card_channel
        channel_id = card_channel(play)
        if channel_id is not None and tv_card_menu(channel_id, recent):
            return
    if recent.isdigit():  # the TV page's Recent channels: leave one out, as the OK screen's row can
        if xbmcgui.Dialog().contextmenu([kodi.string(30168)]) == 0:
            from .channels import forget as forget_channel
            forget_channel(recent)
            kodi.set_property('tv.refresh', '1')  # the service rebuilds the TV page's rows
        return
    if play.startswith('plugin://plugin.video.kodiconnectforsilo/?mode=iplayer&'):
        # A TV page iPlayer card: the options panel (options.py), as Live TV's.
        from . import options
        options.open_iplayer_card({field: xbmc.getInfoLabel('ListItem.Property(home.%s)' % field) for field in (
            'card.title', 'card.sub', 'plot', 'art.landscape', 'tv.play', 'tv.iplayer', 'left', 'playcount')})
        return
    if request_menu():
        return
    if programme_menu(play):
        return
    remove = xbmc.getInfoLabel('ListItem.Property(home.recents.remove)')
    if remove and xbmc.getInfoLabel('ListItem.Property(home.type)') == 'tv':
        # Recents' catch-up, kept highlights and places (its Silo titles get their card menu).
        if xbmcgui.Dialog().contextmenu([kodi.string(30318)]) == 0:
            xbmc.executebuiltin('RunPlugin(%s)' % remove)
        return
    kind = xbmc.getInfoLabel('ListItem.Property(home.type)')
    dbid = xbmc.getInfoLabel('ListItem.Property(home.dbid)')
    playcount = xbmc.getInfoLabel('ListItem.Property(home.playcount)')
    if not kind:
        # A card of a row the add-on lists (Trending This Week, Popular on
        # Netflix...) is a library item: its own type and id.
        kind, dbid = xbmc.getInfoLabel('ListItem.DBType'), xbmc.getInfoLabel('ListItem.DBID')
        playcount = xbmc.getInfoLabel('ListItem.PlayCount')
    if kind not in ('movie', 'tvshow', 'episode') or not dbid.isdigit() or int(dbid) <= 0:
        if not place_menu():
            xbmc.executebuiltin('Action(ContextMenu)')
        return
    card_menu(kind, dbid, playcount not in ('', '0'),
              bool(xbmc.getInfoLabel('ListItem.Property(home.dismiss)') or
                   xbmc.getInfoLabel('ListItem.Property(silo.dismiss)')))


def programme_menu(play):
    """A TV page card of a programme rather than a channel (tv.play): one from
    catch-up, kept highlights, or an upcoming match with its reminder. The
    options panel, as Live TV's, while the guide has it; else what its OK does.
    Whether it was one (a Recents card's catch-up has its own menu)."""
    from urllib.parse import parse_qs, urlsplit
    query = parse_qs(urlsplit(play or '').query)

    def asked(name):
        return (query.get(name) or [''])[0]
    mode = asked('mode')
    if mode not in ('play_catchup', 'highlights', 'tv_remind') or xbmc.getInfoLabel('ListItem.Property(home.recents.remove)'):
        return False
    from . import options
    channel_id, start = asked('channel') or asked('ids').split(',')[0], asked('start')
    if channel_id.isdigit() and start.isdigit():
        details = (kodi.jsonrpc('PVR.GetChannelDetails', channelid=int(channel_id)) or {}).get('channeldetails') or {}
        if details.get('label') and options.open_for(details['label'], start=int(start), quiet=True):
            return True

    def label(name):
        return xbmc.getInfoLabel('ListItem.Property(home.%s)' % name)
    found = 'catchup' if mode == 'play_catchup' or label('left') == 'Catch up' else 'play'  # tvrows.catchup_card's
    if mode == 'tv_remind':
        from . import tvrows
        ids = [i for i in asked('ids').split(',') if i]
        found = 'unremind' if start.isdigit() and tvrows.reminded_near(
            int(start), tvrows.load_reminders(), ids, asked('title')) else 'remind'
    return options.open_place({'title': label('card.title'), 'sub': label('card.sub'), 'plot': label('plot'),
                               'picture': label('art.landscape'), 'logo': label('tv.logo')}, [found])


FOLDED_LISTS = ('50', '57', '58')  # Browse's grid, hero and list views
SEARCH_SETS = '204'  # Search's Box Sets row


def folded_set(focused, item):
    """The box set (its library id) a film's card stands for where Skyline
    shows a set as one card (build_library.py's GROUPED, build_search.py's Box
    Sets), else ''."""
    set_id = xbmc.getInfoLabel(item % 'SetId')
    if not set_id.isdigit() or int(set_id) <= 0:
        return ''
    if focused == SEARCH_SETS or focused in FOLDED_LISTS and xbmc.getCondVisibility(
            'Window.IsVisible(1191) + String.StartsWith(Window(Home).Property(silo.browse.path),videodb://movies/titles/)'
            ' + String.IsEmpty(Window(Home).Property(silo.browse.recent))'):
        return set_id
    return ''


def place_menu(item='ListItem.%s', set_id=''):
    """A card that opens a page of its own rather than a title's: a collection
    (its row, its page, an info page's Also In) and the row's See all, a box
    set (set_id: folded_set's), a library genre, and Requests' studios,
    networks and genres. The side panel with what its OK does, Shuffle for a
    collection or a box set, and Kodi's own menu (More options) for a card
    that is one of Kodi's items. Whether it was one."""
    from urllib.parse import parse_qs, urlsplit

    def label(name):
        return xbmc.getInfoLabel(item % name)

    def art(*names):
        return next((found for found in (label('Art(%s)' % name) for name in names) if found), '')
    more = label('Property(home.request.more)')
    kind = label('DBType')
    folder = label('Property(silo.open)') or label('FolderPath')
    card = {'title': label('Property(home.card.title)') or label('Label')}
    if more.startswith('browse:'):
        card.update(picture=label('Property(home.art.fanart)'), logo=label('Property(home.request.logo)'))
        found = ['browse_movies', 'browse_shows'] if more.startswith('browse:genre:') else ['open']
    elif label('Property(silo.see_all)') == 'true':
        found = ['open']
    elif set_id or kind == 'set' and label('DBID').isdigit():
        prefix = 'set.' if set_id else ''  # a film's art has its set's under set.
        if set_id:
            card['title'] = label('Set')
        card.update(sub=' · '.join(part for part in (art(prefix + 'silocount'), art(prefix + 'siloyears')) if part),
                    plot=art(prefix + 'silooverview') or ('' if set_id else label('Plot')),
                    picture=art(prefix + 'landscape', prefix + 'fanart'), logo=art(prefix + 'clearlogo'),
                    shuffle=('set', set_id or label('DBID')))
        # Kodi's own menu would be for the film that stands for the set.
        found = ['open', 'shuffle'] + ([] if set_id else ['more'])
    elif label('Property(home.type)') == 'set':  # Search's
        card.update(sub=label('Property(home.card.sub)'), picture=label('Property(home.art.fanart)'),
                    shuffle=('set', label('Property(home.dbid)')))
        found = ['open', 'shuffle']
    elif folder.startswith('plugin://plugin.video.kodiconnectforsilo/') and 'section=collection' in folder:
        query = parse_qs(urlsplit(folder).query)
        card.update(sub=label('Property(home.card.sub)') or label('Plot'), picture=art('landscape', 'fanart'),
                    shuffle=('collection', '%s:%s' % ((query.get('library') or [''])[0], (query.get('collection') or [''])[0])))
        found = ['open', 'shuffle'] + ([] if label('Property(silo.open)') else ['more'])
    elif kind == 'genre' or kind not in LIBRARY_TYPES and folder.startswith('videodb://') and '/genres/' in folder:
        found = ['open', 'more']
    else:
        return False
    from . import options
    return options.open_place(card, found)


def request_menu(item='ListItem.%s'):
    """A card of a title not in the library (Home's Requests rows, the
    Requests browse page, a request's info page): Request and Details in the
    side panel. Whether it was one."""
    def prop(name):
        return (xbmc.getInfoLabel(item % ('Property(home.request.%s)' % name)) or
                xbmc.getInfoLabel(item % ('Property(silo.request.%s)' % name)))
    tmdb = prop('tmdb')
    if not tmdb.isdigit() or xbmc.getInfoLabel(item % 'DBID') not in ('', '0', '-1'):
        return False
    from . import options

    def label(name):
        return xbmc.getInfoLabel(item % name)
    return options.open_request({
        'type': prop('type'), 'tmdb': tmdb, 'library': prop('library'),
        # A title Silo can still request shows no state; a queued, pending
        # or declined one does (rows.py's request.state).
        'requestable': prop('requestable') != 'false' and not xbmc.getInfoLabel(item % 'Property(home.request.state)'),
        'title': label('Property(home.card.title)') or label('Label'),
        'sub': label('Property(home.card.sub)') or label('Property(silo.request.caption)'),
        'plot': label('Property(home.plot)') or label('Plot'),
        'picture': (label('Property(home.art.landscape)') or label('Property(home.art.fanart)') or
                    label('Art(fanart)') or label('Art(landscape)'))})


def info_menu():
    """Menu or long OK on Skyline's info page (Kodi's video information window):
    on a film, episode or series card, the side panel (play, Silo's lists, More
    options: Kodi's own menu); anywhere else, Kodi's own menu. The focused
    card of a row (the season's episodes) comes first: ListItem is the item
    the page was opened for, not the card in focus."""
    item = 'ListItem.%s'
    focused = xbmc.getInfoLabel('System.CurrentControlId')
    if focused.isdigit() and xbmc.getInfoLabel('Container(%s).ListItem.DBID' % focused):
        item = 'Container(%s).ListItem.%%s' % focused
    elif focused.isdigit() and xbmc.getInfoLabel('Container(%s).ListItem.Label' % focused) and \
            place_menu('Container(%s).ListItem.%%s' % focused):
        return  # an Also In card: the collection's, not the page's title
    kind = xbmc.getInfoLabel(item % 'DBType')
    dbid = xbmc.getInfoLabel(item % 'DBID')
    # A series too (More Like This, the person's titles): Silo's lists, no Play.
    if kind not in LIBRARY_TYPES or not dbid.isdigit() or int(dbid) <= 0:
        if not request_menu(item):
            xbmc.executebuiltin('Action(ContextMenu)')
        return
    from . import options
    if not options.open_silo(kind, dbid, xbmc.getCondVisibility('Integer.IsGreater(%s,0)' % (item % 'PlayCount')),
                             False, playable=True):
        xbmc.executebuiltin('Action(ContextMenu)')


def tv_card_menu(channel_id, recent=''):
    """Menu (or long OK) on a TV page card of a channel or a live match: the
    options panel (options.py), as Menu in Live TV: Start over,
    Watch live and, on a Recent channels card, Remove. False when the
    channel isn't known (the card's other menu, if any, instead)."""
    details = (kodi.jsonrpc('PVR.GetChannelDetails', channelid=int(channel_id)) or {}).get('channeldetails') or {}
    if not details.get('label'):
        return False
    from . import options
    options.open_for(details['label'], recent=recent)
    return True


HERO_BUTTONS = (4801, 4802)  # Skyline's hero Play and More info (Home, Movies, Series)
LIBRARY_TYPES = ('movie', 'tvshow', 'episode')


def home_title():
    """The library title Skyline's Home, Movies or Series has focused, as
    (type, dbid): the focused card of a row, or the hero's (whose buttons act
    on the card of the row last focused); else (None, None). A card Skyline
    publishes carries home.type and home.dbid; one of Kodi's own lists, its
    DBType and DBID. A title Silo can request has neither."""
    row = xbmc.getInfoLabel('Window(Home).Property(silo.row)')
    if not row.isdigit():
        return None, None
    on_row = xbmc.getCondVisibility('Control.HasFocus(%s)' % row)
    if not on_row and not any(xbmc.getCondVisibility('Control.HasFocus(%d)' % b) for b in HERO_BUTTONS):
        return None, None
    item = 'Container(%s).ListItem.%%s' % row
    if xbmc.getInfoLabel(item % 'Property(home.request.tmdb)'):
        return None, None
    kind, dbid = xbmc.getInfoLabel(item % 'Property(home.type)'), xbmc.getInfoLabel(item % 'Property(home.dbid)')
    if not kind:
        kind, dbid = xbmc.getInfoLabel(item % 'DBType'), xbmc.getInfoLabel(item % 'DBID')
    if kind in LIBRARY_TYPES and dbid.isdigit() and int(dbid) > 0:
        return kind, dbid
    return None, None


def focused_title():
    """The title under the focus for Info (listinfo) on Skyline's Home, Movies,
    Series and list pages: ('request', type, tmdb) for a title Silo hasn't got,
    ('info', type, dbid) for a library title or box set, else None (a button,
    a channel, a match...). A card Skyline publishes carries home.type and
    home.dbid; one of Kodi's own lists, its DBType and DBID."""
    focused = xbmc.getInfoLabel('System.CurrentControlId')
    if not focused.isdigit() or not xbmc.getCondVisibility('Integer.IsGreater(Container(%s).NumItems,0)' % focused):
        return None
    item = 'Container(%s).ListItem.%%s' % focused

    def label(name):
        return xbmc.getInfoLabel(item % name)
    if label('Property(home.tv.play)') or label('Property(home.request.more)'):
        return None  # the TV page's cards and Requests' "more" card: OK doesn't open a page either
    tmdb = label('Property(home.request.tmdb)') or label('Property(silo.request.tmdb)')
    if tmdb.isdigit() and label('DBID') in ('', '0', '-1'):
        return 'request', label('Property(home.request.type)') or label('Property(silo.request.type)') or 'movie', tmdb
    kind, dbid = label('Property(home.type)'), label('Property(home.dbid)')
    if not kind:
        set_id = folded_set(focused, item)
        kind, dbid = ('set', set_id) if set_id else (label('DBType'), label('DBID'))
    if kind in LIBRARY_TYPES + ('set',) and dbid.isdigit() and int(dbid) > 0:
        return 'info', kind, dbid
    return None


def list_info(base):
    """Info on Skyline's Home, Movies, Series and list pages (zz_skyline_home.xml):
    Silo's info page, as OK opens it; Kodi's own Info opens its bare dialog
    for the lists filled from a path. Anything but a title: Kodi's Info."""
    found = focused_title()
    if not found:
        xbmc.executebuiltin('Action(Info)')
        return
    if xbmc.getCondVisibility('Window.IsVisible(movieinformation)'):
        # Over an info page (a person's titles): Kodi can't open a second one, so
        # OK's own way, which closes both pages and notes the trail for Back.
        xbmc.executebuiltin('Action(Select)')
        return
    from . import plugin
    what, kind, ident = found
    if what == 'request':
        plugin.request_info(base, kind, ident)
    else:
        plugin.info(kind, ident)


def home_play():
    """Skyline's Play/Pause key on Home, Movies and Series (zz_skyline_home.xml):
    a library title's card plays as the hero's Play plays it (a film from where
    it was left, a show at its next episode), so any row can play without the
    hero; anywhere else the key does what it always does."""
    kind, dbid = home_title()
    if not kind:
        xbmc.executebuiltin('Action(PlayPause)')
        return
    from .plugin import play_item
    play_item(kind, dbid)


# Skyline's TV page: its tab, and the condition it's showing with its preview
# playing (build_home.py's TV_TAB and TV_PREVIEWING).
TV_TAB = 9006
TV_PREVIEWING = ('VideoPlayer.Content(LiveTV) + Window.IsActive(home) + '
                 'String.IsEqual(Window(Home).Property(silo.page),tv)')
BAR = 9000  # Skyline's menu bar


def home_back():
    """Back on Home (zz_skyline_home.xml). Kodi's Home goes full screen on Back
    whenever something plays, before the focused control's own Back: on
    Skyline's TV page, whose preview always plays, Back from its rows and
    buttons goes to the TV tab, as on the other pages; from the bar, full
    screen as before. Anywhere else, Back as usual."""
    if xbmc.getCondVisibility(TV_PREVIEWING) and not xbmc.getCondVisibility('ControlGroup(%d).HasFocus()' % BAR):
        xbmc.executebuiltin('SetFocus(%d)' % TV_TAB)
        return
    xbmc.executebuiltin('Action(Back)')


def list_menu():
    """Menu or long OK on Skyline's own list pages (zz_skyline_home.xml):
    Browse, Search, Collection and a person's titles. A library title gets
    Silo's side panel, as on Home, with Kodi's own menu under More options
    (they are Kodi's list items, so they have one; Search's cards are the
    add-on's own, finder.py, and have none); a title Silo hasn't got,
    Request and Details in the panel (request_menu); a box set, a collection
    or a genre, theirs (place_menu); anything else (a button, a letter),
    Kodi's own menu."""
    focused = xbmc.getInfoLabel('System.CurrentControlId')
    if not focused.isdigit() or not xbmc.getCondVisibility('Integer.IsGreater(Container(%s).NumItems,0)' % focused):
        xbmc.executebuiltin('Action(ContextMenu)')
        return
    item = 'Container(%s).ListItem.%%s' % focused
    if request_menu(item):
        return
    ours = xbmc.getInfoLabel(item % 'Property(home.type)')
    kind = ours or xbmc.getInfoLabel(item % 'DBType')
    dbid = xbmc.getInfoLabel(item % ('Property(home.dbid)' if ours else 'DBID'))
    set_id = folded_set(focused, item)
    if set_id or kind not in LIBRARY_TYPES or not dbid.isdigit() or int(dbid) <= 0:
        if not place_menu(item, set_id):
            xbmc.executebuiltin('Action(ContextMenu)')
        return
    from . import options
    watched = (bool(xbmc.getInfoLabel(item % 'Property(home.playcount)')) if ours else
               xbmc.getCondVisibility('Integer.IsGreater(%s,0)' % (item % 'PlayCount')))
    if not options.open_silo(kind, dbid, watched, bool(xbmc.getInfoLabel(item % 'Property(silo.dismiss)')), more=not ours):
        xbmc.executebuiltin('Action(ContextMenu)')


def library_menu(listitem):
    """Kodi's context menu's "Silo" on a library title (Browse, a page's rails)."""
    tag = listitem.getVideoInfoTag()
    card_menu(tag.getMediaType(), str(tag.getDbId()), tag.getPlayCount() > 0,
              bool(listitem.getProperty('silo.dismiss')))


def card_menu(kind, dbid, watched, dismissable):
    """Netflix's card menu, with Silo's lists, as Live TV's side panel
    (options.open_silo): Remove from Continue Watching (a card there), the
    watchlist, a rating, watched or not, and Not interested (Silo's
    recommendations then leave the title out). An episode's card acts on its
    show, but for Mark watched."""
    from . import options
    options.open_silo(kind, dbid, watched, dismissable)


def _not_interested(content_id, marked):
    answer = ask_service('command/not_interested', timeout=20, id=content_id, on='1' if marked else '0')
    if answer.get('error'):
        kodi.notify(answer['error'])
    else:
        kodi.notify(kodi.string(30209 if marked else 30294))


def _dismiss(kind, dbid):
    answer = ask_service('command/dismiss', timeout=20, type=kind, dbid=dbid)
    if answer.get('error'):
        kodi.notify(kodi.string(30181) % answer['error'])
        return False
    return True


# Skyline's keys by their plugin mode (zz_skyline_home.xml), but Info
# (listinfo, which needs the plugin's address). They come with every press
# of Back, Play, Menu and Info on Home and the list pages, mostly to do what
# the key does anyway, so default.py runs them before loading the plugin: in
# a fresh Python its imports took 20 of a key's 28 ms on a Mac, more on a TV box.
KEYS = {'homeback': home_back, 'homeplay': home_play, 'homemenu': home_menu, 'infomenu': info_menu,
        'listmenu': list_menu}


def key_mode(argv):
    """The mode a plugin call names first (?mode=...), as Skyline's keys call,
    read without parsing the rest."""
    query = argv[2] if len(argv) > 2 else ''
    return query[len('?mode='):].split('&', 1)[0] if query.startswith('?mode=') else ''


def run_key(mode, base):
    """Run Skyline's key for this plugin mode; whether mode was one."""
    if mode == 'listinfo':
        list_info(base)
    elif mode in KEYS:
        KEYS[mode]()
    else:
        return False
    return True
