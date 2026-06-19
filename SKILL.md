---
name: s2tw
description: >-
  Convert a Simplified-Chinese (zh-CN) EPUB (or tree of text files) to Traditional
  Chinese (Taiwan, zh-TW) with LLM-vetted vocabulary swaps. Runs OpenCC s2tw + s2twp,
  diffs them to isolate the vocabulary substitutions, and has a local LLM (LM Studio,
  e.g. Qwen) accept or reject each swap IN CONTEXT — avoiding mis-segmentation
  (的士兵→計程車兵), proper-noun corruption (梅薩蒂→梅薩提), and wrong-domain IT-jargon
  substitutions (對象→物件, 文件→檔案) that a blind s2twp pass introduces. Use when the
  user wants to convert a zh-CN ebook/EPUB/book/novel to zh-TW (Taiwan), localize
  Simplified Chinese to Traditional, or invokes "/s2tw <file.epub>".
---

# s2tw — zh-CN → zh-TW with LLM-vetted vocabulary

Plain OpenCC `s2twp` over-converts prose: its phrase dictionary is IT-biased and
corrupts proper nouns. This skill keeps OpenCC's safe character conversion but has
a local LLM vet every *vocabulary* swap in context. See
[references/lessons.md](references/lessons.md) for the design rationale and the
dead-ends that shaped it — **read it before editing the scripts or prompt.**

## Prerequisites (check first)
- `opencc` CLI on PATH (configs `s2tw.json`, `s2twp.json`). Test: `printf '软件' | opencc -c s2twp.json` → `軟體`.
- **LM Studio** running with a strong Chinese model loaded (Qwen 32B-class is ideal),
  serving the OpenAI-compatible API. Check: `curl -s http://localhost:1234/v1/models`.
  The scripts auto-detect the first loaded non-embedding model; override with `S2TW_MODEL`.
- Python 3 + standard `zip`/`unzip`. No `lxml`/`bs4` needed (and deliberately not used — see lessons #3).

## Usage
```bash
scripts/run_s2tw.sh "<input.epub>" ["<output.epub>"]
```
Output defaults to `<input> [zh-TW].epub` beside the source. The original is never
modified. The LLM pass for a full novel takes roughly **45–70 min** on a local model.

Smoke-test on a few files first: `S2TW_LIMIT=5 scripts/run_s2tw.sh book.epub`.

When triggered as `/s2tw <file>`: resolve the filename argument to a real `.epub`
path (it may be a bare name, a relative path, or an `@`-reference), confirm the
prerequisites above, then run `run_s2tw.sh` in the background and report progress.

## What run_s2tw.sh does
1. Unzip the EPUB to a work dir (original untouched).
2. `convert.py` — per file: `s2tw` + `s2twp`, line-diff to isolate vocab swaps,
   judge each in its sentence via the LLM, rebuild the file. Writes `swaplog.json`.
3. `report.py` — consistency report (context-split / always-accepted / always-rejected).
4. `finalize.sh` — set `dc:language=zh-TW`, repackage a spec-valid EPUB (mimetype stored-first).
5. Verify: 0 residual simplified chars, entry-count parity, zip integrity.

## Running the slow pass without blocking
Launch in the background and watch the work dir's `part*.html` frontier by **mtime** —
Python stdout buffers when redirected, so the log looks idle even while it runs (lessons #7).
Liveness check: `find <workdir>/extracted -name '*.html' -mmin -3 | wc -l`.

## After conversion — review
Read the consistency report. The **context-split** list (a swap type both accepted
and rejected) is where to spot-check; a lone `accept=1` among many rejects is the
likeliest individual misjudgment. To force a swap type to one verdict book-wide,
sed the rebuilt files before finalize, or add it to an exclusion list and re-run.
`swaplog.json` holds every swap with the LLM's reason + context for audit.

## Tuning
- The judging rubric lives in `SYSTEM_PROMPT` in `convert.py` (proper nouns,
  IT-terms, particle mis-segmentation, valid-TW-vocab — with worked examples). Adjust per genre.
- Non-fiction/technical books: relax the "IT terms are wrong" rule (there they may be correct).
- For lower cost, see the hazard-subset approach in lessons.md ("Scope choice").

## Files
- `scripts/run_s2tw.sh` — end-to-end orchestrator (the entry point)
- `scripts/convert.py` — OpenCC diff + LLM veto, in-place on an extracted dir
- `scripts/report.py` — consistency report over the swap log
- `scripts/finalize.sh` — repackage extracted dir → valid EPUB
- `references/lessons.md` — design rationale + dead-ends (read before changing logic)
