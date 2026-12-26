import os

import pytest

from picrandom.queue import QueueSnapshot
from picrandom.storage import load_json, save_json


def test_roundtrip_is_readable_and_leaves_no_temporary_files(tmp_path):
    path = tmp_path / "dir" / "data.json"
    assert save_json(path, {"name": "фото"}) is True
    assert "фото" in path.read_text(encoding="utf-8")
    assert load_json(path) == {"name": "фото"}
    assert os.listdir(path.parent) == ["data.json"]


def test_names_that_are_not_utf8_survive(tmp_path):
    name = os.fsdecode(b"/x/\xff.jpg")
    path = tmp_path / "queue.json"
    QueueSnapshot(sources=["/x"], items=[name]).save(path)
    assert b"\xff.jpg" in path.read_bytes()
    assert QueueSnapshot.load(path).items == [name]


def test_missing_and_damaged_files(tmp_path):
    path = tmp_path / "data.json"
    assert load_json(path) is None
    path.write_text("{damaged")
    assert load_json(path) is None


def test_write_error_is_reported_and_keeps_the_old_file(tmp_path, monkeypatch, capsys):
    path = tmp_path / "data.json"
    save_json(path, {"a": 1})

    def fail(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    assert save_json(path, {"a": 2}) is False
    assert "disk full" in capsys.readouterr().err
    assert load_json(path) == {"a": 1}
    assert os.listdir(tmp_path) == ["data.json"]


def test_unusable_directory_is_reported(tmp_path, capsys):
    (tmp_path / "file").write_text("")
    assert save_json(tmp_path / "file" / "data.json", {}) is False
    assert "could not save" in capsys.readouterr().err


def test_programming_errors_are_not_hidden(tmp_path):
    with pytest.raises(TypeError):
        save_json(tmp_path / "data.json", {"a": object()})
    assert os.listdir(tmp_path) == []
