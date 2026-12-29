# -*- coding: utf-8 -*-
"""A library title's info page as the plugin opens it (plugin.info)."""
from resources.lib.silokodi import infotrail, plugin

FILM = {'movieid': 3, 'title': '1917', 'director': ['Sam Mendes'], 'studio': ['DreamWorks Pictures'],
        'premiered': '2019-12-25', 'setid': 7, 'set': 'Mendes', 'cast': [], 'file': 'plugin://x/?content_id=movie-1'}


class Item(object):
    def __init__(self):
        self.props = {}

    def setProperty(self, key, value):
        self.props[key] = value

    def setProperties(self, values):
        self.props.update(values)

    def getProperty(self, key):
        return self.props.get(key, '')

    def setPath(self, path):
        pass


class Window(object):
    def __init__(self, *args):
        pass

    def clearProperty(self, key):
        pass


def test_the_page_carries_its_details_box_set_and_trail(monkeypatch):
    shown, trail, tokens = [], [], []
    item = Item()
    # The Details section's writers and countries come in the same call (extra).
    monkeypatch.setattr(plugin, 'details_of', lambda kind, dbid, extra=(): (
        dict(FILM, writer=['Krysty Wilson-Cairns'], country=['GB']) if set(extra) == {'writer', 'country'} else dict(FILM),
        None))
    monkeypatch.setattr(plugin, 'library_item', lambda kind, dbid, cached=None: ('plugin://x/?content_id=movie-1', item, False))
    monkeypatch.setattr(plugin.mapping, 'content_id_from_path', lambda path: 'movie-1')
    # The stored track choices come back for both kinds: the loop over them
    # once took the page's own kind's name, so the page thought it showed 'subtitles'.
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **query: tokens.append(query['page']) or {
        'tint': 'FF443534', 'tracks': {'audio': '', 'subtitles': 'Off'},
        'page_colours': {'silo.tint.base': '6B443534', 'silo.tint.accent': '4D4B3428', 'silo.tint.shadow': '8C161111'}})
    monkeypatch.setattr(plugin, 'info_lists', lambda *args: None)
    monkeypatch.setattr(plugin.xbmcgui, 'Window', Window)
    monkeypatch.setattr(infotrail, 'shown', lambda listitem, params, how, restore, token: trail.append(params) or tokens.append(token))
    monkeypatch.setattr(plugin.xbmcgui, 'Dialog', lambda: type('D', (), {'info': lambda self, li: shown.append(li)})())
    plugin.info('movie', '3')
    assert shown == [item]
    assert item.props['silo.fact.1.label'] == 'DIRECTOR' and item.props['silo.fact.2.value'] == 'Krysty Wilson-Cairns'
    assert item.props['silo.fact.4.value'] == 'United Kingdom' and item.props['silo.fact.5.value'] == '25 December 2019'
    assert item.props['silo.set_id'] == '7'  # its box set's row
    assert item.props['silo.subtitles.choice'] == 'Off' and item.props['silo.tint.base'] == '6B443534'
    assert trail == [{'mode': 'info', 'type': 'movie', 'dbid': '3'}]
    assert tokens[0] and tokens[0] == tokens[1]  # the service knows the page it answered


def test_a_films_page_gets_an_empty_episode_row_not_a_failed_one(monkeypatch):
    # Skyline's episode rail asks with the seasons list's folder, empty on a
    # film's page: an empty row, so Kodi logs no GetDirectory error for it.
    ended = []
    monkeypatch.setattr(plugin.xbmcplugin, 'endOfDirectory', lambda handle, succeeded=True, **kw: ended.append(succeeded))
    plugin.season_row(1, '')
    assert ended == [True]


def test_a_season_says_whether_it_has_missing_or_upcoming_episodes(monkeypatch):
    # The skin lists a season as Kodi has it, and as season_row does only then.
    folder, props, ended, asked = 'videodb://tvshows/titles/41/3/?tvshowid=41', {}, [], []
    gap = {'episode_number': 9, 'air_date': '2020-01-01', 'title': 'Nine'}
    answers = [{'episodes': [gap], 'request': None}, {'episodes': [], 'request': None}, {'episodes': [gap]}, {'error': 'gone'}]
    monkeypatch.setattr(plugin.xbmcplugin, 'endOfDirectory', lambda handle, succeeded=True, **kw: ended.append(succeeded))
    monkeypatch.setattr(plugin.kodi, 'set_property', props.__setitem__)
    monkeypatch.setattr(plugin.kodi, 'clear_property', lambda key: props.pop(key, None))
    monkeypatch.setattr(plugin.kodi, 'jsonrpc', lambda method, **params: {'tvshowdetails': {'file': 'plugin://x/?content_id=s'}})
    monkeypatch.setattr(plugin.mapping, 'content_id_from_path', lambda path: 'series-1')
    monkeypatch.setattr(plugin, 'ask_service', lambda path, **query: asked.append((path, query['id'], query['season'], query['show'])) or answers.pop(0))
    seen = []
    for _ in range(4):
        plugin.season_has_gaps(1, folder)
        seen.append(props.get('gaps_in'))
    assert seen == [folder, None, folder, None]
    assert set(asked) == {('command/episode_gaps', 'series-1', 3, 41)}
    props['gaps_in'] = folder
    plugin.season_has_gaps(1, '')  # a film's page: no season
    assert not props and len(asked) == 4 and ended == [True] * 5


def test_a_show_opens_on_its_first_unwatched_episode(monkeypatch):
    asked, found = [], [{'episodeid': 9, 'season': 3, 'episode': 2}]
    monkeypatch.setattr(plugin.kodi, 'jsonrpc', lambda method, **params: asked.append((method, params)) or {'episodes': list(found)})
    assert plugin.next_episode(41) == ('videodb://tvshows/titles/41/3/?tvshowid=41', '2')
    method, params = asked[0]
    assert method == 'VideoLibrary.GetEpisodes' and params['tvshowid'] == 41 and params['limits']['end'] == 1
    assert {'field': 'season', 'operator': 'greaterthan', 'value': '0'} in params['filter']['and']  # Specials aside
    del found[:]
    assert plugin.next_episode(41) == ('', '')  # every episode watched: its first season


def test_a_page_opened_before_silo_answered_leaves_those_rows_to_the_skin(monkeypatch, tmp_path):
    # No path: the skin lists them through the plugin, which asks Silo itself.
    item = Item()
    monkeypatch.setattr(plugin.kodi, 'profile_dir', lambda: str(tmp_path))
    plugin.info_lists(item, [], None, None)
    assert set(item.props) == {'silo.cast_file'}
    plugin.info_lists(item, [], [], [])
    assert set(item.props) == {'silo.cast_file', 'silo.videos_file', 'silo.also_file'}
