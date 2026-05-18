"""
快乐8数据抓取器
从 kjh.55123.cn 抓取历史数据
"""

import subprocess
import re
import sqlite3
from datetime import datetime

DB_PATH = "/Users/wenyao/Projects/k8/predictor/data/k8.db"

def parse_history_page(html):
    """解析历史页面，返回 [(expect, balls)]"""
    data = []
    lines = html.split('\n')
    current_expect = None
    for line in lines:
        m = re.search(r'kl8-kjjg-(\d{7})\.htm', line)
        if m:
            current_expect = m.group(1)
        if current_expect and 'ball wred-24' in line:
            balls = re.findall(r"<li class='ball wred-24'>(\d{2})</li>", line)
            if len(balls) == 20:
                data.append((current_expect, balls))
                current_expect = None
    return data

def fetch_history_page(url):
    """抓取单个历史页面"""
    r = subprocess.run(['curl', '-s', url, '--max-time', '20'], capture_output=True)
    html = r.stdout.decode('utf-8', errors='ignore')
    return parse_history_page(html)

def fetch_latest(n=120):
    """抓取最近N期"""
    data = fetch_history_page(f'https://kjh.55123.cn/kl8-history-{min(n,120)}.htm')
    return save_to_db(data)

def fetch_year(year):
    """抓取指定年份"""
    data = fetch_history_page(f'https://kjh.55123.cn/kl8-history-{year}.htm')
    return save_to_db(data)

def save_to_db(data):
    """保存到数据库"""
    if not data:
        return 0
    
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS kaijiang (
        expect TEXT PRIMARY KEY,
        date TEXT,
        numbers TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )''')
    
    saved = 0
    for expect, balls in data:
        # 从期号推断日期（粗略）
        yr = int(expect[:4])
        seq = int(expect[4:7])
        from datetime import datetime, timedelta
        base_date = datetime(yr, 1, 1)
        date_str = (base_date + timedelta(days=seq - 1)).strftime('%Y-%m-%d')
        
        try:
            c.execute('INSERT OR REPLACE INTO kaijiang (expect, date, numbers) VALUES (?, ?, ?)',
                      (expect, date_str, ','.join(balls)))
            saved += 1
        except Exception as e:
            pass
    
    conn.commit()
    conn.close()
    return saved

def fetch_all():
    """全量更新所有年份"""
    years = ['2026', '2025', '2024', '2023', '2022', '2021', '2020']
    total = 0
    
    for year in years:
        url = f'https://kjh.55123.cn/kl8-history-{year}.htm'
        print(f"抓取 {year} 年...", end=" ", flush=True)
        r = subprocess.run(['curl', '-s', url, '--max-time', '20'], capture_output=True)
        html = r.stdout.decode('utf-8', errors='ignore')
        data = parse_history_page(html)
        saved = save_to_db(data)
        print(f"新增 {saved} 条")
        total += saved
    
    return total

if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        if sys.argv[1] == 'latest':
            n = int(sys.argv[2]) if len(sys.argv) > 2 else 120
            count = fetch_latest(n)
            print(f"新增 {count} 条")
        elif sys.argv[1] == 'year':
            count = fetch_year(sys.argv[2])
            print(f"新增 {count} 条")
        elif sys.argv[1] == 'all':
            count = fetch_all()
            print(f"总计新增 {count} 条")
    else:
        count = fetch_latest(120)
        print(f"新增 {count} 条")
