# -*- coding: utf-8 -*-
"""The context menu's "Add to Skyline's menu" on a folder or an add-on: an
item of its own in Skyline's bar, a row on one, or an entry in its submenu."""
import sys

from resources.lib.silokodi import menu

if __name__ == '__main__':
    menu.add_here(sys.listitem)
