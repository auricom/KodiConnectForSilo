# -*- coding: utf-8 -*-
"""The plugin loads quickly, and before it's needed (preload.py, serviceclient.py)."""
import socket
import subprocess
import sys
import threading

import pytest

from resources.lib.silokodi import keymap, plugin, preload, service, serviceclient
from resources.lib.silokodi.relay import Relay

from conftest import ROOT


def test_the_plugin_loads_without_the_heavy_modules():
    code = ('import sys; sys.path.insert(0, "tests"); import conftest; before = set(sys.modules)\n'
            'from resources.lib.silokodi import context, plugin, serviceclient, infotrail, pagerow\n'
            'print(" ".join(set(sys.modules) - before))')
    # Isolated from this one, whose modules are loaded; pytest itself brings some of them.
    stub = 'import sys, types; p = types.ModuleType("pytest"); p.fixture = lambda *a, **k: (a[0] if a and callable(a[0]) else (lambda f: f)); sys.modules["pytest"] = p\n'
    loaded = subprocess.check_output([sys.executable, '-c', stub + code], cwd=ROOT).decode().split()
    assert 'resources.lib.silokodi.plugin' in loaded
    assert not {'requests', 'urllib.request', 'http.client', 'ssl', 'email', 'tempfile', 'calendar'} & set(loaded)


def test_the_call_that_loads_it_does_nothing_else(monkeypatch):
    monkeypatch.setattr(plugin.xbmc, 'executebuiltin', lambda *a: pytest.fail('did something'))
    assert preload.CALL == 'RunPlugin(plugin://plugin.video.kodiconnectforsilo/?mode=ready)'
    assert plugin.run(['plugin://plugin.video.kodiconnectforsilo/', '-1', '?mode=ready', 'resume:false']) is None


@pytest.fixture
def calls(monkeypatch):
    calls = []
    monkeypatch.setattr(preload, '_called', {'at': None})
    monkeypatch.setattr(preload.xbmc, 'executebuiltin', calls.append)
    return calls


def test_resting_on_cards_loads_it_now_and_then(calls, monkeypatch):
    now = [5.0]
    monkeypatch.setattr(preload.time, 'monotonic', lambda: now[0])
    preload.soon()
    now[0] += preload.AGAIN - 1
    preload.soon()
    assert calls == [preload.CALL]
    now[0] += 1
    preload.soon()
    preload.load()  # another add-on was used: at once
    preload.soon()
    assert len(calls) == 3


@pytest.mark.parametrize('signed_in, skin, playing, loaded', [
    (True, keymap.SKIN, False, 1), (False, keymap.SKIN, False, 0), (True, 'skin.other', False, 0), (True, keymap.SKIN, True, 0)])
def test_it_is_loaded_soon_after_a_start(calls, monkeypatch, signed_in, skin, playing, loaded):
    class Reached(Exception):
        pass

    def stop():
        raise Reached()
    svc = service.Service.__new__(service.Service)
    svc.store = type('Store', (), {'signed_in': signed_in})()
    svc.playing, svc.sync_keymap = lambda: playing, stop
    monkeypatch.setattr(service.xbmc, 'getSkinDir', lambda: skin, raising=False)
    for ticks in (service.PRELOAD_AT, service.PRELOAD_AT + 10):
        with pytest.raises(Reached):
            svc.tick(ticks)
    assert len(calls) == loaded


# ----- asking the service, without urllib.request -----

@pytest.fixture
def ask(monkeypatch):
    """ask_service with the port it asks, its log and the relay's key."""
    ask = type('Ask', (), {'port': 0, 'log': [], 'token': 'key'})()
    ask.log = []
    monkeypatch.setattr(serviceclient, 'relay_port', lambda: ask.port)
    monkeypatch.setattr(serviceclient.kodi, 'get_property', lambda key: ask.token)
    monkeypatch.setattr(serviceclient.kodi, 'string', str)
    monkeypatch.setattr(serviceclient.kodi, 'log_error', ask.log.append)
    return ask


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


@pytest.fixture
def relay(ask):
    asked = []

    def command(name, query):
        asked.append((name, query))
        if name == 'broken':
            raise RuntimeError('no')
        return {'name': u'Amélie', 'long': 'x' * 300000}
    ask.port = free_port()
    server = Relay(None, None, None, play=None, command=command, port=ask.port)
    server.asked, server.token = asked, 'key'
    server.start()
    yield server
    server.stop()


def test_the_service_is_asked_and_answers(ask, relay):
    answer = serviceclient.ask_service('command/page', timeout=5, id=u'a b&c=é', page='1')
    assert answer == {'name': u'Amélie', 'long': 'x' * 300000}
    assert relay.asked == [('page', {'id': u'a b&c=é', 'page': '1'})] and not ask.log


def test_a_refusal_or_an_error_inside_it_isnt_a_service_that_is_away(ask, relay):
    assert serviceclient.ask_service('command/broken', timeout=5) == {'error': '30287'}
    ask.token = 'old'
    assert serviceclient.ask_service('command/page', timeout=5) == {'error': '30287'}
    assert ['500' in ask.log[0], '403' in ask.log[1]] == [True, True] and 'old' not in ''.join(ask.log)


@pytest.mark.parametrize('sent', [
    None, b'', b'nonsense', b'HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n{}', b'HTTP/1.1 200 OK\r\n\r\n{"a":'],
    ids=['nobody there', 'hung up', 'not http', 'cut short', 'half an answer'])
def test_no_proper_answer_is_a_service_that_is_away(ask, sent):
    ask.port = free_port()
    if sent is not None:
        server = socket.create_server(('127.0.0.1', ask.port))

        def answer():
            connection, _ = server.accept()
            connection.recv(65536)
            connection.sendall(sent)
            connection.close()
        thread = threading.Thread(target=answer)
        thread.start()
    assert serviceclient.ask_service('command/page', timeout=5) == {'error': '30120'} and len(ask.log) == 1
    if sent is not None:
        thread.join(5)
        server.close()


def test_a_service_that_takes_too_long_is_given_up_on(ask):
    server = socket.create_server(('127.0.0.1', 0))
    ask.port = server.getsockname()[1]
    assert serviceclient.ask_service('command/page', timeout=0.05) == {'error': '30120'}
    server.close()
