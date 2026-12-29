from resources.lib.silokodi import jump

TITLES = ['1917', '2001', 'Alien', 'Amélie', 'Brazil', 'Élite', 'Heat', 'Heat', 'Zodiac']
LETTERS = [title[0] for title in TITLES]


def first(letter, start=0):
    return jump.first_from(letter, len(LETTERS), LETTERS.__getitem__, start)


def test_a_letter_finds_its_first_title_or_the_next_one():
    assert first('#') == 0
    assert first('A') == 2
    assert first('B') == 4
    assert first('C') == 5      # no C: the next letter, E
    assert first('E') == 5      # Élite counts as E
    assert first('H') == 6
    assert first('Z') == 8


def test_a_list_from_z_to_a():
    letters = LETTERS[::-1]     # Z H H E B A A 2 1

    def at(letter):
        return jump.first_from(letter, len(letters), letters.__getitem__)
    assert [at(letter) for letter in 'ZHEBA'] == [0, 1, 3, 4, 5]
    assert at('C') == 4         # no C: the next letter down, B
    assert at('#') == 7         # the first one before A
    assert jump.first_from('#', 2, ['B', 'A'].__getitem__) == 1


def test_a_list_of_one_letter_and_of_one_title():
    assert jump.first_from('C', 3, ['C', 'C', 'C'].__getitem__) == 0
    assert jump.first_from('Z', 3, ['C', 'C', 'C'].__getitem__) == 2
    assert jump.first_from('A', 1, ['C'].__getitem__) == 0


def test_past_the_last_title_and_after_kodis_parent_item():
    assert jump.first_from('Z', 3, ['A', 'B', 'C'].__getitem__) == 2
    assert jump.first_from('#', 4, ['', 'A', 'B', 'C'].__getitem__, 1) == 1
    assert jump.first_from('B', 4, ['', 'A', 'B', 'C'].__getitem__, 1) == 2


def test_only_the_skins_notifications_are_handled(monkeypatch):
    focused = []
    monkeypatch.setattr(jump.xbmc, 'executebuiltin', focused.append, raising=False)
    monkeypatch.setattr(jump.xbmc, 'getCondVisibility', lambda condition: False, raising=False)
    labels = {'Container(51).NumAllItems': str(len(LETTERS))}
    labels.update(('Container(51).ListItemAbsolute(%d).SortLetter' % i, letter) for i, letter in enumerate(LETTERS))
    monkeypatch.setattr(jump.xbmc, 'getInfoLabel', labels.get, raising=False)
    assert not jump.handle('xbmc', 'Other.jump.51.A')
    assert not jump.handle('silokodi', 'Other.upnext_data')
    assert jump.handle('silokodi', 'Other.jump.51.H')
    assert focused == ['SetFocus(51,6,absolute)']


def test_a_library_title_carries_its_sort_title(monkeypatch):
    # A skin sorts a collection by it, so "A Film" is under F as in the library.
    from unittest import mock
    from resources.lib.silokodi import plugin
    item = mock.MagicMock()
    monkeypatch.setattr(plugin.xbmcgui, 'ListItem', lambda *args, **kwargs: item, raising=False)
    tag = item.getVideoInfoTag.return_value
    plugin.library_item('movie', 1, cached={'details': {'title': 'A Film', 'file': 'f', 'sorttitle': 'Film, A'}})
    tag.setSortTitle.assert_called_once_with('Film, A')
    tag.setSortTitle.reset_mock()
    plugin.library_item('movie', 1, cached={'details': {'title': 'A Film', 'file': 'f'}})
    assert not tag.setSortTitle.called
