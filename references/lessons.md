# s2tw — design rationale & dead-ends to avoid

These are the wrong paths taken while building this workflow. Read before changing
`convert.py` or the prompt — each rule below cost real time to learn.

## Why this skill exists at all (the core finding)
Running OpenCC `s2twp` alone is **wrong for prose**. Its phrase dictionary is
heavily IT/computing-biased and even remaps proper-noun characters. On a real
4-volume novel:
- `蒂→提` silently corrupted a character's name (`梅薩蒂`→`梅薩提`) **266 times**.
- `對象→物件` (object of worship → programming object), `文件→檔案` (a signed
  *document* → computer file), `拋出→丟擲` (energy *hurled* → throw exception),
  `鏡像→映象` (a literal mirror → tech term) — all wrong in fiction.
- Yet `激光→雷射` (laser), `屏幕→螢幕`, `信息→資訊` are genuinely right for sci-fi.

So ~73% of `s2twp`'s vocab swaps were wrong for that book and ~27% were right.
The accept/reject decision is real, mixed, and context-dependent — hence the LLM veto.

## The key trick: diff s2tw vs s2twp
`s2tw` = character/variant conversion only (always safe). `s2twp` = same PLUS the
Taiwan vocabulary layer. Diffing the two outputs isolates **exactly** the
vocabulary swaps and nothing else. Only those go to the LLM; the safe character
layer is applied for free.

## Dead-ends (do not repeat)

1. **Judging bare word-pairs loses the answer.** `的士→計程車` is a perfectly valid
   "taxi" translation in isolation — an LLM shown only the pair *accepts* it. The
   error (`國家的`|`士兵` mis-segmented) is visible **only with the sentence**.
   Always send the containing sentence as context.

2. **Whole-string difflib hangs.** `SequenceMatcher` over two ~600k-char strings
   is far too slow. Both conversions preserve line breaks identically, so diff
   **line by line** (or per text node), not the whole document at once.

3. **No HTML/XML parser needed — and that's a correctness win.** OpenCC only
   rewrites CJK codepoints; tags/attributes/CSS are ASCII and pass through
   byte-identical. So `s2tw(file)` and `s2twp(file)` share identical markup, and
   every diff replace-span is guaranteed to land inside text. Parsing the XHTML
   would add risk, not remove it.

4. **Reasoning models hide the JSON.** Qwen3.x via LM Studio, with a
   `json_schema` response_format, emits the object into `reasoning_content`
   (sometimes `tool_calls[].arguments`) and leaves `content` EMPTY. Reading
   `content` only made all swaps fail-parse and default to reject (0 accepts).
   Read all three channels: content → tool_calls args → reasoning_content.

5. **temperature=0 retries are deterministic.** A parse failure retried at temp 0
   fails identically. Bump temperature on retry (convert.py uses 0 then 0.4).

6. **Default to reject on any unrecoverable error.** Never ship an un-vetted
   `s2twp` swap; keep the safe `s2tw` form. Errors should degrade toward the
   conservative output, not the aggressive one.

7. **Python buffers stdout when redirected.** Background/`> file` runs hide
   progress until a flush. convert.py uses `flush=True`; still, monitor liveness
   via **file mtimes / the frontier filename**, not the stdout log.

8. **EPUB packaging is strict.** The `mimetype` entry must be FIRST and STORED
   (uncompressed); everything else deflated. Wrong order/compression → readers
   reject the file. Also set `dc:language` to `zh-TW`. finalize.sh handles both.

## Scope choice (precision vs cost)
Default is **every occurrence, judged in context** (batched one LLM call per
swap-bearing sentence). For a 4-volume book that's ~1,100 calls / ~1 hour on a
local MoE model, 0 errors. Trade-offs:
- Cheaper alternative: auto-accept known-safe types (`信息→資訊`, `數據→資料`,
  `激光→雷射`) and only LLM the hazard-prone ones (particle-prefixed like `的士`,
  proper-noun chars, IT terms). Fewer calls, slightly less precise.
- The per-occurrence mode can give the *same* swap type different verdicts in
  different sentences (correct behavior). Use report.py's "context-split" list to
  spot-check, and force global reverts if book-wide consistency is preferred.

## Reusable by-product
The rejected swaps (esp. always-rejected types like `蒂→提`, `的士→計程車`,
`文件→檔案`) can be exported as an OpenCC custom-exclusion dictionary so future
books skip the LLM for the known-bad cases entirely.
