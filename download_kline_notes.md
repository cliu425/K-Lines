# 沪深A股历史日K线下载程序

## 概述

使用 AmazingData API，下载沪深A股历史日K线数据，并对齐交易日历、合并历史证券信息和复权因子，最终输出包含 22 列的完整 CSV 文件。

## 相关文件

| 文件 | 说明 |
|------|------|
| [get_trading_calendar.py](get_trading_calendar.py) | 单独获取上交所交易日历 |
| [download_kline.py](download_kline.py) | 主下载程序（当前版本） |
| [data/trading_calendar.csv](data/trading_calendar.csv) | 上交所交易日历 |
| [data/600000.SH.csv](data/600000.SH.csv) | 600000.SH 完整数据样本 |

## 配置文件

`D:\Quant-AI-Coding\use_name.txt`，格式为 `key:value`：

```
AD_USERNAME:liuchen_cf
AD_PASSWORD:liuchen_cf@2026
AD_HOST:140.206.44.234
AD_PORT:8600
```

## 数据流程

```
1. login(use_name.txt)
2. BaseData.get_calendar(market='SH')        → trading_calendar.csv (trade_date)
3. BaseData.get_code_list(EXTRA_STOCK_A_SH_SZ) → 全部沪深A股代码
4. 对每只股票:
   a. InfoData.get_history_stock_status()     → 历史证券信息 (涨跌停/ST/除权除息标志)
   b. MarketData.query_kline(period=day)      → 日K线 (open/high/low/close/volume/amount)
   c. BaseData.get_backward_factor()          → 后复权因子
   d. BaseData.get_adj_factor()               → 单次复权因子
   e. 对齐交易日历，填充停牌日
   f. 计算复权价格
   g. 保存 CSV
```

## 输出列 (22列)

| 序号 | 列名 | 来源 | 说明 |
|------|------|------|------|
| 1 | code | - | 股票代码 |
| 2 | kline_time | - | 交易日期 |
| 3 | open | query_kline | 开盘价 |
| 4 | high | query_kline | 最高价 |
| 5 | low | query_kline | 最低价 |
| 6 | close | query_kline | 收盘价 |
| 7 | open_adj | 计算 | 复权开盘价 |
| 8 | high_adj | 计算 | 复权最高价 |
| 9 | low_adj | 计算 | 复权最低价 |
| 10 | close_adj | 计算 | 复权收盘价 |
| 11 | volume | query_kline | 成交量 |
| 12 | amount | query_kline | 成交额 |
| 13 | high_limited | get_history_stock_status | 涨停价 |
| 14 | low_limited | get_history_stock_status | 跌停价 |
| 15 | price_high_lmt_rate | get_history_stock_status | 涨停价上限 |
| 16 | price_low_lmt_rate | get_history_stock_status | 跌停价下限 |
| 17 | is_st_sec | get_history_stock_status | 是否ST |
| 18 | is_susp_sec | get_history_stock_status | 是否停牌 |
| 19 | is_wd_sec | get_history_stock_status | 是否除息 |
| 20 | is_xr_sec | get_history_stock_status | 是否除权 |
| 21 | backward_factor | get_backward_factor | 后复权因子 |
| 22 | adj_factor | get_adj_factor | 单次复权因子 |

## 停牌日填充规则

对于交易日历中存在但K线数据缺失的日期（停牌日）：
- `open/high/low/close` = 前一交易日的 `close`
- `volume` = 0
- `amount` = 0.0
- 标志位 (`is_st_sec` 等) = '0'
- 复权因子正常取值

## 复权价格计算

按照时间从近到远遍历：
1. 初始累积因子 `cum = 1.0`
2. 遇到某天 `adj_factor > 1`（发生除权除息），则该天之前的所有行情 ÷ `cum`，然后 `cum *= adj_factor`
3. 除权除息日当天的行情不受自身 `adj_factor` 影响

```
示例:
  2025-07-16  adj_factor=1.0303  → cum=1.0 (当天不受影响), 之后 cum=1.0303
  2025-07-15                   → close_adj = close / 1.0303
  ...
  2024-07-18  adj_factor=1.0367  → cum=1.0303 (当天不受2024除权影响), 之后 cum*=1.0367
  2024-07-17                   → close_adj = close / 1.0681
```

## 测试数据验证

600000.SH (浦发银行):
- 交易日历: 8634 天 (1990-12-19 ~ 2026-05-07)
- K线数据: 3203 条 (2013年起)
- 历史证券信息: 2997 条 (2014年起)
- 除权除息事件: 26 次 (最早 2000-07-06)
- 后复权因子: 1.0 → 16.59

## 当前状态

程序当前仅下载 `600000.SH` 用于验证，`TEST_CODE = '600000.SH'`。
验证通过后需修改为批量下载全部 5201 只沪深A股。

## 依赖

```bash
pip install tgw>=1.0.8.7
pip install AmazingData>=1.1.4
```

Python 3.8-3.13, pandas
