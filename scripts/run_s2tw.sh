#!/usr/bin/env bash
# End-to-end zh-CN -> zh-TW EPUB conversion with LLM-vetted vocabulary swaps.
#
# Usage: run_s2tw.sh <input.epub> [output.epub]
#   output defaults to "<input> [zh-TW].epub" beside the input.
#
# Env knobs (optional):
#   S2TW_LM_URL   LM Studio base url (default http://localhost:1234/v1)
#   S2TW_MODEL    force a model id (default: auto-detect first loaded chat model)
#   S2TW_LIMIT    process only first N files (smoke test)
#   S2TW_WORKDIR  reuse/keep a specific work dir (default: a fresh mktemp dir)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"

IN="${1:?usage: run_s2tw.sh <input.epub> [output.epub]}"
[ -f "$IN" ] || { echo "ERROR: not found: $IN"; exit 1; }
case "$IN" in /*) ;; *) IN="$PWD/$IN" ;; esac
BASE="$(basename "$IN" .epub)"
DIR="$(dirname "$IN")"
OUT="${2:-$DIR/$BASE [zh-TW].epub}"
case "$OUT" in /*) ;; *) OUT="$PWD/$OUT" ;; esac

WORK="${S2TW_WORKDIR:-$(mktemp -d)}"
EX="$WORK/extracted"
LOG="$WORK/swaplog.json"
REPORT="$WORK/report.txt"
mkdir -p "$EX"

echo ">> work dir: $WORK"
echo ">> unzip..."
unzip -q -o "$IN" -d "$EX" || { echo "ERROR: not a valid epub/zip"; exit 1; }

# Sanity: is the source actually Simplified? (informational)
SIMP=$(grep -rho "这\|国\|说\|对\|时\|过\|东\|车" "$EX" 2>/dev/null | wc -l | tr -d ' ')
echo ">> simplified-char hits in source: $SIMP (expect > 0 for a zh-CN book)"

echo ">> converting (this is the slow LLM-vetted pass)..."
LIM=""; [ -n "${S2TW_LIMIT:-}" ] && LIM="--limit $S2TW_LIMIT"
python3 "$HERE/convert.py" "$EX" --log "$LOG" $LIM || { echo "ERROR: convert failed"; exit 1; }

echo ">> consistency report:"
python3 "$HERE/report.py" "$LOG" | tee "$REPORT"

echo ">> repackaging..."
bash "$HERE/finalize.sh" "$EX" "$OUT"

# Verification
echo ">> verification:"
RESID=$(grep -rho "这\|国\|说\|对\|时\|过\|东\|车" "$EX" 2>/dev/null | wc -l | tr -d ' ')
echo "   residual simplified chars: $RESID (want 0)"
oN=$(unzip -l "$IN"  2>/dev/null | tail -1 | awk '{print $2}')
nN=$(unzip -l "$OUT" 2>/dev/null | tail -1 | awk '{print $2}')
echo "   entry parity: source=$oN output=$nN $([ "$oN" = "$nN" ] && echo OK || echo MISMATCH)"

echo ""
echo "DONE."
echo "  output : $OUT"
echo "  log    : $LOG"
echo "  report : $REPORT"
echo "  (work dir kept for inspection; rm -rf when done: $WORK)"
