#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
沪深A股历史日K线下载（增量更新模式）

1. 获取上交所交易日历
2. 获取全部沪深A股代码
3. 每只股票检查本地 CSV：无文件则全量下载，有文件则仅补充新增交易日
4. 输出 22 列：K线 + 复权价 + 历史证券信息 + 复权因子
"""

import os
import csv
import time
import traceback

import pandas as pd
import AmazingData as ad

# ============================================================
# 配置
# ============================================================
CONFIG_PATH = r'D:\Quant-AI-Coding\use_name.txt'
STATUS_CACHE_DIR = 'D://AmazingData_local_data//stock_status//'
FACTOR_CACHE_DIR = 'D://AmazingData_local_data//factor//'
BATCH_SIZE = 50
MAX_RETRIES = 3
RETRY_DELAY = 3

STATUS_FIELDS = {
    'HIGH_LIMITED': 'high_limited',
    'LOW_LIMITED': 'low_limited',
    'PRICE_HIGH_LMT_RATE': 'price_high_lmt_rate',
    'PRICE_LOW_LMT_RATE': 'price_low_lmt_rate',
    'IS_ST_SEC': 'is_st_sec',
    'IS_SUSP_SEC': 'is_susp_sec',
    'IS_WD_SEC': 'is_wd_sec',
    'IS_XR_SEC': 'is_xr_sec',
}

OUTPUT_COLUMNS = [
    'code', 'kline_time',
    'open', 'high', 'low', 'close',
    'open_adj', 'high_adj', 'low_adj', 'close_adj',
    'volume', 'amount',
    'high_limited', 'low_limited',
    'price_high_lmt_rate', 'price_low_lmt_rate',
    'is_st_sec', 'is_susp_sec', 'is_wd_sec', 'is_xr_sec',
    'backward_factor', 'adj_factor',
]


def load_config(path):
    config = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            key, _, value = line.partition(':')
            config[key] = value
    return config


def _normalize_factor_index(series):
    """将复权因子 Series 的 index 统一转为 int (YYYYMMDD)。"""
    idx = series.index
    if pd.api.types.is_datetime64_any_dtype(idx):
        idx = idx.strftime('%Y%m%d').astype(int)
    elif idx.dtype == object:
        idx = pd.to_datetime(idx).strftime('%Y%m%d').astype(int)
    else:
        idx = idx.astype(int)
    series = series.copy()
    series.index = idx
    series.index.name = 'trade_date'
    return series


def calc_adjusted_prices(df):
    """从近到远遍历，用 adj_factor 计算复权 OHLC（原地修改）。"""
    df = df.sort_values('trade_date', ascending=False).copy()
    cum = 1.0
    divisors = []
    for _, row in df.iterrows():
        divisors.append(cum)
        af = row['adj_factor']
        if pd.notna(af) and af > 1.0:
            cum *= af
    df['divisor'] = divisors
    df = df.sort_values('trade_date')
    df['open_adj'] = (df['open'] / df['divisor']).round(2)
    df['high_adj'] = (df['high'] / df['divisor']).round(2)
    df['low_adj'] = (df['low'] / df['divisor']).round(2)
    df['close_adj'] = (df['close'] / df['divisor']).round(2)
    df.drop(columns=['divisor'], inplace=True)
    return df


def align_calendar(df, trade_dates, code):
    """将 K 线数据对齐交易日历，填充停牌日。"""
    df['trade_date_int'] = (
        df['kline_time'].astype(str).str.replace('-', '').astype(int)
    )

    full = pd.DataFrame({'trade_date': trade_dates})
    full = full.merge(
        df[['trade_date_int', 'open', 'high', 'low', 'close', 'volume', 'amount']],
        left_on='trade_date', right_on='trade_date_int', how='left',
    )
    full['code'] = code

    full['close'] = full['close'].ffill()
    full['open'] = full['open'].fillna(full['close'])
    full['high'] = full['high'].fillna(full['close'])
    full['low'] = full['low'].fillna(full['close'])
    full['volume'] = full['volume'].fillna(0).astype(int)
    full['amount'] = full['amount'].fillna(0.0)
    return full


def merge_status(full_df, status_df):
    """合并历史证券信息。"""
    if status_df is not None and len(status_df) > 0:
        status_df = status_df.copy()
        status_df['trade_date_int'] = (
            status_df['TRADE_DATE'].astype(str).astype(int)
        )
        full_df = full_df.merge(
            status_df[['trade_date_int'] + list(STATUS_FIELDS.keys())],
            left_on='trade_date', right_on='trade_date_int', how='left',
            suffixes=('', '_status'),
        )
    full_df.rename(columns=STATUS_FIELDS, inplace=True)
    for col in ['is_st_sec', 'is_susp_sec', 'is_wd_sec', 'is_xr_sec']:
        if col in full_df.columns:
            full_df[col] = full_df[col].fillna('0')
    return full_df


def merge_factors(full_df, bf_series, af_series):
    """合并复权因子。"""
    if bf_series is not None:
        full_df = full_df.merge(
            bf_series.rename('backward_factor'),
            left_on='trade_date', right_index=True, how='left',
        )
    else:
        full_df['backward_factor'] = None

    if af_series is not None:
        full_df = full_df.merge(
            af_series.rename('adj_factor'),
            left_on='trade_date', right_index=True, how='left',
        )
    else:
        full_df['adj_factor'] = None
    return full_df


def fetch_status(info_data, codes):
    """获取一批股票的历史证券信息，返回 dict[code -> DataFrame]。"""
    for retry in range(MAX_RETRIES + 1):
        try:
            return info_data.get_history_stock_status(
                codes,
                local_path=STATUS_CACHE_DIR,
                is_local=True,
            )
        except Exception as e:
            if retry < MAX_RETRIES:
                print(f"    证券信息重试 {retry + 1}/{MAX_RETRIES}: {e}")
                time.sleep(RETRY_DELAY)
            else:
                print(f"    [ERROR] 证券信息失败: {e}")
                return {}


def fetch_kline(market_data, codes, begin_date, end_date):
    """获取一批股票的日K线，失败时逐只重试，返回 dict[code -> DataFrame]。"""
    for retry in range(MAX_RETRIES + 1):
        try:
            return market_data.query_kline(
                code_list=codes,
                begin_date=begin_date,
                end_date=end_date,
                period=ad.constant.Period.day.value,
            )
        except Exception as e:
            if retry < MAX_RETRIES:
                print(f"    K线重试 {retry + 1}/{MAX_RETRIES}: {e}")
                time.sleep(RETRY_DELAY)
            else:
                print(f"    [ERROR] 整批K线失败，逐只重试: {e}")
                result = {}
                for c in codes:
                    try:
                        d = market_data.query_kline(
                            code_list=[c],
                            begin_date=begin_date,
                            end_date=end_date,
                            period=ad.constant.Period.day.value,
                        )
                        if c in d:
                            result[c] = d[c]
                    except Exception as e2:
                        print(f"      [ERROR] {c}: {e2}")
                return result


def fetch_factors(base_data, codes):
    """获取一批股票的复权因子，返回 (backward_dict, adj_dict)。
    使用 is_local=False 强制从服务端拉取并更新本地缓存，
    避免 is_local=True 时未缓存股票在返回结果中缺失的问题。
    """
    bf, af = None, None
    try:
        bf = base_data.get_backward_factor(
            codes, local_path=FACTOR_CACHE_DIR, is_local=False,
        )
    except Exception as e:
        print(f"    [ERROR] 后复权因子: {e}")

    try:
        af = base_data.get_adj_factor(
            codes, local_path=FACTOR_CACHE_DIR, is_local=False,
        )
    except Exception as e:
        print(f"    [ERROR] 单次复权因子: {e}")

    return bf, af


def build_and_save(code, kline_df, status_df, bf_series, af_series,
                   trade_dates, output_path):
    """构建完整数据并保存。"""
    full = align_calendar(kline_df, trade_dates, code)
    full = merge_status(full, status_df)
    full = merge_factors(full, bf_series, af_series)
    full = calc_adjusted_prices(full)
    full['kline_time'] = full['trade_date'].astype(str)

    for col in OUTPUT_COLUMNS:
        if col not in full.columns:
            full[col] = None
    full[OUTPUT_COLUMNS].to_csv(output_path, index=False)


def append_and_save(code, kline_df, status_df, bf_series, af_series,
                    new_trade_dates, output_path):
    """增量追加：读取旧数据，拼接新行，重新计算全部复权价后保存。"""
    old = pd.read_csv(output_path, dtype={'kline_time': str, 'is_st_sec': str,
                                          'is_susp_sec': str, 'is_wd_sec': str,
                                          'is_xr_sec': str})
    old['trade_date'] = old['kline_time'].astype(int)

    # 删除与新数据日期重叠的旧行
    new_date_set = set(new_trade_dates)
    old = old[~old['trade_date'].isin(new_date_set)]

    # 构建新数据（仅新增交易日）
    new_full = align_calendar(kline_df, new_trade_dates, code)
    new_full = merge_status(new_full, status_df)
    new_full = merge_factors(new_full, bf_series, af_series)
    new_full['kline_time'] = new_full['trade_date'].astype(str)

    # 拼接
    combined = pd.concat([old, new_full[OUTPUT_COLUMNS]], ignore_index=True)

    # 补全可能缺失的列
    for col in OUTPUT_COLUMNS:
        if col not in combined.columns:
            combined[col] = None

    # 重新计算全部复权价
    combined['trade_date'] = combined['kline_time'].astype(int)
    combined = calc_adjusted_prices(combined)
    combined['kline_time'] = combined['trade_date'].astype(str)

    combined[OUTPUT_COLUMNS].to_csv(output_path, index=False)


def process_batch(base_data, info_data, market_data, codes, trade_dates,
                  begin_date, end_date, mode):
    """处理一批股票。mode: 'full' | 'append'"""
    print(f"    获取证券信息 ({len(codes)} 只)...")
    status_dict = fetch_status(info_data, codes)

    print(f"    获取K线 ({begin_date}~{end_date})...")
    kline_dict = fetch_kline(market_data, codes, begin_date, end_date)

    print(f"    获取复权因子...")
    bf_df, af_df = fetch_factors(base_data, codes)

    success = 0
    fail = 0
    for code in codes:
        try:
            kline_df = kline_dict.get(code)
            if kline_df is None or len(kline_df) == 0:
                # 无新增K线数据，跳过
                continue

            status_df = status_dict.get(code) if status_dict else None

            if bf_df is not None and code in bf_df.columns:
                bf_series = _normalize_factor_index(bf_df[code])
            else:
                bf_series = None

            if af_df is not None and code in af_df.columns:
                af_series = _normalize_factor_index(af_df[code])
            else:
                af_series = None

            output_path = f'data/{code}.csv'

            if mode == 'full':
                code_trade_dates = [d for d in trade_dates
                                    if d >= begin_date]
                build_and_save(code, kline_df, status_df, bf_series, af_series,
                               code_trade_dates, output_path)
            else:
                new_trade_dates = [d for d in trade_dates
                                   if begin_date <= d <= end_date]
                append_and_save(code, kline_df, status_df, bf_series, af_series,
                                new_trade_dates, output_path)

            success += 1
        except Exception as e:
            print(f"    [ERROR] {code}: {e}")
            traceback.print_exc()
            fail += 1

    return success, fail


def main():
    config = load_config(CONFIG_PATH)
    ad.login(
        username=config['AD_USERNAME'],
        password=config['AD_PASSWORD'],
        host=config['AD_HOST'],
        port=int(config['AD_PORT']),
    )
    print("登录成功")

    base_data = ad.BaseData()
    info_data = ad.InfoData()

    # ---- 交易日历 ----
    calendar = base_data.get_calendar(market='SH')
    trade_dates = sorted(calendar)
    latest_date = trade_dates[-1]
    print(f"上交所交易日历: {len(trade_dates)} 个, "
          f"范围 {trade_dates[0]} ~ {latest_date}")

    os.makedirs('data', exist_ok=True)
    calendar_path = 'data/trading_calendar.csv'
    with open(calendar_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['trade_date'])
        for d in trade_dates:
            writer.writerow([str(d)])
    print(f"交易日历已保存至 {calendar_path}")

    # ---- 代码列表 ----
    all_codes = base_data.get_code_list(security_type='EXTRA_STOCK_A_SH_SZ')
    print(f"沪深A股代码: {len(all_codes)} 只")

    market_data = ad.MarketData(calendar)

    # ---- 分类: 新下载 / 增量更新 / 已最新 ----
    new_codes = []
    update_codes = []  # (code, last_date)
    skip_count = 0

    for code in all_codes:
        filepath = f'data/{code}.csv'
        if not os.path.exists(filepath):
            new_codes.append(code)
        else:
            try:
                # 读最后一行获取最新日期
                with open(filepath) as f:
                    lines = f.readlines()
                if len(lines) > 1:
                    last_line = lines[-1].strip()
                    max_date_str = last_line.split(',')[1]
                    max_date = int(max_date_str)
                else:
                    new_codes.append(code)
                    continue

                if max_date < latest_date:
                    update_codes.append((code, max_date))
                else:
                    skip_count += 1
            except Exception:
                new_codes.append(code)

    print(f"\n全新下载: {len(new_codes)} 只")
    print(f"增量更新: {len(update_codes)} 只")
    print(f"已是最新: {skip_count} 只")

    total_success = 0
    total_fail = 0

    # ---- 阶段1: 全量下载 ----
    if new_codes:
        print(f"\n{'=' * 60}")
        print(f"阶段1: 全量下载 ({len(new_codes)} 只)")
        print(f"{'=' * 60}")

        for i in range(0, len(new_codes), BATCH_SIZE):
            batch = new_codes[i:i + BATCH_SIZE]
            batch_num = i // BATCH_SIZE + 1
            total_batches = (len(new_codes) + BATCH_SIZE - 1) // BATCH_SIZE
            print(f"\n  [批次 {batch_num}/{total_batches}] {len(batch)} 只")

            s, f = process_batch(
                base_data, info_data, market_data, batch,
                trade_dates,
                begin_date=trade_dates[0],
                end_date=latest_date,
                mode='full',
            )
            total_success += s
            total_fail += f
            pct = min((i + len(batch)) / len(new_codes) * 100, 100)
            print(f"  [进度] {pct:.1f}% | 累计成功: {total_success} | 失败: {total_fail}")

    # ---- 阶段2: 增量更新 ----
    if update_codes:
        print(f"\n{'=' * 60}")
        print(f"阶段2: 增量更新 ({len(update_codes)} 只)")
        print(f"{'=' * 60}")

        # 按 last_date 分组
        date_groups = {}
        for code, last_date in update_codes:
            date_groups.setdefault(last_date, []).append(code)

        processed = 0
        for last_date, codes in sorted(date_groups.items()):
            begin_date = last_date + 1
            print(f"\n  起始日期 {last_date}, 需补充 {begin_date}~{latest_date}, "
                  f"{len(codes)} 只")

            for i in range(0, len(codes), BATCH_SIZE):
                batch = codes[i:i + BATCH_SIZE]
                s, f = process_batch(
                    base_data, info_data, market_data, batch,
                    trade_dates,
                    begin_date=begin_date,
                    end_date=latest_date,
                    mode='append',
                )
                total_success += s
                total_fail += f
                processed += len(batch)
                pct = min(processed / len(update_codes) * 100, 100)
                print(f"  [进度] {pct:.1f}% | 累计成功: {total_success} | 失败: {total_fail}")

    print(f"\n{'=' * 60}")
    print(f"完成! 总计 {len(all_codes)} 只 | 成功: {total_success} | 失败: {total_fail}")
    print(f"{'=' * 60}")


if __name__ == '__main__':
    main()
