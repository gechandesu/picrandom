import gettext
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from picrandom import i18n

PO_DIR = Path(__file__).resolve().parents[1] / "po"

needs_msgfmt = pytest.mark.skipif(shutil.which("msgfmt") is None, reason="msgfmt not installed")


@pytest.fixture
def localedir(tmp_path, monkeypatch):
    """Compile every catalog from po/LINGUAS and point gettext at them."""
    for lang in (PO_DIR / "LINGUAS").read_text().split():
        target = tmp_path / lang / "LC_MESSAGES"
        target.mkdir(parents=True)
        subprocess.run(
            ["msgfmt", "--check", "-o", str(target / "picrandom.mo"), str(PO_DIR / f"{lang}.po")],
            check=True,
        )
    monkeypatch.delenv("LC_ALL", raising=False)
    monkeypatch.delenv("LC_MESSAGES", raising=False)
    monkeypatch.delenv("LANG", raising=False)
    yield tmp_path
    gettext.bindtextdomain(i18n.DOMAIN, None)


def test_linguas_has_en_and_ru():
    assert (PO_DIR / "LINGUAS").read_text().split() == ["en", "ru"]


def test_n_marks_without_translating():
    assert i18n.N_("Shuffle queue") == "Shuffle queue"


def test_env_override_wins(monkeypatch, tmp_path):
    monkeypatch.setenv(i18n.LOCALEDIR_ENV, str(tmp_path))
    assert i18n.find_localedir() == str(tmp_path)


def test_source_tree_uses_system_localedir(monkeypatch):
    monkeypatch.delenv(i18n.LOCALEDIR_ENV, raising=False)
    assert i18n.find_localedir() is None


@needs_msgfmt
@pytest.mark.parametrize("lang", ["en", "ru"])
def test_catalog_is_complete(lang):
    result = subprocess.run(
        ["msgfmt", "--statistics", "-o", "/dev/null", str(PO_DIR / f"{lang}.po")],
        check=True,
        capture_output=True,
        text=True,
        env={"LC_ALL": "C", "PATH": os.environ["PATH"]},
    )
    assert "untranslated" not in result.stderr
    assert "fuzzy" not in result.stderr


@needs_msgfmt
def test_russian_translation(localedir, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "ru")
    i18n.setup(str(localedir))
    assert i18n._("Shuffle queue") == "Перемешать очередь"
    assert (
        i18n._("No images or videos found in {directory}").format(directory="/x")
        == "В каталоге /x нет изображений и видео"
    )


@needs_msgfmt
def test_english_returns_source_strings(localedir, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "en")
    i18n.setup(str(localedir))
    assert i18n._("Shuffle queue") == "Shuffle queue"


@needs_msgfmt
def test_unknown_message_is_returned_unchanged(localedir, monkeypatch):
    monkeypatch.setenv("LANGUAGE", "ru")
    i18n.setup(str(localedir))
    assert i18n._("Not in the catalog") == "Not in the catalog"
