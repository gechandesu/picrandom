<img src="data/icons/hicolor/scalable/apps/io.github.gechandesu.PicRandom.svg" width="128" height="128" alt="PicRandom icon">

# PicRandom

Random slideshow viewer for images, animated GIFs, and videos built with GTK4 and libadwaita.

## Features

- **Wide media support** — images (JPEG, PNG, WebP, BMP, TIFF, AVIF, SVG),
  animated GIFs, and videos (MP4, MKV, WebM, MOV, AVI, etc.).
- **Random queue & slideshow** — open separate files or shuffle directories
  recursively, set custom slide intervals, loop slideshows, skip videos or
  GIFs during slideshows, and exclude files with glob patterns.
- **Smooth viewing** — fullscreen and fill-window modes, image zoom & pan,
  touchpad/scroll navigation, and multi-window support. Touch screen-friendly.
- **Video controls** — configurable autoplay, looping, and independent sound
  toggles for manual viewing and slideshows.
- **Desktop integration** — customizable keyboard shortcuts, optional MPRIS
  media controls, session queue persistence, light and dark themes (thanks to GTK).

## Screenshots

Main window:  
<img src="screenshots/main-window-light.png" width="400">

Image opened (filled):  
<img src="screenshots/image-light-filled.png" width="500">

Video playback:  
<img src="screenshots/video-playback-dark.png" width="200">

## Installation

### Flatpak (Prebuilt Bundle)

Download `io.github.gechandesu.PicRandom.flatpak` from the
[Releases](https://github.com/gechandesu/picrandom/releases) page, then install
and run it:

```sh
flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user io.github.gechandesu.PicRandom.flatpak
flatpak run io.github.gechandesu.PicRandom
```

### Building the Flatpak Bundle

#### Dependencies

```sh
sudo apt update
sudo apt install --no-install-recommends --no-install-suggests \
    ca-certificates flatpak flatpak-builder librsvg2-common make
```

### Build Commands

> [!Note]
> If you are using Docker for making bundle run container in `--privileged` mode
> since bwrap wants to create the user namespaces.

The `Makefile` automatically configures the Flathub remote and fetches the
GNOME runtime and SDK.

Build a distributable `.flatpak` bundle (`dist/io.github.gechandesu.PicRandom.flatpak`):

```sh
make
```

Or build and install directly for the current user:

```sh
make flatpak-install
make flatpak-run
```

### Run Without Flatpak (From Source)

Requires **Python 3.13+**, **GTK 4**, **libadwaita**, **PyGObject**,
**GStreamer** (for video playback), `glib-compile-resources`, and `gettext`
(optional, for translations).

```sh
git clone https://github.com/gechandesu/picrandom.git
cd picrandom

# Optional: compile translations
make mo

# Run the application
./run.sh
```

See also [DEVELOPMENT.md](DEVELOPMENT.md).

## For Your Information

This app is mostly written with AI help. Before the public release, the
project existed only on my localhost for a few weeks until it reached a
mature state. I'd be happy if it proves useful to others besides myself.

I tried to adhere to the GNOME guidelines. Although this is my first
attempt, I hope it turned out well.

## License

[The Unlicense](https://unlicense.org).
