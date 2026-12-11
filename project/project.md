# 项目结构与流程 — 越野赛事日历

本文件是这个项目的**详细上手文档**（结构 / 流程 / 改动约定），给 Claude Code 和人类协作者共用。改动项目结构/流程时，请同步更新本文件**和根目录 `CLAUDE.md`（两份内容必须逐字一致）**，并在 [`version/version.md`](../version/version.md) **按日期追加一条重大改动记录**（纯粹的文件位置调整不计入）。简介与用法见根目录 `README.md`（相对链接在 `project/` 与根目录下指向不同，故不写成链接）。

---

## 一、项目目标

每天自动抓取**全量**越野赛事（以中国大陆为主，含港澳台/海外，以及 TORX® / Skyrunning / UTMB World Series 等国际场次；含 2027+）→ 存到唯一数据源 `_race_data.js` → 渲染成 `index.html`（纸艺拼贴 · Paper Collage）→ 部署到 GitHub Pages。

**三条铁律**：
1. **全量**：每天重抓所有能抓的平台，不做人工筛选。
2. **不硬编码**：赛事数据只来自爬虫，绝不手写进代码。
3. **单一数据源**：所有赛事只在 `_race_data.js` 存一份，HTML 不含数据。

---

## 二、总览与数据流

```
[触发] GitHub Actions cron '0 19 * * *'(UTC 19:00 = 北京 03:00)  或手动 Run workflow
   │
   ▼
① 抓取  python crawlers/run_all.py
   ├── zuicool.py     主力（增量：每天全量抓列表，只对变化的抓详情）
   ├── utmb.py        次级（UTMB World Series 全球站，官方 API）
   ├── torx.py        国际（torxtrail.com，意大利 TORX 系列）
   └── skyrunning.py  国际（skyrunning.com / ISF 天空跑，全球 ~165 场，中国境内跳过）
   各爬虫只写 crawl/output/{platform}.json
   │
   ▼
② 合并  python scripts/merge_all.py     ← 唯一写 _race_data.js 的地方
   更新前先备份 → backup/race_data/(本地7份) + data_backup/(入库3份)
   去重 / 修正归属 / 补组别 / 新增 / 重算 status / 标 cancelled / 排序 / 清洗
   → 写 _race_data.js → node 校验语法（失败回滚）
   │
   ▼
③ 渲染  node daily_update.js
   重算 past/upcoming（保留 cancelled）+ 改 index.html 的 const today / 页脚
   index.html 通过 <script src> 读 _race_data.js（shim 模式，HTML 不含数据）
   │
   ▼
④ 提交  git add -A && commit && push → GitHub Pages
```

**三层严格分离，职责边界（务必遵守）**：
- 爬虫**只**产出 JSON，**禁止**直接改 `_race_data.js`。
- `merge_all.py` 和 `daily_update.js` 是**仅有的两个**写 `_race_data.js` 的地方。
- `index.html` 不写数据，只做 UI。

**前端筛选栏**（`index.html`，行间叠加=与）：
```
搜索框（名称/省/市/组别，输入即筛 + 回车）
[状态行]  全部状态 / 未开始 / 进行中 / 已结束                        单选（含今天＝进行中）
[标签行]  全部赛事 / UTMB / TORX / Skyrunning / 黄金联赛 / ITRA / 青少年 / 训练赛   多选
[距离行]  全部距离 / 168+ / 100K+ / 50+                          多选（距离≥阈值，可重叠）
[年份行]  全部年份 / 2026 / 2027…                              单选
[月份行]  全部月份 / 1–12月                                  单选
[省份行]  全部省份 / 各省（港澳台/海外 排最后）                  单选
```

**当前规模**：1359 场（2026:1229 / 2027:130）· 海外 274 · 港澳台 7 · 重复 0。

---

## 三、目录结构

```
F:\RUN\
├── _race_data.js              # ★ 唯一权威数据源（CommonJS module.exports=[...]）
├── index.html                 # ★ 展示页（纸艺拼贴，shim 模式读数据）
├── daily_update.js            # ★ 重算 status + 同步 HTML
├── version/version.md         # ★ 版本记录（按日期倒序，只记重大改动，不含纯文件位置调整）
├── crawlers/
│   ├── run_all.py             # 编排器：顺序跑启用爬虫
│   ├── zuicool.py             # 主力爬虫
│   ├── saihuitong.py          # 赛会通运营方子站（已停用）
│   ├── utmb.py                # 国际：UTMB World Series 全球站（官方 API）
│   ├── torx.py                # 国际：torxtrail.com（意大利 TORX 系列，og:meta 解析）
│   ├── skyrunning.py          # 国际：skyrunning.com（ISF 天空跑，日历表 + 单场页）
│   ├── ahotu.py / ihuipao.py / runninginchina.py  # 已停用（见「已知限制」）
│   └── _lib/                  # 公共工具
│       ├── http.py            # Session + 每 host 限速 1 QPS + retry + UA 池
│       ├── parse.py           # normalize_name / 中文日期归一 / 距离正则
│       ├── province.py        # 省-市-县 映射（split_province_city）
│       ├── tags.py            # tags 推断（infer_tags / tags_from_page）
│       └── wechat.py          # 公众号 / 小程序抽取（extract_wechat / extract_miniprogram）
├── scripts/
│   ├── merge_all.py           # ★ 合并层（核心，~720 行）
│   ├── audit_location.py      # 体检：比对 _race_data.js 与 zuicool 列表卡片的 province
│   ├── fix_tags.py            # 一次性：重算历史条目的 tags
│   ├── backfill_wechat.py     # 一次性：为 zuicool 来源但 wechat 为空的条目补公众号（带页面标题闸门）
│   ├── dedup_by_link.py       # 历史一次性脚本
│   ├── build_themes.py        # ★ 主题构建：读 template/index_base.html 换 <style> → template/themes/
│   └── theme_css/             # 主题样式源
│       ├── base.css           # 结构底线（无设计语言，主题在其上覆盖）
│       ├── alpine.css         # 像素高山（Pixel Alpine）—— 换肤预览，当前未部署
│       └── pixel/clay/glass/photo/collage.css  # 历史留存，不参与构建（paper 无独立 CSS，见 template/themes/）
├── crawl/
│   ├── output/*.json          # 每日爬虫产物（gitignore）
│   ├── state.json             # 增量抓取状态：{last_full, races:{id:{fp,fetched}}}（**要提交**）
│   ├── MISSING_LOG.json       # "连续未抓到"计数（14 天 → cancelled）
│   └── REPORT_YYYYMMDD.md     # 每日合并报告
├── data_backup/               # ★ 每日 _race_data.js 备份，随 git 提交，保留 3 份
├── backup/race_data/          # 本地滚动备份（时间戳命名，保留 7，.gitignore 忽略）
├── domains.json               # saihuitong 爬虫的域名清单（103 个运营方）
├── requirements.txt           # requests / bs4 / pandas / lxml / openpyxl
├── template/
│   ├── index_base.html        # ★ 主题构建基准（index.html 的骨架导出，不含设计语言）
│   ├── index_Bauhaus.html     # 历史设计模板（备用，不参与构建）
│   └── themes/                # 主题产物
│       ├── theme_paper.html   # ★ 当前部署页的源（复制成 index.html 使用）
│       └── theme_alpine.html  # alpine 换肤预览（由 build_themes.py 生成）
├── docs/
│   ├── preview.png            # README 预览图（2832×2024）
│   └── prompt/*.txt           # 各设计风格提示词
└── .github/workflows/daily.yml # 每日自动化
```

---

## 四、数据模型（`_race_data.js` 每条）

```javascript
{ name:"2026京东大境门古长城越野赛byUTMB®",
  date:"2026-09-11",              // YYYY-MM-DD
  endDate:"2026-09-13",           // 可选，多日赛
  province:"河北",
  city:"河北省张家口市桥西区大境门景区",
  distances:[ {d:"100K", climb:"3959m", time:"25h"}, ... ],  // 官方组别，降序
  tags:["utmb"],                  // ∈ {utmb,golden,torx,skyrunning,itra,youth,training}
  status:"past"|"upcoming"|"cancelled",
  link:"https://zuicool.com/event/98816",   // 可选
  wechat:"大境门古长城越野赛",               // 可选，公众号（详情页明写的名称）
  miniprogram:"京东健康",                    // 可选，小程序（仅当页面明写组织方小程序时才有；抓不到就不显示，不拿平台名兜底）
  official:"dajingmen.utmb.world",           // 可选，官网域名（跨平台去重键）
  regDeadline:"2026-02-28 23:59" }          // 可选，报名截止（来自列表卡片）
```

文件格式：`module.exports = [\n  { ... },\n  { ... }\n];`，每条**一行**，2 空格缩进。

**当前规模**（会变，仅供参照）：1359 场（2026:1229 / 2027:130），组别 3385 个（带爬升 1906 / 带关门 1350），33 省（含港澳台/海外），海外 274。

---

## 五、采集层

### 编排器 `crawlers/run_all.py`
顺序跑（不并行，避免互踩），逐个 `import` 并调 `main()`，失败不阻塞。
```python
CRAWLERS = [('zuicool','zuicool'), ('utmb','utmb'), ('torx','torx'), ('skyrunning','skyrunning')]
```

### 主力爬虫 `crawlers/zuicool.py`（增量抓取）

每天**全量抓列表页**（~0.4 MB / 10 秒，很便宜），但**只对"有变化"的赛事抓详情页**。

**① 列表页** `list_page(page, where='')` — `https://zuicool.com/events?type=trail-run[&where=X]&page=N`
- 每页 100 条，解析 `div.event-body` 卡片 → `{id, url, name, date, city, raw, reg_deadline}`
- `reg_deadline`：卡片上就印着"报名截止：02-28 23:59"，**无需进详情**；年份按赛事日期推断（月日早于赛事的算上一年）
- `raw` = 卡片完整文本，用作**变更指纹**（含副标题如"改档九月，新增70KM组"、报名截止、报名状态）
- 地区：`REGIONS = [('', 大陆), ('hkgmac', 港澳台), ('overseas', 海外)]`
  - 同一赛事可能同时出现在多个列表 → 按 id 去重，**港澳台/海外优先于大陆**（修正归类）
  - 海外赛事的 province 统一置为 `海外`

**② 列表收集** `_list_all(session, where, ...)` — 翻页收敛
- 匹配 `date >= MIN_DATE`（`MIN_YEAR='2026'`，即**含 2027/2028…**）
- **连续 2 页无 >= 目标年份的赛事即停**

**③ 增量决策**（核心，见 `crawl()`）
```
state 里没见过该 id（新赛事）且尚未开赛  → 抓详情
state 里见过、但列表指纹变了            → 抓详情
到全量周期(FULL_REFRESH_DAYS=15)且尚未开赛 → 抓详情（兜底"详情页独有变化"）
其余 / 已开赛结束                       → 跳过
```
- 已开赛/结束的赛事**开赛 3 天内仍会重抓**（`STALE_DAYS=3`，赛前/赛中页面还在改组别与关门），超过才永久跳过（现 1359 场里已结束 1160 场，占 8.5 成，直接砍掉）
- 跳过的条目**沿用上一次 `zuicool.json` 的详情字段**（`_load_prev_output()`），保证输出是**完整快照**——否则 `official`/`wechat`/`distances` 会丢，导致合并层去重与 missing 判定失效
- 状态存 `crawl/state.json`：`{last_full, races:{id:{fp, fetched}}}`
- `--full` 参数可强制全量

**④ 详情页** `parse_detail(html)` — 优先解析结构化块 `div.event-desc_lead`：
```
定于2026年9月11日-13日在河北…开赛，设DGW100、CGW70…   ← 首行：日期范围+地点
DGW100：实际距离100km，累计爬升3959米，总关门时长25小时   ← 每组一行
```
- `_parse_lead_block()`：逐行按第一个冒号拆，`_dist_from_label()` 取**官方距离**
  （`DGW100`→100，`八荒六合168K`→168，`100公里组`→100，字母代码+数字 `MGU168`→168），抽累计爬升/关门时长
- **组别行判据**：正文命中 `实际距离|全长|累计爬升|累计上升|关门|限时|组别人数`，**或**标签自身带「组/项目 + 距离」即算
  （后者为「两日赛/组合组」预留：如 `卓越组36KM（两日赛）：同时参加…12公里组+…24公里组`，正文只有赛制说明、距离只在标签里；不加这条整个组会被丢掉）。标签无距离时用 `_body_dist(detail)` 从正文取（`揽胜组：30公里` → 30K，`MGU168…：全长约170公里` → 170K）
- **包块兜底**：lead 块没给出组别时，解析详情页右上角报名包块 `div.event-pkgs` 的 `.pkg2`（`h4.name` 组别名常带距离如 `男子组（6.7公里）`，`small.highlight_short` 含爬升/关门/规模）。**无包块返回 `([], False)`**，绝不把"缺块"当"空组别"
- **距离取整** `_round_km()` = 半向上（`int(x+0.5)`），避开 Python 银行家舍入；有效区间 2–200KM
- **关门时长闸门** `_plausible()`：0.4–72h 且配速 0.15–1.6 h/km。上限 72h 是为 168K/170K 这类百英里级赛事（关门常 48h），上限 40h 会误杀
- 日期范围、地点也从首行抽；其余字段有兜底
- **注意**：绝不全文扫 `km`（曾把"实际距离162.09km""200组名额"当组别）
- **tags**：`tags_from_page(html, name)` — **先删掉侧栏 `.events-list` + nav/header/footer**再扫关键词，否则会误采"相关赛事"里别的赛事名
- **港澳台**：卡片地点写"中国香港 …"，但详情页常写成大陆报名点 → 优先用**卡片地点**定省市（`crawl()` 里判断 `card_city.startswith('香港'/'澳门'/'台湾')`）

**⑤ 输出**：`crawl/output/zuicool.json`，**覆盖列表里见到的全部赛事**（未抓详情的用卡片+上次数据占位）

> 效果：首次全量 ~815 请求 / 14–20 min；之后每天增量 ~12 列表 + 5–60 详情 ≈ 1–2 min。


### 次级爬虫
- **`utmb.py`**（国际 · UTMB World Series 全球站）：调官方 API `utmblive-api.utmb.world` 的 `/event-future` + `/event-utmbworld/history`（各 1 请求，覆盖 2026/2027 两届，共 95 场）。字段 title / tenant / url / country / countryCode / startDateIso|dateStart / raceCategories。
  - `link` = `<url>?year=<年>`：`<tenant>.utmb.world` 是**年无关的赛事官网**，`?year=` 只是给去重用的届次区分符（站点忽略它），否则同一赛事 2026/2027 两届会被 link 去重合成一条。
  - `official` **故意不设**：设了 `drop_claimed_duplicates` 会把自己判成"被他人认领"而删除。
  - 港澳台按 `countryCode` 归 `香港/澳门/台湾`，其余 `海外`；`raceCategories`（100k/50k/20k/100m）→ `100K/50K/20K/100M`。
  - 已有同 utmb 子域的中文条目 → 沿用中文名（`build_alias_map()` 按**完整 host** 索引，因为 API 的 tenant（`mountyun`）与子域 slug（`mount-yun`）拼写不一致）。自检：`python crawlers/utmb.py --selftest`。
- **`torx.py`**（国际）：抓 `torxtrail.com` 首页，正则取 `tor\d+-*` 赛事页链接（当前 5 场：TOR330/450/130/100/30，意大利奥斯塔谷）；每页从 `og:title` / `og:description` 解析名称、日期范围、距离、爬升、关门、起点 —— 正文是 Brizy 拖拽生成，结构不稳定，故走 meta。`province` 统一置 `海外`，`tags` 为 `itra` + `torx`（VDA Trailers 自 2014 年为 ITRA 成员）。名称前缀 `TORX®`，否则页面搜 "TORX" 匹配不到。自检：`python crawlers/torx.py --selftest`。

- **`skyrunning.py`**（国际）：抓 `skyrunning.com/calendar/`（1 请求，HTML 表格：名称/日期/国家/项目/单场页链接），再逐场抓单场页取**距离/垂直爬升/官网域名**。`province` 置 `海外`、`city` = 国家，`tags` = `skyrunning`。
  - **去重策略：中国境内的比赛直接跳过**。zuicool 是中国赛事权威来源，而本站中国场次只有英文名（"Yading SkyRace®" ↔ zuicool「稻城亚丁天空跑」），中英异名靠名称/日期无法判定，跳过是唯一可靠的防重复手段（不丢数据，zuicool 已有）。
  - 小数距离取整（`20,5km` → `21K`，模型只存整数 K）。全量约 138 请求 / 4–6 min（站点较慢）。自检：`python crawlers/skyrunning.py --selftest`。

### 停用平台（已评估，别再加回来）
| 平台 | 原因 |
|---|---|
| `saihuitong` | 扫 102 个运营方域名但产出 **0 场**（站点结构变化，与 zuicool 高度重叠，纯耗时）|
| `runninginchina` | 赛事 100% 与 zuicool 重复（赞助商前缀致名称不一致），且无组别数据 |
| `ahotu` | Cloudflare 拦截，返回 0 字节 |
| `ihuipao` | 列表为 JS 渲染，静态 HTML 无赛事链接 |

---

## 六、合并层 `scripts/merge_all.py`（核心）

`main()` 按序执行（顺序有依赖，别乱调）：

| # | 步骤 | 函数 | 作用 |
|---|---|---|---|
| -1 | **备份** | `backup_data` | 更新前把 `_race_data.js` 复制到 `backup/race_data/`（本地，保留 7）+ `data_backup/`（入库，保留 3）|
| 0 | 跨平台去重 | `drop_claimed_duplicates` | `official` 域名"认领"（来自 zuicool 输出 **∪ 现有 `_race_data`**）后，独立的 utmb 英文条目删除 |
| 1 | 重算 status | `auto_recalc_status` | 只改 status 字段 |
| 1.2 | 修正港澳台归属 | `sync_region_province` | 已有条目若被识别为港澳台（爬虫 province 为港澳台、现有不是）→ 改 province/city |
| 1.25 | 同步省份/城市/日期 | `sync_city_province` | 已有条目与爬虫（同 link）不符 → 以爬虫为准：province、city、**date/endDate**。修正"只在新增时写入、之后永不更新"——错省份、错城市、**改期后日期停在旧的**都由此而来 |
| 1.26 | 同步名称 | `sync_name` | zuicool 列表名更长且（规范化后）包含现有名 → 更新（如「深圳100跑山赛」→「…暨TORX®中国站」）|
| 1.27 | 补 TORX 标签 | `sync_torx_tags` | 名称含 TORX 的条目补 `torx` 标签（tag 只在新增时写入、zuicool 侧粘性，历史条目不会自动补）|
| 1.3 | 同步报名截止 | `sync_reg_deadline` | 把列表卡片上的"报名截止"写入/更新到已有条目 |
| 1.35 | 同步公众号/小程序 | `sync_contact` | 爬虫有新值 → 覆盖（修正历史引号格式漏抓、把"已截止"等按钮词误当公众号）；爬虫无值但库里有值 → 保留；库里的值是按钮/状态噪声且无更好值 → 删除（已下架的历史赛事也会清）；小程序里的平台报名入口（`最酷马拉松报名` 等）视为噪声删除。仅 zuicool 来源参与 |
| 1.5 | 补全组别 | `merge_existing_distances` | 用官方组别更新已有条目，**按组别（距离）逐字段合并**：新有旧无→加、旧有新无→留、都有→用新的但缺的字段沿用旧的。只有 zuicool 允许覆盖。**闸门**：详情页标题与赛事名对不上（link 串了别的赛事）→ 整条跳过并打印出来 |
| 2 | 检测取消 | `detect_missing` + `mark_cancelled` | 连续 **14 天**所有平台没抓到 → `status:"cancelled"`（不删条目），进度存 `crawl/MISSING_LOG.json`。**按"天"累加**（同日多次运行算 1 天）；**已过去的赛事**和**非 zuicool 来源**的赛事不参与统计 |
| 3 | 新增赛事 | `detect_new` + `insert_new_races` | 追加到 `];` 之前；`serialize_new()` 序列化 |
| 3.5 | 最终去重 | `dedupe_final` | 见下 |
| 3.55 | 删已下架重复 | `drop_stale_zuicool_duplicates` | 最酷改期时新建 listing、旧 id 消失 → 库里同赛事两条（日期差 1 天，按 link 和按 (名,日期) 都拦不住）。删掉"已不在列表 + 与在售赛事同名同省 + 日期差 ≤2 天"的那条 |
| 3.6 | 组别降序 | `sort_all_distances` | 100K→50K→30K… |
| 3.7 | 清洗 city | `sanitize_cities` | 去 `\n关注` / `地点` 前缀 |
| 4 | 写+校验 | `node -e require()` | 语法错就回滚 |
| 5 | 报告 | 写 `crawl/REPORT_*.md` | |

**去重防线**（缺一不可）：
1. `link_key`：zuicool 域名统一取 event id（`reg.zuicool.com/123` == `zuicool.com/event/123`）——zuicool 的 link 标识**具体赛事实例**，所以改期仍算同一条（**不要给 link 去重加日期**，否则同一赛事改期会被当成新赛事重复入库）
2. 同 `(name_norm, date)`；再对同日近似名用 `_names_similar`（相似度 ≥0.85 / 一方包含另一方 / **规范化后完全相同**）
3. `_names_similar` **只在"跨来源"时生效**（两边 link host 不同）：同源同日同地点的相似名多是**不同组别**（Skyrunning 的 Mourne SkyUltra / Mourne SkyTrail）
4. `official` 域名认领：中文条目带 `<x>.utmb.world` → utmb 英文条目被 `drop_claimed_duplicates` / `detect_new` 拦下
5. `utmb:<slug>` 判定**带日期**：同一个子域是年无关的赛事官网，2026/2027 两届要各留一条
6. UTMB 全球站的中国/港澳台场次：同日已有「… by UTMB」条目 → 跳过。**最酷的条目常缺 `official` 域名，认领机制兜不住**（如「大蜀道100」），这条是最后的兜底

**配置常量**：
```python
ENABLED_PLATFORMS = {'zuicool', 'utmb', 'torx', 'skyrunning'}   # 只合并这些
PLATFORM_PRIORITY = ['zuicool', 'utmb', 'torx', 'skyrunning']   # 冲突时的优先级
CANCEL_THRESHOLD_DAYS = 14
```

**⚠️ 解析 `_race_data.js` 时**：字符串字段必须用 `((?:[^"\\]|\\.)*)` + `json.loads`
（名称可能含转义引号 `\"`，用 `[^"]+` 会解析错，历史上导致过误标 cancelled）。

---

## 七、展示层 `daily_update.js`

```
1. 取当天 today
2. require('_race_data.js')
3. 重算 status：endDate||date < today ? 'past' : 'upcoming'
   ⚠️ status==='cancelled' 的条目【跳过】，由 merge 负责，别覆盖
4. serializeRace() 规范化写回 _race_data.js
5. 改 index.html：const today（5a）、races 数组（5b shim 模式跳过）、页脚更新时间（5c）
6. new Function() 校验 HTML 内嵌脚本语法
```

**shim 模式**（关键架构）：`index.html` 不内嵌数据，而是
```html
<script>var module = {exports:{}};</script>
<script src="./_race_data.js"></script>
<script>const races = module.exports;</script>
```
好处：HTML 从 750KB 降到 ~37KB，数据只存一份；`file://` 下可用（不受 CORS 限制）。
`daily_update.js` 的 5b 检测到 `const races = module` 就跳过数组替换。

---

## 八、前端 `index.html`

- 纯 UI，无构建步骤，直接打开即可
- 筛选栏：
  - 搜索框（名称/省/市/组别，输入即筛 + 回车确认）
  - **状态行**：「全部状态」/ 未开始 / 进行中 / 已结束 —— **单选**（`进行中` = 赛程区间包含今天）
  - **标签行**：「全部赛事」/ UTMB / TORX / Skyrunning / 黄金联赛 / ITRA / 青少年 / 训练赛 —— **多选**
  - **距离行**：「全部距离」/ 168+ / 100K+ / 50+ —— **多选**（各为「距离≥阈值」：168 / 100 / 50，彼此可重叠）
  - **年份行**：「全部年份」/ 2026 / 2027… —— 单选（从数据动态生成）
  - **月份行**：「全部月份」/ 1–12月 —— 单选
  - **省份行**：全部省份 / 各省 —— 单选，大陆按赛事数降序，**港澳台/海外排最后**
  - 规则：每行首项是「全部…」；**行内**状态单选、标签/距离多选；**行间**叠加（与）；标签行与距离行是**两个独立维度**（`data-group="tag"` / `data-group="dist"`）
- `getStatusFromRace()` 前端也判一次状态：优先返回 `cancelled`；其余按**赛程区间 `[date, endDate]`** 判定——**包含今天 → `进行中`（`open`）**，区间完全在今天之后 → `未开始`，完全在今天之前 → `已结束`。单日赛当天也算「进行中」
- 卡片按月份分组，组别降序展示；卡片显示**报名截止**时间 + `报名中`/`已截止` 徽标（按 `today` 实时判断）；卡片底部「公众号：X」下方再列「小程序：Y」——小程序取数据的 `miniprogram` 字段，**只有页面明写组织方小程序时才显示，抓不到就不显示**（不拿「最酷马拉松报名」等平台名兜底，避免把不知道的答案显示成确定的；爬虫与合并层都有平台名黑名单，历史误写值会被清掉）

### 主题构建 `scripts/build_themes.py`（可选，不影响日常流程）

`index.html` 是唯一的**部署页**，它的样式由当前选定主题决定（现为**纸艺拼贴 · Paper Collage**，整段 `<style>` 内联）。`build_themes.py` 只用于产出**换肤预览版**，不参与部署：

```
python scripts/build_themes.py
→ template/themes/theme_alpine.html
```

- **构建基准是 `template/index_base.html`**，不是 `index.html`。`index.html` 的 `<style>` 已经换成当前主题的样式，若直接拿它再套主题会叠两层；`index_base.html` 是 `index.html` 的骨架导出（截止 2026-11-19 的结构），随 UI 结构变更手工同步。
- **只换 `<style>`**：把唯一一个 `<style>` 块替换成 `theme_css/base.css`（结构底线，无设计语言）+ `theme_css/{slug}.css`（设计语言，覆盖 base），其余逐字保留。生成时强制校验 `<script>` 与 `</style>` 之后的所有内容**逐字一致**，不一致即中断。
- **数据路径**：产物在 `template/themes/`，数据在仓库根，故生成时把 `src="./_race_data.js"` 改写为 `src="../../_race_data.js"`（这是唯一允许的 `<style>` 外改动，记在 `DATA_SRC_FROM/TO`）。
- **当前切换**：部署页 = `template/themes/theme_paper.html`（切换方式：把它整份复制成 `index.html`，再跑 `node daily_update.js` 同步 `const today` / 页脚）。`THEMES` 只构建 alpine（像素高山）；`paper` 的样式直接内联在 `theme_paper.html`，没有独立 CSS；`pixel/clay/glass/photo/collage.css` 仅作留存。生成时只清理 `THEMES` 里的 slug，手工维护的 `theme_paper.html` 不会被删。
- **像素场景实现要点**（`alpine.css`）：场景全由 `background-image` 的 data-URI SVG 叠出（`shape-rendering='crispEdges'`，零渐变零模糊）——天空 5 段硬边色带 `linear-gradient` + 太阳 / 三朵云（no-repeat）+ 远山 / 雪顶近山 / 草甸松树（repeat-x，按 z 序叠）。跑者是 `.hero::after` 的 5×5 像素块 + 约 250 条 `box-shadow` 拼出的 **16 列 × 22 行 = 80×110** 正面跑姿（红头带 / 肤色 / 蓝背心 / 白号码布 / 深色短裤 / 白鞋 + 完整深色外轮廓，两帧交替摆臂迈腿），`pxRun`（12s 线性横穿）+ `pxStride`（桌面 0.30s / 移动 0.64s 逐帧）双动画，锚点 `bottom: 175px`（移动 153px）使双脚正好落在草丛线上；已在正常与 `prefers-reduced-motion: reduce` 两种模式下验证可见。吃豆人（`.geo-deco.tri`）在主题里直接 `display:none`，HTML 不动。
- **纸艺实现要点**（`index.html` 内联样式）：暖奶油纸底 + 纤维噪点 + 剪纸分层拼贴。版头是「穿墙剪纸标题」—— 8 个独立剪纸字由 JS 生成三层卡纸（白纸芯 + 两层错位断面），固定步长（1/240s）半隐式欧拉弹簧从墙后（`translateZ(-22px)`）穿到墙前（`+14px`），按纸面平面裁切实现遮挡；英文纸条用同一套撕口生成器（`torn()`）做撕纸 + 掀起 + 落纸。首屏场景为 `background-image` 叠层 SVG（天空 / 远山 / 雪顶 / 松林 / 拱门 / 剪纸跑者，跑者关节由 CSS 动画连续驱动 + `paperRun` 12s 横穿）。筛选侧栏 `position: sticky`，≤900px 单列。


---

## 九、每日日常流程（无人值守）

### 触发
```
cron '0 16 * * *' (UTC) = 北京 00:00 自动   或   Actions 页手动 Run workflow
```

### 时间线
```
北京 00:00
   ├─ ① 抓取 run_all.py        ~1.5 分钟
   ├─ ② 合并 merge_all.py        ~5 秒
   ├─ ③ 渲染 daily_update.js     ~2 秒
   └─ ④ git commit + push
   ▼
GitHub Pages 重新部署 → 用户看到最新日历
```

### 每天固定发生的事

| 环节 | 做什么 | 频率/条件 |
|---|---|---|
| **抓列表** | zuicool 大陆 12 页 + 港澳台 1 页 + 海外 1 页（~0.5 MB / 15 秒）| 每天全量 |
| **抓详情** | 只抓**新赛事**和**列表指纹变了**的 | 每天，通常 5–60 场 |
| **兜底全量** | 未开赛赛事的详情全抓一遍 | **每 15 天**（`FULL_REFRESH_DAYS`，防详情页独有变化）|
| **备份** | `_race_data.js` 复制一份 | 每次合并前（本地 7 / 仓库 3）|
| **合并** | 去重 / 修正归属 / 补组别 / 新增 / 排序 / 清洗 | 每天 |
| **状态重算** | `endDate < today → past`，否则 `upcoming`（`cancelled` 不动）| 每天 |
| **取消检测** | 连续 14 天没抓到的 zuicool 赛事 → `cancelled` | 累计制，按天 |
| **发布** | 提交 + 推送 → GitHub Pages | 每天 |

> 关键：**每天不必全量抓详情**。列表是"新赛事/变化"的唯一来源（很便宜），详情只为"有变化"的抓。

### `.github/workflows/daily.yml` 步骤
```
Checkout → Node20 → Python3.11 → pip install -r requirements.txt
→ python crawlers/run_all.py    (continue-on-error)
→ python scripts/merge_all.py   (continue-on-error)
→ node daily_update.js
→ git add -A && commit && push（提交身份 Nikiwang92，不用 github-actions[bot]）
→ 提示网页地址（把 Pages URL 写进 Actions 的 notice + Job Summary，方便知道去哪看）
```
`continue-on-error` 保证单平台失败不阻塞整条流水线；`timeout-minutes: 90`；`concurrency: daily-update` 防并发互踩。提交身份固定为 `Nikiwang92 <304613994@qq.com>`——若用 bot 身份，GitHub 会把仓库 Contributors 列表刷满机器人头像。

### 每天不需要人工做的事
- 不用手动触发 / 不用手填数据 / 不用手动改日期（`const today` 自动）

### 人工只需偶尔确认（可选）
1. 看 Actions 是否绿：`仓库 → Actions → Daily Update`
2. 看合并报告 `crawl/REPORT_YYYYMMDD.md`（新增几场 / 有无 cancelled）
3. 失败时重跑一次 `Run workflow` 即可

### 出问题时回滚
```bash
cp data_backup/_race_data_YYYYMMDD.js _race_data.js          # 仓库备份（近 3 天）
cp backup/race_data/_race_data_<时间戳>.js _race_data.js      # 本地备份（近 7 次）
```

### 频率分层一览
```
每天    ：列表全量 + 变化详情 + 合并 + 发布    ≈ 1.5 分钟
每 15 天：额外一次"未开赛赛事"详情全量         ≈ 3–4 分钟
每 14 天：cancelled 判定复查
```

---

## 十、常用命令

```bash
# 抓取（增量：只抓新赛事/列表有变化的，约 1–2 分钟）
python crawlers/zuicool.py

# 强制全量详情（约 15–40 分钟，zuicool 800+ 详情页）
python crawlers/zuicool.py --full

# 跑全部爬虫
python crawlers/run_all.py

# 合并爬虫产物 → _race_data.js
python scripts/merge_all.py

# 重算 status + 刷新 index.html
node daily_update.js

# 本地预览
# 直接用浏览器打开 index.html（无需起服务）

# 从备份回滚（merge_all 每次更新前会自动备份）
cp data_backup/_race_data_20260911.js _race_data.js          # 仓库备份（14 天内）
cp backup/race_data/_race_data_20260911_100226.js _race_data.js   # 本地细粒度备份（7 份内）
```
> 增量状态存在 `crawl/state.json`。想重来一次全量：删掉它再跑即可。
> 备份策略：`backup/race_data/`（本地，保留 7，不入库）+ `data_backup/`（入库，保留 3）。

**Windows 本地注意**：设 `PYTHONIOENCODING=utf-8`（控制台默认 GBK 会报编码错）。

---

## 十一、关键约定（改代码前必读）

1. **不要硬编码赛事数据**。任何赛事信息都应来自爬虫，绝不手写进 `_race_data.js` 或 HTML。
2. **改结构先改本文件**。新增/删除爬虫、改变数据模型、调整流程，同步更新本文件（`project/project.md`）**和根目录 `CLAUDE.md`——两份必须保持一致**（`cp project/project.md CLAUDE.md`），并在 `version/version.md` 按日期追加一条记录——**只记重大改动**（新增/停用数据源、改数据模型或流程、UI 功能、批量数据修复等）；**单纯的文件位置调整不计入**。
3. **tags 只从"赛事自身内容"推断**（名称 + 详情页自身区块），绝不扫整页——侧栏有别的赛事。
4. **组别只取官方整数 K**（`100K/70K`），丢弃小数实际距离（`102.85km`）。
5. **距离排序统一降序**；status 只有 `past/upcoming/cancelled` 三个值。
6. **改 `_race_data.js` 前先想清楚谁在写**——只有 `merge_all.py` 和 `daily_update.js` 可以写。
7. 提交前跑一遍 `merge_all.py` + `daily_update.js`，确认两者都无报错、`node -e require()` 通过。

---

## 十二、已知限制与坑

- **UTMB 全球站的 link 是年无关的系列官网**：`<tenant>.utmb.world` 同属一个赛事的所有届次，故爬虫用 `?year=` 做届次区分符。**不要用"link + 日期"做去重**——zuicool 的 link 是具体赛事实例，加日期会让"改期"变成"新增重复"（踩过：一次 merge 多出 68 条改期重复）。
- **UTMB 全球站中国区可能有 2 条残留**：`2026安踏冠军·大连100越野赛` 在 zuicool 有两个 event id（`12996` / `32619`）、日期差一天，同 `(name_norm,date)` 与同日近似名都覆盖不到。属历史数据问题。
- **`Ultra-Trail Mogan by UTMB®` 在中国但 `province` 记成 `海外`**：zuicool 未收录该赛事，`country` 只有 "China"，无法定位省份。同类问题只在"中国赛事未上最酷网"时出现。
- **模糊去重只在"跨来源"时生效**：`dedupe_final` 的同日近似名合并、`detect_new` 的近似名跳过，**都要求两边 link host 不同**。同源（同平台）同日同地点的相似名，多是同场赛事的**不同组别/不同赛事**（如 Skyrunning 的 Mourne SkyUltra 与 Mourne SkyTrail 同日同地），合并会误删。加平台前务必保留这个 host 判断。

- **JS 数组空洞会静默传染**：`_race_data.js` 是"一行一条"的数组字面量，若出现连续两个逗号（`,,`）就产生空洞（`length` 比对象数多）。`Array.map/join` 会把空洞当空串保留，所以空洞不会自愈、且会一路传下去（`daily_update` 也修不掉）。`insert_new_races` 已加"head 已带尾逗号则不再补"的保护；手工删行时注意别留下孤立 `,` 行。校验：`node -e "const a=require('./_race_data.js');let h=0;for(let i=0;i<a.length;i++)if(!(i in a))h++;console.log(a.length,a.filter(x=>x&&x.name).length,h)"`（三个数应满足 length == 对象数，空洞 0）。
- **同步类步骤前必须重新解析 `existing`**：`auto_recalc_status` / `merge_existing_distances` 会重写行内容，之后仍拿旧的 `_raw` 去 `src.replace` 会**静默失败**（日志却照记"已修正"）。`main()` 里每次同步前都 `existing = _reparse()`。
- **zui 的 event id 偶有复用**：同一条 link 的页面可能已经变成**另一场赛事**（如 35355 从「XTERRA太湖」变成「北京户外轨迹训练营」）。`parse_detail` 会带上 `page_title`，爬虫比对后给 `title_ok`；`merge_existing_distances` 拿它做闸门、`sync_city_province` 也要求两边名字有共同片段，避免把别的赛事的地点/日期覆盖进来。
- **`detect_missing` 按名匹配，改名会误判**：运营方改名后（「漓江越野跑」→「第九届漓江越野跑」）名字对不上 → 连续 14 天"抓不到" → 误标 `cancelled`，而且**没有复活路径**。现在 `_still_listed()` 兜底按「±2 天 + 同省 + 名称高度相似/有共同词」判定，且已取消的重新抓到会**复活**。
- **`MISSING_LOG` 必须按"天"累加**：曾按"每次运行"累加，一天内反复跑 merge 把 days 刷到 14 → 36 场被误标 `cancelled`（靠 `data_backup/` 一键回滚救回）。改 `detect_missing` 时务必保留 `last_missing != today` 的判断。
- **missing 统计只覆盖"未过去 + zuicool 来源"的赛事**：① 已结束的赛事会从 zuicool 列表自然下架，统计它们会导致 14 天后被误标 cancelled；② 非 zuicool 来源（官网/tsaigu/ninghai100 等）永远不会出现在 zuicool 列表里，统计它们会被永久误判为 missing。
- **每次更新前会自动备份**：`backup/race_data/`（本地 7 份）+ `data_backup/`（入库 3 份）；出问题直接 `cp` 回滚。
- **`_race_data.js` 是唯一数据源**：历史备份 `_race_data_v1.js` 已删除；现在以线上数据为准增量更新。当前 1359 场。
- **增量抓取依赖 `crawl/state.json`**：它必须随仓库提交，否则 CI 每次都会当成"首次"全量抓。若 state 丢失，删掉它重跑一次全量即可。
- **增量跳过的条目必须沿用上次详情字段**（`_load_prev_output()`）：否则 `official` 丢失 → 合并层判不出"已认领官方站点" → utmb 英文重复会重新冒出来（踩过）。
- **港澳台赛事**：zuicool 的**大陆列表里本来就有**（如香港100、香港狂野），但详情页地点常写成大陆报名点，导致 `province` 被误判。修正靠：① 卡片地点"中国香港…"优先；② `split_province_city` 仅当**以**港澳台开头才算（避免"炮台湾"误判）。
- **海外赛事**已接入（`REGIONS` 含 `('overseas','海外')`）：zuicool 海外越野赛 2026/2027 各仅 1 场，量少。
- **zui 详情页无 `ETag`/`Last-Modified`**（且 `Cache-Control: no-store`），无法用 HTTP 304 做增量，只能靠"列表指纹 + 定期全量"。
- **12 条无组别**：多为"拟定…敬请期待"的未定档赛事，页面本身没组别，后续抓取会自动补。
- **saihuitong 已停用**：扫 102 个运营方域名产出 0 场，从 `run_all.py` 移除。`domains.json` 保留备用。
- **MISSING_LOG 的 key 是 `normalize_name` 结果**：曾出现含转义引号的赛事名被解析成 `\` 等脏 key，已清理，但改解析逻辑时需回归验证。
- **`crawl/output/` 是 gitignore**：CI 每次重新生成；本地调试时注意别把旧 JSON 当新数据。
- **`.nojekyll` 必须存在**（仓库根目录）：GitHub Pages 默认用 Jekyll，会忽略以 `_` 开头的文件（`_race_data.js` 因此 404，页面空白）。删掉它就等于关掉"数据文件发布"。
- **首次全量抓取较慢**（zuicool 800+ 详情页，1 QPS 限速 + 站点限流），CI 里 `continue-on-error` 保证单平台失败不阻塞。
