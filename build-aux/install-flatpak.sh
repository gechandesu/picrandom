#!/bin/sh
# Install PicRandom into the Flatpak prefix. PyGObject, GTK 4 and libadwaita
# come from org.gnome.Platform; the app itself has no Python dependencies.
set -eu

pyver=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
site="${FLATPAK_DEST}/lib/python${pyver}/site-packages"

install -d "${site}"
cp -a src/picrandom "${site}/"
find "${site}/picrandom" -depth -type d -name '__pycache__' -exec rm -rf {} +
python3 -m compileall -q "${site}/picrandom"

# Bundled icons.
glib-compile-resources --sourcedir=data \
    --target="${site}/picrandom/picrandom.gresource" data/resources.gresource.xml

install -d "${FLATPAK_DEST}/bin"
cat > "${FLATPAK_DEST}/bin/picrandom" << 'EOF'
#!/usr/bin/python3
import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.environ.setdefault("PICRANDOM_LOCALEDIR", str(root / "share" / "locale"))
ver = f"{sys.version_info.major}.{sys.version_info.minor}"
sys.path.insert(0, str(root / "lib" / f"python{ver}" / "site-packages"))

from picrandom.app import main

raise SystemExit(main())
EOF
chmod 755 "${FLATPAK_DEST}/bin/picrandom"

# Translations: one catalog per language listed in po/LINGUAS.
for lang in $(grep -v '^#' po/LINGUAS); do
    install -d "${FLATPAK_DEST}/share/locale/${lang}/LC_MESSAGES"
    msgfmt --check -o "${FLATPAK_DEST}/share/locale/${lang}/LC_MESSAGES/picrandom.mo" \
        "po/${lang}.po"
done

install -Dm644 data/io.github.gechandesu.PicRandom.desktop \
    "${FLATPAK_DEST}/share/applications/io.github.gechandesu.PicRandom.desktop"
install -Dm644 data/icons/hicolor/scalable/apps/io.github.gechandesu.PicRandom.svg \
    "${FLATPAK_DEST}/share/icons/hicolor/scalable/apps/io.github.gechandesu.PicRandom.svg"
install -Dm644 data/icons/hicolor/symbolic/apps/io.github.gechandesu.PicRandom-symbolic.svg \
    "${FLATPAK_DEST}/share/icons/hicolor/symbolic/apps/io.github.gechandesu.PicRandom-symbolic.svg"
