"""Collect only China market data. / 仅采集对应市场数据。"""
from market_history_core import main


if __name__ == "__main__":
    raise SystemExit(main(default_market="China"))
