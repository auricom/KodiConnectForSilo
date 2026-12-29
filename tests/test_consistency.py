# -*- coding: utf-8 -*-
"""The same everywhere: a menu on every kind of card, a box set as one card in
every list of films, collections and genres in one order, and a short notice
for what a card's menu did."""
import json
from urllib.parse import parse_qs, urlsplit

import pytest
import xbmc

from resources.lib.silokodi import commands, context, kodi, kodidb, options, plugin, service as service_module, tvrows
from resources.lib.silokodi.sync import Syncer
from resources.lib.silokodi.syncdb import SyncDB
from silo_fakes import FakeSilo, movie
from tests.test_sync import PORT

COLLECTION = 'plugin://plugin.video.kodiconnectforsilo/?mode=widget&section=collection&library=3&collection=9&title=Noir'


@pytest.fixture
def card(monkeypatch):
    """A focused card (labels, by their name after ListItem.) on a page (seen: the
    conditions that hold), and what its menu shows and runs."""
    state = {'labels': {}, 'seen': [], 'focused': '56', 'props': {}, 'ran': [], 'noted': []}

    def label(name):
        if name == 'System.CurrentControlId':
            return state['focused']
        return state['labels'].get(name.split('ListItem.', 1)[-1], '')
    monkeypatch.setattr(xbmc, 'getInfoLabel', label)
    monkeypatch.setattr(xbmc, 'getCondVisibility', lambda condition: condition.endswith('.NumItems,0)') or any(
        part in condition for part in state['seen']))
    monkeypatch.setattr(xbmc, 'executebuiltin', state['ran'].append)
    monkeypatch.setattr(xbmc, 'sleep', lambda ms: None, raising=False)
    monkeypatch.setattr(kodi, 'set_property', state['props'].__setitem__)
    monkeypatch.setattr(kodi, 'get_property', lambda key: state['props'].get(key, ''))
    monkeypatch.setattr(kodi, 'string', lambda number: 'string %d%s' % (number, ' %s' if number in (30278, 30367) else ''))
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, **params: {})
    monkeypatch.setattr(kodi, 'notify', lambda message, heading='', time=0: state['noted'].append((message, heading)))
    monkeypatch.setattr(options, 'home_tint', lambda: '')
    return state


def keys(card):
    return [card['props'].get('opt.%d.key' % n) for n in range(1, options.SLOTS + 1) if card['props'].get('opt.%d.key' % n)]


def choose(card, key):
    del card['ran'][:]
    options.run(str(keys(card).index(key) + 1))
    return [action for action in card['ran'] if action != 'Dialog.Close(%d)' % options.WINDOW]


# ----- a menu on every card -----

def test_a_collections_menu_opens_it_or_shuffles_it(card):
    card['labels'].update({'Label': 'Noir', 'FolderPath': COLLECTION, 'Plot': '12 titles', 'Art(fanart)': 'http://pic'})
    for menu in (context.home_menu, context.list_menu):  # its row on a page, and its own page
        card['props'].clear()
        menu()
        assert keys(card) == ['open', 'shuffle', 'more']
        assert (card['props']['opt.title'], card['props']['opt.times']) == ('Noir', '12 titles')
        assert card['props']['opt.picture'] == 'http://pic'
    assert choose(card, 'open') == ['Action(Select)']  # as OK on it
    assert choose(card, 'more') == ['Action(ContextMenu)']
    (ran,) = choose(card, 'shuffle')
    asked = parse_qs(urlsplit(ran[len('RunPlugin('):-1]).query)
    assert (asked['mode'], asked['scope'], asked['id']) == (['shuffle'], ['collection'], ['3:9'])


def test_an_also_in_cards_menu_is_the_collections_not_the_pages_titles(card):
    card['labels'].update({'Label': 'Noir', 'Property(silo.open)': COLLECTION, 'Property(home.type)': 'collection',
                           'Property(home.card.sub)': '12 titles', 'DBType': '', 'DBID': ''})
    context.info_menu()
    assert keys(card) == ['open', 'shuffle'] and card['props']['opt.times'] == '12 titles'


def test_see_all_and_a_library_genre_open(card):
    card['labels'].update({'Label': 'See all', 'Property(silo.see_all)': 'true', 'FolderPath': 'plugin://x'})
    context.home_menu()
    assert keys(card) == ['open']
    card['labels'] = {'Label': 'Drama', 'DBType': 'genre', 'FolderPath': 'videodb://movies/genres/3/'}
    context.list_menu()
    assert keys(card) == ['open', 'more'] and card['props']['opt.title'] == 'Drama'


def test_a_studios_and_a_genres_card_on_requests(card):
    card['labels'].update({'Property(home.request.more)': 'browse:studio:9', 'Property(home.card.title)': 'A Studio',
                           'Property(home.type)': 'brand', 'Property(home.request.logo)': 'http://logo'})
    context.home_menu()
    assert keys(card) == ['open'] and card['props']['opt.logo'] == 'http://logo'
    card['labels'].update({'Property(home.request.more)': 'browse:genre:18', 'Property(home.card.title)': 'Drama'})
    context.home_menu()
    assert keys(card) == ['browse_movies', 'browse_shows']
    assert choose(card, 'browse_movies') == ['Action(Select)']
    assert choose(card, 'browse_shows') == ['SetProperty(silo.rbrowse.media,series,home)', 'Action(Select)']


SET_ART = {'Art(set.silocount)': '8 movies', 'Art(set.siloyears)': '2001 – 2011', 'Art(set.silooverview)': 'A boy wizard.'}
FOLDED = 'String.StartsWith(Window(Home).Property(silo.browse.path)'


def test_a_folded_box_sets_menu_is_the_sets(card):
    card.update(focused='50', seen=[FOLDED])
    card['labels'].update(dict(SET_ART, Label='The First', DBType='movie', DBID='7', SetId='4', Set='The Set'))
    context.list_menu()
    # Kodi's own menu would be for the film that stands for it.
    assert keys(card) == ['open', 'shuffle']
    assert [card['props'][key] for key in ('opt.title', 'opt.times', 'opt.plot')] == [
        'The Set', '8 movies · 2001 – 2011', 'A boy wizard.']
    assert json.loads(card['props']['opt.target'])['shuffle'] == ['set', '4']
    assert context.focused_title() == ('info', 'set', '4')  # and Info opens what OK does


def test_a_film_of_a_set_keeps_its_own_menu_where_films_are_listed(card, monkeypatch):
    asked = []
    monkeypatch.setattr(options, 'open_silo', lambda *title, **more: asked.append(title[:2]) or True)
    card.update(focused='50')  # a genre's page, or Recently Added
    card['labels'].update({'Label': 'The First', 'DBType': 'movie', 'DBID': '7', 'SetId': '4'})
    context.list_menu()
    assert asked == [('movie', '7')]
    card.update(focused='204')  # Search's Box Sets row
    context.list_menu()
    assert asked == [('movie', '7')] and keys(card) == ['open', 'shuffle']


def test_a_box_set_of_kodis_own_list(card):
    card['labels'].update({'Label': 'The Set', 'DBType': 'set', 'DBID': '4', 'Art(silocount)': '8 movies'})
    context.list_menu()
    assert keys(card) == ['open', 'shuffle', 'more'] and card['props']['opt.times'] == '8 movies'


CATCHUP = 'plugin://plugin.video.kodiconnectforsilo/?mode=play_catchup&channel=12&start=1700000000'


def test_a_catch_up_cards_menu_is_the_programmes(card, monkeypatch):
    opened = []
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, **params: {'channeldetails': {'label': 'Channel One'}})
    monkeypatch.setattr(options, 'open_for', lambda name, **asked: opened.append((name, asked)) or True)
    card['labels'].update({'Property(home.type)': 'tv', 'Property(home.tv.play)': CATCHUP})
    context.home_menu()
    assert opened == [('Channel One', {'start': 1700000000, 'quiet': True})] and card['ran'] == []


def test_a_catch_up_card_the_guide_no_longer_has_still_plays(card, monkeypatch):
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, **params: {'channeldetails': {'label': 'Channel One'}})
    monkeypatch.setattr(options, 'open_for', lambda name, **asked: False)
    card['labels'].update({'Property(home.type)': 'tv', 'Property(home.tv.play)': CATCHUP,
                           'Property(home.card.title)': 'A Match', 'Property(home.card.sub)': 'Channel One · Today'})
    context.home_menu()
    assert keys(card) == ['catchup'] and card['props']['opt.title'] == 'A Match'
    assert choose(card, 'catchup') == ['Action(Select)']


def test_kept_highlights_and_a_fixtures_reminder(card, monkeypatch):
    card['labels'].update({'Property(home.tv.play)': 'plugin://plugin.video.kodiconnectforsilo/?mode=highlights&id=5'})
    context.home_menu()
    assert keys(card) == ['play']
    card['labels']['Property(home.left)'] = 'Catch up'  # a whole match from the playlist's server
    context.home_menu()
    assert keys(card) == ['catchup']
    card['labels'].update({'Property(home.tv.play)': 'plugin://plugin.video.kodiconnectforsilo/?mode=tv_remind'
                                                     '&start=1700000000&ids=&title=Reds%20v%20Blues'})
    for reminders, key in (({}, 'remind'), ({'1700000000': {'title': 'Reds v Blues', 'ids': []}}, 'unremind')):
        monkeypatch.setattr(tvrows, 'load_reminders', lambda: reminders)
        context.home_menu()
        assert keys(card) == [key]


# ----- a library title's Details -----

def test_a_library_titles_menu_has_details_but_not_on_its_own_page(card):
    entries = lambda *how: options.silo_entries({}, *how)[0]  # noqa: E731  kind, watched, dismissable, playable, more, resume
    assert entries('movie', False, False, False, False, 0)[-1] == 'details'
    assert entries('tvshow', False, False, False, True, 0)[-2:] == ['details', 'more']
    assert entries('movie', False, True, False, True, 60)[-2:] == ['details', 'more']
    assert len(entries('movie', False, True, False, True, 60)) <= options.SLOTS
    assert 'details' not in entries('movie', False, False, True, True, 0)


def test_details_opens_the_titles_page(card):
    target = {'type': 'movie', 'dbid': '7', 'title': 'Heat', 'content_id': 'movie-1'}
    options.run_silo('details', target)
    assert card['ran'] == ['RunPlugin(plugin://plugin.video.kodiconnectforsilo/?mode=info&type=movie&dbid=7)']
    del card['ran'][:]
    card['seen'] = ['movieinformation']  # a person's page over an info page: Kodi can't open a second
    options.run_silo('details', target)
    assert card['ran'] == ['Action(Select)']


# ----- a notice for what was done -----

def test_a_cards_menu_says_what_it_did(card, monkeypatch):
    from resources.lib.silokodi import serviceclient
    answers = {}
    monkeypatch.setattr(serviceclient, 'ask_service', lambda path, **query: answers.get(path, {}))
    monkeypatch.setattr(context, 'ask_service', lambda path, **query: answers.get(path, {}))
    target = {'type': 'movie', 'dbid': '7', 'title': 'Heat & Dust', 'content_id': 'movie-1'}
    for key, string in (('watchlist_add', 30361), ('watchlist_remove', 30362), ('dismiss', 30360)):
        options.run_silo(key, target)
        assert card['noted'].pop() == ('string %d' % string, 'Heat & Dust')
    answers['command/watchlist'] = {'error': 'Silo is slow'}
    options.run_silo('watchlist_add', target)
    assert card['noted'].pop()[0] == 'Silo is slow' and not card['noted']
    # Marking and rating run apart, and say so once done: the title goes with them.
    for key in ('silo_watched', 'rate'):
        options.run_silo(key, target)
        asked = parse_qs(urlsplit(card['ran'][-1][len('RunPlugin('):-1]).query)
        assert asked['say'] == ['Heat & Dust']


def test_marking_and_rating_say_so_only_from_a_cards_menu(card, monkeypatch):
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **query: {'rating': query.get('rating')})
    monkeypatch.setattr(plugin.xbmcgui.Dialog, 'contextmenu', lambda self, labels: 0, raising=False)
    plugin.mark('movie', '7', 'watched')
    plugin.rate('movie-1', '0')
    assert card['noted'] == []  # the info page's own buttons show their new state
    plugin.mark('movie', '7', 'watched', 'Heat')
    plugin.mark('movie', '7', 'unwatched', 'Heat')
    assert [message for message, _ in card['noted']] == ['string 30363', 'string 30364']


def test_sync_now_says_it_started_or_waits_for_the_film(card, monkeypatch):
    for waiting, string in ((False, 30365), (True, 30366)):
        monkeypatch.setattr(plugin, 'ask_service', lambda path, **query: {'waiting': waiting})
        plugin.command('sync')
        assert card['noted'].pop()[0] == 'string %d' % string


# ----- one order -----

def test_a_pages_collections_row_starts_the_pages_own_list(monkeypatch, card):
    found = [{'title': name, 'count': count, 'library': '3', 'id': name} for name, count in (
        ('Few', 4), ('Most', 90), ('Some', 20), ('As many', 20))]
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **query: {'collections': found})
    monkeypatch.setattr(plugin.xbmcplugin, 'addDirectoryItem', lambda *a, **k: None, raising=False)
    for name in ('setPluginCategory', 'setContent', 'setProperty', 'endOfDirectory'):
        monkeypatch.setattr(plugin.xbmcplugin, name, lambda *a, **k: None, raising=False)
    listed = []
    monkeypatch.setattr(plugin, 'add_collection', lambda base, handle, card: listed.append(card['title']))
    plugin.collections('plugin://x/', 1, '3')
    page = listed[:]
    del listed[:]
    plugin.collections('plugin://x/', 1, '3', top=2)
    assert page == ['Most', 'Some', 'As many', 'Few'] and listed == page[:2]


def test_requests_genres_are_a_to_z_and_studios_as_silo_has_them():
    names = [{'display_name': name, 'slug': name} for name in ('War', 'comedy', 'Drama')]

    class Service(object):
        client = type('Client', (), {'discover_brands': staticmethod(lambda kind: list(names))})()
        brand_pictures_for = staticmethod(lambda kind, items: [None] * len(items))
    titles = lambda row: [c['label'] for c in service_module.Service.page_cards(Service(), 'requests', row, None)]  # noqa: E731
    assert titles('brands:genres') == ['comedy', 'Drama', 'War']
    assert titles('brands:studios') == ['War', 'comedy', 'Drama']


# ----- a box set as one card in every list of films -----

def test_each_list_has_one_film_of_a_set_left():
    films = [(1, 'Alpha', '2026-01-01', 1), (2, 'beta', '2026-03-01', 0), (3, 'Gamma', '2026-02-01', None),
             (4, 'Delta', '2026-04-01', 2)]
    stands = {tag: set(film[0] for film in films) - tagged for tag, tagged in kodidb.set_members(films).items()}
    assert stands[kodidb.BOX_SET_MEMBER] == {1} and stands[kodidb.BOX_SET_ADDED] == {4}
    # Unwatched leaves the watched ones out itself; of 2 and 3, one is tagged.
    assert stands[kodidb.BOX_SET_UNWATCHED] - {1, 4} == {2}
    assert stands[kodidb.BOX_SET_UNWATCHED_ADDED] - {1, 4} == {2}
    assert not any(kodidb.set_members([(1, 'Alone', '', 0)]).values())


@pytest.fixture
def boxed(open_kodi, tmp_path):
    silo = FakeSilo()
    silo.libraries_list[0]['box_sets_enabled'] = True
    for number, title in enumerate(('Alpha', 'Beta', 'Gamma', 'Heat'), 1):
        silo.add_movie(movie('movie-%d' % number, title, imdb_id='tt%07d' % number, tmdb_id=str(number)))
    silo.box_sets['86'] = {'id': '86', 'title': 'Letters', 'overview': '', 'members': ['movie-1', 'movie-2', 'movie-3']}
    syncer = Syncer(silo, SyncDB(str(tmp_path)), open_kodi, PORT)
    syncer.sync()
    return silo, syncer


def shown(query, tag, unwatched=False):
    """The films a list leaving out one tag has, as the skin's filter asks for them."""
    return [name for name, in query(
        "SELECT m.c00 FROM movie m JOIN files f USING (idFile) WHERE m.idMovie NOT IN (SELECT l.media_id FROM tag_link l "
        "JOIN tag t USING (tag_id) WHERE t.name = ? AND l.media_type = 'movie')%s ORDER BY m.c00"
        % (' AND f.playCount IS NULL' if unwatched else ''), (tag,))]


def test_a_set_stays_one_card_among_the_unwatched_as_its_films_are_watched(boxed, query):
    silo, syncer = boxed
    unwatched = lambda: shown(query, kodidb.BOX_SET_UNWATCHED, True)  # noqa: E731
    assert unwatched() == ['Alpha', 'Heat']
    row = syncer.db.get('movie-1')
    # Watched in Silo or another app: a state change with no whole sync.
    syncer.apply_states([(row, {'content_id': 'movie-1', 'user_state': {'played': True}})])
    assert unwatched() == ['Beta', 'Heat']
    # Watched in Kodi itself (its own write, then the service's task).
    with syncer.open_kodi() as video:
        video.set_play_state(syncer.db.get('movie-2')['kodi_file_id'], 1, 0, 0, None)
    syncer.changed = False
    syncer.mark_box_sets([syncer.db.get('movie-2')['kodi_id']])
    assert unwatched() == ['Gamma', 'Heat'] and syncer.changed  # Kodi's lists are loaded again
    syncer.apply_states([(row, {'content_id': 'movie-1', 'user_state': {'played': False}})])
    assert unwatched() == ['Alpha', 'Heat']
    assert shown(query, kodidb.BOX_SET_MEMBER) == ['Alpha', 'Heat']  # the whole list never changed


def test_a_film_in_no_set_changes_no_tag(boxed):
    silo, syncer = boxed
    syncer.changed = False
    syncer.mark_box_sets([syncer.db.get('movie-4')['kodi_id']])
    assert syncer.changed is False


def test_a_rewritten_film_keeps_all_its_set_tags(boxed, query):
    silo, syncer = boxed
    before = {tag: shown(query, tag) for tag in kodidb.SET_TAGS}
    silo.movies['movie-3']['overview'] = 'Another plot.'
    syncer.sync()
    assert {tag: shown(query, tag) for tag in kodidb.SET_TAGS} == before


def test_a_film_watched_in_kodi_has_its_box_set_looked_at():
    queued = []

    class Service(object):
        enqueue = staticmethod(queued.append)
        db = type('DB', (), {'by_kodi': staticmethod(lambda kind, number: {'content_id': 'movie-1', 'state': '1'})})()
        marks = type('Marks', (), {'same': staticmethod(lambda *a: None), 'mark': staticmethod(lambda *a: None)})()
        recently_played = {}
    for kind in ('movie', 'episode'):
        service_module.Service.kodi_updated(Service(), {'item': {'type': kind, 'id': 7}, 'playcount': 1})
    assert queued == [('boxsets', 7)]


def test_the_commands_answer_says_whether_a_sync_waits():
    class Service(object):
        enqueue = staticmethod(lambda task: None)
        playing = staticmethod(lambda: True)
    assert commands.handle(Service(), 'sync', {}) == {'waiting': True}
