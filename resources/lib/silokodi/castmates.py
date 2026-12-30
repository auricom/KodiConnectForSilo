# -*- coding: utf-8 -*-
"""A title's cast, and what else in the library each of them is in, from
Kodi's own database: a Silo-style skin's info page lists the highlighted
person's other titles under the cast (More with <name>), and its player
the cast of what's playing.

Read only, and by name: Kodi keeps one row for each name, so a request's
cast (from Silo, not in Kodi's library) finds its people here too. Opening
the database is most of the cost (10 ms on a TV box; all of a film's cast,
under one more), so a page asks everything of it at once: page_facts."""
import sqlite3
from contextlib import closing, nullcontext

MAX_TITLES = 40  # of one person's, the newest
MAX_CAST = 20    # as an info page's (library.CAST_LIMIT)
# How a skin says a show's status: Silo's word for a library show (Kodi keeps
# it), TMDB's for one to request.
STATUS = {'returning': 'Returning', 'returning series': 'Returning', 'ended': 'Ended', 'canceled': 'Canceled',
          'cancelled': 'Canceled', 'upcoming': 'Upcoming', 'planned': 'Upcoming', 'in production': 'Upcoming'}

# Every film and show the people named are in; a show is watched with every episode watched, as Kodi has it.
# The + keeps SQLite from starting at every link of the library's (its index by type): 23 ms, not 0.3.
TITLES_SQL = '''
    SELECT DISTINCT actor.name, link.media_type, link.media_id, COALESCE(movie.c00, tvshow.c00),
        COALESCE(movie.premiered, tvshow.c05, ''), COALESCE(art.url, ''),
        CASE link.media_type WHEN 'movie' THEN COALESCE(files.playCount, 0) > 0
        ELSE EXISTS (SELECT 1 FROM episode WHERE episode.idShow = link.media_id)
            AND NOT EXISTS (SELECT 1 FROM episode JOIN files AS seen ON seen.idFile = episode.idFile
                            WHERE episode.idShow = link.media_id AND COALESCE(seen.playCount, 0) = 0) END
    FROM actor
    JOIN actor_link AS link ON link.actor_id = actor.actor_id AND +link.media_type IN ('movie', 'tvshow')
    LEFT JOIN movie ON link.media_type = 'movie' AND movie.idMovie = link.media_id
    LEFT JOIN files ON files.idFile = movie.idFile
    LEFT JOIN tvshow ON link.media_type = 'tvshow' AND tvshow.idShow = link.media_id
    LEFT JOIN art ON art.media_id = link.media_id AND art.media_type = link.media_type AND art.type = 'poster'
    WHERE actor.name IN (%s) AND COALESCE(movie.c00, tvshow.c00) IS NOT NULL'''
CAST_SQL = '''
    SELECT actor.name, link.role, link.cast_order, COALESCE(art.url, '')
    FROM actor_link AS link JOIN actor ON actor.actor_id = link.actor_id
    LEFT JOIN art ON art.media_id = actor.actor_id AND art.media_type = 'actor' AND art.type = 'thumb'
    WHERE link.media_id = ? AND link.media_type = ? ORDER BY link.cast_order LIMIT ?'''


def opened(path):
    """Kodi's database at a path, closed after; one already open stays so."""
    if isinstance(path, sqlite3.Connection):
        return nullcontext(path)
    return closing(sqlite3.connect('file:%s?mode=ro' % path, uri=True, timeout=1))


def page_facts(path, names, own=(), show_id=None):
    """An info page's: what else its cast is in (titles_with) and, a show's, its status."""
    with opened(path) as connection:
        return titles_with(connection, names, own), show_status(connection, show_id) if show_id else ''


def titles_with(path, names, own=()):
    """{name: their titles, newest first} for the people named who are in any
    but the title itself (own: its (type, id), and an episode's show's)."""
    names = [name for name in dict.fromkeys(names) if name]
    if not names:
        return {}
    with opened(path) as connection:
        rows = connection.execute(TITLES_SQL % ', '.join('?' * len(names)), names).fetchall()
    found = {}
    for name, kind, kodi_id, title, premiered, poster, watched in rows:
        if (kind, kodi_id) not in own:
            found.setdefault(name, []).append({'type': kind, 'dbid': kodi_id, 'title': title, 'premiered': premiered,
                                               'poster': poster, 'watched': bool(watched)})
    for titles in found.values():
        titles.sort(key=lambda title: title['title'] or '')
        titles.sort(key=lambda title: title['premiered'], reverse=True)
        del titles[MAX_TITLES:]
    return found


def cast_of(path, kind, kodi_id, show_id=None):
    """A title's cast as Kodi's JSON-RPC names its fields (name, role, order,
    thumbnail); an episode with none of its own has its show's (Silo gives
    few episodes a cast)."""
    with opened(path) as connection:
        for its_kind, its_id in ((kind, kodi_id), ('tvshow', show_id)):
            rows = connection.execute(CAST_SQL, (its_id, its_kind, MAX_CAST)).fetchall() if its_id else []
            if rows:
                return [{'name': name, 'role': role or '', 'order': order, 'thumbnail': thumb}
                        for name, role, order, thumb in rows]
    return []


def show_status(path, show_id):
    """A show's status as a skin says it: Returning, Ended, Upcoming or ''."""
    with opened(path) as connection:
        row = connection.execute('SELECT c02 FROM tvshow WHERE idShow = ?', (int(show_id),)).fetchone()
    return status_name(row[0] if row else '')


def status_name(status):
    return STATUS.get((status or '').strip().lower(), '')
