#!/usr/bin/env bash
# Runs each case of YouTubeComments.tla with TLC.
# Prints which model was run (the file's sha256, and the commit if it is unchanged
# since), then one line per case: name, outcome, states, start, finish, seconds.
# TRACE=1 prints the trace of each violated case.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
jar="$HOME/.cache/tla2tools-936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88.jar"
m=YouTubeComments
base="Own={1,2} Others={9} Videos={\"v\",\"w\"} Exports={1,2} MaxText=2 MaxCrashes=1 ByCommentId=TRUE NewestWins=TRUE MovesLinks=TRUE OneTransaction=TRUE"

model_sha=$(sha256sum "$here/$m.tla" | cut -c1-12)
commit=$(git -C "$here" log -1 --format=%h -- "$m.tla" 2>/dev/null)
if [[ -n "$commit" ]] && git -C "$here" diff --quiet HEAD -- "$m.tla" 2>/dev/null; then
  where="commit $commit"
else
  where="uncommitted changes"
fi
echo "Model $m.tla sha256 $model_sha ($where); TLC $(basename "$jar" .jar | cut -c1-20)"
printf '%-28s %-9s %-10s %-20s %-20s %s\n' case outcome states start finish seconds

run() { # name kind check overrides...
  local n=$1 k=$2 c=$3; shift 3
  local w; w=$(mktemp -d); cp "$here/$m.tla" "$w/"
  declare -A val; local kv
  for kv in $base "$@"; do val[${kv%%=*}]=${kv#*=}; done
  { echo "SPECIFICATION Spec"; echo "INVARIANT TypeOK"
    for key in "${!val[@]}"; do echo "CONSTANT $key = ${val[$key]}"; done
    if [[ $k == ALL ]]; then echo "$c"; else echo "$k $c"; fi; } > "$w/$m.cfg"
  local out r st t0 t1 s0 s1
  t0=$(date -u +%FT%TZ); s0=$(date +%s)
  out=$(cd "$w" && java -XX:+UseParallelGC -cp "$jar" tlc2.TLC -deadlock -workers auto "$m" 2>&1)
  t1=$(date -u +%FT%TZ); s1=$(date +%s)
  if grep -q "No error has been found" <<<"$out"; then r=pass
  elif grep -qiE "is violated|properties were violated" <<<"$out"; then r=violated; else r=error; fi
  st=$(grep -oE '[0-9,]+ distinct states found' <<<"$out" | tail -1 | cut -d' ' -f1)
  printf '%-28s %-9s %-10s %-20s %-20s %s\n' "$n" "$r" "$st" "$t0" "$t1" "$((s1 - s0))"
  [[ $r == error ]] && echo "$out" | tail -20
  [[ -n "${TRACE:-}" && $r == violated ]] && echo "$out" | sed -n '/violated/,/distinct states/p' | head -80
  rm -rf "$w"
}

ALL="INVARIANT UnderVideo OneItemPerComment RepliesReach NoStubForHeld LinksToHeld NewestText HistoryKept NeverLost
PROPERTY RereadLeavesAlone AllHeld"

if [[ $# -gt 0 ]]; then run "$@"; exit; fi
run designed                    ALL       "$ALL"
run no-match-adds-a-copy        INVARIANT OneItemPerComment ByCommentId=FALSE
run last-read-wins              INVARIANT NewestText        NewestWins=FALSE
run links-left-on-stub          INVARIANT LinksToHeld       MovesLinks=FALSE
run rows-kept-after-crash       ALL       "$ALL"            OneTransaction=FALSE
run reach-older-read-later      INVARIANT NeverOlderReadLater
run reach-reply-before-comment  INVARIANT NeverReplyBeforeItsComment
run reach-stub-merged           INVARIANT NeverStubMerged
run reach-deleted-kept          INVARIANT NeverDeletedKept
run reach-edit-in-history       INVARIANT NeverEditKeptInHistory
run reach-crash                 INVARIANT NeverCrash
