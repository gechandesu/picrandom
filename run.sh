#!/bin/sh
# Run from the source tree. Translations are used if `make mo` was run.
if [ -z "${PICRANDOM_LOCALEDIR:-}" ] && [ -d build/locale ]; then
    PICRANDOM_LOCALEDIR=build/locale
    export PICRANDOM_LOCALEDIR
fi
# Bundled icons; rebuilt only when their sources change.
make -s resources
env PYTHONPATH=src/ python3 -m picrandom "$@"
