"""Bundled GResource file (icons missing from the system icon theme)."""

from __future__ import annotations

import sys
from pathlib import Path

from gi.repository import Gio, GLib

# Compiled from data/resources.gresource.xml (see `make resources`).
RESOURCE_PATH = Path(__file__).resolve().parent / "picrandom.gresource"


def setup(path: Path = RESOURCE_PATH) -> bool:
    """Register the bundle; call before the application starts.

    On startup GTK adds `<application id as a path>/icons` from the registered
    resources to the icon theme. The app still works without the bundle.
    """
    try:
        resource = Gio.Resource.load(str(path))
    except GLib.Error as exc:
        print(f"picrandom: could not load resources: {exc.message}", file=sys.stderr)
        return False
    Gio.resources_register(resource)
    return True
