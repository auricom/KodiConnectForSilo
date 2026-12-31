# -*- coding: utf-8 -*-
"""The rows of Skyline's Music page (musicrows.py)."""
import json

import pytest

from resources.lib.silokodi import fileio, keymap, kodi, musicrows
from resources.lib.silokodi.musicrows import LISTEN_NOW, MENU, PAGE, PLAYED, PLAYLISTS

NOW = 1800000000.0


def folder(what, label, art=''):
    return {'file': PAGE + what, 'filetype': 'directory', 'label': label, 'art': {'thumb': art} if art else {}}


class Box(object):
    """A box with the music add-on: what its pages list, what's on screen, the clock."""

    def __init__(self):
        self.now, self.idle, self.installed, self.skin = NOW, 0, True, keymap.SKIN
        self.shown = self.video = False
        self.asked, self.published, self.coloured = [], [], []
        self.pages = {
            MENU: [folder('search', 'Search'), folder('listennow', 'Listen Now'), folder('recent', 'Recently Played'),
                   folder('library', '[B]Library[/B]')],
            LISTEN_NOW: [folder('listennow&id=%d' % n, 'Shelf %d' % n) for n in range(6)],
            PLAYLISTS: [folder('playlist&id=9', 'Mine', 'mine.jpg')],
            PLAYED: [folder('album&id=8', 'Some Band - Some Album', 'album.jpg')]}
        for n in range(6):
            self.pages[PAGE + 'listennow&id=%d' % n] = [
                folder('playlist&id=%d' % n, 'Mix %d' % n, 'image://%s/' % ('mix%d.jpg' % n)), folder('more', 'No cover'),
                {'file': PAGE + 'station&id=%d' % n, 'filetype': 'file', 'label': 'Station %d' % n, 'art': {'icon': 's%d.jpg' % n}}]

    def abortRequested(self):
        return False

    def waitForAbort(self, seconds):
        return False

    def visible(self, condition):
        return {musicrows.PAGE_SHOWN: self.shown, 'Player.HasVideo': self.video,
                'System.AddonIsEnabled(%s)' % musicrows.ADDON: self.installed}[condition]

    def jsonrpc(self, method, **params):
        assert method == 'Files.GetDirectory' and params['media'] == 'music'
        self.asked.append(params['directory'])
        found = self.pages.get(params['directory'])
        return None if found is None else {'files': found[:params['limits']['end']]}

    def tint(self, cover):
        self.coloured.append(cover)
        return 'FF%06X' % len(self.coloured)


@pytest.fixture
def box(monkeypatch, tmp_path):
    box = Box()
    monkeypatch.setattr(kodi, 'profile_dir', lambda: str(tmp_path))
    monkeypatch.setattr(kodi, 'jsonrpc', box.jsonrpc)
    monkeypatch.setattr(keymap, 'skin_has', lambda name: True)
    monkeypatch.setattr(musicrows.xbmc, 'getCondVisibility', box.visible, raising=False)
    monkeypatch.setattr(musicrows.xbmc, 'getSkinDir', lambda: box.skin, raising=False)
    monkeypatch.setattr(musicrows.xbmc, 'getGlobalIdleTime', lambda: box.idle, raising=False)
    monkeypatch.setattr(musicrows.time, 'time', lambda: box.now)
    monkeypatch.setattr(musicrows.xbmcaddon, 'Addon', lambda name=None: type('A', (), {'getAddonInfo': lambda self, key: 'Some Music'})())
    box.make = lambda: musicrows.MusicRows(box, lambda prefix, props: box.published.append((prefix, props)), box.tint)
    box.rows = box.make()
    return box


def titles(box):
    return [title for title, _ in box.rows.data['rows']]


def test_the_rows_and_their_order(box):
    box.rows.tick()
    assert titles(box) == ['Shelf 0', 'Shelf 1', 'Shelf 2', 'Shelf 3', 'Your Playlists', 'Recently Played', 'More']
    mix, station = box.rows.data['rows'][0][1]  # and not the one without a cover
    assert (mix['card.title'], mix['hero.facts'], mix['music.path'], mix['art.poster']) == (
        'Mix 0', u'Playlist \u00b7 Shelf 0', PAGE + 'playlist&id=0', 'mix0.jpg')
    assert (station['music.play'], 'music.path' in station) == (PAGE + 'station&id=0', False)
    album = box.rows.data['rows'][5][1][0]
    assert (album['card.title'], album['card.sub'], album['hero.facts']) == ('Some Album', 'Some Band', u'Some Band \u00b7 Recently Played')
    assert [card['card.title'] for card in box.rows.data['rows'][6][1]] == ['Search', 'Recently Played', 'Library']


def test_they_are_published_before_their_colours_and_kept(box):
    box.rows.tick()
    there, plain, coloured = [props for _, props in box.published]
    assert there == {'silo.music.there': '1'}
    assert plain['silo.music.1.title'] == 'Shelf 0' and plain['silo.music.1.cards'] == '2' and not plain.get('silo.music.1.1.tint')
    assert coloured['silo.music.1.1.tint'] == 'FF000001'
    box.asked, box.published = [], []
    again = box.make()  # a restart: there at once, and nothing asked for
    again.tick()
    assert box.published[0][1]['silo.music.1.1.tint'] == 'FF000001'
    assert box.asked == []


def test_a_cover_known_already_keeps_its_colour(box):
    box.rows.tick()
    worked_out = len(box.coloured)
    box.shown, box.now = True, NOW + musicrows.FRESH
    box.rows.tick()
    assert len(box.coloured) == worked_out
    assert box.rows.data['rows'][0][1][0]['tint'] == 'FF000001'


def test_when_they_are_asked_for_again(box):
    box.rows.tick()
    box.asked = []

    def asks(after, shown=False, idle=0, video=False):
        box.now, box.shown, box.idle, box.video = NOW + after, shown, idle, video
        box.asked = []
        box.rows.tick()
        return bool(box.asked)
    assert not asks(musicrows.AGAIN)  # never opened
    assert not asks(10, shown=True)
    assert not asks(musicrows.FRESH, shown=True, video=True)
    assert asks(musicrows.FRESH, shown=True)
    assert not asks(musicrows.FRESH + musicrows.AGAIN, idle=musicrows.REST)
    assert asks(musicrows.FRESH + musicrows.AGAIN)
    assert not asks(musicrows.LATELY + musicrows.AGAIN)  # not opened for so long


def test_signed_out_there_is_one_card_and_it_looks_again_on_opening(box):
    signed_in = box.pages[MENU]
    box.pages[MENU] = [folder('signin', 'Sign in with an account')] + signed_in
    box.rows.tick()
    (name, (card,)), = box.rows.data['rows']
    assert (name, card['card.title'], card['hero.title'], card['hero.facts'], card['music.path']) == (
        'Some Music', 'Sign in', 'Some Music', 'Sign in with an account', MENU)
    box.pages[MENU] = signed_in
    box.now += 1
    box.rows.tick()
    assert len(titles(box)) == 1
    box.shown = True
    box.rows.tick()
    assert len(titles(box)) == 7


def test_an_add_on_that_gives_nothing_is_asked_again_soon_then_less(box):
    pages, box.pages = box.pages, {}
    box.rows.tick()
    assert box.published[-1][1]['silo.music.1.1.music.path'] == MENU  # a way in all the same
    waits = []
    for _ in range(3):
        waits.append(box.rows.due - box.now)
        box.now, box.asked = box.rows.due - 1, []
        box.rows.tick()
        assert box.asked == []
        box.now += 1
        box.rows.tick()
        assert box.asked == [MENU]
    assert waits == [15, 30, 60]
    box.pages, box.now = pages, box.rows.due
    box.rows.tick()
    assert len(titles(box)) == 7
    box.pages, box.shown, box.now = {}, True, box.now + musicrows.FRESH
    box.rows.tick()
    assert len(titles(box)) == 7  # the rows there stay
    assert box.rows.due - box.now == musicrows.AFTER_FAILURE


def test_a_page_that_did_not_come_is_asked_for_again_soon(box):
    shelves = box.pages.pop(LISTEN_NOW)  # the connection was down for that one, just after the sign-in
    box.shown = True
    box.rows.tick()
    assert titles(box) == ['Your Playlists', 'Recently Played', 'More']
    waits = []
    for _ in range(2):
        waits.append(box.rows.due - box.now)
        box.now, box.asked = box.rows.due, []
        box.rows.tick()
        assert box.asked
    assert waits == [15, 30]
    box.rows, box.asked = box.make(), []  # and at once after a restart
    box.rows.tick()
    assert box.asked and box.rows.due - box.now == 15
    box.pages[LISTEN_NOW], box.now = shelves, box.rows.due
    box.rows.tick()
    assert len(titles(box)) == 7
    box.now, box.asked = box.now + musicrows.FRESH - 1, []
    box.rows.tick()
    assert box.asked == []


@pytest.mark.parametrize('page', [LISTEN_NOW, PAGE + 'listennow&id=1', PLAYLISTS, PLAYED])
def test_a_page_that_did_not_come_leaves_its_rows(box, page):
    box.rows.tick()
    before = json.loads(json.dumps(box.rows.data['rows']))
    kept = box.pages.pop(page)
    box.shown, box.now = True, NOW + musicrows.FRESH
    box.rows.tick()
    assert box.rows.data['rows'] == before
    assert box.rows.due - box.now == musicrows.AFTER_FAILURE
    box.pages[page], box.now, box.asked = kept, box.rows.due, []
    box.rows.tick()
    assert page in box.asked and box.rows.data['at'] == box.now


def test_one_page_that_never_comes_holds_the_others_up_an_hour_at_most(box):
    box.rows.tick()
    del box.pages[PAGE + 'listennow&id=1']
    box.shown, box.now = True, NOW + musicrows.FRESH
    for number in range(8):
        box.pages[PLAYLISTS] = [folder('playlist&id=%d' % number, 'Mine %d' % number, 'mine.jpg')]
        box.rows.tick()
        assert dict(box.rows.data['rows'])['Your Playlists'][0]['card.title'] == 'Mine %d' % number
        assert box.rows.due - box.now <= musicrows.AGAIN
        box.now = box.rows.due


def test_after_a_sign_in_a_page_that_did_not_come_is_asked_for_soon(box):
    signed_in = box.pages[MENU]
    box.pages[MENU] = [folder('signin', 'Sign in with an account')] + signed_in
    box.rows.tick()
    box.pages[MENU], box.shown = signed_in, True
    del box.pages[LISTEN_NOW]
    box.rows.tick()
    assert titles(box) == ['Your Playlists', 'Recently Played', 'More'] and box.rows.due - box.now == 15


def test_a_video_starting_stops_the_asking_without_counting_as_a_failure(box, monkeypatch):
    ask = box.jsonrpc

    def then_a_video(method, **params):
        box.video = len(box.asked) >= 3
        return ask(method, **params)
    monkeypatch.setattr(kodi, 'jsonrpc', then_a_video)
    box.rows.tick()
    assert (box.rows.data['rows'], box.rows.due) == ([], 0)


def test_without_the_add_on_or_the_skin_there_is_no_page(box):
    box.rows.tick()
    box.installed = False
    box.rows.tick()
    assert box.published[-1] == ('silo.music.', {})
    box.installed, box.skin = True, 'skin.other'
    published = len(box.published)
    box.rows.tick()
    assert len(box.published) == published


@pytest.mark.parametrize('text', ['', '[]', '{"rows": 3}', '{"rows"'])
def test_a_spoilt_file_starts_again(box, text):
    with open(musicrows.saved_path(), 'w') as handle:
        handle.write(text)
    assert musicrows.load()['rows'] == []
    fileio.write_json(musicrows.saved_path(), {'rows': [['A', []]]})
    assert json.load(open(musicrows.saved_path()))['rows'] == musicrows.load()['rows'] == [['A', []]]


# ----- what was played lately -----

def lately(box):
    return [card['card.title'] for card in dict(box.rows.data['rows']).get('Recently Played', [])]


def a_playlist(number, title='Played Here'):
    return {'file': PAGE + 'playlist&id=h%d' % number, 'filetype': 'directory', 'label': title, 'art': {'thumb': 'h%d.jpg' % number}}


def test_what_was_played_here_goes_first_at_once(box):
    box.rows.tick()
    box.asked, box.published = [], []
    box.rows.heard(a_playlist(1))
    box.rows.heard(PAGE + 'station&id=2')  # a card of the page, by its address
    box.rows.tick()
    assert lately(box) == ['Station 2', 'Played Here', 'Some Album'] and box.asked == []
    station, playlist = dict(box.rows.data['rows'])['Recently Played'][:2]
    assert (station['music.play'], station['hero.facts']) == (PAGE + 'station&id=2', u'Station \u00b7 Recently Played')
    assert (playlist['music.path'], playlist['hero.facts']) == (PAGE + 'playlist&id=h1', u'Playlist \u00b7 Recently Played')
    assert playlist['tint'] and box.published[-1][1]['silo.music.6.2.tint'] == playlist['tint']
    box.rows.heard(a_playlist(1))
    box.rows.tick()
    assert lately(box) == ['Played Here', 'Station 2', 'Some Album']
    box.rows = box.make()  # kept over a restart, and when the rows are asked for again
    assert lately(box) == ['Played Here', 'Station 2', 'Some Album']
    box.shown, box.now = True, NOW + musicrows.FRESH
    box.rows.tick()
    assert box.asked and lately(box) == ['Played Here', 'Station 2', 'Some Album']


def test_what_was_played_elsewhere_since_goes_before_it(box):
    box.rows.tick()
    box.rows.heard(a_playlist(1))
    box.rows.tick()
    box.pages[PLAYED].insert(0, folder('album&id=7', 'Another Band - Another Album', 'another.jpg'))
    box.shown, box.now = True, NOW + musicrows.FRESH
    box.rows.tick()
    assert lately(box) == ['Another Album', 'Played Here', 'Some Album']
    box.pages[PLAYED].reverse()  # and the first one again
    box.now += musicrows.FRESH
    box.rows.tick()
    assert lately(box) == ['Some Album', 'Another Album', 'Played Here']


def test_a_row_comes_for_it_where_the_add_on_has_none(box):
    box.pages[PLAYED] = []
    box.rows.tick()
    assert 'Recently Played' not in titles(box)
    box.rows.heard(a_playlist(1))
    box.rows.tick()
    assert titles(box)[-2:] == ['Recently Played', 'More'] and lately(box) == ['Played Here']


def test_a_list_that_did_not_come_leaves_what_was_known(box):
    box.rows.tick()
    del box.pages[PLAYED]
    box.shown, box.now = True, NOW + musicrows.FRESH
    box.rows.tick()
    assert lately(box) == ['Some Album']


def test_only_so_many_are_kept(box):
    box.rows.tick()
    for number in range(20):
        box.rows.heard(a_playlist(number, 'Mix %d' % number))
    box.rows.tick()
    assert lately(box) == ['Mix %d' % number for number in range(19, 7, -1)]
    assert len(box.rows.data['here']) == musicrows.CARDS


def test_one_without_a_cover_or_no_longer_there_is_left_out(box):
    box.rows.tick()
    box.rows.heard(dict(a_playlist(1), art={'thumb': 'DefaultFolder.png'}))
    box.rows.heard(PAGE + 'station&id=99')
    box.rows.tick()
    assert lately(box) == ['Some Album']


def test_rows_kept_by_an_older_version_are_asked_for_at_once(box):
    box.rows.tick()
    del box.rows.data['played']
    fileio.write_json(musicrows.saved_path(), box.rows.data)
    box.asked = []
    box.rows = box.make()
    box.rows.tick()
    assert box.asked and box.rows.data['played'] == 'Recently Played'
