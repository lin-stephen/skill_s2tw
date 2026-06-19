#!/usr/bin/env bash
# Repackage a converted extracted dir into a spec-valid EPUB.
# Usage: finalize.sh <extracted_dir> <output.epub>
set -uo pipefail
SRC="$1"
OUT="$2"
case "$OUT" in /*) ;; *) OUT="$PWD/$OUT" ;; esac   # absolute (we cd later)

# 1. Set Taiwan language code in the OPF (zh / zh-CN -> zh-TW)
OPF=$(find "$SRC" -iname "*.opf" | head -1)
if [ -n "$OPF" ]; then
  python3 - "$OPF" <<'PY'
import sys, re
p = sys.argv[1]
t = open(p, encoding="utf-8").read()
t2 = re.sub(r"(<dc:language[^>]*>)\s*zh(?:-[A-Za-z]+)?\s*(</dc:language>)", r"\1zh-TW\2", t)
open(p, "w", encoding="utf-8").write(t2)
print("dc:language ->", "changed" if t2 != t else "UNCHANGED (check manually)")
PY
fi

# 2. Build the EPUB: mimetype MUST be the first entry and stored (uncompressed).
rm -f "$OUT"
( cd "$SRC" && zip -X -0 "$OUT" mimetype >/dev/null \
              && zip -rX -9 "$OUT" . -x mimetype >/dev/null )

echo "wrote: $OUT"
unzip -t "$OUT" >/dev/null 2>&1 && echo "zip integrity: OK" || echo "zip integrity: FAIL"
first=$(unzip -l "$OUT" 2>/dev/null | awk 'NR==4{print $4}')
[ "$first" = "mimetype" ] && echo "mimetype first-entry: OK" || echo "mimetype first-entry: CHECK ($first)"
