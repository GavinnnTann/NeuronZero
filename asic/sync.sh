#!/usr/bin/env bash
# Move files between this repo's asic/ and the Cadence server.
#
#   asic/sync.sh push <dir>            asic/<dir>  ->  ~/2D2_Group_5/<dir>
#   asic/sync.sh pull <dir> <paths..>  ~/2D2_Group_5/<dir>/<paths>  ->  asic/<dir>
#   asic/sync.sh run  <dir> <script>   pipe a bash script to the server, in <dir>
#
# SUTD_HOST (default sutd, an ~/.ssh/config entry) and SUTD_REMOTE (default
# 2D2_Group_5, a folder under your home on the server) choose where.
#
# The server's .cshrc prints the AMS PDK banner on every login, which breaks
# scp and sftp, so files travel as a base64 tar stream after a marker line.
set -euo pipefail
HOST=${SUTD_HOST:-sutd}
REMOTE=${SUTD_REMOTE:-2D2_Group_5}
HERE=$(cd "$(dirname "$0")" && pwd)
MARK=__NZ_PAYLOAD__

cmd=${1:?push, pull or run}; dir=${2:?directory under asic/}
case $cmd in
  push)
    # Sources only, by allowlist: outputs pulled back from the server
    # (reports, GDS, netlists, pictures, waveforms) must never overwrite what
    # the tools generate there - twice a stale pulled copy did (a GDS, an LVS
    # report). Scripts and design inputs, outside the output folders, go up.
    files=$(cd "$HERE/$dir" && find . \( -path ./LOG -o -path ./SYN -o -path ./PNR -o -path ./GDS \
              -o -path ./img -o -path '*/sweep' -o -path '*/svdb' -o -name __pycache__ \) -prune -o \
              -type f \( -name '*.tcl' -o -name '*.sh' -o -name '*.py' -o -name '*.il' \
              -o -name '*.pvl' -o -name '*.cmd' -o -name '*.param' -o -name 'si.env' \
              -o -name '*.sdc' -o -name '*.io' -o -name Makefile -o -name '*.md' \
              -o -path './RTL/*.v' -o -path './RTL/*.sv' \) -print)
    # The server runs these as Linux scripts, and a CRLF shebang fails
    # without a word, so refuse to push one.
    cr=$(printf '\r')
    crlf=$(cd "$HERE/$dir" && echo "$files" | xargs -r grep -lU "$cr" 2>/dev/null || true)
    if [ -n "$crlf" ]; then
      echo "CRLF line endings, not pushed:" >&2; echo "$crlf" >&2; exit 1
    fi
    # programs_reduced.json, which the testbenches' vector generators read,
    # lives in asic/ itself and goes up with every push.
    { echo "$files" | sed "s|^\./|$dir/|"; echo programs_reduced.json; } | tar -C "$HERE" -cz -T - |
      ssh -o BatchMode=yes "$HOST" "mkdir -p \"$REMOTE/$dir\" && tar -C \"$REMOTE\" -xzm" > /dev/null ;;
  pull)
    shift 2
    mkdir -p "$HERE/$dir"
    ssh -o BatchMode=yes "$HOST" "cd \"$REMOTE/$dir\" && echo $MARK && tar -cz $* | base64" |
      sed -n "/^$MARK\$/,\$p" | tail -n +2 | base64 -d | tar -C "$HERE/$dir" -xz ;;
  run)
    script=${3:?script to run}
    { echo "cd \"\$HOME/$REMOTE/$dir\" || exit 1"; cat "$script"; } |
      ssh -o BatchMode=yes "$HOST" 'bash -s' 2>&1 | grep -Ev 'PDK INIT|^=+[[:space:]]*$|^[[:space:]]*$' ;;
  *) echo "unknown command $cmd" >&2; exit 2 ;;
esac
