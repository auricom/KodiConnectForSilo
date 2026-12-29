# -*- coding: utf-8 -*-
"""Descriptions that end: Kodi cuts a text at its box's last line with nothing to say so."""
from resources.lib.silokodi import kodi, mapping, options, rows
from tests.test_fix_tvrows import live_tv

LONG = 'A retired teacher takes a job on a night train and finds that every passenger is going to the same small town. ' * 3


def ends_within(text, limit):
    return text.endswith('…') and len(text) <= limit + 1 and LONG.startswith(text[:-1])


def test_a_long_text_ends_at_a_word_and_a_short_one_is_left_alone():
    assert mapping.shortened('one two three', 9) == 'one two…'
    assert mapping.shortened('One.\n\nTwo.', 50) == 'One. Two.'  # as one paragraph
    assert mapping.shortened(None, 50) == mapping.shortened('', 50) == ''


def test_cards_plots_end_on_the_pages_that_show_them(tmp_path):
    card = {'type': 'request', 'label': 'Night Train', 'plot': LONG}
    for page in ('requests', 'tv', 'recents'):
        assert ends_within(rows.row_properties(1, [card], page)['silo.%s.1.1.plot' % page], rows.PLOT_LIMIT)
    assert rows.row_properties(1, [card], 'home')['silo.home.1.1.plot'] == LONG  # no page shows it: the card's menu does
    assert card['plot'] == LONG
    path = rows.file_row_properties(5, [card, card], 'requests', str(tmp_path))['silo.requests.5.file']
    with open(path, encoding='utf-8') as handle:
        plots = [line.split('=', 1)[1] for line in handle.read().splitlines() if line.startswith('#KODIPROP:home.plot=')]
    assert len(plots) == 2 and all(ends_within(plot, rows.PLOT_LIMIT) for plot in plots)


def test_the_side_panels_plot_ends_and_the_last_cards_goes(monkeypatch):
    shown = {}
    monkeypatch.setattr(kodi, 'set_property', shown.__setitem__)
    monkeypatch.setattr(options, 'home_tint', lambda: '')
    options.publish({'title': 'Night Train', 'plot': LONG}, [])
    assert ends_within(shown['opt.plot'], options.PLOT_LIMIT)
    options.publish({'title': 'Another'}, [])
    assert shown['opt.plot'] == ''


def test_the_playing_programmes_plot_ends_and_follows_the_next_episode(monkeypatch):
    service, _, labels, home = live_tv(monkeypatch)
    labels['VideoPlayer.Plot'] = LONG
    service.publish_tv_title()
    assert ends_within(home.values['tv.playing_plot'], rows.PLOT_LIMIT)
    labels['VideoPlayer.Plot'] = 'The next one.'  # another episode: the same title and channel
    service.publish_tv_title()
    assert home.values['tv.playing_plot'] == 'The next one.'
    monkeypatch.setattr('resources.lib.silokodi.service.xbmc.getCondVisibility', lambda condition: False)
    service.publish_tv_title()
    assert home.values['tv.playing_plot'] == ''
