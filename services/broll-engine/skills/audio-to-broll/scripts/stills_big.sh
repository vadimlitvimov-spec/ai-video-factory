#!/usr/bin/env bash
# Four large frames per sheet for the critic pass: same as BIG=1 stills.sh.
BIG=1 exec bash "$(dirname "$0")/stills.sh" "$@"
