#!/usr/bin/env bash
# Prints "true" if the forecast issued after the last complete Bangkok day is not saved yet.
# Bangkok is UTC+7 all year. The optional arguments (Unix time, archive folder) are for testing.
set -euo pipefail
now=${1:-$(date +%s)}
folder=${2:-archive/forecasts}
issue=$(date -u -d "@$((now + 7 * 3600 - 86400))" +%F)
if grep -qs "^$issue," "$folder/${issue:0:7}.csv"; then echo false; else echo true; fi
