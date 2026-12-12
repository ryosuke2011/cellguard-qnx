#!/bin/sh
# Build CellGuard for QNX 8.0 (x86_64). Requires the SDP environment.
set -e
. "$HOME/qnx800/qnxsdp-env.sh"
make clean all
file build/bms-gen build/bms-sup
