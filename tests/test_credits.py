# -*- coding: utf-8 -*-
"""A person's titles not on the server, from TMDB."""
import pytest
import requests

from resources.lib.silokodi import credits, kodi, plugin


def entry(title, tmdb, kind='movie', year='2001', popularity=1.0, **more):
    names = ('title', 'release_date') if kind == 'movie' else ('name', 'first_air_date')
    return dict({'media_type': kind, 'id': tmdb, names[0]: title, names[1]: '%s-05-04' % year if year else '',
                 'popularity': popularity, 'vote_average': 7.86, 'vote_count': 900, 'overview': 'A plot',
                 'poster_path': '/p.jpg', 'backdrop_path': '/b.jpg', 'genre_ids': [18], 'adult': False}, **more)


class Reply:
    def __init__(self, answer, status=200):
        self.answer, self.status_code = answer, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError('%d for url: https://x/?api_key=secret' % self.status_code, response=self)

    def json(self):
        return self.answer


@pytest.fixture
def tmdb(monkeypatch):
    """TMDB's answer (answer['reply']), and what it was asked."""
    answer = {'asked': []}

    def get(address, params=None, timeout=None):
        answer['asked'].append((address, params, timeout))
        if isinstance(answer['reply'], Exception):
            raise answer['reply']
        return answer['reply']
    monkeypatch.setattr(credits.requests, 'get', get)
    monkeypatch.setattr(credits, 'TMDB_KEY', 'key')
    return answer


def titles(tmdb, database, cast=(), crew=()):
    tmdb['reply'] = Reply({'id': 31, 'cast': list(cast), 'crew': list(crew)})
    return [card['title'] for card in credits.missing('31', database)]


def add_title(open_kodi, media, kodi_id, tmdb_id):
    with open_kodi() as db:
        db.cursor.execute("INSERT INTO uniqueid(media_id, media_type, value, type) VALUES (?, ?, ?, 'tmdb')",
                          (kodi_id, media, str(tmdb_id)))


def test_leaves_out_what_kodis_library_has(tmdb, open_kodi, kodi_db_path):
    add_title(open_kodi, 'movie', 1, 13)
    add_title(open_kodi, 'tvshow', 2, 456)
    tmdb['reply'] = Reply({'cast': [entry('Night Train', 13), entry('The Signal', 614934, popularity=9),
                                    entry('Harbour', 456, 'tv'), entry('Six Weeks', 4613, 'tv')]})
    cards = credits.missing('31', kodi_db_path)
    assert [(c['type'], c['title'], c['year']) for c in cards] == [('movie', 'The Signal', 2001), ('series', 'Six Weeks', 2001)]
    assert cards[0]['tmdb'] == '614934' and cards[0]['rating'] == 7.9 and cards[0]['requestable'] is True
    assert cards[0]['state'] == cards[0]['label'] == ''  # nothing asked of Silo yet
    assert cards[0]['poster'].endswith('/w500/p.jpg') and cards[0]['backdrop'].endswith('/w1280/b.jpg')
    assert tmdb['asked'] == [('https://api.themoviedb.org/3/person/31/combined_credits', {'api_key': 'key'}, 10)]


def test_a_film_and_a_show_with_the_same_id_are_different_titles(tmdb, open_kodi, kodi_db_path):
    add_title(open_kodi, 'movie', 1, 100)
    assert titles(tmdb, kodi_db_path, [entry('A film', 100), entry('A show', 100, 'tv')]) == ['A show']


def test_skips_talk_shows_and_titles_with_no_year(tmdb, kodi_db_path):
    assert titles(tmdb, kodi_db_path, [
        entry('Late', 1, 'tv', genre_ids=[10767]), entry('The News', 2, 'tv', genre_ids=[10763]),
        entry('Announced', 3, year=''), entry('Not for here', 5, adult=True), entry('A film', 4)]) == ['A film']


def test_most_popular_first_with_guest_spots_after_the_rest(tmdb, kodi_db_path):
    assert titles(tmdb, kodi_db_path, [
        entry('A small film', 1, popularity=2), entry('Long runner', 2, 'tv', popularity=90, episode_count=1),
        entry('Their show', 3, 'tv', popularity=5, episode_count=40),
        entry('Count not known', 4, 'tv', popularity=4, episode_count=0)]) == \
        ['Their show', 'Count not known', 'A small film', 'Long runner']


def test_appearances_as_themselves_come_after_the_parts_they_played(tmdb, kodi_db_path):
    assert titles(tmdb, kodi_db_path, [
        entry('An awards show', 1, 'tv', popularity=90, episode_count=6, character='Self'),
        entry('A documentary', 2, popularity=50, character='Self - Narrator'),
        entry('Their film', 3, popularity=2, character='The Captain'), entry('Part not known', 4, popularity=1)]) == \
        ['Their film', 'Part not known', 'An awards show', 'A documentary']


def test_what_they_directed_counts_once_and_other_work_on_a_film_does_not(tmdb, kodi_db_path):
    assert titles(tmdb, kodi_db_path, [entry('Both', 1, popularity=3)],
                  [entry('Both', 1, popularity=3, job='Director'), entry('Directed', 2, popularity=2, job='Director'),
                   entry('Thanked', 4, job='Thanks'), entry('Made', 3, 'tv', job='Creator')]) == ['Both', 'Directed', 'Made']


def test_the_list_ends(tmdb, kodi_db_path):
    assert len(titles(tmdb, kodi_db_path, [entry('Film %d' % n, n) for n in range(1, 2000)])) == credits.LIMIT


def test_nothing_is_asked_without_a_key_or_an_id(tmdb, monkeypatch, kodi_db_path):
    assert credits.missing('', kodi_db_path) == [] and not credits.can_list('')
    monkeypatch.setattr(credits, 'TMDB_KEY', '')
    assert credits.missing('31', kodi_db_path) == [] and not credits.can_list('31')
    assert not tmdb['asked']


@pytest.mark.parametrize('reply, said', [(Reply({}, 401), 'TMDB: 401'), (requests.ConnectionError('api_key=secret'),
                                                                          'TMDB: ConnectionError')])
def test_no_answer_never_says_the_address(tmdb, kodi_db_path, reply, said):
    tmdb['reply'] = reply
    with pytest.raises(credits.NoAnswer) as raised:
        credits.missing('31', kodi_db_path)
    assert str(raised.value) == said


def test_the_page_says_when_tmdb_does_not_answer(tmdb, monkeypatch):
    shown, logged = {}, []
    monkeypatch.setattr(kodi, 'set_property', shown.__setitem__)
    monkeypatch.setattr(kodi, 'string', lambda number: 'text %d' % number)
    for name in ('setContent', 'endOfDirectory'):
        monkeypatch.setattr(plugin.xbmcplugin, name, lambda *_, **__: None, raising=False)
    monkeypatch.setattr(kodi, 'log', lambda message, *_: logged.append(message))
    tmdb['reply'] = Reply({}, 503)
    plugin.person_missing('plugin://x/', 1, '31')
    assert shown == {'list.problem': 'text 30424'} and logged == ['Not on server: TMDB: 503']
    tmdb['reply'] = Reply({'cast': []})
    plugin.person_missing('plugin://x/', 1, '31')
    assert shown == {'list.problem': ''}
