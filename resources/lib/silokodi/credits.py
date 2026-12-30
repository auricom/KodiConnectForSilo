# -*- coding: utf-8 -*-
"""A person's titles Silo doesn't have, for Skyline's person page to request.

Silo only lists a person's titles in the library, so their other credits come
from TMDB, all of them in one request. Kodi's library says which of them are
here. Whether Silo can request one shows on its request page, when it's opened:
asking first would take a request per title.
"""
import sqlite3

import requests

from . import kodi, kodidb, mapping

# This add-on's own TMDB key (themoviedb.org, Settings, API: the short "API Key"). Every installed copy carries it, so it
# is no secret; without one there's no Not on server.
TMDB_KEY = '5265a73cdce20aad606ad18a4d982580'
ADDRESS = 'https://api.themoviedb.org/3/person/%s/combined_credits'
TIMEOUT = 10
LIMIT = 60  # ten rows of the page's grid
GENRE_TALK, GENRE_NEWS = 10767, 10763
PASSING_THROUGH = {GENRE_TALK, GENRE_NEWS}  # a guest spot on one of these isn't the person's work
MADE_IT = {'Director', 'Creator'}  # behind the camera, what a person is looked up for
GUEST_EPISODES = 2  # in this few episodes of a show, they're a guest: after the rest


class NoAnswer(Exception):
    """TMDB couldn't be asked, or wouldn't say."""


def can_list(tmdb_id):
    return bool(TMDB_KEY and tmdb_id)


def missing(tmdb_id, database=None):
    """Cards (mapping.request_card's shape) for a person's titles not in Kodi's
    library, most popular first; NoAnswer when TMDB doesn't give them."""
    if not can_list(tmdb_id):
        return []
    answer = ask(tmdb_id)
    made = [entry for entry in answer.get('crew') or [] if entry.get('job') in MADE_IT]
    credits = sorted((answer.get('cast') or []) + made,
                     key=lambda entry: (passing(entry), -(entry.get('popularity') or 0)))
    cards = {}
    for card in map(credit_card, credits):
        if card:
            cards.setdefault((card['type'], card['tmdb']), card)
    here = in_library(list(cards.values()), database)
    return [card for title, card in cards.items() if title not in here][:LIMIT]


def ask(tmdb_id):
    try:
        reply = requests.get(ADDRESS % tmdb_id, params={'api_key': TMDB_KEY}, timeout=TIMEOUT)
        reply.raise_for_status()
        return reply.json()
    except (requests.RequestException, ValueError) as error:
        # Not the error itself: it names the address, key and all.
        code = getattr(getattr(error, 'response', None), 'status_code', None)
        raise NoAnswer('TMDB: %s' % (code or type(error).__name__))


def passing(entry):
    """A guest spot, or being themselves (an awards show, a documentary): after the parts they played."""
    guest = entry.get('media_type') == 'tv' and 0 < (entry.get('episode_count') or 0) <= GUEST_EPISODES
    return guest or (entry.get('character') or '').startswith('Self')


def credit_card(entry):
    """TMDB's entry as a request card; None for what can't be one: a title not
    out yet with no year, a talk show."""
    kind = {'movie': 'movie', 'tv': 'series'}.get(entry.get('media_type'))
    year = (entry.get('release_date') or entry.get('first_air_date') or '')[:4]
    if not kind or not entry.get('id') or not year.isdigit() or entry.get('adult'):
        return None
    if PASSING_THROUGH & set(entry.get('genre_ids') or []):
        return None
    return mapping.request_card(dict(entry, media_type=kind, tmdb_id=str(entry['id']), year=int(year),
                                     title=entry.get('title') or entry.get('name') or '', request={'requestable': True}))


def in_library(cards, database=None):
    """Which cards' (type, tmdb id) Kodi's library has, by the ids the sync wrote."""
    if not cards:
        return set()
    path = database or kodidb.find_video_db(kodi.database_dir())[0]
    if not path:
        return set()
    connection = sqlite3.connect('file:%s?mode=ro' % path, uri=True, timeout=10)
    try:
        # All of them, not the cards': a person can have more credits than SQLite takes in one question.
        return {('movie' if media == 'movie' else 'series', value) for media, value in connection.execute(
            "SELECT media_type, value FROM uniqueid WHERE type = 'tmdb' AND media_type IN ('movie', 'tvshow')")}
    finally:
        connection.close()
