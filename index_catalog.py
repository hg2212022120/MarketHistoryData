"""Eastmoney index identity and catalog groups / 东方财富指数标识和目录分组。"""
import re
from overseas_catalog import valid_overseas, overseas_key, overseas_category

BASE_IDS = {'1.000001':'上证指数','1.000300':'沪深300','1.000852':'中证1000',
            '0.399006':'创业板指','1.000688':'科创50'}
ORIGINAL_PRESETS = {'2.H30269':'红利低波','0.399986':'中证银行','0.399809':'保险主题',
                    '0.399997':'中证白酒','2.990001':'中华半导体芯片'}
# Explicit IDs are candidates until the history response is validated.
# 预设为明确行情ID，实际历史可用性以联网返回为准。
BROAD = {
    '0.399001':'深证成指','0.399106':'深证综指','0.399005':'中小100',
    '0.399004':'深证100R（全收益）','0.399330':'深证100','0.399102':'创业板综',
    '0.399673':'创业板50','0.899050':'北证50','1.000016':'上证50',
    '1.000010':'上证180','1.000009':'上证380','1.000002':'上证A股',
    '0.399107':'深证A股','1.000905':'中证500','1.000906':'中证800',
    '1.000985':'中证全指','1.000903':'中证A100','1.000510':'中证A500',
    '2.930050':'中证A50','2.932000':'中证2000','0.399311':'国证1000',
    '0.399303':'国证2000','1.000680':'科创综指（含分红）','1.000698':'科创100',
}
STYLE = {'1.000015':'上证红利','1.000922':'中证红利','2.H30269':'红利低波',
         '2.930740':'300红利低波'}
SECTOR = {
    '0.399986':'中证银行','0.399809':'保险主题','0.399997':'中证白酒','2.990001':'中华半导体芯片',
    '1.000932':'中证消费','1.000933':'中证医药','1.000934':'中证金融',
    '1.000935':'中证信息','1.000936':'中证电信','1.000937':'中证公用',
    '1.000928':'中证能源','1.000929':'中证材料','1.000930':'中证工业','1.000931':'中证可选',
    '0.399989':'中证医疗','0.399975':'证券公司','0.399967':'中证军工',
    '0.399808':'中证新能','2.931079':'5G通信','2.930901':'动漫游戏',
    '2.931008':'中证汽车','2.930986':'金融科技','2.930599':'中证高装',
    '2.931151':'中证光伏产业','2.930713':'CS人工智','2.931865':'中证半导体产业',
}
HK = {'100.HSI':'恒生指数','124.HSTECH':'恒生科技指数','124.HSCEI':'恒生中国企业指数',
      '100.HSAHP':'恒生AH股溢价指数','124.HSHCI':'恒生医疗保健指数'}
BOARDS = {'90.BK1036':'半导体（东财行业板块）','90.BK0917':'半导体概念（东财概念板块）'}
PRESETS = {**ORIGINAL_PRESETS, **BROAD, **STYLE, **SECTOR, **HK, **BOARDS}
BASE = {
    'China': list(BASE_IDS.values())+['人民币汇率','10年国债收益率','CPI月度'],
    'USA': ['标普500','纳斯达克100','道琼斯工业','10年国债收益率','CPI月度'],
    'Japan': ['日经225','TOPIX','日元汇率','10年国债收益率','CPI月度'],
}
KNOWN = BASE_IDS | PRESETS
MARKET_ORDER = {'China':0,'USA':1,'Japan':2}

# Display priority approximates overall market size / representative importance.
# 显示优先级近似按指数规模/代表性排序；宏观数据统一排到最后。
DISPLAY_PRIORITY = {
    'China': {
        '上证指数': 10, '深证成指': 11, '沪深300': 12, '中证A500': 13, '中证500': 14,
        '中证800': 15, '中证1000': 16, '中证2000': 17, '上证50': 18, '中证A50': 19,
        '科创50': 20, '科创100': 21, '创业板指': 22, '创业板50': 23,
        '深证100': 24, '中证全指': 25, '中证A100': 26, '深证综指': 27, '上证180': 28,
        '上证380': 29, '上证A股': 30, '深证A股': 31, '北证50': 32,
        '恒生指数': 40, '恒生中国企业指数': 41, '恒生科技指数': 42, '恒生AH股溢价指数': 43,
        '红利低波': 50, '上证红利': 51, '中证红利': 52, '300红利低波': 53,
        '中证银行': 60, '证券公司': 61, '保险主题': 62, '中证金融': 63, '中证消费': 64,
        '中证医药': 65, '中证医疗': 66, '中证信息': 67, '中华半导体芯片': 68, '中证半导体产业': 69,
        '中证军工': 70, '中证新能': 71, '中证光伏产业': 72, 'CS人工智': 73,
        '人民币汇率': 9000, '10年国债收益率': 9001, 'CPI月度': 9002,
    },
    'USA': {
        '标普500': 10, '纳斯达克100': 11, '纳斯达克综合指数': 12, '道琼斯工业': 13,
        '罗素3000': 14, '威尔希尔5000': 15, '罗素1000': 16, '罗素2000': 17,
        '纽交所综合指数': 18, '美国证券交易所综合指数': 19, '标普100': 20, '标普中盘400': 21, '标普小盘600': 22,
        '费城半导体指数': 40, '标普500信息技术指数': 41, '标普500金融指数': 42, '标普500医疗保健指数': 43,
        '纳斯达克生物科技指数': 44, 'KBW纳斯达克银行指数': 45,
        '10年国债收益率': 9001, 'CPI月度': 9002,
    },
    'Japan': {
        '日经225': 10, 'TOPIX': 11, 'JPX日经400': 12, 'JPX日经中小盘': 13,
        '日经300指数': 14, '日经500指数': 15, '东证Growth市场250': 16, '东证REIT指数': 17,
        '日经半导体株指数': 40, '日经225高股息50指数': 41, '日经连续增息股指数': 42,
        '东证银行行业指数': 50, '东证保险行业指数': 51, 'TOPIX-17 银行': 52, 'TOPIX-17 金融（除银行）': 53,
        '日元汇率': 9000, '10年国债收益率': 9001, 'CPI月度': 9002,
    },
}

CATALOG_GROUPS = {
    '沪深京及中证指数': 'b:MK0010,m:1+t:1,m:0+t:5,m:1+s:3,m:2',
    '香港指数': 'm:124,m:125,m:305',
    '行业板块': 'm:90+t:2+f:!50',
    '概念板块': 'm:90+t:3+f:!50',
    '地域板块': 'm:90+t:1+f:!50',
}
CATEGORIES = ['主要/宽基指数','红利/风格指数','行业/主题指数','香港指数','行业板块','概念板块','地域板块','其他指数','宏观数据']


def valid_code(provider, code):
    if provider != 'EM': return valid_overseas(provider, code)
    code = str(code).strip().upper()
    pattern = r'(?:(?:0|1|2)\.[A-Z0-9]{6}|90\.BK[0-9]{4}|(?:124|125|305)\.[A-Z0-9]{1,16}|100\.(?:HSI|HSCEI|HSTECH|HSAHP))'
    if provider != 'EM' or not re.fullmatch(pattern, code):
        raise ValueError('请输入明确的东方财富指数/板块行情ID，如 1.000001、2.H30269、124.HSTECH、90.BK1036；不接受裸代码。')
    return code


def internal_code(code):
    market, bare = valid_code('EM', code).split('.', 1)
    return {'0':'sz','1':'sh','2':'zz'}[market] + bare if market in ('0','1','2') else code


def quote_parts(code):
    # Preserve old cache keys for Shanghai, Shenzhen and CSI / 兼容原缓存键。
    if '.' in code:
        return tuple(valid_code('EM',code).split('.',1))
    return {'sh':'1','sz':'0','zz':'2'}[code[:2]], code[2:]


def index_key(provider, code):
    if provider != 'EM': return overseas_key(provider, code)
    code = valid_code(provider, code)
    return KNOWN.get(code, f'EM_{code}')


def category(market, code, name):
    if market != 'China': return overseas_category(market, code, name)
    if not code:
        return '宏观数据' if any(x in name for x in ('汇率','国债','CPI')) else '主要/宽基指数'
    if code.startswith(('100.','124.','125.','305.')): return '香港指数'
    if code.startswith('90.'):
        for group in ('行业板块','概念板块','地域板块'):
            if group in name: return group
        return '其他指数'
    if code in BASE_IDS or code in BROAD: return '主要/宽基指数'
    if code in STYLE or any(x in name for x in ('红利','低波','价值','成长','等权','质量','动量')): return '红利/风格指数'
    if code in SECTOR or any(x in name for x in ('半导体','芯片','银行','保险','白酒','医药','医疗','证券','军工','光伏','能源','汽车','消费','机器人','人工智能','电池','通信','金融','科技','电子','计算机','煤炭','有色','地产','工业','材料','公用','电力','环保','农业','食品','游戏','传媒')): return '行业/主题指数'
    return '其他指数'


def _display_priority(market, name, code):
    # Non-equity-size indicators have no comparable constituent market cap.
    # 非股票市值指标没有可比的成分股总市值，统一后置。
    if any(x in name.casefold() for x in ('波动率', '恐慌指数', '溢价指数', 'volatility', 'premium')) or code in ('^VIX', '^VXN', '^RVX', '^VVIX'):
        return 8500
    mapping = DISPLAY_PRIORITY.get(market, {})
    if name in mapping:
        return mapping[name]
    if any(x in name for x in ('汇率', '国债', 'CPI')):
        return 9000
    group = category(market, code, name)
    group_rank = {
        '主要/宽基指数': 100,
        '香港指数': 150,
        '红利/风格指数': 200,
        '行业/主题指数': 300,
        '行业板块': 350,
        '概念板块': 360,
        '地域板块': 370,
        '其他指数': 500,
        '宏观数据': 9000,
    }
    return group_rank.get(group, 500)


def ordered_items(items):
    # Sort on every render by market and approximate size / representativeness.
    # 每次渲染按市场及指数代表性排序；无市值口径的宏观数据排到最后。
    def key(item):
        (market, sheet_name), (name, code, src, custom) = item
        return (
            MARKET_ORDER.get(market, 99),
            _display_priority(market, name, code),
            CATEGORIES.index(category(market, code, name)) if category(market, code, name) in CATEGORIES else 99,
            name,
            code,
        )
    return sorted(items.items(), key=key)


def parse_catalog(data, group='沪深京及中证指数'):
    if not isinstance(data, dict): raise ValueError('东方财富目录未返回有效数据')
    rows = data.get('diff')
    if isinstance(rows, dict): rows = list(rows.values())
    if not isinstance(rows, list): raise ValueError('东方财富目录字段不匹配')
    result = {}
    for row in rows:
        if not isinstance(row, dict): continue
        try:
            market = str(row['f13']); bare = str(row['f12']).strip().upper()
            if group == '香港指数' and market not in ('124','125','305','100'): continue
            if group.endswith('板块') and market != '90': continue
            if group == '沪深京及中证指数' and market not in ('0','1','2'): continue
            if market in ('0','1','2'): bare = bare.zfill(6)
            code = valid_code('EM', f'{market}.{bare}')
            name = str(row['f14']).strip()
        except (ValueError, KeyError): continue
        if name and name != '-':
            if group.endswith('板块'): name += f'（东财{group}）'
            result[code] = ('EM', code, name)
    return list(result.values()), int(data['total']), len(rows)
