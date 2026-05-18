"""
名家推荐数据采集模块
从 ydniu.com (一定牛) 抓取名家预测
"""
import subprocess
import re
import json
import sqlite3
import time
from datetime import datetime

DB_PATH = "data/k8.db"


def init_db():
    """初始化名家数据库"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS mingjia (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            source TEXT DEFAULT "ydniu",
            title TEXT,
            url TEXT UNIQUE,
            play_type TEXT,
            expect TEXT,
            date TEXT,
            recommended_numbers TEXT,
            hit_count INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()


def fetch_ydniu_list(page=1):
    """获取一定牛名家推荐列表（从HTML解析）"""
    url = f"https://m.ydniu.com/info/kl8/zjtj/"
    if page > 1:
        url = f"https://m.ydniu.com/info/kl8/zjtj/{page}/"

    result = subprocess.run([
        'curl', '-s', url,
        '-H', 'User-Agent: Mozilla/5.0 (iPhone; CPU iPhone OS 14_0 like Mac OS X) AppleWebKit/605.1.15',
        '-H', 'Referer: https://m.ydniu.com/',
        '--max-time', '20'
    ], capture_output=True, text=True)

    html = result.stdout
    if not html:
        return []

    # 从HTML提取文章
    articles = []
    news_pattern = re.findall(
        r'<a class="news-item" href="(https://m\.ydniu\.com/info/kl8/zjtj/\d+\.html)"[^>]*>.*?<span class="text">([^<]*)</span>.*?<a href=\'[^>]*\'>([^<]+)</a>.*?<em class="pub_time">([^<]+)</em>',
        html, re.DOTALL
    )

    for url, title, author, pub_time in news_pattern:
        articles.append({
            'url': url,
            'title': title.strip(),
            'name': author.strip(),
            'date': pub_time.strip()[:10]
        })

    return articles


def parse_title(title):
    """从标题提取期号和玩法"""
    expect_match = re.search(r'(\d{9,10})', title)
    expect = expect_match.group(1) if expect_match else ''

    play_type = '选二'
    for pt in ['选一', '选三', '选四', '选五', '选六', '选七', '选八', '选九', '选十']:
        if pt in title:
            play_type = pt
            break
    return expect, play_type


def save_mingjia(item):
    """保存名家推荐"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute('''
            INSERT OR IGNORE INTO mingjia
            (name, source, title, url, play_type, expect, date, recommended_numbers, hit_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, '', 0)
        ''', (item['name'], 'ydniu', item['title'], item['url'],
              item['play_type'], item['expect'], item['date']))
        return c.rowcount > 0
    except:
        return False
    finally:
        conn.close()


def get_recent_mingjia(limit=50):
    """获取最近的名家推荐"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        SELECT name, source, title, url, play_type, expect, date, recommended_numbers
        FROM mingjia ORDER BY date DESC, id DESC LIMIT ?
    ''', (limit,))
    rows = c.fetchall()
    conn.close()
    return [{
        'name': r[0], 'source': r[1], 'title': r[2], 'url': r[3],
        'play_type': r[4], 'expect': r[5], 'date': r[6],
        'recommended_numbers': r[7].split(',') if r[7] else []
    } for r in rows]


def get_mingjia_by_name(name):
    """获取某个名家的所有推荐"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        SELECT expect, date, recommended_numbers, hit_count, title
        FROM mingjia WHERE name = ? ORDER BY date DESC
    ''', (name,))
    rows = c.fetchall()
    conn.close()
    return [{
        'expect': r[0], 'date': r[1],
        'recommended_numbers': r[2].split(',') if r[2] else [],
        'hit_count': r[3], 'title': r[4]
    } for r in rows]


def get_hot_experts(limit=20):
    """获取最热门的名家"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''
        SELECT name, source, COUNT(*) as cnt,
               MAX(date) as last_date
        FROM mingjia GROUP BY name ORDER BY cnt DESC LIMIT ?
    ''', (limit,))
    rows = c.fetchall()
    conn.close()
    return [{'name': r[0], 'source': r[1], 'count': r[2], 'last_date': r[3]} for r in rows]


def sync_ydniu(pages=3):
    """同步一定牛名家推荐"""
    total = 0
    for page in range(1, pages + 1):
        print(f"  抓取第{page}页...")
        articles = fetch_ydniu_list(page)
        if not articles:
            print(f"  第{page}页无数据，停止")
            break

        for art in articles:
            expect, play_type = parse_title(art['title'])
            art['expect'] = expect
            art['play_type'] = play_type
            if save_mingjia(art):
                total += 1
        print(f"  新增 {total} 条")
        time.sleep(0.5)

    return total


if __name__ == '__main__':
    init_db()
    print("同步一定牛名家推荐...")
    count = sync_ydniu(pages=2)
    print(f"完成，新增 {count} 条")

    # 统计
    experts = get_hot_experts(10)
    print(f"\n热门名家 TOP10:")
    for e in experts:
        print(f"  {e['name']}: {e['count']}条 ({e['last_date']})")
