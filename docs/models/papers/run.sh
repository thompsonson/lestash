#!/usr/bin/env bash
# Runs each case of Papers.tla with TLC.
# Prints which model was run (the file's sha256, and the commit if it is unchanged
# since), then one line per case: name, outcome, states, start, finish, seconds.
# TRACE=1 prints the trace of each violated case.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
jar="$HOME/.cache/tla2tools-936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88.jar"
m=Papers
base="MaxClock=3 MaxMarks=2 MaxArxiv=1 MaxCrashes=1 LinkIds={1} HistoryAgents=TRUE HistoryLinks=TRUE MarkInOneWrite=TRUE MarkOnce=TRUE EditWritesChanged=TRUE ExtractKeepsTyped=TRUE ExtractSinceAsked=FALSE AskConfirms=TRUE CheckInWrite=TRUE ResyncKeepsDetails=TRUE DurableRequest=TRUE DoneInSameWrite=TRUE StubsStayStubs=TRUE EnrichOwnKeys=TRUE"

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
  [[ $r == error ]] && echo "$out" | tail -60
  [[ -n "${TRACE:-}" && $r == violated ]] && echo "$out" | sed -n '/violated/,/distinct states/p' | head -600
  rm -rf "$w"
}

ALL="INVARIANT MarkLosesNothing StaysPaper HistoryKept ExtractWhenAsked AtMostOnce ResyncChangesNothing NoQuietReplace FillsWhatItFound OneSource
PROPERTY HistoryNeverShrinks Versioned ExtractionsRun"

if [[ $# -gt 0 ]]; then run "$@"; exit; fi
run designed                     ALL       "$ALL"
run history-without-authors      INVARIANT HistoryKept          HistoryAgents=FALSE
run history-without-links        INVARIANT HistoryKept          HistoryLinks=FALSE
run mark-writes-back-metadata    INVARIANT MarkLosesNothing     MarkInOneWrite=FALSE
run mark-again-extracts-again    INVARIANT ExtractWhenAsked     MarkOnce=FALSE
run stale-edit-form              INVARIANT StaysPaper           EditWritesChanged=FALSE
run extraction-overwrites-typed  INVARIANT NoQuietReplace       ExtractKeepsTyped=FALSE
run extraction-since-asked       INVARIANT NoQuietReplace       ExtractKeepsTyped=FALSE ExtractSinceAsked=TRUE
run ask-without-confirming       INVARIANT NoQuietReplace       AskConfirms=FALSE
run check-on-what-was-read       INVARIANT NoQuietReplace       CheckInWrite=FALSE
run resync-writes-details        INVARIANT ResyncChangesNothing ResyncKeepsDetails=FALSE
run resync-overwrites-typed      INVARIANT NoQuietReplace       ResyncKeepsDetails=FALSE
run request-in-memory            PROPERTY  ExtractionsRun       DurableRequest=FALSE
run done-in-a-later-step         INVARIANT AtMostOnce           DoneInSameWrite=FALSE
run import-fills-a-stub          INVARIANT OneSource            StubsStayStubs=FALSE
run enricher-writes-whole-blob   INVARIANT NoQuietReplace       EnrichOwnKeys=FALSE
run enricher-drops-the-flag      INVARIANT StaysPaper           EnrichOwnKeys=FALSE
run reach-extract-across-edit    INVARIANT NeverExtractAcrossEdit
run reach-typed-before-mark      INVARIANT NeverTypedBeforeMark
run reach-two-extractions        INVARIANT NeverTwoExtractions
run reach-found-nothing          INVARIANT NeverFoundNothing
run reach-authors-in-history     INVARIANT NeverAuthorsInHistory
run reach-links-in-history       INVARIANT NeverLinksInHistory
run reach-confirmed-replace      INVARIANT NeverConfirmedReplace
run reach-run-after-crash        INVARIANT NeverRunAfterCrash
run reach-sync-across-edit       INVARIANT NeverSyncAcrossEdit

