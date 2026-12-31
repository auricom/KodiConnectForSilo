import os
import threading
import time
import types

import pytest
import requests

from resources.lib.silokodi import seekpreviews

SERVER = 'http://previews.example:8099'


class Reply(object):
    def __init__(self, status, content=b'', headers=None, answer=None):
        self.status_code, self.content, self.headers, self.answer = status, content, headers or {}, answer

    def json(self):
        return self.answer


class Server(object):
    """The preview server's side: the nearest picture (each 30 s) first, the right one once asked again."""

    def __init__(self):
        self.asked, self.opened, self.gone, self.status, self.closed = [], [], [], 200, False

    def post(self, url, json, timeout):
        self.opened.append((url, json['path'], json['at']))
        if self.status != 200:
            return Reply(self.status, answer={'error': 'not Matroska'})
        return Reply(200, answer={'id': 'film%d' % len(self.opened), 'duration': 6000})

    def get(self, url, timeout):
        at = int(url.rsplit('/', 1)[1][:-4])
        self.asked.append(at)
        if url.split('/')[4] in self.gone:
            return Reply(404)
        right = self.asked.count(at) > 1
        of = at if right else at // 30 * 30
        return Reply(200, b'jpeg %d' % of, {'X-At': '%.3f' % of, 'X-Exact': '1' if right else '0'})

    def delete(self, url, timeout):
        self.gone.append(url.rsplit('/', 1)[1])
        return Reply(204)

    def close(self):
        self.closed = True


@pytest.fixture
def kodi(monkeypatch):
    """Kodi's player as the labels give it, and the properties set."""
    state = types.SimpleNamespace(seeking=False, sought='', time='10:00', length='1:40:00', props={}, sets=[])

    def put(key, value):
        state.props[key] = value
        state.sets.append((key, value))
    monkeypatch.setattr(seekpreviews.xbmc, 'getCondVisibility', lambda condition: state.seeking)
    monkeypatch.setattr(seekpreviews.xbmc, 'getInfoLabel', lambda label: {
        'Player.SeekTime': state.sought, 'Player.Time': state.time, 'Player.Duration': state.length}[label])
    monkeypatch.setattr(seekpreviews.kodi, 'set_property', put)
    monkeypatch.setattr(seekpreviews.kodi, 'clear_property', lambda key: state.props.pop(key, None))
    monkeypatch.setattr(seekpreviews.cameras, 'server_address', lambda: 'http://previews.example:8098')
    for name, seconds in (('IDLE', .005), ('SEEKING', .005), ('ASK_AGAIN', .01), ('LEAVE', .05)):
        monkeypatch.setattr(seekpreviews, name, seconds)
    return state


@pytest.fixture
def title(kodi, tmp_path):
    made = seekpreviews.Title(SERVER, '/library/A film.mkv', 600.0, lambda seconds: seconds, str(tmp_path / 'seek'))
    made.session = Server()
    yield made
    made.end()


def until(right):
    end = time.time() + 5
    while time.time() < end:
        if right():
            return True
        time.sleep(.005)
    return False


def follow(title):
    thread = threading.Thread(target=title.follow)
    thread.daemon = True
    thread.start()
    return thread


def shown(kodi):
    path = kodi.props.get('seek.picture')
    return open(path, 'rb').read() if path else None


def test_where_the_server_is(monkeypatch):
    for cameras, previews in (('http://192.0.2.7:8098', 'http://192.0.2.7:8099'), ('', ''),
                              ('http://[2001:db8::7]:8098', 'http://[2001:db8::7]:8099')):
        monkeypatch.setattr(seekpreviews.cameras, 'server_address', lambda: cameras)
        assert seekpreviews.server_address() == previews


def test_the_nearest_picture_then_the_right_one(kodi, title):
    thread = follow(title)
    assert until(lambda: title.film)
    assert title.session.opened == [(SERVER + '/films', '/library/A film.mkv', 600.0)]
    kodi.seeking, kodi.sought = True, '50:10'
    assert until(lambda: shown(kodi) == b'jpeg 3010')
    pictures = [os.path.basename(value) for key, value in kodi.sets if key == 'seek.picture']
    assert pictures == ['film1-3000.000.jpg', 'film1-3010.000.jpg']
    assert kodi.props['seek.at'] == '20'  # half way
    time.sleep(.05)
    assert title.session.asked == [3010, 3010]  # the right one shows: not asked for again
    title.end()
    thread.join(5)
    assert not kodi.props and title.session.gone == ['film1'] and title.session.closed
    assert os.listdir(title.folder) == []


def test_it_stays_while_the_seek_lands_then_goes(kodi, title):
    """Kodi gives the time played as the time sought until the seek lands; after it, the picture has a moment to fade."""
    follow(title)
    kodi.seeking, kodi.sought = True, '20:00'
    assert until(lambda: shown(kodi) == b'jpeg 1200')
    kodi.sought = '10:00'
    time.sleep(.05)
    assert shown(kodi) == b'jpeg 1200' and set(title.session.asked) == {1200}
    kodi.seeking = False
    assert shown(kodi) == b'jpeg 1200'
    assert until(lambda: 'seek.picture' not in kodi.props)


def test_no_picture_for_the_place_it_plays(kodi, title):
    follow(title)
    assert until(lambda: title.film)
    kodi.seeking, kodi.sought = True, '10:00'
    time.sleep(.05)
    assert title.session.asked == []


def test_a_converted_stream_starts_later_than_its_title(kodi, title):
    title.position = lambda seconds: seconds + 900
    follow(title)
    kodi.seeking, kodi.sought = True, '20:00'
    assert until(lambda: shown(kodi) == b'jpeg 2100')


def test_a_file_it_cannot_take_pictures_from(kodi, title):
    title.session.status = 422
    follow(title)
    kodi.seeking, kodi.sought = True, '20:00'
    time.sleep(.08)
    assert len(title.session.opened) == 1 and not kodi.props


def test_a_server_that_does_not_answer(kodi, title, monkeypatch):
    """Nothing shows, playback isn't troubled, and it isn't asked again at every look."""
    asked = []

    def away(*args, **kwargs):
        asked.append(1)
        raise requests.ConnectionError('away')
    title.session.post = away
    follow(title)
    kodi.seeking, kodi.sought = True, '20:00'
    time.sleep(.08)
    assert len(asked) == 1 and not kodi.props
    title.session.post = lambda *a, **k: Reply(200, answer={'id': 'film9'})
    title.tried -= seekpreviews.TRY_AGAIN
    assert until(lambda: shown(kodi) == b'jpeg 1200')


def test_a_server_started_again(kodi, title):
    """It has forgotten the title: it's named again."""
    follow(title)
    assert until(lambda: title.film)
    title.session.gone.append('film1')
    title.tried -= seekpreviews.TRY_AGAIN
    kodi.seeking, kodi.sought = True, '20:00'
    assert until(lambda: shown(kodi) == b'jpeg 1200')
    assert title.film == 'film2'


def test_only_for_a_silo_title_whose_file_is_known(kodi, monkeypatch, tmp_path):
    (tmp_path / 'left.jpg').write_bytes(b'old')
    monkeypatch.setattr(seekpreviews.xbmcvfs, 'translatePath', lambda path: str(tmp_path))
    started = []
    monkeypatch.setattr(seekpreviews.kodi, 'background', lambda name, target: started.append(target.__self__))
    previews = seekpreviews.SeekPreviews()
    assert os.listdir(str(tmp_path)) == []  # what a last run left
    session = types.SimpleNamespace(file_path='', source_position=lambda seconds: seconds + 5)
    previews.started(session, 7)
    assert not started
    session.file_path = '/library/A film.mkv'
    previews.started(session, 7)
    assert [(t.server, t.path, t.start_at) for t in started] == [(SERVER, '/library/A film.mkv', 12)]
    previews.started(session, 7)  # the next title: the first is over
    assert started[0].over.is_set() and not started[1].over.is_set()
    previews.stop()
    assert started[1].over.is_set()
    monkeypatch.setattr(seekpreviews.cameras, 'server_address', lambda: '')
    previews.started(session, 7)
    assert len(started) == 2
