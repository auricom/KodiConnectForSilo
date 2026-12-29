# -*- coding: utf-8 -*-
"""Titles marked watched or unwatched in Kodi that Silo couldn't be told of.

A mark made while Silo was away was only noted in Kodi's log, and Kodi and
Silo disagreed about the title from then on: a sync compares Silo's state with
what Silo last said, not with Kodi's. Each is kept (in the add-on's database,
so a restart keeps it too) until Silo takes it."""
import threading
import time

import requests

from . import kodi
from .api import ApiError
from .relay import described  # a network error by its kind alone

KEPT = 'unsent_marks'  # {profile id: {content id: '1' watched or '0'}}
# Seconds after Silo couldn't be reached in which marks are only kept: a whole
# season marked at once asks once, not once an episode, each to its time-out.
AWAY_FOR = 60


def called(state):
    return 'watched' if state == '1' else 'unwatched'


class Marks(object):
    def __init__(self, client, db, profile, clock=time.monotonic):
        """profile: callable giving the Silo profile's id. Another profile's
        marks wait until it's the one watching again."""
        self.client = client
        self.db = db
        self.profile = profile
        self.clock = clock
        self.away_until = 0
        self._lock = threading.RLock()
        self._sending = None  # the kept title send() is telling Silo of

    def waiting(self):
        """{content id: state} for this profile."""
        return dict((self.db.meta(KEPT) or {}).get(self.profile() or '') or {})

    def _put(self, content_id, state):
        """Keep state for the title; None: nothing to send any more."""
        profile = self.profile()
        if not profile:
            return
        with self._lock:
            kept = self.db.meta(KEPT) or {}
            marks = kept.setdefault(profile, {})
            if marks.get(content_id) == state:
                return
            if state is None:
                del marks[content_id]
            else:
                marks[content_id] = state
            self.db.set_meta(KEPT, dict((p, m) for p, m in kept.items() if m))

    def mark(self, content_id, state):
        """The viewer's mark: told to Silo now, or kept for when it's back."""
        if self.clock() >= self.away_until and self._tell(content_id, state):
            return
        self._put(content_id, state)

    def same(self, content_id, state):
        """Kodi has the state Silo has: an earlier mark not sent yet was
        taken back (or, while it's on its way, is to be)."""
        with self._lock:
            self._put(content_id, state if self._sending == content_id else None)

    def _tell(self, content_id, state):
        """Tell Silo. Whether that's settled: taken, or turned down for good."""
        try:
            if state == '1':
                self.client.mark_watched(content_id)
            else:
                self.client.mark_unwatched(content_id)
        except (ApiError, requests.RequestException) as error:
            status = getattr(error, 'status', None)
            if status is None or status in (401, 503):
                self.away_until = self.clock() + AWAY_FOR  # nothing else gets through either
            lasting = status is not None and status < 500 and status not in (401, 408, 429)
            kodi.log_warning('Could not mark %s %s on Silo: %s%s' % (
                content_id, called(state), described(error), '' if lasting else ' (kept, to tell it later)'))
            if not lasting:
                return False
        else:
            self.away_until = 0
            self.db.set_state(content_id, state)
            kodi.log('Marked %s %s on Silo' % (content_id, called(state)))
        with self._lock:
            if self.waiting().get(content_id) == state:  # else the viewer changed it again meanwhile
                self._put(content_id, None)
        return True

    def send(self):
        """Tell Silo the marks it missed. Before anything reads Silo's own
        watch states, which would undo them in Kodi."""
        for content_id in self.waiting():
            self._sending = content_id
            try:
                while self.clock() >= self.away_until:
                    state = self.waiting().get(content_id)  # again if the viewer changed it on the way
                    if state is None or not self._tell(content_id, state):
                        break
            finally:
                self._sending = None
