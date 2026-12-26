"""A tiny GTK drag source for isolated Linux file-drop integration tests."""

import os
import sys
from pathlib import Path

if "xvfb-run." not in os.environ.get("XAUTHORITY", ""):
    raise SystemExit("Only run in a dedicated xvfb-run session")

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

files = [Path(arg).resolve(strict=True).as_uri() for arg in sys.argv[1:]]


def provide_files(_source, _context, data, _info, _when):
    data.set_uris(files)


window = Gtk.Window(title="Studio test file drag")
window.set_default_size(200, 110)
window.move(1160, 40)
source = Gtk.EventBox()
source.add(Gtk.Label(label="Generated fixtures"))
source.drag_source_set(
    Gdk.ModifierType.BUTTON1_MASK,
    [Gtk.TargetEntry.new("text/uri-list", 0, 0)],
    Gdk.DragAction.COPY,
)
source.connect("drag-data-get", provide_files)
window.add(source)
window.show_all()
GLib.timeout_add_seconds(40, Gtk.main_quit)
Gtk.main()
