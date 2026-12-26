import shutil
import subprocess
from pathlib import Path

import pytest
from gi.repository import Gio

from picrandom import APP_ID, resources

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


@pytest.mark.skipif(
    shutil.which("glib-compile-resources") is None, reason="glib-compile-resources not installed"
)
def test_bundle_has_icon_under_application_path(tmp_path):
    bundle = tmp_path / "test.gresource"
    subprocess.run(
        [
            "glib-compile-resources",
            f"--sourcedir={DATA_DIR}",
            f"--target={bundle}",
            str(DATA_DIR / "resources.gresource.xml"),
        ],
        check=True,
    )
    # GTK only looks for icons under the path derived from the application id.
    base = "/" + APP_ID.replace(".", "/")
    icon = f"{base}/icons/scalable/actions/dashed-square-symbolic.svg"
    data = Gio.Resource.load(str(bundle)).lookup_data(icon, Gio.ResourceLookupFlags.NONE)
    assert b"<svg" in data.get_data()


def test_missing_bundle_is_not_fatal(tmp_path, capsys):
    assert resources.setup(tmp_path / "none.gresource") is False
    assert "could not load resources" in capsys.readouterr().err
