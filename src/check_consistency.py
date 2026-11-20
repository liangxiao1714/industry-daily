#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""日报一致性校验。

用法：
    python src/check_consistency.py 2026-11-20

检查项：
1. 带图版与纯文本版：去掉图片行与空行后，逐行一致（版式标记除外）
2. 各板块条目数 = data/<date>.json 中 sectors 的 count
3. 每个条目含「事实 ——」「影响 ——」与至少一个 http 链接
4. 速览表行数在 8–10 之间

退出码 0 = 全部通过，1 = 有问题（逐条打印）。
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
STATUS_LINE = re.compile(r"\*\*版式\*\*")
ITEM = re.compile(r"^\*\*\d{2}　")
HEADING = re.compile(r"^##\s+[^\s]+\s+·\s+(.+)$")


def read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read().splitlines()


def strip_noise(lines):
    out = []
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("!["):
            continue
        if STATUS_LINE.search(s):
            s = re.sub(r"(带图版|纯文本版|纯文本)", "X版", s)
        out.append(s)
    return out


def main(date):
    ym = date[:7]
    base = os.path.join(ROOT, "reports", ym)
    with_img = os.path.join(base, f"{date}-行业日报-v2-带图.md")
    plain = os.path.join(base, f"{date}-行业日报-v2.md")
    data_path = os.path.join(ROOT, "data", f"{date}.json")

    errors = []
    for p in (with_img, plain, data_path):
        if not os.path.exists(p):
            errors.append(f"缺少文件：{os.path.relpath(p, ROOT)}")
    if errors:
        print("\n".join(errors))
        return 1

    a, b = strip_noise(read(with_img)), strip_noise(read(plain))
    if a != b:
        longest = max(len(a), len(b))
        for i in range(longest):
            la = a[i] if i < len(a) else "<缺失>"
            lb = b[i] if i < len(b) else "<缺失>"
            if la != lb:
                errors.append(f"两版内容不一致，第 {i + 1} 个非空行：\n  带图: {la}\n  纯文: {lb}")
                break
    if any("[![" in x for x in b) or any(x.startswith("![") for x in b):
        errors.append("纯文本版残留图片引用")

    lines = read(with_img)
    counts, cur = {}, None
    items = []
    in_table = False
    table_rows = 0
    for idx, ln in enumerate(lines):
        s = ln.strip()
        m = HEADING.match(s)
        if m:
            cur = m.group(1).strip()
            counts[cur] = 0
            continue
        if cur and ITEM.match(s):
            counts[cur] += 1
            items.append((cur, idx, s))
        if s.startswith("| # |"):
            in_table = True
            continue
        if in_table:
            if s.startswith("|"):
                table_rows += 1
            else:
                in_table = False
    data_rows = max(table_rows - 1, 0)
    if not (8 <= data_rows <= 10):
        errors.append(f"速览表数据行 {data_rows}，应在 8–10 之间")

    with open(data_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    declared = {r["name"]: r["count"] for r in data.get("sectors", [])}
    for name, cnt in counts.items():
        if name not in declared:
            errors.append(f"data json 缺少板块「{name}」的 count")
        elif declared[name] != cnt:
            errors.append(f"板块「{name}」条数不一致：正文 {cnt}，json 声明 {declared[name]}")
    for name, cnt in declared.items():
        if name not in counts:
            errors.append(f"json 声明了板块「{name}」但正文没有该节")

    for sec, idx, _ in items:
        block = "\n".join(lines[idx:idx + 6])
        if "事实 ——" not in block:
            errors.append(f"[{sec}] 条目缺少「事实 ——」：{lines[idx][:40]}")
        if "影响 ——" not in block:
            errors.append(f"[{sec}] 条目缺少「影响 ——」：{lines[idx][:40]}")
        if "](http" not in block:
            errors.append(f"[{sec}] 条目缺少原文链接：{lines[idx][:40]}")

    if errors:
        print(f"[FAIL] {date} 校验未通过（{len(errors)} 项）")
        for e in errors:
            print("  - " + e)
        return 1
    total = sum(counts.values())
    print(f"[OK] {date} 校验通过：{len(counts)} 个板块 / {total} 个条目 / 速览 {data_rows} 行")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python src/check_consistency.py YYYY-MM-DD")
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1]))