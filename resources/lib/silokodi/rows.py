# -*- coding: utf-8 -*-
"""Silo's rows as window properties, for a skin to draw without a plugin.

A plugin row costs Kodi starting Python every time the row loads (about
0.5 s a row on a SHIELD, most of a row's time), and a Kodi library list
can't keep Silo's order (a title is #1 in one row and #7 in another). So
the service publishes Home's and Requests' rows' cards, in Silo's order,
as Home window properties (Movies' and Series' rows Kodi can order load from the library;
the others stay plugin rows, as static cards for every page made the skin
slow to load):

    silo.<page>.<row>.<card>.<field>   (row 1-MAX_ROWS, card 1-CARDS)

with the text a Silo-style skin shows already made, and the artwork already
resolved (an episode falls back to its show's). A card's `type` and `dbid`
open its info page; a title Silo can request has `request.type` and
`request.tmdb` instead.
"""
import hashlib
import os
import time
from urllib.parse import quote, urlencode

from . import fileio, mapping

# Rows drawn as Netflix's Top 10 (a numeral beside each poster) until you
# choose them in the settings: Silo's ranked lists, by title, as Silo has no
# flag for one. Every card of such a row is numbered (rows hold CARDS).
DEFAULT_RANKED = ('Trending This Week', 'IMDb Popular')


# Silo's ranking rows, whose order is a chart: a title in their first ten
# has its place (Netflix's "#3 in Shows Today" over the hero), whether or not
# the row is drawn numbered.
RANKING_ROWS = ('Trending This Week', 'IMDb Popular', 'Popular on')
PLACES = 10


def ranking(title):
    return (title or '').startswith(RANKING_ROWS)


def ranked_rows(choice, sections):
    """The ids of Home rows to rank. choice: the setting (ids, 'none', or ''
    for the default: rows titled as DEFAULT_RANKED)."""
    if choice == 'none':
        return set()
    if choice:
        return set(choice.split(','))
    return set(str(section['id']) for section in sections
               if (section.get('title') or '').startswith(DEFAULT_RANKED))


# A Continue Watching card's third line when it isn't started (Silo's web app).
NEXT_EPISODE = 'Next Episode'
CARDS = 20  # cards per row; Silo's rows go up to 50 (most hold 13-20), and each costs a skin's load time
FIELDS = ('type', 'dbid', 'label', 'card.title', 'card.sub', 'card.wide_sub', 'hero.title', 'hero.meta',
          'hero.facts', 'rating.imdb', 'rating.tmdb', 'rating.rtcritic',
          'hero.tagline', 'hero.detail', 'plot', 'mpaa', 'badge1', 'badge2', 'badge3', 'dv', 'tint', 'percent', 'playcount',
          'episodes_left', 'new', 'left', 'dismiss', 'rank', 'place',
          'art.poster', 'art.landscape', 'art.still', 'art.fanart', 'art.clearlogo', 'request.type', 'request.tmdb',
          'status.tint',
          'request.library', 'request.state', 'request.more', 'request.logo', 'request.from', 'request.to',
          # A TV page card's action, channel logo, recent channel (its context menu's
          # Remove) and LIVE / UPCOMING tag (tvrows.py).
          # tv.iplayer: an iPlayer Continue watching card's programme (its menu's Remove).
          'tv.play', 'tv.logo', 'tv.recent', 'tv.tag', 'tv.iplayer')


def card(kind, details, show=None, tint='', landscape=''):
    """One card's fields, from Kodi's JSON-RPC details (and an episode's show).
    landscape: the wide art to show instead (an episode's series art)."""
    props = mapping.skyline_properties(kind, details, show)
    # Plain, as the title's own page has them: the artwork on Home is then the page's, already loaded.
    art = mapping.plain_art(details)
    landscape = mapping.unwrapped(landscape or '')
    episode = kind == 'episode'
    title = details.get('title') or details.get('label') or ''
    show_title = details.get('showtitle') or ''
    code = props.get('silo.code', '')
    year = str(details.get('year') or '') if details.get('year') else ''
    logo = art.get('clearlogo') or art.get('tvshow.clearlogo') or ''
    resume = details.get('resume') or {}
    percent = int(100 * resume['position'] / resume['total']) if resume.get('position') and resume.get('total') else 0
    if episode:
        meta = ' · '.join(part for part in (code, title) if part)
        detail = ' · '.join(part for part in (props.get('silo.aired', ''), props.get('silo.cast', '')) if part)
    else:
        # A film's length; a show has none.
        length = mapping.length_label(details.get('runtime'))
        facts = ' · '.join(part for part in (year, length, props.get('silo.genre', '')) if part)
        meta = ' · '.join(part for part in (facts, rating_markup(props.get('silo.rating', ''))) if part)
        detail = props.get('silo.cast', '')
    return {
        'type': kind, 'dbid': str(details.get('%sid' % kind) or details.get('id') or ''),
        'label': title,
        'card.title': show_title if episode else title,
        'card.sub': code if episode else year,
        'card.wide_sub': ' · '.join(part for part in (code, title) if part) if episode else year,
        'hero.title': '' if logo else (show_title if episode else title),
        # The tagline, for a skin to show in place of the detail line (who's in it). An episode's is its show's.
        'hero.tagline': mapping.show_tagline(art) if episode else props.get('silo.tagline', ''),
        'hero.meta': meta, 'hero.detail': detail, 'plot': details.get('plot') or '',
        # The info line in parts, for a skin that shows the ratings' marks
        # (Skyline: IMDb's badge, TMDB's wordmark): an episode's has none.
        'hero.facts': meta if episode else facts,
        'rating.imdb': '' if episode else props.get('silo.rating.imdb', ''),
        'rating.tmdb': '' if episode else props.get('silo.rating.tmdb', ''),
        'rating.rtcritic': '' if episode else props.get('silo.rating.rtcritic', ''),
        'mpaa': props.get('silo.mpaa', ''),
        'badge1': props.get('silo.badge1', ''), 'badge2': props.get('silo.badge2', ''),
        # The poster's colour for the hero's wash: the row's, else the one kept with the title (hero_extras).
        # An episode's own art has none: its show's (Kodi gives the show's art as tvshow.*).
        'badge3': props.get('silo.badge3', ''),
        'tint': tint or mapping.art_text(art.get('silotint') or art.get('tvshow.silotint')),
        # Dolby Vision's profile, apart: a skin adds it to the badge if it wants (DOLBY VISION 7.6).
        'dv': props.get('silo.dv', ''),
        'percent': str(percent) if percent else '', 'playcount': watched_mark(kind, details),
        'episodes_left': episodes_left(kind, details),
        # Netflix's marks: a show's new episode, a part-watched title's time left.
        'new': props.get('silo.new', ''), 'left': props.get('silo.left', ''),
        'art.poster': art.get('poster') or art.get('tvshow.poster') or art.get('thumb') or '',
        'art.landscape': landscape or (art.get('thumb') if episode and art.get('thumb') else
                                       art.get('landscape') or art.get('fanart') or art.get('tvshow.fanart') or ''),
        # An episode's own picture, for a skin that offers it instead of its show's (Skyline's SkylineEpisodeStills).
        'art.still': (art.get('thumb') or '') if episode else '',
        'art.fanart': art.get('fanart') or art.get('tvshow.fanart') or art.get('landscape') or '',
        'art.clearlogo': mapping.trimmed_logo(logo),
    }


def rating_markup(rating):
    """Silo's rating on the hero: the source dimmed, the score bold ("IMDb 6.6")."""
    source, _, score = rating.rpartition(' ')
    if not source:
        return rating
    return '[COLOR 66EDEDED]%s[/COLOR] [B]%s[/B]' % (source, score)


def episodes_left(kind, details):
    """A show you've started and not finished: its episodes left, for the
    watch-status corner as Silo's apps draw it. '' for any other title, and
    for a show not started (its count would be on every new show)."""
    if kind != 'tvshow':
        return ''
    total, watched = details.get('episode') or 0, details.get('watchedepisodes') or 0
    return str(total - watched) if 0 < watched < total else ''


def watched_mark(kind, details):
    """A card's watched mark: a film or episode played, a show with every
    episode watched (Kodi gives a show no play count)."""
    if kind == 'tvshow':
        episodes = details.get('episode') or 0
        return '1' if episodes and (details.get('watchedepisodes') or 0) >= episodes else ''
    return str(details.get('playcount') or '')


def request_card(card):
    """A title Silo can request (mapping.request_card), as a card."""
    meta = ' · '.join(part for part in (str(card.get('year') or ''),
                                        rating_markup('TMDB %.1f' % card['rating']) if card.get('rating') else '')
                    if part)
    available = card.get('state') == 'available'
    props = {
        'type': 'request', 'label': card.get('title') or '',
        'card.title': card.get('title') or '', 'card.sub': type_year(card),
        'card.wide_sub': type_year(card), 'hero.title': card.get('title') or '',
        # Silo's tags on the poster: LIBRARY when it's in, and its state.
        'request.library': '1' if available or card.get('content_id') else '',
        'request.state': 'Available' if available else card.get('label') or '',
        'hero.meta': meta, 'hero.detail': card.get('label') or '', 'plot': card.get('overview') or '',
        'hero.facts': str(card.get('year') or ''),
        'rating.tmdb': '%.1f' % card['rating'] if card.get('rating') else '',
        'art.poster': card.get('poster') or '', 'art.landscape': card.get('backdrop') or '',
        'art.fanart': card.get('backdrop') or '',
        'request.type': card.get('type') or '', 'request.tmdb': str(card.get('tmdb') or ''),
    }
    props.update(request_status(card))
    return props


def type_year(card):
    """Silo's line under a request card: "MOVIE · 2026", "SERIES · 2021"."""
    kind = 'SHOW' if card.get('type') in ('series', 'tvshow') else 'MOVIE'
    return '%s · %s' % (kind, card['year']) if card.get('year') else kind


def colour(value):
    """A "#rrggbb" colour as Kodi's AARRGGBB."""
    value = (value or '').lstrip('#')
    return 'FF' + value.upper() if len(value) == 6 else ''


def brand_card(item, kind, picture=None):
    """A Studios, Networks or Genres card (kind: studio, network, genre):
    its logo (TMDB's, in white) or, for a genre, its name on its colours;
    request.more is the browse page it opens. picture: the hero's backdrop
    and tint (its most popular title's)."""
    name = item.get('display_name') or item.get('slug') or ''
    picture = picture or {}
    return {'type': 'brand', 'label': name, 'card.title': name, 'hero.title': name,
            'art.fanart': picture.get('backdrop') or '', 'tint': picture.get('tint') or '',
            'request.logo': item.get('logo_url') or '', 'request.from': colour(item.get('gradient_from')),
            'request.to': colour(item.get('gradient_to')),
            'request.more': 'browse:%s:%s' % (kind, item.get('slug') or '')}


def request_status(card):
    """A request's status for a Silo-style skin: the dot colour beside the
    card's caption and the hero's phrase. (Silo's four-step track under it,
    status.seg1-4, went: no skin draws it.)"""
    return {'status.tint': card.get('tint') or '', 'hero.detail': card.get('long') or card.get('label') or ''}


# A row past a skin's inline ones (Skyline's first four on Home, Movies and
# Series) is written as a playlist file instead. Inline cards are parsed as the
# skin loads, and more slowly the more there are: on a TV box Kodi took 6 s
# with four rows a page, 16 s with all 34. A playlist's #KODIPROP lines give
# its items the same home.* properties, and Kodi lists it with no Python. With
# no cost to the skin, it holds a row's every card (Silo's rows go up to 50).
FILE_CARDS = 50
PLUGIN_PATH = 'plugin://plugin.video.kodiconnectforsilo/'


# Kodi lists a playlist as a folder only when it holds more than one item
# (one is taken for a link to a stream: its FileDirectoryFactory), so a row of
# one card showed nothing: a lone item gets a hidden one after it.
HIDDEN_ITEM = ['#EXTINF:-1,', '#KODIPROP:node.visible=false', PLUGIN_PATH]


def one_line(value):
    """A field's text on one line of a playlist (Kodi's [CR] for its breaks)."""
    return str(value).replace('\r\n', '[CR]').replace('\n', '[CR]').replace('\r', '[CR]')


def item_path(fields):
    """A playlist item's path: what OK does without the skin's own actions."""
    if fields.get('type') and fields.get('dbid'):
        return '%s?mode=info&type=%s&dbid=%s' % (PLUGIN_PATH, fields['type'], fields['dbid'])
    if fields.get('request.tmdb'):
        return '%s?mode=request_info&type=%s&tmdb=%s' % (PLUGIN_PATH, fields.get('request.type', ''),
                                                        fields['request.tmdb'])
    return PLUGIN_PATH


def row_file_text(cards):
    """A row's cards as an M3U playlist: each card's label, its fields as
    home.<field> properties (#KODIPROP), as a published row's items have them."""
    lines = ['#EXTM3U']
    for fields in cards:
        lines.append('#EXTINF:-1,%s' % one_line(fields.get('label') or fields.get('card.title') or ''))
        lines += ['#KODIPROP:home.%s=%s' % (field, one_line(fields[field]))
                  for field in FIELDS if fields.get(field)]
        lines.append(item_path(fields))
    if len(cards) == 1:
        lines += HIDDEN_ITEM
    return '\n'.join(lines) + '\n'


def playlist_name(prefix, data):
    return '%s-%s.m3u' % (prefix, hashlib.sha1(data).hexdigest()[:12])


def is_whole(path):
    """Whether a playlist is there and holds what it was written with: its name says what that was."""
    try:
        with open(path, 'rb') as handle:
            data = handle.read()
    except (IOError, OSError):
        return False
    name = os.path.basename(path)
    return name == playlist_name(name.rpartition('-')[0], data)


def write_playlist(folder, prefix, text, lasting=True):
    """A playlist written to folder, named by its content: its path, and a
    skin's list showing it, change only when the items do. One left empty or
    cut short (a box losing power as it was written) is written again: kept
    for its name, its row stayed blank for as long as its items stayed."""
    data = text.encode('utf-8')
    path = os.path.join(folder, playlist_name(prefix, data))
    if not is_whole(path):
        fileio.write_atomic(path, data, lasting=lasting)  # a list never reads half a file
    return path


def without_broken_files(props):
    """Rows as last published, those whose file is missing or not whole as rows with no cards: published again,
    their file (its name the same) is news to the skin's list, which reads it then."""
    broken = [key for key, value in props.items() if key.endswith('.file') and value and not is_whole(value)]
    return dict(props, **{name: value for key in broken
                          for name, value in ((key, ''), (key[:-len('file')] + 'cards', '0'))})


# The pages whose hero shows a card's plot (Home's, Movies' and Shows' leave it to the artwork): its two lines, in
# characters (measured on a library's plots).
PLOT_PAGES = ('requests', 'tv', 'recents')
PLOT_LIMIT = 108


def with_short_plots(cards, page):
    """A page's cards, their plots ending within the lines its hero has."""
    if page not in PLOT_PAGES:
        return cards
    return [dict(card, plot=mapping.shortened(card['plot'], PLOT_LIMIT)) if card.get('plot') else card
            for card in cards]


def file_row_properties(row, cards, page, folder):
    """A row's cards written to a playlist in folder, and the row's
    properties: the file's path and how many cards it has."""
    if not cards:
        return {'silo.%s.%d.file' % (page, row): '', 'silo.%s.%d.cards' % (page, row): '0'}
    path = write_playlist(folder, '%s-%d' % (page, row), row_file_text(with_short_plots(cards, page)))
    return {'silo.%s.%d.file' % (page, row): path, 'silo.%s.%d.cards' % (page, row): str(len(cards))}


def prune_row_files(folder, keep):
    """Remove the row files no property names now or did before this publish
    (a list may still be reading one of those)."""
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if path not in keep:
            try:
                os.remove(path)
            except OSError:
                pass


# ----- the info page's rows -----
# Its cast and Trailers & More rows as playlists, written as the page opens:
# a list asking the plugin for them waited for Python to start (0.3 s on a
# TV box) after the page had opened. Each item: (label, path, properties).

INFO_FILES_FOR = 24 * 3600  # seconds an unused info page file is kept
EMPTY = 'empty'  # an empty folder: an empty row (Kodi won't list an empty playlist)


def info_list_text(entries):
    """Items as an M3U playlist: each one's label, then its properties."""
    lines = ['#EXTM3U']
    for label, path, props in entries:
        lines.append('#EXTINF:-1,%s' % one_line(label))
        lines += ['#KODIPROP:%s=%s' % (key, one_line(value)) for key, value in props.items() if value]
        lines.append(path)
    if len(entries) == 1:
        lines += HIDDEN_ITEM
    return '\n'.join(lines) + '\n'


def info_list_path(folder, prefix, entries):
    """The path for an info page's list: its items' playlist, or the empty
    folder when it has none (an empty path would leave a list showing the
    last page's: Kodi keeps the info page, and its lists, between pages)."""
    if not entries:
        return os.path.join(folder, EMPTY) + os.sep
    path = write_playlist(folder, prefix, info_list_text(entries), lasting=False)  # checked as each page opens
    os.utime(path)  # in use: kept another INFO_FILES_FOR
    return path


def cast_entries(cast, playing=''):
    """A title's cast (Kodi's or Silo's: name, role, thumbnail) in its order,
    as the info page's Cast & Crew row and the player's Cast. playing: the
    playing title (Silo's id): each one's path opens their page over it."""
    people = sorted(cast or [], key=lambda person: person.get('order', 999))
    over = 'over=1&id=%s&' % quote(playing) if playing else ''  # the name last (plugin.raw_tail)
    return [(person.get('name') or '', '%s?mode=person&%sname=%s' % (PLUGIN_PATH, over, quote(person.get('name') or '')),
             {'silo.role': person.get('role') or '', 'silo.thumb': person.get('thumbnail') or ''})
            for person in people]


KNOWN_FROM = 6  # titles named under the player's cast


def with_their_titles(folder, entries, titles):
    """The cast's row (cast_entries) with what else each of them is in
    (castmates.titles_with): how many (silo.with.count), the first few's
    names (silo.with.names) and a list of them (silo.with.file), which a
    skin shows as the row under the cast for the one highlighted."""
    out = []
    for name, path, props in entries:
        theirs = titles.get(name)
        if theirs:
            props = dict(props, **{
                'silo.with.count': '%d more' % len(theirs),
                'silo.with.names': ', '.join(title['title'] for title in theirs[:KNOWN_FROM])
                                   + (' …' if len(theirs) > KNOWN_FROM else ''),
                'silo.with.file': info_list_path(folder, 'with', title_entries(name, theirs))})
        out.append((name, path, props))
    return out


def title_entries(name, titles):
    """A person's titles as poster cards (home.* as Home's file rows)."""
    return [(title['title'], '%s?mode=info&type=%s&dbid=%d' % (PLUGIN_PATH, title['type'], title['dbid']),
             {'home.type': title['type'], 'home.dbid': str(title['dbid']), 'home.card.title': title['title'],
              'home.card.sub': title['premiered'][:4], 'home.art.poster': title['poster'],
              'home.playcount': '1' if title['watched'] else '',
              # Whose they are: Back from one waits for the row to be this person's again.
              'silo.with': name})
            for title in titles]


def also_in_entries(cards):
    """The collections a title is in (sync.also_in_cards) as the info page's
    Also In row: poster cards (home.* as Home's file rows) that open the
    collection's titles (silo.open; a playlist's item has no folder path)."""
    entries = []
    for card in cards or []:
        query = urlencode({'mode': 'widget', 'section': 'collection', 'library': card['library'],
                           'collection': card['id'], 'title': card['title']})
        entries.append((card['title'], PLUGIN_PATH + '?' + query,
                        {'home.type': 'collection', 'home.card.title': card['title'],
                         'home.art.poster': card.get('poster') or '',
                         'home.card.sub': mapping.count_of(card.get('count'), 'title'),
                         'silo.open': PLUGIN_PATH + '?' + query}))
    return entries


def video_entries(videos):
    """A title's YouTube videos (mapping.title_videos) as the info page's
    Trailers & More row; the skin plays silo.video.key."""
    return [(video['name'], '%s?mode=videos&key=%s' % (PLUGIN_PATH, quote(video['key'])),
             {'silo.video.key': video['key'], 'silo.thumb': video.get('thumb') or ''}) for video in videos or []]


def prune_info_files(folder, now=None):
    """Remove info page files not used for INFO_FILES_FOR."""
    now = now or time.time()
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if name != EMPTY and now - os.path.getmtime(path) > INFO_FILES_FOR:
                os.remove(path)
        except OSError:
            pass


def row_properties(row, cards, page='home', count=CARDS, fields=FIELDS):
    """Every property for a page's row `row` (1-based): its cards, then
    empty values for the `count` slots it doesn't fill, so a shorter row
    leaves none. fields: the ones the page's skin reads (the TV page's
    tvrows.CARD_FIELDS)."""
    props = {}
    cards = with_short_plots(cards, page)
    for index in range(1, count + 1):
        values = cards[index - 1] if index <= len(cards) else {}
        for field in fields:
            props['silo.%s.%d.%d.%s' % (page, row, index, field)] = values.get(field, '')
    props['silo.%s.%d.cards' % (page, row)] = str(min(len(cards), count))
    return props


# Skyline's invisible images on Home (silokodi.preload.1-8): a card's new
# picture is loaded there before the card switches to it.
PRELOAD = 8
PRELOAD_GROUP = 9190  # their group on Home: a skin without it gets no preloading
PRELOAD_ART = ('art.landscape', 'art.still', 'art.poster')


def pictures_to_preload(old, new, limit=PRELOAD):
    """The pictures cards will change to, Home's first and in row order:
    a skin's row keeps each slot's image control, and Kodi draws its old
    picture until the new one has loaded (a finished episode's card showed
    the last title's for half a second). [address]"""
    found = []
    for key, value in new.items():
        parts = key.split('.')  # silo.<page>.<row>.<slot>.art.<kind>
        if len(parts) != 6 or '.'.join(parts[4:]) not in PRELOAD_ART or not value or old.get(key) == value:
            continue
        if not (parts[2].isdigit() and parts[3].isdigit()):
            continue
        found.append((parts[1] != 'home', int(parts[2]), int(parts[3]), value))
    pictures = []
    for _, _, _, value in sorted(found):
        if value not in pictures:
            pictures.append(value)
    return pictures[:limit]
