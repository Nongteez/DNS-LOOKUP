#!/bin/bash
# Starts the application from source. Double-click it in Finder.
. "$(dirname "$0")/common.sh"
require_macos
require_environment

cd "$PROJECT"
exec "$VENV/bin/python" -m waf_dns_inspector "$@"
