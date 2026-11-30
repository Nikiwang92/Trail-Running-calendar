"""把 index.html 的 <style> 换成主题 CSS，生成 template/themes/theme_<slug>.html。

原则：只换 <style>，body 与所有 <script> 逐字不动（生成时强制校验）。
CSS = scripts/theme_css/base.css（结构底线，无设计语言）
    + scripts/theme_css/<slug>.css（主题）。

**构建基准**：template/index_base.html（从 index.html 导出的骨架，不随主题切换而变）。
不能直接读 index.html —— 它的 <style> 已换成当前部署主题的样式，再套主题会叠两层。

用法：python scripts/build_themes.py
输出：template/themes/theme_<slug>.html
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'template' / 'index_base.html'
OUT_DIR = ROOT / 'template' / 'themes'
CSS_DIR = ROOT / 'scripts' / 'theme_css'

STYLE_RE = re.compile(r'<style>[\s\S]*?</style>')
SCRIPT_RE = re.compile(r'<script(?![^>]*\bsrc=)[^>]*>[\s\S]*?</script>')

# 产物在 template/themes/ 下，数据在仓库根目录，相对路径要退两级
DATA_SRC_FROM = 'src="./_race_data.js"'
DATA_SRC_TO = 'src="../../_race_data.js"'

# (slug, 显示名)。paper 是当前 index.html 的主题，因此它的 CSS 不在这里重建，
# 只改 index.html 本身；这里只构建"换肤版"产物。
THEMES = [
    ('alpine', '像素高山 · Pixel Alpine'),
]


def main():
    src = SRC.read_text(encoding='utf-8')
    if DATA_SRC_FROM not in src:
        raise SystemExit(f'{SRC.name} 里找不到 {DATA_SRC_FROM}')
    src = src.replace(DATA_SRC_FROM, DATA_SRC_TO)
    m = STYLE_RE.search(src)
    if not m:
        raise SystemExit(f'{SRC.name} 里找不到 <style> 块')

    original_scripts = SCRIPT_RE.findall(src)
    original_tail = src[src.index('</style>') + len('</style>'):]

    base = (CSS_DIR / 'base.css').read_text(encoding='utf-8').strip()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # 只清掉本脚本生成的产物；手工维护的 theme_paper.html 等不能被误删
    for slug, _ in THEMES:
        old = OUT_DIR / f'theme_{slug}.html'
        if old.exists():
            old.unlink()

    ok = True
    for slug, label in THEMES:
        theme = (CSS_DIR / f'{slug}.css').read_text(encoding='utf-8').strip()
        # base 必须在前面：它是兜底默认值，主题要能覆盖它
        css = '/* ── 结构底线 ── */\n' + base + '\n\n' + theme + '\n'
        html = src[:m.start()] + '<style>\n' + css + '    </style>' + src[m.end():]

        if SCRIPT_RE.findall(html) != original_scripts:
            print(f'  !! {slug}: <script> 被改动，已中断')
            ok = False
            continue
        if html[html.index('</style>') + len('</style>'):] != original_tail:
            print(f'  !! {slug}: body 被改动，已中断')
            ok = False
            continue

        out = OUT_DIR / f'theme_{slug}.html'
        out.write_text(html, encoding='utf-8')
        print(f'  OK  {out.name:26} {out.stat().st_size / 1024:5.1f} KB   {label}')

    if not ok:
        raise SystemExit('有主题校验失败')
    print(f'\n共 {len(THEMES)} 份，脚本与 body 逐字校验全部通过。')


if __name__ == '__main__':
    main()
