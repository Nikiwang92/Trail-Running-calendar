#!/usr/bin/env python3
# scripts/merge_all.py
# 自动合并爬虫输出到 _race_data.js：
#   1. 重算 status (past/upcoming/cancelled)
#   2. 加入新赛事（直接 append 到 _race_data.js）
#   3. 连续 14 天未抓到 → status="cancelled"
import sys, json, re, os, shutil, subprocess
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'crawlers'))
from _lib.parse import normalize_name
from _lib.tags import TORX_KW
from _lib.province import PROVINCES as _PROVINCES

OUT_DIR = ROOT / 'crawl' / 'output'
DATA_FILE = ROOT / '_race_data.js'
MISSING_LOG = ROOT / 'crawl' / 'MISSING_LOG.json'
REPORT_FILE = ROOT / 'crawl' / f'REPORT_{datetime.now().strftime("%Y%m%d")}.md'
LOCAL_BACKUP_DIR = ROOT / 'backup' / 'race_data'   # 本地滚动备份（.gitignore 忽略）
REPO_BACKUP_DIR = ROOT / 'data_backup'             # 入库滚动备份（会提交）
LOCAL_BACKUP_KEEP = 7
REPO_BACKUP_KEEP = 3
CANCEL_THRESHOLD_DAYS = 14
# 仅合并这些平台的爬虫输出（与 crawlers/run_all.py 的 CRAWLERS 一致）
# 已停用：saihuitong（扫 102 域名产 0 场）、runninginchina（与 zuicool 重复）、
#         ahotu（Cloudflare 拦截）、ihuipao（JS 渲染）
ENABLED_PLATFORMS = {'zuicool', 'utmb', 'torx', 'skyrunning'}
PLATFORM_PRIORITY = ['zuicool', 'utmb', 'torx', 'skyrunning']


def parse_races_text(src):
    """把 _race_data.js 源文本解析为赛事列表（每行 = 1 条），_raw 保留原行用于精确 replace"""
    import re as _re
    races = []
    for line in src.split('\n'):
        stripped = line.strip()
        if not stripped.startswith('{ name:') and not stripped.startswith('{name:'):
            continue
        r = {'_raw': line, '_stripped': stripped, 'name': '', 'date': '', 'status': 'upcoming'}
        # 字符串字段：正确处理转义引号（名称可能含 "，序列化为 \"）
        def _str_field(key):
            m = _re.search(rf'{key}:\s*"((?:[^"\\]|\\.)*)"', stripped)
            if not m:
                return None
            try:
                return json.loads('"' + m.group(1) + '"')
            except Exception:
                return m.group(1)
        nm = _str_field('name')
        if nm:
            r['name'] = nm
        for key in ('date', 'endDate', 'province', 'city', 'status', 'link', 'wechat',
                    'miniprogram', 'official', 'regDeadline'):
            v = _str_field(key)
            if v is not None:
                r[key] = v
        # 解析 distances 数组（嵌套 {}，按 {d:"..."} 匹配每组）
        dm = _re.search(r'distances:\[([^\]]*)\]', stripped)
        if dm:
            dists = []
            for gm in _re.finditer(r'\{d:"([^"]+)"(?:,climb:"([^"]*)")?(?:,time:"([^"]*)")?\}', dm.group(1)):
                item = {'d': gm.group(1)}
                if gm.group(2):
                    item['climb'] = gm.group(2)
                if gm.group(3):
                    item['time'] = gm.group(3)
                dists.append(item)
            r['distances'] = dists
        # 解析 tags 数组
        tm = _re.search(r'tags:\[([^\]]*)\]', stripped)
        if tm:
            r['tags'] = [json.loads('"' + x + '"')
                         for x in _re.findall(r'"((?:[^"\\]|\\.)*)"', tm.group(1))]
        races.append(r)
    return races


def load_existing_races():
    """从 _race_data.js 读所有赛事，返回 (races, src)"""
    src = DATA_FILE.read_text(encoding='utf-8')
    return parse_races_text(src), src


def link_key(url):
    """归一化 link 用于去重：zuicool 域名统一取 event id，其余取完整 URL。"""
    if not url:
        return ''
    m = re.match(r'https?://(?:reg\.)?zuicool\.com/(?:event/)?(\d+)', url)
    if m:
        return 'zuicool:' + m.group(1)
    return url.rstrip('/').lower()


def dist_str(dists):
    """把 distances 列表序列化为 JS 字面量（d/climb/time）。"""
    out = []
    for d in dists:
        o = f'd:"{d.get("d", "")}"'
        if d.get('climb'):
            o += f',climb:"{d["climb"]}"'
        if d.get('time'):
            o += f',time:"{d["time"]}"'
        out.append('{' + o + '}')
    return '[' + ','.join(out) + ']'


def sort_all_distances(src):
    """将所有赛事的组别按距离降序排列（页面展示统一从多到少）。"""
    entries = parse_races_text(src)
    new_src = src
    changed = 0
    for e in entries:
        dists = e.get('distances')
        if not dists or len(dists) < 2:
            continue
        nums = []
        for d in dists:
            m = re.match(r'\d+', str(d.get('d', '')))
            nums.append(int(m.group(0)) if m else 0)
        if nums == sorted(nums, reverse=True):
            continue
        ordered = [d for _, d in sorted(zip(nums, dists), key=lambda x: -x[0])]
        dm = re.search(r'distances:\[([^\]]*)\]', e['_raw'])
        if not dm:
            continue
        old = dm.group(0)
        new = 'distances:' + dist_str(ordered)
        if old in e['_raw']:
            new_src = new_src.replace(e['_raw'], e['_raw'].replace(old, new, 1), 1)
            changed += 1
    return new_src, changed


def _richness(e):
    """信息量排序键（越大越全，用于去重时保留）。"""
    return (len(e.get('distances', [])) * 10
            + (2 if e.get('city') else 0)
            + (1 if e.get('wechat') else 0)
            + (1 if e.get('endDate') else 0)
            + (1 if e.get('link') else 0))


def _names_similar(a, b):
    """同一赛事的不同写法（去重）：标点/前缀差异。谨慎——需同日 + 同省。"""
    if a.get('date') != b.get('date') or not a.get('date'):
        return False
    pa, pb = a.get('province'), b.get('province')
    if pa and pb and pa != pb:
        return False
    na, nb = normalize_name(a.get('name', '')), normalize_name(b.get('name', ''))
    if not na or not nb:
        return False
    if na == nb:
        # 规范化后同名（如「2026云丘山越野赛 by UTMB®」与「…by UTMB」）→ 同一赛事。
        # detect_new 里同名同日期先被 `key` 判掉，这里主要给 dedupe_final 的模糊去重用。
        return True
    if (na in nb or nb in na) and min(len(na), len(nb)) >= 6:
        return True
    from difflib import SequenceMatcher
    return SequenceMatcher(None, na, nb).ratio() >= 0.85


def _sponsor_variant(a, b):
    """同日 + 同省，且规范化后一方是另一方的**后缀** → 同一赛事，只是多了冠名商/届次前缀。
    「伯希和·2026崇义100超级越野赛」vs「2026崇义100越野赛」、
    「MAMMUT猛犸象2026第二届亚布力天空越野赛」vs「2026亚布力天空越野赛」、
    「2026凯乐石广州100越野赛」vs「2026广州100越野赛」。
    要求公共部分 ≥4 字（'崇义100'/'广州100'），避免把「XX越野赛」这类泛化短名卷进来。
    与 `_names_similar` 不同，这条**允许同源**：最酷同一个赛事常并存两个 listing
    （一个只有预告、一个带完整组别），按 id 和按 (名,日期) 都拦不住。"""
    if not a.get('date') or a.get('date') != b.get('date'):
        return False
    pa, pb = a.get('province'), b.get('province')
    if pa and pb and pa != pb:
        return False
    na, nb = normalize_name(a.get('name', '')), normalize_name(b.get('name', ''))
    if not na or not nb or na == nb:
        return False
    lo, hi = (na, nb) if len(na) <= len(nb) else (nb, na)
    return len(lo) >= 4 and hi.endswith(lo)


def _twin_related(db, cr):
    """库条目与另一 listing 是否是"同一场赛事的两个 listing"。
    规范化后同名 → 直接成立（爬虫的 wechat 偶尔会解析成"已截止"这类卡片噪声，
    此时不能再要求 wechat 相同）；否则要求两边 wechat 相同且非空，再按
    「包含 ≥6 字」/「公共子序列 ≥9 字」判定，避免把同日同省的两场比赛卷进来。"""
    nd, nc = normalize_name(db.get('name', '')), normalize_name(cr.get('name', ''))
    if not nd or not nc:
        return False
    if nd == nc:
        return True
    wd, wc = db.get('wechat'), cr.get('wechat')
    if not wd or wd != wc:
        return False
    if (nd in nc or nc in nd) and min(len(nd), len(nc)) >= 6:
        return True
    from difflib import SequenceMatcher
    return sum(b.size for b in SequenceMatcher(None, nd, nc).get_matching_blocks()) >= 9


def _preview_twin(a, b, crawled):
    """同一赛事在最酷并存的两个 listing：一条只有预告（永远没有组别）、一条带完整组别。
    如「第十八届环泰山T60冬季越野赛」21641(60K/32K) vs 34932(空)、
    「中国山地越野公开赛（抚宁站）…冰塘峪长城」92156 vs「…燕北长城」60027(空)。
    闸门：两边都是 zuicool、同日、同省、**恰有一边**无组别、且无组别那边的爬虫记录
    此刻也确实没有组别（若爬虫已给出组别，那是"该补组别"而非"该删条目"，交给
    `merge_existing_distances`）。名字相关性见 `_twin_related`。"""
    ka, kb = link_key(a.get('link', '')), link_key(b.get('link', ''))
    if not ka.startswith('zuicool:') or not kb.startswith('zuicool:') or ka == kb:
        return False
    if not a.get('date') or a.get('date') != b.get('date'):
        return False
    if not a.get('province') or a.get('province') != b.get('province'):
        return False
    da, db = a.get('distances') or [], b.get('distances') or []
    if bool(da) == bool(db):
        return False
    empty, rich = (a, b) if not da else (b, a)
    live = {}
    for r in (crawled or {}).get('zuicool', []):
        k = link_key(r.get('link', ''))
        if k.startswith('zuicool:'):
            live[k] = r
    own = live.get(link_key(empty.get('link', '')))
    if own is None or (own.get('distances') or []):
        return False
    return _twin_related(empty, rich)


def dedupe_final(src, crawled=None):
    """最终去重：同 link_key / 同 (name_norm,date) / 同日近似名 /
    同源预告孪生 只保留信息最全的一条。"""
    entries = parse_races_text(src)
    from collections import defaultdict
    groups = defaultdict(list)
    for e in entries:
        k = link_key(e.get('link', '')) or ('nd:' + normalize_name(e['name']) + '|' + e.get('date', ''))
        groups[k].append(e)
    drop = []
    for k, es in groups.items():
        if len(es) < 2:
            continue
        es.sort(key=_richness, reverse=True)
        drop += es[1:]
    # 模糊去重：同一天、名称高度相似（或一方包含另一方）→ 视为重复
    drop_ids = {id(x) for x in drop}
    kept = [e for e in entries if id(e) not in drop_ids]
    by_date = defaultdict(list)
    for e in kept:
        by_date[e.get('date', '')].append(e)
    for dt, es in by_date.items():
        if not dt or len(es) < 2:
            continue
        es.sort(key=_richness, reverse=True)
        chosen = []
        for e in es:
            # 只对"不同来源"做模糊合并：模糊规则的目的是抹平跨平台的赞助商前缀/翻译差异。
            # 同一来源在同一天、同地点出现相似名，多是同场赛事的**不同组别/不同赛事**
            # （如 Skyrunning 的 Mourne SkyUltra 与 Mourne SkyTrail），不能合并。
            if any((_names_similar(e, k) and host_of(e.get('link', '')) != host_of(k.get('link', '')))
                   or _sponsor_variant(e, k)
                   or (crawled is not None and _preview_twin(e, k, crawled))
                   for k in chosen):
                drop.append(e)
            else:
                chosen.append(e)
    new_src = src
    dropped = []
    for e in drop:
        raw = e['_raw']
        if (raw + '\n') in new_src:
            new_src = new_src.replace(raw + '\n', '', 1)
        elif raw in new_src:
            new_src = new_src.replace(raw, '', 1)
        else:
            continue
        dropped.append(e['name'])
    return new_src, dropped


def drop_stale_zuicool_duplicates(crawled, src):
    """删除"已从最酷列表下架、且与在售赛事同名同省、日期相差 ≤2 天"的陈旧条目。
    运营方改期时最酷会新建一个 listing、旧 id 直接消失——按 link 去重（id 不同）
    和按 (名, 日期) 去重（日期差 1 天）都拦不住，于是同一赛事在库里留两条。
    只处理 zuicool 来源：其他平台没有"列表"概念，无从判断是否下架。"""
    from datetime import date as _date
    live = {link_key(r.get('link', '')) for r in crawled.get('zuicool', [])}
    live.discard('')
    entries = parse_races_text(src)
    groups = {}
    for e in entries:
        groups.setdefault((normalize_name(e['name']), e.get('province') or ''), []).append(e)

    def _zid(e):
        k = link_key(e.get('link', ''))
        return k if k.startswith('zuicool:') else None

    def _days(a, b):
        try:
            return abs((_date.fromisoformat(a) - _date.fromisoformat(b)).days)
        except Exception:
            return 999

    stale = set()
    for es in groups.values():
        if len(es) < 2:
            continue
        for s in es:
            ks = _zid(s)
            if ks and ks in live:           # 这条仍在售 → 不动
                continue
            for o in es:
                ko = _zid(o)
                if o is s or not ko or ko not in live:
                    continue
                hs, ho = _hardnorm(s['name']), _hardnorm(o['name'])
                # 只处理"改期/改名导致日期只差一两天"的：运营方改期时最酷新建 listing，
                # 旧 id 消失、日期差 1 天，按 link 和按 (名,日期) 去重都拦不住。
                # ⚠️ 不要再放宽到"同名就删"——日期差得远的多半是**我们这条日期旧了**，
                # 该做的是同步日期（见 sync_date），不是把条目删掉。
                if _days(s.get('date', ''), o.get('date', '')) <= 2 and hs and ho and (
                        hs == ho or hs in ho or ho in hs):
                    stale.add(id(s))
                    break
    new_src = src
    dropped = []
    for e in entries:
        if id(e) not in stale:
            continue
        raw = e['_raw']
        if (raw + '\n') in new_src:
            new_src = new_src.replace(raw + '\n', '', 1)
        elif raw in new_src:
            new_src = new_src.replace(raw, '', 1)
        else:
            continue
        dropped.append(f"{e['name'][:24]}({e.get('date')})")
    return new_src, dropped


JUNK_NAMES = {
    '领物须知', '竞赛规程', '常见问题', '报名须知', '赛事规程', '参赛须知',
    '免责声明', '联系我们', '关于我们', '隐私政策', '用户协议', '赛事信息',
    '比赛规程', '活动规程', '报名信息', '成绩查询', '照片查询',
}


def is_junk_race(r):
    """过滤爬虫误抓的导航/说明页（非赛事）。"""
    name = (r.get('name') or '').strip()
    if len(name) < 6 or name in JUNK_NAMES:
        return True
    date = r.get('date') or ''
    m = re.match(r'(\d{4})', date)
    if m and int(m.group(1)) < 2020:
        return True
    return False


def load_crawled():
    crawled = {}
    for f in OUT_DIR.glob('*.json'):
        try:
            data = json.loads(f.read_text(encoding='utf-8'))
            plat = data.get('platform', f.stem)
            if plat not in ENABLED_PLATFORMS:
                continue
            races = [r for r in data.get('races', []) if not is_junk_race(r)]
            crawled[plat] = races
        except Exception:
            pass
    return crawled


def host_of(url):
    """从 URL 取 hostname（小写），失败返回 ''。排除 ?query/#fragment"""
    m = re.match(r'https?://([^/?#]+)', url or '')
    return m.group(1).lower() if m else ''


def claimed_official_hosts(crawled):
    """爬虫数据里声明的官方站点域名集合。
    例如 zuicool 抓到京东大境门，其 official=dajingmen.utmb.world，
    则 dajingmen.utmb.world 被"认领"，独立的 utmb 条目应合并进来而非重复。"""
    hosts = set()
    for plat, races in crawled.items():
        for r in races:
            o = r.get('official')
            if o:
                hosts.add(o.lower())
    return hosts


def load_missing_log():
    if MISSING_LOG.exists():
        return json.loads(MISSING_LOG.read_text(encoding='utf-8'))
    return {}


def save_missing_log(log):
    MISSING_LOG.parent.mkdir(parents=True, exist_ok=True)
    MISSING_LOG.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding='utf-8')


def normalize_race(r):
    """规范化一条赛事：丢弃带小数的距离（实际距离），只保留整数 K 官方组别"""
    import re as _re
    distances = r.get('distances') or []
    if not distances:
        return r
    from collections import OrderedDict
    seen = OrderedDict()
    for d in distances:
        d_str = d.get('d', '')
        climb = d.get('climb', '')
        time_v = d.get('time', '')
        km_m = _re.match(r'^(\d+(?:\.\d+)?)(K?)(.*)$', d_str)
        if not km_m or '.' in km_m.group(1):
            # 实际距离（小数 K）或非数字距离 → 直接丢弃
            continue
        km_int = int(km_m.group(1))
        suffix = km_m.group(2) or 'K'
        extra = km_m.group(3)
        key = (km_int, suffix, extra if extra else '')
        existing = seen.get(key)
        score_now = (1 if climb else 0) + (1 if time_v else 0)
        if existing is None or score_now > existing['_score']:
            seen[key] = {'d': d_str, 'climb': climb, 'time': time_v, '_score': score_now}
    sorted_keys = sorted(seen.keys(), key=lambda k: -k[0])
    new_distances = []
    for key in sorted_keys:
        v = seen[key]
        item = {'d': v['d']}
        if v['climb']:
            item['climb'] = v['climb']
        if v['time']:
            item['time'] = v['time']
        new_distances.append(item)
    r['distances'] = new_distances
    return r


_PROV_IS_RE = re.compile(
    '^(' + '|'.join(sorted((re.escape(p) for p in _PROVINCES), key=len, reverse=True)) + ')\\s*是\\s*')


def clean_city(city):
    """清洗地点串：换行、"关注"按钮、"地点为/改至"前缀、"北京是昌平"粘字、竖线分隔与尾部标点。"""
    if not city:
        return ''
    s = str(city).replace('\n', ' ').replace('\r', ' ')
    s = s.replace('关注', '')
    s = re.sub(r'^地点[:：]?\s*', '', s)
    s = re.sub(r'^为\s*', '', s)
    s = re.sub(r'^(改至|迁至)\s*', '', s)
    s = _PROV_IS_RE.sub(lambda m: m.group(1) + ' ', s)
    s = s.replace('|', '·')
    s = s.strip(' ,，。·、;；')
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def sanitize_cities(src):
    """把 _race_data.js 里已有的脏 city（含换行/"关注"/"地点"前缀）清洗干净。"""
    entries = parse_races_text(src)
    new_src = src
    changed = 0
    for e in entries:
        old = e.get('city', '')
        new = clean_city(old)
        if new == old:
            continue
        m = re.search(r'city:"((?:[^"\\]|\\.)*)"', e['_raw'])
        if not m:
            continue
        new_raw = e['_raw'][:m.start()] + 'city:' + json.dumps(new, ensure_ascii=False) + e['_raw'][m.end():]
        new_src = new_src.replace(e['_raw'], new_raw, 1)
        changed += 1
    return new_src, changed


def prune_missing_log(existing, log):
    """丢弃 MISSING_LOG 里已不存在的赛事 / 垃圾 key（如 '\\'、空名）。"""
    valid = {normalize_name(e['name']) for e in existing}
    dropped = [k for k in list(log.keys()) if k not in valid]
    for k in dropped:
        del log[k]
    return dropped


def serialize_new(r):
    """生成新赛事的 JS 字面量（带 2 空格缩进，匹配 src 标准格式）"""
    r = normalize_race(r)
    parts = [f"name:{json.dumps(r.get('name') or '', ensure_ascii=False)}",
             f"date:{json.dumps(r.get('date') or '', ensure_ascii=False)}"]
    if r.get('end_date'):
        parts.append(f"endDate:{json.dumps(r['end_date'], ensure_ascii=False)}")
    parts.append(f"province:{json.dumps(r.get('province') or '', ensure_ascii=False)}")
    parts.append(f"city:{json.dumps(clean_city(r.get('city')) or '', ensure_ascii=False)}")
    dist_arr = []
    for d in r.get('distances', []):
        o = [f"d:{json.dumps(d['d'], ensure_ascii=False)}"]
        if d.get('climb'):
            o.append(f"climb:{json.dumps(d['climb'], ensure_ascii=False)}")
        if d.get('time'):
            o.append(f"time:{json.dumps(d['time'], ensure_ascii=False)}")
        dist_arr.append('{' + ','.join(o) + '}')
    parts.append(f"distances:[{','.join(dist_arr)}]")
    tags = r.get('tags', [])
    parts.append(f"tags:[{','.join(json.dumps(t, ensure_ascii=False) for t in tags)}]")
    parts.append(f'status:"upcoming"')
    if r.get('link'):
        parts.append(f"link:{json.dumps(r['link'], ensure_ascii=False)}")
    if r.get('wechat'):
        parts.append(f"wechat:{json.dumps(r['wechat'], ensure_ascii=False)}")
    mp = (r.get('miniprogram') or '').strip()
    if mp and mp not in _MINIPROGRAM_JUNK:
        parts.append(f"miniprogram:{json.dumps(r['miniprogram'], ensure_ascii=False)}")
    if r.get('official'):
        parts.append(f"official:{json.dumps(r['official'], ensure_ascii=False)}")
    if r.get('reg_deadline'):
        parts.append(f"regDeadline:{json.dumps(r['reg_deadline'], ensure_ascii=False)}")
    return '  { ' + ', '.join(parts) + ' }'


def find_insert_pos(s):
    """找到 module.exports = [ 之后的位置（用于在数组里插入新项）"""
    m = re.search(r'module\.exports\s*=\s*\[', s)
    if not m:
        return -1
    return m.end()


def auto_recalc_status(existing, src):
    today = datetime.now().strftime('%Y-%m-%d')
    new_src = src
    changed = 0
    for e in existing:
        if not e.get('date') or e.get('status') == 'cancelled':
            continue
        end_date = e.get('endDate') or e['date']
        try:
            d = datetime.strptime(end_date, '%Y-%m-%d')
            new_status = 'past' if d < datetime.now() else 'upcoming'
        except Exception:
            continue
        if e.get('status') != new_status:
            stripped = e['_stripped']
            new_stripped = re.sub(r'status:"[^"]*"', f'status:"{new_status}"', stripped)
            if new_stripped != stripped:
                new_src = new_src.replace(e['_raw'], e['_raw'].replace(stripped, new_stripped), 1)
                changed += 1
    return new_src, changed


def drop_impossible_enddate(existing, src):
    """endDate 早于 date 是不可能区间（解析噪声：曾把"报名截止"或别的日子当结束日）。
    status 判定依赖 endDate，所以要在 auto_recalc_status 之前清掉。
    爬虫这次没给 end_date 时没有任何步骤会清它，因此必须兜底。"""
    new_src = src
    changed = []
    for e in existing:
        d, ed = e.get('date') or '', e.get('endDate') or ''
        if not d or not ed or ed >= d:
            continue
        raw = e['_raw']
        new_raw = re.sub(r',\s*endDate:"((?:[^"\\]|\\.)*)"', '', raw, count=1)
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            changed.append(f"{e['name'][:24]}: {d}~{ed}")
    return new_src, changed


def sync_link(existing, crawled, src):
    """库里的 zuicool link 已失效（event id 从列表彻底消失），但同一场赛事以新 id 在售
    （最酷会新建 listing 再删掉旧 id）→ 把 link 指到新 id。
    不改的话这条永远匹配不上爬虫，组别/日期/报名截止再也不会更新
    （如「贺州姑婆山」51987→72712、「大武夷」10518→35539、「XTERRA太湖」35355→94604）。
    闸门：① 旧 id 确实不在爬虫产物里；② 新条目日期相同；③ 名字规范化后相同或一方包含
    另一方（防把 2026 届指到 2027 届）；④ 新 id 没被别的库条目占用。"""
    alive, by_norm_date, pool = set(), {}, []
    for plat, races in crawled.items():
        for r in races:
            k = link_key(r.get('link', ''))
            if not k.startswith('zuicool:'):
                continue
            alive.add(k)
            pool.append(r)
            n = normalize_name(r.get('name', ''))
            if n and r.get('date'):
                by_norm_date.setdefault((n, r['date']), []).append(r)
    used = {link_key(e.get('link', '')) for e in existing if e.get('link')}
    new_src = src
    changed = []
    for e in existing:
        old = link_key(e.get('link', ''))
        if not old.startswith('zuicool:') or old in alive:
            continue
        n, dt = normalize_name(e.get('name', '')), e.get('date') or ''
        cands = list(by_norm_date.get((n, dt), []))
        if not cands:
            for r in pool:
                if r.get('date') != dt:
                    continue
                rn = normalize_name(r.get('name', ''))
                if rn and n and (rn in n or n in rn):
                    cands.append(r)
        cands = [r for r in cands if link_key(r.get('link', '')) not in used]
        if len(cands) != 1:
            continue
        target = cands[0]['link']
        raw = e['_raw']
        new_raw = re.sub(r'link:"((?:[^"\\]|\\.)*)"',
                         'link:' + json.dumps(target, ensure_ascii=False), raw, count=1)
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            used.add(link_key(target))
            changed.append(f"{e['name'][:26]}: {old} → {link_key(target)}")
    return new_src, changed


def upgrade_preview_links(existing, crawled, src):
    """库里的 zuicool 条目挂在"只有预告、永远没有组别"的 listing 上，而同一赛事在售的
    另一个 listing 带完整组别 → 把 link 指到有组别的那个。
    例：「长江万时山跑山赛」32077(空) → 58193(24K/10K)、
    「廉岭古道越野赛」91597(空) → 16212(42K/25K/6K)。
    这类孪生 listing 名字只差标点/年份，按 (名,日期) 撞 key、按 link 又不同，
    结果带组别的那条永远进不了库，库里那条永远是空组别。
    闸门：① 库里这条无组别，且它自己的 listing 本轮确实仍无组别（否则该补组别而非换 link）；
    ② 目标 listing 同日、同省、有组别、且没被别的库条目占用；
    ③ 名字相关性见 `_twin_related`；④ 最佳候选必须唯一（同分则跳过，宁可不动）。
    换 link 的同时把该 listing 的组别一并写入：`merge_existing_distances` 只允许"本轮真抓
    过详情"的 zuicool 条目改库，而这条 listing 通常是增量跳过、用上次输出的旧值，
    单靠换 link 组别永远补不进来。这里只写"库原本为空"的行，不存在覆盖已有数据的风险。"""
    live = {}
    for r in (crawled or {}).get('zuicool', []):
        k = link_key(r.get('link', ''))
        if k.startswith('zuicool:'):
            live[k] = r
    rich = [r for r in live.values() if r.get('distances')]
    used = {link_key(e.get('link', '')) for e in existing if e.get('link')}
    new_src = src
    changed = []
    for e in existing:
        if e.get('distances'):
            continue
        old = link_key(e.get('link', ''))
        if not old.startswith('zuicool:'):
            continue
        own = live.get(old)
        if own is None or (own.get('distances') or []):
            continue
        if not e.get('date') or not e.get('province'):
            continue
        cands = []
        for r in rich:
            tk = link_key(r.get('link', ''))
            if tk == old or tk in used:
                continue
            if r.get('date') != e['date'] or r.get('province') != e['province']:
                continue
            if _twin_related(e, r):
                cands.append((tk, r))
        if len(cands) != 1:
            continue
        tk, r = cands[0]
        raw = e['_raw']
        new_raw = re.sub(r'link:"((?:[^"\\]|\\.)*)"',
                         'link:' + json.dumps(r['link'], ensure_ascii=False), raw, count=1)
        dist_str = ','.join(
            '{d:"' + str(d.get('d', '')) + '"'
            + (',climb:"' + d['climb'] + '"' if d.get('climb') else '')
            + (',time:"' + d['time'] + '"' if d.get('time') else '') + '}'
            for d in r['distances']
        )
        if 'distances:[]' in new_raw:
            new_raw = new_raw.replace('distances:[]', 'distances:[' + dist_str + ']', 1)
        else:
            new_raw = re.sub(r'distances:\[[^\]]*\]', 'distances:[' + dist_str + ']',
                             new_raw, count=1)
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            used.add(tk)
            changed.append(f"{e['name'][:26]}: {old} → {tk} "
                           f"({','.join(d.get('d', '') for d in r['distances'])})")
    return new_src, changed


def _dist_sig(e):
    """组别签名：{距离: (爬升, 关门)}，用于判定"是不是同一场"。"""
    return {d['d']: (d.get('climb') or '', d.get('time') or '')
            for d in (e.get('distances') or []) if d.get('d')}


def _dist_key(d):
    """组别名 → 距离键：'10K徒步' / '10K' / '5K亲子' 都归一成 '10K' / '5K'。"""
    m = re.match(r'\s*(\d+)\s*[Kk]', d or '')
    return (m.group(1) + 'K') if m else (d or '').lower()


def sync_rename(existing, crawled, src):
    """同一 event id 仍在售、但赛事改名了（加冠名商、系列名、换主办方）→ 用爬虫的当前名。
    例：「『破云而上』粤西之巅越野赛」→「2026广东环云开山越野赛」（正文里仍写着
    "破云而上…站上粤西之巅"，同一场）、「京西·小红点 西山越野荟」→「西山越野荟·北京模式口站」。
    同步类步骤都按名字匹配，不跟上的话这条既不会被 missing 判活（cancelled 永远复活不了），
    组别也再也不会更新。
    闸门（防把 id 复用误当成改名）：① link 是 zuicool 且该 id 本轮仍在爬虫产物里；
    ② 日期相同；③ 省份相同；④ 距离键集合相同或一方包含另一方且非空；⑤ title_ok 没被判不匹配。
    距离集合已经卡死了"同 id 同日期同省但组别完全不同"的 id 复用（如 35355、梅里100的脏组别）。"""
    alive = {}
    for plat, races in crawled.items():
        for r in races:
            alive[link_key(r.get('link', ''))] = (plat, r)
    new_src = src
    changed = []
    for e in existing:
        old = link_key(e.get('link', ''))
        if not old.startswith('zuicool:'):
            continue
        hit = alive.get(old)
        if not hit or hit[0] != 'zuicool':
            continue
        r = hit[1]
        if r.get('title_ok') is False:
            continue
        ne, nc = normalize_name(e.get('name', '')), normalize_name(r.get('name', ''))
        if not nc or ne == nc:
            continue
        if e.get('date') != r.get('date'):
            continue
        if e.get('province') and r.get('province') and e['province'] != r['province']:
            continue
        ka = {_dist_key(d) for d in _dist_sig(e)}
        kb = {_dist_key(d) for d in _dist_sig(r)}
        if not ka or not kb or not (ka == kb or ka <= kb or kb <= ka):
            continue
        raw = e['_raw']
        new_raw = re.sub(r'name:"((?:[^"\\]|\\.)*)"',
                         'name:' + json.dumps(r['name'], ensure_ascii=False), raw, count=1)
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            changed.append(f"{e['name'][:24]} → {r['name'][:24]}")
    return new_src, changed


def _crawler_index(crawled):
    """爬虫产物索引：{normalize_name} + {date: [(norm, province)]}。"""
    found, by_date = set(), {}
    for races in crawled.values():
        for r in races:
            n = normalize_name(r.get('name', ''))
            if not n:
                continue
            found.add(n)
            if r.get('date'):
                by_date.setdefault(r['date'], []).append((n, r.get('province') or ''))
    return found, by_date


def _hardnorm(s):
    """去掉一切非中英文数字字符（连字符、®、括号…），用于改名兜底匹配。"""
    return re.sub(r'[^0-9a-z一-鿿]', '', s or '')


def _still_listed(e, found, by_date):
    """这条赛事在爬虫产物里还找得到吗？
    先按规范化名精确匹配；再兜底按「±2 天内 + 同省 + 名称高度相似」。
    运营方改名后名字对不上（「漓江越野跑」→「第九届漓江越野跑」、
    「京西·小红点 西山越野荟」→「…-西山越野荟」、「梅里100」中间插了个年份），
    不兜底就会被 missing 统计误判成"取消"。"""
    from datetime import date as _date, timedelta as _td
    from difflib import SequenceMatcher
    n = normalize_name(e.get('name', ''))
    if n and n in found:
        return True
    hn = _hardnorm(n)
    if not hn:
        return False
    try:
        d0 = _date.fromisoformat(e.get('date', ''))
    except Exception:
        return False
    for delta in (0, 1, -1, 2, -2):
        for nc, prov in by_date.get((d0 + _td(days=delta)).isoformat(), []):
            if e.get('province') and prov and e['province'] != prov:
                continue
            hc = _hardnorm(nc)
            if not hc:
                continue
            if hc == hn or hc in hn or hn in hc:
                return True
            if SequenceMatcher(None, hn, hc).ratio() >= 0.85:
                return True
            # 同日同省 + 有 ≥3 字的共同词 → 视为同一场（如「京西·小红点 西山越野荟」
            # 改名成「2026西山越野荟·北京模式口站」，相似度只有 0.4 但明显是同一场）
            if delta == 0 and _shares_token(hn, hc):
                return True
    return False


def _shares_token(a, b, k=3):
    """a、b 是否共有长度 ≥k 的连续子串（用于识别改名但保留地名的同一赛事）。"""
    if len(a) < k or len(b) < k:
        return False
    return any(a[i:i + k] in b for i in range(len(a) - k + 1))


def _same_race_by_id(e, r):
    """库条目 e 与爬虫条目 r 是否可能是同一场（同 event id 但名字变了）。
    zui 的 event id 偶有复用（35355 从「XTERRA太湖」变成「北京户外轨迹训练营」，
    45459 从「破云而上粤西之巅」变成「广东环云开山」），所以不能只凭 id 认人。
    判据：同名/包含关系，或（同省 + 同日 + 有共同地名片段）。"""
    from difflib import SequenceMatcher
    hn = re.sub(r'20\d{2}', '', _hardnorm(e.get('name', '')))
    hc = re.sub(r'20\d{2}', '', _hardnorm(r.get('name', '')))
    if not hn or not hc:
        return False
    if hn == hc or hn in hc or hc in hn:
        return True
    if SequenceMatcher(None, hn, hc).ratio() >= 0.5:
        return True
    same_prov = e.get('province') and e.get('province') == r.get('province')
    same_date = e.get('date') and e.get('date') == r.get('date')
    return bool(same_prov and same_date and _shares_token(hn, hc, 4))


def detect_missing(existing, crawled):
    today_str = datetime.now().strftime('%Y-%m-%d')
    found, by_date = _crawler_index(crawled)
    missing_log = load_missing_log()
    for e in existing:
        if e.get('status') == 'cancelled':
            continue
        # 已过去的赛事不必再"被抓到"（列表会自然下架）→ 不参与 missing 统计
        if (e.get('endDate') or e.get('date') or '') < today_str:
            missing_log.pop(normalize_name(e['name']), None)
            continue
        # 只对 zuicool 来源的赛事做 missing 统计：其它来源（官网/tsaigu 等）
        # 永远不会出现在 zuicool 列表里，否则会被永久误判为 missing
        if 'zuicool.com' not in (e.get('link') or ''):
            missing_log.pop(normalize_name(e['name']), None)
            continue
        n = normalize_name(e['name'])
        if _still_listed(e, found, by_date):
            missing_log.pop(n, None)
            continue
        if n not in missing_log:
            missing_log[n] = {'name': e['name'], 'first_missing': today_str, 'last_missing': today_str, 'days': 1}
        elif missing_log[n].get('last_missing') != today_str:
            # 按"天"累加：同一天多次运行只算 1 天（否则一天内跑 N 次会被误判为 N 天）
            missing_log[n]['days'] = missing_log[n].get('days', 1) + 1
            missing_log[n]['last_missing'] = today_str
    return missing_log


def mark_cancelled(existing, missing_log, src, found=None, by_date=None):
    """连续 14 天抓不到 → status="cancelled"；反过来，已取消的又抓到了 → 复活。
    （没有复活这条路的话，一次误判就永久取消了，改回来也没用。）"""
    today_str = datetime.now().strftime('%Y-%m-%d')
    cancelled, revived = [], []
    new_src = src
    for e in existing:
        if e.get('status') == 'cancelled':
            if found is None or not _still_listed(e, found, by_date):
                continue
            end = e.get('endDate') or e.get('date') or ''
            new_status = 'past' if end < today_str else 'upcoming'
            stripped = e['_stripped']
            new_stripped = re.sub(r'status:"cancelled"', 'status:"%s"' % new_status, stripped)
            if new_stripped != stripped:
                new_src = new_src.replace(e['_raw'], e['_raw'].replace(stripped, new_stripped), 1)
                revived.append(f"{e['name'][:20]}({new_status})")
                missing_log.pop(normalize_name(e['name']), None)
            continue
        n = normalize_name(e['name'])
        log = missing_log.get(n, {})
        if log.get('days', 0) >= CANCEL_THRESHOLD_DAYS:
            stripped = e['_stripped']
            new_stripped = re.sub(r'status:"[^"]*"', 'status:"cancelled"', stripped)
            if new_stripped != stripped:
                new_src = new_src.replace(e['_raw'], e['_raw'].replace(stripped, new_stripped), 1)
                cancelled.append(e['name'])
                log['cancelled'] = True
    return new_src, cancelled, revived


def detect_new(existing, crawled, claimed=None):
    """检测新赛事：name+date 匹配 OR link hostname 匹配（同 utmb 子站统一 dedup）。
    claimed: 已被其他平台条目录入的官方站点域名集合 —— 命中则跳过（避免中英重复）。"""
    import re as _re
    claimed = claimed or set()
    existing_keys = set()
    existing_links = set()  # 完整 link 用于精确去重（zuicool 的 link 是具体赛事实例，改期=同一条）
    existing_link_hosts = set()  # hostname 用于 link dedup
    existing_by_date = {}
    for e in existing:
        existing_keys.add((normalize_name(e['name']), e.get('date', '')))
        if e.get('date'):
            existing_by_date.setdefault(e['date'], []).append(e)
        if e.get('link'):
            existing_links.add(e['link'].rstrip('/').lower())
        if e.get('link'):
            host_m = _re.match(r'https?://([^/?#]+)', e['link'])
            if host_m:
                host = host_m.group(1)
                if '.utmb.world' in host:
                    # utmb 子站是"赛事系列"官网（年无关）→ slug 要带日期区分届次，
                    # 否则同一赛事 2026/2027 两届会被当成同一条
                    existing_link_hosts.add('utmb:' + host.split('.')[0] + '|' + e.get('date', ''))
                else:
                    existing_link_hosts.add(host)
    new_by_plat = {}
    new_link_hosts_used = set()
    new_links_used = set()
    for plat in PLATFORM_PRIORITY:
        for r in crawled.get(plat, []):
            name = r.get('name', '')
            date = r.get('date', '')
            if not name or not date:
                continue
            key = (normalize_name(name), date)
            if key in existing_keys or key in new_by_plat:
                continue
            link = r.get('link', '')
            # 同日近似名（标点/赞助商前缀差异）也与现有重复 → 不新增；
            # 但**仅当来源不同**：同源同日同地点的相似名多是不同组别/不同赛事
            # （如 Skyrunning 的 Mourne SkyUltra 与 Mourne SkyTrail 同日同地）
            # 例外：同名同赛事但加了冠名商前缀（「伯希和·2026崇义100超级越野赛」vs
            # 「2026崇义100越野赛」）—— 若新条目组别更全，就放它进来，让 dedupe_final
            # 按信息量保留更全的那条（用户要求：以数据全的为准）
            cand = {'name': name, 'date': date, 'province': r.get('province', '')}
            _ch = host_of(link)
            _n_new = len(r.get('distances') or [])
            if any((_names_similar(cand, e) and _ch != host_of(e.get('link', '')))
                   or (_sponsor_variant(cand, e) and len(e.get('distances') or []) >= _n_new)
                   for e in existing_by_date.get(date, [])):
                continue
            # UTMB 全球站的中国/港澳台场次 → 最酷网才是权威来源。同日已有「… by UTMB」条目
            # 即视为同一赛事（最酷的条目常缺 official 域名，认领机制兜不住，如「大蜀道100」）
            if plat == 'utmb' and r.get('country_code') in ('CN', 'HK', 'MO', 'TW'):
                if any('byutmb' in re.sub(r'\s+', '', e.get('name') or '').lower()
                       for e in existing_by_date.get(date, [])):
                    continue
            # 同 link 必为同一赛事（名称标点/后缀差异也算重复）
            nlink = link.rstrip('/').lower()
            if nlink and (nlink in existing_links or nlink in new_links_used):
                continue
            if nlink:
                new_links_used.add(nlink)
            host = host_of(link)
            # 该条目的官方站点已被别的平台条目认领（如 zuicool 已有中文条目）→ 跳过
            if host and host in claimed:
                continue
            host_m = _re.match(r'https?://([^/?#]+)', link)
            host_key = ''
            if host_m and '.utmb.world' in host_m.group(1):
                host_key = 'utmb:' + host_m.group(1).split('.')[0] + '|' + date
                if host_key in existing_link_hosts or host_key in new_link_hosts_used:
                    continue
            if host_key:
                new_link_hosts_used.add(host_key)
            new_by_plat[key] = (plat, r)
    return new_by_plat


def drop_claimed_duplicates(existing, claimed, src):
    """删除 utmb 英文重复条目：link host 为 *.<slug>.utmb.world，
    而该官方站点已被别的条目（中文名、数据更全）认领。
    仅针对 utmb.world —— 其他官网（utms/cd100k 等）是独立赛事，不能删。"""
    if not claimed:
        return src, []
    dropped = []
    new_src = src
    for e in existing:
        h = host_of(e.get('link', ''))
        # 自我认领（official == 自己 link 的 host）不算被"别人"认领，否则会把自己删掉
        if h and '.utmb.world' in h and h in claimed and (e.get('official') or '').lower() != h:
            raw = e['_raw']
            if (raw + '\n') in new_src:
                new_src = new_src.replace(raw + '\n', '', 1)
            elif raw in new_src:
                new_src = new_src.replace(raw, '', 1)
            else:
                continue
            dropped.append(e['name'])
    return new_src, dropped


def insert_new_races(src, new_by_plat):
    """在 module.exports 数组的 ]; 之前追加新赛事行（保持合法逗号）"""
    if not new_by_plat:
        return src, 0
    items = [serialize_new(r) for k, (p, r) in new_by_plat.items()]
    body = ',\n  '.join(items)
    # 定位数组结束 ]; （最后一个）
    close = src.rindex('];')
    # 判断数组是否为空：module.exports = [ 之后紧接 ]
    pos = find_insert_pos(src)
    empty = bool(re.match(r'\s*\]', src[pos:pos + 10])) if pos >= 0 else False
    head = src[:close].rstrip()          # 去掉尾部空白
    tail = src[close + 2:]               # '];' 之后的内容
    if empty:
        new_src = head + '\n  ' + body + '\n];' + tail
    else:
        # head 以最后一个对象的 } 结尾 → 追加 ,\n  <新项>\n];
        # 若 head 已带尾逗号（例如上次插入后删行留下的），不要再补，否则会产出 ",," → JS 数组空洞
        if not head.endswith(','):
            head += ','
        new_src = head + '\n  ' + body + '\n];' + tail
    return new_src, len(items)


def sync_region_province(existing, crawled, src):
    """已有条目若被识别为港澳台/海外（爬虫省份为港澳台/海外、而现有不是）→ 修正 province/city。
    例：香港100 原来被详情页地点误标成"浙江"，这里按卡片地点纠正为"香港"。"""
    HKMT = {'香港', '澳门', '台湾', '海外'}
    by_key = {}
    for plat, races in crawled.items():
        for r in races:
            k = link_key(r.get('link', ''))
            if k:
                by_key[k] = r
    new_src = src
    changed = 0
    for e in existing:
        cr = by_key.get(link_key(e.get('link', '')))
        if not cr or cr.get('province') not in HKMT:
            continue
        if e.get('province') == cr.get('province'):
            continue
        raw = e['_raw']
        new_raw = re.sub(r'province:"((?:[^"\\]|\\.)*)"',
                         'province:' + json.dumps(cr['province'], ensure_ascii=False), raw, count=1)
        if cr.get('city'):
            new_raw = re.sub(r'city:"((?:[^"\\]|\\.)*)"',
                             'city:' + json.dumps(clean_city(cr['city']), ensure_ascii=False), new_raw, count=1)
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            changed += 1
    return new_src, changed


def _city_key(c):
    """城市串的粗略指纹：去标点 + 去行政区划/场所后缀，用于判断"是不是同一处"。"""
    c = re.sub(r'[\s·・,，。、\-—()（）\[\]／/]', '', c or '')
    return re.sub(r'(省|市|自治州|自治区|地区|县|区|镇|乡|村|社区|街道|广场|公园|景区|游客中心|服务中心|门前|门口)', '', c)


def _is_subseq(a, b):
    it = iter(b)
    return all(ch in it for ch in a)


def _city_conflicts(a, b):
    """两条城市串是否"明显不是同一处"。
    仅凭不同就覆盖会把 200+ 条只是写法差异的（"浙江 宁波市 余姚市 大隐镇天下玉苑景区"
    ↔ "浙江省余姚市大隐镇天下玉苑景区"）也一起改掉，而且往往用更粗的串覆盖更细的串。
    所以要求：互不包含，且互相都不是对方的子序列（"大理白族自治州…鸡足山镇"
    与 "大理州…鸡足山镇" 这种只是省/州级写法省略）。
    另外，爬虫的 city 正则会在括号/特殊字符处**截断**（"…天门沟景区(九州驿站)" 只取到
    "…天门沟景"），截断串是旧值的严格前缀 → 这时保留库里的完整值。"""
    na, nb = _city_key(a), _city_key(b)
    if len(na) < 2 or len(nb) < 2:
        return False
    if na in nb or nb in na:
        return False
    if na.startswith(nb):
        return False
    # 爬虫给的更粗（更短）→ 保留库里更细的旧值，避免用"腾格里沙漠"覆盖
    # "大漠黄河户外运动目的地沙漠区 音乐盛典广场"这类具体起终点
    if len(nb) < len(na):
        return False
    return not (_is_subseq(na, nb) or _is_subseq(nb, na))


def _city_truncated(c):
    """爬虫的 city 正则在特殊字符处会把地名截断（"…石塘中学旁海上公"）。
    这类串的末字几乎不可能是一个地名结尾，遇到就保留库里更完整的旧值。"""
    return bool(c) and c[-1] in '公景广游服停'


def _city_province_mismatch(city, province):
    """city 自带的地点前缀若指向另一个省，说明这条 city 与记录的省份矛盾
    （如河北的赛事给出"北京江水河村"）→ 不可信。"""
    from _lib.province import split_province_city
    p = split_province_city(city)[0]
    return bool(p) and bool(province) and p != province


_COARSE_SUFFIX = ('景区', '风景区', '名胜区', '度假区', '旅游区', '旅游度假区')


def _city_coarsens(old, new):
    """爬虫用"风景区/度假区"这类大范围地标顶替了库里更具体的会场 → 视为变粗，
    保留旧值（「湖南 衡阳市 南岳区 万寿广场」→「湖南省衡阳市南岳衡山景区」）。
    旧串本身就以这类大范围结尾时不拦（那是在纠正归属，交给上一层冲突判断）。
    特判：只在两边都带字面地名时才比，纯省市串不受影响。"""
    o, n = re.sub(r'\s+', '', old or ''), re.sub(r'\s+', '', new or '')
    if len(o) < 6 or len(n) < 6:
        return False
    return any(n.endswith(s) for s in _COARSE_SUFFIX) and not any(o.endswith(s) for s in _COARSE_SUFFIX)


def sync_city_province(existing, crawled, src):
    """已有条目的 province/city 若与 zuicool 列表卡片不一致 → 以爬虫为准。
    历史遗留：province/city 只在新增时写入、之后 merge 从不更新，错值会永久留存
    （曾把「九寨沟」标成浙江、「青海同德」标成浙江建德）。
    ⚠️ 城市也要比：只在省份不同时才改是不够的——同省不同市同样是错的
    （「贡嘎100冰川极限挑战赛」就残留成了"成都武侯区天府一街"）。"""
    by_key = {}
    for plat, races in crawled.items():
        if plat != 'zuicool':
            continue
        for r in races:
            k = link_key(r.get('link', ''))
            if k and r.get('province'):
                by_key[k] = r
    new_src = src
    changed = []
    for e in existing:
        cr = by_key.get(link_key(e.get('link', '')))
        if not cr:
            continue
        # link 串库保护：同 link 但两边名字毫无共同片段 → 这条 link 其实指向别的赛事，
        # 别拿它的省份/城市/日期去覆盖（zui 的 event id 偶有复用，如 35355）
        hn, hc = _hardnorm(e.get('name')), _hardnorm(cr.get('name'))
        if hn and hc and hn != hc and not (hn in hc or hc in hn or _shares_token(hn, hc)):
            continue
        prov_diff = e.get('province') != cr.get('province')
        city_diff = bool(cr.get('city')) and _city_conflicts(e.get('city'), cr.get('city'))
        # 爬虫地点串被截断 / 自带省份与记录矛盾 / 用"风景区"这类大范围地标顶替具体会场
        # → 不可信，保留库里旧值
        if city_diff and (_city_truncated(clean_city(cr['city']))
                          or (not prov_diff and _city_province_mismatch(
                              clean_city(cr['city']), cr.get('province')))
                          or (not prov_diff and _city_coarsens(
                              clean_city(e.get('city')), clean_city(cr['city'])))):
            city_diff = False
        # 同一个 link（最酷 event id）就代表同一场赛事 → 改期就该跟着改。
        # 日期不同步的话，改期后库里会一直停在旧日期（曾是「澜跑无锡」07-17 /「朱雀」10-31 的成因）。
        date_diff = bool(cr.get('date')) and e.get('date') != cr.get('date')
        end_diff = bool(cr.get('end_date')) and e.get('endDate') != cr.get('end_date')
        if not prov_diff and not city_diff and not date_diff and not end_diff:
            continue
        raw = e['_raw']
        new_raw = raw
        if date_diff:
            new_raw = re.sub(r'(?<![a-zA-Z])date:"((?:[^"\\]|\\.)*)"',
                             'date:' + json.dumps(cr['date'], ensure_ascii=False), new_raw, count=1)
        if end_diff:
            if 'endDate:"' in new_raw:
                new_raw = re.sub(r'endDate:"((?:[^"\\]|\\.)*)"',
                                 'endDate:' + json.dumps(cr['end_date'], ensure_ascii=False), new_raw, count=1)
            else:
                new_raw = re.sub(r'(?<![a-zA-Z])date:"((?:[^"\\]|\\.)*)"',
                                 lambda m: m.group(0) + ', endDate:' + json.dumps(cr['end_date'], ensure_ascii=False),
                                 new_raw, count=1)
        if prov_diff:
            new_raw = re.sub(r'province:"((?:[^"\\]|\\.)*)"',
                             'province:' + json.dumps(cr['province'], ensure_ascii=False), new_raw, count=1)
        if cr.get('city') and (prov_diff or city_diff):
            new_raw = re.sub(r'city:"((?:[^"\\]|\\.)*)"',
                             'city:' + json.dumps(clean_city(cr['city']), ensure_ascii=False), new_raw, count=1)
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            what = ('改省份' if prov_diff else [x for x, ok in
                    (('改城市', city_diff), ('改日期', date_diff), ('改结束日', end_diff)) if ok][:1] or ['综合'])
            changed.append(f"{e['name'][:20]}: {'/'.join(what)}")
        elif date_diff or end_diff or city_diff or prov_diff:
            # 行内容与快照不一致（本轮被别的步骤改过）→ 记一笔便于发现
            pass
    return new_src, changed


def sync_name(existing, crawled, src):
    """已有条目的名称若是 zuicool 当前名称的"子串"（赛事被补全/加了系列名）→ 更新为爬虫名。
    例：「2026 FUGA深圳100跑山赛」→「…暨TORX®中国站」。
    只在爬虫名更长、且规范化后包含现有名时触发，避免误改。"""
    from _lib.parse import normalize_name
    by_date = {}
    for plat, races in crawled.items():
        if plat != 'zuicool':
            continue
        for r in races:
            if r.get('date'):
                by_date.setdefault(r['date'], []).append(r)
    new_src = src
    changed = []
    for e in existing:
        ne = normalize_name(e['name'])
        if len(ne) < 6:
            continue
        for c in by_date.get(e.get('date', ''), []):
            if c.get('province') and e.get('province') and c['province'] != e['province']:
                continue
            nc = normalize_name(c.get('name', ''))
            if nc and nc != ne and ne in nc and len(nc) > len(ne):
                raw = e['_raw']
                new_raw = re.sub(r'name:"((?:[^"\\]|\\.)*)"',
                                 'name:' + json.dumps(c['name'], ensure_ascii=False), raw, count=1)
                if new_raw != raw:
                    new_src = new_src.replace(raw, new_raw, 1)
                    changed.append(f"{e['name'][:18]} → {c['name'][:26]}")
                break
    return new_src, changed


def sync_torx_tags(existing, src):
    """名称含 TORX 的条目补 'torx' 标签。
    tag 只在新增时写入、且 zuicool 侧 tags 是粘性的（沿用上次输出），历史条目不会自动补上。"""
    new_src = src
    changed = []
    for e in existing:
        if 'torx' in (e.get('tags') or []):
            continue
        if not any(kw in e['name'].lower() for kw in TORX_KW):
            continue
        raw = e['_raw']
        newtags = (e.get('tags') or []) + ['torx']
        new_raw = re.sub(r'tags:\[[^\]]*\]',
                         'tags:[' + ','.join(json.dumps(t, ensure_ascii=False) for t in newtags) + ']',
                         raw, count=1)
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            changed.append(f"{e['name'][:24]}: +torx")
    return new_src, changed


def _set_str_field(raw, key, val):
    """在单行赛事字面量里设置/删除字符串字段（保持字段顺序：替换原位，否则插到 link 之后）。"""
    pat = re.compile(rf'{key}:"((?:[^"\\]|\\.)*)"')
    m = pat.search(raw)
    if not val:
        if not m:
            return raw
        # 连同紧跟的一个分隔符一起删，避免留下 ", ," 或 ", }"
        return re.sub(rf',\s*{key}:"((?:[^"\\]|\\.)*)"', '', raw, count=1) \
            if re.search(rf',\s*{key}:"', raw) \
            else re.sub(rf'{key}:"((?:[^"\\]|\\.)*)",\s*', '', raw, count=1)
    lit = f'{key}:' + json.dumps(val, ensure_ascii=False)
    if m:
        return raw.replace(m.group(0), lit, 1)
    # 新字段：优先插在 wechat 后，其次 link 后，最后 status 前
    for anchor in ('wechat', 'link'):
        am = re.search(rf'{anchor}:"((?:[^"\\]|\\.)*)"', raw)
        if am:
            return raw.replace(am.group(0), am.group(0) + ', ' + lit, 1)
    return raw.replace('status:"', lit + ', status:"', 1)


_WECHAT_JUNK = {'已截止', '已结束', '未开始', '即将开始', '点此报名', '我要报名',
                '立即报名', '一键报名', '报名', '扫码', '点击', '关注'}
# 平台自身的报名小程序不是组织方小程序（页面「报名渠道」里常写），历史版本误写过
_MINIPROGRAM_JUNK = {'最酷马拉松报名', '最酷', '马拉松报名', '我要赛', '爱燃烧'}


def sync_contact(existing, crawled, src):
    """同步「公众号 / 小程序」：
      · 爬虫有新值 → 覆盖（修正历史上引号格式漏抓、把"已截止"按钮词当公众号等问题）
      · 爬虫无值、库里有值 → 保留（详情页偶尔不再写，但旧值仍有效）
      · 库里的值明显是按钮/状态噪声（如"已截止"）且爬虫无更好值 → 删除
    仅 zuicool 来源参与（其他平台本来就没有这两个字段）。"""
    by_key = {}
    for plat, races in crawled.items():
        if plat != 'zuicool':
            continue
        for r in races:
            k = link_key(r.get('link', ''))
            if k:
                by_key[k] = r
    new_src = src
    changed = []
    for e in existing:
        cr = by_key.get(link_key(e.get('link', '')))
        raw = e['_raw']
        cur_wx = e.get('wechat') or ''
        cur_mp0 = e.get('miniprogram') or ''
        if cr is None:
            # 已下架的历史赛事：爬虫不再覆盖，但库里的按钮/状态噪声值仍要清掉
            junk_raw = raw
            if cur_wx in _WECHAT_JUNK:
                junk_raw = _set_str_field(junk_raw, 'wechat', '')
            if cur_mp0 in _MINIPROGRAM_JUNK:
                junk_raw = _set_str_field(junk_raw, 'miniprogram', '')
            if junk_raw != raw:
                new_src = new_src.replace(raw, junk_raw, 1)
                changed.append(f"{e['name'][:20]}: 删噪声联系方式")
            continue
        new_raw = raw
        new_wx = (cr.get('wechat') or '').strip()
        # 增量跳过的赛事沿用上次输出，里面可能仍是旧解析器写进去的噪声值
        if new_wx in _WECHAT_JUNK:
            new_wx = ''
        if new_wx and new_wx != cur_wx:
            new_raw = _set_str_field(new_raw, 'wechat', new_wx)
            changed.append(f"{e['name'][:20]}: 公众号→{new_wx}")
        elif cur_wx in _WECHAT_JUNK:
            new_raw = _set_str_field(new_raw, 'wechat', '')
            changed.append(f"{e['name'][:20]}: 删噪声公众号 {cur_wx}")
        cur_mp = e.get('miniprogram') or ''
        new_mp = (cr.get('miniprogram') or '').strip()
        if new_mp in _MINIPROGRAM_JUNK:
            new_mp = ''      # 增量跳过的条目沿用的是旧解析器产物（平台报名入口）
        if new_mp and new_mp != cur_mp:
            new_raw = _set_str_field(new_raw, 'miniprogram', new_mp)
            changed.append(f"{e['name'][:20]}: 小程序→{new_mp}")
        elif cur_mp in _MINIPROGRAM_JUNK and cur_mp != new_mp:
            # 历史版本把平台自身报名入口（'最酷马拉松报名'）写进了小程序字段，清掉
            new_raw = _set_str_field(new_raw, 'miniprogram', '')
            changed.append(f"{e['name'][:20]}: 删平台小程序 {cur_mp}")
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
    return new_src, changed


def sync_reg_deadline(existing, crawled, src):
    """把列表卡片上的"报名截止"同步到已有条目（新增/更新/删除）。
    该字段来自列表卡片，不依赖详情页，因此每天都能拿到最新值。"""
    by_key = {}
    for plat, races in crawled.items():
        for r in races:
            k = link_key(r.get('link', ''))
            if k:
                by_key[k] = r
    new_src = src
    changed = 0
    for e in existing:
        cr = by_key.get(link_key(e.get('link', '')))
        if cr is None:
            continue
        newval = cr.get('reg_deadline') or ''
        if newval == (e.get('regDeadline') or ''):
            continue
        raw = e['_raw']
        if 'regDeadline:"' in raw:
            new_raw = re.sub(r'regDeadline:"((?:[^"\\]|\\.)*)"',
                             'regDeadline:' + json.dumps(newval, ensure_ascii=False), raw, count=1)
        elif newval:
            new_raw = re.sub(r'status:"', 'regDeadline:' + json.dumps(newval, ensure_ascii=False) + ', status:"', raw, count=1)
        else:
            continue
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            changed += 1
    return new_src, changed


def _merge_dists(old, new, drop_stale=False):
    """按组别（距离）逐字段合并：
      · 新有、旧无 → 加入（页面新增了组别）
      · 旧有、新无 → 保留（页面删了也别丢我们已有的）
                    drop_stale=True 时改为丢弃 —— zuicool 详情页是组别的权威来源，
                    页面上没有的组别就是我们解析错的脏 key（旧版整页扫 km 的残留）
      · 两边都有   → 用新的，但新缺 climb/time 时沿用旧的
    """
    old_by = {d.get('d'): d for d in old if d.get('d')}
    out, seen, dropped = [], set(), []
    for d in new:
        k = d.get('d')
        if not k:
            continue
        seen.add(k)
        o = old_by.get(k, {})
        item = {'d': k}
        for f in ('climb', 'time'):
            v = d.get(f) or o.get(f)
            if v:
                item[f] = v
        out.append(item)
    for d in old:
        if d.get('d') and d.get('d') not in seen:
            if drop_stale:
                dropped.append(d['d'])
            else:
                out.append(dict(d))
    # 与 sort_all_distances 保持同一顺序，否则每轮都会因"顺序不同"再改一次（不幂等）
    out.sort(key=lambda d: -int(''.join(c for c in (d.get('d') or '') if c.isdigit()) or 0))
    return out, dropped


def _dist_ratio_bad(dists, limit=400):
    """爬升率离谱的组别（m/km）。垂直爬升赛(VK) 本来就 300-500，所以只提示不拦。"""
    out = []
    for d in dists:
        km = int(''.join(c for c in (d.get('d') or '') if c.isdigit()) or 0)
        cl = int(''.join(c for c in (d.get('climb') or '') if c.isdigit()) or 0)
        if km and cl and cl / km > limit:
            out.append(f"{d['d']}/{d['climb']}({round(cl / km)}m/km)")
    return out


def merge_existing_distances(existing, crawled, src):
    """用爬虫的官方组别更新已有条目（按组别逐字段合并，见 _merge_dists）。
    只有 zuicool（结构化"场次组别"块）允许覆盖；其他平台仅在现有为空时补。
    闸门：详情页标题与赛事名对不上 → 说明 link 串了别的赛事，整条跳过并记录下来。"""
    import re as _re
    from _lib.parse import normalize_name
    by_link, by_key, by_lk = {}, {}, {}
    for plat, races in crawled.items():
        for r in races:
            link = r.get('link', '')
            if link:
                m = _re.match(r'https?://([^/?#]+)', link)
                if m:
                    by_link.setdefault(m.group(1), []).append((plat, r))
                kl = link_key(link)
                if kl:
                    by_lk.setdefault(kl, []).append((plat, r))
            k = (normalize_name(r.get('name', '')), r.get('date', ''))
            if k[0] and k[1]:
                by_key.setdefault(k, []).append((plat, r))
    new_src = src
    updated, mismatched, flagged, stale = 0, [], [], []
    for e in existing:
        matched = None
        # ① 先按 link_key 认人：zuicool 是 event id，其他平台是完整 URL。
        #    绝不能按"主机名 + 名称"认 —— zuicool 所有赛事的 host 都是 zuicool.com，
        #    同名不同届（UTO南京老山站 2/8、5/10、8/30、11/15）会被串成同一场，
        #    组别整批错配（踩过）。
        cand = by_lk.get(link_key(e.get('link', '')))
        if cand:
            cand.sort(key=lambda pr: 0 if pr[0] == 'zuicool' else 1)
            cand = cand[0]
            # zui 的 id 偶有复用（旧链接变成另一场赛事），要求两边名字仍有共同片段
            if _same_race_by_id(e, cand[1]):
                matched = cand
        # ② link 变了但仍是同一场（非 zuicool）：主机名 + 名称 + 日期都相同才算
        if not matched and e.get('link'):
            m = _re.match(r'https?://([^/?#]+)', e['link'])
            if m and m.group(1) not in ('zuicool.com', 'reg.zuicool.com'):
                for cplat, c in by_link.get(m.group(1), []):
                    if (normalize_name(c.get('name', '')) == normalize_name(e['name'])
                            and c.get('date') == e.get('date')):
                        matched = (cplat, c)
                        break
        # ③ 兜底：同名同日期，且去重后只剩一个 link_key（避免届次含糊时乱配）
        if not matched:
            cands = by_key.get((normalize_name(e['name']), e.get('date', '')), [])
            uniq = {link_key(c.get('link', '')) or f'{p}:{c.get("name")}': (p, c) for p, c in cands}
            if len(uniq) == 1:
                matched = next(iter(uniq.values()))
        if not matched:
            continue
        matched_plat, matched_race = matched
        if matched_race.get('title_ok') is False:
            mismatched.append(f"{e['name'][:28]}({e.get('link', '')[-8:]})")
            continue
        crawled_dists = matched_race.get('distances') or []
        existing_dists = e.get('distances') or []
        pending = bool(matched_race.get('dists_pending'))
        authoritative = bool(matched_race.get('dists_authoritative'))
        # 权威且新值为空 = 页面压根不分组 → 库里的旧组别是脏数据，要清掉，不能跳过
        if not crawled_dists and not (pending or authoritative):
            continue
        # zuicool 只在"本次真抓了详情"时才有权改库：增量跳过的条目沿用上次输出的旧值，
        # 那份值本身就是旧解析器的产物，再合并一次只会把假组别加回去（踩过：梅里100 加回 5K）
        if matched_plat == 'zuicool' and not authoritative and not pending:
            continue
        if matched_plat != 'zuicool' and existing_dists:
            continue
        # zuicool 详情页的 lead 块是组别的正式枚举 → 页面上没有的旧 key 一律视为脏数据
        drop_stale = matched_plat == 'zuicool' and not pending and authoritative
        if pending:
            merged, dropped = [], [d.get('d', '') for d in existing_dists]
        else:
            merged, dropped = _merge_dists(existing_dists, crawled_dists, drop_stale=drop_stale)
        if merged == existing_dists:
            continue
        raw = e['_raw']
        dm = _re.search(r'distances:\[([^\]]*)\]', e['_stripped'])
        if not dm or dm.group(0) not in raw:
            continue
        dist_str = ','.join(
            '{d:"' + str(d.get('d', '')) + '"'
            + (',climb:"' + d['climb'] + '"' if d.get('climb') else '')
            + (',time:"' + d['time'] + '"' if d.get('time') else '') + '}'
            for d in merged
        )
        new_raw = raw.replace(dm.group(0), 'distances:[' + dist_str + ']', 1)
        if new_raw != raw:
            new_src = new_src.replace(raw, new_raw, 1)
            updated += 1
            if dropped:
                stale.append(f"{e['name'][:34]}  删 {','.join(dropped)}  留 "
                             f"{','.join(d.get('d', '') for d in merged) or '（无）'}")
            bad = _dist_ratio_bad(merged)
            if bad:
                flagged.append(f"{e['name'][:26]}: {' '.join(bad)}")
    if stale:
        print(f'[merge] 组别清理：按详情页删除页面上不存在的旧组别 {len(stale)} 条')
        for x in stale:
            print(f'         {x}')
    if mismatched:
        print(f'[merge] ⚠ 详情页标题与赛事名不符（link 可能串了别的赛事），已跳过 {len(mismatched)} 条:')
        for x in mismatched[:8]:
            print(f'         {x}')
    if flagged:
        print(f'[merge] ⚠ 爬升率偏高（>400m/km，VK 赛属正常，人工扫一眼）{len(flagged)} 条:')
        for x in flagged[:8]:
            print(f'         {x}')
    return new_src, updated


def backup_data():
    """每次更新前备份 _race_data.js：
      - 本地 backup/race_data/_race_data_<时间戳>.js（保留最近 30，不入库）
      - 仓库 data_backup/_race_data_<日期>.js（保留最近 14，随 git 提交）
    目的：更新出问题时能一键回滚到上一版。
    """
    if not DATA_FILE.exists():
        return
    now = datetime.now()
    # 本地（细粒度：时间戳）
    LOCAL_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DATA_FILE, LOCAL_BACKUP_DIR / f'_race_data_{now.strftime("%Y%m%d_%H%M%S")}.js')
    for old in sorted(LOCAL_BACKUP_DIR.glob('_race_data_*.js'))[:-LOCAL_BACKUP_KEEP]:
        old.unlink()
    # 仓库（每天一份，随提交保留）
    REPO_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DATA_FILE, REPO_BACKUP_DIR / f'_race_data_{now.strftime("%Y%m%d")}.js')
    for old in sorted(REPO_BACKUP_DIR.glob('_race_data_*.js'))[:-REPO_BACKUP_KEEP]:
        old.unlink()


def main():
    print(f'[merge] 基准日期: {datetime.now().isoformat(timespec="seconds")}')
    backup_data()
    print('[merge] 已备份 _race_data.js（本地 + data_backup/）')
    existing, src = load_existing_races()
    crawled = load_crawled()
    print(f'[merge] 现有 {len(existing)} 场, 爬虫平台 {list(crawled.keys())}')
    claimed = claimed_official_hosts(crawled)
    # 已入库条目的 official 也算"认领"（增量抓取时 zuicool.json 可能没覆盖到全部）
    claimed |= {e['official'].lower() for e in existing if e.get('official')}
    if claimed:
        print(f'[merge] 已认领官方站点 {len(claimed)} 个')

    # 0. 跨平台去重：删除被其他条目认领官方站点的独立条目（如 utmb 英文重复）
    new_src, dropped = drop_claimed_duplicates(existing, claimed, src)
    if dropped:
        dropped_set = set(dropped)
        existing = [e for e in existing if e['name'] not in dropped_set]
        print(f'[merge] 去重删除 {len(dropped)} 场: {dropped[:5]}')

    # 同步类步骤会重写行内容，必须重新解析：否则某些条目在本轮被改过（如 status），
    # 后续步骤拿旧的 _raw 去 replace 会静默失败（日志却仍记成"已修正"）。
    def _reparse():
        return parse_races_text(new_src)

    # 0.5 清掉 endDate 早于 date 的不可能区间（必须在重算 status 之前）
    new_src, bad_end = drop_impossible_enddate(existing, new_src)
    if bad_end:
        print(f'[merge] 清除非法结束日 {len(bad_end)} 场: {bad_end[:3]}')

    existing = _reparse()
    # 0.6 旧 event id 已下架、同赛事换了新 id → link 指过去，后续同步步骤才能匹配上
    new_src, relinked = sync_link(existing, crawled, new_src)
    if relinked:
        print(f'[merge] 修正失效 link {len(relinked)} 场: {relinked[:3]}')

    existing = _reparse()
    # 0.7 同一 event id 仍在售但赛事改名了 → 跟上爬虫名（否则该条永远匹配不上）
    new_src, renamed = sync_rename(existing, crawled, new_src)
    if renamed:
        print(f'[merge] 同步改名 {len(renamed)} 场: {renamed[:3]}')

    existing = _reparse()
    # 0.75 条目挂在"只有预告"的 listing 上、同一赛事另有带组别的 listing → 换 link
    new_src, upgraded = upgrade_preview_links(existing, crawled, new_src)
    if upgraded:
        print(f'[merge] 换成更全的 listing {len(upgraded)} 场: {upgraded[:3]}')

    existing = _reparse()
    # 1. 重算 status
    new_src, status_changed = auto_recalc_status(existing, new_src)
    print(f'[merge] 重算 status: {status_changed} 场')

    # 1.2 修正已有条目的港澳台省份（详情页地点常误写为大陆）
    existing = _reparse()
    new_src, region_fixed = sync_region_province(existing, crawled, new_src)
    if region_fixed:
        print(f'[merge] 修正港澳台归属 {region_fixed} 场')

    existing = _reparse()
    # 1.25 同步省份/城市（以 zuicool 列表卡片为准，修正历史错配）
    new_src, loc_fixed = sync_city_province(existing, crawled, new_src)
    if loc_fixed:
        print(f'[merge] 修正省份/城市 {len(loc_fixed)} 场: {loc_fixed[:5]}')

    existing = _reparse()
    # 1.26 同步名称（zuicool 列表名更长且包含现有名 → 以爬虫为准）
    new_src, name_fixed = sync_name(existing, crawled, new_src)
    if name_fixed:
        print(f'[merge] 修正名称 {len(name_fixed)} 场: {name_fixed[:3]}')

    existing = _reparse()
    # 1.27 名称含 TORX 的条目补 'torx' 标签
    new_src, torx_fixed = sync_torx_tags(existing, new_src)
    if torx_fixed:
        print(f'[merge] 补 TORX 标签 {len(torx_fixed)} 场: {torx_fixed[:3]}')

    existing = _reparse()
    # 1.3 同步"报名截止"（来自列表卡片）
    new_src, dl_fixed = sync_reg_deadline(existing, crawled, new_src)
    if dl_fixed:
        print(f'[merge] 同步报名截止 {dl_fixed} 场')

    existing = _reparse()
    # 1.35 同步「公众号 / 小程序」（修正历史漏抓 + 清按钮噪声）
    new_src, contact_fixed = sync_contact(existing, crawled, new_src)
    if contact_fixed:
        print(f'[merge] 同步公众号/小程序 {len(contact_fixed)} 场')
        for x in contact_fixed[:6]:
            print(f'         {x}')

    existing = _reparse()
    # 1.5 补全已有赛事的 distances（climb/time）— 用 crawled 匹配更新
    new_src, fields_updated = merge_existing_distances(existing, crawled, new_src)
    print(f'[merge] 补全 distances: {fields_updated} 场')

    existing = _reparse()
    # 2. 检测 missing + 标 cancelled
    missing_log = detect_missing(existing, crawled)
    _found, _by_date = _crawler_index(crawled)
    new_src, cancelled, revived = mark_cancelled(existing, missing_log, new_src, _found, _by_date)
    print(f'[merge] 标 cancelled: {len(cancelled)} 场')
    if revived:
        print(f'[merge] 复活（又能抓到）{len(revived)} 场: {revived[:3]}')

    existing = _reparse()
    # 3. 检测 + 插入新赛事
    new_by_plat = detect_new(existing, crawled, claimed)
    if new_by_plat:
        new_src, added = insert_new_races(new_src, new_by_plat)
        print(f'[merge] 新增 {added} 场')

    # 3.5 最终去重（同 link_key / 同 name+date / 同源预告孪生 只留信息最全的）
    new_src, deduped = dedupe_final(new_src, crawled)
    if deduped:
        print(f'[merge] 最终去重 {len(deduped)} 场')

    # 3.55 删除已下架的陈旧重复（最酷改期后旧 listing 消失，留下与在售赛事同名的双份）
    new_src, stale_dropped = drop_stale_zuicool_duplicates(crawled, new_src)
    if stale_dropped:
        print(f'[merge] 删除已下架重复 {len(stale_dropped)} 场: {stale_dropped[:3]}')

    # 3.6 组别距离降序排序
    new_src, reordered = sort_all_distances(new_src)
    print(f'[merge] 组别排序 {reordered} 场')

    # 3.7 清洗已有的脏 city（换行/"关注"/"地点"前缀）
    new_src, city_fixed = sanitize_cities(new_src)
    if city_fixed:
        print(f'[merge] 清洗 city {city_fixed} 场')

    # 4. 写文件 + node 校验语法
    DATA_FILE.write_text(new_src, encoding='utf-8')
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    r = subprocess.run(
        ['node', '-e', f'module.exports = require({json.dumps(str(DATA_FILE))});'],
        capture_output=True, env=env, encoding='utf-8', errors='ignore'
    )
    if r.returncode != 0:
        print(f'[merge] ✗ 语法错误，回滚: {r.stderr[:300]}')
        DATA_FILE.write_text(src, encoding='utf-8')
        return
    print(f'[merge] ✓ _race_data.js 已更新（status_changed={status_changed}, cancelled={len(cancelled)}, added={len(new_by_plat)}）')
    pruned = prune_missing_log(existing, missing_log)
    if pruned:
        print(f'[merge] 清理 MISSING_LOG 陈旧/垃圾 key {len(pruned)} 个: {pruned[:5]}')
    save_missing_log(missing_log)

    # 5. 主报告
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_FILE, 'w', encoding='utf-8') as f:
        f.write(f'# 合并报告 — {datetime.now().strftime("%Y-%m-%d")}\n\n')
        f.write(f'- 现有: {len(existing)} 场\n')
        f.write(f'- 各平台抓取:\n')
        for plat, races in crawled.items():
            f.write(f'  - {plat}: {len(races)} 场\n')
        f.write(f'\n- **重算 status**: {status_changed} 场\n')
        f.write(f'- **标 cancelled**: {len(cancelled)} 场\n')
        f.write(f'- **新增**: {len(new_by_plat)} 场\n\n')
        if new_by_plat:
            f.write('## 新增赛事（已自动写入）\n\n')
            for k, (p, r) in sorted(new_by_plat.items(), key=lambda x: x[1][1].get('date', ''))[:50]:
                dists = '/'.join(d['d'] for d in r.get('distances', [])) or '-'
                f.write(f"- [{p}] {r.get('name','')[:40]} ({r.get('date','')})\n")
            if len(new_by_plat) > 50:
                f.write(f"\n*（共 {len(new_by_plat)} 场，仅展示前 50）*\n")
        if cancelled:
            f.write('\n## 本轮标 cancelled\n\n')
            for c in cancelled:
                f.write(f'- {c}\n')
        miss_now = [(n, v) for n, v in missing_log.items() if not v.get('cancelled') and v.get('days', 0) > 0]
        if miss_now:
            f.write(f'\n## 当前 missing (连续未抓到) — {len(miss_now)} 场\n\n')
            for n, v in sorted(miss_now, key=lambda x: -x[1].get('days', 0))[:30]:
                f.write(f'- {v.get("name","")}: {v.get("days",0)} 天\n')
    print(f'[merge] 报告: {REPORT_FILE}')


if __name__ == '__main__':
    main()