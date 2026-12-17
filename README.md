# MarketHistory

A bilingual Python/Tkinter application for collecting historical stock index and macroeconomic data from China (including Hong Kong), the United States and Japan. Designed for quantitative research, data analysis and machine-learning workflows.

**Version 1.0 — Initial Release** · Python · Tkinter · SQLite · Excel

[简体中文说明](#简体中文)

## Features

- 183 built-in data series: China and Hong Kong (69), United States (46), Japan (68).
- Daily stock indices, exchange rates and 10-year government bond yields; monthly consumer price indices (CPI).
- Chinese and English GUI with instant language switching. All items start unchecked; choose only the data you need.
- Market/category filters, bilingual name search, symbol search, bulk selection and manual index IDs.
- Full-history requests, incremental updates, resumable downloads and offline export.
- Persistent SQLite cache, per-source download status, request throttling and cooldown protection.
- Excel export by market, with source and coverage reports. Distinct data sources are retained rather than averaged together.

## Data coverage and sources

| Market | Built-in series | Data sources |
| --- | ---: | --- |
| China (including Hong Kong) | 69 | Eastmoney for indices, industry/theme boards and Chinese bond yields; FRED for FX; BIS/FRED for CPI |
| United States | 46 | Yahoo Finance and selected FRED index series; FRED for bond yields; BIS/FRED for CPI |
| Japan | 68 | Yahoo Finance, Yahoo Japan, Nikkei official CSVs and selected Matsui Securities history pages; Japan Ministry of Finance for bond yields; FRED for FX; BIS/FRED for CPI |
| **Total** | **183** | |

Examples include the SSE Composite, CSI 300, CSI 1000, STAR 50, ChiNext, Hang Seng, S&P 500, Nasdaq-100, Russell 2000, PHLX Semiconductor Index, Nikkei 225, TOPIX, TSE 33 sectors and TOPIX-17 sectors. Presets cover broad-market, dividend/style, sector/theme and volatility indices. FX rates use USD/CNY and USD/JPY conventions, with inverse quotes retained where supplied by the collector.

Chinese mainland and Hong Kong index/board history uses **Eastmoney only**. US and Japanese equity indices do not use Eastmoney. Board indices are distinguished from formal published indices; ETFs are not intended as substitutes for index series.

The 183 entries are configured candidates, not 183 guaranteed live data feeds. Some sources provide close-only or limited historical coverage. Nikkei free daily CSVs and some other public history pages may cover only recent years. See `Coverage` and `Sources` after each run.

## Installation

Use Python 3.10 or later with Tkinter available (the full version has been tested offline using Python 3.13). On Windows, install Python with Tcl/Tk support. On Linux, Tkinter may require a distribution package such as `python3-tk`.

Download or clone this repository, then open a terminal in its root directory:

```bash
python -m pip install -r requirements.txt
```

Optional: install the efinance engine for supported Eastmoney domestic indices:

```bash
python -m pip install -U efinance
```

No virtual environment or API key is required by the configured collectors. Providers may impose access restrictions or change their interfaces.

## Graphical interface

```bash
python market_history_gui.py
```

On Windows, double-click `start_gui.pyw` to launch without a separate console window, provided `.pyw` is associated with Python.

1. Choose **中文** or **English** in the top-right language selector.
2. Filter by market, category, name or symbol. Every item is initially unchecked.
3. Check individual rows, or use **Check visible** / **Uncheck visible**. Manually entered index IDs can also be added and checked.
4. Choose a collection mode and an output folder.
5. Click **Start collection**. Follow the live log, or click **Stop & save** to request a safe stop after the active network request returns.

Language switching preserves selected items, filters and the collection mode. Preset names are translated for display; backend IDs, Excel sheet names, user-entered names and raw collector logs retain their original format.

The list is grouped China → United States → Japan. Within each market, the order uses a static approximate size/representativeness priority, **not live constituent market capitalization**. Volatility, FX, yields and CPI are placed near the end.

### Collection modes

| Mode | Behavior |
| --- | --- |
| Full history (online), default | Requests the full available history of checked series again, keeping existing cached observations. |
| Incremental (online) | Attempts online updates, using recent date ranges when the source supports them. |
| Resume | Skips successfully completed source tasks for the current day; continues unfinished tasks. |
| Offline export | Reads the cache only; makes no network requests. |

### Manual index examples

| Provider | Example | Description |
| --- | --- | --- |
| `EM` | `1.000001`, `124.HSTECH`, `90.BK1036` | Eastmoney complete quote ID |
| `YFUS` | `^SOX` | Yahoo Finance US index |
| `YFJP` | `^N225` | Yahoo Finance Japanese index |
| `YJP` | `998457.T` | Yahoo Japan index |

Check the symbol and provider before collecting. The GUI retains previously saved manual catalog entries, but does not automatically check them. The local search bar is not a live index-directory search.

## Command-line interface

The three market-specific entry points remain available:

```bash
python china_history.py --full-refresh
python usa_history.py --full-refresh
python japan_history.py --full-refresh
```

Without explicit selection, the CLI retains its original 23-series default scope across the three markets, independent of the GUI's empty initial selection. To select a specific preset, use its stable Chinese name:

```bash
python usa_history.py --select "USA/费城半导体指数" --full-refresh
python japan_history.py --select "Japan/东证银行行业指数" --full-refresh
python china_history.py --select "China/沪深300" --full-refresh
```

Other commands:

```bash
python market_history_core.py --source-status
python market_history_core.py --offline
python market_history_core.py --seed-dir MarketHistory_v7 --offline
```

Run `python market_history_core.py --help` for supported flags. Use `--full-refresh` to request history again without discarding it. The separate `--fresh` option backs up the current generated files and starts a new all-market cache; it is not needed for ordinary updates.

## Output and caching

```text
MarketHistory/
├── history_cache.sqlite3
├── China_Daily_History.xlsx
├── USA_Daily_History.xlsx
├── Japan_Daily_History.xlsx
└── Selections/
    └── <run folder>/
        └── <selected markets>_Daily_History.xlsx
```

GUI runs export only checked items to a separate run folder. Not every run produces all three workbooks. Each workbook includes `Coverage` and `Sources` sheets for actual dates, source results, errors and cache use. An incomplete result may be saved with the `.partial.xlsx` suffix. Keep the SQLite database for later updates and export. Do not run multiple collectors against the same output directory at the same time.

Eastmoney quote-server requests use a minimum 300-second interval; its data-center requests use an independent minimum 15-second interval. The collector requests full history where supported and retains required server pagination. These intervals are conservative settings, not guarantees against rate limits. Respect access restrictions and server cooldowns; do not use the project to bypass them.

## Project structure

| File | Purpose |
| --- | --- |
| `china_history.py` | China CLI entry point |
| `gui_i18n.py` | Chinese/English UI labels and preset names |
| `index_catalog.py` | China/Hong Kong index catalog, validation and ordering |
| `japan_history.py` | Japan CLI entry point |
| `market_history_core.py` | Collection, cache, request control and Excel export |
| `market_history_gui.py` | Tkinter interface |
| `overseas_catalog.py` | US and Japanese index presets |
| `overseas_sources.py` | Additional overseas data adapters |
| `requirements.txt` | Python dependencies |
| `start_gui.pyw` | Windows GUI launcher |
| `usa_history.py` | US CLI entry point |

## Research and usage notes

- The tool collects historical source data. It does not supply investment advice, perform noise reduction or guarantee trading performance.
- Historical date labels are observation/trading dates, not necessarily publication or availability timestamps. Align time zones, holidays and macroeconomic release dates before backtesting to avoid look-ahead bias. CPI revisions and vintages are not fully tracked.
- Do not silently fill unavailable OHLC, volume or macro values. Verify price vs. total-return indices, units, missing dates and cross-source discrepancies before training.
- Third-party data may be subject to licensing, access limits and redistribution restrictions. Verify the applicable terms before collecting or distributing data. The project does not grant market-data redistribution rights or assert a software license on behalf of its owner.
- The GUI and translation changes have been tested offline; live availability of the configured sources is not guaranteed.

## References

- [Eastmoney](https://quote.eastmoney.com/) · [efinance](https://github.com/Micro-sheep/efinance) · [AKShare](https://github.com/akfamily/akshare) (interface references)
- [Yahoo Finance](https://finance.yahoo.com/) · [yfinance](https://github.com/ranaroussi/yfinance) · [Yahoo Japan Finance](https://finance.yahoo.co.jp/)
- [FRED](https://fred.stlouisfed.org/) · [BIS consumer prices](https://data.bis.org/topics/CPI)
- [Japan Ministry of Finance](https://www.mof.go.jp/) · [JPX indices](https://www.jpx.co.jp/markets/indices/realvalues/) · [Nikkei index downloads](https://indexes.nikkei.co.jp/en/nkave/index?type=download) · [Matsui Securities](https://finance.matsui.co.jp/)

---

## 简体中文

MarketHistory 是一个面向量化研究、机器学习和金融数据分析的 Python/Tkinter 历史数据采集工具，支持中国（含香港）、美国和日本市场。

### 功能特点

- 内置183项候选数据：中港69项、美国46项、日本68项；包含宽基、红利、风格、行业、主题、波动率指数以及汇率、10年期国债收益率和月度 CPI。
- 支持中文与英文界面即时切换；每次启动均默认不勾选任何项目。支持名称、代码、市场及类别筛选，批量勾选和手动添加。
- 支持全历史联网采集、联网增量更新、断点续传、仅本地导出，以及停止并保存。
- SQLite 永久缓存，按市场生成 Excel，保留来源、覆盖情况及异常日志。
- A股和港股指数/板块仅使用东方财富，美股和日股不调用东方财富；汇率、CPI、国债按上方数据源表采集。

### 安装与启动

需要 Python 3.10 或更新版本，并安装 Tkinter（Windows Python 安装时包含 Tcl/Tk）。无需创建虚拟环境。

```powershell
python -m pip install -r requirements.txt
python market_history_gui.py
```

Windows 也可直接双击 `start_gui.pyw`。可选安装 `efinance`：`python -m pip install -U efinance`。

启动后在右上角选择语言，勾选所需项目，选择采集模式及输出目录，点击开始采集。切换语言不会改变已有勾选、筛选或采集参数。默认全历史联网模式会再次请求所选数据，但不会删除原缓存。仅本地导出模式不联网。

### 数据输出

原始缓存保存在 `MarketHistory/history_cache.sqlite3`，GUI 自选结果在 `MarketHistory/Selections/本次运行目录/`，按所选国家导出 Excel。`Coverage` 和 `Sources` 用于检查日期覆盖、实际来源、接口失败及缓存回退。`.partial.xlsx` 表示可能存在未完成的任务或覆盖不足，应检查日志。

旧版数据库可通过同一输出目录继续使用，不必重新采集。命令行仍保留三个独立市场入口及原23项默认范围，具体命令见上方英文说明。GUI 的初始零勾选不影响命令行默认范围。

### 注意事项

- 183项是预设采集配置，而不是已全部验证可下载的历史序列。免费接口可能限流、停止服务或只提供部分日期及字段。
- 市场排序固定为中国、美国、日本；内部采用静态规模及代表性近似排序，而非实时市值排名。宏观数据和无可比市值的波动率等指标后置。
- 东方财富行情间隔至少300秒，数据中心独立间隔至少15秒；遇到限流遵循冷却时间，不保证完全避免限流。
- 中英文切换仅作用于界面和内置数据名称。采集日志、Excel工作表名、后端ID及自定义名称保持原样，确保旧数据兼容。
- 量化回测时，应按实际可获取时间对齐各市场收盘和宏观数据发布时间，避免未来信息泄露。数据清洗、降噪及特征工程需另行处理。
- 本项目不提供投资建议；第三方数据及代码使用应遵守适用条款。未代替仓库所有者选择软件许可证。

### 更新记录

**V1.0** — 正式首发版。提供183项预设数据、中英文即时切换、双语搜索、全历史及增量采集、断点续传、SQLite缓存和Excel导出；启动时所有项目默认不勾选。兼容开发阶段的历史缓存。
