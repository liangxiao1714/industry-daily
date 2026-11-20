# AGENTS.md

面向所有 AI agent（DeepSeek Harness / Claude Code / Codex / Cursor 等）。人类读者请看 [README.md](README.md)。

## 项目是什么

每天产出一期行业简报：9 个板块、约 36 条信息点、两份 Markdown（带图 / 纯文本）+ 三张数据图，按月份归档进 git。

## 开始前必读（按顺序）

1. `BRIEF.md` —— **唯一口径**：板块结构、采集源、抓取预算、选题标准、版式规则、出图管线
2. `reports/INDEX.md` —— 已有报告清单，确认不会覆盖历史
3. 本文件 —— 硬约束与校验方式

## 路径约定

项目根目录：`D:\github\industry-daily`。**所有文件操作都用绝对路径或先 `cd` 到该目录**，不要假设 agent 的默认工作目录在这里。

## 一次标准任务的执行顺序

1. 读 `BRIEF.md`，确认板块、条数区间、抓取顺序
2. 按顺序抓源，总页面数不超过预算（工作日 12 / 周末 9）；失败源记下来，不重试超过 2 次
3. 写 `reports\<YYYY-MM>\<date>-行业日报-v2-带图.md`，图片用 `assets/` 相对路径
4. 生成纯文本版 `<date>-行业日报-v2.md`：删除所有 `![` 开头的行，其余内容逐字一致
5. 写 `data\<date>.json`：`headlines` ≤ 3 条、`sectors` 的 count 必须等于正文实际条数、`github` 取前 9
6. 出图：`python src\render.py data\<date>.json reports\<YYYY-MM>\assets`
7. 校验：`python src\check_consistency.py <date>`，必须输出 `[OK]` 才能继续
8. 在 `reports\INDEX.md` 表头下方插入当日两行
9. 提交：`git add -A; git commit -m "report: <date>"`

## 硬约束

- **只追加，不改历史**：`reports/` 下已存在的文件除当日笔误外不要修改；`INDEX.md` 只加行不删行。
- **不编造**：每条链接必须来自实际抓取；抓不到就写「今日无重大变化」，不要用旧闻补位。
- **事实与判断分离**：每个条目固定三行——`事实 ——`、`影响 ——`、链接。
- **图片只用数据图**：禁止引用网图（版权 + 相关性），图片只能由 `src/render.py` 生成。
- **编码与换行**：UTF-8 + LF（`.gitattributes` 已约束，不要改成 CRLF）。
- **提交信息**：日报用 `report: YYYY-MM-DD`；基础设施/口径改动用 `chore: <短描述>`。不要写中文日期或长句。
- **不碰 `.git` 内部**：不要 rebase / reset 已有提交；需要改历史先问人。

## 校验与自测

```powershell
cd D:\github\industry-daily
python src\check_consistency.py 2026-11-20   # 两版一致性 + 条数 + 链接完整性
python src\render.py data\2026-11-20.json reports\2026-11\assets   # 可重复执行，输出应稳定
```

`check_consistency.py` 会检查：两版除图片行与空行外是否逐字一致、各板块条数是否与 data json 相符、每个条目是否有事实/影响/链接、速览表行数是否在 8–10。

## 出图脚本约定

`src/render.py` 是纯 Pillow 实现（不依赖 matplotlib），中文字体取自 `C:\Windows\Fonts\msyh.ttc`。
输入 JSON 的字段含义见 `BRIEF.md` 第六节。修改渲染逻辑时保持：封面高度自适应、长仓库名自动截断、输出文件名不变（`cover.png` / `sectors.png` / `github.png`）。

## 抓取限制（不要浪费时间）

X / Facebook / Reddit / Hacker News 在本机网络不可直连；36氪、财联社电报、微博热搜、极客公园、`gov.cn` 政策栏目均抓不到正文。详细清单与替代方案见 `BRIEF.md` 第二节末尾。

## 当你被要求「调整日报口径」时

改 `BRIEF.md`，不要改代码，也不要改定时任务的 prompt——除非要改的是「什么时候跑」或「路径」。改完用 `check_consistency.py` 跑一遍最近一期，确认新规则不会让历史报告结构对不上。