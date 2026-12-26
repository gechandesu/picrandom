import pytest

from picrandom.scanner import MediaKind, classify, collect_media, is_animated, scan

TREE = ["a.jpg", "b.gif", "cache/c.jpg", "trips/d.png", "trips/raw/e.png", "trips/cache/f.jpg"]

GIF_HEADER = b"GIF89a\x01\x00\x01\x00\x80\x00\x00" + b"\x00" * 6
GIF_FRAME = b"!\xf9\x04\x00\x0a\x00\x00\x00" + b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00"


@pytest.mark.parametrize(
    ("patterns", "excluded"),
    [
        ([], set()),
        (["", "  ", "/"], set()),
        (["*.gif"], {"b.gif"}),
        (["cache"], {"cache/c.jpg", "trips/cache/f.jpg"}),
        (["cache/"], {"cache/c.jpg", "trips/cache/f.jpg"}),
        (["a.jpg/"], set()),  # directories only
        (["./cache"], {"cache/c.jpg"}),
        (["trips/*.png"], {"trips/d.png"}),
        (["trips/**/*.png"], {"trips/d.png", "trips/raw/e.png"}),
        (["**/cache/*"], {"cache/c.jpg", "trips/cache/f.jpg"}),
        (["trips/**"], {"trips/d.png", "trips/raw/e.png", "trips/cache/f.jpg"}),
        (["{root}/trips/raw"], {"trips/raw/e.png"}),
        (["~/trips/raw"], {"trips/raw/e.png"}),
        (["*.gif", "[ab].jpg"], {"a.jpg", "b.gif"}),
        (["*.GIF"], set()),  # case sensitive
    ],
)
def test_scan_exclude_patterns(tmp_path, monkeypatch, patterns, excluded):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in TREE:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    patterns = [p.replace("{root}", str(tmp_path)) for p in patterns]
    result = {p.removeprefix(f"{tmp_path}/") for p in scan(tmp_path, exclude_patterns=patterns)}
    assert result == set(TREE) - excluded


def test_scan_non_recursive_exclude(tmp_path):
    for name in ("a.jpg", "b.gif"):
        (tmp_path / name).write_bytes(b"x")
    result = scan(tmp_path, recursive=False, exclude_patterns=["*.gif"])
    assert result == [str(tmp_path / "a.jpg")]


@pytest.mark.parametrize(
    ("name", "data", "expected"),
    [
        ("still.gif", GIF_HEADER + GIF_FRAME + b";", False),
        ("anim.gif", GIF_HEADER + GIF_FRAME * 2 + b";", True),
        ("truncated.gif", GIF_HEADER + GIF_FRAME[:12], False),
        ("broken.gif", b"not a gif at all", False),
        ("anim.png", GIF_HEADER + GIF_FRAME * 2 + b";", False),
    ],
)
def test_is_animated(tmp_path, name, data, expected):
    path = tmp_path / name
    path.write_bytes(data)
    assert is_animated(path) is expected


def test_is_animated_missing_file(tmp_path):
    assert is_animated(tmp_path / "none.gif") is False


def test_classify():
    assert classify("a.JPG") is MediaKind.IMAGE
    assert classify("a.png") is MediaKind.IMAGE
    assert classify("a.gif") is MediaKind.GIF
    assert classify("a.MP4") is MediaKind.VIDEO
    assert classify("a.txt") is None
    assert classify("noext") is None


def test_scan_recursive(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / ".hidden").mkdir()
    for name in ["a.jpg", "b.gif", "c.mp4", "d.txt", "sub/e.png", ".hidden/f.jpg", ".g.jpg"]:
        (tmp_path / name).write_bytes(b"x")
    result = [p.removeprefix(str(tmp_path) + "/") for p in scan(tmp_path)]
    assert result == ["a.jpg", "b.gif", "c.mp4", "sub/e.png"]


def test_scan_non_recursive(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.jpg").write_bytes(b"x")
    (tmp_path / "sub" / "b.jpg").write_bytes(b"x")
    assert [p.rsplit("/", 1)[-1] for p in scan(tmp_path, recursive=False)] == ["a.jpg"]


def test_scan_missing_dir(tmp_path):
    assert scan(tmp_path / "nope") == []


@pytest.fixture
def media_tree(tmp_path):
    for name in ["one/a.jpg", "one/b.gif", "two/c.mp4", "two/d.txt", "e.png", ".hidden.png"]:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"x")
    return tmp_path


def collect_names(root, names, patterns=()):
    found = collect_media([str(root / name) for name in names], exclude_patterns=patterns)
    return [path.removeprefix(f"{root}/") for path in found]


def test_collect_media_mixes_files_and_directories(media_tree):
    assert collect_names(media_tree, ["two", "e.png", "one"]) == [
        "e.png",
        "one/a.jpg",
        "one/b.gif",
        "two/c.mp4",
    ]


def test_collect_media_takes_only_the_given_file(media_tree):
    assert collect_names(media_tree, ["one/a.jpg"]) == ["one/a.jpg"]


def test_collect_media_has_no_duplicates(media_tree):
    assert collect_names(media_tree, ["one/a.jpg", "one", "one"]) == ["one/a.jpg", "one/b.gif"]


def test_collect_media_excludes_do_not_apply_to_explicit_files(media_tree):
    names = ["one", "one/b.gif", "e.png", ".hidden.png"]
    result = collect_names(media_tree, names, iter(["*.gif", "*.png"]))
    assert result == [".hidden.png", "e.png", "one/a.jpg", "one/b.gif"]
    assert collect_names(media_tree, ["one", "two"], iter(["*.gif", "*.mp4"])) == ["one/a.jpg"]


def test_collect_media_skips_missing_and_unsupported(media_tree):
    assert collect_names(media_tree, ["gone", "gone.jpg", "two/d.txt", "e.png"]) == ["e.png"]
    assert collect_media([]) == []
