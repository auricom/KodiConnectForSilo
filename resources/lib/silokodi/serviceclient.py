# -*- coding: utf-8 -*-
"""Asking the add-on's service for something, over its loopback relay, from
the short-lived plugin, context and options processes. Kept free of
requests and of the plugin module so any of them can import it cheaply, and
of urllib.request too: with it come TLS, email and more, half of the time
the plugin took to load on a TV box."""
import json
import socket
import time
from urllib.parse import urlencode

from . import kodi


class working(object):
    """While someone waits for what they pressed OK for: a skin shows a ring once
    it has taken half a second (silokodi.working: when the wait began). Whoever
    set it clears it, unless another wait began since. keep: left on as it ends,
    for the service's player to clear once the picture comes (plugin.play). One
    left by a process Kodi ended goes after WORKING_MOST (service.tick)."""

    def __init__(self):
        self.keep, self.mine = False, ''

    def __enter__(self):
        self.mine = '%.3f' % time.time()
        kodi.set_property('working', self.mine)
        return self

    def __exit__(self, *_):
        if not self.keep and kodi.get_property('working') == self.mine:
            kodi.clear_property('working')
        return False


def relay_port():
    try:
        port = kodi.setting_int('relay_port')
    except Exception:
        port = 0
    if port:
        return port
    # The setting's own default is the same port: mapping (a bigger module)
    # loads only when it's missing.
    from .mapping import RELAY_PORT
    return RELAY_PORT


def fetch(port, target, timeout):
    """(status, body) of a GET from the relay. timeout: for each wait, as urlopen's."""
    with socket.create_connection(('127.0.0.1', port), timeout=timeout) as connection:
        # HTTP/1.0: the relay closes the connection after its answer.
        connection.sendall(('GET %s HTTP/1.0\r\nHost: 127.0.0.1:%d\r\n\r\n' % (target, port)).encode('ascii'))
        parts = []
        while True:
            part = connection.recv(65536)
            if not part:
                break
            parts.append(part)
    head, _, body = b''.join(parts).partition(b'\r\n\r\n')
    lines = head.decode('latin-1').split('\r\n')
    status = lines[0].split(' ')
    if len(status) < 2 or not status[1].isdigit():
        raise ValueError('no answer')
    for line in lines[1:]:
        name, _, value = line.partition(':')
        if name.lower() == 'content-length' and int(value) != len(body):
            raise ValueError('%d of %d bytes' % (len(body), int(value)))
    return int(status[1]), body


def ask_service(path, timeout=75, **query):
    # The service's key to its commands (relay.token).
    query['token'] = kodi.get_property('relay_token')
    try:
        status, body = fetch(relay_port(), '/%s?%s' % (path, urlencode(query)), timeout)
        token = kodi.get_property('relay_token') if status == 403 else query['token']
        if token != query['token']:
            # The service started between reading its key and asking: with the new one.
            query['token'] = token
            status, body = fetch(relay_port(), '/%s?%s' % (path, urlencode(query)), timeout)
        if status == 200:
            return json.loads(body.decode('utf-8'))
        # It answered but failed (an error inside it) or refused (a stale key):
        # it is running, so restarting Kodi isn't the cure.
        kodi.log_error('KodiConnectForSilo service answered %s' % status)
        return {'error': kodi.string(30287)}
    except socket.timeout as error:
        # It's running, and waiting for Silo (or another server) itself.
        kodi.log_error('KodiConnectForSilo service had no answer to %s after %s s: %s' % (path, timeout, error))
        return {'error': kodi.string(30353)}
    except Exception as error:
        kodi.log_error('KodiConnectForSilo service did not answer: %s' % error)
        return {'error': kodi.string(30120)}
