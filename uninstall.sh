#!/usr/bin/env bash
# Takes Orion back and restores everything as it was before. The same as:  orion uninstall
exec bash "$(dirname -- "$(readlink -f -- "$0")")/install.sh" uninstall "$@"
