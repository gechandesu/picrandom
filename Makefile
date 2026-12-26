APP_ID := io.github.gechandesu.PicRandom
RUNTIME_VERSION := 51
MANIFEST := build-aux/$(APP_ID).json

BUILD_DIR := build/flatpak
STATE_DIR := build/flatpak-builder
REPO_DIR := build/flatpak-repo
BUNDLE := dist/$(APP_ID).flatpak

FLATPAK_BUILDER := flatpak-builder \
	--user \
	--install-deps-from=flathub \
	--force-clean \
	--disable-rofiles-fuse \
	--state-dir=$(STATE_DIR)

PO_DIR := po
POT := $(PO_DIR)/picrandom.pot
LINGUAS := $(shell grep -v '^[#]' $(PO_DIR)/LINGUAS)
LOCALE_DIR := build/locale

RESOURCE_XML := data/resources.gresource.xml
RESOURCE_BUNDLE := src/picrandom/picrandom.gresource

.PHONY: resources flatpak-bundle flatpak flatpak-install flatpak-run flatpak-uninstall flatpak-deps ensure-flathub ensure-tools clean test pot update-po mo check-po

.DEFAULT_GOAL := flatpak-bundle

test:
	@pytest .

# Compile the bundled icons into the package (run.sh does this automatically).
resources: $(RESOURCE_BUNDLE)

$(RESOURCE_BUNDLE): $(RESOURCE_XML) $(wildcard data/icons/*.svg)
	@glib-compile-resources --sourcedir=data --target=$@ $<

# Regenerate the translation template from the sources listed in po/POTFILES.in.
XGETTEXT := xgettext --from-code=UTF-8 --package-name=picrandom \
	--msgid-bugs-address=https://github.com/gechandesu/picrandom/issues

pot:
	@grep -v '^[#]' $(PO_DIR)/POTFILES.in | \
		$(XGETTEXT) --files-from=- --directory=. --language=Python \
		--keyword=_ --keyword=N_ --add-comments=TRANSLATORS \
		--sort-by-file --output=$(POT)

# Merge the current template into every po/<lang>.po.
update-po: pot
	@for lang in $(LINGUAS); do \
		echo "msgmerge $$lang"; \
		msgmerge --update --backup=none --quiet $(PO_DIR)/$$lang.po $(POT); \
	done

# Compile catalogs for running from the source tree (see run.sh).
mo:
	@for lang in $(LINGUAS); do \
		mkdir -p $(LOCALE_DIR)/$$lang/LC_MESSAGES; \
		msgfmt --check --output-file=$(LOCALE_DIR)/$$lang/LC_MESSAGES/picrandom.mo $(PO_DIR)/$$lang.po; \
	done

check-po:
	@for lang in $(LINGUAS); do \
		echo -n "$$lang: "; \
		msgfmt --check --statistics --output-file=/dev/null $(PO_DIR)/$$lang.po; \
	done

ensure-tools:
	@command -v flatpak-builder >/dev/null 2>&1 || { \
		echo "flatpak-builder package is required" >&2; \
		exit 1; \
	}

flatpak-bundle: flatpak
	mkdir -p dist
	flatpak build-bundle $(REPO_DIR) $(BUNDLE) $(APP_ID)

flatpak: ensure-tools ensure-flathub
	mkdir -p $(BUILD_DIR) $(REPO_DIR)
	$(FLATPAK_BUILDER) --repo=$(REPO_DIR) $(BUILD_DIR) $(MANIFEST)

flatpak-install: ensure-tools ensure-flathub
	mkdir -p $(BUILD_DIR)
	$(FLATPAK_BUILDER) --install $(BUILD_DIR) $(MANIFEST)

flatpak-run:
	flatpak run --user $(APP_ID)

flatpak-uninstall:
	flatpak uninstall --user -y $(APP_ID)

flatpak-deps: ensure-tools ensure-flathub
	flatpak install --user -y --noninteractive flathub \
		org.gnome.Platform//$(RUNTIME_VERSION) \
		org.gnome.Sdk//$(RUNTIME_VERSION)

ensure-flathub:
	flatpak remote-add --user --if-not-exists flathub \
		https://dl.flathub.org/repo/flathub.flatpakrepo

clean:
	@rm -rf build dist .flatpak-builder $(RESOURCE_BUNDLE)
