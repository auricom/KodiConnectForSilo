# -*- coding: utf-8 -*-
"""A film with a scene during or after its credits: say so as they start.

TMDB marks such films with a keyword, which Silo keeps. Its catalog cards
and details don't carry keywords, but its catalog query takes one (Silo
0.24.0), so each sync asks for a library's films with either and keeps
which they are; playback then needs nothing from Silo.

Skyline draws the note itself (silokodi.credits_scene: during, after or
both); another skin shows it as a Kodi notice.
"""
import xbmc
import xbmcgui

from . import keymap, kodi, upnext

KEYWORDS = (('during', 'duringcreditsstinger'), ('after', 'aftercreditsstinger'))
META = 'credits_scenes:'  # + library id: {content id: during, after or both}
SETTING = 'credits_scene'
PROPERTY = 'credits_scene'
TEXTS = {'during': 30371, 'after': 30372, 'both': 30373}
SHOW_FOR = 10  # seconds

# Credits Silo hasn't marked: a file's last chapter is most often theirs. One
# in its last two minutes isn't (a logo, the end card), nor do credits start
# more than ten minutes before the end. With no chapters: five minutes before.
CHAPTER_LEAST, CHAPTER_MOST, NO_CHAPTERS = 120, 600, 300


def scenes(during, after):
    """{content id: 'during', 'after' or 'both'} from the films with each keyword."""
    during, after = set(during), set(after)
    return {content_id: 'both' if content_id in during & after else 'during' if content_id in during else 'after'
            for content_id in during | after}


def of_film(db, content_id):
    """The scene a playing title has: 'during', 'after' or 'both'; '' for none, or no film."""
    row = db.get(content_id)
    if not row or row['kind'] != 'movie':
        return ''
    return (db.meta(META + str(row['library_id'])) or {}).get(content_id, '')


def credits_from(version, item, found_markers):
    """When a film's end credits start, in the source's seconds: Silo's
    marker (the first, with a scene between two), else a guess from its
    chapters and length; None if even that isn't known."""
    version = version or {}
    total = float(version.get('duration_seconds') or 0) or upnext.length(version, item, found_markers)
    marked = [start for kind, start, _ in found_markers if kind == 'credits' and start > total / 2]
    if marked:
        return min(marked)
    if not total:
        return None
    starts = [float(chapter.get('start_seconds') or 0) for chapter in version.get('chapters') or []]
    last = max([start for start in starts if 0 < start <= total - CHAPTER_LEAST] or [total - NO_CHAPTERS])
    return max(0.0, last, total - CHAPTER_MOST)


class Note(object):
    """The note for what plays: ready as a film starts, shown once its credits do."""

    def __init__(self, later):
        self.later = later  # Service.later
        self.scene, self.start, self.showing = '', None, None

    def started(self, session, scene):
        self.clear()
        if scene and session.credits_from is not None and kodi.setting_bool(SETTING):
            self.scene, self.start = scene, max(0.0, session.credits_from - session.origin)
            kodi.log('%s has a scene in its credits (%s), from %d s' % (session.content_id, scene, self.start))

    def tick(self, seconds):
        if self.scene and seconds >= self.start:
            scene, self.scene = self.scene, ''  # once a play
            self.show(scene)

    def show(self, scene):
        if xbmc.getSkinDir() == keymap.SKIN:
            kodi.set_property(PROPERTY, scene)
            self.showing = self.later(SHOW_FOR, kodi.clear_property, PROPERTY)
        else:
            xbmcgui.Dialog().notification(xbmc.getInfoLabel('VideoPlayer.Title') or 'KodiConnectForSilo',
                                          kodi.string(TEXTS[scene]), kodi.addon().getAddonInfo('icon'),
                                          SHOW_FOR * 1000, False)

    def clear(self):
        """Playback ended, or something else starts: no note, nor one left on the screen."""
        self.scene, showing, self.showing = '', self.showing, None
        if showing:
            showing.cancel()
        kodi.clear_property(PROPERTY)
