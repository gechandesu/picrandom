"""Atomic JSON persistence helpers (pure Python, no GTK).

File names that are not valid UTF-8 are represented in Python by surrogate
escapes; both helpers convert them to the original bytes and back.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path


def load_text(path: Path) -> str | None:
    """Read text from `path`; None if the file is missing or unreadable."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            return f.read()
    except OSError:
        return None


def save_text(path: Path, text: str, *, tmp_prefix: str = ".picrandom-") -> bool:
    """Write `text` to `path` atomically.

    A failure (e.g. a full disk) is reported on stderr and returns False: the
    application keeps working without the saved data.
    """
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=tmp_prefix, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write(text)
        os.replace(tmp, path)
        tmp = None
    except (OSError, UnicodeError) as exc:
        print(f"picrandom: could not save {path}: {exc}", file=sys.stderr)
        return False
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return True


def load_json(path: Path) -> object:
    """Read JSON from `path`; None if the file is missing or damaged."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save_json(path: Path, data: dict, *, tmp_prefix: str = ".picrandom-") -> bool:
    """Write `data` as JSON to `path` atomically.

    A failure (e.g. a full disk) is reported on stderr and returns False: the
    application keeps working without the saved data.
    """
    text = json.dumps(data, indent=2, ensure_ascii=False)
    return save_text(path, text, tmp_prefix=tmp_prefix)
