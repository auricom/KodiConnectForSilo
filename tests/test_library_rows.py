# -*- coding: utf-8 -*-
"""Movies' and Shows' own rows: Silo's "Because you enjoy ..." ones (its For You page, a row
per taste), no second Continue Watching, and landscape cards in the first."""
import threading
import types

import pytest
import requests

from resources.lib.silokodi import commands, kodi
from resources.lib.silokodi import service as service_module
from resources.lib.silokodi import sync
from resources.lib.silokodi.api import ApiError, SignedOut, SiloClient
from test_fix_service import bare_service, cards_service

MOVIES = {'id': 1, 'name': 'Movies', 'type': 'movies'}
SHOWS = {'id': 2, 'name': 'Shows', 'type': 'series'}


class Db(object):
    """The add-on's records: every film-N and show-N is in Kodi, missing-N isn't."""

    def __init__(self):
        self.saved = {}

    def get(self, content_id):
        kind, _, number = (content_id or '').partition('-')
        if kind not in ('film', 'show'):
            return None
        return {'kind': 'movie' if kind == 'film' else 'tvshow', 'kodi_id': int(number), 'content_id': content_id}

    def set_meta(self, key, value):
        self.saved[key] = value


def cards(films=0, shows=0, missing=0):
    return [{'content_id': '%s-%d' % (kind, number), 'type': 'movie' if kind == 'film' else 'series'}
            for kind, count in (('show', shows), ('film', films), ('missing', missing)) for number in range(1, count + 1)]


def taste(key, title, films=0, shows=0, missing=0):
    return {'type': 'cluster', 'kind': 'cluster', 'key': str(key), 'title': 'Because you enjoy ' + title,
            'items': cards(films, shows, missing)}


def section(row_id, kind):
    return {'id': row_id, 'title': row_id, 'section_type': kind}


TASTES = [taste(0, 'Drama', films=6, shows=21), taste(1, 'Comedy', films=17, shows=6),
          taste(2, 'Fantasy', films=23), taste(3, 'Crime', shows=30)]
SECTIONS = {'1': [section('new', 'recently_added'), section('you', 'recommended_for_you'), section('any', 'random')],
            '2': [section('next', 'continue_watching'), section('you', 'recommended_for_you'), section('any', 'random')]}


def page(name, sections=SECTIONS, tastes=TASTES, libraries=(MOVIES, SHOWS)):
    counted = sync.taste_counts(tastes, Db())
    return [row['id'] for row, _ in sync.page_sections(name, libraries, sections, counted)]


# ----- which rows a page gets -----

def test_each_page_has_its_own_titles_tastes_after_recommended_for_you():
    # Drama's 6 films and Comedy's 6 shows are too few for a row.
    assert page('movies') == ['new', 'you', 'taste:2:movie', 'taste:1:movie', 'any']
    assert page('series') == ['next', 'you', 'taste:3:tvshow', 'taste:0:tvshow', 'any']


def test_a_page_without_recommended_for_you_has_them_last():
    assert page('movies', {'1': [section('new', 'recently_added'), section('any', 'random')]}) \
        == ['new', 'any', 'taste:2:movie', 'taste:1:movie']


def test_a_page_has_two_at_most_those_with_the_most_titles():
    # Silo lists the tastes in no order of strength, but makes a stronger one's row longer.
    many = [taste(key, 'Taste %d' % key, films=films) for key, films in enumerate((12, 20, 15, 30, 20))]
    assert page('movies', tastes=many) == ['new', 'you', 'taste:3:movie', 'taste:1:movie', 'any']


@pytest.mark.parametrize('own, added', [(5, 2), (6, 2), (7, 1), (8, 0), (11, 0)])
def test_none_of_silos_own_rows_goes_for_one(own, added):
    sections = {'1': [section('row%d' % n, 'collection') for n in range(own)]}
    rows = page('movies', sections)
    assert len(rows) == own + added
    assert [row for row in rows if not row.startswith('taste:')] == ['row%d' % n for n in range(own)]


def test_titles_kodi_does_not_have_do_not_count():
    assert page('movies', tastes=[taste(0, 'Drama', films=9, missing=20)]) == ['new', 'you', 'any']
    assert page('movies', tastes=[taste(0, 'Drama', films=10)]) == ['new', 'you', 'taste:0:movie', 'any']


def test_a_page_silo_has_no_rows_for_stays_away():
    assert page('movies', {'2': SECTIONS['2']}) == []
    assert 'movies' not in sync.skin_layout([], [MOVIES], {}, tastes=sync.taste_counts(TASTES, Db()))['silo.pages']


def test_a_library_of_both_keeps_films_and_shows_apart():
    both = {'id': 3, 'name': 'Everything', 'type': 'mixed'}
    sections = {'3': [section('you', 'recommended_for_you')]}
    assert page('movies', sections, libraries=[both]) == ['you', 'taste:2:movie', 'taste:1:movie']
    assert page('series', sections, libraries=[both]) == ['you', 'taste:3:tvshow', 'taste:0:tvshow']


def test_several_libraries_share_the_pages_room():
    second = {'id': 4, 'name': 'More Movies', 'type': 'movies'}
    sections = dict(SECTIONS, **{'4': [section('more%d' % n, 'collection') for n in range(4)]})
    rows = page('movies', sections, libraries=[MOVIES, SHOWS, second])
    assert rows == ['new', 'you', 'taste:2:movie', 'any', 'more0', 'more1', 'more2', 'more3']


def test_the_layout_names_the_row_and_gives_it_a_path():
    layout = sync.skin_layout([], [MOVIES, SHOWS], SECTIONS, tastes=sync.taste_counts(TASTES, Db()))
    assert layout['silo.movies.count'] == '5' and layout['silo.series.count'] == '5'
    assert layout['silo.movies.3.title'] == 'Because you enjoy Fantasy'
    assert layout['silo.movies.3.style'] == 'poster' and layout['silo.movies.3.type'] == 'because_you_enjoy'
    assert layout['silo.movies.3.path'] == sync.PLUGIN + '?library=1&mode=widget&section=taste%3A2%3Amovie'
    assert layout['silo.movies.5.title'] == 'any'


# ----- the service -----

class Silo(object):
    """Silo's answers for a home with two libraries."""

    def __init__(self, tastes=TASTES, problem=None, home=()):
        self.rows, self.problem, self.home, self.asked = tastes, problem, list(home), []

    def get(self, path, **params):
        self.asked.append(path)
        for library in ('1', '2'):
            if path == '/library/%s/sections' % library:
                return {'sections': SECTIONS[library]}
        return {'sections': self.home}

    def tastes(self):
        if self.problem:
            raise self.problem
        return self.rows

    def taste(self, key):
        return next((row for row in self.rows if row['key'] == key), {'title': '', 'items': []})


@pytest.fixture
def on(monkeypatch):
    """The setting, on; settings['taste_rows'] switches it."""
    settings = {'taste_rows': True}
    monkeypatch.setattr(kodi, 'setting', lambda key: '')
    monkeypatch.setattr(kodi, 'setting_bool', lambda key: settings[key])
    monkeypatch.setattr(kodi, 'log_warning', lambda message: None)
    return settings


def layout_of(silo, **attrs):
    service = bare_service(
        client=silo, db=Db(), tastes=[], taste_rows_on=None, row_titles={}, home_rows=[], row_timing=threading.local(),
        store=type('Store', (), {'signed_in': True})(),
        syncer=type('Syncer', (), {'libraries': lambda self, excluded, primary=True: [MOVIES, SHOWS]})())
    service.excluded = lambda: []
    service.request_rows = lambda: None
    service.apply_layout = lambda page=None: None
    service.__dict__.update(attrs)
    return service


def test_the_pages_cards_come_from_the_same_rows_as_their_titles(on):
    service = layout_of(Silo())
    service.publish_layout()
    for name in ('movies', 'series'):
        assert len(service.page_sources[name]) == int(service.layout['silo.%s.count' % name]) == 5
    assert service.page_sources['movies'][2] == ('taste:2:movie', '1')
    assert service.page_sources['series'][3] == ('taste:0:tvshow', '2')


def test_switched_off_there_are_none_and_silo_is_not_asked(on):
    on['taste_rows'] = False
    service = layout_of(Silo(problem=AssertionError('asked')))
    service.publish_layout()
    assert [row for row, _ in service.page_sources['movies']] == ['new', 'you', 'any']


@pytest.mark.parametrize('problem', [ApiError(500, 'internal', 'Broken'), requests.ConnectionError('gone')])
def test_one_failed_answer_keeps_the_rows(on, problem):
    silo = Silo()
    service = layout_of(silo)
    service.publish_layout()
    silo.problem = problem
    service.publish_layout()
    assert ('taste:1:movie', '1') in service.page_sources['movies']
    service.discover_rows, service.kept_rows = {}, {}
    service.forget_rows()  # another profile: not this one's tastes
    service.publish_layout()
    assert [row for row, _ in service.page_sources['movies']] == ['new', 'you', 'any']


def test_a_refused_sign_in_reaches_the_worker(on):
    with pytest.raises(SignedOut):
        layout_of(Silo(problem=SignedOut(401, '', 'Signed out'))).publish_layout()


def test_a_row_lists_its_pages_kind_in_silos_order(on):
    service = layout_of(Silo())
    films = service.widget_items('taste:1:movie', '1')
    assert [(item['type'], item['kodi_id']) for item in films] == [('movie', number) for number in range(1, 18)]
    assert {item['type'] for item in service.widget_items('taste:1:tvshow', '2')} == {'tvshow'}


def test_a_taste_that_changed_renames_its_row_and_one_that_went_empties_it(monkeypatch, tmp_path, on):
    silo = Silo()
    service = layout_of(silo)
    assert service.widget_items('taste:2:movie', '1')
    assert service.row_titles == {('1', 'taste:2:movie'): 'Because you enjoy Fantasy'}
    silo.rows = [taste(2, 'Thriller', films=12)]
    assert len(service.widget_items('taste:2:movie', '1')) == 12
    assert service.row_titles == {('1', 'taste:2:movie'): 'Because you enjoy Thriller'}
    # The publish gives the skin the new name.
    shown, _ = cards_service(monkeypatch, tmp_path)
    shown.layout = {'silo.movies.1.title': 'Because you enjoy Fantasy'}
    shown.page_sources = {'home': [], 'requests': [], 'series': [], 'movies': [('taste:2:movie', '1')]}
    shown.layout_shown, shown.layout_lock, shown.row_titles = {}, threading.Lock(), service.row_titles
    shown.publish_home_cards()
    assert shown.layout['silo.movies.1.title'] == 'Because you enjoy Thriller'
    silo.rows = []
    assert service.widget_items('taste:2:movie', '1') == []


def test_the_row_opens_as_a_folder_too(on):
    service = layout_of(Silo(), ranked=set())
    service.with_details = lambda items: items
    answer = commands.section_row(service, {'section': 'taste:3:tvshow', 'library': '2'})
    assert len(answer['items']) == 30 and answer['title'] == 'Because you enjoy Crime'


def test_the_setting_counts_at_once(on):
    service = layout_of(Silo())
    queued = []
    service.enqueue = queued.append
    service.note_taste_setting()
    assert queued == []  # no layout yet: the first one reads the setting
    service.publish_layout()
    service.note_taste_setting()
    assert queued == []  # another setting changed
    on['taste_rows'] = False
    service.note_taste_setting()
    assert queued == ['layout']
    service.publish_layout()
    assert service.tastes == []


# ----- the first row -----

def test_continue_watching_is_homes_alone(on):
    on['taste_rows'] = False
    service = layout_of(Silo(home=[section('cw', 'continue_watching')]))
    service.publish_layout()
    assert [row for row, _ in service.page_sources['series']] == ['you', 'any']
    assert service.layout['silo.series.1.title'] == 'you' and service.layout['silo.series.count'] == '2'
    assert service.layout['silo.home.1.title'] == 'cw'


def test_a_library_keeps_it_when_home_has_none(on):
    service = layout_of(Silo(home=[section('list', 'collection')]))
    service.publish_layout()
    assert service.page_sources['series'][0] == ('next', '2')


def test_the_room_it_leaves_is_a_tastes(on):
    full = [section('next', 'continue_watching')] + [section('row%d' % n, 'collection') for n in range(6)]
    for home, added in (([], 1), ([section('cw', 'continue_watching')], 2)):
        rows = page('series', {'2': sync.without_continue_watching(full, home)})
        assert len([row for row in rows if row.startswith('taste:')]) == added


def test_a_library_pages_first_row_is_landscape_and_only_that_one():
    layout = sync.skin_layout([section('list', 'collection')], [MOVIES, SHOWS], SECTIONS)
    for name in ('movies', 'series'):
        styles = [layout['silo.%s.%d.style' % (name, row)] for row in (1, 2, 3)]
        assert styles == ['landscape', 'poster', 'poster']
        # The path is under its style, the one a skin loads from.
        assert layout['silo.%s.1.landscape' % name] and not layout['silo.%s.1.poster' % name]
    assert layout['silo.home.1.style'] == 'poster'  # Home's are by their type, as before


def test_an_episode_on_a_library_page_has_its_shows_wide_art():
    details = {
        ('episode', 7): {'details': {'episodeid': 7, 'title': 'One', 'showtitle': 'Show', 'season': 1, 'episode': 1, 'art': {
            'thumb': 'image://still/', 'tvshow.fanart': 'image://show/'}}},
        ('tvshow', 8): {'details': {'tvshowid': 8, 'title': 'Other', 'art': {'fanart': 'image://other/'}}}}
    items = [{'type': 'episode', 'kodi_id': 7, 'tint': ''}, {'type': 'tvshow', 'kodi_id': 8, 'tint': ''}]
    host = types.SimpleNamespace(
        silo_row=lambda *_: items, details=types.SimpleNamespace(get=lambda *key: details[key]),
        series_art=lambda source: source.get('own', ''), ranked=(), row_titles={})
    def wide(page):
        return [card['art.landscape'] for card in service_module.Service.page_cards(host, page, 'new', '2')]
    assert wide('series') == ['image://show/', 'image://other/']
    assert wide('home') == ['image://still/', 'image://other/']  # Home's rows as before
    items[0]['own'] = 'season'
    assert wide('series')[0] == 'season'
    assert service_module.Service.page_cards(host, 'series', 'new', '2')[0]['art.still'] == 'image://still/'  # for a skin that offers it


# ----- Silo's answers -----

def client(answer):
    asked = []

    class Client(SiloClient):
        def __init__(self):
            pass

        def get(self, path, **params):
            asked.append((path, params))
            if isinstance(answer, Exception):
                raise answer
            return answer
    return Client(), asked


def test_only_the_tastes_are_taken_from_for_you():
    # Its Popular on This Server and Recently Added aren't the profile's.
    silo, asked = client({'items': TASTES[:1] + [{'type': 'popular', 'kind': 'popular', 'title': 'Popular on This Server',
                                                  'items': []},
                                                 {'type': 'recently_added', 'kind': 'recently-added',
                                                  'title': 'Recently Added', 'items': cards(films=20)}]})
    assert silo.tastes() == TASTES[:1]
    assert asked == [('/recommendations/for-you/rows', {'limit': 50})]


@pytest.mark.parametrize('status', [403, 404])
def test_a_server_without_recommendations_has_no_tastes(status):
    assert client(ApiError(status, '', 'No'))[0].tastes() == []


def test_another_problem_is_the_services_to_log():
    with pytest.raises(ApiError):
        client(ApiError(503, '', 'Later'))[0].tastes()


def test_the_setting_is_on_until_switched_off():
    import xml.etree.ElementTree as ET
    settings = {node.get('id'): node for node in ET.parse('resources/settings.xml').iter('setting')}
    assert settings[service_module.TASTE_SETTING].findtext('default') == 'true'
