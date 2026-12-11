#!/usr/bin/env python3
# scripts/backfill_wechat.py
# 一次性：为库里 link 指向 zuicool、但 wechat 为空的条目补公众号。
# 只从赛事详情页的「组委会联络方式」等区块抽取（extract_wechat），
# 并校验页面标题与赛事名一致（防 event id 复用串库），抓不到就保持为空。
# 用法: python scripts/backfill_wechat.py [--dry]
import sys, re, json, subprocess, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'crawlers'))
from _lib.http import fetch, get_session
from _lib.wechat import extract_wechat

DATA_FILE = ROOT / '_race_data.js'
DRY = '--dry' in sys.argv


def set_str_field(raw, key, val):
    pat = re.compile(rf'{key}:"((?:[^"\\]|\\.)*)"')
    m = pat.search(raw)
    lit = f'{key}:' + json.dumps(val, ensure_ascii=False)
    if m:
        return raw.replace(m.group(0), lit, 1)
    for anchor in ('wechat', 'link'):
        am = re.search(rf'{anchor}:"((?:[^"\\]|\\.)*)"', raw)
        if am:
            return raw.replace(am.group(0), am.group(0) + ', ' + lit, 1)
    return raw.replace('status:"', lit + ', status:"', 1)


def get_str(raw, key):
    m = re.search(rf'{key}:"((?:[^"\\]|\\.)*)"', raw)
    if not m:
        return None
    try:
        return json.loads('"' + m.group(1) + '"')
    except Exception:
        return m.group(1)


def norm(s):
    return re.sub(r'[^0-9a-zA-Z一-鿿]', '', s or '').lower()


def title_ok(page_title, race_name):
    if not page_title:
        return True
    from difflib import SequenceMatcher
    a, b = norm(page_title), norm(race_name)
    if not a or not b:
        return True
    return a in b or b in a or SequenceMatcher(None, a, b).ratio() >= 0.7


def page_title(html):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    t = ''
    for attrs in ({'property': 'og:title'}, {'name': 'og:title'}):
        meta = soup.find('meta', attrs=attrs)
        if meta and meta.get('content'):
            t = meta['content']
            break
    if not t and soup.title and soup.title.string:
        t = soup.title.string
    t = re.sub(r'\s+', ' ', (t or '')).strip()
    for sep in (' - ', ' | ', ' – ', '_'):
        if sep in t:
            t = t.split(sep)[0].strip()
    return t


def main():
    src = DATA_FILE.read_text(encoding='utf-8')
    lines = src.split('\n')
    s = get_session()
    filled, skipped_mismatch, still_empty, total = [], [], [], 0
    for i, line in enumerate(lines):
        st = line.strip()
        if not (st.startswith('{ name:') or st.startswith('{name:')):
            continue
        link = get_str(line, 'link') or ''
        if 'zuicool.com/event/' not in link:
            continue
        if get_str(line, 'wechat'):
            continue
        total += 1
        name = get_str(line, 'name') or ''
        html = fetch(link, session=s, timeout=15) or ''
        if not html:
            still_empty.append(name)
            continue
        if not title_ok(page_title(html), name):
            skipped_mismatch.append(name)
            continue
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')
        for el in soup.select('.events-list'):
            el.decompose()
        text = soup.get_text('\n', strip=True)
        wx = extract_wechat(text)
        if not wx:
            still_empty.append(name)
            continue
        new_line = set_str_field(line, 'wechat', wx)
        if new_line != line:
            lines[i] = new_line
            filled.append((name, wx))

    print(f'[backfill] 待补 {total}，补上 {len(filled)}，页面无公众号 {len(still_empty)}，标题不符跳过 {len(skipped_mismatch)}')
    for n, w in filled[:40]:
        print(f'  + {n[:30]} -> {w}')
    if DRY:
        print('[backfill] --dry：不写文件')
        return

    out = '\n'.join(lines)
    DATA_FILE.write_text(out, encoding='utf-8')
    env = os.environ.copy(); env['PYTHONIOENCODING'] = 'utf-8'
    r = subprocess.run(['node', '-e', f'module.exports = require({json.dumps(str(DATA_FILE))});'],
                       capture_output=True, env=env, encoding='utf-8', errors='ignore')
    if r.returncode != 0:
        DATA_FILE.write_text(src, encoding='utf-8')
        print('[backfill] ✗ 语法错误，已回滚: ' + r.stderr[:300])
        return
    print('[backfill] ✓ 语法 OK')


if __name__ == '__main__':
    main()
