#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""行业日报出图脚本。

用法：
    python render.py <data.json> <out_dir>

data.json 结构（缺省字段自动跳过）：
{
  "date": "2026-11-20",
  "weekday": "周五",
  "issue": "第 001 期",
  "window": "11-19 08:00 → 11-20 14:00",
  "sources": "新闻出版署 · 网信办 · 东方财富 · IT之家 · 量子位 · 百度热搜 · GitHub",
  "headlines": [{"tag": "金融", "title": "一句话头条"}],
  "sectors": [{"name": "国内大事", "count": 5}],
  "github": [{"repo": "owner/name", "stars": 5529, "lang": "Rust", "desc": "一句话"}]
}

输出 cover.png（封面+三条头条）、sectors.png（板块分布）、github.png（GitHub 榜单）。
"""
import json
import os
import sys
from PIL import Image, ImageDraw, ImageFont

W = 1240
M = 72

BG = "#FBFBF9"
INK = "#141414"
MUTED = "#7A7A7A"
ACCENT = "#C2410C"
LINE = "#E3E3DE"
BAR = "#1F1F1F"

FONT_DIR = r"C:\Windows\Fonts"
FONT_REG = os.path.join(FONT_DIR, "msyh.ttc")
FONT_BOLD = os.path.join(FONT_DIR, "msyhbd.ttc")


def font(size, bold=False):
    path = FONT_BOLD if bold else FONT_REG
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.truetype(os.path.join(FONT_DIR, "simhei.ttf"), size)


def text_width(draw, s, f):
    return draw.textbbox((0, 0), s, font=f)[2]


def wrap(draw, text, f, max_w):
    """按宽度折行，兼顾中英文。"""
    lines, cur = [], ""
    for ch in text:
        trial = cur + ch
        if text_width(draw, trial, f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines or [""]


def fit(draw, text, f, max_w, max_lines=None):
    lines = wrap(draw, text, f, max_w)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while text_width(draw, last + "…", f) > max_w and len(last) > 1:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines


def canvas(h):
    img = Image.new("RGB", (W, h), BG)
    return img, ImageDraw.Draw(img)


def hline(d, y, x0=M, x1=W - M, color=LINE):
    d.line([(x0, y), (x1, y)], fill=color, width=1)


def header(d, data):
    f_title = font(46, True)
    f_meta = font(22)
    d.rectangle([M, 62, M + 10, 106], fill=ACCENT)
    d.text((M + 26, 58), "行业日报", font=f_title, fill=INK)
    meta = f'{data.get("date","")}  {data.get("weekday","")}'
    d.text((W - M - text_width(d, meta, f_meta), 74), meta, font=f_meta, fill=INK)
    hline(d, 132)
    kicker = "DAILY INDUSTRY BRIEF　·　政策 / 金融 / 互联网 / AI / 科技 / 开发 / 游戏"
    d.text((M, 156), kicker, font=font(19), fill=MUTED)


def cover(data, out_dir):
    probe = Image.new("RGB", (10, 10))
    pd = ImageDraw.Draw(probe)
    f_num, f_tag, f_title = font(58, True), font(21), font(37, True)
    blocks = []
    for i, h in enumerate(data.get("headlines", [])[:3]):
        lines = fit(pd, h.get("title", ""), f_title, 940, 3)
        blocks.append((i, h.get("tag", ""), lines))
    height = 210 + sum(46 + len(b[2]) * 52 + 34 for b in blocks) + 120
    img, d = canvas(height)
    header(d, data)

    y = 212
    for i, tag, lines in blocks:
        d.text((M, y - 6), f"{i + 1:02d}", font=f_num, fill=ACCENT)
        d.text((M + 110, y + 4), tag, font=f_tag, fill=ACCENT)
        ty = y + 38
        for ln in lines:
            d.text((M + 110, ty), ln, font=f_title, fill=INK)
            ty += 52
        y = ty + 34
        if i < len(blocks) - 1:
            hline(d, y - 18, M + 110)
    hline(d, height - 92)
    f_small = font(18)
    d.text((M, height - 74), f'覆盖 {data.get("window","")}', font=f_small, fill=MUTED)
    d.text((M, height - 46), f'信源 {data.get("sources","")}', font=f_small, fill=MUTED)
    p = os.path.join(out_dir, "cover.png")
    img.save(p)
    return p


def sectors(data, out_dir):
    rows = data.get("sectors", [])
    if not rows:
        return None
    row_h = 58
    height = 168 + row_h * len(rows) + 40
    img, d = canvas(height)
    d.text((M, 48), "板块密度", font=font(32, True), fill=INK)
    d.text((M, 96), "今日各板块收录条数 · 用于判断信息结构是否失衡", font=font(18), fill=MUTED)
    hline(d, 140)
    mx = max(r.get("count", 0) for r in rows) or 1
    f_name, f_val = font(21), font(19, True)
    bar_x0, bar_x1 = M + 168, W - M - 90
    y = 168
    for r in rows:
        name, cnt = r.get("name", ""), r.get("count", 0)
        d.text((M, y + 8), name, font=f_name, fill=INK)
        w = int((bar_x1 - bar_x0) * cnt / mx)
        d.rounded_rectangle([bar_x0, y + 8, bar_x0 + max(w, 4), y + 30], radius=4, fill=BAR)
        d.text((bar_x1 + 18, y + 8), str(cnt), font=f_val, fill=MUTED)
        y += row_h
    p = os.path.join(out_dir, "sectors.png")
    img.save(p)
    return p


def github(data, out_dir):
    rows = data.get("github", [])[:10]
    if not rows:
        return None
    row_h = 62
    height = 186 + row_h * len(rows) + 46
    img, d = canvas(height)
    d.text((M, 48), "GitHub 新项目榜", font=font(32, True), fill=INK)
    d.text((M, 96), "近 7 天创建、按 Star 排序 · GitHub Search API", font=font(18), fill=MUTED)
    hline(d, 140)
    mx = max(r.get("stars", 0) for r in rows) or 1
    bar_x0, bar_x1 = M + 430, W - M - 150
    f_repo, f_lang, f_val = font(20, True), font(17), font(18, True)
    y = 160
    for r in rows:
        name = r.get("repo", "")
        avail = bar_x0 - M - 24
        if text_width(d, name, f_repo) > avail:
            while name and text_width(d, name + "…", f_repo) > avail:
                name = name[:-1]
            name += "…"
        d.text((M, y), name, font=f_repo, fill=INK)
        sub = r.get("lang", "") or ""
        if sub:
            d.text((M, y + 26), sub, font=f_lang, fill=MUTED)
        w = int((bar_x1 - bar_x0) * r.get("stars", 0) / mx)
        d.rounded_rectangle([bar_x0, y + 10, bar_x0 + max(w, 4), y + 26], radius=3, fill=ACCENT)
        s = f'{r.get("stars", 0):,}'
        d.text((bar_x1 + 16, y + 6), s, font=f_val, fill=MUTED)
        y += row_h
    p = os.path.join(out_dir, "github.png")
    img.save(p)
    return p


def main():
    if len(sys.argv) < 3:
        print("usage: python render.py <data.json> <out_dir>")
        return 2
    with open(sys.argv[1], "r", encoding="utf-8") as fh:
        data = json.load(fh)
    out_dir = sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    for fn in (cover, sectors, github):
        p = fn(data, out_dir)
        if p:
            print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())