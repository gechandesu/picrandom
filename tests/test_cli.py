import os

import pytest

from picrandom.app import classify_path_args, plan_windows


def test_directories_and_media_files_are_kept_and_made_absolute(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "photos"
    folder.mkdir()
    image = tmp_path / "pic.PNG"
    image.write_bytes(b"")
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"")
    paths, rejected = classify_path_args(
        [("pic.PNG", "pic.PNG"), ("photos", str(folder)), ("./clip.mp4", str(video))]
    )
    assert paths == [str(image), str(folder), str(video)]
    assert rejected == []
    assert all(os.path.isabs(path) for path in paths)


def test_missing_unsupported_and_unresolved_paths_are_rejected(tmp_path):
    folder = tmp_path / "photos"
    folder.mkdir()
    text = tmp_path / "notes.txt"
    text.write_bytes(b"")
    paths, rejected = classify_path_args(
        [
            ("notes.txt", str(text)),
            ("missing.png", str(tmp_path / "missing.png")),
            ("nowhere", None),
            ("photos", str(folder)),
        ]
    )
    assert paths == [str(folder)]
    assert rejected == ["notes.txt", "missing.png", "nowhere"]


def test_the_same_path_is_opened_once(tmp_path):
    folder = tmp_path / "photos"
    folder.mkdir()
    paths, rejected = classify_path_args([("photos", str(folder)), (str(folder), f"{folder}/")])
    assert paths == [str(folder)]
    assert rejected == []


@pytest.mark.parametrize(
    ("new_window", "per_path", "expected"),
    [
        (False, False, ([["/a", "/b.jpg"]], True)),
        (True, False, ([["/a", "/b.jpg"]], False)),
        (False, True, ([["/a"], ["/b.jpg"]], False)),
        (True, True, ([["/a"], ["/b.jpg"]], False)),
    ],
)
def test_plan_windows(new_window, per_path, expected):
    assert plan_windows(["/a", "/b.jpg"], new_window, per_path) == expected
