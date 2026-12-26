"""Internationalization with GNU gettext (pure Python, no GTK)."""

from __future__ import annotations

import gettext as _gettext
import locale
import os
from pathlib import Path

DOMAIN = "picrandom"
LOCALEDIR_ENV = "PICRANDOM_LOCALEDIR"


def _(message: str) -> str:
    """Translate `message` using the current catalog."""
    return _gettext.dgettext(DOMAIN, message)


def N_(message: str) -> str:
    """Mark `message` for extraction without translating it now."""
    return message


def find_localedir() -> str | None:
    """Locate the directory with compiled catalogs, or None for the system one.

    `PICRANDOM_LOCALEDIR` wins; otherwise `<prefix>/share/locale` next to an
    installed package (`<prefix>/lib/pythonX.Y/site-packages/picrandom`).
    """
    override = os.environ.get(LOCALEDIR_ENV)
    if override:
        return override
    package = Path(__file__).resolve().parent
    if package.parent.name != "site-packages":
        return None  # running from a source tree
    candidate = package.parents[3] / "share" / "locale"
    if any(candidate.glob(f"*/LC_MESSAGES/{DOMAIN}.mo")):
        return str(candidate)
    return None


def setup(localedir: str | None = None) -> None:
    """Bind the `picrandom` text domain; call once before any window exists."""
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass  # unsupported locale: gettext still reads LANGUAGE/LANG itself
    localedir = localedir or find_localedir()
    _gettext.bindtextdomain(DOMAIN, localedir)
    _gettext.textdomain(DOMAIN)
    if hasattr(locale, "bindtextdomain"):
        locale.bindtextdomain(DOMAIN, localedir)
        locale.textdomain(DOMAIN)
