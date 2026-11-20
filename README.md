# industry-daily · 行业日报

每天自动生成一份覆盖 **国内大事 / 政策 / 金融 / 互联网 / AI / 科技 / 开发与开源 / 游戏 / 海外信号** 的行业简报，带数据图与原文链接。

- 工作日 09:30、周末 11:30 各出一期，由 DeepSeek Harness 的定时任务驱动
- 每期产出两份 Markdown（带图 / 纯文本）+ 三张数据图，全部按月份归档
- 本项目是独立 git 仓库，位于 `D:\github\industry-daily`，不依赖 DSH 默认工作区
- 除 DSH 外，Claude Code / Codex / Cursor 等其他 agent 也可接手：先读 [`AGENTS.md`](AGENTS.md)

## 目录结构

```
industry-daily/
├── BRIEF.md              采集与输出规范（唯一口径，改这里就能调日报）
├── AGENTS.md             给其他 agent 的操作约定（读什么、改什么、怎么校验、怎么提交）
├── README.md             本文件
├── requirements.txt      Python 依赖（Pillow）
├── .gitignore / .gitattributes
├── src/
│   └── render.py         出图脚本（Pillow，无 matplotlib 依赖）
├── data/
│   └── YYYY-MM-DD.json   当日出图数据（头条 / 板块计数 / GitHub 榜）
└── reports/
    ├── INDEX.md          报告索引，按日期倒序
    └── YYYY-MM/
        ├── YYYY-MM-DD-行业日报-v2-带图.md
        ├── YYYY-MM-DD-行业日报-v2.md
        └── assets/
            ├── cover.png     封面 + 三条头条
            ├── sectors.png   板块密度
            └── github.png    GitHub 新项目榜
```

## 怎么用

### 出一期新日报

在 DSH 里说一句「出一期今天的行业日报」，或等定时任务触发。执行体是 `BRIEF.md`，包含源清单、抓取预算、选题标准、版式与出图规范。

交给其他 agent 时，让它先读 `AGENTS.md`——那里写清了每日流程、禁止动作和校验命令。

### 只出图（改完 data/*.json 后）

```powershell
cd D:\github\industry-daily
python src\render.py data\2026-11-20.json reports\2026-11\assets
```

任意 Python 3 + Pillow 即可（`pip install -r requirements.txt`）。

输出三个 PNG 路径。JSON 结构见 `BRIEF.md` 第六节。

### 调口径

只改 `BRIEF.md`：加减板块、换源、改条数上限、改版式规则。定时任务的 prompt 只负责「读 BRIEF 并照做」，不需要跟着改。

## 数据与版本

- 报告按 `reports/<YYYY-MM>/` 分月存放，`reports/INDEX.md` 是总索引。
- `data/*.json` 与报告同日期，改完可以重新出图而不动正文。
- 图片入库随报告一起提交，保证历史版本可直接阅读。

## 已知限制

- **无搜索引擎**：只能定点抓固定源，无法检索全网。
- **海外社区不可直连**：X、Facebook、Reddit、Hacker News 在本机网络均失败；「海外信号」板块内容来自中文媒体编译，并在板块开头声明。
- **部分国内源不可用**：36氪（风控）、财联社电报（JS 渲染）、微博热搜（403）、极客公园（403）、`gov.cn` 政策栏目（JS 渲染）。
- **站点改版会打断抓取**：任务结束会报告「哪些源失败」，失败即改 `BRIEF.md` 里的对应条目。

## 定时任务

| 任务 | 时间 | 覆盖窗口 |
|---|---|---|
| 生成行业日报（工作日） | 周一至周五 09:30 | 上一自然日 08:00 至今，周一覆盖三天 |
| 生成行业日报（周末） | 周六、周日 11:30 | 前一日 11:30 至今 |

两个任务都指向本目录下的 `BRIEF.md`，每次在新会话中执行。

---
不构成投资建议。