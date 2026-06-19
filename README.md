# s2tw — Simplified→Traditional (Taiwan) EPUB converter with an LLM veto

A [Claude Code](https://docs.claude.com/en/docs/claude-code) skill that converts a
Simplified-Chinese (zh-CN) EPUB to Traditional Chinese (Taiwan, zh-TW) **without the
over-conversion that plain OpenCC `s2twp` introduces in prose.**

## The problem

OpenCC's `s2twp` adds a Taiwan *vocabulary* layer on top of character conversion.
That layer is great for software UI but wrong for novels — its dictionary is
IT-biased and it does greedy, meaning-blind substring matching. On a real 4-volume
novel it produced errors like:

| Source (zh-CN) | `s2twp` output | Problem |
| --- | --- | --- |
| 國家**的士**兵 (the nation's soldiers) | 國家**計程車**兵 | `的士`="taxi" matched across the `的`\|`士兵` boundary |
| 梅薩**蒂** (a character's name) | 梅薩**提** | proper-noun corruption — **266 times** |
| 崇拜**對象** (object of worship) | 崇拜**物件** | `對象`→programming "object" |
| 這份**文件** (a signed document) | 這份**檔案** | `文件`→computer "file" |

…while *also* making genuinely correct calls (`信息`→`資訊`, `激光`→`雷射`,
`屏幕`→`螢幕`). So you can't just keep or drop the whole vocabulary layer.

## The approach

1. Run **both** OpenCC configs: `s2tw` (safe, character/variant only) and `s2twp`
   (adds vocabulary). They share byte-identical markup, so a char-level **diff
   isolates exactly the vocabulary swaps** — and every swap is guaranteed to fall
   inside text, never markup (no HTML parser needed).
2. Send each swap, **in its sentence context**, to a **local LLM** (LM Studio,
   OpenAI-compatible — a strong Chinese model like Qwen works well) which decides
   *accept* (use the Taiwan vocab) or *reject* (keep the safe literal form).
3. Rebuild each file from the diff, repackage a spec-valid EPUB, and emit a
   consistency report + full audit log.

## Results (first book: a 4-volume omnibus, ~614k CJK chars)

```
1,387 vocabulary swaps judged · 380 accepted · 1,007 reverted · 0 LLM errors
梅薩蒂 (name) intact 266× / 0 corruptions · 的士兵→計程車兵 bug: 0 · residual simplified: 0
```

~73% of `s2twp`'s swaps were wrong for this novel and got reverted; a blind `s2twp`
run would have shipped over a thousand errors.

## Requirements

- [`opencc`](https://github.com/BYVoid/OpenCC) CLI on `PATH` (provides `s2tw.json`, `s2twp.json`)
- [LM Studio](https://lmstudio.ai/) serving a chat model on `http://localhost:1234/v1`
  (auto-detected; override with `S2TW_MODEL`). A 30B-class Chinese model is recommended.
- Python 3 and standard `zip`/`unzip`. No `lxml`/`bs4`.

## Install

```bash
git clone git@github.com:lin-stephen/skill_s2tw.git ~/.claude/skills/s2tw
```

Claude Code auto-discovers it as the `/s2tw` skill.

## Usage

As a Claude Code skill:

```
/s2tw path/to/book.epub
```

Or directly:

```bash
scripts/run_s2tw.sh "book.epub" ["book [zh-TW].epub"]
# smoke-test on the first few files:
S2TW_LIMIT=5 scripts/run_s2tw.sh "book.epub"
```

Output is written as `<name> [zh-TW].epub` beside the source; the original is never
modified. A full novel takes ~45–70 min on a local model (the LLM judges every swap
in context). The slow pass is safe to background — monitor by file mtime, not stdout.

## Layout

```
s2tw/
├── SKILL.md              # skill manifest (what Claude loads)
├── README.md             # this file
├── references/
│   └── lessons.md        # design rationale + the dead-ends from building it
└── scripts/
    ├── run_s2tw.sh       # end-to-end orchestrator (entry point)
    ├── convert.py        # OpenCC diff + per-swap LLM veto
    ├── report.py         # consistency report over the swap log
    └── finalize.sh       # repackage extracted dir → valid EPUB
```

The most useful read is **[`references/lessons.md`](references/lessons.md)** — it
documents every wrong turn (whole-string diff hangs, reasoning-model output
channels, EPUB packaging rules, why no HTML parser) so they aren't repeated.

## License

No license yet. Without one, default copyright applies (others can view but not
reuse). Add a `LICENSE` file (e.g. MIT) to allow reuse.
