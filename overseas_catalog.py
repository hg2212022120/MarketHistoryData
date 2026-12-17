"""Overseas index presets and validation / 美日指数预设与校验。"""
import re

# Symbol mappings are candidate history endpoints, not promises of complete history.
# 代码为候选历史接口；实际历史可用性以联网返回为准。
BROAD = '主要/宽基指数'
SECTOR = '行业/主题指数'
STYLE = '红利/风格指数'
OTHER = '其他指数'
US = {
    '^IXIC': ('纳斯达克综合指数', BROAD), '^RUT': ('罗素2000', BROAD),
    '^RUI': ('罗素1000', BROAD), '^RUA': ('罗素3000', BROAD),
    '^MID': ('标普中盘400', BROAD), '^SML': ('标普小盘600', BROAD),
    '^OEX': ('标普100', BROAD), '^NYA': ('纽交所综合指数', BROAD),
    '^XAX': ('美国证券交易所综合指数', BROAD), '^W5000': ('威尔希尔5000', BROAD),
    '^RLG': ('罗素1000成长', STYLE), '^RLV': ('罗素1000价值', STYLE),
    '^RUO': ('罗素2000成长', STYLE), '^RUJ': ('罗素2000价值', STYLE),
    '^SP500LVOL': ('标普500低波动指数', STYLE),
    '^SOX': ('费城半导体指数', SECTOR), '^NBI': ('纳斯达克生物科技指数', SECTOR),
    '^BKX': ('KBW纳斯达克银行指数', SECTOR), '^BTK': ('NYSE Arca生物科技指数', SECTOR),
    '^XBD': ('NYSE Arca券商交易所指数', SECTOR), '^XAU': ('费城黄金白银指数', SECTOR),
    '^HUI': ('NYSE Arca金矿指数', SECTOR), '^XOI': ('NYSE Arca石油指数', SECTOR),
    '^DJT': ('道琼斯运输指数', SECTOR), '^DJU': ('道琼斯公用事业指数', SECTOR),
    '^VIX': ('VIX波动率指数', OTHER), '^VXN': ('纳斯达克100波动率指数', OTHER),
    '^RVX': ('罗素2000波动率指数', OTHER), '^VVIX': ('VIX波动率的波动率指数', OTHER),
    '^NYFANG': ('NYSE FANG+指数', SECTOR),
}
for code, label in [('10','能源'),('15','原材料'),('20','工业'),('25','可选消费'),('30','必需消费'),('35','医疗保健'),('40','金融'),('45','信息技术'),('50','通信服务'),('55','公用事业'),('60','房地产')]:
    US['^SP500-'+code] = ('标普500'+label+'指数', SECTOR)

# TSE 33 sectors in the JPX published order; Yahoo Japan 998430–998462.
# 东证33业种按JPX公布顺序；候选Yahoo Japan代码，响应标题再核对。
JP33 = [
 ('水产农林','水産・農林'),('矿业','鉱業'),('建筑','建設'),('食品','食料品'),('纺织','繊維'),('纸浆造纸','パルプ・紙'),('化学','化学'),('医药','医薬品'),('石油煤炭','石油・石炭'),('橡胶','ゴム'),('玻璃土石','ガラス・土石'),('钢铁','鉄鋼'),('有色金属','非鉄金属'),('金属制品','金属製品'),('机械','機械'),('电气设备','電気機器'),('运输设备','輸送用機器'),('精密设备','精密機器'),('其他制品','その他製品'),('电力燃气','電気・ガス'),('陆运','陸運'),('海运','海運'),('航空运输','空運'),('仓储运输','倉庫・運輸'),('信息通信','情報・通信'),('批发商社','卸売'),('零售','小売'),('银行','銀行'),('证券期货','証券'),('保险','保険'),('其他金融','その他金融'),('房地产','不動産'),('服务','サービス')]
JP = {f'{998430+i}.T': ('东证'+cn+'行业指数', SECTOR, ja) for i,(cn,ja) in enumerate(JP33)}
# TOPIX-17 sector sequence; validate the Japanese title before storing.
# TOPIX-17 行业序列；保存前核对日文标题。
JP17 = [('食品','食品'),('能源资源','エネルギー資源'),('建筑材料','建設・資材'),('原材料化学','素材・化学'),('医药','医薬品'),('汽车运输设备','自動車・輸送機'),('钢铁有色','鉄鋼・非鉄'),('机械','機械'),('电气精密','電機・精密'),('IT服务','情報通信・サービス'),('电力燃气','電力・ガス'),('运输物流','運輸・物流'),('商社批发','商社・卸売'),('零售','小売'),('银行','銀行'),('金融（除银行）','金融'),('房地产','不動産')]
JP.update({f'{998410+i}.T': ('TOPIX-17 '+cn, SECTOR, ja) for i,(cn,ja) in enumerate(JP17)})

# Official daily CSV file names linked by Nikkei Download Center.
# 日经官方下载中心明确链接的日度CSV文件名。
NIKKEI = {
 'jpx_nikkei_index_400': ('JPX日经400', BROAD),
 'jpx_nikkei_index_mid_small': ('JPX日经中小盘', BROAD),
 'nikkei_stock_index_300': ('日经300指数', BROAD),
 'nikkei_500_stock_average': ('日经500指数', BROAD),
 'nikkei_semiconductor_stock_index': ('日经半导体株指数', SECTOR),
 'nikkei_trading_company_stock_top10_index': ('日经十大商社指数', SECTOR),
 'nikkei_j_entertainment_content_index': ('日经娱乐内容产业指数', SECTOR),
 'nikkei_high_dividend_yield_50': ('日经225高股息50指数', STYLE),
 'nikkei_consecutive_dividend_growth_stock_index': ('日经连续增息股指数', STYLE),
 'nikkei_225_total_return_index': ('日经225全收益指数', STYLE),
 'nikkei_stock_average_vi': ('日经225波动率指数', OTHER),
}
MATSUI = {'.MTHR': ('东证Growth市场250', BROAD), '.TREIT': ('东证REIT指数', SECTOR)}
BASE_SYMBOLS = {('YFUS','^GSPC'):'标普500',('YFUS','^NDX'):'纳斯达克100',('YFUS','^DJI'):'道琼斯工业',('YFJP','^N225'):'日经225',('YJP','998405.T'):'TOPIX'}
PROVIDERS = {'YFUS':('USA','Yahoo Finance'), 'YFJP':('Japan','Yahoo Finance'), 'YJP':('Japan','Yahoo Japan'), 'NIKKEI':('Japan','日经官方CSV'), 'MATSUI':('Japan','松井证券（历史页）')}
PRESETS = {('YFUS',c):(n,g) for c,(n,g) in US.items()} | {('YJP',c):(n,g) for c,(n,g,_) in JP.items()} | {('NIKKEI',c):(n,g) for c,(n,g) in NIKKEI.items()} | {('MATSUI',c):(n,g) for c,(n,g) in MATSUI.items()}


def valid_overseas(provider, code):
    code = str(code).strip()
    if provider in ('YFUS','YFJP'):
        code = code.upper()
        if not re.fullmatch(r'\^[A-Z0-9][A-Z0-9._-]{0,21}|[A-Z0-9][A-Z0-9._-]{0,21}\.T' if provider=='YFJP' else r'\^[A-Z0-9][A-Z0-9._-]{0,21}', code):
            raise ValueError('Yahoo指数需明确指数代码，如 ^SOX、^RUT；不接受普通股票或ETF代码。')
    elif provider == 'YJP':
        code = code.upper()
        if not re.fullmatch(r'998[0-9]{3}\.T',code): raise ValueError('Yahoo Japan 国内指数代码示例：998457.T')
    elif provider == 'MATSUI':
        code = code.upper()
        if code not in MATSUI: raise ValueError('松井证券请选择内置指数。')
    elif provider == 'NIKKEI':
        code = code.lower()
        if code not in NIKKEI: raise ValueError('日经官方CSV请选择内置已核对的指数。')
    else: raise ValueError('未知数据源')
    return code


def overseas_key(provider, code):
    code = valid_overseas(provider,code)
    if (provider,code) in BASE_SYMBOLS: return BASE_SYMBOLS[provider,code]
    if (provider,code) in PRESETS: return PRESETS[provider,code][0]
    # Keep Excel sheet names short and stable; retain the display label in Sources.
    # 自选代码作为稳定工作表名；名称保留在Sources。
    return f'{provider}_{code}'


def overseas_category(market,code,name):
    if name in BASE_SYMBOLS.values(): return BROAD
    for (provider,c),(label,group) in PRESETS.items():
        if PROVIDERS[provider][0] == market and c == code: return group
    if any(x in name.casefold() for x in ('汇率','国债','cpi')): return '宏观数据'
    if any(x in name.casefold() for x in ('成长','价值','红利','股息','growth','value','dividend','quality','low volatility','equal weight','全收益')): return STYLE
    if any(x in name.casefold() for x in ('半导体','银行','保险','行业','sector','semiconductor','bank','biotech','technology','energy','health','financial','insurance','主题')): return SECTOR
    return BROAD if not code else OTHER
