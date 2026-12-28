# -*- coding: utf-8 -*-
"""Tell Up Next (service.upnext) about a Silo episode or film as it starts.

Up Next's add-on interface (upnext_data) takes the current and next episode,
how to play the next one, when the credits start (notification_offset), and
the intro and recap ranges to offer a Skip button for (skip_segments). The
next episode is played back here as a Kodi library item, so its resume point
and watched state stay linked. For a film in a set only the film and its
credits are sent: Up Next finds the set's next film in Kodi's library itself.
"""
import base64
import json

ADDON_ID = 'plugin.video.kodiconnectforsilo'
SENDER = ADDON_ID + '.SIGNAL'
PLAY_ACTION = ADDON_ID + '_play_action'
# What Up Next shows in its popup.
EPISODE_PROPERTIES = ['art', 'dateadded', 'episode', 'file', 'firstaired', 'lastplayed', 'playcount', 'plot',
                      'rating', 'resume', 'runtime', 'season', 'showtitle', 'streamdetails', 'title', 'tvshowid',
                      'writer']
# What Up Next needs to find the next film in a set.
MOVIE_PROPERTIES = ['set', 'setid', 'title']
MARKER_KINDS = ('intro', 'recap', 'credits', 'preview')


# An intro this far into a file is the title sequence played over the end
# (House of the Dragon's third season): the credits, when none follow it.
LATE_INTRO = 0.85


def markers(version, item=None):
    """[(kind, start, end)] in source seconds, from a file version's
    marker_segments, or the older single intro/recap/credits fields; a late
    intro with no credits after it counts as the credits (late_intro_as_credits)."""
    found = []
    for segment in (version or {}).get('marker_segments') or []:
        if segment.get('kind') in MARKER_KINDS and segment.get('end_seconds') is not None:
            found.append((segment['kind'], float(segment.get('start_seconds') or 0), float(segment['end_seconds'])))
    if not found:
        for source in (version or {}, item or {}):
            for kind in MARKER_KINDS:
                marker = source.get(kind) or {}
                if marker.get('end') is not None and not any(m[0] == kind for m in found):
                    found.append((kind, float(marker.get('start') or 0), float(marker['end'])))
    return late_intro_as_credits(sorted(found, key=lambda marker: marker[1]), length(version, item, found))


def length(version, item, found):
    """The file's length in seconds, as best known: Silo's figures, its
    runtime (minutes), or at least where its last marker ends."""
    version, item = version or {}, item or {}
    return max([float(version.get('duration_seconds') or 0), float(item.get('duration_seconds') or 0),
                float(item.get('runtime') or 0) * 60] + [end for _, _, end in found])


def late_intro_as_credits(found, total):
    """An intro in the last part of a file with no credits marker after it is
    the title sequence over the end titles: the credits, so Up Next opens
    there and there's no Skip intro over them."""
    if not total:
        return found
    out = []
    for kind, start, end in found:
        late = kind == 'intro' and start >= LATE_INTRO * total
        if late and not any(k == 'credits' and s >= start for k, s, _ in found):
            kind = 'credits'
        out.append((kind, start, end))
    return out


def next_episode(episodes, current):
    """The episode after `current` in season order. Specials only follow specials."""
    key = (current.get('season'), current.get('episode'))
    candidates = [e for e in episodes if (e.get('season'), e.get('episode')) > key
                  and (e.get('season') or key[0] == 0)]
    return min(candidates, key=lambda e: (e.get('season'), e.get('episode'))) if candidates else None


def player_episodes(current, following, episodes):
    """A skin player's Episodes and Next Episode buttons (silokodi.playing.*):
    the season's library folder, the playing episode's place in it (from 0),
    and the next episode's file and "S2 E5 · Title"."""
    season = current.get('season')
    numbers = sorted(e.get('episode') for e in episodes if e.get('season') == season)
    props = {'season_path': 'videodb://tvshows/titles/%s/%s/' % (current.get('tvshowid'), season),
             'episode_index': str(numbers.index(current.get('episode'))) if current.get('episode') in numbers else '0',
             'next': '', 'next_label': ''}
    if following:
        props['next'] = following.get('file') or ''
        props['next_label'] = 'S%s E%s%s' % (following.get('season'), following.get('episode'),
                                             ' · ' + following['title'] if following.get('title') else '')
    return props


def credits_start(found_markers, origin=0.0):
    """When the (last) credits start, in whole seconds of the player's timeline; None without a marker."""
    credits = [m for m in found_markers if m[0] == 'credits']
    return int(max(0.0, credits[-1][1] - origin)) if credits else None


def film_payload(film, found_markers, origin=0.0):
    """upnext_data for a film in a set: the film and when its credits start.
    None when there's nothing to add to what Up Next finds out itself: no set,
    or no credits marker. It carries no next_episode, so an Up Next without
    film sets shows nothing."""
    credits = credits_start(found_markers, origin)
    if (film.get('setid') or 0) < 1 or not credits:
        return None
    current = {key: film.get(key) for key in ['movieid'] + MOVIE_PROPERTIES}
    return {'current_movie': current, 'notification_offset': credits}


def payload(current, following, found_markers, origin=0.0):
    """upnext_data for the current episode (following may be None). Marker times are converted from
    the source file's timeline to the player's (they differ only when Silo
    converts a stream that starts part-way in)."""
    data = {'current_episode': current}
    if following:
        # Without one (the last episode in the library) Up Next still offers
        # Skip, and shows no popup.
        data['next_episode'] = following
        data['play_info'] = {'episodeid': following['episodeid']}
    to_player = lambda seconds: max(0.0, seconds - origin)
    credits = credits_start(found_markers, origin)
    if credits is not None:
        data['notification_offset'] = credits
    segments = [{'kind': kind, 'start': to_player(start), 'end': to_player(end)}
                for kind, start, end in found_markers if kind in ('intro', 'recap') and end > origin]
    if segments:
        data['skip_segments'] = segments
    return data


def marker_ranges(found_markers, total, origin=0.0):
    """Each marker kind's ranges as a skin's ranges control reads them:
    'start,end[,start,end...]' in percent of the player's timeline."""
    ranges = {}
    if total <= 0:
        return ranges
    for kind, start, end in found_markers:
        start, end = max(0.0, start - origin), min(total, end - origin)
        if end > start:
            ranges.setdefault(kind, []).append('%.2f,%.2f' % (start * 100 / total, end * 100 / total))
    return {kind: ','.join(parts) for kind, parts in ranges.items()}


def encode(data):
    """The NotifyAll data Up Next decodes: a one-element list of base64 JSON."""
    return [base64.b64encode(json.dumps(data).encode('utf-8')).decode('ascii')]


def decode(data):
    """Up Next's play_action payload (same encoding) back to a dict."""
    try:
        return json.loads(base64.b64decode(json.loads(data)[0]))
    except (ValueError, TypeError, IndexError):
        return None
