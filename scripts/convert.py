#!/usr/bin/env python3
"""
zh-CN -> zh-TW converter with LLM-vetted vocabulary swaps.

Operates IN PLACE on an extracted EPUB directory (or any tree of text files).

Strategy:
  For each text-bearing file produce two OpenCC conversions:
    A = s2tw   (character/variant only - always safe)
    B = s2twp  (adds Taiwan idiomatic VOCABULARY - desirable but over-eager)
  OpenCC only rewrites CJK codepoints, so A and B share byte-identical markup;
  a char-level diff between them isolates exactly the vocabulary swaps, every one
  of which lies inside text content (markup corruption is structurally impossible
  -> no HTML parser needed). Each swap is judged in its sentence context by a
  local LLM (LM Studio, OpenAI-compatible). accept -> keep s2twp form;
  reject -> revert to s2tw form. The file is rebuilt from the diff opcodes.

See ../references/lessons.md for the dead-ends this design avoids.
"""
import os, re, sys, json, subprocess, difflib, urllib.request, argparse, hashlib

LM_URL = os.environ.get("S2TW_LM_URL", "http://localhost:1234/v1")
MODEL  = os.environ.get("S2TW_MODEL", "")  # "" -> auto-detect first loaded model

TEXT_EXTS = (".xhtml", ".html", ".htm", ".ncx", ".opf")
SENT_SPLIT = re.compile(r"[。！？!?…\n]+|」|』")

SYSTEM_PROMPT = (
    "你是專業的簡體中文(zh-CN)轉繁體中文(台灣, zh-TW)校對員，正在校對一本中文書籍(多為小說/文學作品)。"
    "OpenCC 已自動把簡體詞彙轉成台灣慣用詞彙，但它用最長比對、沒有語意理解，常常出錯。"
    "你會收到一個句子，以及若干「候選替換」：原詞(A) → 台灣詞(B)。"
    "請逐一判斷，在這個句子的語境下，B 是否為正確且保留原意的台灣用詞。\n"
    "判斷原則：\n"
    "1. 若 A 其實是專有名詞(人名/地名)的一部分被誤切，或 B 破壞了人名，→ 拒絕(reject，保留 A)。"
    "例：人名『梅薩蒂』被改成『梅薩提』屬於人名破壞，必須拒絕。\n"
    "2. 若 A 在此語境是一般語意，而 B 是電腦/程式術語(如 對象→物件、文件→檔案、拋出→丟擲、"
    "循環→迴圈、調試→除錯、鏡像→映象、隊→佇、綁定→繫結)，但句子並非在講電腦程式，→ 拒絕。\n"
    "3. 若 A 是『的』字等虛詞被誤切(如 國家的士兵 被切成 的士→計程車)，→ 拒絕。\n"
    "4. 若 A 是成語/固定詞的一部分被誤切(如 包羅萬象 的 萬象→永珍)，→ 拒絕。\n"
    "5. 若 B 確實是該語意在台灣的標準說法(如 信息→資訊、激光→雷射、屏幕→螢幕、軟件→軟體、"
    "鼠標→滑鼠、數據→資料、塑料→塑膠)，且符合語境，→ 接受(accept)。\n"
    "只輸出 JSON，accept_taiwan=true 表示採用 B，false 表示保留 A。"
)

SCHEMA = {
    "type": "json_schema",
    "json_schema": {"name": "verdicts", "strict": True, "schema": {
        "type": "object", "properties": {"verdicts": {"type": "array", "items": {
            "type": "object", "properties": {
                "id": {"type": "integer"},
                "accept_taiwan": {"type": "boolean"},
                "reason": {"type": "string"}},
            "required": ["id", "accept_taiwan", "reason"],
            "additionalProperties": False}}},
        "required": ["verdicts"], "additionalProperties": False}}}


def detect_model():
    global MODEL
    if MODEL:
        return MODEL
    r = json.load(urllib.request.urlopen(LM_URL + "/models", timeout=30))
    # first non-embedding model
    for m in r["data"]:
        if "embed" not in m["id"].lower():
            MODEL = m["id"]
            return MODEL
    raise RuntimeError("no chat model loaded in LM Studio")


def opencc(text, config):
    p = subprocess.run(["opencc", "-c", config], input=text.encode("utf-8"),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("opencc failed: " + p.stderr.decode())
    return p.stdout.decode("utf-8")


def sentence_bounds(text):
    bounds, start = [], 0
    for m in SENT_SPLIT.finditer(text):
        bounds.append((start, m.end()))
        start = m.end()
    if start < len(text):
        bounds.append((start, len(text)))
    return bounds


def find_sentence(bounds, pos):
    for (s, e) in bounds:
        if s <= pos < e:
            return (s, e)
    return (max(0, pos - 30), pos + 30)


def collect_spans(A, B):
    sm = difflib.SequenceMatcher(None, A, B, autojunk=False)
    spans = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "replace":
            spans.append({"i1": i1, "i2": i2, "j1": j1, "j2": j2,
                          "a": A[i1:i2], "b": B[j1:j2]})
    return spans, sm.get_opcodes()


def llm_judge(sentence, swaps, cache):
    key = hashlib.sha1((sentence + "||" + "|".join(s["a"] + ">" + s["b"]
                        for s in swaps)).encode()).hexdigest()
    if key in cache:
        return cache[key]
    listing = "\n".join(f'{i}. 「{s["a"]}」→「{s["b"]}」' for i, s in enumerate(swaps))
    user = (f"句子：\n{sentence.strip()}\n\n候選替換：\n{listing}\n\n"
            f"請針對每個編號回傳 accept_taiwan 與簡短 reason。")
    last = None
    for attempt in range(4):
        body = {"model": MODEL, "temperature": 0 if attempt == 0 else 0.4,
                "max_tokens": 4000,
                "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                             {"role": "user", "content": user}],
                "response_format": SCHEMA}
        req = urllib.request.Request(LM_URL + "/chat/completions",
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            r = json.load(urllib.request.urlopen(req, timeout=300))
            msg = r["choices"][0]["message"]
            # Reasoning models (e.g. Qwen3.x) may place the object in content,
            # reasoning_content, or tool_calls[].arguments. Try all channels.
            tc = msg.get("tool_calls") or []
            tc_args = tc[0]["function"]["arguments"] if tc else ""
            content = ((msg.get("content") or "").strip()
                       or tc_args.strip()
                       or (msg.get("reasoning_content") or ""))
            content = content[content.index("{"):content.rindex("}") + 1]
            data = json.loads(content)
            verd = {v["id"]: (bool(v["accept_taiwan"]), v.get("reason", ""))
                    for v in data["verdicts"]}
            out = [verd.get(i, (False, "missing-default-reject")) for i in range(len(swaps))]
            cache[key] = ([a for a, _ in out], [r for _, r in out])
            return cache[key]
        except Exception as e:
            last = e
    # Conservative default on total failure: reject (keep safe s2tw form).
    cache[key] = ([False] * len(swaps), [f"llm-error:{last}"] * len(swaps))
    return cache[key]


def reconstruct(A, B, opcodes, accept_by_span):
    out = []
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            out.append(B[j1:j2])
        elif tag == "replace":
            out.append(B[j1:j2] if accept_by_span.get((i1, i2), False) else A[i1:i2])
        elif tag == "insert":
            out.append(B[j1:j2])
        elif tag == "delete":
            out.append(A[i1:i2])
    return "".join(out)


def process_file(path, cache, log, use_llm=True):
    raw = open(path, encoding="utf-8").read()
    A = opencc(raw, "s2tw.json")
    B = opencc(raw, "s2twp.json")
    if A == B:
        if A != raw:
            open(path, "w", encoding="utf-8").write(A)
        return 0, 0
    spans, opcodes = collect_spans(A, B)
    bounds = sentence_bounds(A)
    groups = {}
    for sp in spans:
        groups.setdefault(find_sentence(bounds, sp["i1"]), []).append(sp)
    accept_by_span, accepted = {}, 0
    for sb, sps in groups.items():
        sentence = A[sb[0]:sb[1]]
        if use_llm:
            verdicts, reasons = llm_judge(sentence, sps, cache)
        else:
            verdicts, reasons = [False] * len(sps), ["no-llm"] * len(sps)
        for sp, acc, why in zip(sps, verdicts, reasons):
            accept_by_span[(sp["i1"], sp["i2"])] = acc
            accepted += int(acc)
            log.append({"file": os.path.basename(path), "a": sp["a"], "b": sp["b"],
                        "accept": acc, "reason": why, "context": sentence.strip()[:60]})
    open(path, "w", encoding="utf-8").write(reconstruct(A, B, opcodes, accept_by_span))
    return len(spans), accepted


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root", help="extracted epub dir (modified in place)")
    ap.add_argument("--limit", type=int, default=0, help="process only first N files (testing)")
    ap.add_argument("--only", default="", help="substring filter on filename")
    ap.add_argument("--no-llm", action="store_true", help="reject all swaps = pure safe s2tw")
    ap.add_argument("--log", default="swaplog.json")
    args = ap.parse_args()

    if not args.no_llm:
        print("model:", detect_model(), flush=True)

    files = []
    for dp, _, fns in os.walk(args.root):
        for fn in fns:
            if fn.lower().endswith(TEXT_EXTS):
                files.append(os.path.join(dp, fn))
    files.sort()
    if args.only:
        files = [f for f in files if args.only in f]
    if args.limit:
        files = files[:args.limit]

    cache, log = {}, []
    tot_spans = tot_acc = 0
    for k, f in enumerate(files, 1):
        s, a = process_file(f, cache, log, use_llm=not args.no_llm)
        tot_spans += s; tot_acc += a
        if s:
            print(f"[{k}/{len(files)}] {os.path.basename(f)[:40]:40} spans={s:4d} accept={a:4d} reject={s-a:4d}", flush=True)
    json.dump(log, open(args.log, "w"), ensure_ascii=False, indent=1)
    print(f"\nTOTAL spans={tot_spans} accept(TW)={tot_acc} reject(safe)={tot_spans - tot_acc}", flush=True)
    print(f"log -> {args.log}", flush=True)


if __name__ == "__main__":
    main()
