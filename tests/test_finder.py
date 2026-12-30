# -*- coding: utf-8 -*-
"""Search (finder.py): titles found as they are typed, mistakes forgiven, and the last searches."""
import os
import sqlite3
import time

import pytest

from resources.lib.silokodi import context, finder, kodi, mapping, options, service

TITLES = [('movie', 1, 'Harbour Lights', '2001'), ('movie', 2, 'Harbour Lights II', '2004'),
          ('movie', 3, 'The Harbour', '1980'), ('movie', 4, 'Night of the Lanterns', '1999'),
          ('movie', 5, 'SAND·Y', '2008'), ('movie', 6, 'Moth-Man: A New Dawn', '2010'),
          ('movie', 7, 'Señor Müller’s Garden', '2015'), ('movie', 8, 'Jonah Wickes', '2014'),
          ('movie', 9, 'Seahorse', '1995'), ('tvshow', 1, 'The Bureau', '2005'), ('tvshow', 2, 'Lanternfish', '2022'),
          ('set', 1, 'Harbour Lights Collection', '2001')]


@pytest.fixture(scope='module')
def titles():
    return finder.Titles(TITLES)


def found(titles, text):
    return [title for _, _, title, _ in titles.search(text)]


@pytest.mark.parametrize('typed, best', [
    ('harbour lights', 'Harbour Lights'),
    ('harb', 'The Harbour'),                   # the title it is all of, before the longer ones
    ('lights harbour', 'Harbour Lights'),      # in any order
    ('harbour lights 2', 'Harbour Lights II'),
    ('senor mullers', 'Señor Müller’s Garden'),  # no accents or apostrophes needed
    ('mothman', 'Moth-Man: A New Dawn'),       # or spaces
    ('moth man', 'Moth-Man: A New Dawn'),
    ('sandy', 'SAND·Y'),
    ('horse', 'Seahorse'),                     # inside a word
    ('harbor ligths', 'Harbour Lights'),       # a letter left out, two swapped
    ('lantrens', 'Night of the Lanterns'),
    ('buraeu', 'The Bureau'),
    ('the buro', 'The Bureau'),                # wrong, and not finished
    ('jon wickes', 'Jonah Wickes'),
    ('zeahorse', 'Seahorse'),                  # even the first letter
    ('garbour lights', 'Harbour Lights'),
])
def test_the_title_meant_comes_first(titles, typed, best):
    assert found(titles, typed)[0] == best


def test_mistakes_are_looked_for_only_when_nothing_has_the_words_as_typed(titles):
    assert found(titles, 'lantern') == ['Lanternfish', 'Night of the Lanterns']
    assert found(titles, 'lanterm')  # one letter wrong: still found
    assert found(titles, 'xqzzv') == [] and found(titles, '') == [] and found(titles, ' - ') == []
    # Every word has to be there; small ones tell nothing apart, unless they are all there is.
    assert found(titles, 'harbour garden') == []
    assert 'The Bureau' in found(titles, 'the') and 'Seahorse' not in found(titles, 'the')
    assert found(titles, 'bureau of the') == ['The Bureau']


def test_a_series_of_films_in_the_order_they_came_out(titles):
    assert found(titles, 'harbour light')[:2] == ['Harbour Lights', 'Harbour Lights Collection']
    more = finder.Titles([('movie', n, 'Harbour Lights and the %s' % name, year) for n, (name, year) in enumerate(
        (('Tide', '2009'), ('Anchor', '2003'), ('Storm of Glass', '2005')))])
    assert found(more, 'harbour lights') == ['Harbour Lights and the Anchor', 'Harbour Lights and the Storm of Glass',
                                             'Harbour Lights and the Tide']


def test_letters_of_other_alphabets_are_letters():
    titles = finder.Titles([('movie', 1, 'Солярис', '1972'), ('movie', 2, 'Straße Øst', '1990')])
    assert found(titles, 'солярис') == ['Солярис'] and found(titles, 'соля') == ['Солярис']
    assert found(titles, 'strasse ost') == ['Straße Øst']


@pytest.mark.parametrize('typed, best, kept', [
    ('harb lig', 'Harbour Lights Collection', 'Harbour Lights'),  # finished as the title has it
    ('harbor ligths', 'Harbour Lights Collection', 'Harbour Lights'),
    ('the bur', 'The Bureau', 'The Bureau'),
    ('sandy', 'SAND·Y', 'SAND·Y'),
    ('mothman', 'Moth-Man: A New Dawn', 'mothman'),
    ('mullers', 'Señor Müller’s Garden', 'Müller’s'),
])
def test_what_is_kept_as_a_recent_search(titles, typed, best, kept):
    matched = {title: words for _, _, title, words in titles.search(typed)}
    assert finder.as_meant(typed, best, matched[best]) == kept


# ----- the library -----


@pytest.fixture
def library(kodi_db_path):
    """Two films of a box set (one watched, one begun), one alone, and a show begun with three episodes left."""
    db = sqlite3.connect(kodi_db_path)
    db.execute("INSERT INTO sets(idSet, strSet) VALUES (5, 'Harbour Lights Collection'), (6, 'Alone Collection')")
    for kodi_id, title, year, set_id, plays in ((10, 'Harbour Lights', '2001', 5, 1), (11, 'Harbour Lights II', '2004', 5, None),
                                                (12, 'Seahorse', '1995', 6, 0)):
        db.execute('INSERT INTO files(idFile, idPath, strFilename, playCount) VALUES (?, 1, ?, ?)', (kodi_id, title, plays))
        db.execute('INSERT INTO movie(idMovie, idFile, c00, premiered, idSet) VALUES (?, ?, ?, ?, ?)',
                   (kodi_id, kodi_id, title, year + '-05-01', set_id))
        for kind in ('poster', 'fanart'):
            db.execute("INSERT INTO art(media_id, media_type, type, url) VALUES (?, 'movie', ?, ?)",
                       (kodi_id, kind, 'http://art/%s/%d' % (kind, kodi_id)))
    db.execute('INSERT INTO bookmark(idFile, timeInSeconds, totalTimeInSeconds, type) VALUES (11, 600, 2400, 1)')
    db.execute("INSERT INTO tvshow(idShow, c00, c05) VALUES (10, 'The Bureau', '2005-01-01'), (11, 'Lanternfish', '2022-01-01')")
    for number, plays in enumerate((1, 2, None, 0, None)):
        db.execute("INSERT INTO files(idFile, idPath, strFilename, playCount) VALUES (?, 1, 'e', ?)", (20 + number, plays))
        db.execute("INSERT INTO episode(idEpisode, idFile, c00, idShow) VALUES (?, ?, 'e', 10)", (30 + number, 20 + number))
    db.execute("INSERT INTO files(idFile, idPath, strFilename) VALUES (40, 1, 'e')")
    db.execute("INSERT INTO episode(idEpisode, idFile, c00, idShow) VALUES (40, 40, 'e', 11)")
    db.commit()
    db.close()
    return kodi_db_path


def test_titles_and_cards_from_kodis_library(library):
    with finder.opened(library) as connection:
        assert finder.library_titles(connection) == [
            ('movie', 10, 'Harbour Lights', '2001'), ('movie', 11, 'Harbour Lights II', '2004'), ('movie', 12, 'Seahorse', '1995'),
            ('tvshow', 10, 'The Bureau', '2005'), ('tvshow', 11, 'Lanternfish', '2022'),
            ('set', 5, 'Harbour Lights Collection', '2001')]  # one film alone is no box set
        second, first = finder.cards(connection, 'movie', [11, 10, 999])
        assert (second['card.title'], second['card.sub'], second['percent'], second['playcount']) == ('Harbour Lights II', '2004', '25', '')
        assert (first['playcount'], first['percent'], first['dbid'], first['type']) == ('1', '', '10', 'movie')
        assert first['art.poster'] == 'http://art/poster/10' and first['art.fanart'] == 'http://art/fanart/10'
        begun, new = finder.cards(connection, 'tvshow', [10, 11])
        assert (begun['episodes_left'], begun['playcount'], new['episodes_left'], new['playcount']) == ('3', '', '', '')
        assert finder.cards(connection, 'set', [5])[0]['card.sub'] == '2 movies'


def test_the_last_searches(tmp_path):
    recent = finder.Recent(str(tmp_path / 'searches.json'))
    assert recent.all() == []
    for text in ('One', 'two', 'Three', 'four', 'five', '  ', 'TWO ', 'six'):
        recent.add(text)
    assert recent.all() == ['six', 'TWO', 'five', 'four', 'Three']  # once each, the newest first
    recent.forget()
    assert recent.all() == []
    (tmp_path / 'searches.json').write_text('{"not": "a list"}')
    assert recent.all() == []


# ----- the page -----


class Page(object):
    """Skyline's search page: what is open, focused and typed."""

    def __init__(self, monkeypatch):
        self.open, self.keys, self.typed, self.kept, self.chosen, self.properties = True, True, '', '', None, {}
        monkeypatch.setattr(finder.xbmc, 'getCondVisibility', self.condition, raising=False)
        monkeypatch.setattr(finder.xbmc, 'getInfoLabel', self.label, raising=False)
        monkeypatch.setattr(finder.kodi, 'set_property', self.properties.__setitem__)
        monkeypatch.setattr(finder.kodi, 'get_property', lambda key: self.properties.get(key, ''))

    def condition(self, condition):
        return {finder.WINDOW: self.open, finder.KEYS: self.keys}.get(condition, bool(self.chosen))

    def label(self, label):
        if label == finder.TYPED:
            return self.typed
        if label == finder.KEPT:
            return self.kept
        return (self.chosen or '') if label.endswith('Label') else '1' if self.chosen == 'Clear' else ''

    def cards(self, row):
        name = self.properties.get('search.' + row)
        if not name:
            return []
        with open(name, encoding='utf-8') as handle:
            return [line.split('=', 1)[1].strip() for line in handle if line.startswith('#KODIPROP:home.card.title=')]


@pytest.fixture
def page(monkeypatch):
    return Page(monkeypatch)


@pytest.fixture
def searching(page, library, monkeypatch, tmp_path):
    monkeypatch.setattr(finder.kodi, 'profile_dir', lambda: str(tmp_path))
    monkeypatch.setattr(finder.kodi, 'database_dir', lambda: os.path.dirname(library))
    monkeypatch.setattr(finder.kodi, 'jsonrpc', lambda method, **params: None)
    monkeypatch.setattr(finder, 'LOOK_EVERY', .005)
    monkeypatch.setattr(finder, 'PAUSE', .05)
    monkeypatch.setattr(finder, 'KEYS_CLOSING', .1)
    monkeypatch.setattr(finder, 'OPENING', .1)
    monkeypatch.setattr(finder, 'TRY_AGAIN', .02)
    it = finder.Finder(lambda words: [{'title': 'Asked ' + words, 'type': 'movie', 'tmdb': 7}])
    yield it
    page.open = False
    until(lambda: not it.following)


def until(condition):
    for _ in range(400):
        if condition():
            return
        time.sleep(.005)
    raise AssertionError('waited for nothing')


def test_the_rows_follow_whats_typed(page, searching):
    assert not searching.handle('other', 'Other.search.open') and not searching.handle('silokodi', 'Other.jump.50.A')
    assert searching.handle('silokodi', 'Other.search.open')
    until(lambda: page.properties.get('search.words') == '')
    page.typed = 'harb'
    until(lambda: page.properties['search.words'] == 'harb')
    assert page.cards('movies') == ['Harbour Lights', 'Harbour Lights II'] and page.cards('shows') == []
    assert page.cards('sets') == ['Harbour Lights Collection']
    until(lambda: page.cards('requests') == ['Asked harb'])  # once typing paused
    page.typed = 'buro'
    until(lambda: page.properties['search.words'] == 'buro')
    assert page.properties['search.movies'] == '' and page.cards('shows') == ['The Bureau']
    page.typed = ''
    until(lambda: page.properties['search.words'] == '')
    assert not any(page.properties['search.' + row] for row in ('movies', 'shows', 'sets', 'requests'))
    page.open = False
    until(lambda: not searching.following)


def test_a_space_after_the_words_changes_nothing_but_them(page, searching, monkeypatch):
    page.typed = 'harb'
    searching.open()
    until(lambda: page.cards('requests') == ['Asked harb'])
    monkeypatch.setattr(searching, 'answer', None)  # not asked again
    page.typed = 'harb '
    until(lambda: page.properties['search.words'] == 'harb ')
    assert page.cards('movies') and page.properties['search.settled'] == '1'


def test_the_rows_stay_as_the_keys_go(page, searching):
    page.typed = 'harb'
    searching.open()
    until(lambda: page.properties.get('search.words') == 'harb')
    page.keys = False  # Kodi hands the words over only once its keyboard has gone
    time.sleep(.03)
    assert page.properties['search.words'] == 'harb'
    page.kept = 'harb'
    time.sleep(.15)
    assert page.properties['search.words'] == 'harb' and page.cards('movies')
    page.kept = ''  # none after all
    until(lambda: page.properties['search.words'] == '')


def test_a_changed_library_is_read_again(page, searching, library):
    page.typed = 'seah'
    searching.open()
    until(lambda: page.cards('movies') == ['Seahorse'])
    db = sqlite3.connect(library)
    db.execute("INSERT INTO movie(idMovie, c00, premiered) VALUES (50, 'Seaholm', '2020')")
    db.commit()
    db.close()
    page.properties['library_updated'] = '1'
    until(lambda: page.cards('movies') == ['Seahorse', 'Seaholm'])


def test_recent_searches_show_their_rows_and_keep_what_was_meant(page, searching):
    page.typed = 'harb lig'
    searching.open()
    until(lambda: page.properties.get('search.words') == 'harb lig')
    assert page.properties['search.recent'] == ''
    searching.handle('silokodi', 'Other.search.picked.set.5')
    searching.handle('silokodi', 'Other.search.picked.movie.999')  # not one of the rows'
    assert searching.recent.all() == ['Harbour Lights']
    with open(page.properties['search.recent'], encoding='utf-8') as handle:
        text = handle.read()
    assert '#EXTINF:-1,Harbour Lights\n' in text and '#KODIPROP:silo.forget=1' in text
    page.chosen = 'The Bureau'  # highlighted: its rows show
    until(lambda: page.cards('shows') == ['The Bureau'])
    page.chosen = 'Clear'  # the line that forgets them isn't a search
    until(lambda: page.properties['search.words'] == 'harb lig')
    searching.handle('silokodi', 'Other.search.forget')
    assert searching.recent.all() == [] and page.properties['search.recent'] == ''


def test_a_title_to_request_keeps_the_words(page, searching):
    page.typed = 'seahorse returns'
    searching.open()
    until(lambda: page.properties.get('search.settled') == '1')
    assert page.cards('requests') and not page.cards('movies')
    searching.handle('silokodi', 'Other.search.picked.request.')
    assert searching.recent.all() == ['seahorse returns']


def test_a_way_to_another_layout_only_with_more_than_one(page, searching, monkeypatch):
    answer = {'value': ['English QWERTY']}
    monkeypatch.setattr(finder.kodi, 'jsonrpc', lambda method, **params: answer if params == {'setting': 'locale.keyboardlayouts'} else None)
    searching.publish_layouts()
    assert page.properties['search.layouts'] == ''
    answer['value'].append('German QWERTZ')
    searching.publish_layouts()
    assert page.properties['search.layouts'] == '1'


def test_opened_again_as_it_stops(page, searching):
    page.open = False
    searching.open()
    searching.open()  # the page opened before the last look saw it had closed
    page.open, page.typed = True, 'seah'
    until(lambda: page.cards('movies') == ['Seahorse'])


def test_without_silo_the_librarys_rows_stand(page, searching, monkeypatch):
    def away(words):
        raise OSError('no answer')
    searching.requests = away
    page.typed = 'harb'
    searching.open()
    until(lambda: searching.asked == 'harb')
    time.sleep(.03)
    assert page.cards('movies') and not page.properties['search.requests']


def test_a_library_that_cant_be_read_is_tried_again(page, searching, monkeypatch):
    there, tried = finder.kodidb.find_video_db, []
    monkeypatch.setattr(finder.kodidb, 'find_video_db', lambda folder: tried.append(1) or (None, None))
    page.typed = 'harb'
    searching.open()
    until(lambda: len(tried) > 2)
    monkeypatch.setattr(finder.kodidb, 'find_video_db', there)
    until(lambda: page.cards('movies'))


def test_no_library_at_all_stops_with_the_page(page, searching, monkeypatch):
    monkeypatch.setattr(finder.kodidb, 'find_video_db', lambda folder: (None, None))
    searching.open()
    page.open = False
    until(lambda: not searching.following)


def test_the_service_hears_the_page(monkeypatch):
    heard = []

    class Service(object):
        finder = type('Finder', (), {'handle': staticmethod(lambda sender, method: heard.append(method) or True)})
    monitor = service.Monitor.__new__(service.Monitor)
    monitor.service = Service()
    monitor.onNotification('silokodi', 'Other.search.open', '{}')
    assert heard == ['Other.search.open']


# ----- a card's menu -----


def card_labels(monkeypatch, labels, menu):
    monkeypatch.setattr(context.xbmc, 'getInfoLabel', lambda label: labels.get(label.replace('Container(201).', ''), ''), raising=False)
    monkeypatch.setattr(context.xbmc, 'getCondVisibility', lambda condition: condition == 'Integer.IsGreater(Container(201).NumItems,0)',
                        raising=False)
    labels['System.CurrentControlId'] = '201'
    monkeypatch.setattr(options, 'open_silo', lambda *args, **more: menu.append((args, more)) or True)
    monkeypatch.setattr(options, 'open_place', lambda card, found: menu.append((card, found)) or True)
    context.list_menu()


def test_a_found_titles_menu(monkeypatch):
    menu = []
    card_labels(monkeypatch, {'ListItem.Property(home.type)': 'movie', 'ListItem.Property(home.dbid)': '10',
                              'ListItem.Property(home.playcount)': '1'}, menu)
    assert menu == [(('movie', '10', True, False), {'more': False})]  # Kodi's own menu has nothing for it


def test_a_found_box_sets_menu(monkeypatch):
    menu = []
    card_labels(monkeypatch, {'ListItem.Property(home.type)': 'set', 'ListItem.Property(home.dbid)': '5',
                              'ListItem.Property(home.card.title)': 'Harbour Lights Collection',
                              'ListItem.Property(home.card.sub)': '2 movies',
                              'ListItem.Property(home.art.fanart)': 'http://art/5'}, menu)
    assert menu == [({'title': 'Harbour Lights Collection', 'sub': '2 movies', 'picture': 'http://art/5',
                      'shuffle': ('set', '5')}, ['open', 'shuffle'])]


def test_a_title_to_request_is_a_card_of_its_own():
    props = finder.rows.request_card({'title': 'New One', 'type': 'movie', 'tmdb': 7, 'year': 2026})
    assert props['type'] == 'request' and 'home.request.tmdb=7' in finder.rows.row_file_text([props])
    assert mapping.count_of(2, 'movie') == '2 movies' and kodi  # used above
