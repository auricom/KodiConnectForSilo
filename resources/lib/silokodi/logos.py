# -*- coding: utf-8 -*-
"""A title's logo without the empty space round it.

Many logo files leave a wide clear margin round the lettering (a common size
is 800x310 with the words in the middle quarter), so a skin that fits the
file into a box draws the title small, and in from the margin. The relay
answers /art/<id>/clearlogo-trimmed with the logo cut to what can be seen;
Kodi's texture cache keeps that, so each logo is cut once.

Pillow does it: Kodi's own on most devices (script.module.pil), the system's
on others. Without it, or for a picture it can't read, the logo is served as
Silo has it."""
import io

SEEN = 24            # a pixel fainter than this (of 255) is margin: soft shadows end in a long faint tail
WORTH = 0.97         # a logo whose lettering fills this much of the file both ways is left as it is
LARGEST = 1520, 430  # as Skyline's largest logo on a 4K screen (760x215, drawn at twice that)
TOO_MANY = 40000000  # pixels: a picture this big isn't a logo, and would take the memory of one


def trimmed(data):
    """The logo in data (a picture file's bytes) cut to its lettering, as PNG
    bytes; None when it should be served as it is."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        picture = Image.open(io.BytesIO(data))
        width, height = picture.size
        if width * height > TOO_MANY:
            return None
        picture = picture.convert('RGBA')
        box = picture.getchannel('A').point(lambda alpha: 255 if alpha > SEEN else 0).getbbox()
        if not box or (box[2] - box[0] >= WORTH * width and box[3] - box[1] >= WORTH * height):
            return None
        picture = picture.crop(box)
        picture.thumbnail(LARGEST, Image.LANCZOS)  # smaller only, keeping its shape
        out = io.BytesIO()
        picture.save(out, 'PNG')
        return out.getvalue()
    except Exception:  # Pillow raises many kinds for a file it can't read
        return None
