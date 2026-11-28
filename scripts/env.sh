#!/usr/bin/env bash
# Run a command with the project configuration: variables already set in the environment
# win, then .env, then defaults (docs/decisions.md D006). The Makefile uses it for psql
# and dbt.
#
# Usage: scripts/env.sh COMMAND [ARGS...]
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
[[ $# -gt 0 ]] || die "usage: scripts/env.sh COMMAND [ARGS...]"
exec "$@"
