"""
补丁：修复之前因 is_local=True 导致复权因子缺失的 CSV 文件。
只重新拉取因子数据并更新已有 CSV，不动 K 线和证券信息。
"""
import os
import traceback

import pandas as pd
import AmazingData as ad

CONFIG_PATH = r'D:\Quant-AI-Coding\use_name.txt'
FACTOR_CACHE_DIR = 'D://AmazingData_local_data//factor//'
BATCH_SIZE = 50


def load_config(path):
    config = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line: continue
            k, _, v = line.partition(':')
            config[k] = v
    return config


def _normalize_factor_index(series):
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


def main():
    config = load_config(CONFIG_PATH)
    ad.login(username=config['AD_USERNAME'], password=config['AD_PASSWORD'],
             host=config['AD_HOST'], port=int(config['AD_PORT']))
    print("登录成功")

    base_data = ad.BaseData()
    all_codes = base_data.get_code_list(security_type='EXTRA_STOCK_A_SH_SZ')
    print(f"沪深A股代码: {len(all_codes)} 只")

    # 只处理存在 CSV 的代码
    codes = [c for c in all_codes if os.path.exists(f'data/{c}.csv')]
    print(f"已有 CSV: {len(codes)} 只")

    total_updated = 0
    total_fail = 0

    for i in range(0, len(codes), BATCH_SIZE):
        batch = codes[i:i + BATCH_SIZE]
        batch_num = i // BATCH_SIZE + 1
        total_batches = (len(codes) + BATCH_SIZE - 1) // BATCH_SIZE
        print(f"\n[批次 {batch_num}/{total_batches}] {len(batch)} 只")

        bf = af = None
        try:
            bf = base_data.get_backward_factor(
                batch, local_path=FACTOR_CACHE_DIR, is_local=False)
        except Exception as e:
            print(f"  [ERROR] 后复权因子: {e}")
        try:
            af = base_data.get_adj_factor(
                batch, local_path=FACTOR_CACHE_DIR, is_local=False)
        except Exception as e:
            print(f"  [ERROR] 单次复权因子: {e}")

        for code in batch:
            try:
                df = pd.read_csv(f'data/{code}.csv',
                                 dtype={'kline_time': str, 'is_st_sec': str,
                                        'is_susp_sec': str, 'is_wd_sec': str,
                                        'is_xr_sec': str})
                df['trade_date'] = df['kline_time'].astype(int)

                # 更新 backward_factor
                if bf is not None and code in bf.columns:
                    bf_series = _normalize_factor_index(bf[code])
                    df = df.merge(
                        bf_series.rename('_bf'),
                        left_on='trade_date', right_index=True, how='left')
                    df['backward_factor'] = df['_bf']
                    df.drop(columns=['_bf'], inplace=True)

                # 更新 adj_factor
                if af is not None and code in af.columns:
                    af_series = _normalize_factor_index(af[code])
                    df = df.merge(
                        af_series.rename('_af'),
                        left_on='trade_date', right_index=True, how='left')
                    df['adj_factor'] = df['_af']
                    df.drop(columns=['_af'], inplace=True)

                # 重新计算复权价
                df = calc_adjusted_prices(df)
                df['kline_time'] = df['trade_date'].astype(str)

                # 保持原始列顺序
                cols = ['code', 'kline_time',
                        'open', 'high', 'low', 'close',
                        'open_adj', 'high_adj', 'low_adj', 'close_adj',
                        'volume', 'amount',
                        'high_limited', 'low_limited',
                        'price_high_lmt_rate', 'price_low_lmt_rate',
                        'is_st_sec', 'is_susp_sec', 'is_wd_sec', 'is_xr_sec',
                        'backward_factor', 'adj_factor']
                df[cols].to_csv(f'data/{code}.csv', index=False)
                total_updated += 1

            except Exception as e:
                print(f"  [ERROR] {code}: {e}")
                traceback.print_exc()
                total_fail += 1

        pct = min((i + len(batch)) / len(codes) * 100, 100)
        print(f"  [进度] {pct:.1f}% | 累计更新: {total_updated} | 失败: {total_fail}")

    print(f"\n完成! 更新: {total_updated} | 失败: {total_fail}")


if __name__ == '__main__':
    main()
