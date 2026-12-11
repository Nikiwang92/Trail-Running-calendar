# 版本记录

按**日期倒序**，每次**重大改动**记一条（新增/停用数据源、改数据模型或流程、UI 功能、批量数据修复等）。**单纯的文件位置调整不计入。** 改流程/结构时同步更新 [`project/project.md`](../project/project.md) 与根目录 `CLAUDE.md`（两份逐字一致）。

---

## 2026-12-11

- **修「2027安踏冠军腾冲高黎贡超级山径赛」无爬升/关门**：详情页 lead 块的组别标签是纯字母代码（`MGU168高黎贡超级山径`），距离只写在正文「全长约170公里」——旧解析器既不认这种标签、`RE_BODY_DIST` 也没有「全长」关键词，整场组别为空。修法：`_dist_from_label` 新增字母代码+数字匹配（`MGU168`→168），`RE_BODY_DIST` 加「全长」，组别行判据加「全长」，`_plausible` 关门上限 40h → **72h**（168K/170K 百英里级关门常 48h，40h 会误杀）。结果为 168K/48h、120K/32h、80K/22h、55K/12.5h、35K/8.5h、15K/4h，全部带爬升。
- **小程序字段加平台名黑名单**：增量跳过的历史条目沿用了旧解析产物，把页面「报名渠道」里的平台自身入口「最酷马拉松报名」当组织方小程序写进了 4 条数据。`crawlers/_lib/wechat.py` 新增 `MINIPROGRAM_PLATFORM_BLACKLIST`（最酷马拉松报名 / 最酷 / 马拉松报名 / 我要赛 / 爱燃烧），`merge_all.py` 的 `sync_contact` / `serialize_new` 同步过滤并清掉历史值。现存小程序只剩真正明写的组织方小程序（京东健康 / 隆景赛事）。
- **赛事卡片新增「小程序」，并把公众号漏抓修好**：数据模型加可选字段 `miniprogram`（小程序名称），前端卡片在「公众号：X」下方再列「小程序：Y」。**只显示页面明写的组织方小程序**（`crawlers/_lib/wechat.py::extract_miniprogram`，如「京东健康」「隆景赛事」）；**抓不到就不显示，不拿「最酷马拉松报名」等平台名兜底**——兜底会把"不知道"显示成确定答案（实测「户外特工2027黄山西宏越野春季赛」的组织方小程序「化元」在最酷赛事页/报名页/官方推文里都不存在，页面报名方式就是 reg.zuicool.com）。`index.html` / `template/themes/theme_paper.html` / `template/index_base.html` 三处同步。
- **公众号解析重写（漏抓根因）**：旧规则要求「公众号：」后直接跟名称，漏掉引号包名（`官方公众号：“西宏168”`）、方括号包名（`微信公众号：【脚度体育】`）、`【公众号】名称`、`关注微信公众号 X`、`官方微信平台：X` 等写法；且把「已截止」「点此报名」等按钮词误当公众号写进数据。新解析按 7 级优先级匹配，名称允许空格（`永不止 山野户外`）、纯英文（`XTERRA`/`FKT Sports`），并排除纯数字/电话、引导句（`后续详情敬请关注微信公众号 X` 取 X）、动词开头文案。`crawlers/zuicool.py::parse_detail` 同时输出 `wechat` 与 `miniprogram`。
- **合并层新增 `sync_contact`（1.35）**：zuicool 有新值 → 覆盖；无值但库里有值 → 保留；库里的按钮/状态噪声且无更好值 → 删除（已下架的历史赛事也会清）。`parse_races_text` / `serialize_new` / `daily_update.js::serializeRace` 均支持 `miniprogram`。
- **一次性回填 `scripts/backfill_wechat.py`**：为 zuicool 来源但 `wechat` 为空的 102 条历史赛事重抓详情页补公众号（带页面标题闸门防 event id 复用串库）。结果：新增 **95 条**（925 → 1048 条有效，删掉 36 条「已截止」噪声）。剩余 7 条页面确实只写电话/客服微信（如「2026蔷薇猎野·女子跑山赛」），无公众号可补。
- **数据回填**：`zuicool.py --full` 重抓 127 场未开赛详情 → `merge_all.py` → `daily_update.js`。**未开赛的 zuicool 赛事公众号缺失为 0**。规模 **1334 → 1355 → 1359 场**（2026:1229 / 2027:130），组别 3385（带爬升 1906 / 带关门 1350），海外 274，港澳台 7，数组空洞 0。README / CLAUDE.md / project.md 的规模与来源数字同步（最酷 1034 → 1038）。

---

## 2026-12-01

- **README 预览图换成纸艺版**：`docs/preview.png` 用新 `index.html` 重截（1416×1012 @2x = 2832×2024，256 色调色板压缩到 1.4 MB，旧图 273 KB 但内容是旧设计）。中英文 README 的预览图指向同一文件，无需改动。
- **README 数据规模同步到实际**：徽章 `1100+` → `1300+`；规模表 **1124 → 1334 场**（2026: 1225 / 2027: 109）、港澳台 6 → 7、海外 233 → 274、组别 2779 → 3308（爬升 1449 → 1841 / 关门 876 → 1282）；来源表 最酷 841 → 1013、Skyrunning 136 → 164、UTMB 93 → 106（TORX 仍 5 场）。中英文两份都改。
- **仓库贡献者列表去掉 claude 与 github-actions[bot]**：GitHub 的 Contributors 来自提交历史而非 README，故用 `git filter-branch` 重写全部 126 个提交——作者/提交者统一改为 `Nikiwang92 <304613994@qq.com>`，并删掉 7 条 `Co-Authored-By: Claude` 尾注；随后 `push --force-with-lease` 覆盖 main（重写前用 `git bundle` + `.git` 目录整份备份到 `%TEMP%`）。`daily.yml` 的 CI 提交身份同步改为 Nikiwang92，今后不再产生 bot 提交。注意：所有 commit SHA 已变化，旧克隆需重新拉取。

---

## 2026-11-30

- **部署页换成「纸艺拼贴 · Paper Collage」（`index.html`）**：原页面备份到 `backup/index_paper_20261127/index_before_paper.html`（本地，不入库），`template/themes/theme_paper.html` 整份覆盖成 `index.html`（149 KB，`<style>` 内联，数据仍走 shim `<script src="_race_data.js">`）。视觉要点：暖奶油纸底 + 纤维噪点 + 剪纸分层拼贴；版头为「穿墙剪纸标题」——8 个独立剪纸字三层卡纸（白纸芯 + 两层错位断面），固定步长 1/240s 半隐式欧拉弹簧从 `translateZ(-22px)` 穿到 `+14px`，按纸面平面裁切实现遮挡；英文纸条用同一套撕口生成器（`torn()`）做撕纸 + 掀起 + 落纸；首屏场景为叠层 SVG（天空 / 远山 / 雪顶 / 松林 / 拱门 / 关节驱动的剪纸跑者 + `paperRun` 12s 横穿）；筛选侧栏 `position: sticky`，≤900px 单列。Playwright 实测 1334 张卡、12 个月份分组、无 JS 报错；筛选全部正确，390px 无横向滚动。
- **`build_themes.py` 构建基准改为 `template/index_base.html`**：原来直接读 `index.html` 的 `<style>` 再替换主题 CSS，但 `index.html` 的样式现在就是某个主题，再套主题会叠两层。新增 `template/index_base.html` 作为骨架导出（不含设计语言，随 UI 结构变更手工同步），`build_themes.py` 只读它。产物仍是 `template/themes/theme_alpine.html`，与改动前逐字节一致（`diff` 0 行）。
- **数据更新**：`run_all.py` 全量跑（zuicool 1007 / utmb 112 / torx 5 / skyrunning 164）→ `merge_all.py`（新增 57、改名 3、状态重算 84、报名截止 36、组别清理 3 场）→ `daily_update.js`。**1278 → 1334 场**（2026: 1225 / 2027: 109），组别 3308，海外 274，港澳台 7，数组空洞 0。注：CI 在 11-21～11-30 每夜已自行跑过一次合并，最终以 CI 产物为准，本地的两次抓取结果与其只差 4 场（2 场日期更正 + 2 场新增），已按 CI 版覆盖。

---

## 2026-11-24

- **首屏场景补齐（`alpine.css`）**：修复"太阳没有 / 像素分隔线没有 / 高山没有 / 草地只是一排绿点"。场景层现有 9 层 `background-image` 按 z 序叠：扫描线（`repeating-linear-gradient` 每 16px 一条 2px 亮线）→ 太阳（128×128 像素 SVG，`no-repeat`，`right 6% top 16px`）→ 三朵云（112×32，`no-repeat`，横向错开）→ 雪顶近山（256×96，`repeat-x`，`bottom 72px`）→ 远山（320×80，`repeat-x`，`bottom 84px`，压暗退景深）→ 草甸 + 松树（240×72，`repeat-x`，贴底）→ 天空 5 段硬边色带。`::before` 再加一行贴地草叶颗粒（64×8，`repeat-x`，`bottom 64px`），草甸不再是孤立的一排点。
- **跑者整体重做（`alpine.css`）**：原来是 8×8 块拼的 56×64 四帧剪影，缩小后看不出是人。现改为 **16 列 × 22 行 × 5px = 80×110** 的正面跑姿，首帧 253 个 `box-shadow` 像素格：红头带 / 肤色脸 + 两只眼睛 / 蓝背心 + 白号码布 / 深色短裤 / 两条腿 / 白色跑鞋，外圈一整圈深色描边保证在任何背景上都有剪影；`pxStride` 两帧交替摆臂迈腿，桌面 `0.30s`、≤900px `0.64s`，位移仍由 `pxRun`（12s 线性）负责。锚点 `bottom: 175px`（移动 `153px`）——按"影子拼图挂在元素下方"算出实际底边 = hero 底 292px − 70px = 222px，正好压在草叶线（`bottom: 64px` + 8px 高 = 220px）上，不被 `.hero { overflow: hidden }` 裁掉。
- **修复跑者第二帧不生效**：`@keyframes pxStride` 两个关键帧块的 `box-shadow` 像素列表最后一项**多留了逗号**（`75px 105px 0 #26180e,` 直接跟 `}`）。CSS 解析器遇到这个悬空逗号会整条声明作废，于是 `50%, 100%` 帧没有任何 `box-shadow`，两帧动画实际只有一帧（实测两次采样都是 253 格）。去掉末尾逗号后为 253 / 254 格交替，`getAnimations()` 逐帧采样可观测到两种 shadow（9233 / 9271 字符）。
- **月份横幅实色**：`.month-header` 用不透明木色 `var(--bark)`（`rgb(138,90,51)`）+ `3px` 深木色描边 + `4px 4px 0` 硬投影，`position: sticky; top: 0; z-index: 60`。逐一探针 12 个月份，背景色全部是同一个不透明值，不存在半透明。
- **赛事卡头部底色统一**：11 月之后"看起来透明"的根因是**已结束赛事用了另一套配色**——`.race-card.past .race-date-badge` 原为 `#6d5d47`（灰褐）+ `#efe3cd` 文字，与未开始卡片的 `var(--bark)` 木色并排出现，视觉上像是底色消失了。现已删除这条覆盖，1278 张卡片的日期栏全部统一为不透明的 `var(--bark)` = `rgb(138,90,51)` + 金色文字；已结束与未开始的区分改由卡片**外框与投影**（`#8a7a63`）承担。
- **按钮描边补齐**：`.filter-btn / .year-btn / .month-btn / .province-btn` 统一 `2px solid var(--bark)` 完整矩形描边 + `border-radius: 0` + `2px 2px 0` 硬投影，四角闭合（像素风不留圆角缺口）；hover 变太阳金并位移 1px，active 下压清投影，选中态金底 + 深木色描边。
- 验证：`build_themes.py` 重新生成 `template/themes/theme_alpine.html`（101.1 KB），`<script>` 与 `</style>` 之后内容逐字校验通过。

---

## 2026-11-19

- **筛选栏重组（`index.html`）**：状态行首项「全部」→「全部状态」（`data-filter="all"` 不变，行为不动）；标签行首项「全部」→「全部赛事」；把 `168+ / 100K+ / 50+` 从标签行拆出成独立的**距离行**（`data-group="dist"`，首项「全部距离」，多选、与标签行并列叠加）；年份行与月份行首项分别改为「全部年份」「全部月份」。`applyFilters()` 改为 `tagSel`（标签，OR）与 `distSel`（距离阈值 168/100/50，OR）两个独立维度分别求交集；`activeFilterCount()` 与 `.province-nav` 的末尾无边框规则同步调整（原 `.filter-nav:last-of-type` 已不可靠）。
- **主题构建脚本定稿（`scripts/build_themes.py`）**：只换 `index.html` 的 `<style>`（=`theme_css/base.css` + 主题 CSS），`body` 与所有内联 `<script>` 逐字保留，生成时强制校验。产物落在 `template/themes/`，数据路径相应退两级（`./_race_data.js` → `../../_race_data.js`）。`THEMES` 现为 `('alpine', '像素高山 · Pixel Alpine')` 一项；glass / clay / photo / collage 的 CSS 仅作历史留存，不再参与构建。
- **像素主题终点拱门重做（`pixel.css`）**：拆成"门后(z1) / 门前(z3)"两层，跑者(z2) 从中间穿过。近端立柱三格宽（两格橄榄 + 一格金边）、贴地、实色并压在跑者前面；远端立柱同样三格宽但整体压暗为深棕/暗橄榄，退进景深。横梁 = 2 格红白棋盘 + 1 格金色顶沿，中段上拱一格、左半段压暗。梁底沿压在 78px，跑者头顶 70px —— **只留 8px 空隙**。`.stats-bar` 的 `z-index` 保持 `auto`（否则栅格子项自建层叠上下文会把两层拱门锁进同一层，遮挡关系失效）。≤900px 时两层一并隐藏。
- **hero 头部压缩（`pixel.css`）**：`.hero` 内边距 `34/152px` → **`20px … 80px`**、`.stats-bar` 上外边距 22 → **14px**、`.stat-item` 内边距 `11px 18px 9px` → **`8px 16px 7px`**、`.hero p` 上外边距 20 → **12px**。1440px 下 hero 高 **383 → 340px**（1200px：373 → 330px）；副标题「TRAIL RUNNING EVENTS」底边距 hero 底 86px = 跑者头顶上方 **约 16px**，不再空一大截。900px 断点不动（265px）。随后再压缩一档：主标题字号 `clamp(2rem, 3.9vw, 3.2rem)` → **`clamp(1.75rem, 3.4vw, 2.8rem)`**，`.stats-bar` 上外边距 14 → **8px**（标题与统计块间距 14 → 8px），1440px hero 高 **340 → 320px**。再压一档：hero 内边距 `20/80px` → **`14/72px`**、`.stats-bar` 上外边距 8 → **6px**，1440px hero 高 **320 → 304px**（副标题距跑者头顶 16 → 8px）。
- **新主题「像素高山 · Pixel Alpine」（`scripts/theme_css/alpine.css`，产物 `template/themes/theme_alpine.html`）**：按参考稿（像素海南：太阳 / 大海 / 沙地 / 椰子树）改编为高原场景——大海 → **远山 + 雪顶近山**，沙地 → **草甸**，椰子树 → **松树**，太阳保留。
  - **场景**：全部是 `background-image` 里的 data-URI SVG（`shape-rendering='crispEdges'`，零渐变零模糊），按 z 序叠：天空 5 段硬边色带（`#3f95cf` → `#cfeaf8`）→ 太阳（no-repeat，右上）→ 三朵云（no-repeat）→ 远山（repeat-x）→ 近山（repeat-x，带雪顶）→ 草甸 + 松树（repeat-x，压最前）；`::before` 再贴一行贴地草丛颗粒。
  - **保留**：跑者（`.hero::after`，`pxRun` 12s 线性横穿 + `pxStride` 逐帧）；正常与 `prefers-reduced-motion: reduce` 下均已验证可见。去掉前面领跑的吃豆人后，锚点改为贴左缘出发。（跑者形象已于 **2026-11-24** 整体重做，见该条。）
  - **移除**：吃豆人（`.geo-deco.tri` 直接 `display:none`，HTML 不动）。
  - **按钮**：米黄卡面 `#fffaf0` + 2px 木色描边 + `border-radius:0` + `2px 2px 0` 硬投影；`hover` 变太阳金并位移 1px，`active` 下压并清投影，选中态金底深棕边——对齐参考稿的按钮质感。
  - **标题**：白字 + 木色 3px 八向描边 + `7px 7px 0` 硬投影；正文用 `::before` 重绘为「山地越野」阶梯两行（金橙 + 像素光标），副标题重绘为「TRAIL RUNNING EVENTS」。
  - 验证：`build_themes.py` 脚本与 body 逐字校验通过（81.8 KB）；1440 / 1200 / 820 三档 hero 高 292 / 284 / 253 px，场景、标题、统计卡、筛选按钮、赛事卡均正常渲染。

---

## 2026-11-12

- **组别解析放宽「组别行」判据**：`_parse_lead_block` 原来要求行正文命中 `实际距离|累计爬升|累计上升|关门|限时|组别人数` 才算组别，导致「卓越组36KM（两日赛）：同时参加…12公里组+…24公里组」这类**正文只有赛制说明、距离只写在标签里**的组合组被整行丢掉。现在标签自身带「组/项目 + 距离」也算组别行。影响：黄埔知识城（81550）、山野小勇士（99229）从 `24K,13K,12K,8K,6K` 补全为 `36K,24K,13K,12K,8K,6K`。对 120 场未开赛赛事抽样回归，新判据独有的 5 行中 2 行是真 36K、3 行是首行导语误当 label 但组别无变化（old == new），无误报。
- **详情页报名包块兜底**：lead 块没给出组别时，解析右上角 `div.event-pkgs` 的 `.pkg2`（`h4.name` 带距离、`small.highlight_short` 带爬升/关门/规模）；无包块返回 `([], False)`，不把"缺块"当"空组别"。
- **距离取整改为半向上**：`_round_km()` 用 `int(x+0.5)`，避开 Python 银行家舍入（`20.5` → 21 而非 20）。
- **修 `merge_all.py` 的 `new_src` 未初始化**：`drop_claimed_duplicates` 的返回值原被赋给 `src`，导致 `new_src` 未定义、干跑抛 `UnboundLocalError`；改为赋给 `new_src`。
- 本次执行：删 `crawl/state.json` 的 81550/99229 两个 key 后跑增量重抓，merge + daily_update 全链路通过。**1280 → 1278 条**（消失 42 / 新增 40，绝大多数为「旧 event id → 新 event id」的同赛事迁移；另 2 条真新增：赤水丹霞 39906、连云港 25222）。空洞 0、state 993 条无脏 key、`MISSING_LOG` 清空。

## 2026-09-28（下午）

- **筛选栏状态按钮上显示动态数量**：未开始 / 进行中 / 已结束 各自实时计数（纯前端按赛程区间算，无额外接口）。
- **爬虫改为「开赛后仍继续刷 3 天」**（`STALE_DAYS=3`）：此前一开赛就永久停抓详情，赛前/赛中的改档、改组别抓不到，库里会停在旧值。
- **组别更新改为「按组别逐字段合并」**（原来整条替换 / 整条不比旧差）：新有旧无→加、旧有新无→留、都有→用新的但缺 `climb`/`time` 时沿用旧的。避免「新版缺一个字段就整条作废」。
- **新增 link 串库闸门**：zui 的 event id 偶有复用（35355 的页面已变成另一场赛事）。`parse_detail` 现在带 `page_title`，爬虫比对后给 `title_ok`；组别更新据此跳过并打印，`sync_city_province` 也要求两边名字有共同片段。
- 本次执行：`zuicool --full` 把**未开始**的赛事详情全部重抓（240 场），修正组别 **41 场**；爬升率 >400 m/km 的只剩 3 条（黄山登山 2 条、天柱山 1 条），待人工确认。
- 遗留：**已结束**的赛事不在本次范围内（如 8/30 南京老山站，页面 `15K/1060m/4h`、库里仍是旧的 `8K/1160m/7h`），要修得单独做一次历史回填。

## 2026-09-28

- **修「同一赛事两条」**：用户发现「2026凯乐石贡嘎100冰川极限挑战赛」重复，其中一条地点是错误的「成都武侯区天府一街」。查出是两类问题的叠加：
  - **城市/日期从不同步**：`sync_city_province` 只在**省份不同**时才改，同省错城市（贡嘎就是）永远修不掉；日期更是从不更新（「澜跑无锡」库里 07-17、爬虫 11-07；「朱雀50」库里 10-31、爬虫 10-04——都是改期后停在旧日期）。现在同一 link 视为同一场赛事，**province / city / date / endDate 一起以爬虫为准**；city 只在两边规范化后**互不包含**时才改，避免 300 条纯粹写法差异被一起重写。
  - **新增 `drop_stale_zuicool_duplicates`**：最酷改期会新建 listing、旧 id 消失，库里同赛事两条（日期差 1 天，按 link 和按 (名,日期) 都拦不住）→ 删掉"已不在列表 + 与在售赛事同名同省 + 日期差 ≤2 天"的那条。
- **修「改名被误标 cancelled」**：`detect_missing` 按规范化名匹配，运营方改名（「漓江越野跑」→「第九届漓江越野跑」、「京西·小红点 西山越野荟」→「…-西山越野荟」）就认不出 → 连续 14 天误判取消，且**没有复活路径**。现在加 `_still_listed()` 兜底匹配（±2 天 + 同省 + 名称相似/共词），并让已取消的**重新抓到就复活**。本次纠正 6 场误标，只剩「粤西之巅」是真下架。
- **修同步步骤的静默失败**：`auto_recalc_status` 等会重写行内容，之后拿旧的 `_raw` 去 `src.replace` 会失败（日志却照记"已修正"，导致首轮 121 场只实际生效 111 场）。现在每步同步前重新解析 `existing`。
- 剩余：8 组「同名同年、日期差得远」（多为按期举办的训练赛系列，如 UTO 南京老山站、中岳嵩山），以及「澜跑无锡」一条来自已停用的 ihuipao 源——都属跨来源/跨届，未自动合并。

## 2026-09-23

- **页脚加浏览量**：GitHub 链接下方显示「累计浏览量 / 当日浏览量」。用第三方计数服务 [abacus](https://abacus.jasoncameron.dev)（免注册、CORS 开放）；累计用固定 key，当日用 `d-<北京时间日期>` 作 key。只在 http(s) 下计数——`file://` 打开本地预览不计数，避免污染；服务不可用则整行隐藏。

## 2026-09-20

- **状态判定改为「赛程区间包含今天即进行中」**：以前单日赛在比赛当天仍显示「未开始」。现在统一按区间 `[date, endDate]` 判：包含今天 → 进行中；完全在未来 → 未开始；完全在过去 → 已结束。
- **修复「今天」整体晚一天**：GitHub Actions runner 默认 UTC 时区，cron `0 19 * * *` 在北京次日 03:00 触发时，UTC 还停在前一天——脚本用 `new Date()` / `datetime.now()` 取本地日期，就把「今天」记成了昨天。后果：`const today` 落后一天、赛事 `status` 全线偏移（9 月 19 日的赛事在 20 日仍显示「未开始」）。
  - 修法：`.github/workflows/daily.yml` 的 job env 加 `TZ: Asia/Shanghai`；提交信息也从 `date -u` 改为本地 `date +%F`。
  - 一次性纠正：本次本地重跑 merge，**27 场** `status` 从 upcoming/hold 修正为 past。

## 2026-09-18

- **跨天赛事显示「进行中」**：以前只看结束日，导致 9/11–9/19 这种正在跑的赛事显示「未开始」。现在 `getStatusFromRace()` 增加 `open` 状态——**有 `endDate` 的赛事**，已开赛（`date <= today`）且未结束（`endDate >= today`）→ 显示「进行中」（**绿色**徽章，样式早就有，一直没接上）。状态筛选行相应加了「进行中」按钮（否则这类赛事在两个筛选项里都看不到）。
- 单日赛不受影响：当天仍显示「未开始」。（**此规则已于 09-20 调整**，见上）

## 2026-09-17

- 建立本文件（`version/version.md`），回溯记录 09-11 以来的改动。
- 定下记录规则：**只记重大改动**；单纯的文件位置调整不计入。
- 更新 Claude 记忆：记录项目当前范围（已从中国扩展到全球）与文档约定；修正一条过时的「预览文件放 `preview/`」记忆（该目录已废弃，README 预览图在 `docs/preview.png`）。

## 2026-09-16

- **接入三个国际数据源**，数据 1014 → **1100 场**：
  - `crawlers/torx.py` 意大利 TORX® 系列（torxtrail.com，og:meta 解析）5 场
  - `crawlers/skyrunning.py` ISF 天空跑（skyrunning.com）136 场；**中国境内场次跳过**（中英异名靠名称/日期判不出来，跳过是唯一可靠的防重复手段，数据不丢——最酷网已有）
  - `crawlers/utmb.py` 重写为官方 API（`utmblive-api.utmb.world`），5 → 95 场（含 2027 届、33 国）
- **跨平台去重**（国际源必须与最酷网合并、不得重复）：
  - `link` 去重**保持不带日期**——最酷的 link 是具体赛事实例，改期必须算同一条
  - `utmb:<slug>` 判定**带日期**，且 UTMB 的 link 加 `?year=`：同一子域是年无关的系列官网，2026/2027 两届要各留一条
  - UTMB 全球站的中国/港澳台场次：同日已有「… by UTMB」条目则跳过（最酷条目常缺 `official` 域名，认领机制兜不住，如「大蜀道100」）
  - 模糊去重**只在跨来源生效**：同源同日同场地的相似名多是不同组别（Skyrunning 的 Mourne SkyUltra / Mourne SkyTrail 曾被误合）
  - `_names_similar`：规范化后**完全相同**也算相似（修「云丘山」历史重复）
  - `host_of` 剥离 `?query`；`drop_claimed_duplicates` 加「自我认领」保护
- 其他修复：`parse_races_text` 从未解析 `tags` 字段（导致同步标签时会把 `itra` 覆盖掉）；`insert_new_races` 无条件补逗号会产生 **JS 数组空洞**（`Array.join` 把空洞当空串保留，永不"自愈"）；前端 `getStatusFromRace` 忽略 `endDate`，进行中的多日赛显示「已结束」。
- UI：标签行加 TORX / Skyrunning + 卡片徽章；页脚加 **GitHub 仓库链接**（内联 SVG 图标）；平台列表补 TORX / Skyrunning；重截 `docs/preview.png`。

## 2026-09-15

- **修正 29 场赛事的省份/城市错配**（如「九寨沟神境之旅」标成浙江、「青海同德」标成浙江建德）。根因：`province/city` 只在新增时写入、`merge` 之后从不更新，历史错值永久留存；叠加增量抓取沿用旧缓存。
  - `crawlers/zuicool.py`：列表卡片的省份与详情/缓存冲突时**以卡片为准**
  - `scripts/merge_all.py`：新增 `sync_city_province` 每日自愈步骤
  - 新增 `scripts/audit_location.py`：比对 `_race_data.js` 与最酷网列表卡片的 province
- 手机端：修复**搜索框被撑到 320px 高**（`flex: 0 1 320px` 在 `flex-direction: column` 下变成了高度）；整体字号缩小到 `87.5%`。
- 页面标题去掉「— Bauhaus」。

## 2026-09-14

- 品牌去掉「中国 / China」→ 更名「越野赛事日历 / Trail Running Calendar」（保留平台专有名词：跑IN中国、UTMB 世界系列赛中国站）。
- `hero` 表头缩短（padding 70/50 → 28/20，h1 2.4 → 1.9rem，统计块整体缩小）。
- 筛选折叠按钮移到搜索框右侧、搜索框收窄、恢复省份横向滚动条。

## 2026-09-13

- 每日自动更新（当日无人工改动）。

## 2026-09-11

- 显示「报名截止」时间——信息本来就在列表卡片上（"报名截止：02-28 23:59"），**无需进详情页**。
- 压缩置顶筛选栏（6 行标签按钮整体变小、行距更紧）。
- 修复 GitHub Pages 页面空白：加 `.nojekyll`——Pages 默认用 Jekyll，会忽略以 `_` 开头的 `_race_data.js`。
- CI：每日任务结束时输出网页地址（Actions notice + Job Summary）；cron 改为北京时间 03:00；全量日日志醒目化；修复增量模式重复抓取 60 场/天的问题。
