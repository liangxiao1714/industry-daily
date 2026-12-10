#!/usr/bin/env python3
"""
行业日报静态站点生成器（零外部依赖，纯 Python 标准库）

用法：
    python src/build_site.py [--out _site]

功能：
- 读取 reports/INDEX.md 与 reports/ 下全部 Markdown 报告
- 将每期日报渲染为响应式 HTML 页面，支持 GFM 中文锚点、表格、跨日链接重写与 v2 图片资源
- 首页 index.html 直接展示最新一期日报，侧边栏按月份展示全部历史归档
- 输出到 _site/，供 GitHub Pages 自动部署
"""

from __future__ import annotations

import argparse
import html
import posixpath
import re
import shutil
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple


ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = ROOT / "reports"
INDEX_MD = REPORTS_DIR / "INDEX.md"


@dataclass
class ReportEntry:
    date: str
    edition: str
    count: str
    rel_md: str          # 相对于 reports/ 的 POSIX 路径，例如 2026-12/2026-12-10-行业日报-v3.md
    rel_html: str        # 输出站点内相对路径，例如 reports/2026-12/2026-12-10-行业日报-v3.html
    month: str           # YYYY-MM
    title: str = ""
    is_primary: bool = True


def gfm_slugify(text: str, seen: Dict[str, int]) -> str:
    """与 GitHub Flavored Markdown 一致的标题锚点生成算法（支持中文）。"""
    # 去除行内 Markdown 语法残留
    plain = re.sub(r"`([^`]+)`", r"\1", text)
    plain = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", plain)
    plain = re.sub(r"\*\*([^*]+)\*\*", r"\1", plain)
    plain = re.sub(r"\*([^*]+)\*", r"\1", plain)
    plain = plain.strip().lower()

    out_chars: List[str] = []
    for ch in plain:
        if ch == " " or ch == "-":
            out_chars.append("-")
        elif ch == "_":
            out_chars.append("_")
        else:
            cat = unicodedata.category(ch)
            # 保留字母（含中文 Lo）、数字
            if cat.startswith(("L", "N")):
                out_chars.append(ch)
    slug = "".join(out_chars)
    if not slug:
        slug = "section"
    if slug in seen:
        seen[slug] += 1
        return f"{slug}-{seen[slug]}"
    seen[slug] = 0
    return slug


def parse_index_md() -> List[ReportEntry]:
    """解析 reports/INDEX.md 表格，返回按日期倒序排列的报告列表。"""
    entries: List[ReportEntry] = []
    if not INDEX_MD.exists():
        return entries

    text = INDEX_MD.read_text(encoding="utf-8")
    row_re = re.compile(
        r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*\[[^\]]+\]\(([^)]+)\)\s*\|"
    )
    for line in text.splitlines():
        m = row_re.match(line.strip())
        if not m:
            continue
        date, edition, count, rel_md = (
            m.group(1).strip(),
            m.group(2).strip(),
            m.group(3).strip(),
            m.group(4).strip().replace("\\", "/"),
        )
        src_path = REPORTS_DIR / rel_md
        if not src_path.exists():
            continue
        month = date[:7]
        rel_html = "reports/" + re.sub(r"\.md$", ".html", rel_md)
        entries.append(
            ReportEntry(
                date=date,
                edition=edition,
                count=count,
                rel_md=rel_md,
                rel_html=rel_html,
                month=month,
            )
        )

    # 同一天多版本时，优先把 v3 或带图版作为侧边栏主入口
    seen_dates: Dict[str, ReportEntry] = {}
    for e in entries:
        if e.date not in seen_dates:
            seen_dates[e.date] = e
            e.is_primary = True
        else:
            prev = seen_dates[e.date]
            if ("带图" in e.edition and "带图" not in prev.edition) or (
                "v3" in e.edition and "v3" not in prev.edition
            ):
                prev.is_primary = False
                e.is_primary = True
                seen_dates[e.date] = e
            else:
                e.is_primary = False

    return entries


def rewrite_href(href: str, current_rel_md: str, is_index_page: bool) -> Tuple[str, bool]:
    """
    重写链接地址：
    - 外部链接保持不变，返回 is_external=True
    - 页内锚点 #... 保持不变
    - 指向其他 .md 报告的相对链接改写为对应 .html 路径
    """
    href = href.strip()
    if href.startswith(("http://", "https://", "mailto:")):
        return href, True
    if href.startswith("#"):
        return href, False

    anchor = ""
    path_part = href
    if "#" in href:
        path_part, anchor = href.split("#", 1)
        anchor = "#" + anchor

    # 解析相对于 reports/<current_rel_md> 的目标路径
    cur_dir = posixpath.dirname("reports/" + current_rel_md)
    resolved = posixpath.normpath(posixpath.join(cur_dir, path_part))
    if resolved.endswith(".md"):
        resolved = resolved[:-3] + ".html"

    if is_index_page:
        return resolved + anchor, False

    # 从当前页面（reports/YYYY-MM/xxx.html）计算相对路径
    rel = posixpath.relpath(resolved, cur_dir)
    return rel + anchor, False


def rewrite_img_src(src: str, current_rel_md: str, is_index_page: bool) -> str:
    src = src.strip()
    if src.startswith(("http://", "https://", "data:")):
        return src
    cur_dir = posixpath.dirname("reports/" + current_rel_md)
    resolved = posixpath.normpath(posixpath.join(cur_dir, src))
    if is_index_page:
        return resolved
    return posixpath.relpath(resolved, cur_dir)


def render_inline(text: str, current_rel_md: str, is_index_page: bool) -> str:
    """渲染行内 Markdown：行内代码、图片、链接、加粗、斜体。"""
    placeholders: List[str] = []

    def stash(html_snippet: str) -> str:
        idx = len(placeholders)
        placeholders.append(html_snippet)
        return f"\x00PH{idx}\x00"

    # 1. 行内代码 `...`
    def repl_code(m: re.Match) -> str:
        return stash(f"<code>{html.escape(m.group(1))}</code>")

    text = re.sub(r"`([^`]+)`", repl_code, text)

    # 2. 图片 ![alt](src)
    def repl_img(m: re.Match) -> str:
        alt = html.escape(m.group(1))
        src = html.escape(rewrite_img_src(m.group(2), current_rel_md, is_index_page))
        return stash(f'<figure class="report-figure"><img src="{src}" alt="{alt}" loading="lazy"><figcaption>{alt}</figcaption></figure>')

    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", repl_img, text)

    # 3. 链接 [label](href)
    def repl_link(m: re.Match) -> str:
        raw_label = m.group(1)
        href, is_ext = rewrite_href(m.group(2), current_rel_md, is_index_page)
        label_html = render_inline_simple(raw_label)
        safe_href = html.escape(href, quote=True)
        if is_ext:
            return stash(f'<a href="{safe_href}" target="_blank" rel="noopener noreferrer">{label_html}</a>')
        return stash(f'<a href="{safe_href}">{label_html}</a>')

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", repl_link, text)

    # 4. 转义剩余 HTML 并处理加粗与斜体
    escaped = render_inline_simple(text)

    # 5. 还原占位符
    for idx, snippet in enumerate(placeholders):
        escaped = escaped.replace(f"\x00PH{idx}\x00", snippet)
    return escaped


def render_inline_simple(text: str) -> str:
    s = html.escape(text)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    return s


def is_table_separator(line: str) -> bool:
    s = line.strip()
    if not s.startswith("|"):
        return False
    cells = [c.strip() for c in s.strip("|").split("|")]
    return bool(cells) and all(re.match(r"^:?-{2,}:?$", c) for c in cells)


def split_table_row(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    # 处理转义竖线 \|
    cells = re.split(r"(?<!\\)\|", s)
    return [c.strip().replace(r"\|", "|") for c in cells]


def render_markdown(md_text: str, current_rel_md: str, is_index_page: bool) -> Tuple[str, str, List[Tuple[str, str]]]:
    """
    将 Markdown 渲染为 HTML。
    返回: (html_body, page_title, toc_h2_list[(id, text)])
    """
    lines = md_text.splitlines()
    n = len(lines)
    i = 0
    out: List[str] = []
    seen_slugs: Dict[str, int] = {}
    toc: List[Tuple[str, str]] = []
    page_title = ""

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # 空行
        if not stripped:
            i += 1
            continue

        # 围栏代码块
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: List[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1  # 跳过结束 ```
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(code_lines))}</code></pre>")
            continue

        # 分隔线
        if re.match(r"^([-*_])\1{2,}$", stripped):
            out.append("<hr>")
            i += 1
            continue

        # 标题 H1 - H4
        hm = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if hm:
            level = len(hm.group(1))
            raw_title = hm.group(2).strip()
            slug = gfm_slugify(raw_title, seen_slugs)
            inner = render_inline(raw_title, current_rel_md, is_index_page)
            if level == 1 and not page_title:
                page_title = raw_title
            if level == 2:
                toc.append((slug, raw_title))
            out.append(f'<h{level} id="{html.escape(slug)}">{inner}</h{level}>')
            i += 1
            continue

        # GFM 表格
        if stripped.startswith("|") and i + 1 < n and is_table_separator(lines[i + 1]):
            headers = split_table_row(lines[i])
            i += 2  # 跳过表头和分隔行
            rows: List[List[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_table_row(lines[i]))
                i += 1

            th_html = "".join(
                f"<th>{render_inline(h, current_rel_md, is_index_page)}</th>" for h in headers
            )
            body_rows: List[str] = []
            for r in rows:
                tds: List[str] = []
                for col_idx, cell in enumerate(r):
                    rendered = render_inline(cell, current_rel_md, is_index_page)
                    # 给关注度列加上徽章样式
                    if col_idx == len(r) - 1 and cell in ("高", "中", "低"):
                        badge_cls = {"高": "badge-high", "中": "badge-mid", "低": "badge-low"}[cell]
                        rendered = f'<span class="badge {badge_cls}">{cell}</span>'
                    tds.append(f"<td>{rendered}</td>")
                body_rows.append("<tr>" + "".join(tds) + "</tr>")

            out.append(
                '<div class="table-wrap"><table><thead><tr>'
                + th_html
                + "</tr></thead><tbody>"
                + "".join(body_rows)
                + "</tbody></table></div>"
            )
            continue

        # 引用块 >
        if stripped.startswith(">"):
            quote_lines: List[str] = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            inner = "<br>".join(render_inline(q, current_rel_md, is_index_page) for q in quote_lines)
            out.append(f"<blockquote><p>{inner}</p></blockquote>")
            continue

        # 无序列表 - / *
        if re.match(r"^[-*]\s+", stripped):
            items: List[str] = []
            while i < n and re.match(r"^[-*]\s+", lines[i].strip()):
                item_text = re.sub(r"^[-*]\s+", "", lines[i].strip())
                items.append(f"<li>{render_inline(item_text, current_rel_md, is_index_page)}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue

        # 有序列表 1.
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{render_inline(item_text, current_rel_md, is_index_page)}</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue

        # 独立图片行
        if re.match(r"^!\[[^\]]*\]\([^)]+\)$", stripped):
            out.append(render_inline(stripped, current_rel_md, is_index_page))
            i += 1
            continue

        # 普通段落（合并连续非空普通行）
        para_lines: List[str] = []
        while i < n:
            s = lines[i].strip()
            if (
                not s
                or s.startswith(("#", ">", "```", "|"))
                or re.match(r"^([-*_])\1{2,}$", s)
                or re.match(r"^[-*]\s+", s)
                or re.match(r"^\d+\.\s+", s)
            ):
                break
            para_lines.append(s)
            i += 1
        para_raw = " ".join(para_lines)
        p_cls = ' class="source-line"' if para_raw.startswith("来源：") else ""
        out.append(f"<p{p_cls}>{render_inline(para_raw, current_rel_md, is_index_page)}</p>")

    return "\n".join(out), page_title, toc


CSS_STYLES = r"""
:root {
  --bg: #f8f9fb;
  --surface: #ffffff;
  --surface-alt: #f1f4f8;
  --border: #e5e8ee;
  --text: #1c2430;
  --text-muted: #5b6678;
  --accent: #2563eb;
  --accent-soft: #eff6ff;
  --high-bg: #fef2f2;
  --high-fg: #dc2626;
  --mid-bg: #eff6ff;
  --mid-fg: #2563eb;
  --low-bg: #f3f4f6;
  --low-fg: #6b7280;
  --shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
  --sidebar-w: 260px;
  --toc-w: 210px;
}

[data-theme="dark"] {
  --bg: #0f141c;
  --surface: #161d27;
  --surface-alt: #1e2736;
  --border: #283244;
  --text: #e5eaf2;
  --text-muted: #93a1b5;
  --accent: #60a5fa;
  --accent-soft: rgba(96, 165, 250, 0.14);
  --high-bg: rgba(239, 68, 68, 0.16);
  --high-fg: #f87171;
  --mid-bg: rgba(96, 165, 250, 0.16);
  --mid-fg: #60a5fa;
  --low-bg: rgba(148, 163, 184, 0.16);
  --low-fg: #94a3b8;
  --shadow: 0 1px 3px rgba(0, 0, 0, 0.35);
}

* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  font-size: 15.5px;
  line-height: 1.75;
}

/* 顶部栏 */
.topbar {
  position: sticky;
  top: 0;
  z-index: 40;
  height: 54px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 18px;
  gap: 12px;
}
.topbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.brand {
  font-weight: 700;
  font-size: 16px;
  color: var(--text);
  text-decoration: none;
  white-space: nowrap;
}
.brand span {
  color: var(--accent);
}
.topbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.icon-btn {
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--text);
  border-radius: 8px;
  padding: 6px 10px;
  font-size: 13px;
  cursor: pointer;
  line-height: 1.2;
}
.icon-btn:hover { border-color: var(--accent); color: var(--accent); }
.menu-btn { display: none; }

/* 主布局 */
.layout {
  max-width: 1380px;
  margin: 0 auto;
  display: grid;
  grid-template-columns: var(--sidebar-w) minmax(0, 1fr) var(--toc-w);
  gap: 24px;
  padding: 20px 18px 60px;
  align-items: start;
}

/* 左侧归档 */
.sidebar {
  position: sticky;
  top: 74px;
  max-height: calc(100vh - 94px);
  overflow-y: auto;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
  box-shadow: var(--shadow);
}
.sidebar-title {
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--text-muted);
  margin: 4px 6px 10px;
}
.month-group { margin-bottom: 14px; }
.month-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
  padding: 4px 8px;
}
.nav-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 7px 10px;
  border-radius: 8px;
  color: var(--text);
  text-decoration: none;
  font-size: 13.5px;
  margin-bottom: 2px;
}
.nav-link:hover { background: var(--surface-alt); }
.nav-link.active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}
.nav-meta {
  font-size: 11.5px;
  color: var(--text-muted);
}
.nav-link.active .nav-meta { color: var(--accent); }

/* 正文区 */
.article {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 32px 38px 44px;
  box-shadow: var(--shadow);
  min-width: 0;
}
.article-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 12.5px;
  color: var(--text-muted);
}
.pill {
  display: inline-block;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
  font-size: 12px;
}
.pill-alt {
  background: var(--surface-alt);
  color: var(--text-muted);
  text-decoration: none;
}
.pill-alt:hover { color: var(--accent); }

.article h1 {
  font-size: 26px;
  line-height: 1.3;
  margin: 0 0 18px;
  letter-spacing: -0.01em;
}
.article h2 {
  font-size: 20px;
  margin: 34px 0 14px;
  padding-bottom: 8px;
  border-bottom: 2px solid var(--border);
  scroll-margin-top: 72px;
}
.article h3 {
  font-size: 16.5px;
  line-height: 1.45;
  margin: 24px 0 10px;
  color: var(--text);
  scroll-margin-top: 72px;
}
.article h4 {
  font-size: 15px;
  margin: 18px 0 8px;
  scroll-margin-top: 72px;
}
.article p { margin: 0 0 12px; }
.article ul, .article ol { margin: 8px 0 14px; padding-left: 22px; }
.article li { margin-bottom: 6px; }
.article hr {
  border: none;
  border-top: 1px solid var(--border);
  margin: 26px 0;
}
.article a {
  color: var(--accent);
  text-decoration: none;
}
.article a:hover { text-decoration: underline; }
.article code {
  background: var(--surface-alt);
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 0.9em;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
}
.article pre {
  background: var(--surface-alt);
  padding: 14px 16px;
  border-radius: 10px;
  overflow-x: auto;
  font-size: 13.5px;
}
.article blockquote {
  margin: 14px 0;
  padding: 10px 16px;
  border-left: 3px solid var(--accent);
  background: var(--surface-alt);
  border-radius: 0 8px 8px 0;
  color: var(--text-muted);
}
.source-line {
  font-size: 13.5px;
  color: var(--text-muted);
  padding: 6px 10px;
  background: var(--surface-alt);
  border-radius: 8px;
  margin-top: 8px;
}

/* 表格 */
.table-wrap {
  overflow-x: auto;
  margin: 14px 0 20px;
  border: 1px solid var(--border);
  border-radius: 10px;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
}
th, td {
  padding: 10px 12px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}
thead th {
  background: var(--surface-alt);
  font-weight: 600;
  white-space: nowrap;
}
tbody tr:last-child td { border-bottom: none; }
tbody tr:hover { background: var(--surface-alt); }

.badge {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.badge-high { background: var(--high-bg); color: var(--high-fg); }
.badge-mid { background: var(--mid-bg); color: var(--mid-fg); }
.badge-low { background: var(--low-bg); color: var(--low-fg); }

.report-figure {
  margin: 18px 0;
  text-align: center;
}
.report-figure img {
  max-width: 100%;
  height: auto;
  border-radius: 10px;
  border: 1px solid var(--border);
}
.report-figure figcaption {
  font-size: 12.5px;
  color: var(--text-muted);
  margin-top: 6px;
}

/* 上下期翻页 */
.pager {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-top: 34px;
  padding-top: 20px;
  border-top: 1px solid var(--border);
}
.pager a {
  display: inline-block;
  padding: 8px 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-alt);
  color: var(--text);
  font-size: 13.5px;
  text-decoration: none;
}
.pager a:hover { border-color: var(--accent); color: var(--accent); }

/* 右侧目录 */
.toc {
  position: sticky;
  top: 74px;
  max-height: calc(100vh - 94px);
  overflow-y: auto;
  padding: 12px 14px;
  border-left: 1px solid var(--border);
}
.toc-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--text-muted);
  margin-bottom: 8px;
}
.toc a {
  display: block;
  font-size: 13px;
  color: var(--text-muted);
  text-decoration: none;
  padding: 4px 0;
  line-height: 1.45;
}
.toc a:hover { color: var(--accent); }

.overlay {
  display: none;
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  z-index: 45;
}

@media (max-width: 1120px) {
  .layout { grid-template-columns: var(--sidebar-w) minmax(0, 1fr); }
  .toc { display: none; }
}

@media (max-width: 820px) {
  .menu-btn { display: inline-block; }
  .layout { grid-template-columns: minmax(0, 1fr); padding: 12px 10px 48px; }
  .sidebar {
    position: fixed;
    top: 0;
    left: 0;
    bottom: 0;
    width: 275px;
    max-height: 100vh;
    z-index: 50;
    border-radius: 0;
    transform: translateX(-105%);
    transition: transform 0.2s ease;
  }
  .sidebar.open { transform: translateX(0); }
  .overlay.open { display: block; }
  .article { padding: 20px 16px 32px; border-radius: 10px; }
  .article h1 { font-size: 21px; }
  .article h2 { font-size: 18px; }
}
"""

JS_SCRIPT = r"""
(function() {
  var saved = localStorage.getItem('theme');
  var prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  var theme = saved || (prefersDark ? 'dark' : 'light');
  document.documentElement.setAttribute('data-theme', theme);

  window.toggleTheme = function() {
    var cur = document.documentElement.getAttribute('data-theme');
    var next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('theme', next);
  };

  window.toggleSidebar = function(forceClose) {
    var sb = document.getElementById('sidebar');
    var ov = document.getElementById('overlay');
    if (!sb || !ov) return;
    if (forceClose) {
      sb.classList.remove('open');
      ov.classList.remove('open');
    } else {
      sb.classList.toggle('open');
      ov.classList.toggle('open');
    }
  };
})();
"""


def build_sidebar_html(
    entries: List[ReportEntry],
    active_rel_html: str,
    prefix: str,
) -> str:
    """生成按月份分组的左侧归档 HTML。"""
    primary_entries = [e for e in entries if e.is_primary]
    by_month: Dict[str, List[ReportEntry]] = {}
    for e in primary_entries:
        by_month.setdefault(e.month, []).append(e)

    parts = ['<div class="sidebar-title">历史归档</div>']
    for month, items in by_month.items():
        parts.append(f'<div class="month-group"><div class="month-label">{html.escape(month)}</div>')
        for e in items:
            href = prefix + e.rel_html
            active_cls = " active" if e.rel_html == active_rel_html else ""
            parts.append(
                f'<a class="nav-link{active_cls}" href="{html.escape(href)}" onclick="toggleSidebar(true)">'
                f'<span>{html.escape(e.date)}</span>'
                f'<span class="nav-meta">{html.escape(e.count)} 条</span>'
                f"</a>"
            )
        parts.append("</div>")
    return "\n".join(parts)


def build_page_html(
    entry: ReportEntry,
    entries: List[ReportEntry],
    body_html: str,
    page_title: str,
    toc: List[Tuple[str, str]],
    is_index_page: bool,
    latest_rel_html: str,
) -> str:
    prefix = "" if is_index_page else "../../"
    sidebar_html = build_sidebar_html(entries, entry.rel_html, prefix)

    # 同日期的其他版本（如 v2 带图 / 纯文本切换）
    siblings = [e for e in entries if e.date == entry.date and e.rel_html != entry.rel_html]
    sibling_pills = "".join(
        f'<a class="pill pill-alt" href="{html.escape(prefix + s.rel_html)}">切换：{html.escape(s.edition)}</a>'
        for s in siblings
    )

    latest_badge = '<span class="pill">最新一期</span>' if entry.rel_html == latest_rel_html else ""
    meta_html = (
        '<div class="article-meta">'
        f"{latest_badge}"
        f'<span class="pill pill-alt">{html.escape(entry.date)}</span>'
        f'<span class="pill pill-alt">{html.escape(entry.edition)}</span>'
        f'<span class="pill pill-alt">共 {html.escape(entry.count)} 条</span>'
        f"{sibling_pills}"
        "</div>"
    )

    # 上一期 / 下一期导航（按主列表）
    primary = [e for e in entries if e.is_primary]
    prev_link = ""
    next_link = ""
    for idx, p in enumerate(primary):
        if p.date == entry.date:
            if idx + 1 < len(primary):
                older = primary[idx + 1]
                prev_link = f'<a href="{html.escape(prefix + older.rel_html)}">← 上一期：{html.escape(older.date)}</a>'
            if idx - 1 >= 0:
                newer = primary[idx - 1]
                next_link = f'<a href="{html.escape(prefix + newer.rel_html)}">下一期：{html.escape(newer.date)} →</a>'
            break

    pager_html = f'<div class="pager"><div>{prev_link}</div><div>{next_link}</div></div>'

    toc_links = "\n".join(
        f'<a href="#{html.escape(slug)}">{html.escape(title)}</a>' for slug, title in toc
    )
    toc_html = f'<aside class="toc"><div class="toc-title">本期板块</div>{toc_links}</aside>' if toc else ""

    title_tag = html.escape(page_title or f"行业日报 · {entry.date}")
    home_href = prefix + "index.html"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title_tag} | 行业日报</title>
  <style>{CSS_STYLES}</style>
  <script>{JS_SCRIPT}</script>
</head>
<body>
  <header class="topbar">
    <div class="topbar-left">
      <button class="icon-btn menu-btn" onclick="toggleSidebar()" aria-label="归档菜单">☰ 归档</button>
      <a class="brand" href="{html.escape(home_href)}"><span>●</span> 行业日报</a>
    </div>
    <div class="topbar-actions">
      <a class="icon-btn" href="{html.escape(home_href)}" style="text-decoration:none">最新一期</a>
      <button class="icon-btn" onclick="toggleTheme()" aria-label="切换深浅色">◐ 主题</button>
    </div>
  </header>

  <div id="overlay" class="overlay" onclick="toggleSidebar(true)"></div>

  <div class="layout">
    <nav id="sidebar" class="sidebar" aria-label="历史归档">
      {sidebar_html}
    </nav>

    <main class="article">
      {meta_html}
      {body_html}
      {pager_html}
    </main>

    {toc_html}
  </div>
</body>
</html>
"""


def copy_assets(out_dir: Path) -> None:
    """复制历史报告中的 assets 图片目录到站点输出目录。"""
    for month_dir in REPORTS_DIR.iterdir():
        if not month_dir.is_dir():
            continue
        assets_dir = month_dir / "assets"
        if assets_dir.is_dir():
            dst = out_dir / "reports" / month_dir.name / "assets"
            shutil.copytree(assets_dir, dst, dirs_exist_ok=True)


def build_site(out_dir: Path) -> None:
    entries = parse_index_md()
    if not entries:
        raise SystemExit("未在 reports/INDEX.md 中找到任何有效报告。")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 避免 GitHub Pages 走 Jekyll
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    # 复制历史图片资源
    copy_assets(out_dir)

    latest = next((e for e in entries if e.is_primary), entries[0])

    # 生成每期报告独立 HTML
    for e in entries:
        md_path = REPORTS_DIR / e.rel_md
        md_text = md_path.read_text(encoding="utf-8")
        body_html, page_title, toc = render_markdown(md_text, e.rel_md, is_index_page=False)
        e.title = page_title
        page_html = build_page_html(
            entry=e,
            entries=entries,
            body_html=body_html,
            page_title=page_title,
            toc=toc,
            is_index_page=False,
            latest_rel_html=latest.rel_html,
        )
        dst_file = out_dir / e.rel_html
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        dst_file.write_text(page_html, encoding="utf-8", newline="\n")

    # 生成首页 index.html（直接展示最新一期日报）
    latest_md_text = (REPORTS_DIR / latest.rel_md).read_text(encoding="utf-8")
    idx_body, idx_title, idx_toc = render_markdown(latest_md_text, latest.rel_md, is_index_page=True)
    index_html = build_page_html(
        entry=latest,
        entries=entries,
        body_html=idx_body,
        page_title=idx_title,
        toc=idx_toc,
        is_index_page=True,
        latest_rel_html=latest.rel_html,
    )
    (out_dir / "index.html").write_text(index_html, encoding="utf-8", newline="\n")

    print(f"[OK] 已生成 {len(entries)} 份报告页面，首页指向最新一期：{latest.date} ({latest.rel_md})")


def main() -> None:
    parser = argparse.ArgumentParser(description="生成行业日报静态网站")
    parser.add_argument("--out", default="_site", help="输出目录（默认 _site）")
    args = parser.parse_args()
    build_site(ROOT / args.out)


if __name__ == "__main__":
    main()
