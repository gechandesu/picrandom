# Development Guide

## Environment Setup (Debian)

PicRandom requires **Python 3.13+**, **GTK 4**, **libadwaita**, **PyGObject**,
and **GStreamer** (for video playback).

```sh
sudo apt update
sudo apt install --no-install-recommends --no-install-suggests \
    ca-certificates python3 python3-venv python3-pip python3-gi \
    python3-gi-cairo python3-pytest python3-ament-xmllint \
    gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-gstreamer-1.0 \
    gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad gstreamer1.0-libav \
    libglib2.0-dev-bin gettext make
```

If you also plan to build Flatpak packages locally, install:

```sh
sudo apt install --no-install-recommends --no-install-suggests \
    flatpak flatpak-builder librsvg2-common
```

## Makefile Targets

Run targets with `make <target>`. Running `make` with no arguments runs the
default target (`flatpak-bundle`).

### Development & Testing

| Target | Description |
| --- | --- |
| `make resources` | Compile bundled SVG icons from `data/resources.gresource.xml` into `src/picrandom/picrandom.gresource`. |
| `make test` | Run the test suite. |
| `make clean` | Remove the build artifacts. |

### Translations

| Target | Description |
| --- | --- |
| `make pot` | Regenerate `po/picrandom.pot` from the source files listed in `po/POTFILES.in`. |
| `make update-po` | Run `pot` and merge changes into every `po/<lang>.po` listed in `po/LINGUAS`. |
| `make mo` | Compile all `.po` catalogs into `build/locale/<lang>/LC_MESSAGES/picrandom.mo` for running from source. |
| `make check-po` | Validate all `.po` files with `msgfmt --check` and print translation statistics. |

### Flatpak

| Target | Description |
| --- | --- |
| `make flatpak-bundle` | *(Default)* Build the Flatpak and export `dist/io.github.gechandesu.PicRandom.flatpak`. |
| `make flatpak` | Build the Flatpak into `build/flatpak-repo` without creating a `.flatpak` bundle. |
| `make flatpak-install` | Build and install the Flatpak for the current user. |
| `make flatpak-run` | Run the installed user Flatpak. |
| `make flatpak-uninstall` | Uninstall the user Flatpak. |
| `make flatpak-deps` | Install the GNOME Platform and SDK runtimes from Flathub. |

---

## Running the Application

Use `./run.sh` to run directly from the source tree:

```sh
./run.sh [ARGS...]
```

What `run.sh` does:
1. Rebuilds `src/picrandom/picrandom.gresource` via `make -s resources` if any icon changed.
2. Sets `PICRANDOM_LOCALEDIR=build/locale` automatically if `build/locale` exists (created by `make mo`).
3. Launches the app with passed arguments.

### Supported Environment Variables

| Variable | Description |
| --- | --- |
| `LANG` / `LANGUAGE` / `LC_ALL` | Control the UI language via GNU gettext. Note that `LANGUAGE` takes precedence over `LANG` if both are set. Example: `LANGUAGE=ru ./run.sh` or `LANG=en_US.UTF-8 ./run.sh`. |
| `PICRANDOM_LOCALEDIR` | Override the directory containing compiled `<lang>/LC_MESSAGES/picrandom.mo` catalogs. |
| `XDG_CONFIG_HOME` | Override the config directory (`$XDG_CONFIG_HOME/picrandom/settings.json`; defaults to `~/.config/picrandom/settings.json`). Useful for testing with clean settings. |
| `XDG_STATE_HOME` | Override the state directory (`$XDG_STATE_HOME/picrandom/`; defaults to `~/.local/state/picrandom/`). Stores saved session/queue and UI state. |

Example of running with an isolated config/state and a specific language:

```sh
XDG_CONFIG_HOME=/tmp/pr-cfg XDG_STATE_HOME=/tmp/pr-state LANGUAGE=ru ./run.sh ~/Pictures
```

---

## Running Tests

Run the full test suite:

```sh
make test
```

Or invoke `pytest` directly to filter tests:

```sh
pytest tests/test_mpris.py
pytest -k swipe
```

---

## Translations

PicRandom uses **GNU gettext** for internationalization. Translatable strings in
Python are marked with `_()` (immediate translation) and `N_()` (deferred
translation) from `picrandom.i18n`.

### Tooling and File Types

The workflow relies on standard GNU gettext CLI tools (`xgettext`, `msginit`,
`msgmerge`, `msgfmt`), wrapped by the `Makefile` targets. `.po` files are plain
text and can be edited in any text editor or a dedicated PO editor such as
[Poedit](https://poedit.net/) or GNOME Translation Editor (`gtranslator`).

| File | Name | Purpose |
| --- | --- | --- |
| `po/picrandom.pot` | **POT** (Portable Object Template) | Master template generated from the source code by `xgettext` (`make pot`). Lists every translatable `msgid` with empty translations. |
| `po/<lang>.po` | **PO** (Portable Object) | Human-editable translation catalog for a specific language. Created from the `.pot` template with `msginit` and kept in sync with `msgmerge` (`make update-po`). |
| `build/locale/<lang>/LC_MESSAGES/picrandom.mo` | **MO** (Machine Object) | Binary catalog compiled from `.po` by `msgfmt` (`make mo`). Loaded by `gettext` at runtime; generated locally and not tracked in git. |

### Adding a New Translation

1. **Ensure the template is up to date.** If you added a new source file with
   translatable strings, add its path to `po/POTFILES.in` first, then run:
   ```sh
   make pot
   ```

2. **Register the language** by adding its language code (for example `de` or
   `fr`) on a new line in `po/LINGUAS`.

3. **Create the `.po` file** from the template:
   ```sh
   msginit --no-translator --input=po/picrandom.pot --locale=<lang> --output-file=po/<lang>.po
   ```

4. **Translate the strings** in `po/<lang>.po` by filling in the `msgstr`
   entries.

5. **Validate and compile** the catalog:
   ```sh
   make check-po
   make mo
   ```

6. **Test it in the app:**
   ```sh
   LANGUAGE=<lang> ./run.sh
   ```

When UI strings change in the future, run `make update-po` to merge new and
updated strings into all existing `po/<lang>.po` files.
