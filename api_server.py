"""
快乐8预测 REST API
运行: python api_server.py
访问: http://localhost:5177
"""

from flask import Flask, jsonify, request
from flask_cors import CORS
import analysis_engine as ae
import sqlite3
import json

app = Flask(__name__)
CORS(app)

DB_PATH = "/Users/wenyao/Projects/k8/predictor/data/k8.db"

# ============ 缓存 ============
_data_cache = None
_cache_n = 0

def get_data(n=100):
    global _data_cache, _cache_n
    if _data_cache is None or _cache_n != n:
        _data_cache = ae.get_data(n)
        _cache_n = n
    return _data_cache

# ============ API 端点 ============

@app.route('/api/ping')
def ping():
    return jsonify({'status': 'ok', 'service': 'k8-predictor'})

@app.route('/api/stats')
def stats():
    """基础统计概览"""
    n = int(request.args.get('n', 100))
    data = get_data(n)
    all_data = ae.get_all_data()
    p = ae.Predictor(data, all_data)
    analysis = p.analyze()
    return jsonify(analysis)

@app.route('/api/predict')
def predict():
    """预测推荐"""
    n = int(request.args.get('n', 100))
    pick_count = int(request.args.get('pick', 8))
    max_miss = int(request.args.get('max_miss', 5))
    miss_weight = float(request.args.get('miss_weight', 2.0))
    recent_weight = float(request.args.get('recent_weight', 3.0))
    hit_rate_weight = float(request.args.get('hit_rate_weight', 1.0))
    exclude_cold = request.args.get('exclude_cold', 'true').lower() == 'true'
    
    data = get_data(n)
    all_data = ae.get_all_data()
    p = ae.Predictor(data, all_data)
    result = p.predict(
        pick_count=pick_count,
        max_miss=max_miss,
        miss_weight=miss_weight,
        recent_weight=recent_weight,
        hit_rate_weight=hit_rate_weight,
        exclude_cold=exclude_cold
    )
    return jsonify(result)

@app.route('/api/predict/multi')
def predict_multi():
    """多方法预测对比"""
    n = int(request.args.get('n', 100))
    pick_count = int(request.args.get('pick', 8))
    max_miss = int(request.args.get('max_miss', 5))
    
    data = get_data(n)
    all_data = ae.get_all_data()
    p = ae.Predictor(data, all_data)
    results = p.predict_multi_method(pick_count=pick_count, max_miss=max_miss)
    return jsonify(results)

@app.route('/api/heatmap/<int:n_nums>')
def heatmap(n_nums=20):
    """热力图数据"""
    data = get_data(200)
    hm = ae.heatmap_data(data, n_nums)
    return jsonify(hm)

@app.route('/api/trend/<int:num>')
def trend(num=1):
    """单个号码趋势"""
    n = int(request.args.get('n', 100))
    data = get_data(n)
    trend = ae.trend_line_data(num, data, 50)
    return jsonify(trend)

@app.route('/api/backtest')
def backtest():
    """回测结果"""
    n = int(request.args.get('n', 100))
    pick_count = int(request.args.get('pick', 8))
    max_miss = int(request.args.get('max_miss', 5))
    miss_weight = float(request.args.get('miss_weight', 2.0))
    recent_weight = float(request.args.get('recent_weight', 3.0))
    hit_rate_weight = float(request.args.get('hit_rate_weight', 1.0))
    exclude_cold = request.args.get('exclude_cold', 'true').lower() == 'true'
    
    data = get_data(n)
    all_data = ae.get_all_data()
    
    bt_results = []
    for i in range(1, min(21, len(data))):
        train_data = data[i:]
        pbt = ae.Predictor(train_data, all_data)
        pred_bt = pbt.predict(
            pick_count=pick_count,
            max_miss=max_miss,
            miss_weight=miss_weight,
            recent_weight=recent_weight,
            hit_rate_weight=hit_rate_weight,
            exclude_cold=exclude_cold
        )
        actual = data[i-1][1]
        predicted = set(pred_bt['numbers'])
        hits = len(predicted & set(actual))
        
        bt_results.append({
            'expect': data[i-1][0],
            'predicted': pred_bt['numbers'],
            'actual': actual,
            'hits': hits,
            'hit_rate': round(hits/pick_count*100, 1)
        })
    
    total_hits = sum(r['hits'] for r in bt_results)
    total_possible = len(bt_results) * pick_count
    summary = {
        'results': bt_results,
        'summary': {
            'total_hits': total_hits,
            'total_possible': total_possible,
            'hit_rate': round(total_hits/total_possible*100, 2) if total_possible > 0 else 0
        }
    }
    return jsonify(summary)

@app.route('/api/numbers/all')
def all_numbers():
    """所有号码的详细指标"""
    n = int(request.args.get('n', 100))
    data = get_data(n)
    all_data = ae.get_all_data()
    p = ae.Predictor(data, all_data)
    
    numbers_data = []
    for num in range(1, 81):
        trend = ae.trend_line_data(num, data, 50)
        numbers_data.append({
            'number': num,
            'recent_miss': p.misses[num],
            'recent_freq_10': p.recent_freq[num],
            'recent_freq_5': p.recent_freq_5[num],
            'hit_rate': round(p.hit_rates[num], 4),
            'score': round(p.score_number(num, 2.0, 3.0, 1.0), 3),
            'pattern_20': trend['pattern'][:20],
        })
    
    return jsonify(numbers_data)

@app.route('/api/db/stats')
def db_stats():
    """数据库统计"""
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM kaijiang")
    total = c.fetchone()[0]
    c.execute("SELECT MIN(expect), MAX(expect) FROM kaijiang")
    oldest, newest = c.fetchone()
    conn.close()
    return jsonify({
        'total': total,
        'oldest': oldest,
        'newest': newest
    })

@app.route('/api/update', methods=['POST'])
def update():
    """触发数据更新"""
    from data_fetcher import fetch_latest
    count = fetch_latest(120)
    global _data_cache
    _data_cache = None  # 清除缓存
    return jsonify({'updated': count})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5177, debug=True)
