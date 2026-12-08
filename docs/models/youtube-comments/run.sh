#!/usr/bin/env bash
# Runs each case of YouTubeComments.tla with TLC. One line per case: name, outcome, states.
# TRACE=1 prints the trace of each violated case.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
jar="$HOME/.cache/tla2tools-936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88.jar"
m=YouTubeComments
base="Own={\"a\",\"b\"} Others={\"x\"} Videos={\"v\",\"w\"} Exports={1,2} MaxText=2 ByCommentId=TRUE NewestWins=TRUE MergeStubs=TRUE"

run() { # name kind check overrides...
  local n=$1 k=$2 c=$3; shift 3
  local w; w=$(mktemp -d); cp "$here/$m.tla" "$w/"
  declare -A val; local kv
  for kv in $base "$@"; do val[${kv%%=*}]=${kv#*=}; done
  { echo "SPECIFICATION Spec"; echo "INVARIANT TypeOK"
    for key in "${!val[@]}"; do echo "CONSTANT $key = ${val[$key]}"; done
    if [[ $k == ALL ]]; then echo "$c"; else echo "$k $c"; fi; } > "$w/$m.cfg"
  local out r st
  out=$(cd "$w" && java -XX:+UseParallelGC -cp "$jar" tlc2.TLC -deadlock -workers auto "$m" 2>&1)
  if grep -q "No error has been found" <<<"$out"; then r=pass
  elif grep -qi "is violated" <<<"$out"; then r=violated; else r=error; fi
  st=$(grep -oE '[0-9,]+ distinct states found' <<<"$out" | head -1)
  printf '%-26s %-9s %s\n' "$n" "$r" "$st"
  [[ $r == error ]] && echo "$out" | tail -20
  [[ -n "${TRACE:-}" && $r == violated ]] && echo "$out" | sed -n '/violated/,/distinct states/p' | head -80
  rm -rf "$w"
}

ALL="INVARIANT UnderVideo OneItemPerComment RepliesReach NoStubForHeld NewestText NeverLost
PROPERTY RereadLeavesAlone AllHeld"

if [[ $# -gt 0 ]]; then run "$@"; exit; fi
run designed               ALL       "$ALL"
run by-text-not-id         INVARIANT OneItemPerComment ByCommentId=FALSE
run last-read-wins         INVARIANT NewestText        NewestWins=FALSE
run stubs-kept             INVARIANT NoStubForHeld     MergeStubs=FALSE
run reach-older-read-later INVARIANT NeverEditedThenOlderRead
run reach-reply-to-own     INVARIANT NeverReplyToOwn
run reach-deleted-kept     INVARIANT NeverDeletedKept
