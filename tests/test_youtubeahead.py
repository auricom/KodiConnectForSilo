# -*- coding: utf-8 -*-
"""The YouTube screen's first page loaded before it's opened (youtubeahead.py)."""
import pytest

from resources.lib.silokodi import keymap, kodi, pictures, preload, recents, youtubeahead

NOW = 1800000000.0
TTL = 600  # how long the YouTube add-on keeps a page
MENU, HOME = youtubeahead.MENU, youtubeahead.HOME
YOUTUBE = recents.PLACE['youtube'][1]


class Box(object):
    """A box with the YouTube add-on: what it lists and keeps, what's on screen, the clock."""

    def __init__(self):
        self.now, self.idle, self.stop_at = NOW, 0, None
        self.on, self.skin, self.home, self.tab = True, keymap.SKIN, True, True
        self.playing = self.screen = self.offline = False
        self.opened_at = self.now - 3600
        self.asks = {'whos_watching': False, 'open_tv_on_launch': False}  # None: no such add-on
        self.kept, self.fetched, self.listed, self.saved, self.log = {}, [], [], [], []
        self.version = 1  # of YouTube's Home
        self.same_first = False  # each row starts with the same video in every version
        self.free = 50 * 1024 ** 3
        self.menu = ['search', 'browse/?id=FEtopics&title=Home', 'browse/?id=FEsubscriptions&title=Subscriptions']
        self.on_save = lambda: None
        self.ours = []  # how many YouTube calls there had been as the plugin's own code was loaded again

    def time(self):
        return self.now

    def abortRequested(self):
        return self.stop_at is not None and self.now >= self.stop_at

    def waitForAbort(self, seconds):
        self.now += seconds
        return self.abortRequested()

    def visible(self, condition):
        if condition == YOUTUBE:
            return self.screen
        if condition == 'Player.HasMedia | ' + YOUTUBE:
            return self.playing or self.screen
        assert condition == 'Window.IsActive(home) + Control.IsVisible(9013) + !Player.HasMedia'
        return self.home and self.tab and not self.playing

    def jsonrpc(self, method, **params):
        assert method == 'Files.GetDirectory' and params['media'] == 'video'
        address, end = params['directory'], params['limits']['end']
        self.listed.append(address)
        if self.offline:
            return None
        if address == MENU:
            files = [{'filetype': 'directory', 'file': MENU + entry} for entry in self.menu]
        elif address.startswith(MENU + 'browse/'):
            page = address.split('id=')[1].split('&')[0]
            if self.now - self.kept.get(page, (0, 0))[0] > TTL:
                self.kept[page] = (self.now, self.version)
                self.fetched.append((page, self.now))
            # As the add-on does: a row's address is its number, whatever is in it; its picture is its first video's.
            files = [{'filetype': 'directory', 'file': '%sshelf/?src=%s&i=%d' % (MENU, page, row),
                      'art': {'thumb': self.picture(page, row, 1)}} for row in range(1, 14)]
        else:
            page, row = address.split('src=')[1].split('&i=')
            files = [{'filetype': 'file', 'file': 'v', 'art': {'thumb': self.picture(page, int(row), tile)}}
                     for tile in range(1, 9)]
        return {'files': files[:end]}

    def picture(self, page, row, tile):
        version = 1 if tile == 1 and self.same_first else self.kept[page][1]
        return 'image://https%%3a%%2f%%2fi.example%%2f%s-%d-%d-%d.jpg/' % (page, version, row, tile)

    def save(self, address):
        self.saved.append(address)
        self.on_save()
        return True

    def run(self, seconds):
        self.stop_at = self.now + seconds
        self.ahead.watch()
        self.stop_at = None

    def pages(self):
        return [address for address in self.listed if '/browse/' in address]


@pytest.fixture
def box(monkeypatch):
    box = Box()

    class Addon(object):
        def __init__(self, addon_id):
            assert addon_id == 'plugin.video.youtube'
            if box.asks is None:
                raise RuntimeError('Unknown addon id')

        def getSettingBool(self, key):
            return box.asks[key]

    monkeypatch.setattr(youtubeahead.time, 'time', box.time)
    monkeypatch.setattr(youtubeahead.xbmc, 'getCondVisibility', box.visible)
    monkeypatch.setattr(youtubeahead.xbmc, 'getGlobalIdleTime', lambda: box.idle)
    monkeypatch.setattr(youtubeahead.xbmc, 'getSkinDir', lambda: box.skin, raising=False)
    monkeypatch.setattr(youtubeahead.xbmcaddon, 'Addon', Addon)
    monkeypatch.setattr(pictures, 'save', box.save)
    monkeypatch.setattr(pictures, 'room', lambda: box.free)
    monkeypatch.setattr(recents, 'load', lambda: {
        'places': {'youtube': {'when': box.opened_at}} if box.opened_at else {}})
    monkeypatch.setattr(kodi, 'jsonrpc', box.jsonrpc)
    monkeypatch.setattr(preload, 'load', lambda: box.ours.append(len(box.listed)))
    monkeypatch.setattr(kodi, 'setting_bool', lambda key: key == 'youtube_ahead' and box.on)
    monkeypatch.setattr(kodi, 'log', box.log.append)
    monkeypatch.setattr(kodi, 'log_warning', box.log.append)
    box.ahead = youtubeahead.YouTubeAhead(box)
    return box


def test_the_page_its_screen_opens_on_is_ready_soon_after_a_start(box):
    box.run(youtubeahead.FIRST - 2)
    assert not box.listed  # Home loads its own rows first
    box.run(5)
    assert [page for page, _when in box.fetched] == ['FEtopics']
    assert box.listed[0] == MENU  # its side menu, kept by the add-on too


def test_while_somebody_browses_the_page_stays_ready_and_youtube_is_asked_every_ten_minutes(box):
    box.run(3600)
    times = [when for _page, when in box.fetched]
    assert len(times) == 6
    # never without a page for longer than the time between two looks
    assert all(TTL < later - earlier <= TTL + youtubeahead.AGAIN + 2 for earlier, later in zip(times, times[1:]))


@pytest.mark.parametrize('change', [
    {'on': False}, {'idle': 60}, {'skin': 'skin.other'}, {'home': False}, {'tab': False}, {'playing': True},
    {'screen': True}, {'opened_at': None}, {'opened_at': NOW - 15 * 86400}],
    ids=lambda change: next(iter(change)))
def test_nothing_is_asked_unless_somebody_is_about_to_open_it(box, change):
    vars(box).update(change)
    box.run(900)
    assert not box.listed and not box.saved


def test_a_box_picked_up_again_loads_it_at_once(box):
    box.idle = 5000
    box.run(300)
    assert not box.listed
    box.idle = 0
    began = box.now
    box.run(3)
    assert [when - began for _page, when in box.fetched] == [1]


def test_closing_its_screen_loads_the_page_again_as_a_video_drops_it(box):
    box.run(20)
    box.screen = True
    box.run(30)
    box.kept.clear()  # the add-on does after each video
    box.screen = False
    began = box.now
    box.run(3)
    assert len(box.fetched) == 2 and box.fetched[-1][1] - began == 1


def test_the_plugins_own_code_is_loaded_again_after_it(box):
    """Kodi keeps one add-on's loaded: YouTube's took its place."""
    box.run(200)
    assert len(box.ours) == 4 and box.ours[-1] == len(box.listed)
    box.idle = 60
    box.run(600)
    assert len(box.ours) == 4  # nor when YouTube isn't asked
    box.idle, box.offline = 0, True
    box.run(5)
    assert len(box.ours) == 5 and box.ours[-1] == len(box.listed)


def test_the_first_tiles_pictures_are_saved_once_a_page(box):
    box.run(300)
    first = ['https://i.example/FEtopics-1-%d-%d.jpg' % (row, tile) for row in (1, 2) for tile in range(1, 6)]
    assert box.saved == first and len(box.pages()) >= 4  # looked at several times, the same page
    box.version = 2
    box.run(600)
    assert box.saved[len(first):] == [address.replace('FEtopics-1-', 'FEtopics-2-') for address in first]


def test_a_page_whose_rows_start_as_before_has_its_pictures_saved_too(box):
    box.same_first = True
    box.run(300)
    del box.saved[:]
    box.version = 2
    box.run(youtubeahead.KEPT + 60)
    assert 'https://i.example/FEtopics-2-1-2.jpg' in box.saved


def test_pictures_stop_as_something_plays_and_come_at_the_next_look(box):
    def play():
        box.playing = len(box.saved) == 3
    box.on_save = play
    box.run(20)
    assert len(box.saved) == 3
    box.playing, box.on_save = False, lambda: None
    box.run(70)
    assert len(box.saved) == 13


def test_pictures_leave_room_on_the_box(box):
    box.free = pictures.ROOM - 1
    box.run(200)
    assert box.fetched and not box.saved


def test_a_menu_starting_with_another_page_loads_that_one(box):
    box.menu = ['search', 'browse/?id=FEsubscriptions&title=Subscriptions', 'browse/?id=FEtopics&title=Home']
    box.run(20)
    assert [page for page, _when in box.fetched] == ['FEsubscriptions']


@pytest.mark.parametrize('asks', [{'whos_watching': True, 'open_tv_on_launch': False},
                                  {'whos_watching': False, 'open_tv_on_launch': True}, None])
def test_its_menu_is_left_alone_where_listing_it_opens_something(box, asks):
    box.asks = asks
    box.run(200)
    assert MENU not in box.listed and box.pages()[0] == HOME


def test_a_page_of_videos_has_its_own_pictures_saved(box, monkeypatch):
    videos = [{'filetype': 'file', 'file': 'v%d' % n, 'art': {'thumb': 'https://i.example/%d.jpg' % n}} for n in (1, 2)]
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, **params: {'files': videos})
    box.asks = None
    box.run(20)
    assert box.saved == ['https://i.example/1.jpg', 'https://i.example/2.jpg']


def test_without_an_answer_it_waits_longer_each_time(box):
    """The add-on shows its own message when YouTube can't be reached: not one a minute."""
    box.asks, box.offline = None, True
    box.run(24 * 3600)
    hours = [1800, 3600, 7200, 14400, 21600, 21600]
    assert len(box.listed) == 1 + sum(sum(hours[:n]) < 24 * 3600 - 60 for n in range(1, len(hours) + 1))
    box.screen = True
    box.run(10)
    box.screen, asked = False, len(box.listed)
    box.run(10)
    assert len(box.listed) == asked  # opening its screen isn't a reason to try sooner
    box.offline = False
    box.run(6 * 3600)
    assert len(box.fetched) > 5  # an answer: back to each minute


def test_an_error_doesnt_end_the_thread(box, monkeypatch):
    working = kodi.jsonrpc
    monkeypatch.setattr(kodi, 'jsonrpc', lambda method, **params: 1 / 0)
    box.run(60)
    assert len(box.log) == 1 and not box.fetched
    monkeypatch.setattr(kodi, 'jsonrpc', working)
    box.run(youtubeahead.AFTER_FAILURE)
    assert box.fetched
