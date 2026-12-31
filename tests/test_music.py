# -*- coding: utf-8 -*-
"""Music in Skyline: the playing view (music.py) and the music window's pages (musicpages.py)."""
import pytest

from resources.lib.silokodi import keymap, kodi, mapping, music, musicpages

SONG = 'http://music.example/one.m4a'
FOLDER = 'plugin://plugin.audio.example/?action=playlist&id=7'


class Box(object):
    """Kodi with the skin: its conditions (true ones), labels and properties, and what was opened."""

    def __init__(self):
        self.now, self.idle, self.skin = 1000.0, 1, keymap.SKIN
        self.true, self.labels, self.props, self.opened, self.file = set(), {}, {}, [], SONG
        self.at, self.length = 0.0, 100.0

    # the service's player and monitor
    def isPlayingAudio(self):
        return 'Player.HasAudio' in self.true

    def getPlayingFile(self):
        return self.file

    def getTime(self):
        return self.at

    def getTotalTime(self):
        return self.length

    def waitForAbort(self, seconds):
        self.now += seconds
        return False

    def condition(self, text):
        return any(all(part.strip()[1:] not in self.true if part.strip().startswith('!') else part.strip() in self.true
                       for part in either.split(' + ')) for either in text.split(' | '))


@pytest.fixture
def box(monkeypatch):
    box = Box()
    xbmc = music.xbmc
    monkeypatch.setattr(xbmc, 'getCondVisibility', box.condition, raising=False)
    monkeypatch.setattr(xbmc, 'getInfoLabel', lambda name: box.labels.get(name, ''), raising=False)
    monkeypatch.setattr(xbmc, 'getGlobalIdleTime', lambda: box.idle, raising=False)
    monkeypatch.setattr(xbmc, 'getSkinDir', lambda: box.skin, raising=False)
    monkeypatch.setattr(xbmc, 'executebuiltin', box.opened.append, raising=False)
    monkeypatch.setattr(music.time, 'time', lambda: box.now)
    monkeypatch.setattr(keymap, 'skin_has', lambda name: True)
    monkeypatch.setattr(kodi, 'get_property', lambda name: box.props.get(name, ''))
    monkeypatch.setattr(kodi, 'set_property', lambda name, value: box.props.__setitem__(name, value))
    monkeypatch.setattr(kodi, 'background', lambda name, target, *args: target(*args))
    monkeypatch.setattr(music, 'cover_tint', lambda cover: 'tint of ' + cover)
    box.music = music.Music(box, box, lambda name: name == 'theme.mp3')
    return box


def play(box, title='One', place='1', file=SONG):
    box.true.add('Player.HasAudio')
    box.file = file
    box.labels.update({'Player.FilenameAndPath': file, 'MusicPlayer.Title': title, 'MusicPlayer.PlaylistPosition': place})


VIEW = ['ActivateWindow(visualisation)']


# ----- lyrics -----

def test_timed_lyrics_become_lines_with_long_pauses_shown():
    text = '[ar:Somebody]\n[00:08.50]First line\r\n[00:12.00][00:40.25] Chorus \n[00:15.00]\n[00:22.00]Third\n[00:25.00]\n[00:27.00]Fourth'
    assert music.lyric_lines(text) == [(0.0, music.REST), (8.5, 'First line'), (12.0, 'Chorus'), (15.0, music.REST),
                                       (22.0, 'Third'), (27.0, 'Fourth'), (40.25, 'Chorus')]


def test_plain_lyrics_keep_their_gaps_but_not_those_round_them():
    assert music.lyric_lines('\n\nOne\n\nTwo\n\n') == [(None, 'One'), (None, ''), (None, 'Two')]
    assert music.lyric_lines('') == music.lyric_lines(None) == []


def test_the_line_sung():
    times = [2.0, 5.0, 9.0]
    assert [music.line_at(times, now) for now in (0, 2, 4.9, 5, 60)] == [0, 0, 0, 1, 2]


# ----- colours -----

def test_a_cover_is_remembered_by_its_strongest_hue():
    grey, red = (120, 120, 120), (200, 20, 20)
    assert music.vivid([grey] * 60 + [red] * 40) == pytest.approx((200 / 255.0, 20 / 255.0, 20 / 255.0))
    assert music.vivid([grey] * 100) == pytest.approx((120 / 255.0,) * 3)
    assert music.vivid([]) == (0, 0, 0)


def test_a_cover_is_worked_out_once_and_one_that_fails_has_no_colour(box, monkeypatch):
    asked = []

    def broken(cover):
        asked.append(cover)
        raise ValueError('not a picture')
    monkeypatch.setattr(music, 'cover_tint', broken)
    assert box.music.tint('a.jpg') == box.music.tint('a.jpg') == ''
    assert asked == ['a.jpg']


# ----- the view -----

def test_the_first_song_opens_the_view(box):
    play(box)
    box.music.started(SONG)
    assert box.opened == VIEW


@pytest.mark.parametrize('true', ['Skin.HasSetting(SkylineMusicStays)', 'Window.IsVisible(visualisation)', 'Window.IsActive(slideshow)'])
def test_it_stays_shut_when_switched_off_or_there_already(box, true):
    play(box)
    box.true.add(true)
    box.music.started(SONG)
    assert box.opened == []


def test_another_skin_or_an_older_skyline_is_left_alone(box, monkeypatch):
    play(box)
    box.skin = 'skin.other'
    box.music.started(SONG)
    box.skin = keymap.SKIN
    monkeypatch.setattr(keymap, 'skin_has', lambda name: False)
    box.music.started(SONG)
    assert box.opened == []


def test_the_queues_next_song_leaves_the_page_alone(box):
    play(box)
    box.music.tick()
    box.music.stopped(ended=True)
    box.now += 1
    play(box, 'Two', '2')
    box.music.started('two')
    assert box.opened == []


def test_a_song_picked_while_another_plays_opens_it(box):
    play(box)
    box.music.tick()
    play(box, 'Two', '2')
    box.labels['ListItem.Title'] = 'Two'
    box.idle = music.PRESSED  # nobody pressed anything lately
    box.music.started('two')
    assert box.opened == []
    box.idle = 1
    box.music.started('two')
    assert box.opened == VIEW


def test_play_on_a_page_opens_it_even_in_the_same_album(box):
    play(box)
    box.music.tick()
    box.props[musicpages.ASKED] = '1'
    box.music.started(SONG)
    assert box.opened == VIEW
    assert box.props[musicpages.ASKED] == ''


def test_a_silent_hand_over_opens_it_with_the_song_after(box):
    play(box, 'One', '1', '/addons/x/silence.wav')
    box.music.started('/addons/x/silence.wav')
    assert box.opened == []
    box.idle = 100
    play(box)
    box.music.started(SONG)
    assert box.opened == VIEW


def test_a_ring_that_never_goes_leaves_it_shut(box):
    play(box)
    box.true.add('Window.IsActive(busydialog)')
    box.music.started(SONG)
    assert box.opened == []


# ----- what's playing -----

def test_the_song_is_published_with_its_colour(box):
    play(box, place='3')
    box.labels.update({'MusicPlayer.Lyrics': '[00:01.00]Words', 'MusicPlayer.Cover': 'c.jpg', 'MusicPlayer.Album': 'An Album'})
    box.music.tick()
    assert {name: box.props['music.' + name] for name in ('on', 'song', 'title', 'name', 'album', 'at', 'lyrics', 'tint1', 'layer')} == {
        'on': '1', 'song': 'One', 'title': 'One', 'name': 'One', 'album': 'An Album', 'at': '2', 'lyrics': 'timed', 'tint1': 'tint of c.jpg', 'layer': '1'}
    box.true.discard('Player.HasAudio')
    box.music.tick()
    assert (box.props['music.on'], box.props['music.lyrics']) == ('', '')


def test_a_theme_tune_is_no_song_and_a_silent_clip_changes_nothing(box):
    play(box, file='theme.mp3')
    assert box.music.playing() is None
    play(box)
    box.music.tick()
    before = box.music.song
    play(box, 'Two', '2', 'silence.wav')
    box.music.tick()
    assert box.music.song == before


def test_the_lyrics_list_follows_the_song(box, monkeypatch):
    chosen, filled = [], []

    class Words(object):
        reset = staticmethod(lambda: None)
        addItems = staticmethod(lambda items: filled.append(len(items)))
        selectItem = staticmethod(chosen.append)
    monkeypatch.setattr(music.xbmcgui, 'Window', lambda number: type('W', (), {'getControl': lambda self, control: Words})(), raising=False)
    monkeypatch.setattr(music.xbmcgui, 'ListItem', lambda *args, **kwargs: args, raising=False)
    play(box)
    box.true.add('Window.IsVisible(visualisation)')
    box.labels['MusicPlayer.Lyrics'] = '[00:01.00]One\n[00:03.00]Two'
    box.at = 1.0
    assert box.music.tick() == 0.5
    box.at = 2.5
    assert box.music.tick() == pytest.approx(0.2)  # the next line is due
    box.at = 2.8
    box.music.tick()
    assert (filled, chosen) == ([2], [0, 1])


# ----- the pages -----

def test_lengths_and_facts():
    assert [musicpages.seconds(text) for text in ('1:34:07', '3:05', '', None, 'x')] == [5647, 185, 0, 0, 0]
    assert musicpages.facts(FOLDER, 25, '1:34:07') == u'Playlist \u00b7 25 songs \u00b7 ' + mapping.length_label(5647)
    assert musicpages.facts('plugin://x/?action=charts', 1, '') == '1 song'
    assert musicpages.facts(FOLDER, 0, '') == ''


def test_an_album_listed_on_one_line_is_told_apart():
    assert musicpages.album_name('Some Band - Some Album', 'Some Album') == ('Some Album', 'Some Band')
    assert musicpages.album_name('Morning Mix', 'Some Album') == ('Morning Mix', '')
    assert musicpages.album_name('Some Album', 'Some Album') == ('Some Album', '')


@pytest.fixture
def pages(box):
    box.true.add('Window.IsActive(music)')
    return musicpages.Pages(lambda cover: 'tint of ' + cover)


def opened(box, address=FOLDER, songs='25', album=''):
    box.true.discard('ListItem.IsFolder')
    box.true.add('Container.Content(songs)')
    box.labels.update({'Container.FolderPath': address, 'Container.NumNonFolderItems': songs, 'Container.TotalTime': '24:00',
                       'Container(50).ListItemAbsolute(0).Album': album})


def page_of(box):
    return tuple(box.props['music.page.' + name] for name in ('title', 'sub', 'art', 'tint'))


def test_a_page_has_the_name_and_cover_it_was_opened_by(box, pages):
    box.true.add('ListItem.IsFolder')
    box.labels.update({'ListItem.FolderPath': FOLDER, 'ListItem.Label': 'Some Band - Some Album', 'ListItem.Icon': 'c.jpg'})
    pages.tick()
    opened(box, album='Some Album')
    pages.tick()
    assert page_of(box) == ('Some Album', u'Some Band \u00b7 25 songs \u00b7 24 min', 'c.jpg', 'tint of c.jpg')


def test_a_card_on_home_names_its_page(box, pages):
    for name, value in (('path', FOLDER), ('title', 'Some Album'), ('artist', 'Some Band'), ('art', 'c.jpg'), ('tint', 'FF102030')):
        box.props['music.page.' + name] = value
    opened(box, album='Some Album')
    pages.tick()
    wanted = ('Some Album', u'Some Band \u00b7 25 songs \u00b7 24 min', 'c.jpg', 'FF102030')
    assert page_of(box) == wanted
    opened(box, 'plugin://x/?action=charts', '3')  # on to another page, and back
    pages.tick()
    assert page_of(box)[0] == ''
    opened(box, album='Some Album')
    pages.tick()
    assert page_of(box)[:3] == wanted[:3]


def test_a_page_known_too_late_still_takes_its_name(box, pages):
    opened(box)
    pages.tick()
    pages.shown = None
    for name, value in (('path', FOLDER), ('title', 'Mix')):
        box.props['music.page.' + name] = value
    pages.tick()
    assert page_of(box)[0] == 'Mix'


def test_nothing_is_looked_at_with_the_window_shut(box, pages):
    box.true.discard('Window.IsActive(music)')
    opened(box)
    assert pages.tick() == 1
    assert box.props == {}


@pytest.mark.parametrize('shuffle', [False, True])
def test_play_queues_the_songs_listed(box, monkeypatch, shuffle):
    did = []

    class Item(object):
        def __init__(self, title, path=''):
            self.title = title

        def __getattr__(self, name):
            return lambda *args: self

    class Queue(object):
        def __init__(self, kind):
            pass

        def add(self, address, item):
            did.append((address, item.title))

        def __getattr__(self, name):
            return lambda: did.append(name)
    monkeypatch.setattr(musicpages.xbmcgui, 'ListItem', Item, raising=False)
    monkeypatch.setattr(musicpages.xbmc, 'PlayList', Queue, raising=False)
    monkeypatch.setattr(musicpages.xbmc, 'PLAYLIST_MUSIC', 0, raising=False)
    monkeypatch.setattr(musicpages.xbmc, 'Player', lambda: type('P', (), {'play': lambda self, queue: did.append('play')})(), raising=False)
    box.labels['Container(50).NumItems'] = '3'
    for place, (title, address) in enumerate((('One', 'a'), ('More', 'b'), ('Two', 'c'))):
        box.labels.update({'Container(50).ListItemAbsolute(%d).Title' % place: title,
                           'Container(50).ListItemAbsolute(%d).FilenameAndPath' % place: address})
    box.true.add('Container(50).ListItemAbsolute(1).IsFolder')
    musicpages.play(shuffle)
    assert did == ['clear', 'unshuffle', ('a', 'One'), ('c', 'Two')] + (['shuffle'] if shuffle else []) + ['play']
    assert box.props[musicpages.ASKED] == '1'


def test_play_on_an_empty_page_leaves_the_queue(box):
    musicpages.play()
    assert musicpages.ASKED not in box.props


# ----- what a song was started from -----

MIX = 'plugin://x/?action=playlist&id=5'


@pytest.fixture
def heard(box):
    found = []
    box.music.heard = found.append
    box.music.pages.names[MIX] = ('Mix', 'mix.jpg', '')
    box.true.add('Window.IsActive(music)')
    box.labels['Container.FolderPath'] = MIX
    return found


def test_the_playlist_a_song_was_picked_from_is_told(box, heard):
    play(box, 'One')
    box.labels['ListItem.Title'] = 'One'
    box.music.started(SONG)
    assert heard == [{'file': MIX, 'filetype': 'directory', 'label': 'Mix', 'art': {'thumb': 'mix.jpg'}}]
    box.music.tick()
    play(box, 'Two', '2')  # the queue moves on by itself
    box.music.started(SONG)
    assert len(heard) == 1


def test_an_album_is_told_with_its_artist_through_a_silent_hand_over(box, heard):
    album = MIX.replace('playlist', 'album')
    box.labels.update({'Container.FolderPath': album, 'Container(50).ListItemAbsolute(0).Icon': 'song.jpg'})
    box.music.pages.names[album] = ('Album', '', 'Band')
    box.props[musicpages.ASKED] = '1'
    play(box, 'One', '1', '/addons/x/silence.wav')
    box.music.started('/addons/x/silence.wav')
    assert heard == []
    box.true.discard('Window.IsActive(music)')
    play(box)
    box.music.started(SONG)
    assert [(one['label'], one['art']['thumb']) for one in heard] == [('Band - Album', 'song.jpg')]


def test_a_card_played_is_told_by_its_address(box, heard):
    box.true.discard('Window.IsActive(music)')
    box.props[musicpages.ASKED] = 'plugin://x/?action=station&id=7'
    play(box)
    box.music.started(SONG)
    assert heard == ['plugin://x/?action=station&id=7'] and box.opened == VIEW


@pytest.mark.parametrize('address', ['plugin://x/?action=search&q=playlist', 'plugin://x/?action=library&kind=playlists', ''])
def test_a_song_of_no_album_or_playlist_is_not(box, heard, address):
    box.labels['Container.FolderPath'] = address
    box.props[musicpages.ASKED] = '1'
    play(box)
    box.music.started(SONG)
    assert heard == []


# ----- the artist's picture -----

@pytest.mark.parametrize('shape', ['1920x480sr', '1920x960bb', '1080x1080bb', '1200x1200'])
def test_an_artist_s_picture_is_asked_for_as_high_as_the_screen(shape):
    server = 'https://is1-ssl.mzstatic.com/image/thumb/Music/v4/ab/cd/'
    wanted = server + 'x.jpg/1440x1080sr.jpg'
    assert music.artist_picture(server + 'x.jpg/%s.jpg' % shape, 'cover.jpg') == wanted
    assert music.artist_picture('image://%s/' % music.quote(server + 'x.jpg/%s.jpg' % shape, safe=''), '') == wanted


def test_any_other_is_left_as_it_is():
    for address in ('https://pictures.example/x.jpg/1920x480sr.jpg', '/music/band/fanart.jpg', ''):
        assert music.artist_picture(address, 'cover.jpg') == address
    assert music.artist_picture('cover.jpg', 'cover.jpg') == music.artist_picture('image://cover.jpg/', 'cover.jpg') == ''


def test_the_picture_goes_with_the_song(box):
    play(box)
    box.labels.update({'Player.Art(fanart)': 'band.jpg', 'MusicPlayer.Cover': 'c.jpg'})
    box.music.tick()
    assert box.props['music.artist'] == 'band.jpg'
    box.true.discard('Player.HasAudio')
    box.music.tick()
    assert box.props['music.artist'] == ''
