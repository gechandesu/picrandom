"""Discovery of media files (pure Python, no GTK)."""

from __future__ import annotations

import enum
import os
from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase
from pathlib import Path
from typing import BinaryIO

IMAGE_EXTENSIONS = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".avif", ".svg"}
)
GIF_EXTENSIONS = frozenset({".gif"})
VIDEO_EXTENSIONS = frozenset(
    {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".mpg", ".mpeg", ".ogv"}
)


class MediaKind(enum.Enum):
    IMAGE = "image"
    GIF = "gif"
    VIDEO = "video"


def classify(path: str | os.PathLike[str]) -> MediaKind | None:
    """Return the media kind for a path by extension, or None if unsupported."""
    ext = Path(path).suffix.lower()
    if ext in GIF_EXTENSIONS:
        return MediaKind.GIF
    if ext in IMAGE_EXTENSIONS:
        return MediaKind.IMAGE
    if ext in VIDEO_EXTENSIONS:
        return MediaKind.VIDEO
    return None


def _skip_gif_sub_blocks(f: BinaryIO) -> None:
    while size := f.read(1):
        if size == b"\0":
            return
        f.seek(size[0], os.SEEK_CUR)


def _skip_gif_color_table(f: BinaryIO, flags: int) -> None:
    if flags & 0x80:
        f.seek(3 << ((flags & 0x07) + 1), os.SEEK_CUR)


def is_animated(path: str | os.PathLike[str]) -> bool:
    """True for a GIF with more than one frame.

    Reads the file only up to its second frame. GIF is the only image format
    the application animates; others are always shown as a still picture.
    """
    if classify(path) is not MediaKind.GIF:
        return False
    try:
        with open(path, "rb") as f:
            header = f.read(13)
            if len(header) < 13 or not header.startswith(b"GIF8"):
                return False
            _skip_gif_color_table(f, header[10])
            frames = 0
            while block := f.read(1):
                if block == b"!":  # extension: label, sub-blocks
                    f.seek(1, os.SEEK_CUR)
                elif block == b",":  # frame: descriptor, colours, code size, sub-blocks
                    frames += 1
                    descriptor = f.read(9)
                    if frames > 1:
                        return True
                    if len(descriptor) < 9:
                        return False
                    _skip_gif_color_table(f, descriptor[8])
                    f.seek(1, os.SEEK_CUR)
                else:  # trailer or garbage
                    return False
                _skip_gif_sub_blocks(f)
    except OSError:
        pass
    return False


def _match_parts(parts: Sequence[str], globs: Sequence[str]) -> bool:
    """Match path components; `**` stands for any number of them."""
    if not globs:
        return not parts
    if globs[0] == "**":
        return any(_match_parts(parts[i:], globs[1:]) for i in range(len(parts) + 1))
    return (
        bool(parts)
        and fnmatchcase(parts[0], globs[0])
        and _match_parts(parts[1:], globs[1:])
    )


class ExcludeFilter:
    """Decides which files and directories the scanner leaves out.

    * `*.gif`, `cache`: a file or directory name at any depth;
    * `trips/*.png`, `**/raw/*.jpg`: a path relative to the scanned directory;
    * `/mnt/photos/private`, `~/Pictures/old`: an absolute path;
    * a trailing slash (`cache/`) limits the pattern to directories.

    `*` does not cross directory boundaries, `**` does. Matching is case
    sensitive. Everything inside an excluded directory is excluded.
    """

    def __init__(self, root: str, patterns: Iterable[str]) -> None:
        self._root_parts = self._split(os.path.abspath(root))
        self._names: list[tuple[str, bool]] = []
        self._relative: list[tuple[list[str], bool]] = []
        self._absolute: list[tuple[list[str], bool]] = []
        for raw in patterns:
            pattern = raw.strip()
            if pattern.startswith("~"):
                pattern = os.path.expanduser(pattern)
            parts = self._split(pattern)
            if not parts:
                continue
            dirs_only = pattern.endswith("/")
            if pattern.startswith("/"):
                self._absolute.append((parts, dirs_only))
            elif "/" in pattern.rstrip("/"):
                self._relative.append((parts, dirs_only))
            else:
                self._names.append((parts[0], dirs_only))

    @staticmethod
    def _split(path: str) -> list[str]:
        return [part for part in path.split("/") if part not in ("", ".")]

    def __call__(self, relative_path: str, is_dir: bool) -> bool:
        """True if the entry at `relative_path` (from the root) is excluded."""
        parts = self._split(relative_path)
        name = parts[-1]
        if any((is_dir or not d) and fnmatchcase(name, glob) for glob, d in self._names):
            return True
        if any((is_dir or not d) and _match_parts(parts, globs) for globs, d in self._relative):
            return True
        if not self._absolute:
            return False
        full = self._root_parts + parts
        return any((is_dir or not d) and _match_parts(full, globs) for globs, d in self._absolute)


def scan(
    directory: str | os.PathLike[str],
    recursive: bool = True,
    exclude_patterns: Iterable[str] = (),
) -> list[str]:
    """Collect media files in `directory`, sorted for determinism.

    See `ExcludeFilter` for the syntax of `exclude_patterns`.
    """
    root = str(directory)
    found: list[str] = []
    if not os.path.isdir(root):
        return found
    excluded = ExcludeFilter(root, exclude_patterns)
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root):
            base = os.path.relpath(dirpath, root)
            # Excluded directories are pruned here, so they are never read.
            dirnames[:] = [
                d
                for d in dirnames
                if not d.startswith(".") and not excluded(os.path.join(base, d), True)
            ]
            for name in filenames:
                if name.startswith("."):
                    continue
                if classify(name) is not None and not excluded(os.path.join(base, name), False):
                    found.append(os.path.join(dirpath, name))
    else:
        for entry in os.scandir(root):
            if (
                entry.is_file()
                and not entry.name.startswith(".")
                and classify(entry.name)
                and not excluded(entry.name, False)
            ):
                found.append(entry.path)
    found.sort()
    return found


def collect_media(
    sources: Iterable[str],
    exclude_patterns: Iterable[str] = (),
) -> list[str]:
    """Collect media from files and directories, once each, sorted.

    Directories are scanned recursively. The exclude patterns apply only to
    their contents: a file listed in `sources` is always taken. Sources that
    do not exist or are not supported are skipped.
    """
    patterns = list(exclude_patterns)
    found: set[str] = set()
    for source in sources:
        if os.path.isdir(source):
            found.update(scan(source, exclude_patterns=patterns))
        elif os.path.isfile(source) and classify(source) is not None:
            found.add(source)
    return sorted(found)
