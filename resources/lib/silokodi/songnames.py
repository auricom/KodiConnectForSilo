# -*- coding: utf-8 -*-
"""Names cut to the room Skyline has for them, with a '…': Kodi itself either
slides a long name past or, over several lines, stops it dead.

Widths are in ems (the font's size), from Inter Bold, the skin's widest,
rounded up: a name measured here is never wider on the screen."""
import re

# The widths of the letters from space to ~, in hundredths of an em; any other (accents, other alphabets) counts as OTHER.
WIDTHS = (
    24, 34, 56, 65, 66, 102, 68, 34, 38, 38, 56, 68, 34, 47, 34, 39, 68, 44, 63, 65, 68, 63, 65, 59,
    66, 65, 34, 35, 68, 68, 68, 56, 102, 75, 67, 74, 73, 61, 59, 75, 75, 29, 59, 72, 57, 94, 77, 78,
    65, 78, 66, 66, 67, 74, 75, 104, 74, 74, 67, 38, 39, 38, 49, 48, 37, 59, 63, 59, 63, 60, 40, 64,
    63, 28, 28, 58, 28, 92, 63, 62, 63, 63, 41, 56, 37, 63, 60, 85, 58, 61, 58, 47, 38, 47, 68)
OTHER = 0.75
WIDE = 1.0  # Chinese, Japanese and Korean
MORE, MORE_WIDTH = u'\u2026', 1.01
EXTRA = re.compile(r'\s*(?:\([^()]*\)|\[[^\[\]]*\])\s*$')  # ... (feat. somebody) [somebody's remix]
RELEASE = re.compile(r'\s+-\s+(?:single|ep)\s*$', re.I)  # what a shop adds to a short release's name


def letter_width(letter):
    if ' ' <= letter <= '~':
        return WIDTHS[ord(letter) - 32] / 100.0
    if letter == MORE:
        return MORE_WIDTH
    return WIDE if letter >= u'\u1100' else OTHER


def width(text):
    return sum(letter_width(letter) for letter in text)


def cut(text, room):
    """text in one line of room ems, ending in '…' where it's longer."""
    if width(text) <= room:
        return text
    kept = text
    while kept and width(kept + MORE) > room:
        kept = kept[:-1]
    if text[len(kept):][:1] != ' ' and len(kept.rpartition(' ')[0]) > len(kept) // 2:  # whole words, unless the last is most of it
        kept = kept.rpartition(' ')[0]
    return kept.rstrip(u' ([-,&\u00b7') + MORE


def bare(title):
    """A song's or a release's name with nothing added at its end."""
    title = RELEASE.sub('', title)
    while EXTRA.sub('', title) not in ('', title):
        title = EXTRA.sub('', title)
    return title.strip().lower()


def album_shown(title, album):
    """A song's album, or '' where it only says the song's name again, as a single's does."""
    return '' if bare(album) == bare(title) else album


def one_line(title, room):
    """A song's name in one line: too long, it goes without the guests and versions in brackets at its end first."""
    while width(title) > room:
        shorter = EXTRA.sub('', title)
        if not shorter or shorter == title:
            break
        title = shorter
    return cut(title, room)


def two_lines(title, room):
    """A name as two lines of room ems hold it, the words wrapped as Kodi wraps them (which it does itself)."""
    first, rest = '', title.split()
    while rest and width((first + ' ' + rest[0]).strip()) <= room:
        first = (first + ' ' + rest.pop(0)).strip()
    if not rest:
        return first
    if not first:  # one long word, which Kodi breaks where the line ends
        return cut(title, room)
    return first + ' ' + cut(' '.join(rest), room)
