"""Collect historical equity indices, FX, government bond yields and monthly CPI series.
A股指数独家使用东方财富，遵守限流冷却，不调用其他行情来源。
Eastmoney is used only for China indices and China 10Y yields.
东方财富仅用于中国指数及中国10年期国债收益率。
Run / 运行: python china_history.py / usa_history.py / japan_history.py
V1.0: Initial public release with bilingual Tkinter selection and shared cache.
V1.0：正式首发版，双语图形自选、A股指数独家东方财富、共享缓存。
Default output / 默认目录: MarketHistory (no version suffix / 无版本号)
Design references / 设计参考（独立实现，不复制第三方代码）:
- https://github.com/Micro-sheep/efinance (explicit quote ID, optional adapter)
- https://github.com/lisongxi/eastWealthCrawler (source health, incremental jobs)
- https://github.com/WangYang-Rex/eastmoney-data-sdk (field contract and throttling)
- https://github.com/Hongred04/a-share-atlas (validate responses, source-specific fields)
- https://github.com/18974372942/eastmoney-stock-crawler (CLI date windows; README only)
The default engine remains direct HTTP; efinance is an optional alternative for China indices only.
默认直连；efinance仅作为国内指数的可选引擎。遵守服务端限制，不通过切换引擎规避限流。
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime
from io import StringIO
import sqlite3
from collections import Counter
import json
import math
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, parse_qs
from urllib3.util.retry import Retry
from pathlib import Path
import time
from typing import Callable

import pandas as pd
from index_catalog import PRESETS, ORIGINAL_PRESETS, CATALOG_GROUPS, internal_code, quote_parts, index_key, valid_code, parse_catalog
import requests
from overseas_catalog import PRESETS as OVERSEAS_PRESETS, PROVIDERS, JP, NIKKEI, MATSUI
from overseas_sources import jp_table, parse_nikkei_csv, matsui_table

BASE = Path(__file__).resolve().parent
TODAY = pd.Timestamp(datetime.now().date())
END = (TODAY - pd.Timedelta(days=1)).strftime('%Y%m%d')
FIELDS = ['Date', 'Open', 'High', 'Low', 'Close', 'Volume', 'Amount', 'TurnoverRate', 'AdjClose', 'Amplitude', 'ChangePct', 'Change', 'SampleCount', 'TrailingPE']
ALIASES = {
    '样本数量': 'SampleCount', 'samplecount': 'SampleCount', '滚动市盈率': 'TrailingPE', 'trailingpe': 'TrailingPE',
    'date': 'Date', 'datetime': 'Date', 'observation_date': 'Date',
    '日期': 'Date', '时间': 'Date', '日付': 'Date',
    'open': 'Open', '开盘': 'Open', '开盘价': 'Open', '今开': 'Open', '始値': 'Open',
    'high': 'High', '最高': 'High', '最高价': 'High', '高値': 'High',
    'low': 'Low', '最低': 'Low', '最低价': 'Low', '安値': 'Low',
    'close': 'Close', '收盘': 'Close', '收盘价': 'Close', '最新价': 'Close', '终值': 'Close', '終値': 'Close',
    'volume': 'Volume', '成交量': 'Volume', '出来高': 'Volume',
    'amount': 'Amount', '成交额': 'Amount', '成交金额': 'Amount',
    'turnoverrate': 'TurnoverRate', 'turnover': 'TurnoverRate', '换手率': 'TurnoverRate',
    'amplitude': 'Amplitude', '振幅': 'Amplitude',
    'changepct': 'ChangePct', '涨跌幅': 'ChangePct',
    'change': 'Change', '涨跌额': 'Change', '涨跌': 'Change',
    'adj close': 'AdjClose', 'adjclose': 'AdjClose', 'adjusted close': 'AdjClose',
}
# Start date for the current source; full-history sources may ignore it.
# 当前来源的增量起点；不支持日期筛选的接口仍需全量读取。
FETCH_START = None
FETCH_END = None
TOPIX_BACKFILL_END = None
CACHE = None
SESSION = requests.Session()
VERSION = '1.0'
STOP_FILE = None

def check_stop():
    # Cooperative stop / 协作式停止，已提交数据不丢失。
    if STOP_FILE is not None and STOP_FILE.exists():
        raise KeyboardInterrupt

def pause(seconds):
    deadline = time.monotonic() + seconds
    while True:
        check_stop()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(remaining, 0.25))

RUN_STATS = Counter()
EM_KLINE_URL = 'https://push2his.eastmoney.com/api/qt/stock/kline/get'
EM_BOND_URL = 'https://datacenter.eastmoney.com/api/data/get'
EM_BOND_PENDING = 'em_bond_pending_v9'
EM_BOND_PAGE_SIZE = 20000
EM_GROUPS = ('quote', 'datacenter')
SESSION.headers.update({'User-Agent': 'MarketHistoryPersonalResearch/1.0'})


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    fetch: Callable[[], pd.DataFrame]
    note: str = ''
    optional: bool = False


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    # Standardize labels without inventing observations.
    # 统一字段名称，不填补或编造行情。
    if raw is None or raw.empty:
        raise ValueError('数据源返回空表')
    df = raw.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    if not any(ALIASES.get(str(c).strip().lower()) == 'Date' for c in df.columns):
        df = df.reset_index()
    df = df.rename(columns=lambda c: ALIASES.get(str(c).strip().lower(), str(c)))
    if 'Date' not in df or 'Close' not in df:
        raise ValueError(f'未找到日期或收盘价: {list(df.columns)}')
    if df.columns.duplicated().any():
        raise ValueError('数据源存在重复字段')
    dates = pd.to_datetime(df['Date'], errors='coerce')
    df['Date'] = dates.dt.tz_localize(None).dt.normalize()
    for col in FIELDS[1:]:
        if col in df:
            vals = df[col]
            if not pd.api.types.is_numeric_dtype(vals):
                vals = vals.astype('string').str.replace(',', '', regex=False)
            df[col] = pd.to_numeric(vals, errors='coerce')
            df[col] = df[col].replace([float('inf'), -float('inf')], float('nan'))
        else:
            df[col] = float('nan')
    # Exclude today conservatively, even if a market has already closed.
    # 保守排除当天，避免把尚未收盘的数据当作完整日线。
    df = df.loc[df['Date'].notna() & (df['Date'] < TODAY) & (df['Close'] > 0), FIELDS]
    df = df.sort_values('Date', kind='stable').drop_duplicates('Date', keep='last').reset_index(drop=True)
    if df.empty:
        raise ValueError('没有有效的已结束日线')
    return df


def get(url: str, **kwargs) -> requests.Response:
    check_stop()
    response = SESSION.get(url, timeout=(12, 45), **kwargs)
    response.raise_for_status()
    return response


def fred(code: str) -> pd.DataFrame:
    url = 'https://fred.stlouisfed.org/graph/fredgraph.csv'
    r = get(url, params={'id': code, 'cosd': FETCH_START.strftime('%Y-%m-%d') if FETCH_START is not None else '1900-01-01'})
    raw = pd.read_csv(StringIO(r.text))
    if code not in raw.columns:
        raise ValueError('FRED CSV 格式异常')
    return raw.rename(columns={code: 'Close'})


def yahoo(ticker: str) -> pd.DataFrame:
    import yfinance as yf
    window = {'start': FETCH_START.strftime('%Y-%m-%d'), 'end': TODAY.strftime('%Y-%m-%d')} if FETCH_START is not None else {'period': 'max'}
    return yf.Ticker(ticker).history(**window, interval='1d', auto_adjust=False,
                                     actions=False, timeout=30, raise_errors=True)


def ak_index(code: str, method: str) -> pd.DataFrame:
    import akshare as ak
    names = {
        'sina': ('index_zh_daily_sina', 'stock_zh_index_daily'),
        'tx': ('index_zh_daily_tx', 'stock_zh_index_daily_tx'),
    }
    fn = next((getattr(ak, n) for n in names[method] if callable(getattr(ak, n, None))), None)
    if fn is None:
        raise RuntimeError(f'AKShare 接口不可用: {names[method]}')
    if method == 'tx':
        return fn(symbol=code, start_date=FETCH_START.strftime('%Y%m%d') if FETCH_START is not None else '19900101', end_date=END)
    return fn(symbol=code)


class EastmoneySkipped(RuntimeError):
    """No network request was made because the server group cooldown stopped this run."""


class EastmoneyCooldown:
    # Independent persistent rate limits for quote and data-center servers.
    # 行情和数据中心独立限速、独立熔断。
    def __init__(self, interval=300.0, cooldown=360.0, group="quote"):
        self.group = group
        self.key = "em_next_request:" + group
        self.block_key = "em_blocked_until:" + group
        self.interval = interval
        self.cooldown = cooldown
        self.stopped = False
        self.rate_events = 0
        self.sent = 0
        self.engine = 'direct'

    @staticmethod
    def is_limited(exc):
        response = getattr(exc, 'response', None)
        status = getattr(response, 'status_code', getattr(exc, 'status_code', None))
        msg = str(exc).lower()
        return status in (403, 429) or any(t in msg for t in (
            '限流', '封禁', 'too many requests', 'rate limit', 'ratelimit',
            'remote end closed', 'remote disconnected', 'remotedisconnected',
            'connection aborted', 'connection reset', '断开了连接')) or (status == 503 and response is not None and bool(response.headers.get('Retry-After')))

    def defer(self, seconds):
        CACHE.set_meta(self.key, max(float(CACHE.meta(self.key, 0)), time.time()+seconds))

    def block(self, seconds):
        until = max(float(CACHE.meta(self.block_key, 0)), time.time()+seconds)
        CACHE.set_meta(self.block_key, until)
        self.defer(seconds)
        self.stopped = True

    def wait(self):
        check_stop()
        # Do not sleep through server restrictions; proceed with other sources.
        # 限流冷却期间不阻塞其他来源；下次运行再恢复。
        blocked = float(CACHE.meta(self.block_key, 0)) - time.time()
        if self.stopped or blocked > 0:
            raise EastmoneySkipped(f'东方财富 {self.group} 冷却/熔断，本轮暂缓；剩余 {max(0,blocked):.0f} 秒')
        remaining = float(CACHE.meta(self.key, 0)) - time.time()
        if remaining > 0:
            print(f'    东方财富 {self.group} 请求间隔 {remaining:.0f} 秒', flush=True)
            pause(remaining)

    @contextmanager
    def guard(self):
        # Each group has its own persistent guard; no cross-group redirect.
        # 各服务器组独立守卫，不跨组重定向。
        original = requests.sessions.Session.send
        def send(session, request, **kwargs):
            host = (urlsplit(request.url).hostname or '').lower()
            if not (host == 'eastmoney.com' or host.endswith('.eastmoney.com')):
                return original(session, request, **kwargs)
            group = 'datacenter' if host == 'datacenter.eastmoney.com' else 'quote'
            if group != self.group:
                raise ValueError(f'东方财富跨服务器组请求未执行：{host}')
            self.wait()
            self.defer(self.interval)  # persist before network I/O / 请求前即保存
            self.sent += 1
            try:
                if kwargs.get('timeout') is None:
                    kwargs['timeout'] = (15, 60)
                # Disable hidden transport retries and enforce TLS verification.
                # 关闭底层自动重试，强制TLS证书校验，避免请求次数失控。
                if urlsplit(request.url).scheme != 'https':
                    raise ValueError('东方财富仅允许 HTTPS 请求')
                kwargs['verify'] = True
                adapter = session.get_adapter(request.url)
                saved_retries = adapter.max_retries
                adapter.max_retries = Retry(total=0, connect=0, read=0, status=0, redirect=0)
                try:
                    response = original(session, request, **kwargs)
                finally:
                    adapter.max_retries = saved_retries
                response.raise_for_status()
                # Validate the actual server identity before a library can relabel it.
                # 在第三方库重写代码前验证实际返回的证券和市场。
                if urlsplit(request.url).path.endswith('/stock/kline/get'):
                    secid = parse_qs(urlsplit(request.url).query).get('secid', [''])[0]
                    if '.' not in secid:
                        raise ValueError('缺少明确的东方财富行情ID')
                    market, code = secid.split('.', 1)
                    payload = response.json()
                    if not isinstance(payload, dict):
                        raise ValueError('东方财富行情响应不是JSON对象')
                    if payload.get('rc', 0) not in (0, None, '0') or payload.get('success') is False:
                        raise ValueError(f'东方财富返回错误：{payload.get("message") or payload.get("msg") or payload.get("rc")}')
                    data = payload.get('data')
                    if not isinstance(data, dict) or not isinstance(data.get('klines'), list):
                        raise ValueError('东方财富行情为空或响应结构异常；不判定为已确认限流')
                    if str(data.get('code')) != code or (data.get('market') is not None and str(data['market']) != market):
                        raise ValueError('东方财富返回证券或市场不一致')
                return response
            finally:
                self.defer(self.interval)
        requests.sessions.Session.send = send
        try:
            yield
        finally:
            requests.sessions.Session.send = original

    def call(self, fetch, normalize=clean):
        self.wait()
        before = self.sent
        try:
            with self.guard():
                return normalize(fetch())
        except Exception as exc:
            if isinstance(exc, EastmoneySkipped) or not self.is_limited(exc):
                raise
            response = getattr(exc, 'response', None)
            status = getattr(response, 'status_code', getattr(exc, 'status_code', None))
            previous = CACHE.meta('em_rate_events:' + self.group, {})
            now = time.time()
            self.rate_events = (int(previous.get('count', 0)) + 1
                                if now - float(previous.get('at', 0)) < 86400 else 1)
            CACHE.set_meta('em_rate_events:' + self.group, {'count':self.rate_events,'at':now})
            header = response.headers.get('Retry-After') if response is not None else None
            retry_after = 0
            if header:
                try:
                    retry_after = max(0, float(header))
                except ValueError:
                    try:
                        retry_after = max(0, parsedate_to_datetime(header).timestamp()-now)
                    except (ValueError, TypeError, OverflowError):
                        pass
            delay = max(self.cooldown, self.interval, retry_after)
            if self.rate_events >= 2 or status == 403:
                delay = max(delay, 2400)
            self.block(delay)
            raise RuntimeError(f'东方财富 {self.group} 限流/拒绝访问；冷却至少 {delay:.0f} 秒，其他来源继续；本轮不重试') from exc
        finally:
            if self.sent == before and not self.stopped:
                self.defer(self.interval)


def em_json(url, params):
    # Use one explicit HTTP request; do not silently retry or rotate IPs.
    # 每次显式请求一次；不隐式重试、不切换IP。
    r = get(url, params=params)
    payload = r.json()
    if not isinstance(payload, dict):
        raise ValueError('东方财富返回的JSON不是对象')
    if payload.get('success') is False or payload.get('rc', 0) not in (0, None, '0'):
        raise ValueError(f'东方财富返回错误：{payload.get("message") or payload.get("msg") or payload.get("rc")}')
    return payload


def eastmoney_window(code, rich=True):
    # Fetch all 11 documented domestic fields in one request per date window.
    # 国内指数单次请求获取全部11项字段，不重复请求简版和丰富版。
    market, bare = quote_parts(code)
    fields = ['日期','开盘','收盘','最高','最低','成交量','成交额','振幅','涨跌幅','涨跌额','换手率']
    params = {'secid': f'{market}.{bare}', 'fields1': 'f1,f2,f3,f4,f5,f6',
              'fields2': ','.join(f'f{i}' for i in range(51, 62)),
              'klt': '101', 'fqt': '0', 'lmt': '50000', 'rtntype': '6',
              'beg': FETCH_START.strftime('%Y%m%d') if FETCH_START is not None else '19900101',
              'end': FETCH_END or END}
    if market in ('100','124','125','305'):
        # HK index API may provide placeholder volume; retain only verified OHLC.
        # 港股指数接口的成交量等可能为占位，保守只保留开高低收。
        params.update({'fields1':'f1,f2,f3,f4,f5,f6,f7,f8',
                       'fields2':','.join(f'f{i}' for i in range(51,65)),
                       'beg':FETCH_START.strftime('%Y%m%d') if FETCH_START is not None else '19000101',
                       'iscca':'1','forcect':'1'})
        hk_fields = fields[:5] + [f'unused{i}' for i in range(56,65)]
        return parse_em_klines(em_json(EM_KLINE_URL, params).get('data'), bare, hk_fields, market)[fields[:5]]
    data = em_json(EM_KLINE_URL, params).get('data')
    return parse_em_klines(data, bare, fields, market)


def parse_em_klines(data, code, fields, market=None):
    # Reject wrong instrument identifiers or malformed payloads instead of saving them.
    # 拒绝错误证券代码或格式异常的响应，避免污染缓存。
    if not isinstance(data, dict) or not isinstance(data.get('klines'), list):
        raise ValueError('东方财富未返回有效历史行情结构（不等于已确认限流）')
    if str(data.get('code')) != code:
        raise ValueError(f'东方财富返回代码不一致：预期 {code}，实际 {data.get("code")}')
    if market is not None and data.get('market') is not None and str(data['market']) != str(market):
        raise ValueError('东方财富返回市场代码不一致')
    rows = [row.split(',') for row in data['klines']]
    if any(len(row) != len(fields) for row in rows):
        raise ValueError('东方财富返回字段数不一致')
    return pd.DataFrame(rows, columns=fields)


def efinance_window(code):
    # Use one explicit quote ID and the public single-symbol API, never a batch.
    # 单证券明确行情ID，不查询名称、不并发；由行情组守卫验证真实响应。
    import efinance as ef
    market, bare = quote_parts(code)
    quote_id = f'{market}.{bare}'
    result = ef.stock.get_quote_history(
        quote_id, beg=FETCH_START.strftime('%Y%m%d') if FETCH_START is not None else '19900101',
        end=FETCH_END or END, klt=101, fqt=0, quote_id_mode=True, suppress_error=False)
    if not isinstance(result, pd.DataFrame):
        raise ValueError('efinance 未返回单证券 DataFrame')
    if not result.empty:
        if '股票代码' not in result.columns or not result['股票代码'].astype(str).str.zfill(6).eq(bare).all():
            raise ValueError('efinance 证券代码不一致')
        if not {'日期', '开盘', '收盘', '最高', '最低'}.issubset(result.columns):
            raise ValueError('efinance 缺少必要行情字段')
    return result


def eastmoney_source(code: str, limiter: EastmoneyCooldown, rich: bool = True) -> Source:
    def fetch():
        engine = efinance_window if limiter.engine == 'efinance' and '.' not in code else eastmoney_window
        return limiter.call(lambda: engine(code), normalize=lambda x: x)
    # Keep the existing daily cache key to reuse V8.2 data and checkpoints.
    # 沿用V8.2的daily缓存键，继续使用原历史及断点。
    return Source(f'Eastmoney daily {code}', EM_KLINE_URL, fetch,
                  f'东方财富（本轮引擎：{limiter.engine if "." not in code else "direct"}）；同一供应商缓存可复用；成交量和成交额使用接口原始单位')


def jp_pending_keys(code):
    # Retain original TOPIX checkpoint names for cross-version compatibility.
    # 保留旧TOPIX断点键；扩展指数各自独立。
    if code == '998405.T': return 'topix_pending', '__topix_pending_pages__'
    return 'jp_index_pending:'+code, '__jp_index_pending_pages__:'+code


def topix_japan(max_pages, code='998405.T'):
    url = f'https://finance.yahoo.co.jp/quote/{code}/history' 
    # Fixed date window and per-page checkpoint; restart from last unfinished page.
    # 固定日期区间与逐页断点；中断后续传，不从第一页重抓。
    meta_key, page_key = jp_pending_keys(code)
    state = CACHE.meta(meta_key, None)
    if state is None:
        state = {'from': FETCH_START.strftime('%Y%m%d') if FETCH_START is not None else '19680104', 'to': END, 'page': 1}
        if code == '998405.T' and TOPIX_BACKFILL_END is not None:
            state.update({'from': '19680104', 'to': TOPIX_BACKFILL_END, 'backfill': True})
        elif FETCH_START is None:
            state['backfill'] = True
        CACHE.delete(page_key)
        CACHE.set_meta(meta_key, state)
    saved, _ = CACHE.load(page_key)
    if state.get('complete') and saved is not None:
        return saved
    for _ in range(max_pages):
        page = state['page']
        try:
            blocked=float(CACHE.meta('yahoo_japan_blocked_until',0))
            if blocked>time.time():
                raise RuntimeError(f'Yahoo Japan冷却中，剩余 {blocked-time.time():.0f} 秒；保留断点')
            r = get(url, params={'from': state['from'], 'to': state['to'], 'timeFrame': 'd', 'page': page})
            table = jp_table(r.text, code)
            df = clean(table)
            if saved is not None and set(df.Date).issubset(set(saved.Date)):
                raise ValueError(f'{code} 返回重复分页；保留进度，请核对接口')
            saved = merge_history(saved,df)
            total=table.attrs.get('total_rows')
            state['complete'] = len(table) < 20 or (total is not None and page*20 >= total)
            state['page'] += 1
            CACHE.save_checkpoint(page_key, saved, state, meta_key=meta_key)
            if state['complete']:
                return saved
            if page % 25 == 0:
                print(f'    {code}: 第 {page} 页，最早 {saved.Date.min():%Y-%m-%d}', flush=True)
            pause(2)
        except KeyboardInterrupt:
            print(f'    {code} 用户手动暂停；已提交的分页断点保留。', flush=True)
            raise
        except Exception as exc:
            response=getattr(exc,'response',None)
            if response is not None and response.status_code in (403,429):
                retry=response.headers.get('Retry-After','')
                delay=3600 if response.status_code==403 else 360
                try: delay=max(delay,float(retry))
                except ValueError:
                    try: delay=max(delay,parsedate_to_datetime(retry).timestamp()-time.time())
                    except (ValueError,TypeError,OverflowError): pass
                CACHE.set_meta('yahoo_japan_blocked_until',time.time()+delay)
            if saved is None:
                raise
            print(f'    {code} 暂停，断点已保留: {exc}', flush=True)
            return saved
    if saved is None:
        raise ValueError(f'没有 {code} 数据')
    return saved


def yf_source(ticker: str) -> Source:
    return Source(f'Yahoo {ticker}', f'https://finance.yahoo.com/quote/{ticker}/history/',
                  lambda: yahoo(ticker), '原始指数OHLC；成交量以供应商口径为准')


def verified_yahoo(ticker, market):
    import yfinance as yf
    obj = yf.Ticker(ticker)
    window = {'start': FETCH_START.strftime('%Y-%m-%d'), 'end': TODAY.strftime('%Y-%m-%d')} if FETCH_START is not None else {'period':'max'}
    df = obj.history(**window, interval='1d', auto_adjust=False, actions=False, timeout=30, raise_errors=True)
    meta = obj.history_metadata
    if str(meta.get('instrumentType','')).upper() != 'INDEX' or str(meta.get('symbol','')).upper() != ticker.upper():
        raise ValueError('Yahoo返回的代码或类型不是所选指数')
    zone = str(meta.get('exchangeTimezoneName',''))
    currency = meta.get('currency')
    if market == 'USA' and not (zone.startswith('America/') and currency=='USD'):
        raise ValueError('Yahoo返回指数的交易时区/币种不符合美国市场')
    if market == 'Japan' and not (zone=='Asia/Tokyo' and currency=='JPY'):
        raise ValueError('Yahoo返回指数的交易时区/币种不符合日本市场')
    return df


def overseas_source(provider, code, label, args):
    market = PROVIDERS[provider][0]
    if provider in ('YFUS','YFJP'):
        return Source(f'Yahoo {code}', f'https://finance.yahoo.com/quote/{code}/history/',
                      lambda: verified_yahoo(code,market), f'{label}（{code}）；验证INDEX类型及市场时区币种；历史跨度以实际返回为准')
    if provider=='YJP':
        return Source(f'Yahoo Japan {code}', f'https://finance.yahoo.co.jp/quote/{code}/history',
                      lambda: topix_japan(args.topix_pages, code), f'{label}（{code}）；逐页读取及独立断点；仅实际提供的字段')
    if provider=='NIKKEI':
        url=f'https://indexes.nikkei.co.jp/nkave/historical/{code}_daily_en.csv'
        return Source(f'Nikkei CSV {code}',url,lambda: parse_nikkei_csv(get(url).content.decode('utf-8-sig')), f'{label}；官方免费日度CSV通常仅近3年；不填充OHLC')
    if provider=='MATSUI':
        url=f'https://finance.matsui.co.jp/stock/{code}/daily-bar/index'
        return Source(f'Matsui {code}',url,lambda: matsui_table(get(url).text,code), f'{label}；公开历史页仅取可解析日线，可能只有近期；不保证完整历史')
    raise ValueError('未知扩展来源')


def fred_source(code: str) -> Source:
    return Source(f'FRED {code}', f'https://fred.stlouisfed.org/series/{code}',
                  lambda: fred(code), '仅每日观测值；若为汇率，报价为当地货币/美元，非OHLC')


def ak_source(code: str, method: str) -> Source:
    return Source(f'AKShare {method} {code}',
                  'https://akshare.akfamily.xyz/data/index/index.html',
                  lambda: ak_index(code, method), '成交量、成交额及换手率沿用源单位')


def global_source(name, code, limiter):
    # Legacy helper retained for reference; no market schedules it in V11.1.
    # 保留旧函数供参考；V11.1 不调度任何东方财富全球指数任务。
    # Global endpoint documents OHLC and amplitude, not reliable volume/amount.
    # 全球指数接口仅采用已明确含义的开高低收及振幅字段。
    def fetch():
        def request():
            params = {'secid': f'100.{code}', 'klt': '101', 'fqt': '1',
                      'lmt': '50000', 'end': END, 'iscca': '1', 'forcect': '1',
                      'fields1': 'f1,f2,f3,f4,f5,f6,f7,f8',
                      'fields2': ','.join(f'f{i}' for i in range(51,65)),
                      'ut': 'f057cbcbce2a86e2866ab8877db1d059'}
            fields = ['Date','Open','Close','High','Low','unused56','unused57','Amplitude'] + [f'unused{i}' for i in range(59,65)]
            raw = parse_em_klines(em_json(EM_KLINE_URL, params).get('data'), code, fields, '100')
            return raw[['Date','Open','Close','High','Low','Amplitude']]
        return limiter.call(request)
    return Source(f'Eastmoney global {code}', EM_KLINE_URL, fetch,
                  '东方财富全球指数直连；OHLC及振幅；不假定占位字段为成交量；全历史请求', True)


def markets(args):
    # Eastmoney is the exclusive source for all China stock indices.
    # 中国股票指数固定只使用东方财富。
    limiter = EastmoneyCooldown(args.em_interval, args.em_cooldown)
    args.limiter = limiter
    args.bond_limiter = EastmoneyCooldown(args.em_data_interval, args.em_cooldown, "datacenter")
    limiter.engine = getattr(args, "em_engine", "direct")
    def china(code, backups=None):
        return [eastmoney_source(code, limiter)]
    result = {
        'China': [
            ('上证指数', china('sh000001'), False),
            ('沪深300', china('sh000300'), False),
            ('中证1000', china('sh000852'), False),
            ('创业板指', china('sz399006'), False),
            ('科创50', china('sh000688'), False),
            ('人民币汇率', [fred_source('DEXCHUS')], True),
        ],
        # Overseas markets use their existing non-Eastmoney sources only.
        # 美股及日股仅使用原有非东方财富数据源。
        'USA': [
            ('标普500', [yf_source('^GSPC'), fred_source('SP500')], False),
            ('纳斯达克100', [yf_source('^NDX'), fred_source('NASDAQ100')], False),
            ('道琼斯工业', [yf_source('^DJI'), fred_source('DJIA')], False),
        ],
        'Japan': [
            ('日经225', [fred_source('NIKKEI225'), yf_source('^N225')], False),
            ('TOPIX', [Source('Yahoo Japan TOPIX',
                              'https://finance.yahoo.co.jp/quote/998405.T/history',
                              lambda: topix_japan(args.topix_pages),
                              '分页读取；实际起止日期以结果为准')], False),
            ('日元汇率', [fred_source('DEXJPUS')], True),
        ],
    }


    # All extra indices use the same Eastmoney guard as the five base indices.
    # 新增及自选指数全部共用东方财富限流守卫。
    existing = {name for name, _, _ in result['China']}
    extra = [] if args.em_backfill else [('EM', c, n) for c, n in (PRESETS if getattr(args, 'select', None) else ORIGINAL_PRESETS).items()] + getattr(args, 'custom_index', [])
    for provider, code, label in extra:
        if provider != 'EM': continue
        name = index_key(provider, code)
        if name in existing:
            continue
        existing.add(name)
        internal = internal_code(code)
        source = eastmoney_source(internal, limiter)
        source = Source(source.name, source.url, source.fetch, f'{label}（{code}）；'+source.note)
        result['China'].append((name, [source], False))
    # Extended US/Japan presets are opt-in, preserving legacy CLI defaults.
    # 美日扩展指数按需勾选；不改变旧版命令行默认采集范围。
    if not args.em_backfill:
        foreign = [(p,c,n) for (p,c),(n,_) in OVERSEAS_PRESETS.items()] if getattr(args,'select',None) else []
        foreign += [x for x in getattr(args,'custom_index',[]) if x[0]!='EM']
        known = {(m,n) for m,specs in result.items() for n,_,_ in specs}
        for provider,code,label in foreign:
            market=PROVIDERS[provider][0]
            name=index_key(provider,code)
            if (market,name) in known: continue
            known.add((market,name))
            sources=[overseas_source(provider,code,label,args)]
            if provider=='YFUS' and code in ('^IXIC','^VIX','^VXN'):
                sources.append(fred_source({'^IXIC':'NASDAQCOM','^VIX':'VIXCLS','^VXN':'VXNCLS'}[code]))
            result[market].append((name,sources,False))
    return result


def macro_names(market, args):
    names = ('10年国债收益率', 'CPI月度')
    return [n for n in names if not args.select or (market, n) in args.select]


def parse_selection(value):
    market, sep, name = value.partition('/')
    if not sep or market not in ('China','USA','Japan') or not name:
        raise argparse.ArgumentTypeError('使用 市场/名称，如 China/上证指数')
    return market, name


def parse_custom(value):
    try:
        provider, code, label = value.split(':', 2)
        code = valid_code(provider, code)
        if not label.strip():
            raise ValueError('名称不能为空')
        return provider, code, label.strip()[:120]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


# Baseline union of observed dates in the original successful workbooks.
# 原始文件中各序列的实际日期并集，用于发现数据源历史缩水。
BASELINE = {
    '上证指数': ('1990-12-19', 8785), '沪深300': ('2002-01-04', 6052),
    '中证1000': ('2005-01-04', 5331), '创业板指': ('2010-06-01', 4017),
    '科创50': ('2020-01-02', 1685), '人民币汇率': ('1981-01-02', 11468),
    '标普500': ('1928-01-10', 24851), '纳斯达克100': ('1985-10-01', 10385),
    '道琼斯工业': ('1992-01-02', 8801), '日经225': ('1949-05-16', 19298),
    'TOPIX': ('1991-01-04', 8822), '日元汇率': ('1971-01-04', 14022),
}
BASELINE_END = pd.Timestamp('2026-12-15')


def format_sheet(writer, sheet, df):
    ws = writer.sheets[sheet]
    ws.freeze_panes(1, 0)
    ws.autofilter(0, 0, len(df), len(df.columns)-1)
    header = writer.book.add_format({'bold': True, 'font_color': '#FFFFFF', 'bg_color': '#24476B', 'text_wrap': True})
    for i, col in enumerate(df.columns):
        ws.write(0, i, col, header)
        width = 17 if col in FIELDS or col in ('Value','MoM_pct','YoY_pct') else 24
        if col in ('URL', '说明', '错误'): width = 70
        ws.set_column(i, i, width)
    ws.set_row(0, 27)


BIS_URL = 'https://stats.bis.org/api/v1/data/WS_LONG_CPI/'
MOF_URL = 'https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/'


def bis_cpi(country):
    # BIS national all-items CPI long series, monthly, 2010=100.
    # BIS各国总CPI长序列，月度，2010年=100。
    r = get(BIS_URL + f'M.{country}.628', params={'format': 'csv', **({'startPeriod': FETCH_START.strftime('%Y-%m')} if FETCH_START is not None else {})})
    raw = pd.read_csv(StringIO(r.text))
    if not {'TIME_PERIOD', 'OBS_VALUE'}.issubset(raw.columns):
        raise ValueError(f'BIS CSV unexpected columns: {list(raw.columns)}')
    return raw[['TIME_PERIOD', 'OBS_VALUE']].rename(columns={'TIME_PERIOD':'Date', 'OBS_VALUE':'Value'})


def china_yield(limiter):
    # Direct pagination with committed pages; use the documented yield field only.
    # 直接分页并逐页提交；只采用已确认的中国10年期收益率字段。
    key = cache_key('China', '10年国债收益率', 'Eastmoney China 10Y')
    saved, _ = CACHE.load(key)
    state = CACHE.meta(EM_BOND_PENDING, None)
    if state is None or 'size' not in state:
        prior_start = state.get('start') if state else None
        state = {'day': str(TODAY.date()), 'page': 1, 'size': EM_BOND_PAGE_SIZE,
                 'start': prior_start or (FETCH_START if FETCH_START is not None else pd.Timestamp('1990-12-19')).strftime('%Y-%m-%d'), 'rows': 0}
    elif state['day'] != str(TODAY.date()):
        # Descending page numbers may shift across days. Restart page numbering,
        # but keep all committed observations; never silently skip shifted rows.
        # 跨日后页码可能漂移，从第一页重新定位，已保存观测仍保留。
        state.update({'day': str(TODAY.date()), 'page': 1, 'rows': 0})
        state.pop('last', None)
        state.pop('pages', None)
    CACHE.set_meta(EM_BOND_PENDING, state)
    start = pd.Timestamp(state['start'])
    while True:
        page = state['page']
        print(f'    东方财富国债第 {page} 页（申请 {state["size"]} 行；实际由服务器决定）', flush=True)
        params = {'type':'RPTA_WEB_TREASURYYIELD', 'sty':'ALL', 'st':'SOLAR_DATE', 'sr':'-1',
                  'p':page, 'ps':state['size'], 'pageNo':page, 'pageNum':page,
                  'token':'894050c76af8597a853f5b408b759f5d'}
        try:
            payload = limiter.call(lambda: em_json(EM_BOND_URL, params), normalize=lambda x:x)
        except Exception as exc:
            # Fall back only if the server explicitly rejects the page-size parameter.
            # 仅在明确拒绝页大小时改用公开实现的标准分页；不把限流当作参数错误。
            response = getattr(exc, 'response', None)
            msg = (str(exc) + (' '+response.text[:1000] if response is not None else '')).lower()
            if page == 1 and state['size'] != 500 and not limiter.stopped and not isinstance(exc, EastmoneySkipped) and any(t in msg for t in ('pagesize', 'page size', '页大小', '每页', '分页大小')):
                state['size'] = 500
                CACHE.set_meta(EM_BOND_PENDING, state)
                print('    服务器拒绝大页：使用其标准分页继续。', flush=True)
                continue
            raise
        result = payload.get('result')
        if not isinstance(result, dict) or not isinstance(result.get('data'), list):
            raise ValueError('东方财富国债返回结构异常')
        rows = result['data']
        pages = int(result.get('pages', 0))
        total = result.get('count')
        if total is not None:
            total = int(total)
            if page == 1 and rows and total > len(rows):
                pages = max(pages, math.ceil(total/len(rows)))
            if pages == 1 and total > len(rows):
                raise ValueError('国债响应总数与实际行数不一致')
        if page == 1 and pages > 1:
            if 0 < len(rows) < state['size']:
                # Respect the server's actual page size for subsequent offsets.
                # 服务端缩小页大小时，后续使用实际页大小，避免偏移错误。
                state['size'] = len(rows)
            print(f'    服务器实际返回 {len(rows)} 行，至少 {pages} 页；仅按服务器要求续页。', flush=True)
        pages = max(pages, int(state.get('pages', 0)))
        state['pages'] = pages
        if pages < 1 or page > pages or not rows:
            raise ValueError('东方财富国债分页为空或页码异常；断点保留')
        raw = pd.DataFrame(rows)
        if not {'SOLAR_DATE','EMM00166466'}.issubset(raw.columns):
            raise ValueError('东方财富国债日期或10年收益率字段缺失')
        dates = pd.to_datetime(raw['SOLAR_DATE'], errors='coerce').dt.normalize()
        if dates.isna().any() or dates.duplicated().any() or not dates.is_monotonic_decreasing:
            raise ValueError('国债分页日期无效或排序异常')
        last = dates.min()
        previous = state.get('last')
        if page > 1 and previous and dates.max() >= pd.Timestamp(previous):
            raise ValueError('东方财富国债重复分页；停止并保留已获取数据')
        valid = pd.DataFrame({'Date':dates, 'Value':pd.to_numeric(raw['EMM00166466'],errors='coerce')})
        valid = valid.loc[(valid.Date >= start) & (valid.Date < TODAY)].dropna(subset=['Value'])
        if not valid.empty:
            saved = macro_clean(merge_history(saved, macro_clean(valid)))
            state['rows'] = state.get('rows', 0) + len(valid)
        state['physical_rows'] = (0 if page == 1 else state.get('physical_rows', 0)) + len(rows)
        if page == pages and total is not None and state['physical_rows'] < total and last > start:
            raise ValueError('国债服务器返回总数尚未覆盖；保留已提交断点')
        finished = last <= start or page == pages
        state.update({'page':page+1, 'last':str(last.date())})
        # Commit cursor and data atomically, before fetching the next page.
        # 下一页之前原子提交数据与断点。
        with CACHE.db:
            if saved is not None:
                CACHE.db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',
                    (key, saved.to_csv(index=False,date_format='%Y-%m-%d'), ''))
            if finished:
                CACHE.db.execute('DELETE FROM meta WHERE key=?', (EM_BOND_PENDING,))
            else:
                CACHE.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', (EM_BOND_PENDING,json.dumps(state)))
        if finished:
            if saved is None or not state.get('rows'):
                raise ValueError('国债没有有效新观测；保留原缓存')
            return saved


def mof_yield(relative_path):
    # The English MOF CSV has an introductory title row; locate actual header.
    # 日本财务省英文CSV首行可能是标题，动态定位表头。
    response = get(MOF_URL + relative_path)
    text = response.content.decode('utf-8-sig', errors='replace')
    lines = text.splitlines()
    header = next((i for i,line in enumerate(lines)
                   if {'Date', '10Y'}.issubset({v.strip() for v in next(csv.reader([line]), [])})), None)
    if header is None:
        raise ValueError('MOF CSV header Date, ... 10Y not found')
    raw = pd.read_csv(StringIO('\n'.join(lines[header:])), on_bad_lines='error')
    raw.columns = raw.columns.str.strip()
    return raw[['Date','10Y']].rename(columns={'10Y':'Value'})


def macro_fred(code):
    return fred(code).rename(columns={'Close':'Value','observation_date':'Date','DATE':'Date'})


def macro_clean(raw, monthly=False, cpi=False):
    # Yields can be negative, zero, or positive; CPI index must be positive.
    # 收益率允许负数及零；CPI指数必须为正数。
    if raw is None or raw.empty:
        raise ValueError('宏观数据为空')
    df = raw[['Date','Value']].copy()
    df['Date'] = pd.to_datetime(df['Date'], errors='coerce').dt.normalize()
    df['Value'] = pd.to_numeric(df['Value'], errors='coerce').replace([float('inf'), -float('inf')], float('nan'))
    df = df.dropna(subset=['Date','Value'])
    if monthly:
        df['Date'] = df.Date.dt.to_period('M').dt.to_timestamp()
        cutoff = TODAY.to_period('M').start_time
    else:
        cutoff = TODAY
    df = df[df.Date < cutoff]
    if cpi:
        df = df[df.Value > 0]
    df = df.sort_values('Date', kind='stable').drop_duplicates('Date', keep='last').reset_index(drop=True)
    if df.empty:
        raise ValueError('没有有效宏观观测值')
    if cpi:
        # Join exact calendar months, so missing months never produce a false change.
        # 按日历月对齐，不将跨缺失月份变化误算成月度环比。
        lookup = df.set_index('Date').Value
        for months, col in [(1,'MoM_pct'),(12,'YoY_pct')]:
            prior = (df.Date - pd.DateOffset(months=months)).map(lookup)
            df[col] = (df.Value / prior - 1) * 100
    return df


class HistoryCache:
    # SQLite transactions preserve each source independently, even on interruption.
    # SQLite 事务独立保存每个来源，程序中断也不会丢失已完成的数据。
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=1)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, payload TEXT NOT NULL, updated TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        self.db.execute("""CREATE TABLE IF NOT EXISTS source_health (
            key TEXT PRIMARY KEY, status TEXT NOT NULL, detail TEXT NOT NULL,
            checked TEXT NOT NULL, rows INTEGER NOT NULL, seconds REAL NOT NULL,
            em_requests INTEGER NOT NULL, successes INTEGER NOT NULL, failures INTEGER NOT NULL)""")
        self.db.commit()
    def meta(self, key, default=None):
        row = self.db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default
    def set_meta(self, key, value):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', (key, json.dumps(value)))
    def load(self, key):
        row = self.db.execute('SELECT payload,updated FROM cache WHERE key=?', (key,)).fetchone()
        if row is None:
            return None, ''
        return pd.read_csv(StringIO(row[0]), parse_dates=['Date'], float_precision='round_trip'), row[1]
    def save(self, key, df, updated=''):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)', (key, df.to_csv(index=False, date_format='%Y-%m-%d'), updated))
    def save_checkpoint(self, key, df, state, meta_key='topix_pending'):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)', (key, df.to_csv(index=False, date_format='%Y-%m-%d'), ''))
            self.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', (meta_key, json.dumps(state)))
    def finish_topix(self, key, df, updated, meta_key='topix_pending', page_key='__topix_pending_pages__'):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)', (key, df.to_csv(index=False, date_format='%Y-%m-%d'), updated))
            self.db.execute('DELETE FROM meta WHERE key=?', (meta_key,))
            self.db.execute('DELETE FROM cache WHERE key=?', (page_key,))
    def delete(self, key):
        with self.db:
            self.db.execute('DELETE FROM cache WHERE key=?', (key,))
    def record_health(self, key, status, detail, rows, seconds, em_requests):
        # Record actual attempts, not cache hits or skipped requests, as failures/successes.
        # 缓存命中和限流跳过不计入真实失败次数。
        success = int(status == '成功')
        failure = int(status in ('失败', '缓存（更新失败）'))
        with self.db:
            self.db.execute("""INSERT INTO source_health VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(key) DO UPDATE SET status=excluded.status, detail=excluded.detail,
                checked=excluded.checked, rows=excluded.rows, seconds=excluded.seconds,
                em_requests=excluded.em_requests, successes=source_health.successes+excluded.successes,
                failures=source_health.failures+excluded.failures""",
                (key, status, detail[:600], datetime.now().isoformat(timespec='seconds'),
                 rows, round(seconds, 2), em_requests, success, failure))
    def health(self):
        return self.db.execute('SELECT key,status,rows,seconds,em_requests,successes,failures,checked,detail FROM source_health ORDER BY key').fetchall()
    def close(self):
        self.db.close()


def merge_history(old, new):
    # Only merge observations from the SAME source. Never erase old fields with NaN.
    # 仅合并同一来源的新旧数据；新数据缺失字段不覆盖旧值。
    if old is None or old.empty:
        return new.sort_values('Date').reset_index(drop=True)
    a, b = old.set_index('Date'), new.set_index('Date')
    return b.combine_first(a).sort_index().reset_index()


def cache_key(market, name, source_name):
    return json.dumps([market,name,source_name], ensure_ascii=False)


def em_full_fetch(key, name, source, old):
    # One request for the entire required date interval; no voluntary splitting.
    # 一次请求完整所需日期区间，不主动分段。旧版分段断点按全历史补齐。
    global FETCH_START, FETCH_END
    meta_key = 'em_pending:' + key
    if CACHE.meta(meta_key, None) is not None:
        FETCH_START = None
    # HK series may begin before 1990; match the actual API request window.
    # 港股可能早于1990年，校验范围与实际请求保持一致。
    source_code = source.name.removeprefix('Eastmoney daily ')
    start_default = '1900-01-01' if source_code.startswith(('100.','124.','125.','305.')) else '1990-01-01'
    begin = FETCH_START if FETCH_START is not None else pd.Timestamp(start_default)
    FETCH_END = END
    if FETCH_START is None:
        CACHE.set_meta(meta_key, {'full_request_pending': True})
    print(f'    东方财富单次请求：{begin:%Y%m%d} ~ {END}', flush=True)
    part = clean(source.fetch())
    if not part.Date.between(begin, pd.Timestamp(END)).all():
        raise ValueError('东方财富返回日期超出请求范围；旧缓存保留')
    combined = clean(merge_history(old, part))
    with CACHE.db:
        CACHE.db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)',
            (key, combined.to_csv(index=False, date_format='%Y-%m-%d'), str(TODAY.date())))
        CACHE.db.execute('DELETE FROM meta WHERE key=?', (meta_key,))
        if FETCH_START is None:
            CACHE.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', ('em_v9_fields:' + key, json.dumps(True)))
    return combined, '成功', ''


def cached_fetch(market, name, source, args, is_macro=False, is_cpi=False):
    # Expose the actual result even when usable historical cache exists.
    # 即使已有可用缓存，也明确显示联网、失败回退或跳过的结果。
    if not args.offline:
        check_stop()
    try:
        frame, status, error = _tracked_fetch(market, name, source, args, is_macro, is_cpi)
    except (Exception, KeyboardInterrupt) as exc:
        status = '用户中断' if isinstance(exc, KeyboardInterrupt) else '限流跳过' if isinstance(exc, EastmoneySkipped) else '失败'
        RUN_STATS[status] += 1
        print(f'    状态: {status}', flush=True)
        raise
    RUN_STATS[status] += 1
    print(f'    状态: {status}' + (f' | {error}' if error else ''), flush=True)
    return frame, status, error


def _tracked_fetch(market, name, source, args, is_macro=False, is_cpi=False):
    # Measure each source operation; persist status before starting the next source.
    # 每个来源独立统计并持久化状态，不额外发出网络请求。
    # Targeted backfill never contacts unrelated suppliers or the bond server.
    # 专项补采不联网请求其他供应商，也不重新获取国债。
    if not args.offline and getattr(args, 'em_backfill', False) and not (
        market == 'China' and not is_macro and source.name.startswith('Eastmoney daily ')
    ):
        local_args = argparse.Namespace(**vars(args))
        local_args.offline = True
        frame, status, error = _cached_fetch(market, name, source, local_args, is_macro, is_cpi)
        return frame, ('缓存（专项模式）' if status == '缓存（离线）' else status), error
    if args.offline:
        return _cached_fetch(market, name, source, args, is_macro, is_cpi)
    start = time.monotonic()
    sent = args.limiter.sent+args.bond_limiter.sent
    key = cache_key(market, name, source.name)
    try:
        df, status, error = _cached_fetch(market, name, source, args, is_macro, is_cpi)
    except (Exception, KeyboardInterrupt) as exc:
        status = '用户中断' if isinstance(exc, KeyboardInterrupt) else '限流跳过' if isinstance(exc, EastmoneySkipped) else '失败'
        CACHE.record_health(key, status, str(exc), 0, time.monotonic()-start, args.limiter.sent+args.bond_limiter.sent-sent)
        raise
    CACHE.record_health(key, status, error, len(df), time.monotonic()-start, args.limiter.sent+args.bond_limiter.sent-sent)
    return df, status, error


def _cached_fetch(market, name, source, args, is_macro=False, is_cpi=False):
    global FETCH_START, FETCH_END, TOPIX_BACKFILL_END
    key = cache_key(market,name,source.name)
    old, updated = CACHE.load(key)
    normalize = (lambda df: macro_clean(df, monthly=is_cpi, cpi=is_cpi)) if is_macro else clean
    if old is not None:
        old = normalize(old)
    is_em_domestic = source.name.startswith(('Eastmoney daily ', 'Eastmoney hist '))
    em_pending = CACHE.meta('em_pending:' + key, None) if is_em_domestic else None
    is_bond = source.name == 'Eastmoney China 10Y'
    bond_pending = CACHE.meta(EM_BOND_PENDING, None) if is_bond else None
    is_topix = source.name == 'Yahoo Japan TOPIX'
    is_jp_page = source.name.startswith('Yahoo Japan ')
    jp_code = '998405.T' if is_topix else source.name.removeprefix('Yahoo Japan ')
    jp_meta, jp_pages = jp_pending_keys(jp_code)
    pending = CACHE.meta(jp_meta, None) if is_jp_page else None
    pages = CACHE.load(jp_pages)[0] if pending is not None else None
    # Offline export must include committed pages even after Ctrl+C.
    # 离线导出也合并已经提交的分页断点，避免手动停止后漏掉已下载数据。
    if args.offline:
        available = old if pages is None else normalize(merge_history(old,pages))
        if available is None:
            raise RuntimeError('离线模式：没有本地缓存')
        if bond_pending is not None:
            return available, '未完成（断点已保存）', '东方财富国债分页待续传'
        if em_pending is not None:
            return available, '未完成（断点已保存）', '东方财富全历史请求待完成'
        if pending is not None:
            return available, '未完成（断点已保存）', '日本指数分页断点待续传；不是无数据'
        return available, '缓存（离线）', ''
    # An imported full-length history can be reused even without a V9 marker.
    # 导入的完整历史也可复用；没有完成标记且覆盖不足时才补全。
    targeted = getattr(args, 'em_backfill', False) and is_em_domestic
    if targeted and old is not None and not old.empty and em_pending is None:
        start, count = BASELINE.get(name, (None, 0))
        covers_baseline = (start is not None and old.Date.min() <= pd.Timestamp(start) and
                           int((old.Date <= BASELINE_END).sum()) >= count)
        if CACHE.meta('em_v9_fields:' + key, False) or covers_baseline:
            print('    CACHE: 东方财富历史已获取；专项补采跳过', flush=True)
            return old, '缓存（历史已获取）', ''
    topix_short = is_topix and old is not None and (
        old.Date.min() > pd.Timestamp(BASELINE[name][0]) or
        int((old.Date <= BASELINE_END).sum()) < BASELINE[name][1])
    needs_em_enrich = is_em_domestic and not CACHE.meta('em_v9_fields:' + key, False)
    if old is not None and not needs_em_enrich and bond_pending is None and updated == str(TODAY.date()) and not args.refresh and not args.full_refresh and pending is None and em_pending is None and not topix_short:
        print('    CACHE: 使用本地已保存数据', flush=True)
        return old, '缓存（当天已成功）', ''
    print('    NET: 准备请求数据源（仍须遵守服务端冷却）', flush=True)
    FETCH_START = None if old is None or args.full_refresh else max(old.Date.min(), old.Date.max() - (pd.DateOffset(months=24) if is_cpi else pd.Timedelta(days=30)))
    if targeted or (needs_em_enrich and em_pending is None):
        FETCH_START = None  # one-time historical enrichment / 一次性全历史字段补采
    TOPIX_BACKFILL_END = None
    if topix_short and pending is None and not args.full_refresh:
        # A V7 partial workbook has no page checkpoint; backfill missing earlier dates.
        # V7 部分文件没有分页号；按已知最早日期向前补齐，而不是只更新最近30天。
        FETCH_START = None
        if old.Date.min() > pd.Timestamp(BASELINE[name][0]):
            TOPIX_BACKFILL_END = (old.Date.min()-pd.Timedelta(days=1)).strftime('%Y%m%d')
        print('    TOPIX 历史覆盖不足，优先补采旧日期。', flush=True)
    try:
        if is_em_domestic:
            return em_full_fetch(key, name, source, old)
        new = normalize(source.fetch())
        combined = normalize(merge_history(old,new))
        pending = CACHE.meta(jp_meta, None) if is_jp_page else None
        partial = pending is not None and not pending.get('complete', False)
        if pending and pending.get('complete'):
            # Older backfill windows need a later recent-date update.
            # 历史补采完成后，下次运行仍可更新最近行情。
            CACHE.finish_topix(key, combined, str(TODAY.date()) if pending['to'] == END else '', meta_key=jp_meta, page_key=jp_pages)
        else:
            CACHE.save(key, combined, '' if partial else str(TODAY.date()))
        if partial:
            return combined, '未完成（断点已保存）', '日本指数分页未完成，下次继续'
        return combined, '成功', ''
    except Exception as exc:
        if is_em_domestic or is_bond:
            latest, _ = CACHE.load(key)
            if latest is not None:
                old = normalize(latest)
        if old is None:
            raise
        print(f'    CACHE fallback: {exc}', flush=True)
        return old, '缓存（限流跳过）' if isinstance(exc,EastmoneySkipped) else '缓存（更新失败）', str(exc)[:600]
    finally:
        FETCH_START = None
        FETCH_END = None
        TOPIX_BACKFILL_END = None


def seed_workbooks(directory, selected):
    # Merge both full and partial old exports, then preserve existing SQLite values.
    # 同时导入正式与部分文件，同源按日期合并；已有 SQLite 数据优先。
    for market in selected:
        imports = {}
        paths = [directory / f'{market}_Daily_History{suffix}.xlsx' for suffix in ('','.partial')]
        for path in paths:
            if not path.exists():
                continue
            with pd.ExcelFile(path, engine='openpyxl') as book:
                for sheet in book.sheet_names:
                    if sheet in ('Readme','Sources','Coverage'):
                        continue
                    df = pd.read_excel(book, sheet_name=sheet)
                    if 'Source' not in df or 'Date' not in df:
                        continue
                    name = sheet.split('_alt')[0]
                    for src, frame in df.dropna(subset=['Source']).groupby('Source'):
                        src = str(src).replace('AKShare em ', 'Eastmoney daily ').replace('AKShare hist ', 'Eastmoney hist ')
                        key = cache_key(market,name,src)
                        try:
                            macro = name in ('CPI月度','10年国债收益率')
                            normalize = (lambda x: macro_clean(x,monthly=name=='CPI月度',cpi=name=='CPI月度')) if macro else clean
                            frame = normalize(frame)
                            imports[key] = normalize(merge_history(imports.get(key),frame))
                        except (ValueError, KeyError) as exc:
                            print(f'    跳过旧表 {sheet}/{src}: {exc}', flush=True)
            print(f'已读取历史文件：{path}', flush=True)
        for key, frame in imports.items():
            old, updated = CACHE.load(key)
            merged = frame if old is None else merge_history(frame,old)
            # A larger imported history must not be discarded by same-day skipping.
            CACHE.save(key,merged, updated if old is not None and len(merged)==len(old) else '')
        if not imports:
            print(f'未找到 {market} 可导入数据：{directory}', flush=True)


def migrate_em_cache(selected):
    # Preserve old rich cache and fill missing fields in the canonical daily key.
    # 旧rich缓存原样保留，仅补充daily缓存缺失字段，不覆盖已有有效值。
    if 'China' not in selected:
        return
    # Seed imports may add older rich records after the initial migration.
    # 再次导入旧Excel时仍可补充缺失历史。
    for name, sources, _ in selected['China']:
        for source in sources:
            if not source.name.startswith('Eastmoney daily '):
                continue
            key = cache_key('China', name, source.name)
            rich_key = cache_key('China', name, source.name.replace('Eastmoney daily ', 'Eastmoney hist '))
            old, updated = CACHE.load(key)
            rich, _ = CACHE.load(rich_key)
            if rich is not None:
                merged = clean(rich) if old is None else clean(merge_history(clean(rich), clean(old)))
                if old is None or not merged.equals(clean(old)):
                    CACHE.save(key, merged, '')


@contextmanager
def exclusive_run(out):
    # OS file lock is released automatically if Python exits or crashes.
    # 操作系统文件锁在退出或崩溃后自动释放，防止同目录并行采集。
    with open(out / '.collector.lock', 'a+b') as handle:
        handle.seek(0,2)
        if handle.tell() == 0:
            handle.write(b'0'); handle.flush()
        handle.seek(0)
        try:
            if __import__('os').name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('同一输出目录已有采集程序运行，请勿并行启动') from exc
        yield


def eastmoney_catalog(out, stop_file=None, notify=lambda rows: None, scope='全部目录'):
    """Fetch explicit index/board catalogs; checkpoint every page per group."""
    global CACHE, STOP_FILE
    previous_cache, previous_stop = CACHE, STOP_FILE
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    groups = list(CATALOG_GROUPS) if scope == '全部目录' else [scope]
    if any(group not in CATALOG_GROUPS for group in groups):
        raise ValueError('未知目录类型')
    with exclusive_run(out):
        CACHE = HistoryCache(out / 'history_cache.sqlite3')
        STOP_FILE = stop_file
        try:
            inherited = read_saved_cooldown(BASE / 'MarketHistory_v8' / 'history_cache.sqlite3')
            for k, v in inherited.items():
                CACHE.set_meta(k, max(float(CACHE.meta(k, 0)), v))
            legacy = float(CACHE.meta('em_next_request', 0))
            for k in ('em_next_request:quote', 'em_blocked_until:quote'):
                CACHE.set_meta(k, max(legacy, float(CACHE.meta(k, 0))))
            limiter = EastmoneyCooldown(300, 360)
            url = 'https://push2.eastmoney.com/api/qt/clist/get'
            combined = {}; total_reported = 0
            # Reuse completed same-day directory groups in an all-directory resume.
            # 全目录续传时重用当天完成的目录，避免重新请求已结束的分组。
            today = str(TODAY.date())
            for group in groups:
                check_stop()
                key = 'em_catalog_v14:' + group
                state = CACHE.meta(key, None) or {'page':1,'size':10000,'seen':[],'raw':0}
                if state.get('complete') and state.get('day') == today and scope == '全部目录':
                    rows = state['seen']; notify(rows)
                    combined.update({tuple(row[:2]):tuple(row) for row in rows})
                    total_reported += state['total']; continue
                if state.get('complete'):
                    state = {'page':1,'size':10000,'seen':[],'raw':0}
                seen = {tuple(row[:2]):tuple(row) for row in state['seen']}
                if seen: notify(list(seen.values()))
                for _ in range(1000):
                    check_stop()
                    page, size = state['page'], state['size']
                    params = {'pn':str(page),'pz':str(size),'po':'1','np':'1','fltt':'2','invt':'2',
                              'fid':'f12','fs':CATALOG_GROUPS[group],'fields':'f12,f13,f14'}
                    data = limiter.call(lambda: em_json(url, params).get('data'), normalize=lambda x:x)
                    rows,total,raw_count = parse_catalog(data, group)
                    if raw_count == 0 or not rows:
                        raise ValueError(f'{group} 未返回有效记录，保留已有目录及断点')
                    old_count = len(seen)
                    seen.update({tuple(row[:2]):tuple(row) for row in rows})
                    if page > 1 and len(seen) == old_count:
                        raise ValueError(f'{group} 目录分页重复，停止以免误判完整')
                    state['raw'] += raw_count
                    state['seen'] = list(seen.values())
                    if state['raw'] >= total:
                        state.update(complete=True,day=today,total=total)
                        CACHE.set_meta(key,state)
                        notify(rows)
                        combined.update(seen); total_reported += total
                        break
                    if page == 1: state['size'] = raw_count
                    state['page'] += 1
                    CACHE.set_meta(key,state)
                    notify(rows)
                else:
                    raise ValueError(f'{group} 目录达到分页上限；已保存断点')
            return list(combined.values()), total_reported
        finally:
            CACHE.close()
            CACHE, STOP_FILE = previous_cache, previous_stop


def export_macro(writer, market, args, status, report, warnings):
    # Separate economic sheets inside each existing country workbook.
    # 宏观数据按国家写入同一Excel，日度与月度不混合。
    cc = {'China':'CN','USA':'US','Japan':'JP'}[market]
    yield_name = '10年国债收益率'
    cpi_name = 'CPI月度'
    if market == 'China':
        yield_sources = [Source('Eastmoney China 10Y', EM_BOND_URL,
                                lambda: china_yield(args.bond_limiter), '百分数；有效中国观测起点以下载为准')]
    elif market == 'USA':
        yield_sources = [Source('FRED DGS10', 'https://fred.stlouisfed.org/series/DGS10',
                                lambda: macro_fred('DGS10'), '美国10年期恒定期限国债收益率，百分数')]
    else:
        yield_sources = [Source('Japan MOF historical', MOF_URL+'historical/jgbcme_all.csv',
                                lambda: mof_yield('historical/jgbcme_all.csv'), '10年期恒定期限收益率，百分数'),
                         Source('Japan MOF current', MOF_URL+'jgbcme.csv',
                                lambda: mof_yield('jgbcme.csv'), '当月文件，百分数')]
    cpi_sources = [Source('BIS CPI '+cc, 'https://data.bis.org/topics/CPI', lambda: bis_cpi(cc),
                          '总CPI；2010=100，月度，未季调；BIS长序列')]
    if market == 'USA':
        cpi_sources.append(Source('FRED CPIAUCNS', 'https://fred.stlouisfed.org/series/CPIAUCNS',
                                  lambda: macro_fred('CPIAUCNS'), '总CPI-U；1982-1984=100，未季调', True))
    # Historical OECD series is valuable for comparison, but stale by design.
    # 历史OECD序列可能已停止更新，仅用作独立历史补充。
    if market in ('China','Japan'):
        code = {'China':'CHNCPIALLMINMEI','Japan':'JPNCPIALLMINMEI'}[market]
        cpi_sources.append(Source('FRED '+code, 'https://fred.stlouisfed.org/series/'+code,
                                  lambda code=code: macro_fred(code), 'OECD旧历史序列，2015=100，未季调；可能停止更新', True))
    count = 0
    for name, sources, is_cpi in [(yield_name,yield_sources,False),(cpi_name,cpi_sources,True)]:
        if name not in macro_names(market, args):
            continue
        results = []
        for source in sources:
            print(f'[{market}] {name} | {source.name}', flush=True)
            try:
                df, fetch_status, fetch_error = cached_fetch(market,name,source,args,True,is_cpi)
                if fetch_error and not source.optional: warnings.append(f'{name}: {source.name}: {fetch_error}')
                results.append((source, df))
                report.append([name,source.name,source.url,fetch_status,len(df),str(df.Date.min().date()),str(df.Date.max().date()),fetch_error,source.note,0,0,0,0,0])
                print(f'    OK: {len(df):,} 行 {df.Date.min():%Y-%m-%d} ~ {df.Date.max():%Y-%m-%d}', flush=True)
            except Exception as exc:
                report.append([name,source.name,source.url,'限流跳过' if isinstance(exc,EastmoneySkipped) else '失败',0,'','',str(exc)[:600],source.note,0,0,0,0,0])
                if not source.optional:
                    warnings.append(f'{name}: {source.name} 失败')
                print(f'    FAILED: {exc}', flush=True)
        if not results:
            warnings.append(name+'：没有可用观测')
            empty = pd.DataFrame(columns=['Date','Value']+(['MoM_pct','YoY_pct'] if is_cpi else [])+['Source','Unit'])
            empty.to_excel(writer,sheet_name=name,index=False)
            format_sheet(writer,name,empty)
            status.append([name,'失败','',0,'','','见Sources'])
            continue
        count += 1
        if market == 'Japan' and not is_cpi:
            # Two official files represent a single continuous source; latest file wins on overlap.
            # 两份财务省官方CSV同口径，合并时当月文件覆盖重叠日期。
            frames = [df.assign(Source=src.name) for src,df in results]
            df = pd.concat(frames,ignore_index=True).drop_duplicates('Date',keep='last').sort_values('Date')
            df['Unit'] = 'percent'
            df.to_excel(writer,sheet_name=name,index=False)
            format_sheet(writer,name,df)
            results_summary = ('Japan MOF',df)
        else:
            # Prefer current, long series for CPI; do not splice differently rebased indices.
            # CPI优先仍更新的主来源，不直接拼接不同基期指数。
            results.sort(key=lambda x: (x[1].Date.max() >= TODAY-pd.Timedelta(days=100),len(x[1]),x[1].Date.max()),reverse=True)
            for i,(src,df) in enumerate(results):
                sheet = name if i==0 else f'{name}_alt{i}'
                df = df.assign(Source=src.name,Unit=('2010=100' if src.name.startswith('BIS') else '1982-1984=100' if 'CPIAUCNS' in src.name else '2015=100') if is_cpi else 'percent')
                df.to_excel(writer,sheet_name=sheet,index=False)
                format_sheet(writer,sheet,df)
            results_summary = (results[0][0].name,results[0][1])
        source_name,df = results_summary
        age = (TODAY-df.Date.max()).days
        issue = f'最新观测距今天{age}天' if age > ({'China':100,'USA':90,'Japan':120}[market] if is_cpi else 14) else ''
        if issue:
            warnings.append(name+'：'+issue)
        status.append([name,'需核对' if issue else '已获取',source_name,len(df),str(df.Date.min().date()),str(df.Date.max().date()),issue or ('月度；非发布日期' if is_cpi else '日度；单位百分数')])
    return count


def export_market(market, specs, out: Path, args) -> tuple[int, bool]:
    path = out / f'{market}_Daily_History.xlsx'
    temp = out / f'{market}_Daily_History.tmp.xlsx'
    report, status = [], []
    count = 0
    warnings = []
    # Write atomically so a crash does not destroy an older workbook.
    # 先写临时文件，避免中途出错破坏已有Excel。
    with pd.ExcelWriter(temp, engine='xlsxwriter', date_format='yyyy-mm-dd', datetime_format='yyyy-mm-dd',
                        engine_kwargs={'options': {'strings_to_formulas': False, 'strings_to_urls': False}}) as writer:
        readme = pd.DataFrame({'说明': [
            '现货股票指数、东方财富行业/概念/地域板块、汇率、10年期国债收益率（日度）及CPI（月度），不含ETF、个股、期货。',
            '自选指数以来源及代码标识；名称见 Sources；目录包含中国、美国、日本指数及中国板块。',
            '保留能补充交易日期、OHLC、成交额或换手率的来源；不同供应商保存在独立工作表，不混合报价。',
            'Date 为源市场日期；Close 为价格指数点数（FRED汇率为每日报价）。',
            'USD_per_local = 1 / Close，表示1人民币或1日元兑换多少美元。',
            'Volume、Amount、TurnoverRate 单位随供应商；不可直接跨源比较。',
            '缺失字段留空，不用0或前值替代；不补节假日，不复权，不降噪。',
            '保守排除本机当天；不同市场收盘时间及宏观数据公布时点不同，回测需防止未来信息泄露。',
            '免费数据的可用跨度及使用授权由供应商决定。请查看 Coverage 和 Sources 确认实际结果。',
            '东方财富默认直连HTTP；国内指数可选efinance单证券引擎；行情至少300秒间隔，数据中心独立限速；指数一次请求完整区间，国债先申请20000行，服务器强制分页才续页。冷却持久化，遵守Retry-After，限流停止该组本轮请求。',
            'V1.0：GUI自选指数及三国独立入口，默认联网增量更新；东方财富仅用于中国内地及香港指数/板块和中国10年期国债；美日不调用东方财富。',
            '--em-backfill 仅补采中国尚未取得的东方财富完整历史，其他来源只读缓存；不更新其他国家或国债。已完成的全历史请求不重复执行；服务端实际可用跨度以Coverage为准。',
            '中国股票指数仅用东方财富；历史新浪/腾讯缓存不参与导出，不自动切换其他网站。',
            'Coverage 记录日期并集；各市场主表按有效收盘记录数排序；其他来源独立保留。AdjClose 为供应商提供的复权收盘值（如有）。',
            '若接口失败或历史覆盖低于原始文件基准，新文件保存为 .partial.xlsx，不覆盖已有正式文件。',
            '日本Yahoo Japan指数逐页保存独立断点；Ctrl+C 可停止并尝试离线导出；TOPIX旧partial按缺失历史补采。日经官方免费CSV通常近3年，松井证券公开历史页仅保证实际返回区间。',
            '默认目录 MarketHistory；--fresh 备份已有生成文件并从空缓存重采，不导入旧行情，保留东方财富冷却。',
            '支持导入正式与 partial 文件，同源合并，SQLite既有值优先；CPI新鲜度提示：中国100天、美国90天、日本120天（经验阈值）。',
            'Sources 中状态区分实际成功、离线缓存、当天已成功、专项模式缓存、限流跳过、更新失败回退。默认联网增量更新；--resume 才跳过当天已完成任务。',
            '宏观表 Date 为观测期而非发布日期；收益率单位为百分数（2.5即2.5%），允许零及负值。',
            'CPI 为未季调总指数；BIS基期2010=100，美国FRED补充为1982-84=100。不同基期不拼接。同比环比按连续日历月计算。',
            'CPI历史值可能修订；回测需使用实际公布时间和当时可得版本，不能按月初直接作为已知数据。',
        ]})
        readme.to_excel(writer, sheet_name='Readme', index=False)
        writer.sheets['Readme'].set_column(0, 0, 112)
        # Reserve report sheets at the front of the workbook.
        writer.book.add_worksheet('Coverage')
        writer.book.add_worksheet('Sources')
        # Prioritize the new China bond series before index requests may trigger a cooldown.
        # 优先获取中国国债，避免指数接口限流后无法获取新增国债数据。
        if market == 'China':
            count += export_macro(writer, market, args, status, report, warnings)
        for name, sources, is_fx in specs:
            results = []
            sources = list(sources)
            for source in sources:
                print(f'[{market}] {name} | {source.name}', flush=True)
                try:
                    df, fetch_status, fetch_error = cached_fetch(market,name,source,args)
                    if fetch_error and not source.optional: warnings.append(f'{name}: {source.name}: {fetch_error}')
                    results.append((source, df))
                    print(f'    OK: {len(df):,} 行  {df.Date.min():%Y-%m-%d} ~ {df.Date.max():%Y-%m-%d}', flush=True)
                    report.append([name, source.name, source.url, fetch_status, len(df), str(df.Date.min().date()), str(df.Date.max().date()), fetch_error, source.note,
                                   int(((df.High > df.Low) & df.Open.notna()).sum()),
                                   int((df.Volume > 0).sum()), int((df.Amount > 0).sum()),
                                   int((df.TurnoverRate > 0).sum()), int((df.AdjClose > 0).sum())])
                except Exception as exc:
                    if not source.optional:
                        warnings.append(f'{name}: {source.name} 失败')
                    print(f'    FAILED: {exc}', flush=True)
                    report.append([name, source.name, source.url, '限流跳过' if isinstance(exc,EastmoneySkipped) else '失败', 0, '', '', str(exc)[:600], source.note, 0, 0, 0, 0, 0])
                if not args.offline:
                    pause(0.35)
            # Prefer the largest usable series; tie-break by date coverage and OHLC completeness.
            # 优先保留有效日线数量最多的来源；相同时比较覆盖范围及OHLC完整度。
            results.sort(key=lambda x: (len(x[1]), -x[1].Date.min().value, x[1].Date.max().value,
                                        x[1][['Open','High','Low']].notna().sum().sum(),
                                        (x[1][['Volume','Amount','TurnoverRate','AdjClose']] > 0).sum().sum()), reverse=True)
            if not results:
                empty = pd.DataFrame(columns=FIELDS + (['USD_per_local'] if is_fx else []) + ['Source'])
                empty.to_excel(writer, sheet_name=name, index=False)
                format_sheet(writer, name, empty)
                status.append([name, '失败', '', 0, '', '', '没有可用日线；见Sources'])
                continue
            count += 1
            primary, first = results[0]
            dates = pd.concat([df['Date'] for _, df in results]).drop_duplicates()
            age = (TODAY - dates.max()).days
            expected_start, expected_count = BASELINE.get(name, (None, 0))
            # Compare the fixed historical period, not the growing total row count.
            # 比较固定历史区间，避免新增行情掩盖旧历史缺失。
            historical_count = int((dates <= BASELINE_END).sum())
            issues = []
            if expected_start is not None and (dates.min() > pd.Timestamp(expected_start) or historical_count < expected_count):
                issues.append(f'历史覆盖缩水：截至2026-12-15日期并集 {historical_count}/{expected_count}')
            if age > 14:
                issues.append(f'最新观测距今天{age}天')
            if issues:
                warnings.append(name + ': ' + '；'.join(issues))
            status.append([name, '需核对' if issues else '已获取', primary.name, len(first),
                           str(first.Date.min().date()), str(first.Date.max().date()),
                           '；'.join(issues) if issues else f'全部来源有效日期并集 {len(dates)} 条'])
            for i, (source, df) in enumerate(results):
                sheet = name if i == 0 else f'{name}_alt{i}'
                df = df.copy()
                if is_fx:
                    df['USD_per_local'] = 1 / df['Close']
                df['Source'] = source.name
                df.to_excel(writer, sheet_name=sheet, index=False)
                format_sheet(writer, sheet, df)
        if market != 'China':
            count += export_macro(writer, market, args, status, report, warnings)
        coverage = pd.DataFrame(status, columns=['序列', '状态', '主数据源', '行数', '最早日期', '最新日期', '说明'])
        sources_df = pd.DataFrame(report, columns=['序列', '数据源', 'URL', '状态', '行数', '最早日期', '最新日期', '错误', '说明', '非平坦OHLC行数', '正成交量行数', '正成交额行数', '正换手率行数', '复权收盘行数'])
        for sheet, df in [('Coverage', coverage), ('Sources', sources_df)]:
            df.to_excel(writer, sheet_name=sheet, index=False)
            format_sheet(writer, sheet, df)
    expected = len(specs) + len(macro_names(market, args))
    if warnings or count != expected:
        path = out / f'{market}_Daily_History.partial.xlsx'
        print('覆盖或接口警告：保留原正式文件。', flush=True)
        for warning in warnings:
            print('    ' + warning, flush=True)
    temp.replace(path)
    print(f'已保存: {path}  |  {count}/{expected} 个序列有数据', flush=True)
    return count, bool(warnings or count != expected)


def read_saved_cooldown(path: Path) -> dict:
    # Preserve both independent restrictions and legacy shared cooldown on fresh runs.
    # 新采集仍继承各组冷却；旧版共享冷却保守迁移到两个组。
    result = {}
    if not path.exists():
        return result
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone():
            return result
        values = dict(db.execute("SELECT key,value FROM meta WHERE key LIKE 'em_next_request%' OR key LIKE 'em_blocked_until%'").fetchall())
        for group in EM_GROUPS:
            for prefix in ('em_next_request:', 'em_blocked_until:'):
                key = prefix + group
                value = max(float(json.loads(values.get(key, '0'))), float(json.loads(values.get('em_next_request', '0'))))
                if not math.isfinite(value) or value < 0:
                    raise ValueError(f'无效的东方财富冷却记录：{path}')
                result[key] = value
        return result
    finally:
        db.close()


def archive_generated_files(out: Path):
    # Archive only files managed by this collector, under the existing exclusive lock.
    # 在已有独占锁内，仅备份本程序生成的文件，其他用户文件保持原样。
    names = ['history_cache.sqlite3', 'history_cache.sqlite3-wal',
             'history_cache.sqlite3-shm', 'history_cache.sqlite3-journal']
    names += [f'{market}_Daily_History{suffix}.xlsx'
              for market in ('China', 'USA', 'Japan') for suffix in ('', '.partial', '.tmp')]
    files = [out / name for name in names if (out / name).exists()]
    if not files:
        return None
    if any(not path.is_file() for path in files):
        raise RuntimeError('生成文件路径存在非普通文件，取消重采以保护已有数据')
    backup = out / 'backups' / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup.mkdir(parents=True, exist_ok=False)
    moved = []
    try:
        for path in files:
            path.rename(backup / path.name)
            moved.append(path)
    except BaseException:
        # Roll back a failed move before opening a fresh database.
        # 移动失败时回滚；不继续建立空数据库。
        for path in reversed(moved):
            (backup / path.name).rename(path)
        raise
    print(f'旧数据库及生成文件已备份：{backup}', flush=True)
    return backup


def main(default_market=None, argv=None):
    RUN_STATS.clear()
    parser = argparse.ArgumentParser(description='下载指数、汇率、10年期国债收益率日线及CPI月度历史，生成三个Excel')
    parser.add_argument('--output', type=Path, default=BASE / 'MarketHistory', help='输出目录（默认脚本旁的 MarketHistory，不带版本号）')
    parser.add_argument('--topix-pages', type=int, default=1000, help='TOPIX网页分页上限，默认1000')
    parser.add_argument('--em-interval', type=float, default=300, help='东方财富行情请求结束后最短间隔（秒，至少300）')
    parser.add_argument('--em-data-interval', type=float, default=15, help='东方财富数据中心独立请求间隔（秒，至少15）')
    parser.add_argument('--em-cooldown', type=float, default=360, help='首次疑似限流冷却秒数（至少360）')
    parser.add_argument('--eastmoney-only', action='store_true', help='兼容旧参数；A股固定只使用东方财富')
    parser.add_argument('--eastmoney-rich', action=argparse.BooleanOptionalAction, default=True, help='兼容旧参数；始终单次读取全部可用国内指数字段')
    parser.add_argument('--market', choices=[default_market] if default_market else ['all', 'China', 'USA', 'Japan'], default=default_market or 'all', help='本入口的市场' if default_market else '选择下载市场')
    parser.add_argument('--seed-dir', type=Path, action='append', help='导入旧版正式及.partial.xlsx原始Excel；可重复指定多个目录（需要openpyxl）')
    parser.add_argument('--em-backfill', action='store_true', help='仅补采缺失的中国东方财富指数全历史；其他来源只读缓存，不更新美国或日本文件')
    parser.add_argument('--fresh', action='store_true', help='备份当前目录中的数据库及生成的Excel，从空缓存重新采集全部市场；保留限流冷却')
    parser.add_argument('--refresh', action='store_true', help='即使今天已成功也重新增量获取（独立入口默认）')
    parser.add_argument('--resume', action='store_true', help='断点续传；跳过当天已成功的来源，不跳过未完成的任务')
    parser.add_argument('--full-refresh', action='store_true', help='重新尝试全量历史；仍保留现有缓存')
    parser.add_argument('--em-engine', choices=['direct', 'efinance'], default='direct', help='国内指数引擎；每次只使用一种，不在限流时切换')
    parser.add_argument('--source-status', action='store_true', help='仅离线查看本地来源运行状态及东方财富冷却')
    parser.add_argument('--em-test', action='store_true', help='仅测试上证指数近30日（选择的引擎）；遵守行情组冷却，不改行情缓存')
    parser.add_argument('--offline', action='store_true', help='仅从本地缓存生成Excel，不联网')
    parser.add_argument('--select', type=parse_selection, action='append', help='仅选择 市场/名称；可重复，结果单独导出')
    parser.add_argument('--custom-index', type=parse_custom, action='append', default=[], help='EM:市场号.代码:名称 或 YFUS:^SOX:名称、YJP:998457.T:名称等，可重复')
    parser.add_argument('--selection-file', type=Path, help='GUI JSON选择清单；避免Windows命令行长度限制')
    parser.add_argument('--stop-file', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.selection_file:
        if args.select or args.custom_index:
            parser.error('选择清单与 --select / --custom-index 不可同时使用')
        try:
            manifest = json.loads(args.selection_file.read_text(encoding='utf-8'))
            args.select = [parse_selection(x) for x in manifest['select']]
            args.custom_index = [parse_custom(x) for x in manifest['custom_index']]
            if not args.select:
                raise ValueError('选择清单为空')
        except (OSError, ValueError, TypeError, KeyError, argparse.ArgumentTypeError) as exc:
            parser.error(f'选择清单无效：{exc}')
    global STOP_FILE
    STOP_FILE = args.stop_file
    if args.select and (args.fresh or args.em_backfill or args.source_status or args.em_test):
        parser.error('自选模式不能与 fresh、专项补采或诊断同时使用')
    if args.resume and any((args.refresh, args.full_refresh, args.fresh, args.offline, args.source_status, args.em_test, args.em_backfill)):
        parser.error('--resume 不可与其他采集模式同时使用')
    if default_market and default_market != 'China' and (args.em_backfill or args.em_test or args.eastmoney_only or args.em_engine != 'direct'):
        parser.error('美股和日股入口不调用东方财富')
    if default_market and args.fresh:
        parser.error('独立入口不清空共享数据库；请用 --full-refresh 重新请求本市场完整历史，保留已有数据')
    if not any((args.offline, args.source_status, args.em_test, args.em_backfill, args.resume, args.full_refresh)):
        args.refresh = True
    if args.em_backfill:
        if args.market not in ('all', 'China') or any((args.fresh, args.offline, args.refresh, args.full_refresh, args.em_test, args.source_status, args.eastmoney_only)):
            parser.error('--em-backfill 仅用于中国指数补采；不可与全量、刷新、离线、诊断、eastmoney-only或美日市场模式同用')
        args.market = 'China'
    if args.fresh and (args.offline or args.seed_dir or args.em_test or args.source_status or args.market != 'all'):
        parser.error('--fresh 仅用于全部市场联网重采，不可与导入、离线、诊断或单市场模式同用')
    if args.em_test and (args.offline or args.seed_dir):
        parser.error('--em-test 不可与 --offline 或 --seed-dir 同用')
    if args.source_status and (args.em_test or args.seed_dir or args.refresh or args.full_refresh):
        parser.error('--source-status 是独立离线查询模式')
    if args.em_engine == 'efinance' and not (args.offline or args.source_status):
        try:
            import efinance
        except ImportError:
            parser.error('请先安装 efinance: python -m pip install -U efinance')
    print(f'Market History V{VERSION} | {args.market}', flush=True)
    mode = ('离线导出' if args.offline else '来源状态' if args.source_status else '连接测试' if args.em_test else '东方财富专项补采' if args.em_backfill else '全历史联网请求' if args.full_refresh or args.fresh else '联网增量更新' if args.refresh else '断点续传（当天已成功来源跳过）')
    print(f'运行模式：{mode}', flush=True)
    if not (300 <= args.em_interval < float('inf') and 15 <= args.em_data_interval < float('inf') and 360 <= args.em_cooldown < float('inf')):
        parser.error('东方财富行情间隔至少300秒，数据中心至少15秒，冷却至少360秒，且均须为有限数值')
    if args.topix_pages < 1:
        parser.error('--topix-pages 必须大于0')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    all_specs = markets(args)
    selected = {market: specs for market, specs in all_specs.items() if args.market in ('all', market)}
    if args.select:
        known = {(m,n) for m, specs in selected.items() for n,_,_ in specs} | {(m,n) for m in selected for n in ('10年国债收益率','CPI月度')}
        unknown = set(args.select)-known
        if unknown:
            parser.error(f'未知或不属于本市场的序列：{unknown}')
        selected = {m:[spec for spec in specs if (m,spec[0]) in args.select] for m,specs in selected.items() if any(x[0]==m for x in args.select)}
        args.select = set(args.select)
    expected = sum(len(specs)+len(macro_names(m,args)) for m,specs in selected.items())
    export_out = out
    if args.select:
        export_out = out / 'Selections' / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        export_out.mkdir(parents=True, exist_ok=False)
        print(f'自选导出目录：{export_out}', flush=True)
    global CACHE, FETCH_START, FETCH_END
    interrupted = False
    reports = []
    with exclusive_run(out):
        db_path = out / 'history_cache.sqlite3'
        new_db = not db_path.exists()
        # Do not migrate old observations on a clean run; retain only cooldown safety metadata.
        # 新采集不迁移旧行情，仅继承限流冷却，避免换目录绕过冷却。
        inherited_cooldown = {}
        if args.fresh or not db_path.exists():
            legacy = BASE / 'MarketHistory_v8' / 'history_cache.sqlite3'
            for candidate in (db_path, legacy):
                for key, value in read_saved_cooldown(candidate).items():
                    inherited_cooldown[key] = max(inherited_cooldown.get(key, 0), value)
        if args.fresh:
            archive_generated_files(out)
            print('全量重新采集：不导入旧行情或下载断点。', flush=True)
        elif not db_path.exists() and (BASE / 'MarketHistory_v8').is_dir():
            print('使用无版本号的新目录；旧 MarketHistory_v8 原样保留，不自动导入。', flush=True)
        CACHE = HistoryCache(db_path)
        try:
            for key, value in inherited_cooldown.items():
                CACHE.set_meta(key, max(value, float(CACHE.meta(key, 0))))
            if not CACHE.meta('em_v11_migrated', False):
                old_cooldown = float(CACHE.meta('em_next_request', 0))
                for group in EM_GROUPS:
                    for prefix in ('em_next_request:', 'em_blocked_until:'):
                        key = prefix + group
                        CACHE.set_meta(key, max(old_cooldown, float(CACHE.meta(key, 0))))
                with CACHE.db:
                    CACHE.db.execute('DELETE FROM meta WHERE key=?', ('em_next_request',))
                    CACHE.db.execute('INSERT OR REPLACE INTO meta VALUES (?,?)', ('em_v11_migrated', 'true'))
            # Preserve existing blocks and extend a still-active legacy quote interval once.
            # 首次升级时，保留原冷却并保守延长尚未结束的旧请求间隔。
            if not CACHE.meta('em_v11_2_interval_migrated', False):
                previous_next = float(CACHE.meta('em_next_request:quote', 0))
                if previous_next > 0:
                    # Even a recently expired V11.1 delay may be shorter than 300s.
                    # 旧60秒间隔刚到期，也需要补足新版300秒间隔。
                    CACHE.set_meta('em_next_request:quote', previous_next + max(0, args.em_interval - 60))
                CACHE.set_meta('em_v11_2_interval_migrated', True)
            if args.source_status:
                for group in EM_GROUPS if args.market in ('all', 'China') else ():
                    remaining = max(float(CACHE.meta("em_next_request:"+group, 0)), float(CACHE.meta("em_blocked_until:"+group, 0)))-time.time()
                    print(f"东方财富 {group} 剩余冷却: {max(0,remaining):.0f} 秒")
                rows = [row for row in CACHE.health() if args.market == 'all' or json.loads(row[0])[0] == args.market]
                if not rows:
                    print('暂无来源运行记录。')
                for key, status, count, seconds, requests_count, success, failure, checked, detail in rows:
                    print(f'{" / ".join(json.loads(key))} | {status} | {count} 行 | {seconds:.1f}s | EM请求 {requests_count} | 成功 {success} / 失败 {failure} | {checked}')
                    if detail:
                        print('  '+detail)
                return 0
            if args.em_test:
                FETCH_START = TODAY-pd.Timedelta(days=30)
                FETCH_END = END
                try:
                    # No retry for this diagnostic; use the same persistent guard.
                    # 单次诊断不自动重试；仍使用持久化限速。
                    with args.limiter.guard():
                        df = clean((efinance_window if args.em_engine == 'efinance' else eastmoney_window)('sh000001'))
                    print(df.tail(3).to_string(index=False), flush=True)
                    print(f'东方财富 {args.em_engine} 成功：{len(df)} 条日线；HTTP请求 {args.limiter.sent} 次。', flush=True)
                    return 0
                except Exception as exc:
                    if args.limiter.is_limited(exc):
                        # Diagnostic failure also respects server cooldown and Retry-After.
                        # 诊断限流同样保存冷却，避免紧接着再次请求。
                        response = getattr(exc,'response',None)
                        header = response.headers.get('Retry-After') if response is not None else None
                        delay = max(args.em_cooldown, 2400)
                        if header:
                            try:
                                delay = max(delay, float(header))
                            except ValueError:
                                try:
                                    delay = max(delay, parsedate_to_datetime(header).timestamp()-time.time())
                                except (ValueError,TypeError,OverflowError):
                                    pass
                        args.limiter.block(delay)
                    print(f'东方财富 {args.em_engine} 失败：{type(exc).__name__}: {exc}', flush=True)
                    return 1
                finally:
                    FETCH_START = FETCH_END = None
            if args.seed_dir:
                # Explicit imports may cover all three markets in backfill mode.
                # 专项模式允许显式导入三国历史，但仅导出中国。
                import_specs = all_specs if args.em_backfill else selected
                for directory in args.seed_dir:
                    seed_workbooks(directory, import_specs)
            if args.em_backfill and new_db and not args.seed_dir:
                # Recover local Excel exports if the original SQLite file is missing.
                # 若数据库不存在，先恢复当前目录原始Excel，避免覆盖已有历史。
                seed_workbooks(out, all_specs)
            migrate_em_cache(selected)
            if args.em_backfill:
                existing = CACHE.db.execute('SELECT key FROM cache').fetchall()
                if not any(k.startswith('["China",') for (k,) in existing):
                    print('专项补采需要已有中国市场历史。请先使用 --seed-dir 导入原始Excel，或正常运行一次采集。', flush=True)
                    return 1
            try:
                for market, specs in selected.items():
                    reports.append(export_market(market, specs, export_out, args))
            except KeyboardInterrupt:
                interrupted = True
                print('\n用户手动停止：已保存的 SQLite 数据及 TOPIX 分页断点仍保留。尝试离线导出。', flush=True)
                args.offline = True
                reports = [export_market(market, specs, export_out, args) for market, specs in selected.items()]
        finally:
            CACHE.close()
    success = sum(count for count, _ in reports)
    incomplete = any(flag for _, flag in reports)
    print(f'\n完成：{success}/{expected} 个序列有数据。目录：{export_out}', flush=True)
    print(f'本轮东方财富HTTP请求：行情 {args.limiter.sent} 次，数据中心 {args.bond_limiter.sent} 次（含必要分页）。', flush=True)
    if RUN_STATS:
        print('来源任务状态统计：' + ' | '.join(f'{k} {v}项' for k,v in sorted(RUN_STATS.items())), flush=True)
        if not args.offline and not RUN_STATS.get('成功', 0):
            print('本轮没有完成新的联网数据源任务；请检查 Sources 中的缓存、失败、限流或断点状态。', flush=True)
    if incomplete:
        print('部分接口失败或覆盖不足，请查看 .partial.xlsx 的 Coverage / Sources。', flush=True)
    return 130 if interrupted else (0 if success == expected and not incomplete else 1)


if __name__ == '__main__':
    raise SystemExit(main())
