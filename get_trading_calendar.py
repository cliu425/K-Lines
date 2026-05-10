"""
获取上交所历史交易日历并保存为CSV文件。

调用 AmazingData 的 BaseData.get_calendar() 接口，
获取上交所(SH)交易日历，保存到 trading_calendar.csv。

配置文件: D:/Quant-AI-Coding/use_name.txt
格式为 key:value，包含 AD_USERNAME / AD_PASSWORD / AD_HOST / AD_PORT
"""

import csv
import AmazingData as ad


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


def main():
    config = load_config(r'D:\Quant-AI-Coding\use_name.txt')
    ad.login(
        username=config['AD_USERNAME'],
        password=config['AD_PASSWORD'],
        host=config['AD_HOST'],
        port=int(config['AD_PORT']),
    )
    print("登录成功")

    base_data = ad.BaseData()
    calendar = base_data.get_calendar(market='SH')
    print(f"上交所交易日历: {len(calendar)} 个交易日, "
          f"范围 {min(calendar)} ~ {max(calendar)}")

    output_path = 'trading_calendar.csv'
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['trade_date', 'year', 'month', 'day'])
        for d in sorted(calendar):
            date_str = str(d)
            writer.writerow([
                date_str,
                date_str[:4],
                date_str[4:6],
                date_str[6:8],
            ])

    print(f"已保存至 {output_path}")


if __name__ == '__main__':
    main()
