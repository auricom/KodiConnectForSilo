# -*- coding: utf-8 -*-
"""Logos without their empty margins: the cut (logos.py), its address and the relay's route to it."""
import builtins
import io
import time
from urllib.request import Request, urlopen

import pytest

from resources.lib.silokodi import logos, mapping, rows
from resources.lib.silokodi.syncdb import SyncDB
from test_relay_events import free_port, Client
from resources.lib.silokodi.relay import Relay

LOGO = 'http://127.0.0.1:57578/art/movie-1/clearlogo'


def picture(size, box=None, colour=(255, 255, 255, 255), form='PNG', faint=None):
    """A clear picture with a filled box (left, top, right, bottom), as a file's bytes."""
    Image = pytest.importorskip('PIL.Image')
    image = Image.new('RGBA', size, (0, 0, 0, 0))
    if faint:
        image.paste((255, 255, 255, 10), faint)
    if box:
        image.paste(colour, box)
    out = io.BytesIO()
    image.save(out, form)
    return out.getvalue()


def size_of(data):
    from PIL import Image
    return Image.open(io.BytesIO(data)).size


def test_a_logo_is_cut_to_its_lettering():
    assert size_of(logos.trimmed(picture((800, 310), (200, 100, 600, 180)))) == (400, 80)


def test_a_faint_tail_counts_as_margin():
    assert size_of(logos.trimmed(picture((800, 310), (200, 100, 600, 180), faint=(100, 50, 700, 250)))) == (400, 80)


def test_a_large_logo_comes_out_no_larger_than_it_is_drawn():
    width, height = size_of(logos.trimmed(picture((3000, 1000), (0, 300, 3000, 700))))
    assert width == 1800 and abs(height - 400 * 1800 / 3000.0) <= 1
    assert size_of(logos.trimmed(picture((1000, 1000), (100, 50, 900, 950)))) == (453, 510)


def test_a_large_logo_without_margins_is_made_smaller_too():
    """One of 2560x738 was kept whole, and loaded late."""
    assert size_of(logos.trimmed(picture((2560, 738), (0, 0, 2560, 738)))) == (1769, 510)
    assert logos.trimmed(picture(logos.LARGEST, (0, 0) + logos.LARGEST)) is None


@pytest.mark.parametrize('data', [
    lambda: picture((400, 100), (0, 0, 400, 100)),    # no margins
    lambda: picture((400, 100), (4, 1, 398, 100)),    # hardly any
    lambda: picture((400, 100)),                      # nothing to see
    lambda: b'<svg xmlns="http://www.w3.org/2000/svg"/>',
    lambda: b'',
    lambda: picture((400, 100), (50, 20, 90, 60))[:60],  # cut short
])
def test_a_logo_not_worth_cutting_or_unreadable_stays_as_it_is(data):
    assert logos.trimmed(data()) is None


def test_without_pillow_a_logo_stays_as_it_is(monkeypatch):
    data = picture((800, 310), (200, 100, 600, 180))
    real = builtins.__import__

    def missing(name, *args, **kwargs):
        if name.split('.')[0] == 'PIL':
            raise ImportError(name)
        return real(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', missing)
    assert logos.trimmed(data) is None


def test_only_silos_logo_gets_the_trimmed_address():
    wrapped = 'image://http%3a%2f%2f127.0.0.1%3a57578%2fart%2fbox_set%253A86%2fclearlogo/'  # as Kodi's JSON-RPC gives it
    assert mapping.trimmed_logo(wrapped) == mapping.art_url(57578, 'box_set:86', 'clearlogo') + '-trimmed'
    assert mapping.trimmed_logo(LOGO) == LOGO + '-trimmed'
    for other in ('', 'logo.png', 'https://images.example/logo.png', LOGO + '-trimmed',
                  LOGO.replace('clearlogo', 'fanart'), 'image://https%3a%2f%2fimages.example%2fclearlogo/'):
        assert mapping.trimmed_logo(other) == other


def test_a_card_has_the_trimmed_logo_an_episode_its_shows():
    movie = rows.card('movie', {'movieid': 3, 'title': 'Heat', 'art': {'clearlogo': LOGO}})
    assert movie['art.clearlogo'] == LOGO + '-trimmed' and movie['hero.title'] == ''
    episode = rows.card('episode', {'episodeid': 7, 'title': 'One', 'art': {'tvshow.clearlogo': LOGO}})
    assert episode['art.clearlogo'] == LOGO + '-trimmed'


def test_a_changed_logo_is_dropped_under_both_addresses():
    assert mapping.art_urls(57578, 'movie-1', 'clearlogo') == [LOGO, LOGO + '-trimmed']
    assert mapping.art_urls(57578, 'movie-1', 'poster') == ['http://127.0.0.1:57578/art/movie-1/poster']


class Picture(object):
    status_code = 200

    def __init__(self, data):
        self.content, self.closed = data, False
        self.headers = {'Content-Type': 'image/webp', 'Content-Length': str(len(data))}

    def iter_content(self, size):
        yield self.content

    def close(self):
        self.closed = True


@pytest.fixture
def relay(tmp_path):
    db = SyncDB(str(tmp_path))
    db.set_art('movie-1', {'clearlogo': '/api/v2/artwork/logo.webp?sig=a'})
    server = Relay(Client(), db, lambda content_id: None, play=None, command=None, port=free_port())
    server.sent = []

    class Session(object):
        data = b''

        def get(self, url, headers=None, stream=None, timeout=None):
            server.sent.append(Picture(self.data))
            return server.sent[-1]
    server.session = Session()
    server.start()
    yield server
    server.stop()


def ask(server, path, method='GET'):
    with urlopen(Request('http://127.0.0.1:%d%s' % (server.port, path), method=method), timeout=5) as response:
        return response.headers, response.read()


def test_the_relay_serves_the_logo_cut_and_the_plain_one_whole(relay):
    relay.session.data = data = picture((800, 310), (200, 100, 600, 180))
    headers, body = ask(relay, '/art/movie-1/clearlogo-trimmed')
    assert headers['Content-Type'] == 'image/png' and int(headers['Content-Length']) == len(body)
    assert size_of(body) == (400, 80)
    headers, body = ask(relay, '/art/movie-1/clearlogo')
    assert headers['Content-Type'] == 'image/webp' and body == data
    # The relay closes Silo's answer just after its own last byte, which is all this side waits for.
    end = time.time() + 5
    while time.time() < end and not all(picture_sent.closed for picture_sent in relay.sent):
        time.sleep(0.01)
    assert len(relay.sent) == 2 and all(picture_sent.closed for picture_sent in relay.sent)


def test_the_relay_serves_silos_own_file_when_there_is_nothing_to_cut(relay):
    relay.session.data = b'not a picture'
    headers, body = ask(relay, '/art/movie-1/clearlogo-trimmed')
    assert headers['Content-Type'] == 'image/webp' and body == b'not a picture'


def test_kodi_asking_whether_the_logo_changed_costs_no_cut(relay, monkeypatch):
    monkeypatch.setattr(logos, 'trimmed', lambda data: pytest.fail('cut for a HEAD'))
    relay.session.data = b'0123456789'
    headers, body = ask(relay, '/art/movie-1/clearlogo-trimmed', 'HEAD')
    assert headers['Content-Length'] == '10' and body == b''


def test_an_unknown_logo_is_404(relay):
    with pytest.raises(Exception) as raised:
        ask(relay, '/art/nothing/clearlogo-trimmed')
    assert '404' in str(raised.value)
