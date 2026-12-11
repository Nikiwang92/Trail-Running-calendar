# crawlers/_lib/wechat.py
# 从详情页抽取公众号 / 小程序名称
import re

# 常见页面写法（最酷「组委会联络方式」区块）：
#   官方公众号：“西宏168”       微信公众号：【脚度体育】
#   【公众号】永不止 山野户外    微信公众号；原始人体育赛事
#   赛事公众号：FKT SPORTS       关注微信公众号 泰山E545户外
#   报名渠道：“朗途体育”公众号
# 名称里允许空格（永不止 山野户外 / 乐霖文化LELIN CULTURE），但不能跨过
# 分隔符（，。；、,;× 等）和括号，否则会吞掉后面的电话/邮箱。
_NAME = r'[^，。；、,;×（）()【】\[\]“”"「」『』《》\n]'
# 只认「公众号」类关键词；「微信号」多为个人客服号，单独作为低优先级兜底
_MP_KEYWORD = r'(?:官方微信公众号|微信公众号|赛事官方公众号|赛事公众号|官方微信公众平台|微信公众平台|公众平台|公众号|官方订阅号|官方微信平台|微信平台|官方微信)'

# 每项为 (regex, allow_ascii_only)；allow_ascii=True 时允许纯英文名称（XTERRA / FKT Sports）
WECHAT_PATTERNS = [
    # ① 关键字 + 引号/书名号/方括号包名
    (re.compile(_MP_KEYWORD + r'\s*[:：；;]?\s*[“"「『《【]\s*([^”"」』》】\n]{2,30})\s*[”"」』》】]'), True),
    # ② 关键字本身被方括号包住：【公众号】名称 / 【微信公众号】名称
    (re.compile(r'【[^】\n]{0,10}公众号[^】\n]{0,6}】\s*[:：]?\s*(' + _NAME + r'{2,30})'), True),
    # ③ 「X」公众号 / 【X】公众号
    (re.compile(r'[“"「『《【]\s*([^”"」』》】\n]{2,30})\s*[”"」』》】]\s*(?:公众号|微信)'), True),
    # ④ 关键字 + 冒号/分号 + 裸名（可含空格）
    (re.compile(_MP_KEYWORD + r'\s*[:：；;]\s*(' + _NAME + r'{2,30})'), True),
    # ⑤ 「关注公众号 X」这类没有标点的写法
    (re.compile(r'关注\s*' + _MP_KEYWORD + r'\s*[:：；;]?\s*([^\s，。；、,;×（）()【】\[\]“”"「」『』\n]{2,30})'), False),
    # ⑥ 关注 “X”
    (re.compile(r'关注\s*[“"「『【]\s*([^”"」』】\n]{2,30})\s*[”"」』】]'), False),
    # ⑦ 兜底：关注 X（无标点）
    (re.compile(r'关注\s*([一-龥][一-龥A-Za-z·&_\-]{1,29})'), False),
]
# 注意：不把「客服微信号 / 微信号」当公众号。那是个人号，字段语义不对。

MINIPROGRAM_PATTERNS = [
    (re.compile(r'[“"「『【]\s*([^”"」』】\n]{2,24}?)\s*[”"」』】]\s*小程序'), False),
    (re.compile(r'小程序\s*[:：]\s*[“"「『【]?\s*([^\s，。；、"“”「」』【】]{2,24})'), False),
]

# 平台自身的报名入口不是组织方小程序（页面常写「报名渠道：…、「最酷马拉松报名」小程序」），
# 显示它等于把"不知道"说成确定答案，直接不显示
MINIPROGRAM_PLATFORM_BLACKLIST = {'最酷马拉松报名', '最酷', '马拉松报名', '我要赛', '爱燃烧'}

_BLACKLIST = {
    '报名', '扫码', '点击', '关注', '查看', '了解更多', '获取', '官方', '微信', '公众号',
    '已截止', '已结束', '未开始', '即将开始', '暂无', '敬请期待', '赛事相关信息',
    '点此报名', '我要报名', '立即报名', '一键报名', '赛事报名',
}

_VERB_PREFIX = ('关注', '点此', '点击', '查看', '扫码', '报名', '立即', '我要', '您未绑定')

# 正文里的引导句（「后续详情敬请关注微信公众号 X」）：取引导语后的部分
_PROMPT_MARKERS = ('敬请关注', '请关注', '详情关注', '更多关注', '后续关注', '信息发布', '第一权威渠道')


def _first_valid(text, patterns, reject=None):
    """按 pattern 优先级返回第一个合法名称。reject 里的名字跳过、继续找下一个。"""
    if not text:
        return None
    for pat, allow_ascii in patterns:
        for m in pat.finditer(text):
            name = re.sub(r'\s+', ' ', m.group(1)).strip()
            if not name or name in _BLACKLIST:
                continue
            if reject and name in reject:
                continue
            for marker in _PROMPT_MARKERS:
                if marker in name:
                    name = name.split(marker)[-1].strip()
            name = name.lstrip(':：；; ')
            if len(name) < 2 or len(name) > 30:
                continue
            # 纯数字 / 电话 → 是联系方式，不是名称
            if re.fullmatch(r'[\d\s+\-]+', name):
                continue
            if not allow_ascii and not re.search(r'[一-龥]', name):
                continue
            if not re.search(r'[一-龥A-Za-z]', name):
                continue
            if any(name.startswith(v) for v in _VERB_PREFIX):
                continue
            # 「点此报名」这类纯按钮文案：短且以动词结尾。长名称如「最酷马拉松报名」是真名
            if len(name) <= 4 and any(name.endswith(v) for v in ('报名', '扫码', '点击', '关注', '查看', '了解', '获取', '咨询')):
                continue
            return name
    return None


def extract_wechat(text):
    """从文本中抽取公众号名称"""
    return _first_valid(text, WECHAT_PATTERNS)


def extract_miniprogram(text):
    """从文本中抽取小程序名称（页面上明写的组织方小程序）。
    平台自身的报名小程序（'最酷马拉松报名' 等）不算组织方小程序，跳过取下一个。"""
    return _first_valid(text, MINIPROGRAM_PATTERNS, reject=MINIPROGRAM_PLATFORM_BLACKLIST)


def is_valid_wechat(name):
    """验证公众号名称是否合理"""
    if not name or len(name) < 2 or len(name) > 30:
        return False
    if re.fullmatch(r'[\d\s+\-]+', name):
        return False
    if not re.search(r'[一-龥A-Za-z]', name):
        return False
    return name not in _BLACKLIST
