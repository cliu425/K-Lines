#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出 600075.SH 的单次复权因子到 CSV"""

import os
import AmazingData as ad

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

ad.login(
    username='liuchen_cf',
    password='liuchen_cf@2026',
    host='140.206.44.234',
    port=8600
)
print("[INFO] 登录成功")

base_data = ad.BaseData()
adj_df = base_data.get_adj_factor(
    ['600000.SH'],
    local_path='D://AmazingData_local_data//adj_factor//',
    is_local=False
)

out_path = os.path.join(BASE_DIR, '600000_adj_factor.csv')
adj_df.to_csv(out_path)
print(f"[完成] 导出至 {out_path}")
print(f"行数: {len(adj_df)}, 列: {list(adj_df.columns)}")
print(adj_df.head(10))
