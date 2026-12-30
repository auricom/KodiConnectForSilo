# -*- coding: utf-8 -*-
"""A title's tagline, length and date, as a skin's hero and info page say them."""
import pytest

from resources.lib.silokodi import mapping, rows

FILM = {'movieid': 7, 'title': 'Night Train', 'year': 2026, 'runtime': 7745, 'genre': ['Drama', 'Crime'],
        'tagline': 'Every passenger.\nOne stop.', 'premiered': '2026-09-28', 'cast': [{'name': 'Ann', 'order': 0}]}


@pytest.mark.parametrize('seconds, said', [
    (7740, '2 h 9 min'), (7799, '2 h 9 min'), (7200, '2 h'), (2700, '45 min'), (3600, '1 h'), (59, ''), (0, ''), (None, '')])
def test_a_length_is_worded_as_the_time_left_is(seconds, said):
    assert mapping.length_label(seconds) == said


def test_a_films_card_has_its_length_and_its_tagline_beside_its_cast():
    card = rows.card('movie', FILM)
    assert card['hero.facts'] == card['hero.meta'] == '2026 · 2 h 9 min · Drama'
    assert card['hero.tagline'] == 'Every passenger. One stop.' and card['hero.detail'] == 'Ann'
    assert 'hero.tagline' in rows.FIELDS
    assert rows.card('movie', dict(FILM, tagline='', runtime=0))['hero.facts'] == '2026 · Drama'


def test_a_shows_tagline_is_the_text_kept_with_it():
    show = {'tvshowid': 3, 'title': 'The Signal', 'year': 2024, 'genre': ['Drama'],
            'art': {'silotagline': 'image://Listen%20closely%2c%20it%20said./'}}
    card = rows.card('tvshow', show)
    assert card['hero.tagline'] == 'Listen closely, it said.' and card['hero.facts'] == '2024 · Drama'
    # An episode's card has it too: Kodi gives the show's art with the episode's.
    said = {'tvshow.silotagline': show['art']['silotagline']}
    episode = dict(show, showtitle='The Signal', season=1, episode=2, runtime=3000, art=said)
    assert rows.card('episode', episode, show)['hero.tagline'] == 'Listen closely, it said.'
    assert rows.card('episode', episode, show)['hero.facts'] == 'S1 E2 · The Signal'
    assert rows.card('episode', dict(episode, art={}), show)['hero.tagline'] == ''


def test_the_info_page_has_a_films_whole_date_but_not_a_made_up_one():
    assert mapping.skyline_properties('movie', FILM)['silo.premiered'] == '28 Sep 2026'
    assert mapping.skyline_properties('movie', FILM)['silo.length'] == '2 h 9 min'
    # Silo knows only the year: Kodi's library has its first day.
    assert mapping.skyline_properties('movie', dict(FILM, premiered='2026-01-01'))['silo.premiered'] == ''
    assert mapping.skyline_properties('movie', dict(FILM, premiered=''))['silo.premiered'] == ''
