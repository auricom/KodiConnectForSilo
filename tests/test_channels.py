# -*- coding: utf-8 -*-
import sqlite3

from resources.lib.silokodi import channels

CHANNELS = [{'channelid': 1, 'label': 'BBC News'}, {'channelid': 2, 'label': 'Sky Sports'},
            {'channelid': 3, 'label': 'Never watched'}, {'channelid': 4, 'label': 'Hidden', 'hidden': True},
            {'channelid': 5, 'label': 'Premier Sports'}]
WATCHED = {1: 1000, 2: 3000, 4: 4000, 5: 2000}


def test_recent_channels_are_newest_first_without_the_playing_one():
    assert [c['channelid'] for c in channels.recent(CHANNELS, WATCHED)] == [2, 5, 1]
    assert [c['channelid'] for c in channels.recent(CHANNELS, WATCHED, playing=2)] == [5, 1]


def test_a_removed_channel_comes_back_once_watched_again():
    removed = {'5': 2000}
    assert [c['channelid'] for c in channels.recent(CHANNELS, WATCHED, removed=removed)] == [2, 1]
    assert [c['channelid'] for c in channels.recent(CHANNELS, {**WATCHED, 5: 5000}, removed=removed)] == [5, 2, 1]


def test_last_watched_times_come_from_the_newest_tv_database(tmp_path, monkeypatch):
    for name, rows in (('TV9.db', [(1, 50)]), ('TV46.db', [(1, 1000), (2, 0), (5, 2000)])):
        db = sqlite3.connect(str(tmp_path / name))
        db.execute('CREATE TABLE channels (idChannel INTEGER, iLastWatched INTEGER)')
        db.executemany('INSERT INTO channels VALUES (?, ?)', rows)
        db.commit()
        db.close()
    monkeypatch.setattr(channels.kodi, 'database_dir', lambda: str(tmp_path))
    assert channels.last_watched() == {1: 1000, 5: 2000}


def _schedule():
    import datetime
    day = lambda d, h: datetime.datetime(2026, 10, d, h).timestamp()
    broadcasts = [{'broadcastid': 1, 'title': 'Late', 'start': day(27, 22), 'end': day(27, 23)},
                  {'broadcastid': 2, 'title': 'Breakfast', 'start': day(28, 7), 'end': day(28, 8)},
                  {'broadcastid': 3, 'title': 'Cricket', 'start': day(28, 8), 'end': day(28, 16)},
                  {'broadcastid': 4, 'title': 'Desk', 'start': day(28, 16), 'end': day(28, 19)},
                  {'broadcastid': 5, 'title': 'Football', 'start': day(28, 19), 'end': day(28, 22)},
                  {'broadcastid': 6, 'title': 'Old', 'start': day(10, 9), 'end': day(10, 10)},
                  {'broadcastid': 7, 'title': 'Tomorrow', 'start': day(29, 9), 'end': day(29, 10)}]
    return channels.schedule_rows(broadcasts, day(28, 20), archive=True), day


def test_guide_times_parse_without_strptime():
    import calendar
    import time
    from resources.lib.silokodi.channels import utc_seconds
    for stamp in ('2026-11-01 20:00:00', '2026-01-31 00:05:09'):
        assert utc_seconds(stamp) == calendar.timegm(time.strptime(stamp, '%Y-%m-%d %H:%M:%S'))


def test_a_preview_isnt_watching(tmp_path, monkeypatch):
    from resources.lib.silokodi import channels
    monkeypatch.setattr(channels.kodi, 'profile_dir', lambda: str(tmp_path))
    channels.note_preview(7, now=1000, kodi_watched={7: 500})
    channels.note_preview(8, now=1000, kodi_watched={})
    channels.note_preview(7, now=1100, kodi_watched={7: 1000})  # again: its time from before stays
    previews = channels.load_previews()
    assert channels.without_previews({7: 1100, 8: 1001, 9: 900}, previews) == {7: 500, 9: 900}
    # Kodi's time from before the preview (the file outlived a reset): Kodi's
    assert channels.without_previews({7: 900}, {'7': {'at': 1100, 'before': 500}}) == {7: 900}
    channels.note_watched(7)  # full screen
    assert channels.without_previews({7: 1100, 8: 1001}, channels.load_previews()) == {7: 1100}


def test_restart_offers_catch_up_programmes_to_their_end_and_the_one_just_ended_recent_first():
    from resources.lib.silokodi import plugin
    now = 1_800_000_000
    import time as _t
    def at(epoch):
        return _t.strftime('%Y-%m-%d %H:%M:%S', _t.gmtime(epoch))
    def channel(cid, number, archive, start, end, hidden=False):
        return {'channelid': cid, 'channelnumber': number, 'hasarchive': archive, 'hidden': hidden,
                'broadcastnow': {'title': 'P%d' % cid, 'starttime': at(start), 'endtime': at(end)}}
    found = [channel(1, 1, True, now - 1800, now + 1800),     # in
             channel(2, 2, False, now - 1800, now + 1800),    # no catch-up
             channel(3, 3, True, now - 60, now + 3600),       # only just begun: the one before instead
             channel(4, 4, True, now - 3000, now + 300),      # nearly over: still in
             channel(5, 5, True, now - 900, now + 1800),      # in, watched more recently
             channel(6, 6, True, now - 900, now + 1800),      # filler: left out
             channel(7, 7, True, now - 120, now + 3600)]      # just begun, a gap before it: left out
    found[5]['broadcastnow']['title'] = 'This is TNT Sports Ultimate'
    asked = []

    def earlier(chan, start):
        asked.append(chan['channelid'])
        if chan['channelid'] == 3:
            return {'title': 'Before', 'starttime': at(start - 3600), 'endtime': at(start)}
        return None
    picked = plugin.restart_choices(found, {5: 2000, 1: 1000}, now, earlier)
    assert [c['channelid'] for c, *_ in picked] == [5, 1, 3, 4]
    assert picked[2][1]['title'] == 'Before' and picked[2][2] == now - 60 - 3600
    assert sorted(asked) == [3, 7]  # only for programmes just begun


def test_previous_and_next_channel_go_by_number_and_wrap():
    from resources.lib.silokodi import channels
    found = [{'channelid': 3, 'channelnumber': 21}, {'channelid': 1, 'channelnumber': 1},
             {'channelid': 2, 'channelnumber': 2}, {'channelid': 4, 'channelnumber': 3, 'hidden': True}]
    assert channels.neighbour(found, 2, 1)['channelid'] == 3   # 2 -> 21 (3 is hidden)
    assert channels.neighbour(found, 2, -1)['channelid'] == 1
    assert channels.neighbour(found, 3, 1)['channelid'] == 1   # wraps round
    assert channels.neighbour(found, 1, -1)['channelid'] == 3
    assert channels.neighbour([{'channelid': 1, 'channelnumber': 1}], 1, 1) is None


def test_the_overlay_cards_name_the_previous_and_next_channels(monkeypatch):
    from resources.lib.silokodi import banner, kodi
    props = {}
    monkeypatch.setattr(kodi, 'set_property', lambda key, value: props.__setitem__(key, value))
    monkeypatch.setattr(kodi, 'get_property', lambda key: props.get(key, ''))  # Home's: written only when changed
    found = [{'channelid': 1, 'channelnumber': 1, 'label': 'Main Event', 'icon': 'me.png',
              'broadcastnow': {'title': 'NFL Bears @ Lions', 'thumbnail': 'nfl.jpg', 'genre': ['Live'],
                               'endtime': '2026-11-26 21:15:00'}},
             {'channelid': 2, 'channelnumber': 2, 'label': 'Premier League', 'icon': 'pl.png',
              'broadcastnow': {'title': 'Netbusters', 'endtime': '2026-11-26 21:30:00'}},
             {'channelid': 3, 'channelnumber': 21, 'label': 'TNT Sports 1', 'icon': 'tnt.png', 'broadcastnow': {}}]
    banner.publish_neighbours('Premier League', found, now=1795727400)  # 2026-11-26 21:10 UTC
    assert props['tv.chprev.name'] == 'Main Event' and props['tv.chprev.logo'] == 'me.png'
    assert props['tv.chprev.title'] == 'NFL Bears @ Lions' and props['tv.chprev.picture'] == 'nfl.jpg'
    assert props['tv.chprev.left'] and props['tv.chnext.name'] == 'TNT Sports 1' and not props.get('tv.chnext.title')
    banner.publish_neighbours('', found)
    assert props['tv.chprev.name'] == '' and props['tv.chnext.name'] == ''


def test_the_mini_guide_starts_on_the_playing_channel_and_wraps():
    from resources.lib.silokodi import channels
    found = [{'channelid': 3, 'channelnumber': 21}, {'channelid': 1, 'channelnumber': 1},
             {'channelid': 2, 'channelnumber': 2}, {'channelid': 4, 'channelnumber': 3, 'hidden': True},
             {'channelid': 5, 'channelnumber': 121}]
    assert [c['channelid'] for c in channels.from_playing(found, 3)] == [3, 5, 1, 2]
    assert [c['channelid'] for c in channels.from_playing(found, None)] == [1, 2, 3, 5]


def test_the_mini_guide_cards_start_on_the_playing_channel():
    from resources.lib.silokodi import plugin
    found = [{'channelid': 1, 'channelnumber': 1, 'label': 'Main Event', 'icon': 'me.png',
              'broadcastnow': {'title': 'Sky Sports FC', 'starttime': '2026-11-27 11:00:00', 'progresspercentage': 53.4,
                               'genre': ['Live']},
              'broadcastnext': {'title': 'Total Football', 'starttime': '2026-11-27 12:00:00'}},
             {'channelid': 2, 'channelnumber': 2, 'label': 'Premier League', 'icon': 'pl.png',
              'broadcastnow': {'title': 'Netbusters'}},
             {'channelid': 3, 'channelnumber': 21, 'label': 'TNT Sports 1', 'icon': 'tnt.png'}]
    cards = plugin.mini_cards(found, playing=2, uhd='|Main Event|')
    assert [c['name'] for c in cards] == ['Premier League', 'TNT Sports 1', 'Main Event']
    assert cards[0]['playing'] == '1' and cards[0]['quality'] == 'HD' and cards[1]['now'] == 'TNT Sports 1'
    me = cards[2]
    assert me['quality'] == 'UHD' and me['live'] == '1' and me['progress'] == '53'
    assert me['next'] == 'Total Football' and me['started'] and me['next_time'] and me['channelid'] == '1'


NOW = 1_790_000_000
HOUR = 3600


def _guide(monkeypatch, tmp_path, programmes):
    """Kodi's guide: {channel id: [(start, end)]}; the ids asked for."""
    import time
    asked = []
    stamp = lambda moment: time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(moment))

    def jsonrpc(method, **params):
        assert method == 'PVR.GetBroadcasts'
        asked.append(params['channelid'])
        return {'broadcasts': [{'title': 'x', 'starttime': stamp(start), 'endtime': stamp(end)}
                               for start, end in programmes.get(params['channelid'], [])]}
    monkeypatch.setattr(channels.kodi, 'jsonrpc', jsonrpc)
    monkeypatch.setattr(channels.kodi, 'profile_dir', lambda: str(tmp_path))
    monkeypatch.setattr(channels.kodi, 'log', lambda message: None)
    return asked


def _listed(*empty):
    """Ten channels, those in empty with nothing on."""
    return [dict({'channelid': n, 'label': 'Channel %d' % n}, **({} if n in empty else {'broadcastnow': {'title': 'On'}}))
            for n in range(1, 11)]


def test_a_channel_off_the_guide_leaves_the_recent_ones_until_watched_again(monkeypatch, tmp_path):
    over = [(NOW - 14 * HOUR, NOW - 2 * HOUR), (NOW - 2 * HOUR, NOW)]  # a lead-in, then its match: just over
    asked = _guide(monkeypatch, tmp_path, {3: over, 4: over + [(NOW + 5 * HOUR, NOW + 7 * HOUR)], 6: over})
    found, watched = _listed(3, 4, 5, 6), {1: NOW - 900, 3: NOW - 600, 4: NOW - 700, 5: NOW - 800, 6: 0}
    removed = channels.leave_off_guide(found, watched, now=NOW)
    # 4 has a match later, 5 never had a guide, 6 wasn't watched
    assert removed == {'3': NOW - 600} == channels.load_removed() and asked == [3, 4, 5]
    assert [c['channelid'] for c in channels.recent(found, watched, removed=removed)] == [4, 5, 1]
    channels.leave_off_guide(found, watched, now=NOW + 60)
    assert asked[3:] == [4, 5]  # removed already: not asked about again
    # On again without being watched: still out, as after Remove; watched: back.
    assert 3 not in [c['channelid'] for c in channels.recent(_listed(), watched, removed=channels.load_removed())]
    watched[3] = NOW + 9 * HOUR
    assert channels.recent(_listed(), watched, removed=channels.load_removed())[0]['channelid'] == 3


def test_the_channel_playing_stays_past_its_programmes_end(monkeypatch, tmp_path):
    asked = _guide(monkeypatch, tmp_path, {3: [(NOW - 2 * HOUR, NOW - 60)]})
    assert channels.leave_off_guide(_listed(3), {3: NOW}, playing=3, now=NOW) == {} and asked == []
    assert channels.leave_off_guide(_listed(3), {3: NOW}, now=NOW + 60) == {'3': NOW}


def test_a_guide_that_hasnt_loaded_removes_nothing(monkeypatch, tmp_path):
    over = {n: [(NOW - 2 * HOUR, NOW - HOUR)] for n in range(1, 11)}
    asked = _guide(monkeypatch, tmp_path, over)
    watched = {n: NOW - n for n in range(1, 11)}
    assert channels.leave_off_guide(_listed(*range(1, 11)), watched, now=NOW) == {}
    assert channels.leave_off_guide(_listed(*range(1, 6)), watched, now=NOW) == {}  # half of them
    assert channels.leave_off_guide([], {}, now=NOW) == {} and asked == []
    # Kodi's own times (its database couldn't be read) are dates: nothing to compare
    assert channels.leave_off_guide(_listed(3), {3: '2026-12-27 10:00:00'}, now=NOW) == {} and asked == []
    assert not (tmp_path / channels.REMOVED_FILE).exists()


def test_the_overlays_recent_channels_leave_it_out_too(monkeypatch, tmp_path):
    from resources.lib.silokodi import plugin
    _guide(monkeypatch, tmp_path, {3: [(NOW - 2 * HOUR, NOW - HOUR)]})
    monkeypatch.setattr(plugin, 'tv_channels', lambda: _listed(3))
    monkeypatch.setattr(plugin, 'playing_channel', lambda: 2)
    monkeypatch.setattr(channels, 'last_watched', lambda: {1: 1000, 2: 4000, 3: 3000})
    monkeypatch.setattr(plugin, 'channel_item', lambda base, channel: channel['channelid'])
    shown = []
    monkeypatch.setattr(plugin.xbmcplugin, 'addDirectoryItem', lambda handle, url, item, isFolder: shown.append(item),
                        raising=False)
    monkeypatch.setattr(plugin.xbmcplugin, 'endOfDirectory', lambda handle, cacheToDisc: None, raising=False)
    plugin.recent_channels('plugin://x', 1)
    assert shown == [1]
