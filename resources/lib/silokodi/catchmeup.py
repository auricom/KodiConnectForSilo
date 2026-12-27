# -*- coding: utf-8 -*-
"""Catch me up: a match joined late. Its goals so far play one after another,
then the channel you were on again, live. The options panel (Menu on a match
under way) offers it while the IPTV playlist server can cut the goals from a
channel's catch-up (its /catchmeup.json).

    {"title", "state", "soon" (goals too new to cut yet), "goals": [{"at"
     (ESPN's time), "minute", "text" (the scorer), "score" (after it), "url",
     "status" (new, cutting, ready or failed)}], "error" (busy: no
     connection free)}

The live picture stays on until the first is cut; the rest are cut while it
plays (a goal's address waits for its clip). They're Kodi's queue, as Goals in
a row's (highlights.py), and end the same way: the last over, the service's
Player puts REEL_BACK's channel on, live. That's the channel you were watching
the match on, not the one the goals came from: one keeping no catch-up has its
goals cut from another's.

Skyline's window 1177 is over the goals: a line for each (silokodi.cmu.*: title
"Catching you up · goal 2 of 3", line "41' Murphy  ·  1 – 1", n, count, last),
shown for its first seconds (show). It holds the keys: OK or Back live now,
Right the next goal (press())."""
import json
import time

from . import kodi

TIMEOUT = 5  # s for the server
OFFER_TIMEOUT = 2.5  # ... while the options panel waits to open
WINDOW = 1177  # Skyline's
PATH = '/catchmeup/'  # in a clip's address
FIRST_WAIT = 45  # s the first goal may take to be cut (about 12)
GETTING_SHOWN = 15000  # ms the notice of that stays, unless the goal starts sooner
SHOWN = 12  # s a goal's line stays: gone before the goal, 20 s in
LAST_LOOK = 20  # s into the last goal's clip (45 s) the server is asked for one scored since
SAME_GOAL = 30  # s ESPN may put a goal's time right by: no other is scored this soon after it
STATE = 'cmu.state'  # the goals playing: {'event', 'server', 'title', 'goals': [...]}
STARTING = 'cmu.starting'  # the one being started: a later one takes over
LABEL, GETTING, CATCHING, NONE_YET, NO_ROOM, FAILED, ONE_GOAL, GOALS = 30341, 30342, 30343, 30344, 30345, 30346, 30347, 30348


def ask(server, event_id, after=0, look=False, timeout=TIMEOUT):
    """The server's answer for a match (look: only how its goals are getting on;
    else it starts cutting them), or None (no answer, or an older server)."""
    import requests
    params = {'event': event_id}
    if after:
        params['after'] = int(after)
    if look:
        params['look'] = 1
    try:
        reply = requests.get(server + '/catchmeup.json', params=params, timeout=timeout)
        reply.raise_for_status()
        answer = reply.json()
    except (requests.RequestException, ValueError) as error:
        kodi.log_warning('Catch me up: no answer from the playlist server: %s' % error)
        return None
    if not isinstance(answer, dict):
        return None
    answer['goals'] = [g for g in answer.get('goals') or [] if isinstance(g, dict) and g.get('url') and g.get('at')]
    return answer


def offered(event_id, server=None):
    """How many goals of the match it can play now: 0 hides the action."""
    from . import multiview
    server = multiview.server_address() if server is None else server
    answer = ask(server, event_id, look=True, timeout=OFFER_TIMEOUT) if server and event_id else None
    return len(answer['goals']) if answer else 0


def goals_text(count):
    return kodi.string(ONE_GOAL) if count == 1 else kodi.string(GOALS) % count


def back_channel(channel_id, found):
    """The channel to go back to live: the one playing if it shows the match
    (found: its moments), else the one the panel was opened on (channel_id)."""
    from . import moments, tvrows
    playing = tvrows.playing_channel()
    if playing is None or playing == channel_id:
        return channel_id
    details = (kodi.jsonrpc('PVR.GetChannelDetails', channelid=playing, properties=['broadcastnow'])
               or {}).get('channeldetails') or {}
    return playing if moments.shows_match(details.get('broadcastnow') or {}, found) else channel_id


def start(event_id, back, server=None):
    """Cut the match's goals so far and play them, then the channel back (its
    id) live. Whether they play; what's on stays on until they do."""
    import xbmc
    from . import highlights, moments, multiview
    server = multiview.server_address() if server is None else server
    answer = ask(server, event_id) if server else None
    if not answer or not answer['goals']:
        kodi.notify(kodi.string(NONE_YET if answer and not answer.get('error') else FAILED))
        return False
    mine = '%.3f' % time.time()
    kodi.set_property(STARTING, mine)
    before = xbmc.getInfoLabel('Player.FilenameAndPath')
    latest = [answer]

    def cut(fresh=True):
        if fresh:
            latest[0] = ask(server, event_id, look=True) or latest[0]
        first = next((g for g in latest[0]['goals'] if g.get('status') != 'failed'), None)
        return not first or first.get('status') == 'ready' or bool(latest[0].get('error')) \
            or kodi.get_property(STARTING) != mine
    waited = not cut(fresh=False)
    came = True
    if waited:  # one cut already plays at once: nothing to say
        kodi.notify(kodi.string(GETTING), kodi.string(LABEL), GETTING_SHOWN)
        came = moments.wait(FIRST_WAIT, cut)
    if kodi.get_property(STARTING) != mine:
        return False  # asked for again since
    kodi.clear_property(STARTING)
    goals = [g for g in latest[0]['goals'] if g.get('status') != 'failed']
    if not came or not goals or goals[0].get('status') != 'ready':
        kodi.notify(kodi.string(NO_ROOM if latest[0].get('error') == 'busy' else FAILED))
        return False
    playing = xbmc.getInfoLabel('Player.FilenameAndPath')
    if playing and playing != before and not playing.startswith('pvr://channels/'):
        kodi.log('Catch me up: something else started: left alone')
        return False
    title = answer.get('title') or ''
    kodi.set_property(STATE, json.dumps({'event': str(event_id), 'server': server, 'title': title, 'goals': goals}))
    if waited:
        xbmc.executebuiltin('Dialog.Close(notification)')  # the goal's own line is next
    return highlights.play_clips(server, event_id, [{'event': event_id, 'title': title}],
                                 list(enumerate(goals, 1)), len(goals), back)


# ----- while they play -----

def is_clip(path):
    return PATH in (path or '')


def state():
    """The goals playing (STATE), or None."""
    try:
        return json.loads(kodi.get_property(STATE) or 'null')
    except ValueError:
        return None


def place(found, path):
    """Which of the goals an address is: 1 for the first, 0 for none."""
    return next((n for n, goal in enumerate(found['goals'], 1) if (path or '').split('?')[0].endswith(goal['url'])), 0)


def publish(found, n):
    """The line for goal n, for Skyline's window."""
    goal, count = found['goals'][n - 1], len(found['goals'])
    kodi.set_property('cmu.title', kodi.string(CATCHING) % (n, count))
    kodi.set_property('cmu.line', '  ·  '.join(part for part in (
        ('%s %s' % (goal.get('minute') or '', goal.get('text') or '')).strip(),
        (goal.get('score') or '').replace('-', ' – ')) if part))
    kodi.set_property('cmu.n', str(n))
    kodi.set_property('cmu.count', str(count))
    kodi.set_property('cmu.last', '1' if n == count else '')


def started(path, later):
    """Something started playing (path): a goal's line, and after the last one's
    first seconds a look for a goal scored since (later: the service's timer).
    Anything else: over."""
    import xbmc
    found = state()
    if not found:
        return
    n = place(found, path) if is_clip(path) else 0
    if not n:
        return clear()
    publish(found, n)
    kodi.set_property('cmu.show', '1')
    later(SHOWN, hide, n)
    if n == len(found['goals']):
        later(LAST_LOOK, look_again, found['goals'][-1]['at'])
    if not xbmc.getCondVisibility('Window.IsVisible(%d)' % WINDOW):
        xbmc.executebuiltin('ActivateWindow(%d)' % WINDOW)


def hide(n):
    """Goal n's line has been read."""
    if kodi.get_property('cmu.n') == str(n):
        kodi.clear_property('cmu.show')


def look_again(at):
    """Before going live: any goal scored since the last one playing (at) joins the queue."""
    import xbmc
    from . import highlights
    found = state()
    if not found or found['goals'][-1]['at'] != at:
        return
    more = [g for g in (ask(found['server'], found['event'], after=at + SAME_GOAL) or {}).get('goals') or [] if g.get('status') != 'failed']
    now = state()
    queue = highlights.reel_queue()
    if not more or not now or now['goals'][-1]['at'] != at or queue is None:
        return
    first, count = len(now['goals']) + 1, len(now['goals']) + len(more)
    for n, goal in enumerate(more, first):
        queue.add(*highlights.clip_item(now['server'], now['title'], n, count, goal))
    now['goals'] += more
    kodi.set_property(STATE, json.dumps(now))
    kodi.log('Catch me up: %d more scored since' % len(more))
    n = place(now, xbmc.getInfoLabel('Player.FilenameAndPath'))
    if n:
        publish(now, n)


def loading():
    """Whether the next goal is still being cut: nothing plays, but Kodi has a
    place in the queue (it gives its place up when the last ends)."""
    from . import highlights
    queue = highlights.reel_queue() if state() else None
    return queue is not None and queue.getposition() >= 0


def clear():
    """Over: the line and the window go."""
    import xbmc
    if not kodi.get_property(STATE):
        return
    for key in (STATE, 'cmu.title', 'cmu.line', 'cmu.n', 'cmu.count', 'cmu.last', 'cmu.show'):
        kodi.clear_property(key)
    xbmc.executebuiltin('Dialog.Close(%d)' % WINDOW)


def press(key):
    """Skyline's window: next (Right) plays the next goal, live after the last;
    live (OK, Back) the channel now."""
    import xbmc
    from . import highlights, moments
    n, count = kodi.get_property('cmu.n'), kodi.get_property('cmu.count')
    if key == 'next' and n.isdigit() and count.isdigit() and int(n) < int(count):
        xbmc.executebuiltin('PlayerControl(Next)')
        return
    back = kodi.get_property(highlights.REEL_BACK)
    kodi.clear_property(highlights.REEL_BACK)  # the service's Player mustn't go back too
    clear()
    if back:
        moments.play_live(back)
