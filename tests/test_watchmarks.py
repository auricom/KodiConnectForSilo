# -*- coding: utf-8 -*-
"""Marks made in Kodi while Silo is away reach it once it's back."""
import pytest
import requests

from resources.lib.silokodi import service as service_module, watchmarks
from resources.lib.silokodi.api import ApiError, SignedOut
from resources.lib.silokodi.syncdb import SyncDB


class Silo(object):
    def __init__(self):
        self.away = None  # what a request raises
        self.told, self.asked = [], 0
        self.meanwhile = None

    def mark_watched(self, content_id):
        self._take(content_id, '1')

    def mark_unwatched(self, content_id):
        self._take(content_id, '0')

    def _take(self, content_id, state):
        self.asked += 1
        meanwhile, self.meanwhile = self.meanwhile, None
        if meanwhile:
            meanwhile()
        error = self.away(content_id) if callable(self.away) else self.away
        if error:
            raise error
        self.told.append((content_id, state))


class Rig(object):
    def __init__(self, folder):
        self.folder, self.silo, self.now, self.profile = folder, Silo(), 0, 'p1'
        self.open()

    def open(self):
        """The service as it starts."""
        self.db = SyncDB(self.folder)
        service = self.service = service_module.Service.__new__(service_module.Service)
        service.db, service.client, service.recently_played = self.db, self.silo, {}
        service.marks = watchmarks.Marks(self.silo, self.db, lambda: self.profile, clock=lambda: self.now)

    def viewer(self, number, watched):
        """Marked in Kodi."""
        self.service.kodi_updated({'item': {'type': 'episode', 'id': number}, 'playcount': 1 if watched else 0})

    def state(self, number):
        return self.db.get('episode-%d' % number)['state']


@pytest.fixture
def rig(tmp_path):
    made = Rig(str(tmp_path))
    for number in range(1, 6):
        made.db.put(content_id='episode-%d' % number, kind='episode', kodi_id=number, state='0')
    return made


GONE = requests.ConnectionError('no route')


def test_a_mark_silo_misses_is_sent_when_its_back(rig):
    rig.silo.away = GONE
    rig.viewer(1, True)
    assert rig.silo.told == [] and rig.state(1) == '0'
    rig.db.close()
    rig.silo.away = None
    rig.open()  # Kodi restarted meanwhile
    rig.service.marks.send()
    assert rig.silo.told == [('episode-1', '1')] and rig.state(1) == '1'
    rig.service.marks.send()
    assert len(rig.silo.told) == 1  # once


def test_a_season_marked_while_silo_is_away_asks_it_once(rig):
    rig.silo.away = GONE
    for number in range(1, 6):
        rig.viewer(number, True)
    assert rig.silo.asked == 1  # not a time-out for each
    rig.silo.away = None
    rig.now = watchmarks.AWAY_FOR
    rig.service.marks.send()
    assert sorted(rig.silo.told) == [('episode-%d' % n, '1') for n in range(1, 6)]


def test_a_mark_taken_back_before_silo_heard_isnt_sent(rig):
    rig.silo.away = GONE
    rig.viewer(1, True)
    rig.viewer(1, False)
    rig.silo.away, rig.now = None, watchmarks.AWAY_FOR
    rig.service.marks.send()
    assert rig.silo.told == [] and rig.service.marks.waiting() == {}


def test_a_mark_changed_as_its_sent_ends_as_the_viewer_left_it(rig):
    rig.silo.away = GONE
    rig.viewer(1, True)
    rig.silo.away, rig.now = None, watchmarks.AWAY_FOR
    rig.silo.meanwhile = lambda: rig.viewer(1, False)
    rig.service.marks.send()
    assert rig.silo.told == [('episode-1', '1'), ('episode-1', '0')]
    assert rig.state(1) == '0' and rig.service.marks.waiting() == {}


def test_only_a_passing_trouble_keeps_a_mark(rig):
    for error, kept in ((ApiError(500, 'internal_error', 'x'), True), (ApiError(503, 'dependency_unavailable', 'x'), True),
                        (SignedOut(401, 'signed_out', 'x'), True), (ApiError(429, 'rate_limited', 'x'), True),
                        (ApiError(404, 'not_found', 'x'), False), (ApiError(403, 'forbidden', 'x'), False)):
        rig.silo.away, rig.now = error, rig.now + watchmarks.AWAY_FOR
        rig.viewer(2, True)
        assert bool(rig.service.marks.waiting()) is kept, error
        rig.viewer(2, False)  # taken back
        assert rig.service.marks.waiting() == {}


def test_one_title_silo_fails_on_doesnt_hold_up_the_rest(rig):
    rig.silo.away = ApiError(500, 'internal_error', 'x')
    rig.viewer(1, True)
    rig.viewer(2, True)
    rig.silo.away = lambda content_id: ApiError(500, 'internal_error', 'x') if content_id == 'episode-1' else None
    rig.service.marks.send()
    assert rig.silo.told == [('episode-2', '1')] and rig.service.marks.waiting() == {'episode-1': '1'}


def test_a_profiles_marks_are_sent_as_that_profile(rig):
    rig.silo.away = GONE
    rig.viewer(1, True)
    rig.silo.away, rig.now, rig.profile = None, watchmarks.AWAY_FOR, 'p2'
    rig.service.marks.send()
    assert rig.silo.told == []
    rig.profile = 'p1'
    rig.service.marks.send()
    assert rig.silo.told == [('episode-1', '1')]


def test_silo_hears_the_marks_before_its_own_states_are_read(rig):
    rig.silo.away = GONE
    rig.viewer(1, True)
    rig.silo.away, rig.now = None, watchmarks.AWAY_FOR
    service = rig.service
    service.store = type('Store', (), {'signed_in': True})()
    service.playing = lambda: False
    read = []
    service.poll_progress = lambda: read.append(list(rig.silo.told))
    service.do('progress')  # every 2 minutes while Silo's live connection is down
    assert read == [[('episode-1', '1')]]
