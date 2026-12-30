# -*- coding: utf-8 -*-
"""A title's cast and what else each of them is in (castmates.py): the row
under an info page's cast, and the player's Cast."""
import os
import sqlite3
import time

import pytest

from resources.lib.silokodi import castmates, infotrail, kodi, kodidb, plugin, rows, service


@pytest.fixture
def library(kodi_db_path):
    """Two films and a show: Ann in all three, Ben in one film and the show, Cat in one film."""
    db = sqlite3.connect(kodi_db_path)
    people = {'Ann': 1, 'Ben': 2, 'Cat': 3}
    db.executemany('INSERT INTO actor(actor_id, name) VALUES (?, ?)', [(i, name) for name, i in people.items()])
    db.execute("INSERT INTO art(media_id, media_type, type, url) VALUES (1, 'actor', 'thumb', 'http://art/ann')")
    for kodi_id, title, premiered, plays in ((10, 'First', '2001-05-01', 1), (11, 'Second', '2020-02-03', None)):
        db.execute('INSERT INTO files(idFile, idPath, strFilename, playCount) VALUES (?, 1, ?, ?)', (kodi_id, title, plays))
        db.execute('INSERT INTO movie(idMovie, idFile, c00, premiered) VALUES (?, ?, ?, ?)', (kodi_id, kodi_id, title, premiered))
        db.execute("INSERT INTO art(media_id, media_type, type, url) VALUES (?, 'movie', 'poster', ?)", (kodi_id, 'http://art/%d' % kodi_id))
    db.execute("INSERT INTO tvshow(idShow, c00, c02, c05) VALUES (10, 'Series', 'returning', '2010-09-09')")
    db.execute("INSERT INTO files(idFile, idPath, strFilename, playCount) VALUES (20, 1, 'e1', 1)")
    db.execute("INSERT INTO episode(idEpisode, idFile, c00, c12, c13, idShow) VALUES (30, 20, 'One', '1', '1', 10)")
    for name, kind, kodi_id, role, order in (
            ('Ann', 'movie', 10, 'Queen', 0), ('Ann', 'movie', 10, 'Her twin', 3), ('Cat', 'movie', 10, 'Cook', 1),
            ('Ann', 'movie', 11, 'Judge', 0), ('Ben', 'movie', 11, 'Clerk', 1),
            ('Ben', 'tvshow', 10, 'Lead', 0), ('Ann', 'tvshow', 10, 'Guest', 1)):
        db.execute('INSERT INTO actor_link(actor_id, media_id, media_type, role, cast_order) VALUES (?, ?, ?, ?, ?)',
                   (people[name], kodi_id, kind, role, order))
    db.commit()
    db.close()
    return kodi_db_path


def test_each_ones_other_titles_newest_first(library):
    found = castmates.titles_with(library, ['Ann', 'Cat', 'Nobody', '', None], [('movie', 10), ('tvshow', None)])
    # Not the page's own film, though a show has the same number; Cat is in nothing else.
    assert [(title['type'], title['dbid'], title['title']) for title in found.pop('Ann')] == [
        ('movie', 11, 'Second'), ('tvshow', 10, 'Series')]
    assert found == {}
    assert castmates.titles_with(library, []) == {}


def test_a_title_once_whatever_they_play_in_it_and_whether_its_watched(library):
    titles = castmates.titles_with(library, ['Ann'], [('movie', 11)])['Ann']
    assert [(title['title'], title['watched']) for title in titles] == [('Series', True), ('First', True)]
    assert titles[1]['poster'] == 'http://art/10' and titles[0]['poster'] == ''
    db = sqlite3.connect(library)
    db.execute("INSERT INTO files(idFile, idPath, strFilename) VALUES (21, 1, 'e2')")
    db.execute("INSERT INTO episode(idEpisode, idFile, c00, c12, c13, idShow) VALUES (31, 21, 'Two', '1', '2', 10)")
    db.commit()
    db.close()
    assert not castmates.titles_with(library, ['Ann'], [('movie', 11)])['Ann'][0]['watched']  # an episode still to see


def test_an_episode_without_a_cast_has_its_shows(library):
    assert [person['name'] for person in castmates.cast_of(library, 'episode', 30, 10)] == ['Ben', 'Ann']
    first = castmates.cast_of(library, 'movie', 10)
    assert [(person['name'], person['role']) for person in first] == [('Ann', 'Queen'), ('Cat', 'Cook'), ('Ann', 'Her twin')]
    assert first[0]['thumbnail'] == 'http://art/ann'
    assert castmates.cast_of(library, 'episode', 30) == []


def test_a_shows_status_in_a_word(library):
    assert castmates.show_status(library, 10) == 'Returning'
    assert castmates.show_status(library, 99) == ''
    assert [castmates.status_name(status) for status in ('Returning Series', 'ended', 'Canceled', 'In Production', 'Released', None)] == [
        'Returning', 'Ended', 'Canceled', 'Upcoming', '', '']


def test_a_page_asks_it_all_in_one_go(library):
    titles, status = castmates.page_facts(library, ['Ann'], [('movie', 10)], 10)
    assert titles == castmates.titles_with(library, ['Ann'], [('movie', 10)]) and status == 'Returning'
    assert castmates.page_facts(library, ['Nobody']) == ({}, '')


def test_the_casts_row_says_what_else_each_is_in(library, tmp_path):
    folder = str(tmp_path / 'info')
    os.makedirs(folder)
    people = castmates.cast_of(library, 'movie', 10)
    entries = rows.with_their_titles(folder, rows.cast_entries(people), castmates.titles_with(library, ['Ann', 'Cat'], [('movie', 10)]))
    ann, cat = entries[0], entries[1]
    assert ann[2]['silo.with.count'] == '2 more' and ann[2]['silo.with.names'] == 'Second, Series'
    assert 'silo.with.file' not in cat[2] and cat[2]['silo.role'] == 'Cook'
    text = open(ann[2]['silo.with.file'], encoding='utf-8').read()
    assert '#KODIPROP:home.type=tvshow' in text and '#KODIPROP:home.card.sub=2010' in text
    assert text.count('#KODIPROP:silo.with=Ann') == 2 and 'mode=info&type=movie&dbid=11' in text


def test_only_the_first_few_titles_are_named():
    titles = {'Ann': [{'title': 'T%d' % n, 'type': 'movie', 'dbid': n, 'premiered': '', 'poster': '', 'watched': False} for n in range(8)]}
    kept = []
    rows_list = rows.info_list_path
    try:
        rows.info_list_path = lambda folder, prefix, entries: kept.append((prefix, len(entries))) or 'file'
        props = rows.with_their_titles('x', [('Ann', 'p', {})], titles)[0][2]
    finally:
        rows.info_list_path = rows_list
    assert props['silo.with.names'] == 'T0, T1, T2, T3, T4, T5 …' and props['silo.with.count'] == '8 more'
    assert kept == [('with', 8)]


def test_the_players_cast_opens_a_page_over_the_film():
    path = rows.cast_entries([{'name': 'Zoë & Co', 'role': ''}], 'movie-1')[0][1]
    assert path.endswith('?mode=person&over=1&id=movie-1&name=Zo%C3%AB%20%26%20Co')
    assert plugin.raw_tail(['', '', path[path.index('?'):]], 'name') == 'Zoë & Co'


class Records(object):
    def __init__(self, items):
        self.items = items

    def get(self, content_id):
        return self.items.get(content_id)


def playing(monkeypatch, library, tmp_path, content_id):
    its = type('S', (), {'db': Records({
        'film': {'kind': 'movie', 'kodi_id': 10}, 'show': {'kind': 'show', 'kodi_id': 10},
        'episode': {'kind': 'episode', 'kodi_id': 30, 'parent_id': 'show'}, 'new': {'kind': 'movie', 'kodi_id': None}})})()
    monkeypatch.setattr(kodi, 'profile_dir', lambda: str(tmp_path))
    monkeypatch.setattr(kodidb, 'find_video_db', lambda folder: (library, 131))
    return service.Service.playing_cast(its, content_id, its.db.get(content_id))


def test_whats_playings_cast(monkeypatch, library, tmp_path):
    text = open(playing(monkeypatch, library, tmp_path, 'film'), encoding='utf-8').read()
    assert text.index('Ann') < text.index('Cat') and 'over=1&id=film&name=Ann' in text
    text = open(playing(monkeypatch, library, tmp_path, 'episode'), encoding='utf-8').read()
    # Its show's cast, asked for by the show; and not the show itself among their others.
    assert 'over=1&id=show&name=Ben' in text and '#KODIPROP:silo.with.names=Second\n' in text and 'Series' not in text
    assert playing(monkeypatch, library, tmp_path, 'new') == '' and playing(monkeypatch, library, tmp_path, 'gone') == ''


def test_a_database_that_cant_be_read_costs_only_the_cast(monkeypatch, tmp_path):
    assert playing(monkeypatch, str(tmp_path / 'none.db'), tmp_path, 'film') == ''
    monkeypatch.setattr(kodidb, 'find_video_db', lambda folder: (str(tmp_path / 'none.db'), 131))
    assert plugin.cast_facts([{'name': 'Ann'}], show_id=10) == ({}, '')


def test_back_to_a_title_under_the_cast_asks_for_the_same_person():
    assert infotrail.picked('tok|73|4|2') == {'token': 'tok', 'control': '73', 'item': 3, 'cast': 1}
    assert infotrail.picked('tok|73|4|') == {'token': 'tok', 'control': '73', 'item': 3}
    trail = infotrail.next_trail([], {'open': {'mode': 'info'}, 'token': 'tok'}, infotrail.picked('tok|73|4|1'), 'fresh')
    assert trail == [{'open': {'mode': 'info'}, 'control': '73', 'item': 3, 'cast': 0}]


@pytest.mark.parametrize('leaves', [False, True])
def test_back_lands_on_the_title_though_kodi_moves_the_focus_late(monkeypatch, leaves):
    # The page opened a second time: its row is already that person's, and the
    # highlight gets to them only after the call that asked for it.
    done, now = [], {'focus': '308', 'asked': 0}

    def label(name):
        if name == 'System.CurrentControlId':
            if now['asked']:
                now['asked'] += 1
                if now['asked'] > 4:
                    now['focus'] = '308' if leaves else '70'
            return now['focus']
        return {'Container(70).NumItems': '9', 'Container(73).NumItems': '5', 'Container(70).ListItem.Label': 'Ann Lee',
                'Container(73).ListItemAbsolute(3).Property(silo.with)': 'Ann Lee'}[name]

    def builtin(what):
        done.append(what)
        now['asked'] = now['asked'] or 1
    monkeypatch.setattr(infotrail, 'showing', lambda token: True)
    monkeypatch.setattr(infotrail, 'ROW_WAIT', .2)
    monkeypatch.setattr(infotrail, 'settled_focus', lambda monitor: '308')
    monkeypatch.setattr(infotrail.xbmc, 'getInfoLabel', label, raising=False)
    monkeypatch.setattr(infotrail.xbmc, 'executebuiltin', builtin, raising=False)
    monitor = type('Monitor', (), {'abortRequested': lambda self: False, 'waitForAbort': lambda self, seconds: time.sleep(.005)})()
    infotrail.restore('tok', {'control': '73', 'item': 3, 'cast': 1}, monitor)
    assert done == ['SetFocus(70,1,absolute)'] + ([] if leaves else ['SetFocus(73,3,absolute)'])
