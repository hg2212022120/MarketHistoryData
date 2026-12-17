"""UI translations only; collection IDs and workbook names are unchanged.
仅翻译界面；采集标识及工作表名称保持不变。"""
from overseas_catalog import JP33, JP17

EN = {
    'MarketHistory V1.0 | 金融数据采集': 'MarketHistory V1.0 | Financial Data Collector',
    'V1.0  |  自选金融数据 · 日线指数 / 汇率 / 国债 · 月度 CPI': 'V1.0 | Custom financial data · Daily indices / FX / bond yields · Monthly CPI',
    '采集设置':'Collection settings', '运行模式':'Mode', '东方财富引擎':'Eastmoney engine', '输出目录':'Output folder',
    '选择目录':'Browse', '打开目录':'Open folder', '全部市场':'All markets', '中国':'China', '美国':'United States', '日本':'Japan',
    '搜索':'Search', '勾选可见':'Check visible', '取消可见':'Uncheck visible', '全部类别':'All categories',
    '主要/宽基指数':'Broad market', '红利/风格指数':'Dividend / style', '行业/主题指数':'Sector / theme', '香港指数':'Hong Kong indices',
    '行业板块':'Industry boards', '概念板块':'Concept boards', '地域板块':'Regional boards', '其他指数':'Other indices', '宏观数据':'Macro data',
    '选择':'Select', '市场':'Market', '类别':'Category', '数据名称':'Data name', '代码':'Symbol', '数据来源':'Source',
    '手动加入行情ID':'Add quote ID', '名称':'Name', '加入并勾选':'Add & check', '开始采集':'Start collection', '停止并保存':'Stop & save', '清空日志':'Clear log',
    '全历史联网采集':'Full history (online)', '联网增量更新':'Incremental (online)', '断点续传':'Resume', '仅本地导出':'Offline export',
    '就绪':'Ready', '完成':'Completed', '已停止并保存':'Stopped and saved', '完成但存在警告或错误，请查日志':'Finished with warnings or errors; see log',
    '正在采集 {n} 项':'Collecting {n} items', '已勾选 {n} 项 / 可见 {v} 项':'Checked {n} / visible {v}',
    '正在停止：等待当前请求返回并保存':'Stopping: waiting for current request and save', '目录加载结束，请查看日志':'Catalog loading finished; see log',
    '单击选择列 / 双击数据行 / 空格切换。代码示例：EM 124.HSTECH；YFUS ^SOX；YJP 998457.T。':'Click checkbox / double-click row / Space to toggle. Examples: EM 124.HSTECH; YFUS ^SOX; YJP 998457.T.',
    '列表固定按：中国 → 美国 → 日本；各市场按规模及代表性预设近似排序（非实时市值）；波动率、汇率、国债、CPI后置。':'Order: China → US → Japan; approximate size/importance, not live market cap. Volatility, FX, yields and CPI last.',
    '启动时不勾选任何项目。全历史模式重新联网，保留已有缓存。自选 Excel 输出到 MarketHistory/Selections/本次运行目录。\n':'No items are checked on startup. Full history requests data online and keeps cached history. Excel: MarketHistory/Selections/<run folder>.\n',
    '代码错误':'Invalid symbol', '目录':'Folder', '尚未生成输出目录':'The output folder does not exist yet.', '请选择':'Selection required', '至少勾选一组数据':'Check at least one data item.',
    '大量采集':'Large collection', '已选择 {n} 项，可能耗时较长。确认开始？':'{n} items selected. This may take a long time. Start?', '启动失败':'Launch failed',
    '停止采集':'Stop collection', '停止采集并保存后关闭窗口？':'Stop collection, save and close the window?',
    '\n已请求停止；正在执行的网络请求返回后安全停止。\n':'\nStop requested; collection will stop safely after the current request returns.\n',
    '\n退出代码：{code}。请查看日志中的实际输出目录及 Sources。\n':'\nExit code: {code}. See the log for the output directory and Sources sheet.\n',
    '目录缓存保存失败：{error}\n':'Could not save catalog cache: {error}\n',
    '目录返回 {n} 个指数；新增项目默认不勾选。\n':'Catalog returned {n} indices; new entries are unchecked.\n',
    '请输入符合所选来源的指数或板块代码。':'Enter a valid index or board symbol for the selected provider.',
    '语言':'Language',
    '东方财富':'Eastmoney', '日本财务省':'Japan Ministry of Finance', '日经官方CSV':'Nikkei official CSV', '松井证券（历史页）':'Matsui Securities (history)',
    '人民币汇率':'USD/CNY exchange rate','日元汇率':'USD/JPY exchange rate','10年国债收益率':'10-year government bond yield','CPI月度':'Monthly CPI',
}

# Descriptive English display names, not renamed backend identifiers.
# 英文名称仅用于显示，不修改后端标识。
NAMES = {
 '上证指数':'SSE Composite','沪深300':'CSI 300','中证1000':'CSI 1000','创业板指':'ChiNext Index','科创50':'STAR 50',
 '深证成指':'SZSE Component','深证综指':'SZSE Composite','中小100':'SME 100','深证100R（全收益）':'SZSE 100 Total Return','深证100':'SZSE 100','创业板综':'ChiNext Composite','创业板50':'ChiNext 50','北证50':'BSE 50','上证50':'SSE 50','上证180':'SSE 180','上证380':'SSE 380','上证A股':'SSE A Share','深证A股':'SZSE A Share','中证500':'CSI 500','中证800':'CSI 800','中证全指':'CSI All Share','中证A100':'CSI A100','中证A500':'CSI A500','中证A50':'CSI A50','中证2000':'CSI 2000','国证1000':'CNI 1000','国证2000':'CNI 2000','科创综指（含分红）':'STAR Composite (with dividends)','科创100':'STAR 100',
 '上证红利':'SSE Dividend','中证红利':'CSI Dividend','红利低波':'CSI Dividend Low Volatility','300红利低波':'CSI 300 Dividend Low Volatility',
 '中证银行':'CSI Banks','保险主题':'Insurance Theme','中证白酒':'CSI Baijiu','中华半导体芯片':'CES Semiconductor Chips','中证消费':'CSI Consumer Staples','中证医药':'CSI Health Care','中证金融':'CSI Financials','中证信息':'CSI Information Technology','中证电信':'CSI Telecommunications','中证公用':'CSI Utilities','中证能源':'CSI Energy','中证材料':'CSI Materials','中证工业':'CSI Industrials','中证可选':'CSI Consumer Discretionary','中证医疗':'CSI Medical','证券公司':'Securities Companies','中证军工':'CSI Defense','中证新能':'CSI New Energy','5G通信':'5G Communications','动漫游戏':'Animation & Gaming','中证汽车':'CSI Automobiles','金融科技':'FinTech','中证高装':'CSI High-end Equipment','中证光伏产业':'CSI Solar Industry','CS人工智':'CSI Artificial Intelligence','中证半导体产业':'CSI Semiconductor Industry',
 '恒生指数':'Hang Seng Index','恒生科技指数':'Hang Seng TECH','恒生中国企业指数':'Hang Seng China Enterprises','恒生AH股溢价指数':'Hang Seng China AH Premium','恒生医疗保健指数':'Hang Seng Healthcare','半导体（东财行业板块）':'Semiconductors (Eastmoney industry board)','半导体概念（东财概念板块）':'Semiconductor theme (Eastmoney concept board)',
 '标普500':'S&P 500','纳斯达克100':'Nasdaq-100','道琼斯工业':'Dow Jones Industrial Average','纳斯达克综合指数':'Nasdaq Composite','罗素2000':'Russell 2000','罗素1000':'Russell 1000','罗素3000':'Russell 3000','标普中盘400':'S&P MidCap 400','标普小盘600':'S&P SmallCap 600','标普100':'S&P 100','纽交所综合指数':'NYSE Composite','美国证券交易所综合指数':'NYSE American Composite','威尔希尔5000':'Wilshire 5000','罗素1000成长':'Russell 1000 Growth','罗素1000价值':'Russell 1000 Value','罗素2000成长':'Russell 2000 Growth','罗素2000价值':'Russell 2000 Value','标普500低波动指数':'S&P 500 Low Volatility','费城半导体指数':'PHLX Semiconductor Index','纳斯达克生物科技指数':'Nasdaq Biotechnology','KBW纳斯达克银行指数':'KBW Nasdaq Bank Index','NYSE Arca生物科技指数':'NYSE Arca Biotechnology','NYSE Arca券商交易所指数':'NYSE Arca Securities Broker/Dealer','费城黄金白银指数':'PHLX Gold/Silver','NYSE Arca金矿指数':'NYSE Arca Gold BUGS','NYSE Arca石油指数':'NYSE Arca Oil','道琼斯运输指数':'Dow Jones Transportation Average','道琼斯公用事业指数':'Dow Jones Utility Average','VIX波动率指数':'Cboe VIX','纳斯达克100波动率指数':'Cboe Nasdaq-100 Volatility (VXN)','罗素2000波动率指数':'Cboe Russell 2000 Volatility (RVX)','VIX波动率的波动率指数':'Cboe VVIX','NYSE FANG+指数':'NYSE FANG+',
 '日经225':'Nikkei 225','TOPIX':'TOPIX','JPX日经400':'JPX-Nikkei 400','JPX日经中小盘':'JPX-Nikkei Mid and Small Cap','日经300指数':'Nikkei 300','日经500指数':'Nikkei 500','日经半导体株指数':'Nikkei Semiconductor Stock Index','日经十大商社指数':'Nikkei Trading Company Stock Top 10','日经娱乐内容产业指数':'Nikkei Entertainment Content Index','日经225高股息50指数':'Nikkei 225 High Dividend Yield 50','日经连续增息股指数':'Nikkei Consecutive Dividend Growth','日经225全收益指数':'Nikkei 225 Total Return','日经225波动率指数':'Nikkei 225 Volatility Index','东证Growth市场250':'TSE Growth Market 250','东证REIT指数':'TSE REIT Index',
}
for cn, en in zip(['能源','原材料','工业','可选消费','必需消费','医疗保健','金融','信息技术','通信服务','公用事业','房地产'], ['Energy','Materials','Industrials','Consumer Discretionary','Consumer Staples','Health Care','Financials','Information Technology','Communication Services','Utilities','Real Estate']):
    NAMES['标普500'+cn+'指数'] = 'S&P 500 '+en
for (cn,_), en in zip(JP33, ['Fishery, Agriculture & Forestry','Mining','Construction','Foods','Textiles & Apparel','Pulp & Paper','Chemicals','Pharmaceuticals','Oil & Coal Products','Rubber Products','Glass & Ceramics','Iron & Steel','Nonferrous Metals','Metal Products','Machinery','Electric Appliances','Transportation Equipment','Precision Instruments','Other Products','Electric Power & Gas','Land Transportation','Marine Transportation','Air Transportation','Warehousing & Harbor Transportation','Information & Communication','Wholesale Trade','Retail Trade','Banks','Securities & Commodity Futures','Insurance','Other Financing Business','Real Estate','Services']):
    NAMES['东证'+cn+'行业指数'] = 'TSE '+en
for (cn,_), en in zip(JP17, ['Foods','Energy Resources','Construction & Materials','Raw Materials & Chemicals','Pharmaceuticals','Automobiles & Transportation Equipment','Steel & Nonferrous Metals','Machinery','Electric Appliances & Precision Instruments','IT & Services','Electric Power & Gas','Transportation & Logistics','Commercial & Wholesale Trade','Retail Trade','Banks','Financials (ex Banks)','Real Estate']):
    NAMES['TOPIX-17 '+cn] = 'TOPIX-17 '+en


def translate(text, language='zh', **values):
    return (EN.get(text, NAMES.get(text, text)) if language == 'en' else text).format(**values) if values else (EN.get(text, NAMES.get(text, text)) if language == 'en' else text)
