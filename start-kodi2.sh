#!/usr/bin/env bash
# Compatibility entry point for the original gh0st launcher.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/kodi2.sh" "$@"
