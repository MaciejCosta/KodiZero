#!/usr/bin/env bash
# Compatibility wrapper for older install instructions.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/install.sh" "$@"
