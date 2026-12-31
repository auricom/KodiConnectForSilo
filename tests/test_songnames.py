# -*- coding: utf-8 -*-
"""Names cut to the skin's room for them (songnames.py)."""
import pytest

from resources.lib.silokodi import songnames

LONG = 'Some Song (feat. A Guest) [Somebody X Somebody Remix]'


@pytest.mark.parametrize('title, name', [
    (LONG, 'Some Song (feat. A Guest)'),
    ('Some Song (Live)', 'Some Song (Live)'),  # there's room for it
    ('A Long Name for a Song (In Brackets) That Goes On', u'A Long Name for a Song\u2026'),
    ('(Everything about this one is in brackets)', u'(Everything about this\u2026'), ('', '')])
def test_a_name_on_one_line(title, name):
    assert songnames.one_line(title, 14) == name


@pytest.mark.parametrize('title, name', [
    ('Short', 'Short'), ('', ''), (LONG, LONG),
    ('Music for a Very Long Drive Through the Rain at Night', 'Music for a Very Long Drive Through the Rain at Night'),
    ('Music for a Very Long Drive Through the Rain at Night and Home', u'Music for a Very Long Drive Through the Rain at Night\u2026'),
    ('A' * 60, 'A' * 17 + u'\u2026')])
def test_a_name_on_two_lines(title, name):
    assert songnames.two_lines(title, 14 if title != LONG else 18) == name


def test_the_room_is_kept():
    for title in (LONG * 3, 'WWW MMM ' * 20, u'\u97f3\u697d' * 30, u'\u00c9t\u00e9 ' * 30):
        assert songnames.width(songnames.cut(title, 14)) <= 14
        assert songnames.cut(title, 14).endswith(u'\u2026')


def test_no_joining_word_is_left_at_the_end():
    assert songnames.cut('Somebody Long Named & Another', 14) == u'Somebody Long Named\u2026'


@pytest.mark.parametrize('title, album, shown', [
    ('Some Song (The Long Way)', 'Some Song (The Long Way) - Single', False),
    ('Some Song (feat. A Guest) [Somebody Remix]', 'Some Song (feat. A Guest) [Remixes] - Single', False),
    ('Some Song', 'some song - EP', False), ('Some Song', 'Some Song', False), ('Some Song', '', False),
    ('One', 'One More Album', True), ('Some Song', 'An Album (Deluxe Edition)', True), ('(In Brackets)', '(Others) - Single', True)])
def test_an_album_that_says_the_song_again_is_left_out(title, album, shown):
    assert songnames.album_shown(title, album) == (album if shown else '')
