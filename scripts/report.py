#!/usr/bin/env python3
"""Consistency report over the swap log produced by convert.py.

Surfaces swap types that received BOTH accept and reject verdicts (the ones worth
a human spot-check), plus always-accepted / always-rejected breakdowns and any
LLM-error spans (which defaulted to safe-reject). Usage: report.py swaplog.json"""
import json, sys
from collections import defaultdict

log = json.load(open(sys.argv[1]))
by_type = defaultdict(lambda: {"accept": 0, "reject": 0, "err": 0, "ctx_a": [], "ctx_r": []})
errs = 0
for e in log:
    t = (e["a"], e["b"])
    if "llm-error" in e["reason"]:
        by_type[t]["err"] += 1; errs += 1
    elif e["accept"]:
        by_type[t]["accept"] += 1
        if len(by_type[t]["ctx_a"]) < 2: by_type[t]["ctx_a"].append(e["context"][:45])
    else:
        by_type[t]["reject"] += 1
        if len(by_type[t]["ctx_r"]) < 2: by_type[t]["ctx_r"].append(e["context"][:45])

total = len(log)
acc = sum(v["accept"] for v in by_type.values())
rej = sum(v["reject"] for v in by_type.values())
print(f"=== SUMMARY ===  spans={total}  accept(TW)={acc}  reject(safe)={rej}  llm-errors={errs}")
print(f"distinct swap types: {len(by_type)}\n")

split = {t: v for t, v in by_type.items() if v["accept"] and v["reject"]}
print(f"=== CONTEXT-SPLIT TYPES (both accepted & rejected -- spot-check these): {len(split)} ===")
for t, v in sorted(split.items(), key=lambda x: -(x[1]['accept'] + x[1]['reject'])):
    print(f"  {t[0]} -> {t[1]}   accept={v['accept']} reject={v['reject']}")
    if v["ctx_a"]: print(f"     OK  e.g. {v['ctx_a'][0]}")
    if v["ctx_r"]: print(f"     NO  e.g. {v['ctx_r'][0]}")

print(f"\n=== ALWAYS-REJECTED types (top 20) ===")
for t, v in sorted([(t, v) for t, v in by_type.items() if v["reject"] and not v["accept"]],
                   key=lambda x: -x[1]["reject"])[:20]:
    print(f"  {v['reject']:4d}x  {t[0]} -> {t[1]}")

print(f"\n=== ALWAYS-ACCEPTED types (top 20) ===")
for t, v in sorted([(t, v) for t, v in by_type.items() if v["accept"] and not v["reject"]],
                   key=lambda x: -x[1]["accept"])[:20]:
    print(f"  {v['accept']:4d}x  {t[0]} -> {t[1]}")

if errs:
    print(f"\n=== LLM-ERROR spans (defaulted to safe-reject): {errs} ===")
    for t, v in by_type.items():
        if v["err"]:
            print(f"  {v['err']}x  {t[0]} -> {t[1]}")
