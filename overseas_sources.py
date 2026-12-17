"""Independent overseas data adapters / 美日扩展指数数据接口。"""
from io import StringIO
import re
import unicodedata
from lxml import html
import pandas as pd
from overseas_catalog import JP, NIKKEI, MATSUI, valid_overseas


def compact(s):
    return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC', str(s))).casefold()


def jp_table(text, code):
    # Verify the quote type and title; never treat an ETF table as an index.
    # 验证行情类别与标题，绝不将ETF作为指数。
    tree = html.fromstring(text)
    headings = ' '.join(x.text_content() for x in tree.xpath('//h1|//h2'))
    if '国内指数' not in tree.text_content() or code not in tree.text_content():
        raise ValueError('Yahoo Japan未确认国内指数及代码')
    if code in JP and compact(JP[code][2]) not in compact(headings):
        raise ValueError('Yahoo Japan指数名称不匹配: '+headings[:150])
    # A reported row count prevents an unnecessary request after an exact 20-row final page.
    # 若页面显示总记录数，避免最后一页刚好20行时额外请求空页。
    total=re.search(r'[0-9,]+\s*[〜～~–-]\s*[0-9,]+\s*/\s*([0-9,]+)\s*件', tree.text_content())
    for t in pd.read_html(StringIO(text)):
        if '日付' in t.columns and '終値' in t.columns:
            if total: t.attrs['total_rows']=int(total.group(1).replace(',',''))
            return t
    raise ValueError('Yahoo Japan未返回历史日线表')


def parse_nikkei_csv(text):
    # Identify the date header and explicit value columns; reject ambiguous formats.
    # 识别日期表头及指数值列，不猜测不明字段。
    lines=text.lstrip('\ufeff').splitlines()
    for i,line in enumerate(lines[:15]):
        if re.match(r'^\s*"?(?:date|日付|年月日)"?\s*,',line,re.I): break
    else: raise ValueError('日经CSV未找到日期表头')
    df=pd.read_csv(StringIO('\n'.join(lines[i:])))
    df.columns=[str(c).strip().lstrip('\ufeff') for c in df.columns]
    date=df.columns[0]
    out=pd.DataFrame({'Date':df[date].astype('string').str.strip()})
    aliases={'open':'Open','high':'High','low':'Low','close':'Close','終値':'Close','始値':'Open','高値':'High','安値':'Low','value':'Close','indexvalue':'Close','指数値':'Close','index':'Close'}
    for col in df.columns[1:]:
        target=aliases.get(compact(col))
        if target: out[target]=df[col]
    if 'Close' not in out:
        candidates=[c for c in df.columns[1:] if pd.to_numeric(df[c].astype(str).str.replace(',','',regex=False),errors='coerce').notna().any() and compact(c) not in ('open','high','low','始値','高値','安値')]
        if len(candidates)!=1: raise ValueError('日经CSV指数值列不明确: '+str(list(df.columns)))
        out['Close']=df[candidates[0]]
    return out


def matsui_table(text, code):
    # Public page may only contain a recent interval; never claim full history.
    # 公开页面可能只提供近期历史；不能据此认定完整。
    tree=html.fromstring(text)
    required='グロース市場250' if code=='.MTHR' else 'REIT指数'
    if compact(required) not in compact(' '.join(x.text_content() for x in tree.xpath('//title|//h1|//h2'))):
        raise ValueError('松井证券指数名称未通过验证')
    for t in pd.read_html(StringIO(text)):
        t.columns=[str(c).strip() for c in t.columns]
        if ('日付' in t.columns or '年月日' in t.columns) and '終値' in t.columns:
            return t.rename(columns={'年月日':'日付'})
    raise ValueError('公开历史页未返回可解析日线；不以ETF替代')


def filter_yahoo_search(quotes, market):
    # Search is discovery only. Chart metadata verifies index and country again.
    # 搜索仅发现候选，采集时再验证指数类型及市场。
    provider='YFUS' if market=='USA' else 'YFJP'
    us={'SNP','DJI','NIM','NGM','NCM','NYQ','ASE','PCX','BTS','WCB','CBT','CXI','CBOE','NAS','NMS','INDEX','GIDS','IND'}
    jp={'JPX','TYO','OSA','OSE','TKS'}
    result={}
    for q in quotes:
        if q.get('quoteType')!='INDEX': continue
        ex=str(q.get('exchange','')).upper()
        disp=str(q.get('exchDisp','')).casefold()
        if market=='USA' and not (ex in us or any(x in disp for x in ('nasdaq','nyse','chicago','cboe','s&p','dow jones'))): continue
        if market=='Japan' and not (ex in jp or any(x in disp for x in ('tokyo','osaka','japan'))): continue
        try: code=valid_overseas(provider,q['symbol'])
        except (ValueError,KeyError): continue
        label=q.get('shortname') or q.get('longname') or code
        result[code]=(provider,code,str(label)[:120])
    return list(result.values())


def search_yahoo(query, market):
    import yfinance as yf
    return filter_yahoo_search(yf.Search(query, max_results=40, news_count=0, lists_count=0, timeout=20).quotes,market)
